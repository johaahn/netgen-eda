#pragma once
#include <functional>
#include <vector>
#include <future>
#include <cstddef>
class thread_pool {
public:
    template <typename F> void run(F&& f) { f(); }
    template <typename It, typename F> void run_range(It b, It e, F&& f) { for (auto i = b; i != e; ++i) f(i); }
    unsigned size() const { return 1; }
    // submit_loop(start, end, f, numBlocks) : exécution séquentielle déterministe (R17)
    template <typename F> auto submit_loop(int start, int end, F&& f, std::size_t = 1) {
        for (int i = start; i < end; i++) f(i);
        struct R { void wait() {} };
        return R();
    }
    template <typename F> auto submit_loop(F&& f) { f(); struct R { void wait() {} }; return R(); }
};
inline thread_pool& GetKiCadThreadPool() { static thread_pool tp; return tp; }
