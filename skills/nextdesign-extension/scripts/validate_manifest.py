#!/usr/bin/env python3
"""Next Design 拡張機能の manifest.json と、そこから呼ばれる C# のハンドラを検査する。

使い方:
    python scripts/validate_manifest.py <拡張機能ディレクトリ> --nd-version 3|4|5
                                        [--publish-dir <DLL の publish 出力>]

方式は manifest.json の main で判定する。
    main が .cs  → スクリプト方式。<拡張機能ディレクトリ> は配置するディレクトリそのもの。
                   ハンドラは main と、そこから #load したファイルから探す
    main が .dll → DLL 方式。<拡張機能ディレクトリ> は .csproj のあるプロジェクトディレクトリ。
                   ハンドラは csproj がコンパイルする .cs（リンクした共有ソースを含む）のうち、
                   IExtension を実装したクラスから探す。DLL 本体・画像・locale は --publish-dir を
                   渡したときに、配置する中身として検査する

終了コード:
    0  合格（WARN のみなら合格。内容は表示する）
    1  ERROR あり
    2  引数誤り、またはディレクトリが存在しない

ERROR は、公式マニュアルとスキーマに照らして誤りと言えるもの。WARN は、公式の一覧に無いキーや
イベント名のように、版が上がれば正しくなりうるもの。どちらも Next Design は黙って無視するか、
起動しなくなるだけで、原因を教えてくれない。

見ないもの（ビルドと実機の確認に残る）:
  - C# の構文とコンパイル可否（スクリプトは Next Design の上でしか分からない。DLL は dotnet publish が見る）
  - API メンバーの実在（バージョン別のリファレンスを読むこと）
  - クラス名・ビュー定義名・本体のリボン ID が、対象のプロファイルや版にあるか

依存は標準ライブラリのみ。引数で受け取ったパスだけで動く。
"""

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# Windows のコンソールは既定が cp932 のことがあり、日本語の指摘が文字化けする
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# --- 公式マニュアルの一覧（2026-12 に V3.x・V4.x・V5.x を確認。references/manifest-spec.md にも同じ内容がある） ---

TOP_KEYS = {"$schema", "name", "displayName", "description", "icon", "version", "publisher", "license",
            "homepage", "categories", "env", "runtime", "main", "lifecycle", "extensionPoints"}
PROFILE_KEYS = {3: {"baseprofile"}, 4: {"baseProfile", "baseProfiles"}, 5: {"baseProfile", "baseProfiles"}}
PYTHON_KEYS = {"onActivate", "onDeactivate"}  # V5.x の Python スクリプト方式だけのキー
POINT_KEYS = {"ribbon", "commands", "events", "commandGroups"}

BASE_KEYS = {"id", "label", "description", "orderBefore", "orderAfter", "visible"}
# 制御の種類: 固有のキー、必須のキー、中に置ける種類
CONTROLS = {
    "Button": ({"isChecked", "imageSmall", "imageLarge", "command"}, ("label", "command"), ()),
    "CheckBox": ({"isChecked"}, ("label", "isChecked"), ()),
    "Separator": (set(), (), ()),
    "ButtonGroup": ({"controls"}, (), ("Button", "Separator")),
    "StackPanel": ({"controls"}, (), ("Button", "SplitButton", "CheckBox")),
    "Menu": ({"imageLarge", "controls"}, ("label",), ("Button", "Separator")),
    "SplitButton": ({"isChecked", "imageSmall", "imageLarge", "command", "controls"}, ("label", "command"), ("Menu",)),
}
CONTROL_KEYS = BASE_KEYS | {"type", "isEnabled"}.union(*(c[0] for c in CONTROLS.values()))
STACK_MAX = 3

COMMAND_KEYS = {"id", "title", "description", "group", "execFunc", "canExecWhen", "canExecFunc"}
WHEN_KEYS = {"uiState", "profiles", "metamodels", "viewDefinitions"}
UI_STATES = {"Always", "ProjectOpened", "ModelSelected", "ModelSelectedInEditor"}

# イベントの領域: 書き方（dict か list）、絞り込みのキー、イベント名
EVENTS = {
    "application": (dict, None, {"onAfterStart", "onBeforeQuit"}),
    "commands": (list, "commandId", {"onBeforeExecute", "onAfterExecute"}),
    "project": (dict, None, {"onAfterNew", "onBeforeOpen", "onAfterOpen", "onBeforeSave", "onAfterSave",
                             "onBeforeClose", "onAfterClose", "onBeforeReload", "onAfterReload",
                             "onAfterModelUnitLoad"}),
    "models": (list, "class", {"onBeforeNew", "onAfterNew", "onFieldChanged", "onBeforeDelete",
                               "onBeforeChangeOwner", "onAfterChangeOwner", "onBeforeChangeOrder",
                               "onAfterChangeOrder", "onBeforeNewRelation", "onAfterNewRelation", "onValidate",
                               "onError", "onSelectionChanged", "onModelEdited", "onUndoRedo"}),
    "editors": (list, "viewDefinition", {"onShow", "onHide", "onSelectionChanged"}),
    "pages": (dict, None, {"onBeforeChange", "onAfterChange"}),
    "navigators": (list, "navigator", {"onShow", "onHide", "onSelectionChanged"}),
    "informations": (list, "information", {"onShow", "onHide", "onSelectionChanged", "onDoubleClick"}),
}
V5_EVENTS = {"project": {"onAfterAutoLoad"}}
FILTER_VALUES = {
    "navigator": {"*", "Model", "ProductLine", "Scm", "Project", "Profile"},
    "information": {"*", "Error", "SearchResult", "Output"},
}

