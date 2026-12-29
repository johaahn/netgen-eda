#pragma once
#include <string>
class wxString;
class wxStringTokenizer {
public:
    wxStringTokenizer() {}
    bool HasMoreTokens() const { return false; }
    std::string GetNextToken() const { return {}; }
};
