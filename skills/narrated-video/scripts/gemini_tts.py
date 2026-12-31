#!/usr/bin/env python3
"""Gemini TTS（Interactions API）でシーンごとのナレーション音声（wav）を作り、尺を計ってマニフェストに書く。

voicevox_tts.py と同じ形の narration.json を書くので、後工程（timeline.py・雛形）はエンジンを問わない。

使い方:
  python gemini_tts.py <scenes.json> --out <public/narration> --manifest <src/narration.json>
                       [--only s01,s03] [--model gemini-3.8-flash-tts]

scenes.json の形:
  {
    "engine": "gemini",
    "voice": "Puck",                 # 既定ボイス（references/gemini-tts.md の一覧から選ぶ）
    "style": "明るく元気に、テンポよく",  # 任意。全シーン共通の話し方
    "pauseAfter": 0.3,               # 任意。各シーンの後ろに足す無音の秒数（既定 0.3）
    "scenes": [ {"id": "s01", "text": "読み上げる文（<short pause> などのタグ可）",
                 "subtitle": "字幕に出す文（任意。省略時は text からタグを除いたもの）",
                 "style": "ここだけ驚いた感じで（任意。共通の style を上書き）",
                 "voice": "Kore（任意。このシーンだけ別の声にする）"}, ... ]
  }

出力:
  <out>/<id>.wav    シーンごとの音声（24kHz・モノラル・16bit）。声・話し方・文が前回と同じシーンは使い回す
  <manifest>        {"credit": "", "speaker": {"engine": "gemini", "model", "voice"},
                     "scenes": [{"id", "text", "subtitle", "file", "seconds"}], "total_seconds": ..}

--only に書いたシーンは、前回と同じでも作り直す（抑揚が気に入らないとき）。
途中で失敗しても、作れたシーンは <out>/_done.json に控えてあるので、同じコマンドで続きから作れる。
時間切れ・切断・429・5xx は待って再試行する。

API キーは環境変数 GEMINI_API_KEY（無ければ GOOGLE_API_KEY）から読む。台本の文章は Google に送られる。

終了コード: 0 = 作った / 1 = API キーが無い・認証に失敗 / 2 = 引数・入力の誤り / 3 = 合成に失敗
依存: 標準ライブラリのみ
"""
import argparse
import base64
import http.client
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import narration_io  # noqa: E402
from narration_io import SynthError  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
RATE = 24000
TAG = re.compile(r"<[^<>]{1,30}>|\|[^|]{1,30}\|")


class AuthError(Exception):
    pass


def request(key, model, voice, text, style, retries=4):
    content = {"type": "text", "text": text}
    if style:
        content["annotations"] = [{"type": "speech_metadata", "style": style}]
    body = {
        "model": model,
        "input": [{"type": "user_input", "content": [content]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }
    req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST", headers={
        "x-goog-api-key": key, "Content-Type": "application/json"})
    wait = 5
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            reason, detail = f"HTTP {e.code}", e.read().decode("utf-8", "replace")[:500]
            if e.code in (401, 403) or "API key not valid" in detail:
                raise AuthError(f"{reason}: {detail}")
            if e.code not in (429, 500, 502, 503, 504):
                raise SynthError(f"{reason}: {detail}")
        except (OSError, http.client.HTTPException, ValueError) as e:  # 時間切れ・切断・途中で切れた応答
            reason, detail = type(e).__name__, str(e)
        if attempt < retries:
            print(f"WAIT   {reason}。{wait} 秒待って再試行する")
            time.sleep(wait)
            wait *= 2
    raise SynthError(f"{retries + 1} 回試しても通らない。{reason}: {detail}")


def extract_audio(resp):
    audio = None
    for step in resp.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for c in step.get("content", []):
            if c.get("type") == "audio" and c.get("data"):
                audio = c
    if audio is None:
        raise SynthError("応答に音声が無い: " + json.dumps(resp, ensure_ascii=False)[:300])
    raw = base64.b64decode(audio["data"])
    if raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw), "rb") as w:
            return w.readframes(w.getnframes()), w.getframerate(), w.getnchannels(), w.getsampwidth()
    return raw, int(audio.get("sample_rate") or RATE), 1, 2  # ヘッダなしの L16


def to_wav(pcm, rate, channels, width, pause):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(pcm + b"\x00" * (int(rate * pause) * channels * width))
    return out.getvalue()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scenes")
    p.add_argument("--out", required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--only")
    p.add_argument("--model", default="gemini-3.8-flash-tts")
    a = p.parse_args()

    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        print("ERROR  環境変数 GEMINI_API_KEY が無い。references/gemini-tts.md の「API キー」に従って設定する")
        return 1
    try:
        cfg, only = narration_io.load_scenes(a.scenes, a.only)
        voice = str(cfg["voice"])
        pause = float(cfg.get("pauseAfter", 0.3))
    except (ValueError, KeyError, TypeError) as e:
        print(f"ERROR  scenes.json が読めない: {type(e).__name__}: {e}")
        return 2

    def recipe(s):
        return ["gemini", a.model, s.get("voice", voice), s.get("style") or cfg.get("style", ""), pause, s["text"]]

    def synth(s):
        _, model, name, style, _, text = recipe(s)
        return to_wav(*extract_audio(request(key, model, name, text, style)), pause)

    try:
        made = narration_io.make(
            cfg["scenes"], only, a.out, a.manifest, "", {"engine": "gemini", "model": a.model, "voice": voice}, recipe, synth,
            lambda s: s.get("subtitle") or re.sub(r"\s+", " ", TAG.sub("", s["text"])).strip())
    except AuthError as e:
        print(f"ERROR  認証に失敗（API キーを確かめる）: {e}")
        return 1
    except SynthError as e:
        print(f"ERROR  合成に失敗: {e}\n       作れたシーンは残っている。同じコマンドで続きから作る")
        return 3
    print(f"合計 {made['total_seconds']:.2f} 秒 / {len(made['scenes'])} シーン / モデル {a.model} / ボイス {voice}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
