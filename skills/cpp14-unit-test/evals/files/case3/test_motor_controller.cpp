#include "motor_controller.h"

#include <gmock/gmock.h>
#include <gtest/gtest.h>

namespace sample {
namespace {

class MockSpeedSensor : public ISpeedSensor
{
public:
    MOCK_METHOD(std::int32_t, Read, (), (const, noexcept, override));
};

class MotorControllerTest : public ::testing::Test
{
protected:
    ::testing::NiceMock<MockSpeedSensor> sensor_;
    MotorController sut_{sensor_};
};

/* UT_MotorController_SetSpeed_001 : 正常 — 範囲内の値を受け付ける */
TEST_F(MotorControllerTest, UT_MotorController_SetSpeed_001)
{
    ASSERT_TRUE(sut_.Initialize());
    EXPECT_TRUE(sut_.SetSpeed(1500));
    EXPECT_EQ(1500, sut_.GetTargetSpeed());
}

/* UT_MotorController_SetSpeed_002 : 異常 — 未初期化を拒否する */
TEST_F(MotorControllerTest, UT_MotorController_SetSpeed_002)
{
    EXPECT_FALSE(sut_.SetSpeed(1500));
}

/* UT_MotorController_SetSpeed_003 : 境界 — 上限超過を拒否し、目標速度を変えない */
TEST_F(MotorControllerTest, UT_MotorController_SetSpeed_003)
{
    ASSERT_TRUE(sut_.Initialize());
    EXPECT_FALSE(sut_.SetSpeed(MotorController::kMaxSpeed + 1));
    EXPECT_EQ(0, sut_.GetTargetSpeed());
}

}  // namespace
}  // namespace sample
