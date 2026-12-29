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
    bool m_EnableCacheFriendlyFracture = false;
    bool m_EnableFractureEdgeIndex = false;
    bool m_TriangulateDelaunayRefine = false;
    double m_TriangulateMinimumArea = 0;
    int m_TriangulateSimplificationLevel = 0;
    int m_PNSProcessClusterTimeout = 3600000; // shim: pas d'abort wallclock (détterminisme bit-exact R17 ; le check du vendor reste, jamais déclenché)
    int m_FollowBranchTimeout = 0;
};
