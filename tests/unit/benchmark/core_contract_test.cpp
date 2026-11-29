#include "benchmark/config.h"
#include "benchmark/measurement.h"
#include "workload/echo.h"
#include "reporting/json_report.h"

#include <cassert>
#include <iostream>
#include <stdexcept>
#include <vector>

int main()
{
    const char *args[] = { "rpc", "client", "--concurrency", "2", "--payload", "256" };
    auto options = lab::parse(6, const_cast<char **>(args));
    assert(!options.server && options.concurrency == 2 && options.payload == 256);
    const char *invalid[] = { "rpc", "server", "--concurrency", "2" };
    bool rejected = false;
    try {
        lab::parse(4, const_cast<char **>(invalid));
    } catch (const std::invalid_argument &) {
        rejected = true;
    }
    assert(rejected);
    auto bytes = lab::makePayload(256);
    assert(bytes.size() == 256 && bytes[251] == 0 && bytes[255] == 4);
    assert(lab::makePayload(0).empty());

    const lab::Phase phase{ lab::Clock::time_point{}, lab::Clock::time_point{} + lab::seconds(1) };
    std::vector<lab::Stats> lanes(2);
    lanes[0].record(lab::Result::Success, phase.start, phase.start + lab::microseconds(1234), phase);
    lanes[1].record(lab::Result::Success, phase.start, phase.end + lab::microseconds(2), phase);
    lab::finishWarmup(lanes);
    assert(lab::report("contract", options, phase, lanes) == 0);
    lanes[0].record(lab::Result::RpcError, phase.start, phase.end, phase);
    lanes[1].record(lab::Result::Mismatch, phase.start, phase.end, phase);
    assert(lab::report("errors", options, phase, lanes) == 2);
    rejected = false;
    try {
        lab::finishWarmup(lanes);
    } catch (const std::runtime_error &) {
        rejected = true;
    }
    assert(rejected);
    assert(lanes[0].attempts == 2 && lanes[0].successes == 1 && lanes[0].rpcErrors == 1);
    assert(lanes[1].attempts == 2 && lanes[1].successes == 1 && lanes[1].mismatches == 1);
}
