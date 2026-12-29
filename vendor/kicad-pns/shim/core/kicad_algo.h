#pragma once
#include <algorithm>
namespace alg {
template <typename It1, typename It2>
auto lexicographical_compare_three_way(It1 f1, It1 l1, It2 f2, It2 l2) {
    return std::lexicographical_compare_three_way(f1, l1, f2, l2);
}
}
