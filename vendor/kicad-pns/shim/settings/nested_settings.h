#pragma once
#include <string>
class SETTINGS_MANAGER {};
class JSON_SETTINGS {};
class NESTED_SETTINGS {
public:
    NESTED_SETTINGS(JSON_SETTINGS* = nullptr, const std::string& = "") {}
    NESTED_SETTINGS(const std::string&, SETTINGS_MANAGER*) {}
};
