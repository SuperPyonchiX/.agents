"""gemini_tts.py・voicevox_tts.py の共通部分（scenes.json の読み込み、作った音声の使い回し、narration.json の書き出し）と、
public/ からの相対パスの計算。単独では実行しない。"""
import hashlib
import json
import os
import wave


class SynthError(Exception):
    """1シーンの合成に失敗した（終了コード 3）"""


def rel_to_public(path):
    """Remotion の staticFile() に渡す、public/ からの相対パス"""
    norm = os.path.abspath(path).replace("\\", "/")
    _, found, tail = norm.rpartition("/public/")
    return tail if found else os.path.basename(norm)


def read_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_scenes(path, only):
    """scenes.json の中身と、--only の id の集合を返す。誤りは ValueError か KeyError"""
    try:
        cfg = read_json(path)
    except OSError as e:
        raise ValueError(str(e))
    ids = [s["id"] for s in cfg["scenes"]]
    if not ids:
        raise ValueError("scenes が空")
    if not all(str(s.get("text", "")).strip() for s in cfg["scenes"]):
        raise ValueError("text が空のシーンがある")
    if len(ids) != len(set(ids)):
        raise ValueError("id が重複している")
    chosen = {x.strip() for x in (only or "").split(",") if x.strip()}
    if chosen - set(ids):
        raise ValueError(f"--only に scenes.json に無い id がある: {sorted(chosen - set(ids))}")
    return cfg, chosen


def make(scenes, only, out, manifest, credit, speaker, recipe, synth, subtitle):
    """シーンごとに <out>/<id>.wav を作り、narration.json を書いて、その中身を返す。

    recipe(s): 音声の中身を決めるもの（声・速さ・文など）。前回と同じで wav があれば使い回す。only の id は必ず作り直す
    synth(s): wav ファイルの中身を bytes で返す。失敗は SynthError
    1シーンできるごとに <out>/_done.json に控えるので、途中で失敗しても、同じコマンドで続きから作れる
    """
    os.makedirs(out, exist_ok=True)
    done_path = os.path.join(out, "_done.json")

    def key(s):
        return hashlib.sha1(json.dumps(recipe(s), ensure_ascii=False).encode("utf-8")).hexdigest()[:12]

    if os.path.isfile(done_path):
        done = read_json(done_path)
    else:  # 控えが無いのは、控えを書く前の版で作った音声。話者と文が同じなら使い回す
        old = read_json(manifest) if os.path.isfile(manifest) else {}
        texts = {r["id"]: r["text"] for r in old.get("scenes", [])} if old.get("speaker") == speaker else {}
        done = {s["id"]: key(s) for s in scenes if texts.get(s["id"]) == s["text"]}
    rows = []
    for s in scenes:
        wav = os.path.join(out, f"{s['id']}.wav")
        reuse = s["id"] not in only and done.get(s["id"]) == key(s) and os.path.isfile(wav)
        if not reuse:
            data = synth(s)
            with open(wav + ".tmp", "wb") as f:
                f.write(data)
            os.replace(wav + ".tmp", wav)
            done[s["id"]] = key(s)
            write_json(done_path, done)
        with wave.open(wav, "rb") as w:
            seconds = round(w.getnframes() / float(w.getframerate()), 3)
        rows.append({"id": s["id"], "text": s["text"], "subtitle": subtitle(s),
                     "file": rel_to_public(wav), "seconds": seconds})
        print(f"{'SKIP' if reuse else 'OK':<6} {s['id']}  {seconds:6.2f} 秒  "
              + ("前回と同じなので使い回す" if reuse else s["text"][:30]))
    data = {"credit": credit, "speaker": speaker, "scenes": rows,
            "total_seconds": round(sum(r["seconds"] for r in rows), 3)}
    write_json(manifest, data)
    return data
