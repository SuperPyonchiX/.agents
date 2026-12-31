#include "uptime.h"

namespace {
constexpr std::uint32_t kBlinkMs = 250U;
std::uint32_t g_started_ms = 0U;
}

bool BlinkElapsed()
{
    if ((UptimeMs() - g_started_ms) >= kBlinkMs) {
        g_started_ms = UptimeMs();
        return true;
    }
    return false;
}
