#pragma once
#include <geometry/shape.h>
class ZONE {
public:
    const SHAPE* Shape(int) const { return nullptr; }
    int Net() const { return 0; }
};
