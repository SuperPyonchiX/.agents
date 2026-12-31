# C# スクリプトの実装

E3-script で読む。スクリプト方式は環境構築が不要な代わりに、**デバッガが使えず、コンパイルエラーが実行時まで表面化しない**。書き方の制約はそこから来ている。

- [エントリポイントの制約](#エントリポイントの制約)
- [ハンドラの署名](#ハンドラの署名)
- [グローバルオブジェクト](#グローバルオブジェクト)
- [using 文](#using-文)
- [ログと例外処理](#ログと例外処理)

## エントリポイントの制約

- `manifest.json` の `main` に指定できるファイルは**1つだけ**
- **ハンドラをクラスで包まない。** トップレベルに public のメソッドを並べる。補助のクラスや構造体は、トップレベルに書ける
- スクリプトが読み込まれてコンパイルされるのは、**そのハンドラが最初に呼ばれたとき**。Next Design 起動時ではない
- 実行中は読み直されない。スクリプトの変更は**再起動するまで反映されない**

```csharp
using NextDesign.Core;
using NextDesign.Desktop;

// コマンドハンドラ
public void RunCheck(ICommandContext context, ICommandParams parameters)
{
    // 処理
}

// 補助メソッドも同じファイルに並べる
private int CountErrors(IProject project)
{
    return 0;
}
```

長くなったら、`main.cs` の先頭に `#load "別のファイル.cs"` を並べて分けられる。公式サンプル（NextDesign-Samples の EmbeddedSoftwareDevBase）がこの形で、ハンドラも読み込まれる側にある。ただしマニュアルに `#load` の説明は無く、ハンドラはエントリポイントのファイルに書くとしか書いていない。サンプルは最新版向けなので、V3.x・V4.x では小さな例を実機で動かしてから分ける。

## ハンドラの署名

`manifest.json` で参照した関数は、この署名で実装する。**引数の型と順序を変えない。**

| 種別 | 署名 |
|---|---|
| コマンド | `public void 関数名(ICommandContext context, ICommandParams parameters)` |
| イベント | `public void 関数名(IEventContext context, IEventParams eventParams)` |

イベントごとの引数は、本体で `eventParams as ModelFieldChangedEventParams` のように変換して受け取る。

関数名は `manifest.json` の `execFunc`（またはイベントのハンドラ名）と**完全一致**させる。綴りが違うと、ボタンを押しても**何も起きない**。エラーも出ない。

## グローバルオブジェクト

スクリプト内では次のオブジェクトを宣言なしで使える。

| 名前 | 型 | 用途 |
|---|---|---|
| `App` | `IApplication` | アプリケーション全体への入口 |
| `Context` | `IContext` | 実行コンテキスト |
| `Errors` | `IErrors` | エラー情報の登録と参照 |
| `Output` | `IOutput` | 出力へのログ |
| `Search` | `ISearchManager` | 検索 |
| `Window` | `IWorkspaceWindow` | ウィンドウ |
| `Workspace` | `IWorkspace` | ワークスペース |
| `CurrentProject` | `IProject` | 現在のプロジェクト |
| `CurrentModel` | `IModel` | 選択中のモデル |
| `EditorPage` | `IEditorPage` | エディタページ |
| `ViewDefenitions` | `IViewDefinitions` | ビュー定義。公式の一覧はこの綴り（V3.x・V5.x とも）。`ViewDefinitions` で通るかは確かめていない |
| `UI` | `ICommonUI` | ダイアログなどの基本 UI |

ハンドラの第1引数 `context` からも同じものに辿れる（`context.App` など）。**どちらか一方に統一して書く。** 混在させると、後で読む人がスコープを誤解する。

```csharp
public void RunCheck(ICommandContext context, ICommandParams parameters)
{
    var project = App.Workspace.CurrentProject;
    if (project == null)
    {
        App.Window.UI.ShowInformationDialog("プロジェクトを開いてください", "検査");
        return;
    }
    Output.WriteLine("MyExtension", string.Format("対象: {0}", project.Name));
}
```

**`CurrentProject` が `null` になる場合を必ず想定する。** `application` ライフサイクルではプロジェクトを開いていない状態でボタンを押せてしまう（`canExecWhen` で防ぐこともできる）。

## using 文

使った型に対する `using` を、ファイルの先頭に自分で書く。

```csharp
using NextDesign.Core;
using NextDesign.Desktop;
using NextDesign.Extension;
using System;
using System.Collections.Generic;
using System.Linq;
```

**`using` 不足は `application` ライフサイクルで Next Design 自体を起動不能にする。** 公式ドキュメントに明記された挙動。実装を終えたら、使った型を一通り見直して `using` の棚卸しをすること。`validate_manifest.py` が見つけるのは、`File` や `List` のようなよく使う標準ライブラリの型の分だけ。

## ログと例外処理

デバッガが使えないので、**ログが唯一の手がかり**になる。

```csharp
public void RunCheck(ICommandContext context, ICommandParams parameters)
{
    try
    {
        Output.WriteLine("MyExtension", "検査を開始します");
        // 処理
        Output.WriteLine("MyExtension", "検査が完了しました");
    }
    catch (Exception e)
    {
        Output.WriteLine("MyExtension", string.Format("エラー: {0}", e.Message));
        App.Window.UI.ShowInformationDialog(e.Message, "検査でエラーが発生しました");
    }
}
```

- 失敗しうる処理（ファイル I/O、外部プロセス起動、モデルの探索、型変換）は try/catch で受ける
- **例外を握りつぶさない。** `catch` して何も出さないと、無反応にしか見えず原因に辿り着けない
- `Output.WriteLine` の第1引数はカテゴリ。**拡張機能名で固定する**と、出力で自分のログを絞り込める
- 進行が長い処理は、開始と終了の両方をログに出す。どこで止まったか分かる
