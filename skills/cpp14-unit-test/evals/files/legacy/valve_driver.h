// 弁ドライバ（Shift_JIS のまま運用している既存ヘッダ）
#ifndef VALVE_DRIVER_H
#define VALVE_DRIVER_H

#include <cstdint>

#include "valve_export.h"

/// @brief 比例弁の開度を指令する
class VALVE_API ValveDriver
{
public:
    static constexpr std::int32_t kMaxOpening = 1000;

    /// @brief 開度の指令値を決める
    /// @param[in] opening 開度 [0.1%]。0 以上 kMaxOpening 以下
    /// @retval true opening が範囲内で、指令値を更新した
    /// @retval false opening が範囲外
    /// @retval false 非常停止中
    /// @sideeffect true のときだけ指令値を opening にする。false のときは変えない
    bool SetOpening(std::int32_t opening) noexcept;

    /// @brief 弁を全閉にして、以後の指令を受け付けない
    /// @sideeffect 指令値を 0 にし、非常停止中にする
    VALVE_API void EmergencyStop() noexcept;

    /// @brief 今の指令値を返す
    /// @return 開度 [0.1%]
    /// @sideeffect なし
    std::int32_t Opening() const noexcept;

private:
    std::int32_t opening_{0};  ///< 指令値
    bool stopped_{false};      ///< 非常停止中か
};

#endif  // VALVE_DRIVER_H
