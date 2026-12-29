#pragma once
#include <vector>
#include <layer_ids.h>
class PCB_TRACK;
class BOARD {
public:
    int GetNetCode() const { return 0; }
    std::vector<PCB_TRACK*>& Tracks() { static std::vector<PCB_TRACK*> t; return t; }
};