# ハンドラの種類: 戻り値、引数の型
SIGNATURES = {
    "コマンド": ("void", ("ICommandContext", "ICommandParams")),
    "イベント": ("void", ("IEventContext", "IEventParams")),
    "有効条件": ("bool", ("ICommandContext", "ICommandParams")),
}

# DLL の入口になるクラスの親。ExtensionBase は、拡張ポイントを C# で定義する公式ライブラリ
# NextDesign.Desktop.ExtensionPoints のもの（この方式の manifest.json には extensionPoints が無い）
ENTRY_BASES = {"IExtension", "ExtensionBase"}

# スクリプトで using を書き忘れやすい標準ライブラリの型。DLL はビルドが見る
USINGS = {
    "System": "Exception|Math|DateTime|TimeSpan|Environment|Guid|Convert|Func|Action|Tuple|StringComparison",
    "System.Collections.Generic": "List|Dictionary|HashSet|IEnumerable|IList|KeyValuePair|Queue|Stack",
    "System.IO": "File|Directory|Path|FileInfo|DirectoryInfo|StreamReader|StreamWriter|FileStream|MemoryStream",
    "System.Text": "StringBuilder|Encoding|UTF8Encoding",
    "System.Text.RegularExpressions": "Regex|Match|MatchCollection",
    "System.Diagnostics": "Process|ProcessStartInfo|Stopwatch",
    "System.Threading.Tasks": "Task",
}
LINQ_CALL = re.compile(r"\.(?:Select|SelectMany|Where|First|FirstOrDefault|Any|All|OrderBy|GroupBy|ToList"
                       r"|ToDictionary|OfType|Cast)\s*[(<]")


class Report:
    def __init__(self):
        self.errors = []
        self.warns = []

    def error(self, where, msg):
        self.errors.append((where, msg))

    def warn(self, where, msg):
        self.warns.append((where, msg))

    def dump(self):
        for where, msg in self.errors:
            print("ERROR  {}: {}".format(where, msg))
        for where, msg in self.warns:
            print("WARN   {}: {}".format(where, msg))
        print("ERROR {} 件 / WARN {} 件".format(len(self.errors), len(self.warns)))


# --- 綴りと型の検査 ---

def distance(a, b):
    """1文字の挿入・削除・置き換えと、隣どうしの入れ替えを1回と数えた、2つの語の違い。"""
    rows = [list(range(len(b) + 1))]
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            row.append(min(rows[-1][j] + 1, row[-1] + 1, rows[-1][j - 1] + (ca != cb)))
            if i > 1 and j > 1 and ca == b[j - 2] and cb == a[i - 2]:
                row[j] = min(row[j], rows[-2][j - 2] + 1)
        rows.append(row)
    return rows[-1][-1]


def check_word(word, known, where, what, rep):
    """一覧に無い語を報告する。1〜2文字の違いは綴り違いとして ERROR、ほかは WARN。"""
    if word in known:
        return
    for right in sorted(known):
        if right.lower() == word.lower():
            rep.warn(where, "{} '{}' の公式の綴りは '{}'（大文字と小文字は区別される）".format(what, word, right))
            return
        if distance(word, right) <= (1 if len(right) < 8 else 2):
            rep.error(where, "{} '{}' は '{}' の綴り違い。書いても無視される".format(what, word, right))
            return
    rep.warn(where, "{} '{}' は公式の一覧に無い。該当バージョンのページで確かめる（一覧: {}）".format(
        what, word, " / ".join(sorted(known))))


def check_keys(obj, known, where, rep):
    for key in obj:
        check_word(key, known, where, "キー", rep)


def is_type(value, kind, where, rep):
    """value が kind か。違えば ERROR にして False を返す。"""
    if isinstance(value, kind):
        return True
    names = {dict: "オブジェクト { … } ", list: "配列 [ … ] ", str: "文字列"}
    rep.error(where, "{}で書く".format(names[kind]))
    return False


def text_of(obj, key, where, rep):
    """文字列のキーを読む。無ければ空文字、文字列でなければ ERROR にして空文字を返す。"""
    if key not in obj:
        return ""
    return obj[key] if is_type(obj[key], str, "{}.{}".format(where, key), rep) else ""


# --- JSON ---

