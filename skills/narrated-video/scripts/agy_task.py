#!/usr/bin/env python3
"""作業指示ファイル（ブリーフ）を Antigravity CLI（agy）にヘッドレスで渡して作業させ、結果を自分の目で確かめる。

agy の「できました」は信じない。終わったあとに、
  - 作るはずのファイル（--expect）が実在し、今回の実行で書かれたか
  - 頼んでいないファイルが作られたり変えられたりしていないか
  - 画像生成サブエージェントが作った画像が agy の会話フォルダにあるか（--images）
を調べ、画像は --collect-images の場所へ写す（agy は画像を作業フォルダではなく
~/.gemini/antigravity-cli/brain/<会話ID>/ に置くため）。

使い方:
  python agy_task.py --workdir <Remotion プロジェクト> --brief <workdir 内のブリーフ.md>
                     [--expect src/chapters/c1.tsx ...] [--images N --collect-images public/img/c1]
                     [--mode accept-edits|plan] [--timeout 1200] [--image-wait 180]
                     [--log-dir agy/logs] [--agy PATH] [--brain-root DIR] [--model NAME]
  python agy_task.py --workdir <プロジェクト> --collect-only <会話ID> --images N --collect-images public/img/c1
                     # agy を呼ばずに、前の実行の画像だけを回収し直す（画像が遅れて出たとき）
  python agy_task.py --find [--agy PATH]       # agy の場所と版だけを調べる（モデルを呼ばず、枠を使わない）
  python agy_task.py --check [--agy PATH]      # agy があり、サインイン済みかを確かめる（モデルを1回呼び枠を使う。頼まれたときだけ）

--log-dir・--collect-images・--expect の相対パスは --workdir が基準。
標準出力: 結果の JSON（status・conversation_id・denied_actions・expected・unexpected_changes・images・usage）
終了コード: 0 = 期待したものがそろった（--find は見つかった）/ 1 = agy が無い・サインインしていない /
            2 = 引数の誤り / 3 = agy の実行が失敗した（時間切れ・異常終了・status が SUCCESS でない・出力が読めない）/
            4 = agy は終わったが、期待したファイルか画像が足りない、または頼んでいないファイルが変わった
                （頼んでいない変更は agy/rejected/<時刻>/ に退避し、2MB 以下のファイルは元の中身に戻す）
依存: 標準ライブラリのみ（agy 本体と、対話モードでのサインインは別途）
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
AUTH_HINTS = ("authentication required", "not signed in", "please sign in", "login required")
# 変更の検査から外すフォルダ（依存・生成物・このスクリプトの置き場）
SKIP_DIRS = {"node_modules", ".git", "out", "agy", ".remotion", "build", "dist"}


def find_agy(explicit):
    if explicit:
        return explicit if Path(explicit).exists() or shutil.which(explicit) else None
    return shutil.which("agy")


def kill_tree(proc):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(proc.pid, 9)
        except OSError:
            proc.kill()


def run(cmd, cwd, timeout):
    """戻り値: (returncode or None, stdout, stderr, timed_out)。時間切れならプロセスツリーごと止める"""
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, **kw)
    try:
        out, err = proc.communicate(timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            out, err = b"", b""
        timed_out = True
    return proc.returncode, (out or b"").decode("utf-8", "replace"), (err or b"").decode("utf-8", "replace"), timed_out


def parse_envelope(stdout):
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return None


def looks_unauthenticated(*texts):
    low = " ".join(t.lower() for t in texts if t)
    return any(h in low for h in AUTH_HINTS)


BACKUP_LIMIT = 2 * 1024 * 1024  # これ以下のファイルは中身も控え、頼んでいない変更を元に戻せるようにする


def snapshot(workdir, keep=None, skip=None):
    """作業フォルダの各ファイルの (更新時刻, サイズ)。SKIP_DIRS と skip（絶対パスのフォルダ。ログの置き場）は見ない。
    keep に dict を渡すと小さいファイルの中身を控える"""
    snap = {}
    for root, dirs, files in os.walk(workdir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and (skip is None or (Path(root) / d).resolve() != skip)]
        for f in files:
            p = Path(root) / f
            try:
                st = p.stat()
            except OSError:
                continue
            rel = p.relative_to(workdir).as_posix()
            snap[rel] = (st.st_mtime, st.st_size)
            if keep is not None and st.st_size <= BACKUP_LIMIT:
                try:
                    keep[rel] = p.read_bytes()
                except OSError:
                    pass
    return snap


def settled_images(folder, since):
    """会話フォルダの画像のうち、書き終わった（2秒あけてサイズが同じ）ものだけを返す"""
    if not folder.is_dir():
        return []
    sizes = {}
    for p in folder.rglob("*"):
        try:
            if p.suffix.lower() in IMAGE_EXT and p.stat().st_mtime >= since:
                sizes[p] = p.stat().st_size
        except OSError:
            continue
    if not sizes:
        return []
    time.sleep(2)
    done = []
    for p, size in sizes.items():
        try:
            if size > 0 and p.stat().st_size == size:
                done.append(p)
        except OSError:
            continue
    return sorted(done, key=lambda p: p.stat().st_mtime)


def unique_images(paths):
    """中身が同じ画像（agy が作業用に写した複製）を1枚にまとめる。古いほうを残す"""
    seen, out = set(), []
    for p in paths:
        try:
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            continue
        if digest not in seen:
            seen.add(digest)
            out.append(p)
    return out


def collect_images(conv_dir, since, want, wait, dest, workdir):
    deadline = time.time() + wait
    found = unique_images(settled_images(conv_dir, since))
    while len(found) < want and time.time() < deadline:
        time.sleep(5)
        found = unique_images(settled_images(conv_dir, since))
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    for p in found:
        target = dest / p.name
        n = 1
        while target.exists() and target.read_bytes() != p.read_bytes():
            target = dest / f"{p.stem}_{n}{p.suffix}"
            n += 1
        shutil.copy2(p, target)
        copied.append(target.relative_to(workdir).as_posix() if target.is_relative_to(workdir) else str(target))
    return copied


def restore_unexpected(workdir, before, originals, log_skip, expect, collected):
    """頼んでいない変更を退避して元に戻す。agy が失敗・時間切れで終わったときも、結果を出す前に必ず通す"""
    result = {"unexpected_changes": []}
    after = snapshot(workdir, skip=log_skip)
    # 頼んでいない変更は、agy の版を agy/rejected/<時刻>/ に退避して元に戻す（控えのある小さいファイルだけ）
    rejected = workdir / "agy" / "rejected" / time.strftime("%Y%m%d-%H%M%S")
    for rel, stat in sorted(after.items()):
        if rel in expect or rel in collected or before.get(rel) == stat:
            continue
        p = workdir / rel
        (rejected / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(rejected / rel))
        if rel in originals:
            p.write_bytes(originals[rel])
            note = "（元に戻した）"
        elif rel not in before:
            note = "（新規。退避した）"
        else:
            note = "（大きいので控えが無い。agy の版を退避した。元のファイルを用意し直す）"
        result["unexpected_changes"].append(rel + note)
    for rel in sorted(set(before) - set(after)):
        if rel in originals:
            (workdir / rel).parent.mkdir(parents=True, exist_ok=True)
            (workdir / rel).write_bytes(originals[rel])
            result["unexpected_changes"].append(rel + "（削除されていたので元に戻した）")
        else:
            result["unexpected_changes"].append(rel + "（削除された。控えが無い）")
    if result["unexpected_changes"]:
        result["rejected_dir"] = rejected.relative_to(workdir).as_posix()
    return result


def emit(result, code):
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(code)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--find", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--workdir")
    ap.add_argument("--brief")
    ap.add_argument("--collect-only", metavar="CONVERSATION_ID")
    ap.add_argument("--expect", nargs="*", default=[])
    ap.add_argument("--images", type=int, default=0)
    ap.add_argument("--collect-images")
    ap.add_argument("--mode", default="accept-edits", choices=["accept-edits", "plan"])
    ap.add_argument("--timeout", type=int, default=1200, help="agy に渡す --print-timeout（秒）")
    ap.add_argument("--image-wait", type=int, default=180, help="終了後に画像を待つ上限（秒）")
    ap.add_argument("--log-dir")
    ap.add_argument("--agy")
    ap.add_argument("--brain-root", default=str(Path.home() / ".gemini" / "antigravity-cli" / "brain"))
    ap.add_argument("--model")
    a = ap.parse_args()

    def usage_error(msg):
        print(msg, file=sys.stderr)
        sys.exit(2)

    if a.find:
        agy = find_agy(a.agy)
        if not agy:
            emit({"status": "AGY_NOT_FOUND", "hint": "Antigravity CLI を入れ、対話モードの agy で一度サインインする"}, 1)
        try:
            ver = subprocess.run([agy, "--version"], capture_output=True, text=True, timeout=30,
                                 encoding="utf-8", errors="replace").stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            ver = ""
        emit({"status": "FOUND", "agy": agy, "version": ver}, 0)

    # 引数の検査（agy の有無より先）
    if not a.check:
        if not a.workdir:
            usage_error("--workdir が要る（--check 以外）")
        if not a.brief and not a.collect_only:
            usage_error("--brief か --collect-only のどちらかが要る")
        if a.images and not a.collect_images:
            usage_error("--images を付けるときは --collect-images も付ける")
        if a.collect_only and not a.images:
            usage_error("--collect-only には --images と --collect-images を付ける")
    workdir = Path(a.workdir).resolve() if a.workdir else None
    if workdir and not workdir.is_dir():
        usage_error(f"作業フォルダが無い: {workdir}")

    def under(p):
        p = Path(p)
        return p if p.is_absolute() else workdir / p

    if a.collect_only:
        conv_dir = Path(a.brain_root) / a.collect_only
        if not conv_dir.is_dir():
            usage_error(f"会話フォルダが無い: {conv_dir}")
        imgs = collect_images(conv_dir, 0, a.images, 0, under(a.collect_images), workdir)
        res = {"status": "COLLECTED", "conversation_id": a.collect_only, "images": imgs, "images_source": str(conv_dir)}
        if len(imgs) < a.images:
            res["images_shortfall"] = a.images - len(imgs)
        emit(res, 0 if len(imgs) >= a.images else 4)

    brief_rel = None
    if not a.check:
        brief = under(a.brief).resolve()
        if not brief.is_file():
            usage_error(f"ブリーフが無い: {brief}")
        try:
            brief_rel = brief.relative_to(workdir).as_posix()
        except ValueError:
            usage_error("ブリーフは --workdir の中に置く（agy はワークスペースの外を読めない）")

    agy = find_agy(a.agy)
    if not agy:
        emit({"status": "AGY_NOT_FOUND", "hint": "Antigravity CLI を入れ、対話モードの agy で一度サインインする"}, 1)

    if a.check:
        code, out, err, timed_out = run([agy, "--output-format", "json", "--print-timeout", "60s",
                                         "-p", "Reply with exactly: ok"], os.getcwd(), 120)
        if timed_out:
            emit({"status": "TIMEOUT"}, 3)
        env = parse_envelope(out)
        if looks_unauthenticated(out, err):
            emit({"status": "NOT_SIGNED_IN", "stderr_tail": err[-800:]}, 1)
        if not env:
            emit({"status": "UNPARSABLE_OUTPUT", "returncode": code, "stderr_tail": err[-800:]}, 3)
        emit({"status": env.get("status"), "agy": agy}, 0 if env.get("status") == "SUCCESS" else 3)

    prompt = (f"作業指示は {brief_rel} に書いてある。まずそのファイルを全部読み、書かれたとおりに作業して。"
              "指示に無いファイルは作らない・変えない。終わったら、作った・変えたファイルの一覧だけを答えて。")
    cmd = [agy, "--add-dir", str(workdir), "--mode", a.mode, "--output-format", "json",
           "--print-timeout", f"{a.timeout}s"]
    if a.model:
        cmd += ["--model", a.model]
    cmd += ["-p", prompt]

    log_skip = under(a.log_dir).resolve() if a.log_dir else None
    originals = {}
    before = snapshot(workdir, originals, log_skip)
    start = time.time() - 1
    code, out, err, timed_out = run(cmd, str(workdir), a.timeout + 120)
    if a.log_dir:
        log = under(a.log_dir)
        log.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        (log / f"agy-{stamp}.out.json").write_text(out, encoding="utf-8")
        (log / f"agy-{stamp}.err.txt").write_text(err, encoding="utf-8")
    expect = {Path(e).as_posix() for e in a.expect}
    env = None if timed_out else parse_envelope(out)
    if env is None or env.get("status") != "SUCCESS":
        cleaned = restore_unexpected(workdir, before, originals, log_skip, expect, set())
    if timed_out:
        emit({"status": "TIMEOUT", "timeout": a.timeout, "stderr_tail": err[-800:], **cleaned}, 3)

    if env is None:
        if looks_unauthenticated(out, err):
            emit({"status": "NOT_SIGNED_IN", "stderr_tail": err[-800:], **cleaned}, 1)
        emit({"status": "UNPARSABLE_OUTPUT", "returncode": code, "stderr_tail": err[-800:], **cleaned}, 3)

    result = {
        "status": env.get("status"),
        "conversation_id": env.get("conversation_id"),
        "duration_seconds": env.get("duration_seconds"),
        "denied_actions": env.get("denied_actions", []),
        "response": (env.get("response") or "")[:1500],
        "usage": env.get("usage"),
        "expected": {},
        "unexpected_changes": [],
        "images": [],
    }
    if env.get("status") != "SUCCESS":
        result["error"] = env.get("error")
        result.update(cleaned)
        if looks_unauthenticated(out, err, str(env.get("error") or "")):
            result["status"] = "NOT_SIGNED_IN"
            emit(result, 1)
        emit(result, 3)

    if a.images:
        conv_dir = Path(a.brain_root) / str(env.get("conversation_id"))
        result["images"] = collect_images(conv_dir, start, a.images, a.image_wait, under(a.collect_images), workdir)
        result["images_source"] = str(conv_dir)

    bad = False
    for rel in sorted(expect):
        p = workdir / rel
        if not p.exists():
            result["expected"][rel] = "missing"
            bad = True
        elif p.stat().st_mtime < start:
            result["expected"][rel] = "unchanged"
            bad = True
        else:
            result["expected"][rel] = "ok"
    result.update(restore_unexpected(workdir, before, originals, log_skip, expect, set(result["images"])))
    if result["unexpected_changes"]:
        bad = True
    if a.images and len(result["images"]) < a.images:
        bad = True
        result["images_shortfall"] = a.images - len(result["images"])
    emit(result, 4 if bad else 0)


if __name__ == "__main__":
    main()
