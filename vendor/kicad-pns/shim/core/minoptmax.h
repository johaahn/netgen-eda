#pragma once
#include <algorithm>
template <typename T> const T& min3(const T& a, const T& b, const T& c) { return std::min(a, std::min(b, c)); }
template <typename T> const T& max3(const T& a, const T& b, const T& c) { return std::max(a, std::max(b, c)); }
template <typename T = int> class MINOPTMAX {
public:
    T m_min{}, m_opt{}, m_max{};
    MINOPTMAX() {}
    MINOPTMAX(T a, T b, T c) : m_min(a), m_opt(b), m_max(c) {}
    T Clamp(T v) const { return std::clamp(v, m_min, m_max); }
    void SetMin(T v) { m_min = v; } void SetOpt(T v) { m_opt = v; } void SetMax(T v) { m_max = v; }
    T Min() const { return m_min; } T Opt() const { return m_opt; } T Max() const { return m_max; }
    bool Matches(T v) const { return v >= m_min && v <= m_max; }
    bool HasMin() const { return true; } bool HasMax() const { return true; } bool HasOpt() const { return true; }
};