def read_json(path, label, rep):
    """JSON を読む。// と /* */ のコメントは許す（公式サンプルの manifest.json にもある）。"""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        rep.error(label, "UTF-8 で読めない。UTF-8 で保存し直すこと")
        return None
    # 行と列がずれないよう、コメントは同じ長さの空白にする
    text = re.sub(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/',
                  lambda m: m.group() if m.group()[0] == '"' else re.sub(r"[^\n]", " ", m.group()),
                  text, flags=re.S)

    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                rep.error(label, "同じキー '{}' が1つのオブジェクトに2回ある。片方は読まれない".format(key))
            obj[key] = value
        return obj

    try:
        data = json.loads(text, object_pairs_hook=unique)
    except json.JSONDecodeError as e:
        rep.error(label, "JSON として不正 (行 {} 列 {}): {}".format(e.lineno, e.colno, e.msg))
        return None
    return data if is_type(data, dict, label, rep) else None


def strings_in(value):
    """JSON の中の文字列をすべて返す。"""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for v in (value.values() if isinstance(value, dict) else value):
            yield from strings_in(v)


def check_locale(data, ext_dir, rep):
    """label などの %名前% が、ロケールファイルにあるか。"""
    used = sorted({s[1:-1] for s in strings_in(data) if re.fullmatch(r"%[^%\s]+%", s)})
    if not used:
        return
    files = sorted(ext_dir.glob("locale.*.json"))
    if not files:
        rep.warn("manifest.json", "%名前% を使っているが locale.*.json が無い。%名前% がそのまま画面に出る")
    for path in files:
        locale = read_json(path, path.name, rep)
        if locale is None:
            continue
        table = locale.get("resourceStrings")
        if not isinstance(table, dict):
            rep.warn(path.name, '文字列は "resourceStrings": { "名前": "表示" } に書く')
            continue
        missing = [name for name in used if name not in table]
        if missing:
            rep.warn(path.name, "{} が無い。%名前% がそのまま画面に出る".format(" / ".join(missing)))


# --- manifest.json の中身 ---

def check_definition(data, ext_dir, nd_version, rep):
    """トップレベルのキー。"""
    where = "manifest.json"
    for key in ("name", "main", "lifecycle"):
        if key not in data:
            rep.error(where, "必須キー '{}' が無い".format(key))
        elif is_type(data[key], str, key, rep) and not data[key].strip():
            rep.error(where, "必須キー '{}' が空".format(key))

    profile = PROFILE_KEYS[nd_version]
    known = TOP_KEYS | profile
    for key in data:
        if key in known:
            continue
        if key in PYTHON_KEYS:
            rep.error(where, "'{}' は V5.x の Python スクリプト方式だけのキー。C# では DLL の Activate / Deactivate に書く".format(key))
        elif key.lower() in ("baseprofile", "baseprofiles"):
            # 公式のスキーマとサンプルには V4 以降でも baseprofile が残っているので、そちらは言い切らない
            report = rep.warn if key == "baseprofile" else rep.error
            report(where, "V{}.x のプロファイル指定は {}。'{}' は公式の一覧に無い".format(
                nd_version, " か ".join(sorted(profile)), key))
        else:
            check_word(key, known, where, "キー", rep)

    lifecycle = data.get("lifecycle")
    if isinstance(lifecycle, str) and lifecycle and lifecycle not in ("application", "project"):
        rep.error(where, "lifecycle は application か project。'{}' は不正".format(lifecycle))
    used = [k for k in data if k.lower() in ("baseprofile", "baseprofiles")]
    if lifecycle == "application" and used:
        rep.warn(where, "{} は lifecycle が project のときだけ効く".format(" / ".join(used)))
    for key in {"baseprofile", "baseProfile"} & set(data):
        is_type(data[key], str, key, rep)
    if "baseProfiles" in data and is_type(data["baseProfiles"], list, "baseProfiles", rep):
        for i, item in enumerate(data["baseProfiles"]):
            if not (isinstance(item, dict) and isinstance(item.get("name"), str)):
                rep.error("baseProfiles[{}]".format(i), '{ "name": "プロファイル名", "version": "[1.0,2.0)" } の形で書く')

    main = data.get("main")
    if isinstance(main, str) and main:
        if main.endswith(".cs"):
            if not (ext_dir / main).is_file():
                rep.error(where, "main が指す '{}' が存在しない".format(main))
        elif main.endswith(".dll"):
            if not list(ext_dir.glob("*.csproj")):
                rep.error(where, "main が DLL だが {} に .csproj が無い。DLL 方式ではプロジェクトディレクトリを渡す".format(ext_dir))
        else:
            rep.error(where, "main が '{}'。C# スクリプト (.cs) か DLL (.dll) を指定する".format(main))


