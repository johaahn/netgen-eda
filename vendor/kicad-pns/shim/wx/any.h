#pragma once
#include <wx/string.h>
class wxAny {
public:
    wxAny() {}
    template <typename T> wxAny(T) {}
    template <typename T> T As() const { return T(); }
    template <typename T> T RawAs() const { return T(); }
    template <typename T> bool GetAs(T*) const { return false; }
    template <typename T> bool CheckType() const { return false; }
    bool IsNull() const { return true; }
};
class wxAnyValueType {
public:
    virtual ~wxAnyValueType() {}
    template <typename T> bool CheckType() const { return false; }
};
class wxAnyValueBuffer {};
template <typename T> class wxAnyValueTypeImplBase {
public:
    virtual ~wxAnyValueTypeImplBase() {}
    virtual bool ConvertValue(const wxAnyValueBuffer&, wxAnyValueType*, wxAnyValueBuffer&) const { return false; }
    static T GetValue(const wxAnyValueBuffer&) { return T(); }
    static void SetValue(const T&, wxAnyValueBuffer&) {}
};
template <typename T> struct wxAnyValueTypeImpl : public wxAnyValueTypeImplBase<T> {
    static wxString GetTypeName() { return wxString(); }
    static T GetValue(const wxAnyValueBuffer& b) { return T(); }
    static void SetValue(const T& v, wxAnyValueBuffer& b) {}
};
#ifndef WX_DECLARE_ANY_VALUE_TYPE
#define WX_DECLARE_ANY_VALUE_TYPE(...)
#endif
#define wxANY_AS(any, type) ((type)0)
