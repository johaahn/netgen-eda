#pragma once
#include <eda_units.h>
#include <base_units.h>
class UNITS_PROVIDER {
public:
    UNITS_PROVIDER(const PCB_IU_SCALE&, EDA_UNITS) {}
    EDA_UNITS GetUnits() const { return EDA_UNITS::MM; }
    double ToMM(double v) const { return v; }
};
