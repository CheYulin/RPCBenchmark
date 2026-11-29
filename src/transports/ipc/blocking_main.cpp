// Additional blocking/notification experiment. The original concurrent.cpp stays unchanged.
// Each worker owns a set of lanes and one aggregate notification endpoint.
#include "lab.h"
#include <algorithm>
#include <atomic>
#include <charconv>
#include <cstring>
#include <iostream>
#include <memory>
#include <optional>
#include <stdexcept>
#include <thread>
#include <cstdlib>
#include <chrono>

#include "notification_transport.h"

static std::string env(const char *key, const char *fallback)
{
    const auto *value = std::getenv(key);
    return value ? value : fallback;
}
int main(int argc, char **argv)
{
    try {
        check(argc >= 4, "usage: ipc-ENGINE-blocking NAME LANES server|client|cleanup [lab flags]");
        const std::string name = argv[1], count = argv[2];
        check(!name.empty() && name.size() < 64
                  && name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
                         == std::string::npos,
              "invalid namespace");
        int lanes{};
        auto parsed = std::from_chars(count.data(), count.data() + count.size(), lanes);
        check(parsed.ec == std::errc{} && parsed.ptr == count.data() + count.size() && lanes > 0 && lanes <= 128,
              "invalid lanes");
        if (std::string_view(argv[3]) == "cleanup") {
            for (int i = 0; i < lanes; ++i) {
                Transport::cleanup(name + "_" + std::to_string(i));
                Wakeup::cleanup(name + "_w" + std::to_string(i));
            }
            return 0;
        }
        const auto options = lab::parse(argc - 2, argv + 2);
        const auto mode = env("IPC_WAIT_MODE", "block"), profile = env("IPC_PROFILE", "full");
        const bool blocking = mode == "block", idle = profile == "idle";
        check(blocking || mode == "poll", "invalid wait mode");
        check(profile == "full" || profile == "paced" || profile == "burst" || idle, "invalid profile");
        const double rate = std::stod(env("IPC_RATE", "1000"));
        check(rate > 0 && rate <= 1e9, "invalid pacing rate");
        check(
            options.handler_workers == 0 && (options.server || (options.concurrency == lanes && options.payload >= 16)),
            "unsupported options");
        const int workers = std::min(options.workers, lanes);
        if (options.server)
            lab::blockShutdownSignals();
        std::vector<std::unique_ptr<Wakeup>> wakes;
        for (int w = 0; w < workers; ++w)
            wakes.push_back(std::make_unique<Wakeup>(name + "_w" + std::to_string(w), options.server));
        std::vector<std::unique_ptr<Transport>> endpoints;
        for (int i = 0; i < lanes; ++i)
            endpoints.push_back(std::make_unique<Transport>(name + "_" + std::to_string(i), options.server));
        std::vector<std::exception_ptr> failures(workers);
        std::atomic<bool> stop{ false };
        const int notify_delay_us = std::stoi(env("IPC_NOTIFY_DELAY_US", "0"));
        auto notify = [&](int w) {
            if (notify_delay_us > 0)
                std::this_thread::sleep_for(lab::microseconds(notify_delay_us));
            wakes[w]->notify_peer();
        };
        if (options.server) {
            std::vector<std::thread> threads;
            for (int w = 0; w < workers; ++w)
                threads.emplace_back([&, w] {
                    try {
                        while (!stop.load(std::memory_order_relaxed)) {
                            if (blocking)
                                wakes[w]->clear();
                            bool progress = false;
                            for (int i = w; i < lanes; i += workers)
                                if (endpoints[i]->echo(lab::microseconds(options.handler_us))) {
                                    progress = true;
                                    if (blocking)
                                        notify(w);
                                }
                            if (blocking && !progress && !stop.load(std::memory_order_relaxed))
                                wakes[w]->wait(lab::Clock::now() + lab::seconds(1));
                        }
                    } catch (...) {
                        failures[w] = std::current_exception();
                    }
                });
            lab::ready();
            lab::waitForShutdown();
            stop = true;
            if (blocking)
                for (auto &wake : wakes)
                    wake->wake_self();
            for (auto &thread : threads)
                thread.join();
            std::cerr << "SERVER_WORKERS_STOPPED" << std::endl;
            for (auto &failure : failures)
                if (failure)
                    std::rethrow_exception(failure);
            return 0;
        }
        std::vector<std::string> payloads(lanes, lab::makePayload(options.payload));
        std::vector<std::uint64_t> sequences(lanes, 0), waits(workers, 0);
        auto run = [&](const lab::Phase &phase, std::vector<lab::Stats> &stats) {
            std::vector<std::thread> threads;
            for (int w = 0; w < workers; ++w)
                threads.emplace_back([&, w] {
                    try {
                        std::vector<lab::Clock::time_point> sent(lanes), due(lanes);
                        std::vector<bool> pending(lanes, false), failed(lanes, false);
                        const auto period = std::chrono::nanoseconds(static_cast<long long>(1e9 * lanes / rate));
                        for (int i = w; i < lanes; i += workers)
                            due[i] = phase.start + std::chrono::nanoseconds(static_cast<long long>(1e9 * i / rate));
                        std::this_thread::sleep_until(phase.start);
                        bool active = true;
                        while (active) {
                            if (blocking)
                                wakes[w]->clear();
                            active = false;
                            bool progress = false, any_pending = false;
                            auto scan_now = lab::Clock::now();
                            auto deadline =
                                scan_now >= phase.end ? scan_now + lab::milliseconds(options.timeout_ms) : phase.end;
                            for (int i = w; i < lanes; i += workers) {
                                if (failed[i])
                                    continue;
                                auto now = lab::Clock::now();
                                auto eligible = now;
                                if (profile == "paced")
                                    eligible = due[i];
                                if (profile == "burst") {
                                    auto us = std::chrono::duration_cast<lab::microseconds>(now - phase.start).count();
                                    if (us % 100000 >= 10000)
                                        eligible = phase.start + lab::microseconds((us / 100000 + 1) * 100000);
                                }
                                if (!idle && !pending[i] && now < phase.end && now >= eligible) {
                                    sent[i] = now;
                                    const std::uint64_t lane = i, sequence = ++sequences[i];
                                    std::memcpy(payloads[i].data(), &lane, 8);
                                    std::memcpy(payloads[i].data() + 8, &sequence, 8);
                                    endpoints[i]->send(payloads[i]);
                                    pending[i] = true;
                                    progress = true;
                                    if (blocking)
                                        notify(w);
                                    due[i] += period;  // fixed schedule, skip missed slots instead of catch-up bursts
                                    if (due[i] <= now)
                                        due[i] = now + period;
                                }
                                if (pending[i]) {
                                    const auto result = endpoints[i]->poll(payloads[i]);
                                    now = lab::Clock::now();
                                    if (result != Poll::Pending) {
                                        stats[i].record(
                                            result == Poll::Success ? lab::Result::Success : lab::Result::Mismatch,
                                            sent[i], now, phase);
                                        pending[i] = false;
                                        progress = true;
                                    } else if (now - sent[i] >= lab::milliseconds(options.timeout_ms)) {
                                        stats[i].record(lab::Result::RpcError, sent[i], now, phase);
                                        pending[i] = false;
                                        failed[i] = true;
                                    }
                                }
                                any_pending |= pending[i];
                                if (pending[i]) {
                                    const auto timeout = sent[i] + lab::milliseconds(options.timeout_ms);
                                    deadline = std::min(deadline, timeout);
                                } else if (!idle && now < phase.end && profile == "paced")
                                    deadline = std::min(deadline, due[i]);
                                else if (!idle && now < phase.end && profile == "burst")
                                    deadline = std::min(deadline, eligible);
                                active |= pending[i] || (!failed[i] && now < phase.end);
                            }
                            if (blocking && active && !progress) {
                                ++waits[w];
                                // No outstanding response: only our own pacing timer can
                                // enable work. Use a monotonic timer, not socket receive
                                // timeout granularity (SO_RCVTIMEO can round to ticks).
                                if (!any_pending)
                                    std::this_thread::sleep_until(deadline);
                                else
                                    wakes[w]->wait(deadline);
                            }
                        }
                    } catch (...) {
                        failures[w] = std::current_exception();
                    }
                });
            for (auto &thread : threads)
                thread.join();
            for (auto &failure : failures)
                if (failure)
                    std::rethrow_exception(failure);
        };
        std::vector<lab::Stats> warmup(lanes), measured(lanes);
        run(lab::schedulePhase(lab::seconds(options.warmup)), warmup);
        if (idle)
            std::cerr << "WARMUP_DONE successes=0" << std::endl;
        else
            lab::finishWarmup(warmup);
        std::fill(waits.begin(), waits.end(), 0);
        const auto phase = lab::schedulePhase(lab::seconds(options.duration));
        run(phase, measured);
        std::uint64_t total_waits = 0;
        for (auto n : waits)
            total_waits += n;
        std::cerr << "WAIT_STATS mode=" << mode << " profile=" << profile << " waits=" << total_waits << std::endl;
        const auto result = lab::report(engine, options, phase, measured);
        return idle ? 0 : result;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
