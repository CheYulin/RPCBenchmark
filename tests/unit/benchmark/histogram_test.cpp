#include "benchmark/measurement.h"
#include <cassert>
#include <chrono>
#include <cstdint>

int main()
{
    const lab::Phase phase{ lab::Clock::time_point{}, lab::Clock::time_point{} + lab::seconds(100) };
    for (std::uint64_t us = 1; us < 2000000; us += us < 3000 ? 1 : 137) {
        lab::Stats stats;
        stats.record(lab::Result::Success, phase.start, phase.start + lab::microseconds(us), phase);
        stats.record(lab::Result::Success, phase.start, phase.start + lab::microseconds(us * 2 + 10), phase);
        const auto bound = stats.quantile(0.5);
        assert(bound >= us);
        assert(us <= 1024 ? bound == us : (bound - us) * 64 <= us);
        std::uint64_t count{};
        for (auto n : stats.histogram)
            count += n;
        assert(count == 2 && stats.successes == 2);
    }
    lab::Stats tail;
    for (int i = 0; i < 998; ++i)
        tail.record(lab::Result::Success, phase.start, phase.start + lab::microseconds(2000), phase);
    tail.record(lab::Result::Success, phase.start, phase.start + lab::microseconds(6000), phase);
    tail.record(lab::Result::Success, phase.start, phase.start + lab::microseconds(12000), phase);
    assert(tail.quantile(.99) >= 2000 && tail.quantile(.99) <= 2032);
    assert(tail.quantile(.999) >= 6000 && tail.quantile(.999) <= 6094);
}
