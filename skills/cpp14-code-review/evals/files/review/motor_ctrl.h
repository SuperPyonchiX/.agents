#ifndef MOTOR_CTRL_H
#define MOTOR_CTRL_H

#include <cstdint>

namespace motor {

/** @brief PWM 出力 */
class IPwm {
public:
    virtual ~IPwm() = default;
    /**
     * @brief デューティを設定する
     * @retval true 設定できた
     * @retval false 出力段が異常で、前の値のまま
     */
    virtual bool SetDuty(std::uint32_t duty) = 0;
    virtual void Stop() = 0;
};

enum class Mode : std::uint8_t { kStop, kRun, kFault };

class MotorCtrl {
public:
    explicit MotorCtrl(IPwm& pwm);
    /**
     * @brief 目標の回転数を設定する
     * @param[in] request_rpm 回転数 [rpm]。0 以上
     * @retval true 設定した
     * @retval false 上限を超えた、または出力段が異常で設定できなかった
     */
    bool SetSpeed(double request_rpm);
    void Update(bool fault);

private:
    void MeasureSpeed();
    IPwm& pwm_;
    Mode mode_;
    std::int32_t rpm_;
    std::int32_t actual_rpm_;
};

}  // namespace motor

#endif  // MOTOR_CTRL_H
