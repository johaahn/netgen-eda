#pragma once
#include <cstdint>
struct PCB_IU_SCALE { double IU_PER_MM; double IU_PER_MILS; };
extern const PCB_IU_SCALE pcbIUScale;
inline int KiROUND(double v) { return (int)std::lround(v); }
#define MM_PER_IU (1.0 / pcbIUScale.IU_PER_MM)
#define IU_PER_MM pcbIUScale.IU_PER_MM
