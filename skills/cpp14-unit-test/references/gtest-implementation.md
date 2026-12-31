# GoogleTest 実装と CMake 構成

## 目次

- [テスト名の規約](#テスト名の規約)
- [1テスト1観点](#1テスト1観点)
- [アサーションの選び方](#アサーションの選び方)
- [モック化](#モック化)
- [フィクスチャ](#フィクスチャ)
- [CMake 構成](#cmake-構成)
- [実行](#実行)
- [例外を使わない構成での異常系](#例外を使わない構成での異常系)
- [失敗したテストの扱い（T3）](#失敗したテストの扱いt3)
- [やってはいけないこと](#やってはいけないこと)


T2（テスト実装）と T3（実行ループ）で読む。`work/unit-test/test-design.md` の全行をテストに落とす。

## テスト名の規約

観点表のテストIDをそのまま使う。`check_traceability.py` はこの文字列一致で突合するので、崩さない。

```cpp
// UT_MotorController_SetSpeed_001
TEST_F(MotorControllerTest, UT_MotorController_SetSpeed_001)
{
    ...
}
```

- フィクスチャを使う場合は `TEST_F`、使わない場合は `TEST`
- テストスイート名は `<クラス名>Test`
- テストIDをコメントとしても直前行に置く（表とコードを目で追うため）

## 1テスト1観点

観点表の1行に対してテスト関数1個。**1つのテスト関数に複数の観点を詰めない**。失敗したときにどの観点が壊れたのか分からなくなる。

テスト本体は Arrange / Act / Assert の3ブロックに分け、観点表の「事前条件 / 入力 / 期待結果」がそれぞれに対応する形で書く。

```cpp
TEST_F(MotorControllerTest, UT_MotorController_SetSpeed_003)
{
    // Arrange: 事前条件 — Initialize 済み
    ASSERT_TRUE(sut_.Initialize());

    // Act: 入力 — 上限値 kMaxSpeed
    constexpr std::int32_t max_speed{MotorController::kMaxSpeed};
    const bool result = sut_.SetSpeed(max_speed);

    // Assert: 期待結果 — true、かつ目標値が反映される
    EXPECT_TRUE(result);
    EXPECT_EQ(max_speed, sut_.GetTargetSpeed());
}
```

クラスの中の `static constexpr` の定数は、上のように手元の変数に写してから使う。`EXPECT_EQ` は引数を参照で受けるので、`EXPECT_EQ(MotorController::kMaxSpeed, …)` と直接書くと、C++14 では定数の定義がクラスの外に要り、GCC で `undefined reference` になる（MSVC と、C++17 以降では出ない）。

事前条件の成立は `ASSERT_*` で書く（成立しなければ以降の検証に意味がないため）。本題の検証は `EXPECT_*` で書く（複数の期待結果をまとめて確認できる）。

## アサーションの選び方

| 場面 | 使うもの |
|---|---|
| 等値 | `EXPECT_EQ(期待値, 実測値)`。引数の順を逆にしない（失敗メッセージが逆になる） |
| 浮動小数 | `EXPECT_NEAR(期待値, 実測値, 許容誤差)`。`EXPECT_EQ` を使わない |
| 真偽 | `EXPECT_TRUE` / `EXPECT_FALSE`。`EXPECT_EQ(true, x)` にしない |
| 文字列 | `EXPECT_STREQ`（C 文字列）/ `EXPECT_EQ`（`std::string`） |
| 死ぬこと | `EXPECT_DEATH`。例外禁止構成でアサート停止を検証するとき |

## モック化

依存先がインタフェース（純粋仮想）で注入される形なら、gmock でモックにする。注入の形が無いときは後述の「インタフェースが無い依存」を使う。

```cpp
class MockSpeedSensor : public ISpeedSensor
{
public:
    MOCK_METHOD(std::int32_t, Read, (), (const, noexcept, override));
    MOCK_METHOD(bool, Reset, (), (noexcept, override));
};
```

- `MOCK_METHOD` は gmock 1.10 以降の書式を使う（`MOCK_CONSTx_METHOD` 系は使わない）
- 戻り値を使わない呼び出しは `ON_CALL` + `NiceMock` で黙らせ、**検証したい呼び出しだけ `EXPECT_CALL`** にする。すべてを `EXPECT_CALL` にすると、関係ない変更で大量に壊れる

### インタフェースが無い依存（リンク時の差し替え）

ハードウェアのレジスタ操作や自由関数を直接呼んでいて注入の形が無いときは、製品コードを変えずに、**同じ関数を定義したテスト用の偽の `.cpp` をリンクする**。

```cpp
// test/fakes/fake_adc.cpp  — 製品の adc.cpp の代わりにテストへリンクする
#include "drivers/adc.h"
namespace fake_adc { std::uint16_t next_value = 0U; std::int32_t read_count = 0; }
std::uint16_t Adc_Read(std::uint8_t /*channel*/) noexcept
{
    ++fake_adc::read_count;
    return fake_adc::next_value;
}
```

- CMake では、製品ライブラリから `adc.cpp` を外したテスト用のライブラリを作り、偽の `.cpp` と一緒にリンクする
- 偽の状態（`next_value` など）はフィクスチャの `SetUp()` で毎回初期化する。テスト間で持ち越さない
- インタフェースを足す・テンプレート引数にするなど製品コードの形を変える案は、ユーザーの合意を得てから入れる

### 相互作用のテスト（呼び出し順）

観点表で「区分 = 相互作用」の行は、順序または回数を検証する。

```cpp
TEST_F(MotorControllerTest, UT_MotorController_Update_007)
{
    ::testing::InSequence seq;
    EXPECT_CALL(sensor_, Read()).Times(1).WillOnce(::testing::Return(100));
    EXPECT_CALL(driver_, Apply(100)).Times(1);

    sut_.Update();
}
```

## フィクスチャ

```cpp
class MotorControllerTest : public ::testing::Test
{
protected:
    void SetUp() override { /* 各テスト前に毎回実行される */ }
    void TearDown() override { /* 後始末 */ }

    ::testing::NiceMock<MockSpeedSensor> sensor_;
    ::testing::NiceMock<MockMotorDriver> driver_;
    MotorController sut_{sensor_, driver_};
};
```

- テスト対象は `sut_`（system under test）で統一する
- **フィクスチャ間で状態を共有しない**。`static` なメンバや global を使わない。テストの実行順に依存すると、単体で走らせたときだけ落ちる

## CMake 構成

```cmake
cmake_minimum_required(VERSION 3.14)
project(<project> CXX)

set(CMAKE_CXX_STANDARD 14)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(MSVC)
  set(<project>_warnings /W4 /WX /utf-8)   # ソースが Shift_JIS なら /utf-8 を外す
else()
  set(<project>_warnings -Wall -Wextra -Werror)
endif()

# 製品コード（テストから参照するためライブラリにする）
add_library(<project>_lib STATIC src/motor_controller.cpp ...)
target_include_directories(<project>_lib PUBLIC include)
target_compile_options(<project>_lib PRIVATE ${<project>_warnings})

enable_testing()
find_package(GTest REQUIRED)          # 見つからない場合は、下の FetchContent に置き換える

add_executable(<project>_test test/test_motor_controller.cpp ...)
target_compile_options(<project>_test PRIVATE ${<project>_warnings})
target_link_libraries(<project>_test PRIVATE <project>_lib GTest::gtest_main GTest::gmock)

include(GoogleTest)
gtest_discover_tests(<project>_test)
```

要点。

- 製品コードは**ライブラリにしてから**テストとリンクする。テスト実行ファイルに `.cpp` を直接並べない
- `gtest_discover_tests` を使う。`add_test` に手で1件ずつ書かない
- MSVC の `/utf-8` は、BOM の無い UTF-8 のソースに日本語があるときに要る。無いと Shift_JIS として読まれ、警告 C4819 が `/WX` で止まる
- 警告の指定は自分のターゲットだけに付ける。`add_compile_options` で全体に付けると、取得した GoogleTest のビルドまで警告で止まることがある
- `find_package(GTest REQUIRED)` が失敗する環境では、次の形で取得する。どちらを使ったかは完了報告に書く

  ```cmake
  include(FetchContent)
  FetchContent_Declare(googletest
    GIT_REPOSITORY https://github.com/google/googletest.git
    GIT_TAG        v1.16.0)               # C++14 で使える最後の系列。1.17 から C++17 が要る
  set(gtest_force_shared_crt ON CACHE BOOL "" FORCE)   # Windows で製品側と実行時ライブラリをそろえる
  FetchContent_MakeAvailable(googletest)
  ```

  出典: [1.16.0](https://github.com/google/googletest/releases/tag/v1.16.0)・[1.17.0](https://github.com/google/googletest/releases/tag/v1.17.0) のリリースノート

### カバレッジ

構成に含める場合のみ。GCC / Clang なら:

```cmake
option(ENABLE_COVERAGE "Enable coverage" OFF)
if(ENABLE_COVERAGE)
  target_compile_options(<project>_lib PRIVATE --coverage -O0 -g)
  target_link_options(<project>_lib PRIVATE --coverage)
  target_link_options(<project>_test PRIVATE --coverage)
endif()
```

計測と一覧の出し方。

| 環境 | コマンド |
|---|---|
| GCC・Clang + gcovr | `gcovr -r . --filter src/ --txt --branches`（行と分岐の未通過を出す） |
| GCC + lcov | `lcov -c -d build -o cov.info` のあと `genhtml cov.info -o work/unit-test/coverage` |
| MSVC + OpenCppCoverage | `OpenCppCoverage --sources src -- build\Debug\<project>_test.exe` |

計測ツールが無ければ**無理に導入しない**。取得しなかったことと理由を T4 の報告に書く。

未通過の分岐を埋めるテストを、実装を見て足さない。その分岐の振る舞いが Doxygen に書かれていれば観点表の不足なので T1 に戻って行を足す。書かれていなければ「仕様に無い分岐」としてユーザーに示す。

## 実行

```
cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug
cmake --build build
ctest --test-dir build --output-on-failure
```

Visual Studio のように1つのビルド先に複数の構成を持つときは、構成を `cmake --build build --config Debug` と `ctest --test-dir build -C Debug --output-on-failure` で選ぶ（`CMAKE_BUILD_TYPE` は使われない）。

結果のログを保存して検査にかける。

```
ctest --test-dir build --output-on-failure > work/unit-test/test-log.txt 2>&1
python scripts/check_test_results.py --design work/unit-test/test-design.md --log work/unit-test/test-log.txt --tests test/
```

PowerShell の `>` は UTF-16 で保存することがある。`check_test_results.py` はどちらも読める。

## 例外を使わない構成での異常系

例外禁止（`-fno-exceptions`）の構成では、異常系は戻り値で確かめる。アサートで止まることが Doxygen に書かれている関数だけ `EXPECT_DEATH` を使う。

```cpp
TEST(RingBufferDeathTest, UT_RingBuffer_Pop_004)
{
    RingBuffer sut{};
    EXPECT_DEATH(sut.Pop(), "");   // @pre 違反: 空のバッファからの取り出しでアサート停止
}
```

- デステストのスイート名は `...DeathTest` で終える（GoogleTest が先に実行する）
- リリースビルドで `assert` が消える構成では、デステストは Debug ビルドでだけ意味を持つ。どちらで回したかを報告に書く

## 失敗したテストの扱い（T3）

失敗は SKILL.md の T3 の表で分類する。分類ごとの直し方。

| 分類 | やること | やらないこと |
|---|---|---|
| テストの誤り | 観点表に合わせてテストを直す。`review-log.md` に「T3・テストの誤り・何を直したか」を記録 | 期待値を実測値に合わせる |
| 実装の不具合 | テストID・期待値・実測値・根拠（@retval など）を表にしてユーザーに報告し、失敗のまま残す | 実装を直す、テストを外す |
| 仕様の曖昧さ | 観点表の未確定事項に足してユーザーに確認する | どちらかに決めて進める |

## やってはいけないこと

- 失敗するテストを `DISABLED_` にする、`GTEST_SKIP()` で飛ばす、アサーションを消す
- 実測値を期待値として書き直す（期待値は Doxygen から決まる。実装から決めない）
- テストのために製品コードの可視性を緩める（`#define private public`、`friend` の追加を含む）
- 1つのテストに `EXPECT_CALL` を大量に並べ、実装の呼び出し順をそのまま写す
