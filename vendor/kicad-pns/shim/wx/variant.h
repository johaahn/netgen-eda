#pragma once
#include <string>
#include <wx/string.h>
class wxAny;
class wxVariantData {
public:
    virtual ~wxVariantData() {}
    virtual bool Eq(wxVariantData&) const { return false; }
    virtual wxString GetType() const { return wxString(); }
    virtual bool Read(wxString&) { return false; }
    virtual bool Write(wxString&) const { return false; }
    virtual bool GetAsAny(wxAny*) const { return false; }
};
class wxVariant {
public:
    wxVariant() {}
    wxVariant(double) {}
    wxVariant(int) {}
    wxVariant(long) {}
    wxVariant(unsigned) {}
    wxVariant(bool) {}
    wxVariant(const wxString&) {}
    wxVariant(const char*) {}
    wxVariant(wxVariantData*) {}
    long GetLong() const { return 0; }
    int GetInteger() const { return 0; }
    double GetDouble() const { return 0; }
    bool GetBool() const { return false; }
    wxString GetString() const { return wxString(); }
    wxString GetType() const { return wxString(); }
    wxVariantData* GetData() const { return nullptr; }
    bool IsNull() const { return true; }
    template <typename T> T As() const { return T(); }
};
