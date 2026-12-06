#include "motor_controller.h"

namespace sample {

MotorController::MotorController(ISpeedSensor& sensor) noexcept : sensor_(sensor) {}

bool MotorController::Initialize() noexcept
{
    if (initialized_) {
        return false;
    }
    initialized_ = true;
    target_speed_ = 0;
    return true;
}

bool MotorController::SetSpeed(std::int32_t speed) noexcept
{
    if (!initialized_) {
        return false;
    }
    if ((speed < 0) || (speed > (kMaxSpeed + 1))) {
        return false;
    }
    target_speed_ = speed;
    return true;
}

std::int32_t MotorController::GetError() const noexcept
{
    return target_speed_ - sensor_.Read();
}

std::int32_t MotorController::GetTargetSpeed() const noexcept
{
    return target_speed_;
}

}  // namespace sample
