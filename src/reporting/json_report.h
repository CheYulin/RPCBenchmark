#pragma once
#include "../benchmark/config.h"
#include "../benchmark/measurement.h"
#include <string_view>
#include <vector>

namespace lab {
void ready();
void finishWarmup(const std::vector<Stats>& lanes);
int report(std::string_view framework, const Options& options, const Phase& phase, const std::vector<Stats>& lanes);

}  // namespace lab
