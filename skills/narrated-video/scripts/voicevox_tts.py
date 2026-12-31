#!/usr/bin/env python3
"""VOICEVOX エンジンでシーンごとのナレーション音声（wav）を作り、尺を計ってマニフェストに書く。

使い方:
  python voicevox_tts.py --list-speakers [--host URL]
  python voicevox_tts.py <scenes.json> --out <public/narration> --manifest <src/narration.json>
                         [--only s01,s03] [--host URL]

scenes.json の形:
  {
    "speaker": 3,               # VOICEVOX の style id（--list-speakers で調べる）
    "speedScale": 1.1,          # 任意。話速（既定 1.0）
    "pauseAfter": 0.4,          # 任意。各シーンの後ろに足す無音の秒数（既定 0.4）
    "scenes": [ {"id": "s01", "text": "読み上げる文（英単語はカタカナで）",
                 "subtitle": "字幕に出す文（任意。省略時は text）"}, ... ]
  }

出力:
  <out>/<id>.wav              シーンごとの音声。話者・速さ・文が前回と同じシーンは使い回す
  <manifest>                  {"credit": "VOICEVOX:<キャラ名>", "speaker": ..,
                               "scenes": [{"id", "text", "subtitle", "file", "seconds"}], "total_seconds": ..}
                              file は Remotion の staticFile() に渡す public/ からの相対パス

--only に書いたシーンは、前回と同じでも作り直す。
途中で失敗しても、作れたシーンは <out>/_done.json に控えてあるので、同じコマンドで続きから作れる。

終了コード: 0 = 作った / 1 = エンジンに接続できない / 2 = 引数・入力の誤り / 3 = 合成に失敗
依存: 標準ライブラリのみ（VOICEVOX エンジンを別途起動しておく。既定 http://127.0.0.1:50021）
"""
import argparse
import http.client
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import narration_io  # noqa: E402
from narration_io import SynthError  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def call(host, path, params=None, body=None, timeout=120):
    url = host.rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST" if data is not None or params else "GET",
                                 headers={"Content-Type": "application/json"})
    if path in ("/speakers", "/version"):
        req.method = "GET"
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
        raise SynthError(f"{type(e).__name__}: {e}")


def speakers(host):
    return json.loads(call(host, "/speakers", timeout=10))


def style_name(host, style_id):
    for sp in speakers(host):
        for st in sp.get("styles", []):
            if st.get("id") == style_id:
                return sp["name"], st.get("name", "")
    return None, None


def synth(host, text, style_id, speed, pause):
    query = json.loads(call(host, "/audio_query", {"text": text, "speaker": style_id}))
    query["speedScale"] = speed
    query["postPhonemeLength"] = pause
    return call(host, "/synthesis", {"speaker": style_id}, query)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scenes", nargs="?")
    p.add_argument("--out")
    p.add_argument("--manifest")
    p.add_argument("--only")
    p.add_argument("--host", default="http://127.0.0.1:50021")
    p.add_argument("--list-speakers", action="store_true")
    a = p.parse_args()

    try:
        call(a.host, "/version", timeout=5)
    except SynthError as e:
        print(f"ERROR  VOICEVOX エンジンに接続できない（{a.host}）: {e}\n"
              "       VOICEVOX アプリを起動するか、vv-engine/run.exe を起動してから再実行する")
        return 1

    if a.list_speakers:
        for sp in speakers(a.host):
            styles = ", ".join(f"{st['id']}:{st['name']}" for st in sp.get("styles", []))
            print(f"{sp['name']}  [{styles}]")
        return 0

    if not (a.scenes and a.out and a.manifest):
        print("ERROR  scenes.json・--out・--manifest を指定する（または --list-speakers）")
        return 2
    try:
        cfg, only = narration_io.load_scenes(a.scenes, a.only)
        style_id = int(cfg["speaker"])
        speed, pause = float(cfg.get("speedScale", 1.0)), float(cfg.get("pauseAfter", 0.4))
    except (ValueError, KeyError, TypeError) as e:
        print(f"ERROR  scenes.json が読めない: {type(e).__name__}: {e}")
        return 2
    name, style = style_name(a.host, style_id)
    if name is None:
        print(f"ERROR  speaker {style_id} がエンジンに無い。--list-speakers で調べる")
        return 2
    try:
        made = narration_io.make(
            cfg["scenes"], only, a.out, a.manifest, f"VOICEVOX:{name}", {"id": style_id, "name": name, "style": style},
            lambda s: ["voicevox", style_id, speed, pause, s["text"]],
            lambda s: synth(a.host, s["text"], style_id, speed, pause),
            lambda s: s.get("subtitle") or s["text"])
    except SynthError as e:
        print(f"ERROR  合成に失敗: {e}\n       作れたシーンは残っている。同じコマンドで続きから作る")
        return 3
    print(f"合計 {made['total_seconds']:.2f} 秒 / {len(made['scenes'])} シーン / クレジット表記「{made['credit']}」")
    return 0


if __name__ == "__main__":
    sys.exit(main())
