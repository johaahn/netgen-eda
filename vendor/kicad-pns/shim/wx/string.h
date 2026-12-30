#include <cstdarg>
#include <cstdio>
#pragma once
#include <string>
#include <cstdint>
class wxString : public std::string {
public:
    wxString() {}
    wxString(const char* s) : std::string(s ? s : "") {}
    wxString(const std::string& s) : std::string(s) {}
    wxString(const wchar_t*) : std::string() {}
    wxString(const wchar_t*, size_t) : std::string() {}
    static wxString FromUTF8(const char* s) { return wxString(s); }
    const char* utf8_str() const { return std::string::c_str(); }
    struct CStr { const char* p; const char* AsChar() const { return p; } operator const char*() const { return p; } };
    CStr c_str() const { return CStr{ std::string::c_str() }; }
    std::string ToStdString() const { return *this; }
    wxString& operator<<(const char* s) { append(s); return *this; }
    wxString& operator<<(const std::string& s) { append(s); return *this; }
    wxString& operator<<(int v) { append(std::to_string(v)); return *this; }
    wxString& operator<<(long v) { append(std::to_string(v)); return *this; }
    wxString& operator<<(unsigned v) { append(std::to_string(v)); return *this; }
    wxString& operator<<(double v) { append(std::to_string(v)); return *this; }
    bool IsEmpty() const { return empty(); }
    operator const char*() const { return std::string::c_str(); }
    static wxString FromAscii(const char* s) { return wxString(s); }
    static wxString Format(const char* fmt, ...) {
        va_list ap; va_start(ap, fmt);
        char buf[4096];
        vsnprintf(buf, sizeof(buf), fmt, ap);
        va_end(ap);
        return wxString(buf);
    }
    wxString& Append(const char* s) { append(s); return *this; }
    wxString& Append(const wxString& s) { append(s); return *this; }
    bool RemoveLast(size_t n = 1) { if (size() >= n) { resize(size() - n); return true; } return false; }
    wxString operator+(const wxString& o) const { return wxString((const std::string&)*this + o); }
};
#define _(s) wxString(s)
#define wxEmptyString wxString()
#define wxT(x) x
#include <cassert>
#ifndef wxASSERT
#define wxASSERT(cond) assert(cond)
#endif
#ifndef wxCHECK
#define wxCHECK(cond, ret) ((void)0)
#endif
#ifndef wxCHECK2
#define wxCHECK2(cond, ret) ((void)0)
#endif
#ifndef wxFAIL
#define wxFAIL ((void)0)
#define wxFAIL_MSG(m) ((void)0)
#endif
#ifndef wxASSERT_MSG
#define wxASSERT_MSG(cond, msg) assert(cond)
#endif
typedef char wxChar;
#ifndef wxCHECK_MSG
#define wxCHECK_MSG(cond, ret, msg) ((void)0)
#endif
#define wxS(x) x
#ifndef wxCHECK2_MSG
#define wxCHECK2_MSG(...) ((void)0)
#endif
#include <functional>
namespace std { template<> struct hash<wxString> { size_t operator()(const wxString& s) const noexcept { return hash<string>()(s); } }; }
#ifndef wxCHECK_RET
#define wxCHECK_RET(cond, ret) ((void)0)
#endif

typedef std::vector<wxString> wxArrayString;
inline size_t hash_val(const wxString& s) { return std::hash<std::string>()(s); }
