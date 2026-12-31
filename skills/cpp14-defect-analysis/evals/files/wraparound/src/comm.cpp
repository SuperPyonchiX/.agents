#include "comm.h"

#include "uptime.h"

void Comm::Send() { deadline_ = UptimeMs() + kTimeoutMs; }

bool Comm::IsTimedOut() const { return UptimeMs() > deadline_; }
