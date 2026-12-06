# 単体テスト観点表

- 生成元: work/unit-test/spec.json

| テストID | 対象関数 | 区分 | 観点 | 事前条件 | 入力 | 期待結果 | 根拠 |
|---|---|---|---|---|---|---|---|
| UT_MotorController_SetSpeed_001 | MotorController::SetSpeed | 正常 | 範囲内の値を受け付ける | Initialize() が true | speed=1500 | 戻り値 true、GetTargetSpeed() が 1500 | @retval true: 初期化済みで、speed が有効範囲内 |
| UT_MotorController_SetSpeed_002 | MotorController::SetSpeed | 異常 | 未初期化を拒否する | なし（Initialize 未実行） | speed=1500 | 戻り値 false | @retval false: 未初期化 |
| UT_MotorController_SetSpeed_003 | MotorController::SetSpeed | 境界 | 上限超過を拒否する | Initialize() が true | speed=3001 | 戻り値 false、GetTargetSpeed() が 0 のまま | @retval false: speed が有効範囲外 |
