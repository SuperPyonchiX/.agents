#include "gpio.h"

#include <cstdint>

// 番地とビットの位置は、マイコンのリファレンスマニュアルで決まっている。
void GpioInit()
{
    volatile std::uint32_t* const moder = reinterpret_cast<volatile std::uint32_t*>(0x40020000U);
    volatile std::uint32_t* const odr = reinterpret_cast<volatile std::uint32_t*>(0x40020014U);
    *moder |= 0x00000400U;
    *odr |= 0x00000020U;
}
