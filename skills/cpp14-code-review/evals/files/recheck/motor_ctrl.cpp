/**
 * @file motor_ctrl.cpp
 * @brief モーター制御（回転数の設定と状態の監視）
 */
#include "motor_ctrl.h"

namespace motor {

constexpr std::uint32_t kPwmPeriod = 10'000U;  // PWM 周期 [タイマカウント]
constexpr std::int32_t kMaxRpm = 3000;         // 回転数の上限 [rpm]

volatile std::uint32_t g_pulse_count = 0U;     // 割込みで加算する

void PulseIsr() noexcept
{
    ++g_pulse_count;
}

MotorCtrl::MotorCtrl(IPwm& pwm) : pwm_(pwm), mode_(Mode::kStop), rpm_(0)
{
}

bool MotorCtrl::SetSpeed(const double request_rpm)
{
    if (!((request_rpm >= 0.0) && (request_rpm <= static_cast<double>(kMaxRpm)))) {   // NaN もここで弾く
        return false;
    }
    const std::int32_t rpm = static_cast<std::int32_t>(request_rpm);  // 範囲を確かめてから整数にする
    const std::uint32_t duty = (kPwmPeriod * static_cast<std::uint32_t>(rpm)) / 3000U;
    if (!pwm_.SetDuty(duty)) {
        return false;
    }
    rpm_ = rpm;
    return true;
}

void MotorCtrl::Update(const bool fault)
{
    if (fault) {
        mode_ = Mode::kFault;
    } else {
        mode_ = Mode::kRun;
    }

    switch (mode_) {
    case Mode::kFault:
        pwm_.Stop();
        rpm_ = 0;
        break;
    case Mode::kStop:
        rpm_ = 0;
        break;
    case Mode::kRun:
        MeasureSpeed();
        break;
    default:
        break;
    }
}

void MotorCtrl::MeasureSpeed()
{
    const std::uint32_t count = g_pulse_count;
    g_pulse_count = 0U;  // 次の周期のために戻す
    actual_rpm_ = static_cast<std::int32_t>(count * 60U / 20U);
}

}  // namespace motor