class Ribbon:
    """リボンを辿り、あとで突き合わせるものを集める。"""

    def __init__(self, name, rep):
        self.prefix = name + "." if name else ""
        self.rep = rep
        self.ids = {}       # id → 最初に出た場所
        self.commands = []  # (コマンド id, 場所)
        self.images = []    # (パス, 場所)
        self.orders = []    # (相手の id, 場所)

    def element(self, obj, where, known, label_required):
        """タブ・グループ・制御に共通の検査。オブジェクトでなければ False。"""
        if not is_type(obj, dict, where, self.rep):
            return False
        check_keys(obj, known, where, self.rep)
        rid = text_of(obj, "id", where, self.rep)
        if obj.get("id") in (None, ""):
            self.rep.error(where, "id が無い。リボンの要素には必須")
        elif rid in self.ids:
            self.rep.error(where, "id '{}' が {} と重複している".format(rid, self.ids[rid]))
        elif rid:
            self.ids[rid] = where
        # 既存の要素に足すとき（自分の接頭辞でない id）は label を省ける
        if label_required and not text_of(obj, "label", where, self.rep) and rid.startswith(self.prefix):
            self.rep.error(where, "label が無い")
        if "visible" in obj and obj["visible"] not in ("true", "false"):
            self.rep.error(where, 'visible は文字列の "true" か "false" で書く')
        for key in ("orderBefore", "orderAfter"):
            if text_of(obj, key, where, self.rep):
                self.orders.append((obj[key], "{}.{}".format(where, key)))
        return True

    def children(self, obj, key, where):
        """子の配列を (要素, 場所) で返す。無い・空なら WARN。"""
        items = obj.get(key)
        here = "{}.{}".format(where, key)
        if items is None or items == []:
            self.rep.warn(where, "{} が無いか空。何も表示されない".format(key))
            return []
        if not is_type(items, list, here, self.rep):
            return []
        return [(item, "{}[{}]".format(here, i)) for i, item in enumerate(items)]

    def walk(self, ribbon):
        if not is_type(ribbon, dict, "ribbon", self.rep):
            return
        check_keys(ribbon, {"tabs"}, "ribbon", self.rep)
        for tab, tab_at in self.children(ribbon, "tabs", "ribbon"):
            if not self.element(tab, tab_at, BASE_KEYS | {"groups"}, True):
                continue
            for group, group_at in self.children(tab, "groups", tab_at):
                if not self.element(group, group_at, BASE_KEYS | {"controls"}, True):
                    continue
                for control, at in self.children(group, "controls", group_at):
                    self.control(control, at, None)

    def control(self, obj, where, parent):
        if not is_type(obj, dict, where, self.rep):
            return
        kind = text_of(obj, "type", where, self.rep)
        spec = CONTROLS.get(kind)
        if spec is None:
            same = [k for k in CONTROLS if k.lower() == kind.lower()]
            if same:  # 綴りは指摘し、種類は合っているものとして続ける
                self.rep.warn(where, "type '{}' の公式の綴りは '{}'".format(kind, same[0]))
                kind, spec = same[0], CONTROLS[same[0]]
            else:
                self.rep.error(where, "type {}。使えるのは {}".format(
                    "'{}' は無い種類".format(kind) if kind else "が無い", " / ".join(CONTROLS)))
        if not self.element(obj, where, CONTROL_KEYS, False) or spec is None:
            return
        own, required, inside = spec
        extra = [k for k in obj if k in CONTROL_KEYS and k not in BASE_KEYS | {"type", "isEnabled"} | own]
        if extra:
            self.rep.warn(where, "{} では {} は使われない".format(kind, " / ".join(extra)))
        if parent and kind not in CONTROLS[parent][2]:
            self.rep.error(where, "{} の中に置けるのは {}。{} は置けない".format(
                parent, " / ".join(CONTROLS[parent][2]), kind))

        images = [k for k in ("imageSmall", "imageLarge") if text_of(obj, k, where, self.rep)]
        self.images += [(obj[k], "{}.{}".format(where, k)) for k in images]
        if parent == "StackPanel" and images == ["imageLarge"]:
            self.rep.warn(where, "StackPanel の中の画像は imageSmall に書く")
        for key in required:
            if text_of(obj, key, where, self.rep) or any(k.lower() == key.lower() for k in obj if k != key):
                continue
            if key == "label" and kind == "Button" and parent == "ButtonGroup" and images:
                continue  # 画像だけのボタン
            if str(obj.get("id", "")).startswith(self.prefix):
                self.rep.error(where, "{} に {} が無い".format(kind, key))
        if text_of(obj, "command", where, self.rep):
            self.commands.append((obj["command"], where))

        if inside:
            items = self.children(obj, "controls", where)
            if kind == "StackPanel" and len(items) > STACK_MAX:
                self.rep.error(where, "StackPanel に置けるのは {} つまで。{} つある".format(STACK_MAX, len(items)))
            for child, at in items:
                self.control(child, at, kind)


