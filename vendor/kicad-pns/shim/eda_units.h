#pragma once
enum class EDA_UNITS { MM = 0, Mils, Inches };
struct EDA_IU_SCALE { double IU_PER_MM = 1000000.0; double IU_PER_MILS = 1000.0; };
extern const EDA_IU_SCALE edaIUScale;
