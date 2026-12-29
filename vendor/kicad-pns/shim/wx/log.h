#pragma once
#include <cstdio>
class wxString;
class wxLog {
public:
    static void EnableLogging(bool = true) {}
    static void DoLog(...) {}
    static bool IsLevelEnabled(int) { return false; }
    static bool IsLevelEnabled(int, const wxString&) { return false; }
};
#define wxLogTrace(...) ((void)0)
#define wxLogError(...) ((void)0)
#define wxLogWarning(...) ((void)0)
#define wxLogDebug(...) ((void)0)
#define wxLogInfo(...) ((void)0)
#define wxLog(...) ((void)0)
#define wxVLog(...) ((void)0)
#define wxT(x) x
#include <cstdarg>
#define wxLOG_COMPONENT 0
#define wxLOG_Debug 0
#define wxVLogWarning(...) ((void)0)
#define wxVLogError(...) ((void)0)
