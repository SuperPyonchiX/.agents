#include "app.h"

#include "motor.h"

Motor* FindMotor(std::uint8_t id);  // 見つからなければ nullptr を返す

void App::Tick()
{
    Motor* const motor = FindMotor(0U);
    if (motor == nullptr)
    {
        return;
    }
    motor->Run();
}

void App::Stop()
{
    Motor* const motor = FindMotor(1U);
    motor->Stop();
}

void App::Init()
{
    period_ms_ = 10U;
    retry_ = 3U;
}
