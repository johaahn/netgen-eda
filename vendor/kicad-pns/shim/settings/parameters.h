#pragma once
#include <settings/json_settings.h>
#include <string>
template <typename T> class PARAM {
public:
    PARAM(JSON_SETTINGS&, const std::string&, T& v) : m_v(v) {}
    PARAM(const char*, T* v, T d) : m_v(*v) {}
    PARAM(const char*, T& v) : m_v(v) {}
    T& m_v;
};

template <typename T, typename G = int, typename S = int> class PARAM_LAMBDA {
public:
    template <typename G2, typename S2> PARAM_LAMBDA(const std::string&, G2, S2) {}
    PARAM_LAMBDA(const std::string&) {}
    template <typename G2, typename S2, typename D> PARAM_LAMBDA(const std::string&, G2, S2, D) {}
};
template <typename T> class PARAM_ENUM {
public:
    template <typename A, typename B> PARAM_ENUM(const std::string&, T* v, T d, A, B) {}
};
