# .drawio の書き方

## 目次

- [骨格](#骨格)
- [既定の見た目（部品の表）](#既定の見た目部品の表)
- [物の形](#物の形)
- [枠](#枠)
- [線とラベル](#線とラベル)
- [突き抜け・重なりの直し方](#突き抜け・重なりの直し方)
- [日本語](#日本語)

D1 で `.drawio` を直接記述するとき（既定）と、D2・D3 で `.drawio` を直すときに読む。箱をどこに置くかは `composition.md` で決めてから書く。draw.io は非圧縮の XML をそのまま開けるので、圧縮しない。

## 骨格

```xml
<mxfile>
  <diagram id="page1" name="全体構成">
    <mxGraphModel dx="1200" dy="800" grid="1" gridSize="10" guides="1" page="1" pageWidth="1169" pageHeight="827">
      <root>
        <mxCell id="0"/>
        <mxCell id="1" parent="0"/>
        <!-- ここに vertex と edge を並べる。parent は通常 "1" -->
        <mxCell id="ecu" value="ECU" style="rounded=1;arcSize=16;absoluteArcSize=1;whiteSpace=wrap;html=1;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;" vertex="1" parent="1">
          <mxGeometry x="240" y="120" width="140" height="60" as="geometry"/>
        </mxCell>
      </root>
    </mxGraphModel>
  </diagram>
  <!-- ページを増やすときは diagram を並べる -->
</mxfile>
```

- `id="0"` と `id="1"` の2セルは必須。消さない
- id は意味のある英数字にする（`ecu`、`can_bus`、`e_ecu_can`）。直すときに探しやすい
- 座標は 10 の倍数、箱の幅は 20 の倍数にする（中心も 10 の倍数に乗り、後から人がそろえやすい）
- 図の左上を (20, 20) あたりから始める。pageWidth / pageHeight は A4 横（1169×827）が既定で、図がはみ出すときは図の大きさ＋20 に広げる

## 既定の見た目（部品の表）

依頼に見た目の指定が無ければ、**この表の style をそのまま使う**（自分で別の色・線の太さ・文字の大きさを選ばない）。

| 部品 | 大きさ | style |
|---|---|---|
| 箱（処理・ブロック） | 幅は文字に合わせる（`composition.md` 2節）×60 | `rounded=1;arcSize=16;absoluteArcSize=1;whiteSpace=wrap;html=1;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;` |
| 主役の箱（1枚に1つ） | 箱と同じ | 箱の色を `fillColor=#d5e8d4;strokeColor=#82b366;` に変え、`strokeWidth=2;` を足す |
| 補足つきの箱 | 高さ 70 | 箱と同じ style で、ラベルを `<b style="font-size: 16px">名前</b><br><font style="font-size: 12px">補足</font>` にする |
| 外部・対象外 | 箱と同じ | `rounded=0;whiteSpace=wrap;html=1;dashed=1;fontSize=14;fillColor=#f5f5f5;strokeColor=#666666;` |
| 異常・注意 | 箱と同じ | 箱の色を `fillColor=#f8cecc;strokeColor=#b85450;` に変える |
| 判断 | 140×80 | `rhombus;whiteSpace=wrap;html=1;fontSize=14;fillColor=#fff2cc;strokeColor=#d6b656;` |
| 開始・終了 | 110×50 | `ellipse;whiteSpace=wrap;html=1;fontSize=14;fillColor=#d5e8d4;strokeColor=#82b366;` |
| 状態 | 箱と同じ | `rounded=1;arcSize=40;whiteSpace=wrap;html=1;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;` |
| 開始点（状態遷移） | 20×20 | `ellipse;html=1;fillColor=#404040;strokeColor=#404040;noLabel=1;` |
| 幹線（バス） | 高さ 30 | `rounded=1;arcSize=50;whiteSpace=wrap;html=1;fontSize=14;fontStyle=1;fontColor=#ffffff;fillColor=#4a6fa5;strokeColor=none;` |
| 番号 | 28×28 | `ellipse;whiteSpace=wrap;html=1;aspect=fixed;fontSize=14;fontStyle=1;fontColor=#ffffff;fillColor=#404040;strokeColor=none;`（失敗の手順は `fillColor=#b85450`） |
| 番号の説明 | 番号の右に 8 あけ、上下の中心をそろえる（置き方は「線とラベル」） | `text;html=1;align=left;verticalAlign=middle;fontSize=14;`（失敗の手順は `fontColor=#b85450;`。2行は `<br>` で折り、動作の語を `<b>` で囲む） |
| 説明の文字 | 文字に合わせる | `text;html=1;align=left;verticalAlign=middle;fontSize=12;` |
| 論理ゲート（FTA） | 60×70 | `shape=mxgraph.electrical.logic_gates.logic_gate;operation=or;numInputs=1;direction=north;whiteSpace=wrap;html=1;fontSize=14;fillColor=#fff2cc;strokeColor=#404040;strokeWidth=1.5;`（AND は `operation=and`）。図形を回しているので、上の線は `entryX=1;entryY=0.5;`、下の線は `exitX=0;exitY=0.5;` につなぐ |
| 注記 | 160×60 | `shape=note;whiteSpace=wrap;html=1;size=14;fontSize=12;fillColor=#fff2cc;strokeColor=#d6b656;` |

ラベルの中の `<` `>` `"` は、XML では `&lt;` `&gt;` `&quot;` と書く。文字の大きさは、箱・枠の見出し・番号の説明が 14、線のラベル・補足・注記が 12、補足つきの箱の名前だけ 16。

色は意味で使い分ける。青＝通常、緑＝主役（フロー図では開始・終了）、灰の破線＝外部・対象外、赤＝異常・失敗、黄＝判断・注記。役割や種類で塗り分けるときは、青・緑・灰（`fillColor=#f5f5f5;strokeColor=#666666;`）の順に使う（色だけを変え、枠線は太くしない）。

## 物の形

実物のあるものは形で描くと、読まなくても何か分かる。箱の style の代わりに下の `shape=` を使い、ラベルは図形の下に出す。

`shape=<形>;html=1;verticalLabelPosition=bottom;verticalAlign=top;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;`

| 物 | 形（大きさ） | 線をつなげる辺 |
|---|---|---|
| サーバー / 記憶装置 | `mxgraph.networks.server`（60×70）/ `mxgraph.networks.storage`（60×60） | 上下左右 |
| PC / ノートPC / 画面 / タブレット / スマホ | `mxgraph.networks.terminal`（80×60）/ `mxgraph.networks.laptop`（80×60）/ `mxgraph.networks.monitor`（70×60）/ `mxgraph.networks.tablet`（60×70）/ `mxgraph.networks.mobile`（40×60） | 上下左右（ノートPC は上下だけ） |
| カメラ | `mxgraph.signs.tech.video_camera`（60×50） | 上下左右 |
| 人 / 複数の人 | `actor`（50×60）/ `mxgraph.networks.users`（80×60） | 左右と下 |
| 車 | `mxgraph.signs.transportation.car_3`（70×70） | 左右と上 |
| ルーター / スイッチ / ハブ / ファイアウォール | `mxgraph.networks.router`（60×60）/ `mxgraph.networks.switch`（60×60）/ `mxgraph.networks.hub`（80×30）/ `mxgraph.networks.firewall`（60×60） | 上下左右 |
| 鍵（施錠 / 解錠） | `mxgraph.networks.secured` / `mxgraph.networks.unsecure`（40×50） | 上下左右 |
| メモリカード / 設定（歯車） / メッセージ（封筒） | `mxgraph.gcp2.memory_card`（60×60）/ `mxgraph.gcp2.gear`（50×50）/ `message`（60×40） | 上下左右（歯車は下を除く） |

ラベルは図形の下に出るので、線は左右か上の辺の中央につなぐ。**下へ線を出すときは、ラベルを上に出す**（`verticalLabelPosition=top;verticalAlign=bottom;` に変える）。表に無い辺につなぐと、線の端が絵から離れて浮く。

ラベルを中に書ける形は、箱と同じ書き方で `verticalLabelPosition` を付けない。

| 物 | style の先頭（色・文字は箱と同じ） |
|---|---|
| データベース・記憶域（メモリ・フラッシュ） | `shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;size=12;`（120×80） |
| キュー・バッファ | 上の style に `direction=south;anchorPointDirection=0;` を足す（140×60。横倒しの筒になる） |
| 書類・ファイル / 書類の束 | `shape=document;whiteSpace=wrap;html=1;boundedLbl=1;`（140×70）/ `shape=mxgraph.flowchart.multi-document;whiteSpace=wrap;html=1;` |
| クラウド・社外のサービス | `shape=mxgraph.networks.cloud;whiteSpace=wrap;html=1;spacingTop=24;`（幅は文字＋60、高さ 100。下の線は中央に、左右の線は `exitY=0.7`・`entryY=0.7` につなぎ、相手の中心を雲の上端から 70 の高さに合わせる） |
| 装置の筐体（PLC・制御盤・専用機） | `shape=cube;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;darkOpacity=0.05;darkOpacity2=0.1;size=12;`（幅は箱と同じ決め方、高さ 80） |

- 使うのは構成図・概念図で、依頼の要素がその物そのもののときだけ。ソフト・機能・処理・状態は箱のまま。同じ段に物の形と箱を混ぜるなら、上下の中心をそろえる
- ラベルの出る側にある箱との間は、ラベルの高さ 20 を足してあける
- この表に無い `mxgraph.…` の名前を推測で書かない。名前が違うと、ただの四角になる

## 枠

囲み枠（システムの境界・層・まとまり）は次のコンテナにする。中の図形は `parent` を枠の id にし、**座標は枠の左上からの相対値**で書く。

```xml
<mxCell id="grp_ecu" value="ECU 内部" style="rounded=1;arcSize=6;absoluteArcSize=1;whiteSpace=wrap;html=1;verticalAlign=top;align=left;spacingTop=6;spacingLeft=12;fontSize=14;fontStyle=1;container=1;collapsible=0;fillColor=#f7f9fc;strokeColor=#a9b8cc;" vertex="1" parent="1">
  <mxGeometry x="200" y="80" width="400" height="140" as="geometry"/>
</mxCell>
<mxCell id="app" value="アプリ層" style="rounded=1;arcSize=16;absoluteArcSize=1;whiteSpace=wrap;html=1;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;" vertex="1" parent="grp_ecu">
  <mxGeometry x="30" y="50" width="140" height="60" as="geometry"/>
</mxCell>
```

- `container=1` で、中の図形が枠と一緒に動く。`collapsible=0` で、左上の折りたたみボタンを消す
- 中の図形の `y` は 50 から（40 未満は `check_drawio.py` が見出しへのかぶりとして ERROR にする）。左右と下の余白は 30
- 主役の枠は `fillColor=#eef7ec;strokeColor=#82b366;strokeWidth=2;` にする。枠の中に枠を入れるときは、内側の枠を `fillColor=#ffffff;` にする
- 線は枠そのもの（`source` / `target` を枠の id）にもつなげる
- 見出しに帯の区切り線が欲しいときだけ `swimlane;startSize=30;horizontal=1;collapsible=0;` を使い、中の図形の `y` は `startSize + 20` 以上にする

クラス図の箱は `swimlane;fontStyle=1;align=center;verticalAlign=top;childLayout=stackLayout;horizontal=1;startSize=30;horizontalStack=0;resizeParent=1;collapsible=0;html=1;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;` のコンテナにし、行を `text;html=1;align=left;verticalAlign=middle;spacingLeft=8;fontSize=12;strokeColor=none;fillColor=none;`（高さ 26、幅は箱と同じ、`y` は 30 から 26 ずつ）で積む。属性と操作の間には `line;strokeWidth=1;html=1;strokeColor=#6c8ebf;fillColor=none;noLabel=1;`（高さ 8）を挟む。幅は「いちばん長い行の半角の字数×7＋24」を 20 の倍数に切り上げ、全部のクラスで同じにする。抽象クラスは名前を `<i>` で囲む。ER図の表も同じ形で、区切り線は入れない。キーの行は `PK 会員ID`・`FK 本ID` と書き、キーでない行は `spacingLeft=27` で字下げする。

## 線とラベル

```xml
<mxCell id="e_sensor_ecu" value="CAN" style="edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;strokeColor=#404040;strokeWidth=1.5;fontSize=12;labelBackgroundColor=none;exitX=1;exitY=0.5;entryX=0;entryY=0.5;verticalAlign=bottom;spacingBottom=2;" edge="1" parent="1" source="sensor" target="ecu">
  <mxGeometry relative="1" as="geometry"/>
</mxCell>
```

- source / target は必ず指定する。座標だけで線を引くと、人が箱を動かしたときに線が付いてこない
- **出口と入口を明示する。** 省くと自動の経路が同じ列の箱を縦に突き抜けることがある。右へ出すなら `exitX=1;exitY=0.5;entryX=0;entryY=0.5;`、下へ出すなら `exitX=0.5;exitY=1;entryX=0.5;entryY=0;`
- 向き: 片方向は既定のまま、双方向は `startArrow=classic;`、矢印なしは `endArrow=none;`
- 種類: 主の流れは `strokeWidth=2.5;`、失敗・異常は `strokeColor=#b85450;fontColor=#b85450;dashed=1;`、任意・参照・対応づけ・無線は `dashed=1;`、幹線の枝は `endArrow=none;strokeColor=#4a6fa5;strokeWidth=2;`

**ラベルは線に重ねず、横線は上、縦線は右に置く。** 文字のそろえで置くと、人が箱を動かしてもラベルが付いてくる。

| 置き場所 | style に足すもの |
|---|---|
| 横線の上（既定） | `labelBackgroundColor=none;verticalAlign=bottom;spacingBottom=2;` |
| 縦線の右（既定） | `labelBackgroundColor=none;align=left;spacingLeft=6;` |
| 横線の下（往復の下の線） | `labelBackgroundColor=none;verticalAlign=top;spacingTop=2;` |
| 縦線の左 | `labelBackgroundColor=none;align=right;spacingRight=6;` |
| 線の上に重ねる（上のどれも置けないとき） | `labelBackgroundColor=#ffffff;` |

- `labelBackgroundColor` はどの場合も書く（無いと `check_drawio.py` が ERROR にする）
- ラベルを線に沿って動かすには `<mxGeometry x="-0.6" relative="1" as="geometry"/>`（-1 が出口、0 が中央、1 が入口）。**分岐から出る線は -0.6 前後にして、出口の近くに置く**
- **番号の丸と説明は線の子にする**（`parent` に線の id）。箱を動かしても線に付いてくる。位置は線の中点からのずれで書く:

  ```xml
  <mxCell id="n1" value="1" style="（部品の表の「番号」）" vertex="1" connectable="0" parent="e_sensor_ecu">
    <mxGeometry width="28" height="28" relative="1" as="geometry"><mxPoint x="-88" y="-39" as="offset"/></mxGeometry>
  </mxCell>
  ```

  説明の幅は、いちばん長い行の全角1字 14px・半角1字 8px で出す。横線の上: 丸は `x` = −（説明の幅＋36）÷2・`y` = −39、説明は `x` = 丸の `x`＋36・`y` = −45・高さ 40。説明が1行なら、どちらも `y` = −36・高さ 28。縦線の右: 丸は `x` = 10・`y` = −14、説明は `x` = 46・`y` = −20（1行なら −14）。線が枠をまたぐときは、枠の外（か中）の区間の中央へ `x` をずらす
- 右辺から出して右辺に入れるような線は、隣の箱から 10 しか離れない。`jettySize=20;`（離す量）を足す
- クラス図の関係: 汎化 `endArrow=block;endFill=0;endSize=12;`、実現はそれに `dashed=1;`、集約 `startArrow=diamondThin;startFill=0;startSize=14;endArrow=none;`、コンポジションは `startFill=1`、依存 `endArrow=open;endFill=0;dashed=1;`。多重度は線のラベルを `x="0.7"` に置く
- ER図の関係: 1対多は `startArrow=ERmandOne;endArrow=ERmany;startFill=0;endFill=0;startSize=10;endSize=10;`（1の側を source にする）。下限まで分かるときは `ERoneToMany`（1以上）・`ERzeroToMany`（0以上）・`ERzeroToOne`（0か1）に替える

## 突き抜け・重なりの直し方

指摘に「箱を上へ 18px か下へ 42px」のような動かす量が付いていたら、その量を箱の `mxGeometry` の `x`・`y` にそのまま足し引きする（目分量で動かさない）。

THROUGH（線が箱を突き抜ける）・OVERLAP（別々の線が重なる）・CROSS（交差）は、次の順に試す。上ほど効きやすく、壊しにくい。

1. **出口と入口を明示する**（上の「線とラベル」）
2. **箱の並びを変える**。つながる箱どうしを同じ行か同じ列に置く。間に無関係の箱があれば、行か列をずらす
3. **戻りの線（ループ）は図の外周を回す**。戻り先の上辺か下辺に入るよう `entryY=0` か `entryY=1` を指定し、`exitY` も同じ側にする
4. **分岐した線どうしが重なるなら、出口の位置をずらす**（`exitY=0.25` と `exitY=0.75` など）
5. **ラベルが別の線に乗る（LABEL）なら、反対側に置くか、`x` で線に沿ってずらす。** 同じ意味のラベルが何本もの線に付く（「ログ」×6 など）なら、ラベルは付けず、受け側の箱の名前で意味を伝える。往復の2本は出口・入口を上下にずらして平行に離す（`exitY=0.35` と `exitY=0.65`）
6. それでも直らないときだけ waypoint（`<Array as="points"><mxPoint x=".." y=".."/></Array>`）で経由点を置く。経由点は箱の無い通路（箱と箱の間隔の中央）に置く

見栄えの WARN は、書いてある量で直す。BEND は出入口を書いてある値にする、ALIGN・MARGIN は箱を動かす、GAP は間隔を同じ値にする、SHARED・FAR はラベルの `x` か置き方を変える、SMALL・PAGE は間隔を詰めるか用紙を広げる。

## 日本語

- **ファイルは UTF-8 で保存する。** PowerShell の `Set-Content` や `>` は既定で UTF-8 以外になり、日本語が `?` に化ける。ファイル書き込み用のツールがあればそれで書き、シェルで書くなら Python の `open(..., encoding="utf-8")` を使う。PowerShell 5.1 の `-Encoding utf8` は BOM 付きになるので使わない（`check_drawio.py` が文字化けを ERROR にする）
- ラベルに日本語をそのまま書いてよい。XML の特殊文字（`&` `<` `>` `"`）だけ `&amp;` `&lt;` `&gt;` `&quot;` にする
- 改行は `html=1` のもとで `&lt;br&gt;` と書く
