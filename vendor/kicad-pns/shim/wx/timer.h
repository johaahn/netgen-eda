#pragma once
#include <wx/string.h>
class wxTimer { public: void Start(int) {} void Stop() {} };
#include <chrono>
struct wxLongLong { long long v; long long GetValue() const { return v; } };
inline wxLongLong wxGetLocalTimeMillis() { return { std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count() }; }
