# バージョン別ドキュメント対応表

E0 で読む。Next Design の拡張機能ドキュメントは**バージョンごとに独立したサイト**として公開されており、URL 基点が違うだけでなく**仕様そのものが違う**。

- [ドキュメント基点](#ドキュメント基点)
- [いつどのページを読むか](#いつどのページを読むか)
- [確認済みのバージョン差異](#確認済みのバージョン差異)
- [拡張機能の配置先](#拡張機能の配置先)

## ドキュメント基点

| バージョン | `docBase` | 備考 |
|---|---|---|
| V5.x | `https://docs.nextdesign.app/extension/` | 現行版。バージョン指定なしの URL は常にここを指す |
| V4.x | `https://docs.nextdesign.app/extension/v4.x/` | |
| V3.x | `https://docs.nextdesign.app/extension/v3.x/` | **C# のみ。Python の記載が無い** |
| V2.x | `https://www.nextdesign.app/support/documents/2.0/extension/` | サイトの構造が別系統。ページ構成が下表と対応しない |
| V1.1 | `https://www.nextdesign.app/support/documents/1.1/extension/` | 同上 |

V5.x のページ構成を基準にすると、V4.x / V3.x は `docBase` に同じ相対パスを繋げばおおむね同じページに届く。V2.x 以前は構成が違うので、**サイト内を辿って該当ページを探す**。

## いつどのページを読むか

相対パスは `docBase` に繋いで使う。例: V3.x でマニフェスト構造を見るなら
`https://docs.nextdesign.app/extension/v3.x/docs/manifest/manifest-json`。

| 相対パス | 読むタイミング |
|---|---|
| `docs/overview/script-and-dlls` | E0。スクリプトと DLL の比較表（方式を尋ねる前に、その版の表を確かめる） |
| `docs/manifest/extension` | E2。エクステンション定義のキー一覧 |
| `docs/manifest/extension-points/ribbon` | E2。リボン制御の種類とプロパティ |
| `docs/manifest/extension-points/commands` | E2。コマンド定義と実行できる条件 |
| `docs/manifest/extension-points/events` | E2。購読できるイベント名とイベントフィルタ |
| `docs/manifest/ribbon-ids` | E2。既存タブ・グループへ差し込むときの ID |
| `docs/advanced/multi-languages` | E2。ロケールファイルと、C# からの読み方 |
| `api/intro` | E3。API の全体構成。使うメンバーの存在をここから確かめる |
| `docs/getting-started/dev-with-scripts/impl-handlers`、同 `global-objects` | E3-script。ハンドラの実装、宣言なしで使えるオブジェクト |
| `docs/getting-started/dev-with-scripts/debugging` | E4。スクリプトのコンパイルエラーの見方、起動しないときの切り分け |
| `docs/getting-started/intro` | E3-dll。DLL 開発の前提（.NET SDK の版） |
| `docs/getting-started/dev-with-vs/create-vs-project` | E3-dll。フレームワーク、NuGet パッケージ、manifest の main |
| `docs/getting-started/dev-with-vs/impl-handlers` | E3-dll。IExtension の実装とハンドラ |
| `docs/getting-started/dev-with-vs/debugging` | E3-dll・E4。配置するファイル、DLL の差し替え、デバッグ |

**ネットワークが使えない場合**は `references/manifest-spec.md` と `references/csharp-script.md` の記載を使う。

## 確認済みのバージョン差異

公式ページで確認した差分だけを載せる（2026-12）。**ここに無い項目も違う可能性がある。**

| 項目 | V3.x | V4.x | V5.x |
|---|---|---|---|
| スクリプト言語 | **C# のみ** | C# と Python | C# と Python |
| プロファイル指定キー | `baseprofile`（全て小文字） | `baseProfile` / `baseProfiles` | 同左 |
| `onActivate` / `onDeactivate` | 無い | 一覧に無い | Python スクリプト方式だけ |
| `project` のイベント `onAfterAutoLoad` | 無い | 無い | ある |
| DLL 開発の .NET SDK | 6.0 | 8.0 | 10.0 |
| NuGet の `NextDesign.Core` / `NextDesign.Desktop` の最新 | 3.1.3.30714 | 4.0.4.50616 | 5.1.1.10916 |

- 公式サンプルと公式スキーマには、V4.x 以降を対象にしたものでも `baseprofile` と書いたものがある。V4.x 以降で小文字の綴りが効くかは確かめていない
- V5.0 で、DB 形式（`.iproj`）のプロジェクトを扱う API がエラーになるなど、挙動の変わった API がある。V4.x 以前の拡張を V5.x で使うときは `docs/whats-new/whats-new-v5.0` を読む

## 拡張機能の配置先

バージョンによらず共通。

| 配置先 | 適用範囲 |
|---|---|
| `%LOCALAPPDATA%\DENSO CREATE\Next Design\extensions\<拡張機能名>\` | そのユーザーのみ |
| `C:\ProgramData\DENSO CREATE\Next Design\extensions\<拡張機能名>\` | そのPCの全ユーザー |

`AppData` と `ProgramData` は隠しフォルダなので、エクスプローラーで見えない場合は隠しファイルの表示を有効にするよう案内する。
