#pragma once
#include <cassert>
#define wxCHECK(cond, ret) ((void)0)
#define wxCHECK2(cond, ret) ((void)0)
#define wxASSERT(cond) assert(cond)
#define wxFAIL_MSG(msg) ((void)0)
