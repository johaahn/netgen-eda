#pragma once
#include <wx/string.h>
#include <vector>
class wxPGChoices {
public:
    wxPGChoices() {}
    void Add(const wxString&, int = 0) {}
    void Clear() {}
    int GetCount() const { return 0; }
    wxString GetLabel(int = 0) const { return wxString(); }
    int GetValue(int = 0) const { return 0; }
    int GetIntValue() const { return 0; }
    int Index(const wxString&) const { return -1; }
    int Index(int) const { return -1; }
};
class wxPropertyGrid {};
