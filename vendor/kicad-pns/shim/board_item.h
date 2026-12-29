#pragma once
#include <geometry/shape.h>
class BOARD_ITEM {
public:
    virtual ~BOARD_ITEM() {}
    virtual const SHAPE* Shape(int) const { return nullptr; }
    int Net() const { return 0; }
    bool OfKind(int) const { return false; }
    int Kind() const { return 0; }
};
