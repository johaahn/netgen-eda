#pragma once
#include <geometry/shape.h>
#include <geometry/seg.h>
class PCB_TRACK {
public:
    virtual ~PCB_TRACK() {}
    const SHAPE* Shape(int) const { return nullptr; }
    int Net() const { return 0; }
    int GetWidth() const { return 0; }
    PCB_TRACK* Parent() { return nullptr; }
};
class PCB_VIA : public PCB_TRACK {};
