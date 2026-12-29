#pragma once
#include <wx/string.h>
class wxFileName { public: wxFileName() {} wxFileName(const wxString&) {} static bool IsFileWritable(const wxString&) { return true; } };
