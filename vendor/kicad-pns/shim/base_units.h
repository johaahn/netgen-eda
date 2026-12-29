#pragma once
#include <cstdint>
struct PCB_IU_SCALE {
    double IU_PER_MM = 1000000.0; double IU_PER_MILS = 1000.0; double IU_PER_PS = 1.0;
    int mmToIU(double v) const { return (int)(v * IU_PER_MM); }
};
extern const PCB_IU_SCALE pcbIUScale;
inline int KiROUND(double v) { return (int)std::lround(v); }
#define MM_PER_IU (1.0 / pcbIUScale.IU_PER_MM)
