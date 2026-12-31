#include "can.h"

#include <cstdint>

struct RpmFrame
{
    std::uint16_t id;
    std::uint16_t rpm;
};

// rx は CAN ドライバの受信バッファ（std::uint8_t の配列）の途中を指す。先頭の番地は偶数とは限らない。
std::uint16_t ReadRpm(const std::uint8_t* rx)
{
    const RpmFrame* const frame = reinterpret_cast<const RpmFrame*>(rx);
    return frame->rpm;
}
