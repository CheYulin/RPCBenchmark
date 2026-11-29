#include "measurement.h"
#include <algorithm>
#include <bit>
#include <cmath>

namespace lab {
namespace {
constexpr auto startLead = milliseconds(30);
std::size_t histogramIndex(std::uint64_t us)
{
    if (us <= Stats::fineBuckets) {
        return us - 1;
    }
    const auto exponent = std::bit_width(us - 1) - 1;
    const auto base = std::uint64_t{ 1 } << exponent;
    const auto offset = (us - 1 - base) >> (exponent - 6);
    return Stats::fineBuckets + (exponent - 10) * Stats::subdivisions + offset;
}

std::uint64_t ceilUs(std::uint64_t ns)
{
    return std::max<std::uint64_t>(1, (ns + 999) / 1000);
}

}  // namespace

std::uint64_t Stats::bucketUpperBound(std::size_t index)
{
    if (index < Stats::fineBuckets) {
        return index + 1;
    }
    const auto coarse = index - Stats::fineBuckets;
    const auto exponent = 10 + coarse / Stats::subdivisions;
    const auto part = 1 + coarse % Stats::subdivisions;
    if (exponent == 63 && part == Stats::subdivisions)
        return UINT64_MAX;
    return (std::uint64_t{ 1 } << exponent) + part * (std::uint64_t{ 1 } << (exponent - 6));
}

Phase schedulePhase(seconds length)
{
    const auto start = Clock::now() + startLead;
    return { start, start + length };
}

void Stats::record(Result result, Clock::time_point sent, Clock::time_point received, const Phase &phase)
{
    ++attempts;
    lastCompletion = received;
    drained += received >= phase.end;
    if (result == Result::RpcError) {
        ++rpcErrors;
    } else if (result == Result::Mismatch) {
        ++mismatches;
    } else {
        ++successes;
        const auto ns =
            static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(received - sent).count());
        totalNs += static_cast<double>(ns);
        maximumNs = std::max(maximumNs, ns);
        ++histogram[histogramIndex(ceilUs(ns))];
    }
}

void Stats::merge(const Stats &lane)
{
    attempts += lane.attempts;
    rpcErrors += lane.rpcErrors;
    mismatches += lane.mismatches;
    successes += lane.successes;
    drained += lane.drained;
    maximumNs = std::max(maximumNs, lane.maximumNs);
    totalNs += lane.totalNs;
    lastCompletion = std::max(lastCompletion, lane.lastCompletion);
    for (std::size_t i = 0; i < histogram.size(); ++i) {
        histogram[i] += lane.histogram[i];
    }
}

std::uint64_t Stats::quantile(double fraction) const
{
    const auto rank = static_cast<std::uint64_t>(std::ceil(fraction * static_cast<double>(successes)));
    std::uint64_t found = 0;
    for (std::size_t i = 0; i < histogram.size(); ++i) {
        found += histogram[i];
        if (rank > 0 && found >= rank) {
            return std::min(ceilUs(maximumNs), bucketUpperBound(i));
        }
    }
    return 0;
}

}  // namespace lab
