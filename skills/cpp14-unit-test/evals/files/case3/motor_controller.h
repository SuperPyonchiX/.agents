/**
 * @file motor_controller.h
 * @brief モーターの目標速度を管理する。
 */

#ifndef SAMPLE_MOTOR_CONTROLLER_H_
#define SAMPLE_MOTOR_CONTROLLER_H_

#include <cstdint>

namespace sample {

/** @brief 速度センサのインタフェース。 */
class ISpeedSensor
{
public:
    virtual ~ISpeedSensor() = default;

    /**
     * @brief 現在の回転数を読む。
     * @return 回転数 [rpm]
     * @sideeffect
     *   なし
     */
    virtual std::int32_t Read() const noexcept = 0;
};

/**
 * @brief 目標速度を受け付け、センサ値との差を返す。
 * @note ISpeedSensor はコンストラクタで注入する。
 */
class MotorController final
{
public:
    /** @brief 設定可能な最大速度 [rpm]。 */
    static constexpr std::int32_t kMaxSpeed = 3000;

    explicit MotorController(ISpeedSensor& sensor) noexcept;

    /**
     * @brief 制御を開始できる状態にする。
     * @retval true
     *   未初期化の状態から初期化した
     * @retval false
     *   既に初期化済みだった
     * @sideeffect
     *   初期化済みにし、目標速度を 0 にする。
     * @pre なし
     */
    bool Initialize() noexcept;

    /**
     * @brief 目標速度を設定する。
     * @param[in] speed 目標速度 [rpm]。有効範囲は 0 以上 kMaxSpeed 以下。
     * @retval true
     *   初期化済みで、speed が有効範囲内
     * @retval false
     *   未初期化
     * @retval false
     *   speed が有効範囲外
     * @sideeffect
     *   true のときだけ目標速度を speed にする。false のときは変えない。
     * @pre Initialize() が true を返していること
     */
    bool SetSpeed(std::int32_t speed) noexcept;

    /**
     * @brief 目標速度とセンサ値の差を返す。
     * @return 目標速度 - センサ値 [rpm]
     * @sideeffect
     *   なし
     * @note ISpeedSensor::Read() を1回だけ呼ぶ。
     */
    std::int32_t GetError() const noexcept;

    /**
     * @brief 現在の目標速度を返す。
     * @return 目標速度 [rpm]
     * @sideeffect
     *   なし
     */
    std::int32_t GetTargetSpeed() const noexcept;

private:
    ISpeedSensor& sensor_;
    std::int32_t target_speed_{0};
    bool initialized_{false};
};

}  // namespace sample

#endif  // SAMPLE_MOTOR_CONTROLLER_H_
