# manifest.json の仕様

E1・E2 で読む。公式マニュアル（V3.x・V4.x・V5.x）と公式スキーマを 2026-12 に読み合わせた内容。版で違う所はその場に書いた。元のページは `references/doc-map.md` にある。

- [全体構造](#全体構造)
- [エクステンション定義のキー](#エクステンション定義のキー)
- [拡張ポイント: ribbon](#拡張ポイント-ribbon)
- [拡張ポイント: commands](#拡張ポイント-commands)
- [拡張ポイント: events](#拡張ポイント-events)
- [ID の命名規約](#id-の命名規約)
- [多言語対応](#多言語対応)

## 全体構造

拡張機能ディレクトリの直下に、`manifest.json` という名前で**ちょうど1つ**置く。UTF-8 で保存する。

```
myExtension/
  manifest.json
  main.cs
  locale.ja.json     （多言語対応する場合）
  locale.en.json     （同上）
  resources/
    button.png
```

```json
{
  "name": "MyExtension",
  "main": "main.cs",
  "lifecycle": "project",
  "extensionPoints": {
    "ribbon": { "tabs": [] },
    "commands": [],
    "events": {}
  }
}
```

- `extensionPoints` の3つのキーは、使うものだけ書けばよい
- **大文字と小文字は区別される。** 綴りの違うキーは黙って無視される
- `//` のコメントは書ける（公式サンプルの manifest.json にもある）

公式スキーマ（`https://github.com/denso-create/NextDesign-Samples/blob/main/references/extension-dev/manifest.schema.json`）はマニュアルより古く、`baseProfile`・`informations`・`onModelEdited` などが載っていない。食い違うときはマニュアルに従う。

## エクステンション定義のキー

| キー | 必須 | 値 |
|---|---|---|
| `name` | ○ | 全エクステンションで一意な名前。ID の接頭辞にも使う |
| `main` | ○ | エントリポイントのファイル名。スクリプトは `main.cs`、DLL は `<アセンブリ名>.dll`。1つだけ |
| `lifecycle` | ○ | `application` / `project` |
| `extensionPoints` | | 拡張ポイント定義 |
| V3.x: `baseprofile`<br/>V4.x 以降: `baseProfile` | | 対象プロファイル名の文字列。カンマ区切りで複数、`*.<パッケージ名>`、`*` も書ける |
| V4.x 以降: `baseProfiles` | | `[{ "name": "プロファイル名", "version": "[1.0,2.0)" }]`。`version` を省くと全バージョン |
| `displayName` `description` `icon` `version` `publisher` `license` `homepage` `categories` `env` | | 今の版では動作に影響せず、画面にも出ない（公式の注記）。管理用に `version` だけは書いておく |
| `runtime` | | 実行環境の定義。中身の説明は公式に無い |

プロファイルの指定は `lifecycle` が `project` のときだけ効き、省くと全プロジェクトで有効になる。V5.x の `onActivate` / `onDeactivate` は Python スクリプト方式だけのキーなので、C# では書かない。

`lifecycle` の選び方:

| 値 | 有効な期間 | 使いどころ |
|---|---|---|
| `application` | Next Design の起動から終了まで | プロジェクトに依存しない機能。常にリボンに出す |
| `project` | プロジェクトを開いている間 | プロジェクトのモデルを扱う機能 |

**`application` は事故のコストが高い。** マニフェストの誤りや `using` 不足が、Next Design 自体の起動失敗に直結する。迷ったら `project` を選ぶ。

## 拡張ポイント: ribbon

階層は `tabs` → `groups` → `controls` の3段。

```json
"ribbon": {
  "tabs": [
    {
      "id": "MyExtension.MainTab",
      "label": "My Extension",
      "orderBefore": "System.View",
      "groups": [
        {
          "id": "MyExtension.CheckGroup",
          "label": "検査",
          "controls": [
            {
              "id": "MyExtension.RunCheckButton",
              "type": "Button",
              "label": "検査する",
              "description": "モデルの整合性を検査します",
              "imageLarge": "resources/check32.png",
              "command": "MyExtension.Command.RunCheck"
            }
          ]
        }
      ]
    }
  ]
}
```

制御の種類（`type`）。どれも `type` と `id` は必須で、子は `controls` に入れる。

| type | 用途 | ほかに必須のキー | 中に置けるもの |
|---|---|---|---|
| `Button` | コマンドを実行する | `label`、`command` | |
| `CheckBox` | オン/オフを持つ | `label`、`isChecked` | |
| `Separator` | 区切り線 | | |
| `ButtonGroup` | ボタンを横に並べる | | `Button`、`Separator` |
| `StackPanel` | 縦に積む | | `Button`、`SplitButton`、`CheckBox` を**3つまで** |
| `Menu` | ドロップダウンメニュー | `label` | `Button`、`Separator` |
| `SplitButton` | ボタンとドロップダウンの組み合わせ | `label`、`command` | `Menu` |

`ButtonGroup` の中の `Button` は、画像を指定すれば `label` を省ける。

| キー | 意味 |
|---|---|
| `id` | **リボン全体で一意** |
| `label` / `description` | 表示文字列とツールチップ。`%名前%` でロケールファイルを参照できる |
| `command` | 実行するコマンドの ID |
| `imageSmall` / `imageLarge` | PNG の相対パス。16x16 / 32x32 が目安。どちらか一方を書く。`StackPanel` の中は `imageSmall` |
| `visible` | 文字列の `"true"` / `"false"`（真偽値ではない）。省くと表示 |
| `orderBefore` / `orderAfter` | 兄弟要素の ID で位置を決める。省くと、タブはヘルプタブの手前、ほかは末尾 |
| `isEnabled` / `isChecked` | 状態を持つプロパティの名前。`isEnabled` を省くと、割り付けたコマンドの状態に従う |

**既存の要素 ID を書くと、新規作成ではなく既存要素へのマージになる。** Next Design 本体のタブにグループを足したいときは意図的にこれを使い、`label` は省ける。そうでなければ必ず `<name>.` を接頭辞にして衝突を避ける。本体の ID は `docs/manifest/ribbon-ids` にある。

## 拡張ポイント: commands

```json
"commands": [
  {
    "id": "MyExtension.Command.RunCheck",
    "execFunc": "RunCheck",
    "canExecWhen": { "uiState": "ProjectOpened" }
  }
]
```

| キー | 必須 | 意味 |
|---|---|---|
| `id` | ○ | コマンドの識別子。リボンの `command` から参照される。全エクステンションで一意 |
| `execFunc` | ○ | ハンドラの関数名。**完全一致させる** |
| `canExecWhen` | | 実行できる条件。満たさないときはボタンを押せない |
| `canExecFunc` | | 押せるかを返す関数名（`public bool 関数名(ICommandContext context, ICommandParams parameters)`）。**DLL 方式だけ。** スクリプト方式では評価されず、常に実行できる |

`canExecWhen` のキー（値はすべて文字列）:

| キー | 値 |
|---|---|
| `uiState` | `Always`（省略時）/ `ProjectOpened` / `ModelSelected` / `ModelSelectedInEditor` |
| `profiles` | プロファイル名 |
| `metamodels` | 選択中のモデルのクラス名（継承元でもよい）。カンマ区切り。`uiState` が `ModelSelected` か `ModelSelectedInEditor` のときだけ効く |
| `viewDefinitions` | ビュー定義名。カンマ区切り。`uiState` が `ModelSelectedInEditor` のときだけ効く |

`application` ライフサイクルでプロジェクトのモデルを扱うボタンには、`"uiState": "ProjectOpened"` を付ける。UI が要らないコマンド（他から呼ばれるだけ）は `commands` だけ定義すればよい。

## 拡張ポイント: events

Next Design 内部の操作に反応する。**領域によって、オブジェクト `{ }` で書くものと配列 `[ ]` で書くものがある。**

```json
"events": {
  "project": { "onBeforeSave": "ProjectOnBeforeSave" },
  "models": [
    { "class": "Function", "onAfterNew": "FunctionOnAfterNew" }
  ]
}
```

| 領域 | 書き方 | 絞り込みのキー | イベント名 |
|---|---|---|---|
| `application` | `{ }` | | `onAfterStart`, `onBeforeQuit` |
| `project` | `{ }` | | `onAfterNew`, `onBeforeOpen`, `onAfterOpen`, `onBeforeSave`, `onAfterSave`, `onBeforeClose`, `onAfterClose`, `onBeforeReload`, `onAfterReload`, `onAfterModelUnitLoad`、V5.x は `onAfterAutoLoad` も |
| `pages` | `{ }` | | `onBeforeChange`, `onAfterChange` |
| `commands` | `[ ]` | `commandId` | `onBeforeExecute`, `onAfterExecute` |
| `models` | `[ ]` | `class` | `onBeforeNew`, `onAfterNew`, `onFieldChanged`, `onBeforeDelete`, `onBeforeChangeOwner`, `onAfterChangeOwner`, `onBeforeChangeOrder`, `onAfterChangeOrder`, `onBeforeNewRelation`, `onAfterNewRelation`, `onValidate`, `onError`, `onSelectionChanged`, `onModelEdited`, `onUndoRedo` |
| `editors` | `[ ]` | `viewDefinition` | `onShow`, `onHide`, `onSelectionChanged` |
| `navigators` | `[ ]` | `navigator` | `onShow`, `onHide`, `onSelectionChanged` |
| `informations` | `[ ]` | `information`（単数形） | `onShow`, `onHide`, `onSelectionChanged`, `onDoubleClick` |

公式ページの定義例には領域名の誤記（`"proejct"`）があるので、そのまま写さない。

絞り込みの値はカンマ区切りで複数書ける。`class`・`navigator`・`information` は、省くか `*` で全部になる。

| キー | 値 |
|---|---|
| `class` | クラス名か完全修飾名。**継承元のクラス名では絞れない** |
| `commandId` | コマンドの ID（本体のコマンドも可） |
| `viewDefinition` | ビュー定義名 |
| `navigator` | `Model` / `ProductLine` / `Scm` / `Project` / `Profile` |
| `information` | `Error` / `SearchResult` / `Output` |

- **`class` を省くか `*` にすると、モデルを1つ触るたびにハンドラが呼ばれる。** 応答性が落ちるので、対象クラスが決まっているなら必ず指定する
- 同じイベントに複数の定義が当てはまるときは、名前で絞ったものが `*` や省略より優先され、1つだけが有効になる。名前で絞った側のハンドラ名を `""` にすると、その対象だけ購読を外せる。それ以外で空のハンドラ名を残さない（起きるたびに出力へエラーが出る）

## ID の命名規約

1. リボン要素の `id` は**リボン全体で一意**。必ず `<name>.` を接頭辞にする
2. `controls[].command` は `commands[].id` のいずれかと**完全一致**
3. `commands[].execFunc` とイベントのハンドラ名は、ソースの関数名と**完全一致**

推奨する形:

```
<name>.MainTab                 タブ
<name>.<用途>Group             グループ
<name>.<用途>Button            制御
<name>.Command.<動詞>          コマンド
```

## 多言語対応

`label` と `description` に `%名前%` と書き、`manifest.json` と同じフォルダに `locale.ja.json` / `locale.en.json`（UTF-8）を置く。

```json
{
  "locale": "ja",
  "resourceStrings": {
    "CheckButton.Label": "検査する"
  }
}
```

`"label": "%CheckButton.Label%"` のように参照する。ロケールファイルや名前が無いと、`%…%` がそのまま画面に出る。C# からは `context.GetResourceString("CheckButton.Label")` で読める。DLL 方式では、ロケールファイルも出力へコピーする（雛形の csproj に入っている）。
