#pragma once
#include "../benchmark/time.h"
#include <string>

namespace lab {
void handlerWork(microseconds duration);
std::string makePayload(int bytes);

}  // namespace lab
