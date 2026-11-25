#pragma once
#include "time.h"
#include <array>
#include <cstdint>

namespace lab {
enum class Result { Success, RpcError, Mismatch };

struct Stats {
    void record(Result result, Clock::time_point sent, Clock::time_point received, const Phase& phase);
    static std::uint64_t bucketUpperBound(std::size_t index);
    void merge(const Stats& lane);
    std::uint64_t quantile(double fraction) const;

    static constexpr std::size_t fineBuckets = 1024;
    static constexpr std::size_t subdivisions = 64;
    static constexpr std::size_t totalBuckets = fineBuckets + 54 * subdivisions;

    std::array<std::uint64_t, totalBuckets> histogram{};
    std::uint64_t attempts = 0;
    std::uint64_t rpcErrors = 0;
    std::uint64_t mismatches = 0;
    std::uint64_t successes = 0;
    std::uint64_t drained = 0;
    std::uint64_t maximumNs = 0;
    double totalNs = 0;
    Clock::time_point lastCompletion{};
};


}  // namespace lab
