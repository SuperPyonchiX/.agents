# ポンプ制御 詳細設計（抜粋）

## クラス PumpController（名前空間 pump）

| 名前 | 戻り値 | 引数 | 可視性 | 説明 |
|---|---|---|---|---|
| Start | bool | std::int32_t duty | public | ポンプを duty [%] で動かす。動かせなければ false を返す |
| Stop | void | なし | public | ポンプを止める |

### 補足

- duty の有効範囲は別紙「駆動仕様」による（別紙は未添付）
- Stop は、止められなかったときに false を返す