def check_commands(commands, is_dll, rep):
    """commands を検査し、{コマンド id: 場所} と、要るハンドラ [(関数名, 場所, 種類)] を返す。"""
    ids, handlers = {}, []
    if not is_type(commands, list, "commands", rep):
        return ids, handlers
    for i, cmd in enumerate(commands):
        where = "commands[{}]".format(i)
        if not is_type(cmd, dict, where, rep):
            continue
        check_keys(cmd, COMMAND_KEYS, where, rep)
        cid = text_of(cmd, "id", where, rep)
        if not cid:
            rep.error(where, "id が無い")
        elif cid in ids:
            rep.error(where, "コマンド id '{}' が {} と重複している".format(cid, ids[cid]))
        else:
            ids[cid] = where
        if text_of(cmd, "execFunc", where, rep):
            handlers.append((cmd["execFunc"], where + ".execFunc", "コマンド"))
        else:
            rep.error(where, "execFunc が無い")
        if text_of(cmd, "canExecFunc", where, rep):
            if is_dll:
                handlers.append((cmd["canExecFunc"], where + ".canExecFunc", "有効条件"))
            else:
                rep.warn(where, "canExecFunc は DLL 方式でしか評価されない（スクリプトでは常に有効）。canExecWhen で書く")
        when = cmd.get("canExecWhen")
        if when is not None and is_type(when, dict, where + ".canExecWhen", rep):
            check_keys(when, WHEN_KEYS, where + ".canExecWhen", rep)
            for key in WHEN_KEYS & set(when):
                text_of(when, key, where + ".canExecWhen", rep)
            if isinstance(when.get("uiState"), str):
                check_word(when["uiState"], UI_STATES, where + ".canExecWhen", "uiState", rep)
    return ids, handlers


def check_events(events, nd_version, rep):
    """events を検査し、要るハンドラ [(関数名, 場所, 種類)] を返す。"""
    handlers = []
    if not is_type(events, dict, "events", rep):
        return handlers
    for area, entries in events.items():
        where = "events.{}".format(area)
        if area not in EVENTS:
            check_word(area, set(EVENTS), "events", "領域", rep)
            continue
        shape, filter_key, names = EVENTS[area]
        if not is_type(entries, shape, where, rep):
            continue
        later = V5_EVENTS.get(area, set())
        names = names | later if nd_version >= 5 else names
        for i, entry in enumerate(entries if shape is list else [entries]):
            here = "{}[{}]".format(where, i) if shape is list else where
            if not is_type(entry, dict, here, rep):
                continue
            for key, value in entry.items():
                if key == filter_key:
                    if text_of(entry, key, here, rep) and key in FILTER_VALUES:
                        for part in value.split(","):
                            check_word(part.strip(), FILTER_VALUES[key], here, key, rep)
                    continue
                if key in later and key not in names:
                    rep.error(here, "イベント '{}' は V5.x から".format(key))
                    continue
                check_word(key, names | ({filter_key} if filter_key else set()), here, "イベント名", rep)
                if not text_of(entry, key, here, rep):
                    if value == "":
                        rep.warn(here, "'{}' のハンドラ名が空。ほかの定義の購読を外す目的でなければ消す".format(key))
                elif key.startswith("on"):
                    handlers.append((value, "{}.{}".format(here, key), "イベント"))
            if not any(k.lower().startswith("on") for k in entry):
                rep.error(here, "on で始まるイベント名が1つも無い")
    return handlers


def check_points(data, ext_dir, nd_version, rep):
    """拡張ポイントを検査し、要るハンドラと、使っている画像のパスを返す。"""
    points = data.get("extensionPoints")
    if points is None:
        rep.warn("manifest.json", "extensionPoints が無い。ExtensionPoints ライブラリで C# 側に定義していなければ、何も起きない")
        return [], []
    if not is_type(points, dict, "extensionPoints", rep):
        return [], []
    check_keys(points, POINT_KEYS, "extensionPoints", rep)
    is_dll = str(data.get("main", "")).endswith(".dll")
    name = data.get("name") if isinstance(data.get("name"), str) else ""

    ribbon = Ribbon(name, rep)
    if "ribbon" in points:
        ribbon.walk(points["ribbon"])
    command_ids, handlers = check_commands(points.get("commands", []), is_dll, rep)
    if "events" in points:
        handlers += check_events(points["events"], nd_version, rep)

    for used, where in ribbon.commands:
        if used not in command_ids:
            rep.error(where, "command '{}' に対応する commands[].id が無い".format(used))
    unused = sorted(set(command_ids) - {c for c, _ in ribbon.commands})
    if unused:
        rep.warn("commands", "リボンから呼ばれないコマンド: {}。画面からは実行できない".format(" / ".join(unused)))
    for target, where in ribbon.orders:
        if ribbon.prefix and target.startswith(ribbon.prefix) and target not in ribbon.ids:
            rep.error(where, "'{}' という id の要素が無い".format(target))
    foreign = sorted(i for i in [*ribbon.ids, *command_ids] if not i.startswith(ribbon.prefix))
    if ribbon.prefix and foreign:
        rep.warn("extensionPoints", "'{}' で始まらない id: {}。本体の要素に足すのでなければ、ほかの拡張とぶつかる恐れがある".format(
            ribbon.prefix, " / ".join(foreign)))
    for image, where in ribbon.images:
        if not (ext_dir / image).is_file():
            rep.error(where, "画像 '{}' が存在しない".format(image))
        elif not image.lower().endswith(".png"):
            rep.warn(where, "画像 '{}' が PNG でない。公式の指定は PNG".format(image))
    return handlers, [image for image, _ in ribbon.images]


# --- C# のソース ---

