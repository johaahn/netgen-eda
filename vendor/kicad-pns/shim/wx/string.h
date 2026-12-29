#pragma once
#include <string>
#include <cstdint>
class wxString : public std::string {
public:
    wxString() {}
    wxString(const char* s) : std::string(s ? s : "") {}
    wxString(const std::string& s) : std::string(s) {}
    static wxString FromUTF8(const char* s) { return wxString(s); }
    const char* utf8_str() const { return c_str(); }
    std::string ToStdString() const { return *this; }
    wxString& operator<<(const char* s) { append(s); return *this; }
    wxString& operator<<(const std::string& s) { append(s); return *this; }
    wxString& operator<<(int v) { append(std::to_string(v)); return *this; }
    wxString& operator<<(long v) { append(std::to_string(v)); return *this; }
    wxString& operator<<(unsigned v) { append(std::to_string(v)); return *this; }
    wxString& operator<<(double v) { append(std::to_string(v)); return *this; }
    bool IsEmpty() const { return empty(); }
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
