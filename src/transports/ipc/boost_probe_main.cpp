#include "lab.h"
#include <boost/interprocess/ipc/message_queue.hpp>
#include <atomic>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <thread>

namespace bip = boost::interprocess;
using MQ = bip::message_queue;
constexpr std::size_t maxPayload = 1024 * 1024;

// The harness owns a unique namespace and removes it even after a killed server.
int main(int argc, char **argv)
{
    try {
        if (argc < 3)
            throw std::invalid_argument("usage: boost-mq NAME server|client|cleanup [lab flags]");
        const std::string name = argv[1];
        if (name.empty() || name.size() > 80
            || name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
                   != std::string::npos)
            throw std::invalid_argument("invalid queue namespace");
        const auto reqName = name + "_req", repName = name + "_rep";
        if (std::string_view(argv[2]) == "cleanup") {
            MQ::remove(reqName.c_str());
            MQ::remove(repName.c_str());
            return 0;
        }
        auto options = lab::parse(argc - 1, argv + 1);
        if (options.workers != 1 || options.concurrency != 1 || options.handler_workers != 0)
            throw std::invalid_argument("probe requires --workers 1, concurrency 1, no handler pool");
        if (options.server) {
            lab::blockShutdownSignals();
            MQ requests(bip::create_only, reqName.c_str(), 1, maxPayload);
            MQ replies(bip::create_only, repName.c_str(), 1, maxPayload);
            std::atomic<bool> stop{ false };
            std::exception_ptr failure;
            std::thread worker([&] {
                try {
                    std::string data(maxPayload, '\0');
                    while (!stop.load()) {
                        MQ::size_type size{};
                        unsigned priority{};
                        if (!requests.timed_receive(data.data(), data.size(), size, priority,
                                                    std::chrono::system_clock::now() + lab::milliseconds(100)))
                            continue;
                        lab::handlerWork(lab::microseconds(options.handler_us));
                        if (!replies.timed_send(data.data(), size, 0,
                                                std::chrono::system_clock::now() + lab::seconds(1)))
                            throw std::runtime_error("response queue timed out");
                    }
                } catch (...) {
                    failure = std::current_exception();
                }
            });
            lab::ready();
            lab::waitForShutdown();
            stop = true;
            worker.join();
            if (failure)
                std::rethrow_exception(failure);
            return 0;
        }
        MQ requests(bip::open_only, reqName.c_str());
        MQ replies(bip::open_only, repName.c_str());
        const auto payload = lab::makePayload(options.payload);
        std::string response(maxPayload, '\0');
        auto run = [&](const lab::Phase &phase, lab::Stats &stats) {
            std::this_thread::sleep_until(phase.start);
            for (auto sent = lab::Clock::now(); sent < phase.end; sent = lab::Clock::now()) {
                // Boost 1.87 POSIX condition waits use CLOCK_REALTIME deadlines.
                // Latency and phase timing remain steady_clock via lab::Clock.
                const auto deadline = std::chrono::system_clock::now() + lab::milliseconds(options.timeout_ms);
                MQ::size_type size{};
                unsigned priority{};
                const bool ok = requests.timed_send(payload.data(), payload.size(), 0, deadline)
                                && replies.timed_receive(response.data(), response.size(), size, priority, deadline);
                const auto result = !ok                                                  ? lab::Result::RpcError
                                    : std::string_view(response.data(), size) == payload ? lab::Result::Success
                                                                                         : lab::Result::Mismatch;
                stats.record(result, sent, lab::Clock::now(), phase);
                // Stop after timeout; a late response must never count as the next request.
                if (!ok)
                    break;
            }
        };
        std::vector<lab::Stats> warmup(1), measured(1);
        run(lab::schedulePhase(lab::seconds(options.warmup)), warmup[0]);
        lab::finishWarmup(warmup);
        const auto phase = lab::schedulePhase(lab::seconds(options.duration));
        run(phase, measured[0]);
        return lab::report("boost_mq_probe", options, phase, measured);
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
