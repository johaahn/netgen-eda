#pragma once
#include <string>
#include <vector>
#include <map>
namespace nlohmann {
class json {
public:
    json() {}
    json(int) {}
    json(double) {}
    json(const char*) {}
    json(const std::string&) {}
    template <typename T> json(const T&) {}
    json& operator[](const std::string&) { return *this; }
    json& operator[](int) { return *this; }
    json& operator=(const json&) { return *this; }
    template <typename T> json& operator=(const T&) { return *this; }
    void push_back(const json&) {}
    std::string dump(int = -1) const { return "{}"; }
};
}
