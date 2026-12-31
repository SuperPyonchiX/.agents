#include "uptime.h"

namespace {
constexpr std::uint32_t kBeatMs = 1000U;
std::uint32_t g_next_beat_ms = 0U;
}

bool HeartbeatDue()
{
    if (UptimeMs() < g_next_beat_ms) {
        return false;
    }
    g_next_beat_ms = UptimeMs() + kBeatMs;
    return true;
}
