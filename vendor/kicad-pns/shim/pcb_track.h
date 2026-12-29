#pragma once
#include <board_item.h>
#include <netinfo.h>
#include <geometry/seg.h>
#include <math/vector2d.h>
class PCB_TRACK : public BOARD_ITEM {
public:
    int GetWidth() const { return 0; }
    bool HasSolderMask() const { return false; }
    int GetLocalSolderMaskMargin() const { return 0; }
    NETINFO_ITEM* GetNet() const { return nullptr; }
    bool IsOnLayer(int) const { return true; }
    KICAD_T Type() const { return PCB_SEGMENT_T; }
    VECTOR2I GetStart() const { return {}; }
    VECTOR2I GetEnd() const { return {}; }
};
class PCB_VIA : public PCB_TRACK {};
class PCB_ARC : public PCB_TRACK {
public:
    VECTOR2I GetStart() const { return {}; }
    VECTOR2I GetMid() const { return {}; }
    VECTOR2I GetEnd() const { return {}; }
};
