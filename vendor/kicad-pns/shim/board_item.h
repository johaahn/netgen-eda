#include <string>
#pragma once
#include <geometry/shape.h>
#include <layer_ids.h>
#include <kiid.h>
class BOARD_ITEM {
public:
    virtual ~BOARD_ITEM() {}
    virtual const SHAPE* Shape(int) const { return nullptr; }
    int Net() const { return 0; }
    bool OfKind(int) const { return false; }
    int Kind() const { return 0; }
    int GetLayer() const { return 0; }
    int Type() const { return 0; }
    KIID m_Uuid;
    BOARD_ITEM* Parent() { return nullptr; }
    bool IsConnected() const { return false; }
    std::string GetItemDescription() const { return {}; }
    template <typename U> std::string GetItemDescription(U*, bool = false) const { return {}; }
};
