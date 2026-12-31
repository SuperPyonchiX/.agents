"""Notion REST API の共通処理。notion_page.py / notion_query.py から import される。

単体では実行しない。トークンは環境変数 NOTION_TOKEN から読む。
"""
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request

# Windows の既定コンソールは cp932 で、絵文字や一部記号を print した瞬間に
# UnicodeEncodeError で落ちる。出力は常に UTF-8 に固定する。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

API_BASE = "https://api.notion.com"
NOTION_VERSION = "2025-09-03"

TOKEN_GUIDE = """NOTION_TOKEN が設定されていません。次の手順で設定してください。
1. https://www.notion.so/profile/integrations でインテグレーションを作成し、トークンを発行する
2. Notion 側で対象ページ / データベースの「接続」にそのインテグレーションを追加する
3. 環境変数 NOTION_TOKEN に設定する（PowerShell の例）
   [Environment]::SetEnvironmentVariable('NOTION_TOKEN', 'ntn_xxxx', 'User')
   設定後はシェルを開き直す"""


class ApiExit(SystemExit):
    """終了コード1。unknown=True は、書き込みが届いたかどうか分からない失敗（切断・時間切れ・5xx）。"""

    def __init__(self, unknown):
        super().__init__(1)
        self.unknown = unknown


def get_token():
    token = os.environ.get("NOTION_TOKEN", "").strip()
    if not token:
        print(TOKEN_GUIDE, file=sys.stderr)
        sys.exit(2)
    return token


def request(method, path, payload=None, version=None):
    """API を1回呼び、レスポンス JSON を返す。429 は Retry-After に従い最大2回リトライ。

    version を渡すとその Notion-Version で呼ぶ（Markdown エンドポイント用。既定は NOTION_VERSION）。

    失敗時はエラー内容を stderr に出して終了コード1で止まる。
    """
    token = get_token()
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": "Bearer " + token,
        "Notion-Version": version or NOTION_VERSION,
        "Content-Type": "application/json",
    }
    for attempt in range(3):
        req = urllib.request.Request(API_BASE + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            if e.code == 429 and attempt < 2:
                time.sleep(float(e.headers.get("Retry-After", "2")))
                continue
            print("API error {}: {}".format(e.code, body), file=sys.stderr)
            raise ApiExit(e.code >= 500) from None
        except (OSError, http.client.HTTPException) as e:  # URLError・切断・時間切れ
            print("接続エラー: {}".format(getattr(e, "reason", None) or repr(e)), file=sys.stderr)
            raise ApiExit(True) from None


def ds_id(value):
    """`env:変数名` なら環境変数から読む（PC ごとに保存先を変える・使わない PC では設定しない）。"""
    if value and value.startswith("env:"):
        name = value[4:]
        v = os.environ.get(name, "").strip()
        if not v:
            print("ERROR: 環境変数 {} が設定されていません（この PC では保存先が決まっていない）".format(name), file=sys.stderr)
            sys.exit(2)
        return v
    return value


def load_json_arg(value, expect_type):
    """引数が JSON リテラルならパースし、そうでなければファイルパスとして読む。"""
    text = value
    stripped = value.lstrip()
    if not (stripped.startswith("{") or stripped.startswith("[")):
        try:
            with open(value, encoding="utf-8-sig") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as e:
            print("ファイルを読めません（UTF-8 で保存する）: {}".format(e), file=sys.stderr)
            sys.exit(2)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as e:
        print("JSON のパースに失敗: {}".format(e), file=sys.stderr)
        sys.exit(2)
    if not isinstance(obj, expect_type):
        print("JSON の型が不正です（期待: {}）".format(expect_type.__name__), file=sys.stderr)
        sys.exit(2)
    return obj
