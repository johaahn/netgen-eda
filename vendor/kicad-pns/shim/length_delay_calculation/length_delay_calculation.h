#pragma once
#include <cstdint>
#include <math/vector2d.h>
#include <geometry/shape_line_chain.h>
#include <kiid.h>
class PCB_VIA;
class PAD;
class LENGTH_DELAY_CALCULATION {
public:
    int64_t GetLength() const { return 0; }
    int64_t GetDelay() const { return 0; }
    static bool IsPointInsideViaPad(const PCB_VIA*, const VECTOR2I&, int) { return false; }
    static void OptimiseTraceInVia(SHAPE_LINE_CHAIN&, const PCB_VIA*, int) {}
    static void OptimiseTraceInPad(SHAPE_LINE_CHAIN&, const PAD*, int, const KIID&, const KIID&) {}
    static void OptimiseTraceInPad(SHAPE_LINE_CHAIN&, const PAD*, int) {}
};
