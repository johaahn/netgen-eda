#pragma once
#include <functional>
#include <vector>
#include <future>
class thread_pool {
public:
    template <typename F> void run(F&& f) { f(); }
    template <typename It, typename F> void run_range(It b, It e, F&& f) { for (auto i = b; i != e; ++i) f(i); }
    unsigned size() const { return 1; }
};
inline thread_pool& GetKiCadThreadPool() { static thread_pool tp; return tp; }
