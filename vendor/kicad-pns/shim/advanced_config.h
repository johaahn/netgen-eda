#pragma once
#include <string>
class ADVANCED_CFG {
public:
    static const ADVANCED_CFG& GetCfg() { static ADVANCED_CFG c; return c; }
    double m_MaxTangentAngleDeviation = 1.0;
    int m_MaxTrackLengthToKeep = 0;
    bool m_EnableRouterDump = false;
    bool m_ExtraFreeVias = false;
    int m_ShoveGrullo = 0;
};
