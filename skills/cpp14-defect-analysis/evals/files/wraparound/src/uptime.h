#ifndef UPTIME_H
#define UPTIME_H

#include <cstdint>

/** @brief 起動からの経過時間 [ms]。32bit で一周する */
std::uint32_t UptimeMs();

/** @brief ホストのテスト用に経過時間を決める */
void SetUptimeMs(std::uint32_t ms);

#endif  // UPTIME_H
