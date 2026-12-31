#include <cstdio>

#include "comm.h"
#include "uptime.h"

static int g_failed = 0;
#define CHECK(expr) do { if (!(expr)) { std::printf("NG %s:%d %s\n", __FILE__, __LINE__, #expr); ++g_failed; } } while (false)

int main()
{
    Comm comm;
    SetUptimeMs(1000U);
    comm.Send();
    CHECK(!comm.IsTimedOut());
    SetUptimeMs(1000U + Comm::kTimeoutMs + 1U);
    CHECK(comm.IsTimedOut());
    std::printf(g_failed == 0 ? "OK\n" : "FAILED\n");
    return g_failed;
}
