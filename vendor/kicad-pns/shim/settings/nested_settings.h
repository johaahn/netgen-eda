#pragma once
#include <string>
#include <settings/json_settings.h>
class SETTINGS_MANAGER {};
class NESTED_SETTINGS {
public:
    NESTED_SETTINGS(JSON_SETTINGS* = nullptr, const std::string& = "") {}
    NESTED_SETTINGS(const std::string&, SETTINGS_MANAGER*) {}
    NESTED_SETTINGS(const char*, int, JSON_SETTINGS*, const std::string& = "") {}
    std::vector<void*> m_params;
    bool LoadFromFile(const std::string&) { return false; }
    bool LoadFromFile() { return false; }
};
