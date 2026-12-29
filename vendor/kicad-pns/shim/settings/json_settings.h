#pragma once
#include <string>
class JSON_SETTINGS {
public:
    JSON_SETTINGS() {}
    template <typename T> T Get(const std::string&) const { return T(); }
    template <typename T> void Set(const std::string&, const T&) {}
};