def blank_source(source, keep_strings=False):
    """C# のコメントを落とし、文字列と文字リテラルの中身を空にする。

    正規表現でブロックコメントを先に落とすと、行コメント中の "src/*.cs" の "/*" から
    遠くの "*/" までを消してしまう。先頭から1回の走査で区別する。
    """
    out = []
    i, n = 0, len(source)
    while i < n:
        start = i
        if source.startswith("//", i):
            end = source.find("\n", i)
            i = n if end < 0 else end
            continue
        if source.startswith("/*", i):
            end = source.find("*/", i + 2)
            i = n if end < 0 else end + 2
            out.append(" ")
            continue
        m = re.compile(r'[@$]*("+)').match(source, i)
        if m:
            quotes, prefix = m.group(1), source[i:m.start(1)]
            i = m.end()
            if len(quotes) >= 3 and "@" not in prefix:  # """ 生文字列 """
                end = source.find(quotes, i)
                i = n if end < 0 else end + len(quotes)
            else:
                i = m.start(1) + 1
                while i < n:
                    if "@" in prefix and source.startswith('""', i):
                        i += 2
                    elif "@" not in prefix and source[i] == "\\":
                        i += 2
                    elif source[i] == '"' or ("@" not in prefix and source[i] == "\n"):
                        i += 1
                        break
                    else:
                        i += 1
            out.append(source[start:i] if keep_strings else '""')
            continue
        m = re.compile(r"'(?:\\[^\n]|[^'\\\n])[^'\n]*'").match(source, i)
        if m:
            out.append("''")
            i = m.end()
            continue
        out.append(source[i])
        i += 1
    return "".join(out)


def read_cs(path, label, rep):
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        rep.error(label, "UTF-8 で読めない。UTF-8 で保存し直すこと")
    except OSError as e:
        rep.error(label, "読めない: {}".format(e))
    return None


def outermost(text):
    """{ } の中身を落とし、いちばん外側に書いてあるものだけを残す。"""
    out, depth = [], 0
    for c in text:
        if c == "}":
            depth = max(0, depth - 1)
        if depth == 0:
            out.append(c)
        if c == "{":
            depth += 1
    return "".join(out)


METHOD = (r"(?<![\w.])((?:(?:public|private|protected|internal|static|async|virtual|override|sealed|new|partial)\s+)*)"
          r"([\w.]+(?:<[^;{{}}()]*>)?\??)\s+{}\s*\(([^()]*)\)")


def find_methods(text, name):
    """text のいちばん外側にある name の宣言を (修飾子の集合, 戻り値, (引数の型, …), 宣言) で返す。"""
    found = []
    for m in re.finditer(METHOD.format(re.escape(name)), outermost(text)):
        if m.group(2) in ("return", "new", "await", "else"):
            continue
        types = []
        for param in filter(None, (p.strip() for p in m.group(3).split(","))):
            words = re.sub(r"=.*|\[[^\]]*\]", " ", param).split()
            types.append(words[-2].split(".")[-1] if len(words) >= 2 else param)
        found.append((set(m.group(1).split()), m.group(2).split(".")[-1], tuple(types), " ".join(m.group().split())))
    return found


def check_handlers(handlers, texts, scope, rep, elsewhere):
    """要るハンドラが texts にあり、公開で、署名が合っているか。elsewhere(名前) は別の場所にある名前。"""
    for name, where, kind in handlers:
        returns, params = SIGNATURES[kind]
        methods = [m for text in texts for m in find_methods(text, name)]
        if any("public" in mods and ret in (returns, "Boolean" if returns == "bool" else returns) and types == params
               for mods, ret, types, _ in methods):
            continue
        want = "public {} {}({} context, {} parameters)".format(returns, name, *params)
        if methods:
            rep.error(where, "{}のハンドラの宣言が違う。`{}` を `{}` にする".format(kind, methods[0][3], want))
        else:
            other = elsewhere(name)
            rep.error(where, "'{}' が {} に実装されていない{}。`{}`".format(
                name, scope, "（{}）".format(other) if other else "（コメントアウトも未実装とみなす）", want))


def script_files(main, rep):
    """main と、そこから #load で読み込むファイルを順に返す。"""
    files, queue = {}, [main]
    while queue:
        path = queue.pop(0).resolve()
        if path in files:
            continue
        source = read_cs(path, path.name, rep)
        files[path] = source or ""
        for name in re.findall(r'^[ \t]*#load[ \t]+"([^"\n]+)"', blank_source(source or "", True), re.M):
            target = path.parent / name.replace("\\", "/")
            if target.is_file():
                queue.append(target)
            else:
                rep.error(path.name, '#load "{}" のファイルが無い'.format(name))
    return files


