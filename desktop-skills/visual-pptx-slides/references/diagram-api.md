# diagram_core の使い方（作図の土台）

同じ図を PowerPoint（図形）と SVG の両方に出す。スクリプトの中身は読まなくてよい。この表だけで書ける。
完成例は `assets/examples/navy_diagram_deck.py`（表紙込み13枚。型 J〜R をすべて使い、PPTX と SVG を両方出す）。

## 基本の流れ

```python
from navy_parts import setup, cover, frame, finish, MX, CW, BY, BH, SW
from diagram_core import *
s = frame("章", "主張：X", lead="…", band="…", source=SRC, notes="…")   # 枠は navy_parts
c = Canvas("navy")                 # 図は Canvas に描く（インチ・pt）
lane_flow(c, MX, BY, CW, BH, ...)  # 部品・型の関数は第1引数に c
c.to_pptx(s)                       # PowerPoint の図形として載せる（文字は T: 名で検査対象）
svg = c.to_svg(view=(MX, 0.25, CW, 6.0), label="図の説明")   # 切り出した範囲の SVG（1in=144px）
```

- 本文領域は y = BY(2.15)〜BB(6.18)、x = MX(0.6)〜SW-MX(12.73)。
- 色は theme の色名。担当の色は `OWN`：`"AI"`→ai、`"人"`→human、`"機械"`→machine（各 `_soft` が淡色）。失敗は warn / accent_soft。
- **担当の3色は担当にだけ使う。** 条件・分類・グループの区別には、別に用意したグループ色 `group1`〜`group3`（紺・青緑・藤の落ち着いた3色。各 `_soft` が淡色）を使う。担当の色（橙・緑）を流用すると色の意味が崩れ、彩度の高い原色が並んで「機械が塗り分けた」見た目になる。
- 担当の色・グループ色はどちらも彩度を落としたトーンにしてある。原色に近い色（純色の青・橙・赤）を足さない。
- グループ色の塗り方：太い色枠で囲まず、淡色の面＋左端の細い色帯＋同じ色の札・線で示す。線は細め（1.5〜2pt）。
- 様式 st（書類・進み先の箱）：w 白 / g 情報 / h 人 / m 機械 / a AI / b 失敗 / d 対象外。
- navy_parts と一緒に `import *` しても名前はぶつからない（navy_parts の `arrow` は箱の間の直線、diagram_core は `arrow_to`）。
- 箱・札の中の1行のラベル（ID など）は PowerPoint で折り返さない設定になる。幅は文字幅から見積もるが、見積もりを外れると箱からはみ出すので、画像で確かめる。
- グループ化しない。文字は12pt以上。図中のラベルは1行7〜12字を目安に、明示の改行で2行まで。

## 基本要素（Canvas のメソッド）

| 呼び方 | 内容 |
|---|---|
| `c.rect(x,y,w,h, fill, line, lw, radius, dash, text, size, color, bold, align)` | 四角・角丸。text で中に文字 |
| `c.ellipse(cx,cy,w,h=None, fill, line, text, …)` | 丸・楕円 |
| `c.path([("M",x,y),("L",x,y),("C",x1,y1,x2,y2,x,y),("Z",)], fill, line, lw, dash, head, text)` | 自由な線・面。PowerPoint では自由図形になるので、図形の種類に縛られない |
| `c.poly(pts, fill, line, text)` | 閉じた多角形（path の省略形） |
| `c.line(x1,y1,x2,y2, color, lw, dash, head)` | 直線。head=True で矢じり |
| `c.text(x,y,w,h, text, size, color, bold, align, valign, mono)` | 枠なしの文字。mono=True で等幅（theme の mono_font） |

## 部品

| 呼び方 | 使いどころ |
|---|---|
| `box(c,x,y,w,h,text, fill,line,size,color)` | 角丸の箱。(x,y,w,h) を返す |
| `arrow_to(c,x1,y1,x2,y2, color)` / `curve(c,x1,y1,x2,y2, color)` / `elbow(c,pts, color, dash)` | 直線・曲線（横に膨らむ）・折れ線の矢印。差し戻しは elbow + dash |
| `link(c, a, b)` | 箱の縁から縁へ矢印。中点を返す（そこに doc_icon を置くと「受け渡す物」） |
| `doc(c,x,y,w,h, title, sub, st, bars, center)` / `doc_icon(c,cx,cy, st, label)` | 書類の形 / 小さな書類アイコン |
| `person(c,cx,cy,size,color)` / `eye(c,cx,cy)` / `mark(c,cx,cy,"ok"\|"ng")` | 人 / 「人が見る」の目 / ✓・× の丸 |
| `chip(c,x,y,text, fill,color,size,line,anchor)` | 文字幅に合わせた札。幅を返す |
| `chevron(c,x,y,w,h,text, fill,first)` | 矢羽根（段階） |
| `code_block(c,x,y,w, title, lines, hl={行: "link"\|"bad"}, size)` | コードの抜粋（等幅）。行の中心 y のリストと枠を返す。表の行と `curve` で結ぶと「表の行＝コードの行」を示せる |
| `lanes(c,x,y,w,h, names)` | 担当の帯。{表示名: 中心 y} を返す |
| `stepmap(c, steps, cur)` | 右上の現在地マップ。steps=[(担当, 名前)]、cur は1始まり。`frame(tab=None)` と組む |

## 図の型 J〜R

| 型 | 呼び方 | 使う場面・書き方のこつ |
|---|---|---|
| J 全体像 | `lane_flow(c,x,y,w,h, steps=[(担当,"① 動詞\n目的語")], artifacts=[(名前,st)], inputs=(ラベル,st), output=文字, loop=(元,先,ラベル))` | デッキの軸。工程6つまで。差し戻しは1本 |
| K 照合 | `match(c,x,y,w, left_ids, [(id,説明,"ok"), (None,説明,"ng:IDなし")], left_title, right_title, miss_label)` | 2つの一覧の過不足。左だけの ID に × |
| L ふるい | `sieve(c,x,y,w,h, kinds=[(項目,担当)], stages=[(担当,見出し,補足)])` | 種類ごとに誰がとらえるか。最後の段に残るリスク |
| M ランプ | `lamps(c,x,y,w, items=[(記号,ラベル)], title)` / `results=[("ok"\|"ng",理由)]` | 検査の仕組み（枠を返す）/ 結果の行 |
| N メーター | `gauge(c,x,y, levels, level, w, key, note)` | 段階のどこに設定するか。level=None で「設定なし」 |
| O 分かれ道 | `branch(c,x,y,w, 問い, [(答え,進み先,st)])` | 確認事項・判断基準。注意が要る先だけ st="b" |
| P 輪 | `cycle(c,cx,cy,r, [(担当,"1\n名前")], center)` | 毎回まわす工程。名前は4字以内 |
| Q 分解 | `fanout(c, {元:箱}, [(元,箱)], color_of)` | 条件→ケース、要求→関数。元ごとに色を揃える |
| R 推移 | `phases(c,x,y,w,h, steps=[(見出し,補足)], bands=[(ラベル,担当,[太さ×(段数+1)])], switch=(段,ラベル))` | 段階に沿って範囲が太る・細る（導入計画、移行） |

型に無い図は、基本要素と部品を組み合わせて描く。形の考え方と例は `references/mechanism-figures.md`（見本 `assets/examples/navy_mechanism_deck.py`）。新しく何度も使う形になったら、diagram_core に関数として足す。
