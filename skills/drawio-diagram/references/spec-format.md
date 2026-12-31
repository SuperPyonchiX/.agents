# spec.json の書き方

## 目次

- [全体の形](#全体の形)
- [枠（groups）と箱（nodes）](#枠groupsと箱nodes)
- [線（edges）](#線edges)
- [並び順（order）](#並び順order)
- [指摘の直し方](#指摘の直し方)
- [例](#例)


D0 で spec.json を書くときに読む。`layout_from_spec.py` はこの形を読んで `.drawio` を作り、`verify.py --spec` は同じ spec.json を要件として図と突き合わせる。

役割分担は次のとおり。

- **線の経路・列と行の間隔・ラベルの置き場所はスクリプトが決める**。箱と枠の見出しの文字（スイムレーンは左端の帯）を避け、交差の少ない直交経路を探す。ラベルは横線の上・縦線の右に、分岐から出る線では出口の近くに置く。生成した図の線は直交の線なので、人が箱を動かしても直角のまま付いてくる
- **構成図・概念図・状態遷移図は `.drawio` の直接記述が既定**で、spec.json は使わない（SKILL.md の「作り方の選択」）。spec 経由で作るのは、分岐の多いフロー図・スイムレーン図（`layout: "grid"`）とシーケンス図（`layout: "sequence"`）
- `layout: "free"`（モデルが `at`・`near` で位置を書く）は、クラス図・ER図の行を自動で積みたいとき、または spec 経由で作る図に構成図のページを混ぜるときに使う

## 全体の形

```json
{
  "name": "ページ名",
  "layout": "free",
  "styles": {"hw": "fillColor=#f8cecc;strokeColor=#b85450"},
  "groups": [ ... ],
  "nodes":  [ ... ],
  "edges":  [ ... ],
  "order":  [ ... ]
}
```

複数ページは `{"pages": [ {1ページ分}, ... ]}` と書く。**id はページをまたいでも重複させない**（`check_drawio.py --spec` は全ページをまとめて照合する）。

| キー | 意味 |
|---|---|
| `layout` | `free`（位置をモデルが書く）/ `grid`（自動配置）/ `sequence`（シーケンス図。書き方は spec-sequence.md）。省略すると、どの要素にも `at`・`near` が無ければ `grid`、あれば枠ごとに判定 |
| `direction` | grid の流れの向き。`LR`（左→右、既定）/ `TB`（上→下） |
| `lanes` | `vertical` でレーンを左右に並べ、流れを上→下にする。省略するとレーンは上下に積み、流れは左→右 |
| `gap` | `[列間, 行間]`。grid のセルの間隔を全部この値にする。省略すると 60 を下限に、通る線のラベルの幅と本数に合わせて列・行ごとに決まる（ふつうは書かない）。60 未満にすると線が箱の間を通れず、大回りになる |
| `styles` | スタイルに名前を付ける。要素側の `class` で参照する。`main`（主役の箱・主の流れの線）/ `ng`（失敗・異常。箱は赤、線は赤の破線）/ `ext`（外部・対象外。灰の破線）は書かなくても使える |

## 枠（groups）と箱（nodes）

```json
{"id": "srv", "label": "サーバー", "kind": "box", "at": [260, 0]}
{"id": "api", "label": "API", "in": "srv", "near": {"right_of": "web"}, "class": "hw"}
```

| キー | 対象 | 意味 |
|---|---|---|
| `id` | 両方 | 英数字。線の `from`・`to` から参照する |
| `label` | 両方 | 表示する文字。改行は `<br>` |
| `in` | 両方 | 入れる枠の id。省略すると図全体の直下 |
| `kind` | 枠 | `box`（囲み枠・層。既定）/ `lane`（スイムレーン。図全体の直下にだけ置ける） |
| `shape` | 箱 | 形。下の表 |
| `at` | 両方 | `[x, y]`。**親の中身の原点**（枠なら見出し帯と余白の内側の左上、図全体なら左上）からの座標 |
| `near` | 両方 | 同じ親の中の別の要素を基準にした相対位置。下の節 |
| `pos` | 両方 | grid の `[列, 行]`（0 始まり）。省略すると自動。使い分けは下の「位置を決めるときの目安」 |
| `span` | 枠 | grid で `[列数, 行数]` にまたがらせる |
| `stack` | 枠 | grid で中身を並べる向き。`row`（既定）/ `column` |
| `size` | 両方 | `[幅, 高さ]`。箱ではラベルの長さによる自動拡張を止める。枠では最小の大きさ |
| `style` | 両方 | draw.io のスタイル文字列。既定のスタイルへ key=value 単位で上書きする |
| `class` | 両方 | `styles` の名前。文字列か配列。`class` → `style` の順に重なる |

レーンの中の `at` は、レーンごとの中身の原点からの座標になる。横長のレーンは左端がそろうので、**別のレーンの箱と縦にそろえたいときは同じ x を書く**（`near` はレーンをまたいで使えない）。

**同じ枠の直下では、`at`/`near` と `pos`（自動）を混ぜない**（終了コード 2）。枠ごとにはそろえなくてよく、grid の枠の中身だけを `at` で置くこともできる。レーンそのものには `at` を書かない（レーンの位置は並び順で決まる）。

### shape

| 値 | 形 | 用途 |
|---|---|---|
| `process` | 角丸の四角（既定） | 処理・ブロック・部品 |
| `decision` | ひし形 | 分岐 |
| `start` / `end` | 楕円 | 開始・終了 |
| `document` | 波形の下辺 | 帳票・ファイル |
| `database` | 円柱 | DB・記憶域 |
| `external` | 破線の四角 | 外部システム |
| `actor` | 人型 | 利用者 |
| `note` | 付箋 | 補足 |
| `text` | 枠なしの文字 | 注記 |
| `state` | 丸みの強い四角 | 状態遷移図の状態 |
| `initial` / `final` | 黒丸 / 二重丸 | 状態遷移図の開始・終了。`label` は省いてよい |
| `choice` | 小さなひし形 | 状態遷移図の分岐点 |
| `class` | 見出し＋属性＋操作の区画 | クラス図。`fields`・`methods` に行を書く |
| `entity` | 見出し＋属性の区画 | ER図。`fields` に行を書く（`PK 顧客ID` など） |

`class` と `entity` の大きさは行数と最長の行から決まる（`size` の幅があればそれを使う）。

```json
{"id": "temp", "label": "TempSensor", "shape": "class",
 "fields": ["- raw_: uint16_t"], "methods": ["+ read(): int32_t"]}
```

中の行は `<箱の id>__f<番号>`（属性）・`__sep`（区切り線）・`__m<番号>`（操作）の id で出力され、draw.io 上で1行ずつ直せる。

これ以外の図形は `style` に `shape=...` を書く（`shape=cloud`、`shape=hexagon;perimeter=hexagonPerimeter2` など）。`shape=` を差し替えた箱には、線の接続点が図形の輪郭に投影されるよう自動で設定する。ただし雲形のように輪郭が外接矩形より内側に凹む図形では、矢印の先端と輪郭の間に隙間が残る（draw.io の図形側の性質）。

### near（相対位置）

```json
"near": {"right_of": "web", "gap": 80, "align": "center"}
```

- 方向は `right_of` / `left_of` / `below` / `above` のどれか1つ
- 基準は **同じ親の直下の要素**に限る。基準の位置が決まってから置くので、連鎖してよい（循環は終了コード 2）
- `gap` は基準との間隔（既定 80）。**ラベル付きの横線を通すなら、ラベル幅 + 40 以上**あける（ラベル幅は全角1字 13px・半角1字 7px で数える）。狭いと検査が LABEL を出す
- `align` は交差する向きのそろえ方。`start`（左端・上端）/ `center`（既定）/ `end`

### 位置を決めるときの目安

- **スイムレーン図は、まず `pos` も `at` も書かずに生成する。** 同じレーンの次の作業は隣の列、別のレーンの次の作業は真下・真上の列に置かれ、図が横に伸びない。直したい箱があるときは、全部のレーンの箱に `pos: [列, 0]` を書く（一部だけ書くと、自動の側が詰めた並びにならない）。幅は `.drawio` のレーンの `width` で分かる。1100 を超えるときの詰め方は `composition.md` 3節の「スイムレーン図」（2段目は `pos: [列, 1]`）
- **フロー図は `direction: "TB"` にして、全部の箱に `pos` を書く。** 主の流れを1列（列 1）に、失敗・例外の処理を隣の列（列 0 か 2）の、分岐と同じ行に置く。戻りの線は、図の外側の列にある箱から出すと大回りにならない
- 流れの向きを1つに決め、線でつながる箱は隣に置く。つながらない箱を間にはさまない
- `at` を使うのは `layout: "free"` のときだけにする。座標は 10 の倍数、箱の間は 60 以上（draw.io のグリッドに乗り、後から人が動かしやすい）
- 線でつなぐ箱は、線の向きに中心をそろえる。幅の違う箱（開始・終了の楕円、分岐のひし形）を `at` の左端でそろえると中心がずれ、線に小さな段差が出る（検査の JOG）。縦に流すなら `near` の `below` でつなげば中心がそろう
- 迷ったら `near` を使う。`at` は、図全体の直下で基準にする要素と、`near` で言えない位置だけに使う

## 線（edges）

```json
{"from": "api", "to": "ext", "label": "決済", "from_side": "bottom", "dashed": true}
```

| キー | 意味 |
|---|---|
| `from` / `to` | 箱か枠の id。同じ id なら自己遷移（箱の角を回る輪） |
| `label` | 線のラベル |
| `dashed` | `true` で破線 |
| `both` | `true` で両端に矢印 |
| `kind` | クラス図の関係。`inherit`（汎化）/ `realize`（実現）/ `compose`（コンポジション）/ `aggregate`（集約）/ `assoc`（関連）/ `depend`（依存）。`compose`・`aggregate` は `from` が全体の側（ひし形が付く） |
| `card` | ER図の多重度 `[from 側, to 側]`。値は `1` / `0..1` / `1..*` / `0..*` / `*`。カラスの足の記号で描く |
| `from_side` / `to_side` | 出口・入口の辺。`top` / `bottom` / `left` / `right`。省略すると経路探索が選ぶ |
| `via` | `[[x, y], ...]`。経由させる点。原点は `at` と同じ（grid では、`.drawio` の座標から、いちばん左の箱の x といちばん上の箱の y を引いて書く）。探索は点ごとに区切って行う |
| `style` / `class` | 箱と同じ。失敗・異常の線は `"class": "ng"`、主の流れは `"class": "main"` |
| `id` | 省略すると `e_<from>_<to>` |

線どうしが交差する箇所は、後に描く線が弧で跳び越す（交差と合流を見分けるため）。経路探索は交差の少ない経路を選ぶ。

経路（折れ点）そのものは書かない。直したいときは、まず箱の位置、次に `from_side`・`to_side`、最後に `via` の順で指定する。出口・入口は、書かなければ交差と大回りの少ない辺が選ばれるので、最初から書かない。

## 並び順（order）

```json
"order": [{"axis": "y", "ids": ["app", "rte", "bsw"]}]
```

- `axis` が `y` なら上から、`x` なら左からこの順に並んでいることを check_drawio.py が照合する
- grid で、同じ枠の直下の pos の無い兄弟ならこの順に並べる。レーンを並べたときはレーンの順にもなる
- free では照合だけ行う。並べるのはモデルが書く `at`・`near`

## 指摘の直し方

`verify.py` の指摘は、spec.json の位置（`pos`・`at`・`near`）と出入口（`from_side`・`to_side`）を直して、生成からやり直す。

- THROUGH / TOUCH / INSIDE: 線の両端の箱を隣に寄せるか、間にある箱を線の通り道からどける
- LABEL: 線の両端の箱の間を広げる（`gap`・`near` の `gap`）か、ラベルを短くする
- HEADER / BORDER: その線の相手の箱を、枠の見出しの前や枠の辺を通らない位置へ動かす
- PARALLEL / JOG: 並走する線の端の箱を離すか、両端の箱の中心を線の向きにそろえる
- CROSS: 交差する線の片方の相手を、反対側の列（行）へ移す
- 箱を動かしても直らない線だけ `from_side`・`to_side` で出入口を決め、それでも直らなければ `via` で経由点を足す

## 例

自由配置（利用者・サーバー枠・外部決済。spec 経由を選んだ場合）:

```json
{
  "name": "システム構成", "layout": "free",
  "groups": [{"id": "srv", "label": "サーバー", "at": [260, 0]}],
  "nodes": [
    {"id": "u", "label": "利用者", "shape": "actor", "at": [0, 40]},
    {"id": "web", "label": "Webアプリ", "in": "srv", "at": [0, 0]},
    {"id": "api", "label": "API", "in": "srv", "near": {"right_of": "web"}},
    {"id": "db", "label": "DB", "shape": "database", "in": "srv", "near": {"below": "api", "gap": 60}},
    {"id": "ext", "label": "外部決済", "shape": "external", "near": {"below": "srv", "gap": 60}}
  ],
  "edges": [
    {"from": "u", "to": "web", "label": "操作"},
    {"from": "web", "to": "api"},
    {"from": "api", "to": "db"},
    {"from": "api", "to": "ext", "label": "決済", "from_side": "bottom"}
  ]
}
```

状態遷移図（spec 経由を選んだ場合。自己遷移は from と to を同じにする）:

```json
{
  "name": "状態遷移", "layout": "free",
  "nodes": [
    {"id": "init", "shape": "initial", "at": [0, 45]},
    {"id": "idle", "label": "待機", "shape": "state", "near": {"right_of": "init"}},
    {"id": "run", "label": "運転", "shape": "state", "near": {"right_of": "idle", "gap": 160}}
  ],
  "edges": [
    {"from": "init", "to": "idle"},
    {"from": "idle", "to": "run", "label": "開始"},
    {"from": "run", "to": "idle", "label": "停止"},
    {"from": "run", "to": "run", "label": "周期処理"}
  ]
}
```

ER図:

```json
{
  "name": "ER図", "layout": "free",
  "nodes": [
    {"id": "cust", "label": "顧客", "shape": "entity", "fields": ["PK 顧客ID", "氏名"], "at": [0, 0]},
    {"id": "ord", "label": "注文", "shape": "entity", "fields": ["PK 注文ID", "FK 顧客ID"], "near": {"right_of": "cust", "gap": 140}}
  ],
  "edges": [{"from": "cust", "to": "ord", "card": ["1", "0..*"]}]
}
```

フロー図（grid。主の流れを列 1、失敗の処理を列 2 に置く）:

```json
{
  "name": "受付", "layout": "grid", "direction": "TB",
  "nodes": [
    {"id": "in", "label": "申請を入力", "pos": [1, 0]},
    {"id": "chk", "label": "不備は無い?", "shape": "decision", "pos": [1, 1]},
    {"id": "save", "label": "登録", "pos": [1, 2]},
    {"id": "back", "label": "不備を通知", "pos": [2, 1]}
  ],
  "edges": [
    {"from": "in", "to": "chk"},
    {"from": "chk", "to": "save", "label": "はい"},
    {"from": "chk", "to": "back", "label": "いいえ", "class": "ng"},
    {"from": "back", "to": "in", "class": "ng"}
  ]
}
```

スイムレーン（grid。位置は書かない）:

```json
{
  "name": "レビュー", "layout": "grid",
  "groups": [{"id": "l_dev", "label": "開発者", "kind": "lane"}, {"id": "l_rev", "label": "レビュアー", "kind": "lane"}],
  "nodes": [
    {"id": "fix", "label": "コード修正", "in": "l_dev"},
    {"id": "rv", "label": "レビュー", "in": "l_rev"},
    {"id": "ok", "label": "承認?", "shape": "decision", "in": "l_rev"}
  ],
  "edges": [
    {"from": "fix", "to": "rv"}, {"from": "rv", "to": "ok"},
    {"from": "ok", "to": "fix", "label": "差し戻し", "class": "ng"}
  ],
  "order": [{"axis": "y", "ids": ["l_dev", "l_rev"]}]
}
```