def check_script(main, handlers, lifecycle, rep):
    files = script_files(main, rep)
    texts = [blank_source(source) for source in files.values()]
    joined = "\n".join(texts)

    def elsewhere(name):
        classes = [c.name for c in read_classes(joined) if find_methods(c.body, name)]
        return "クラス {} の中にある。スクリプトのハンドラはクラスで包まない".format(classes[0]) if classes else ""

    check_handlers(handlers, texts, main.name, rep, elsewhere)

    result = "Next Design が起動しなくなる" if lifecycle == "application" else "ハンドラを最初に呼んだときに動かない"
    if "using NextDesign" not in joined:
        rep.warn(main.name, "NextDesign の using が無い。足りないと、{}".format(result))
    used = set(re.findall(r"\busing\s+([\w.]+)\s*;", joined))
    for space, names in USINGS.items():
        if space in used:
            continue
        # 型として使っている所だけを拾う。前に . があるもの（完全修飾名、メンバー）と、同じ名前の自作の型は除く
        hits = {name for m in re.finditer(r"(?<![\w.])(?:new\s+({0})\b|({0})\s*[.<]|({0})\s+[A-Za-z_]\w*\s*[=;,)]"
                                          r"|\(\s*({0})\s*\))".format(names), joined) for name in m.groups() if name}
        hits = sorted(hits - set(re.findall(r"\b(?:class|struct|enum|interface|record)\s+(\w+)", joined)))
        if hits:
            rep.warn(main.name, "{} を使っているが `using {};` が無い。足りないと、{}".format(" / ".join(hits), space, result))
    if "System.Linq" not in used and LINQ_CALL.search(joined):
        rep.warn(main.name, "{} を使っているが `using System.Linq;` が無い（LINQ の拡張メソッドなら要る）".format(
            LINQ_CALL.search(joined).group().strip("(< ")))


class CsClass:
    def __init__(self, name, mods, bases, body):
        self.name = name
        self.mods = mods
        self.bases = bases
        self.body = body


def read_classes(text):
    """text（コメントと文字列を落とした C#）のクラスを、入れ子のものも含めて返す。"""
    classes = []
    head = re.compile(r"((?:\b(?:public|internal|private|protected|abstract|sealed|static|partial|new)\s+)*)"
                      r"\bclass\s+(\w+)\s*(?:<[^{;()]*?>)?\s*(?:\([^{;]*?\))?\s*(?::\s*([^{;]*?))?\s*(?:\bwhere\b[^{;]*)?\{")
    for m in head.finditer(text):
        depth, end = 1, m.end()
        while end < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        bases = {re.sub(r"<.*", "", b).split(".")[-1].strip() for b in (m.group(3) or "").split(",")}
        classes.append(CsClass(m.group(2), set(m.group(1).split()), bases - {""}, text[m.end():end - 1]))
    return classes


def project_files(csproj, rep):
    """csproj がコンパイルする .cs と、アセンブリ名を返す。Condition は見ない。"""
    root = csproj.parent
    try:
        items = [(e.tag.split("}")[-1], e) for e in ET.fromstring(csproj.read_bytes()).iter() if isinstance(e.tag, str)]
    except ET.ParseError as e:
        rep.error(csproj.name, "XML として読めない: {}".format(e))
        items = []

    def expand(patterns):
        for pattern in filter(None, (p.strip().replace("\\", "/") for p in patterns.split(";"))):
            pattern = re.sub(r"\$\((?:MSBuildProjectDirectory|MSBuildThisFileDirectory|ProjectDir)\)/?", "", pattern)
            if "$(" in pattern:
                rep.warn(csproj.name, "Compile の '{}' は読めない。ここにあるソースは検査していない".format(pattern))
                continue
            head, wild = re.match(r"([^*?]*?)([^/]*[*?].*)?$", pattern).groups()
            base = (root / head).resolve()
            yield from sorted(f.resolve() for f in base.glob(wild)) if wild else [base]

    texts = {tag: (e.text or "").strip() for tag, e in items}
    default = "false" not in (texts.get("EnableDefaultCompileItems", "").lower(), texts.get("EnableDefaultItems", "").lower())
    files = []
    if default:
        for f in sorted(root.resolve().rglob("*.cs")):
            parts = f.relative_to(root.resolve()).parts
            if parts[0].lower() not in ("bin", "obj") and not any(p.startswith(".") for p in parts[:-1]):
                files.append(f)
    for tag, e in items:
        if tag == "Compile" and e.get("Remove"):
            gone = set(expand(e.get("Remove")))
            files = [f for f in files if f not in gone]
        if tag == "Compile" and e.get("Include"):
            files += [f for f in expand(e.get("Include")) if f not in files]
    return files, texts.get("AssemblyName") or csproj.stem


