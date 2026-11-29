#include "lab.h"
#include <libipc/ipc.h>
#include <atomic>
#include <iostream>
#include <stdexcept>
#include <thread>

int main(int argc, char **argv)
{
    try {
        if (argc < 3)
            throw std::invalid_argument("usage: cpp-ipc-probe NAME server|client|cleanup [lab flags]");
        const std::string name = argv[1];
        if (name.empty() || name.size() > 80
            || name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
                   != std::string::npos)
            throw std::invalid_argument("invalid channel namespace");
        const auto reqName = name + "_req", repName = name + "_rep";
        if (std::string_view(argv[2]) == "cleanup") {
            ipc::channel::clear_storage(reqName.c_str());
            ipc::channel::clear_storage(repName.c_str());
            return 0;
        }
        const auto options = lab::parse(argc - 1, argv + 1);
        if (options.workers != 1 || options.concurrency != 1 || options.handler_workers != 0)
            throw std::invalid_argument("probe requires --workers 1, concurrency 1, no handler pool");
        if (!options.server && options.payload == 0)
            throw std::invalid_argument("cpp-ipc probe requires nonempty payload");
        if (options.server)
            lab::blockShutdownSignals();
        ipc::channel requests, replies;
        if (!requests.connect(reqName.c_str(), options.server ? ipc::receiver : ipc::sender)
            || !replies.connect(repName.c_str(), options.server ? ipc::sender : ipc::receiver))
            throw std::runtime_error("cannot connect shared memory channels");
        if (options.server) {
            std::atomic<bool> stop{ false };
            std::exception_ptr failure;
            std::thread worker([&] {
                try {
                    while (!stop.load()) {
                        auto data = requests.recv(100);
                        if (data.empty())
                            continue;
                        lab::handlerWork(lab::microseconds(options.handler_us));
                        // send() may force-push on timeout. Use try_send() to fail instead.
                        if (!replies.try_send(data.data(), data.size(), 1000))
                            throw std::runtime_error("response send failed");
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
        if (!requests.wait_for_recv(1, options.timeout_ms))
            throw std::runtime_error("server receiver not available");
        const auto payload = lab::makePayload(options.payload);
        auto run = [&](const lab::Phase &phase, lab::Stats &stats) {
            std::this_thread::sleep_until(phase.start);
            for (auto sent = lab::Clock::now(); sent < phase.end; sent = lab::Clock::now()) {
                bool ok = requests.try_send(payload.data(), payload.size(), options.timeout_ms);
                ipc::buffer reply;
                if (ok) {
                    const auto left = std::chrono::ceil<lab::milliseconds>(sent + lab::milliseconds(options.timeout_ms)
                                                                           - lab::Clock::now())
                                          .count();
                    if (left > 0)
                        reply = replies.recv(static_cast<std::uint64_t>(left));
                    ok = !reply.empty();
                }
                const auto result = !ok ? lab::Result::RpcError
                                    : std::string_view(static_cast<const char *>(reply.data()), reply.size()) == payload
                                        ? lab::Result::Success
                                        : lab::Result::Mismatch;
                stats.record(result, sent, lab::Clock::now(), phase);
                if (!ok)
                    break;
            }
        };
        std::vector<lab::Stats> warmup(1), measured(1);
        run(lab::schedulePhase(lab::seconds(options.warmup)), warmup[0]);
        lab::finishWarmup(warmup);
        const auto phase = lab::schedulePhase(lab::seconds(options.duration));
        run(phase, measured[0]);
        return lab::report("cpp_ipc_probe", options, phase, measured);
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
