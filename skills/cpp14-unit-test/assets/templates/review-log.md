# レビュー記録

- 対象: <リポジトリ / クラス名>
- 仕様: `work/unit-test/spec.json`
- 終わったクラス: <再開の目印。クラスごとに T3 まで終えたら足す>

状態が `open` の指摘が1件でも残っている間は次のフェーズへ進まない。
`accepted`（指摘を直さずに受け入れる）にできるのは**ユーザーの了承を得たときだけ**。

## 指摘一覧

`<RV-001>` のように山括弧で囲んだ行は書き方の見本で、`check_traceability.py` は数えない。最初の指摘を書いたら消す。

| ID | フェーズ | 対象 | 指摘 | 重大度 | 状態 | 対応/理由 |
|---|---|---|---|---|---|---|
| `<RV-001>` | T1 | MotorController::SetSpeed | @retval false の条件「未初期化」に対応する行がない | 高 | fixed | UT_MotorController_SetSpeed_004 を追加 |
| `<RV-002>` | T1 | MotorController::Calibrate | @pre「電源投入後1秒以上」を作る手段がない | 中 | accepted | 時刻源の差し替えが無いため見送り（ユーザー了承 <日付>） |
| `<RV-003>` | T2 | UT_MotorController_Update_007 | EXPECT_CALL が実装の呼び出し列の写しになっている | 中 | fixed | @note に書かれた順序だけに絞った |
| `<RV-004>` | T3 | UT_MotorController_SetSpeed_002 | テストの誤り: 事前条件の Initialize() を呼んでいなかった | 低 | fixed | Arrange に ASSERT_TRUE(sut_.Initialize()) を追加 |
| `<RV-005>` | T3 | UT_MotorController_Stop_003 | 実装の不具合: 停止後も GetTargetSpeed() が 0 にならない（@sideeffect と不一致） | 高 | reported | ユーザーに報告。テストは失敗のまま残す |

状態は `open` / `fixed` / `accepted` / `reported`（実装の不具合として報告済み）のどれか。

## 実装の不具合として報告したもの

| テストID | 期待（根拠） | 実測 | 報告日 |
|---|---|---|---|
| `<UT_MotorController_Stop_003>` | GetTargetSpeed() が 0（@sideeffect: 目標速度を 0 にする） | 停止前の値のまま | <日付> |