def check_project(main, ext_dir, handlers, rep):
    """DLL 方式: エントリのクラスが1つで、ハンドラがその公開メソッドか。コンパイルするソースを返す。"""
    projects = sorted(ext_dir.glob("*.csproj"))
    if not projects:
        return []
    csproj = next((p for p in projects if p.stem == Path(main).stem), projects[0])
    files, assembly = project_files(csproj, rep)
    if "$(" not in assembly and assembly != Path(main).stem:
        rep.error("manifest.json", "main は '{}' だが、{} が作るのは '{}.dll'".format(main, csproj.name, assembly))

    classes = {}
    for f in files:
        source = read_cs(f, f.name, rep)
        for c in read_classes(blank_source(source or "")):
            if c.name in classes:  # partial
                classes[c.name].mods |= c.mods
                classes[c.name].bases |= c.bases
                classes[c.name].body += "\n" + c.body
            else:
                classes[c.name] = c
    if not files:
        rep.error("プロジェクト", "{} がコンパイルする .cs が無い".format(csproj.name))
        return []

    def family(name):
        """クラス自身と、ソースにある親クラスの名前。"""
        names = [name]
        for n in names:
            names += [b for b in sorted(classes[n].bases) if b in classes and b not in names]
        return names

    entries = [n for n, c in classes.items() if "abstract" not in c.mods
               and any(ENTRY_BASES & classes[k].bases for k in family(n))]
    if len(entries) != 1:
        rep.error("プロジェクト", "IExtension を実装したクラスが{}。DLL の入口になるクラスを1つだけ置く".format(
            "複数ある（{}）".format(" / ".join(sorted(entries))) if entries else "無い"))
        return files
    entry = entries[0]
    if "public" not in classes[entry].mods:
        rep.error("プロジェクト", "入口のクラス {} が public でない".format(entry))

    def elsewhere(name):
        other = [n for n, c in classes.items() if find_methods(c.body, name)]
        return "クラス {} にある。ハンドラは入口のクラスに置き、そこから呼ぶ".format(other[0]) if other else ""

    check_handlers(handlers, [classes[n].body for n in family(entry)], "入口のクラス " + entry, rep, elsewhere)
    return files


def check_publish(data, ext_dir, publish_dir, images, sources, rep):
    """DLL 方式: 配置する publish 出力の中身。"""
    where = "publish"
    copied = publish_dir / "manifest.json"
    if not copied.is_file():
        rep.error(where, "manifest.json が出力に無い。csproj で出力ディレクトリへコピーする")
    elif copied.read_bytes() != (ext_dir / "manifest.json").read_bytes():
        rep.error(where, "manifest.json がソースと違う。publish をやり直す")
    dll = publish_dir / str(data.get("main"))
    if not dll.is_file():
        rep.error(where, "main が指す '{}' が出力に無い".format(data.get("main")))
    else:
        newer = [f.name for f in sources if f.is_file() and f.stat().st_mtime > dll.stat().st_mtime]
        if newer:
            rep.warn(where, "{} が DLL より新しい。publish をやり直したか確かめる".format(" / ".join(sorted(newer))))
    for name in ("NextDesign.Core.dll", "NextDesign.Desktop.dll"):
        if (publish_dir / name).is_file():
            rep.error(where, "{} が出力に含まれている。本体の DLL と競合するので配置しない"
                             "（csproj で Private=false / ExcludeAssets=runtime）".format(name))
    for image in sorted(set(images)):
        if not (publish_dir / image).is_file():
            rep.error(where, "画像 '{}' が出力に無い。csproj で resources を出力へコピーする".format(image))
    for locale in sorted(ext_dir.glob("locale.*.json")):
        if not (publish_dir / locale.name).is_file():
            rep.error(where, "{} が出力に無い。csproj で出力へコピーする".format(locale.name))
    for f in sorted(publish_dir.glob("*.cs")):
        rep.warn(where, "ソース {} が出力にある。配置先にはビルドしたものだけを置く".format(f.name))


def main():
    parser = argparse.ArgumentParser(description="Next Design 拡張機能の manifest.json とハンドラを検査する")
    parser.add_argument("extension_dir", help="拡張機能ディレクトリ（DLL 方式は .csproj のあるディレクトリ）")
    parser.add_argument("--nd-version", type=int, choices=(3, 4, 5), required=True,
                        help="Next Design のメジャーバージョン。使えるキーが版で違う")
    parser.add_argument("--publish-dir", help="DLL 方式のみ。dotnet publish の出力。配置する中身を検査する")
    try:
        args = parser.parse_args()
    except SystemExit as e:  # --help は 0、引数の誤りは 2
        return e.code

    ext_dir = Path(args.extension_dir)
    if not ext_dir.is_dir():
        print("ERROR  引数: ディレクトリが存在しない: {}".format(ext_dir))
        return 2
    rep = Report()
    if not (ext_dir / "manifest.json").is_file():
        rep.error("manifest.json", "見つからない。拡張機能ディレクトリの直下に必要")
        rep.dump()
        return 1
    data = read_json(ext_dir / "manifest.json", "manifest.json", rep)
    if data is None:
        rep.dump()
        return 1

    entry = data.get("main") if isinstance(data.get("main"), str) else ""
    if args.publish_dir:
        if not Path(args.publish_dir).is_dir():
            print("ERROR  引数: publish ディレクトリが存在しない: {}".format(args.publish_dir))
            return 2
        if not entry.endswith(".dll"):
            print("ERROR  引数: --publish-dir は main が .dll のときだけ使う")
            return 2

    check_definition(data, ext_dir, args.nd_version, rep)
    handlers, images = check_points(data, ext_dir, args.nd_version, rep)
    check_locale(data, ext_dir, rep)
    if entry.endswith(".cs") and (ext_dir / entry).is_file():
        check_script(ext_dir / entry, handlers, data.get("lifecycle"), rep)
    elif entry.endswith(".dll"):
        sources = check_project(entry, ext_dir, handlers, rep)
        if args.publish_dir:
            check_publish(data, ext_dir, Path(args.publish_dir), images, sources, rep)

    rep.dump()
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
