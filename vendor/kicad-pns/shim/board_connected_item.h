#include <netinfo.h>
#pragma once
#include <board_item.h>
class BOARD_CONNECTED_ITEM : public BOARD_ITEM {
public:
    bool IsConnected() const { return false; }
    class NETINFO_ITEM* GetNet() const { return nullptr; }
    NETCLASSPTR GetEffectiveNetClass() const { return nullptr; }
};
