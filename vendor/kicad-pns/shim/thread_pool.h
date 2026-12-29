#pragma once
#include <functional>
#include <vector>
#include <future>
class thread_pool {
public:
    template <typename F> void run(F&& f) { f(); }
    template <typename It, typename F> void run_range(It b, It e, F&& f) { for (auto i = b; i != e; ++i) f(i); }
    unsigned size() const { return 1; }
    template <typename F> auto submit_loop(F&& f) { f(); struct R { void wait() {} }; return R(); }
    template <typename... A> auto submit_loop(A&&... a) { struct R { void wait() {} }; return R(); }
};
inline thread_pool& GetKiCadThreadPool() { static thread_pool tp; return tp; }
