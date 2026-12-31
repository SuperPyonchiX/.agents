#!/usr/bin/env python3
"""Claude Code または Codex の新規セッションでスキルの発火率を測る。

使い方:
    python run_trigger_eval.py <スキルディレクトリ> [--cli claude|codex]
        [--runs 3] [--ids 1,2,5] [--parallel 4] [--timeout 300]
        [--workdir <dir>] [-o <結果.json>]

対象スキルは、実行する CLI が作業ディレクトリで発見できる場所に配置しておく。
1回の実行ごとに <workdir>/runs/<ID>-<回>/ を作ってそこで CLI を起動する。ケースの files に
書いたファイル（スキルディレクトリからの相対パス）は、同じ相対パスでそこへ複製する。
依頼文が手元のファイルを指すのにファイルが無いと、スキルを読む前に確認で止まり不発に数えられる。

終了コード:
    0  全ケース合格
    1  不合格・判定不能あり、または実行結果の保存に失敗
    2  引数または evals/evals.json に不備あり、または対象ケースなし
    3  CLI が見つからない
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile


SKILL_PATH = re.compile(r"(?<![\w.-])skills[/\\]+([\w-]+)[/\\]+SKILL\.md(?![\w./\\-])")
NPM_ENTRY = re.compile(r'"%_prog%"\s+"%dp0%\\(node_modules\\[^"\r\n]+\.js)"\s+%\*')


def positive_int(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("正の整数を指定してください") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("正の整数を指定してください")
    return number


def parse_ids(value):
    try:
        return {int(part) for part in value.split(",")}
    except ValueError as exc:
        raise argparse.ArgumentTypeError("ID をカンマ区切りの整数で指定してください") from exc


def load_cases(skill_dir, ids):
    path = skill_dir / "evals" / "evals.json"
    if not path.is_file():
        raise ValueError(f"evals.json が見つかりません: {path}")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("evals"), list):
        raise ValueError("evals.json の evals は配列で指定してください")
    skill = data.get("skill_name", skill_dir.name)
    if not isinstance(skill, str) or not skill.strip():
        raise ValueError("skill_name は空でない文字列で指定してください")

    cases = []
    seen = set()
    for case in data["evals"]:
        if not isinstance(case, dict) or "should_trigger" not in case:
            continue
        case_id = case.get("id")
        if type(case_id) is not int:
            raise ValueError("発火評価ケースの id は整数で指定してください")
        if ids is not None and case_id not in ids:
            continue
        if case_id in seen:
            raise ValueError(f"発火評価ケースの id が重複しています: {case_id}")
        if type(case["should_trigger"]) is not bool:
            raise ValueError(f"ID {case_id} の should_trigger は true または false で指定してください")
        if not isinstance(case.get("prompt"), str) or not case["prompt"].strip():
            raise ValueError(f"ID {case_id} の prompt は空でない文字列で指定してください")
        files = case.get("files", [])
        if not isinstance(files, list) or not all(isinstance(f, str) and f.strip() for f in files):
            raise ValueError(f"ID {case_id} の files は文字列の配列で指定してください")
        for name in files:
            source = (skill_dir / name).resolve()
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError(f"ID {case_id} の files はスキルディレクトリからの相対パスで指定してください: {name}")
            if not source.is_file():
                raise ValueError(f"ID {case_id} の files が見つかりません: {source}")
        case = {**case, "_sources": [(name, (skill_dir / name).resolve()) for name in files]}
        seen.add(case_id)
        cases.append(case)
    if not cases:
        raise ValueError("対象の発火評価ケースがありません")
    return skill, cases


def find_cli(cli):
    executable = shutil.which(cli)
    if executable is None and os.name == "nt":
        executable = shutil.which(f"{cli}.cmd")
    if executable is None:
        return None

    path = Path(executable).resolve()
    if os.name == "nt" and path.suffix.lower() == ".cmd":
        # npm の shim は %* を cmd で再解釈する。Node に直接引数を渡す。
        match = NPM_ENTRY.search(path.read_text(encoding="utf-8", errors="replace"))
        if match:
            entry = path.parent / match[1]
            local_node = path.parent / "node.exe"
            node = str(local_node) if local_node.is_file() else shutil.which("node.exe")
            if node and entry.is_file():
                return [str(Path(node).resolve()), str(entry)]
    return [str(path)]


def build_command(executable, cli, workdir, prompt):
    if cli == "claude":
        options = ["--output-format", "stream-json", "--verbose", "--max-turns", "4",
                   "--allowedTools", "Skill Read Glob Grep"]
        if prompt.startswith("-"):
            args = ["-p", *options, "--", prompt]
        else:
            args = ["-p", prompt, *options]
    else:
        args = ["exec", "--json", "--skip-git-repo-check", "-s", "read-only", "-C", str(workdir)]
        if prompt.startswith("-"):
            args.append("--")
        args.append(prompt)

    command = [*executable, *args]
    if os.name == "nt" and Path(command[0]).suffix.lower() in {".cmd", ".bat"}:
        # 外部コマンドに展開される文字がある場合はその実行を判定不能にする。
        if any(re.search(r'["%!\r\n]', arg) for arg in command):
            raise ValueError("このバッチ版 CLI にプロンプトを安全に渡せません。実行ファイル版を使ってください")
        # cmd の引用符の内側で末尾のバックスラッシュを保持する。
        escaped_arguments = [re.sub(r"(\\+)$", r"\1\1", arg) for arg in command]
        quoted = " ".join(f'"{arg}"' for arg in escaped_arguments)
        comspec = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
        return f'{subprocess.list2cmdline([comspec])} /d /v:off /s /c "{quoted}"'
    return command


def json_events(output):
    for line in output.split("\n"):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def claude_skills(event):
    if event.get("type") != "assistant":
        return
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return
    for part in content:
        if not isinstance(part, dict) or part.get("type") != "tool_use" or part.get("name") != "Skill":
            continue
        arguments = part.get("input")
        skill = arguments.get("skill") if isinstance(arguments, dict) else None
        if isinstance(skill, str) and skill:
            yield skill.rsplit(":", 1)[-1]


def codex_skills(event):
    item = event.get("item")
    if not isinstance(item, dict) or item.get("type") != "command_execution":
        return
    command = item.get("command")
    parts = [command] if isinstance(command, str) else command
    if isinstance(parts, list):
        for part in parts:
            if isinstance(part, str):
                yield from SKILL_PATH.findall(part)


def detect_skills(output, cli):
    started = False
    failed = False
    skills = set()
    for event in json_events(output):
        if cli == "claude":
            started |= event.get("type") == "system" and event.get("subtype") == "init"
            # 利用上限（429）などで API が応答しなかった実行は、発火の有無を判定できない。
            failed |= event.get("type") == "result" and event.get("api_error_status") is not None
            skills.update(claude_skills(event))
        else:
            started |= event.get("type") == "thread.started"
            failed |= event.get("type") in ("error", "turn.failed")
            skills.update(codex_skills(event))
    if not started or (failed and not skills):
        return None
    return skills


def stop_session(process):
    try:
        if os.name == "nt":
            # .cmd や Node のランチャーが起動した CLI 本体も終了させる。
            subprocess.run(["taskkill.exe", "/pid", str(process.pid), "/t", "/f"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=5)
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    finally:
        process.kill()


def run_once(executable, cli, workdir, timeout, case, number):
    log = workdir / "logs" / f"{case['id']}-{number}.jsonl"
    output = b""
    error = None
    try:
        rundir = workdir / "runs" / f"{case['id']}-{number}"
        if rundir.exists():
            shutil.rmtree(rundir)
        rundir.mkdir(parents=True)
        for name, source in case["_sources"]:
            target = rundir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        command = build_command(executable, cli, rundir, case["prompt"])
        # 子プロセスが出力先を保持していても、パイプの終了待ちで止まらない。
        with tempfile.TemporaryFile() as capture:
            with subprocess.Popen(command, cwd=rundir, stdin=subprocess.DEVNULL,
                                  stdout=capture, stderr=subprocess.DEVNULL,
                                  start_new_session=os.name != "nt") as process:
                try:
                    returncode = process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    stop_session(process)
                    error = f"タイムアウト（{timeout} 秒）"
            capture.seek(0)
            output = capture.read()
    except (OSError, ValueError) as exc:
        error = f"CLI の起動に失敗しました（{exc}）"

    decoded = output.decode("utf-8", errors="replace")
    try:
        log.write_text(decoded, encoding="utf-8", newline="")
    except OSError as exc:
        error = f"ログを保存できません（{exc}）"

    if error is None:
        skills = detect_skills(decoded, cli)
        if skills is not None:
            return skills
        error = f"セッション開始の記録が無いか、API がエラーを返しました（終了コード {returncode}）"
    print(f"ERROR  {log.name}: {error}", file=sys.stderr)
    return None


def summarize_case(case, results, skill):
    valid_runs = [names for names in results if names is not None]
    valid = len(valid_runs)
    triggered = sum(skill in names for names in valid_runs)
    other_skills = Counter(name for names in valid_runs for name in names if name != skill)
    expected = case["should_trigger"]
    if 2 * valid <= len(results):  # 半分以上が判定不能なら、残りの結果で合否を決めない
        status = "error"
    else:
        passed = 2 * triggered > valid if expected else 2 * triggered < valid
        status = "pass" if passed else "fail"
    return {
        "id": case["id"], "prompt": case["prompt"], "should_trigger": expected,
        "runs": len(results), "valid": valid, "triggered": triggered, "errors": len(results) - valid,
        "rate": triggered / valid if valid else None, "status": status,
        "other_skills": dict(sorted(other_skills.items())),
    }


def print_results(cases):
    summary = {
        "should_trigger": {"passed": 0, "total": 0},
        "should_not_trigger": {"passed": 0, "total": 0},
        "errors": 0,
    }
    labels = {"pass": "合格", "fail": "不合格", "error": "判定不能"}
    print("ID | 期待 | 発火/有効 | 判定不能 | 合否 | 一緒に呼ばれたスキル")
    for case in cases:
        expected = case["should_trigger"]
        group = summary["should_trigger" if expected else "should_not_trigger"]
        group["total"] += 1
        group["passed"] += case["status"] == "pass"
        summary["errors"] += case["status"] == "error"
        others = ", ".join(f"{name} ({count})" for name, count in case["other_skills"].items())
        expectation = "発火する" if expected else "発火しない"
        rate = f" ({case['rate']:.1%})" if case["rate"] is not None else ""
        print(f"{case['id']} | {expectation} | {case['triggered']}/{case['valid']}{rate} | "
              f"{case['errors']} | {labels[case['status']]} | {others or 'なし'}")

    positive = summary["should_trigger"]
    negative = summary["should_not_trigger"]
    print(f"発火すべき: 合格 {positive['passed']}/{positive['total']}、"
          f"発火させない: 合格 {negative['passed']}/{negative['total']}、判定不能 {summary['errors']}")
    return summary


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="CLI の新規セッションでスキルの発火率を測る")
    parser.add_argument("skill_dir", type=Path, metavar="スキルディレクトリ")
    parser.add_argument("--cli", choices=("claude", "codex"), default="claude", help="使用する CLI（既定: claude）")
    parser.add_argument("--runs", type=positive_int, default=3, help="ケースごとの実行回数（既定: 3）")
    parser.add_argument("--ids", type=parse_ids, help="対象ケースの ID をカンマ区切りで指定")
    parser.add_argument("--parallel", type=positive_int, default=4, help="同時実行数の上限（既定: 4）")
    parser.add_argument("--timeout", type=positive_int, default=300, help="1回の制限時間（秒、既定: 300）")
    parser.add_argument("--workdir", type=Path, help="作業ディレクトリ（省略時は一時ディレクトリを作成）")
    parser.add_argument("-o", type=Path, metavar="結果.json", help="集計結果を JSON で保存")
    args = parser.parse_args(argv)

    try:
        skill, cases = load_cases(args.skill_dir.resolve(), args.ids)
        workdir = args.workdir.resolve() if args.workdir is not None else None
        if workdir is not None and workdir.exists() and not workdir.is_dir():
            raise ValueError(f"作業ディレクトリを指定してください: {workdir}")
        executable = find_cli(args.cli)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if executable is None:
        print(f"ERROR  {args.cli} が見つかりません", file=sys.stderr)
        return 3

    try:
        if workdir is None:
            workdir = Path(tempfile.mkdtemp(prefix="trigger-eval-"))
        print(f"作業ディレクトリ: {workdir}", flush=True)
        (workdir / "logs").mkdir(parents=True, exist_ok=True)

        with ThreadPoolExecutor(max_workers=args.parallel) as pool:
            jobs_by_case = [
                [pool.submit(run_once, executable, args.cli, workdir, args.timeout, case, number)
                 for number in range(1, args.runs + 1)]
                for case in cases
            ]
            results = [summarize_case(case, [job.result() for job in jobs], skill)
                       for case, jobs in zip(cases, jobs_by_case)]

        summary = print_results(results)
        if args.o is not None:
            report = {"cases": results, "summary": summary, "cli": args.cli,
                      "skill": skill, "workdir": str(workdir)}
            args.o.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"ERROR  作業ディレクトリまたは結果ファイルに書き込めません（{exc}）", file=sys.stderr)
        return 1
    return 0 if all(case["status"] == "pass" for case in results) else 1


if __name__ == "__main__":
    sys.exit(main())
