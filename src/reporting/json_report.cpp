#include "json_report.h"
#include <algorithm>
#include <iomanip>
#include <iostream>
#include <stdexcept>

namespace lab {
void ready()
{
    std::cout << "READY" << std::endl;
}

void finishWarmup(const std::vector<Stats>& lanes)
{
    Stats total;
    for (const auto& lane : lanes) {
        if (lane.successes == 0) {
            throw std::runtime_error("at least one lane had zero successful warmup requests");
        }
        total.merge(lane);
    }
    if (total.rpcErrors != 0 || total.mismatches != 0) {
        throw std::runtime_error("warmup had RPC errors or response mismatches");
    }
    std::cerr << "WARMUP_DONE successes=" << total.successes << std::endl;
}

int report(std::string_view framework, const Options& options, const Phase& phase, const std::vector<Stats>& lanes)
{
    Stats total;
    std::uint64_t activeLanes = 0;
    for (const auto& lane : lanes) {
        total.merge(lane);
        activeLanes += lane.attempts > 0;
    }
    const auto elapsed = std::chrono::duration<double>(std::max(phase.end, total.lastCompletion) - phase.start).count();
    const auto meanUs = total.successes == 0 ? 0.0 : total.totalNs / static_cast<double>(total.successes) / 1000.0;
    std::cout << std::fixed << std::setprecision(3)
              << "{\"framework\":\"" << framework << "\",\"workers\":" << options.workers
              << ",\"concurrency\":" << options.concurrency << ",\"payload\":" << options.payload
              << ",\"elapsed_s\":" << elapsed << ",\"attempts\":" << total.attempts
              << ",\"success\":" << total.successes << ",\"rpc_errors\":" << total.rpcErrors
              << ",\"mismatches\":" << total.mismatches << ",\"errors\":" << total.rpcErrors + total.mismatches
              << ",\"active_lanes\":" << activeLanes << ",\"drained\":" << total.drained
              << ",\"rps\":" << static_cast<double>(total.successes) / elapsed
              << ",\"samples\":" << total.successes << ",\"mean_us\":" << meanUs
              << ",\"p50_us\":" << total.quantile(0.50) << ",\"p95_us\":" << total.quantile(0.95)
              << ",\"p99_us\":" << total.quantile(0.99) << ",\"p999_us\":" << total.quantile(0.999)
              << ",\"max_us\":" << static_cast<double>(total.maximumNs) / 1000.0
              << ",\"histogram_schema\":\"us1_then_log64_v2\",\"histogram\":[";
    bool first = true;
    for (std::size_t i = 0; i < total.histogram.size(); ++i) {
        if (total.histogram[i] == 0) {
            continue;
        }
        if (!first) {
            std::cout << ',';
        }
        first = false;
        std::cout << '[' << Stats::bucketUpperBound(i) << ',' << total.histogram[i] << ']';
    }
    std::cout << "]}" << std::endl;
    return total.rpcErrors == 0 && total.mismatches == 0 && total.successes > 0
        && activeLanes == lanes.size() ? 0 : 2;
}


}  // namespace lab
