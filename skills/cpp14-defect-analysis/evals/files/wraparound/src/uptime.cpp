#include "uptime.h"

namespace {
std::uint32_t g_uptime_ms = 0U;
}

std::uint32_t UptimeMs() { return g_uptime_ms; }
void SetUptimeMs(const std::uint32_t ms) { g_uptime_ms = ms; }
