#pragma once
#include <chrono>

namespace lab {
using Clock = std::chrono::steady_clock;
using std::chrono::milliseconds;
using std::chrono::microseconds;
using std::chrono::seconds;

struct Phase {
    Clock::time_point start;
    Clock::time_point end;
};

Phase schedulePhase(seconds length);

}  // namespace lab
