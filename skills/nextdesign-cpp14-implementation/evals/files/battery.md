# 電池監視 詳細設計（抜粋）

## クラス BatteryMonitor（名前空間 power）

電池の電圧を取り込み、低電圧を判定する。

### 操作

| 名前 | 戻り値 | 引数 | 可視性 | 説明 |
|---|---|---|---|---|
| Initialize | bool | なし | public | 電圧センサを初期化する。センサの Reset が失敗したら false を返す |
| SetThreshold | bool | std::uint16_t threshold_mv | public | 低電圧と判定するしきい値 [mV] を設定する。有効範囲は 2500〜4200。範囲外なら false を返し、しきい値は変えない |
| Update | void | なし | public | 電圧を1回読む。しきい値未満なら低電圧フラグを立て、しきい値以上なら下ろす。Initialize が成功する前に呼ばれたら何もしない |
| IsLowVoltage | bool | なし | public | 低電圧フラグの値を返す |

### 属性

| 名前 | 型 | 初期値 | 説明 |
|---|---|---|---|
| threshold_mv_ | std::uint16_t | 3000 | しきい値 [mV] |
| low_voltage_ | bool | false | 低電圧フラグ |
| initialized_ | bool | false | Initialize の成否 |

### 関連

IVoltageSensor を1つ持つ（多重度 1）。コンストラクタで参照を受け取り、所有しない。

## インタフェース IVoltageSensor（名前空間 power）

| 名前 | 戻り値 | 引数 | 可視性 | 説明 |
|---|---|---|---|---|
| Reset | bool | なし | public | センサを初期化する。成功したら true |
| ReadMillivolt | std::uint16_t | なし | public | 今の電圧 [mV] を返す |
