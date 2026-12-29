#pragma once
#include <algorithm>
template <typename T> const T& min3(const T& a, const T& b, const T& c) { return std::min(a, std::min(b, c)); }
template <typename T> const T& max3(const T& a, const T& b, const T& c) { return std::max(a, std::max(b, c)); }
template <typename T> T KissClamp(T v, T lo, T hi) { return std::clamp(v, lo, hi); }
