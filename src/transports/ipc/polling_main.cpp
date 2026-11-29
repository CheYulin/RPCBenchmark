// Fixed worker count, round-robin nonblocking lanes. This is a polling profile,
// separate from the original blocking C1 probes.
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

enum class Poll { Pending, Success, Mismatch };
constexpr std::size_t maxBytes = 1024 * 1024;
static void check(bool ok, const char *message)
{
    if (!ok)
        throw std::runtime_error(message);
}
static Poll compare(const void *data, std::size_t size, const std::string &expected)
{
    return size == expected.size() && std::memcmp(data, expected.data(), size) == 0 ? Poll::Success : Poll::Mismatch;
}

#if defined(IPC_BOOST)
#include <boost/interprocess/ipc/message_queue.hpp>
namespace bip = boost::interprocess;
constexpr auto engine = "boost_mq_poll";
class Transport {
    std::unique_ptr<bip::message_queue> in_, out_;
    std::string buffer_ = std::string(maxBytes, '\0');

public:
    Transport(const std::string &name, bool server)
    {
        const auto req = name + "_req", rep = name + "_rep";
        if (server) {
            in_ = std::make_unique<bip::message_queue>(bip::create_only, req.c_str(), 1, maxBytes);
            out_ = std::make_unique<bip::message_queue>(bip::create_only, rep.c_str(), 1, maxBytes);
        } else {
            in_ = std::make_unique<bip::message_queue>(bip::open_only, rep.c_str());
            out_ = std::make_unique<bip::message_queue>(bip::open_only, req.c_str());
        }
    }
    static void cleanup(const std::string &n)
    {
        bip::message_queue::remove((n + "_req").c_str());
        bip::message_queue::remove((n + "_rep").c_str());
    }
    void send(const std::string &p)
    {
        check(out_->try_send(p.data(), p.size(), 0), "Boost queue full");
    }
    Poll poll(const std::string &p)
    {
        bip::message_queue::size_type size{};
        unsigned priority{};
        if (!in_->try_receive(buffer_.data(), buffer_.size(), size, priority))
            return Poll::Pending;
        return compare(buffer_.data(), size, p);
    }
    void echo(lab::microseconds work)
    {
        bip::message_queue::size_type size{};
        unsigned priority{};
        if (!in_->try_receive(buffer_.data(), buffer_.size(), size, priority))
            return;
        lab::handlerWork(work);
        check(out_->try_send(buffer_.data(), size, 0), "Boost response queue full");
    }
};
#elif defined(IPC_CPP)
#include <libipc/ipc.h>
constexpr auto engine = "cpp_ipc_poll";
class Transport {
    ipc::channel in_, out_;

public:
    Transport(const std::string &name, bool server)
    {
        // A distinct prefix also isolates the library's 32-slot large-message
        // pool; distinct channel names alone still share that global pool.
        const ipc::prefix prefix{ name.c_str() };
        check(in_.connect(prefix, server ? "request" : "response", ipc::receiver), "cpp-ipc input");
        check(out_.connect(prefix, server ? "response" : "request", ipc::sender), "cpp-ipc output");
    }
    static void cleanup(const std::string &n)
    {
        ipc::channel::clear_storage(ipc::prefix{ n.c_str() }, "request");
        ipc::channel::clear_storage(ipc::prefix{ n.c_str() }, "response");
    }
    void send(const std::string &p)
    {
        check(out_.try_send(p.data(), p.size(), 1000), "cpp-ipc send failed");
    }
    Poll poll(const std::string &p)
    {
        auto data = in_.try_recv();
        return data.empty() ? Poll::Pending : compare(data.data(), data.size(), p);
    }
    void echo(lab::microseconds work)
    {
        auto data = in_.try_recv();
        if (data.empty())
            return;
        lab::handlerWork(work);
        check(out_.try_send(data.data(), data.size(), 1000), "cpp-ipc response failed");
    }
};
#elif defined(IPC_IOX)
#include <iox2/iceoryx2.hpp>
constexpr auto engine = "iceoryx2_poll";
constexpr auto ipcType = iox2::ServiceType::Ipc;
using Bytes = iox2::bb::Slice<uint8_t>;
using Service = iox2::PortFactoryRequestResponse<ipcType, Bytes, void, Bytes, void>;
using Client = iox2::Client<ipcType, Bytes, void, Bytes, void>;
using Server = iox2::Server<ipcType, Bytes, void, Bytes, void>;
using Pending = iox2::PendingResponse<ipcType, Bytes, void, Bytes, void>;
class Transport {
    iox2::Node<ipcType> node_;
    Service service_;
    std::optional<Client> client_;
    std::optional<Server> server_;
    std::optional<Pending> pending_;

public:
    Transport(const std::string &name, bool server)
        : node_(iox2::NodeBuilder().signal_handling_mode(iox2::SignalHandlingMode::Disabled).create<ipcType>().value()),
          service_(node_.service_builder(iox2::ServiceName::create(name.c_str()).value())
                       .request_response<Bytes, Bytes>()
                       .max_clients(1)
                       .max_servers(1)
                       .max_nodes(2)
                       .enable_safe_overflow_for_requests(false)
                       .enable_safe_overflow_for_responses(false)
                       .open_or_create()
                       .value())
    {
        if (server)
            server_.emplace(service_.server_builder()
                                .initial_max_slice_len(64)
                                .allocation_strategy(iox2::AllocationStrategy::PowerOfTwo)
                                .create()
                                .value());
        else
            client_.emplace(service_.client_builder()
                                .initial_max_slice_len(64)
                                .allocation_strategy(iox2::AllocationStrategy::PowerOfTwo)
                                .create()
                                .value());
    }
    static void cleanup(const std::string &)
    {
    }  // RAII removes services on graceful shutdown.
    void send(const std::string &p)
    {
        iox2::bb::ImmutableSlice<uint8_t> source(reinterpret_cast<const uint8_t *>(p.data()), p.size());
        auto loan = client_->loan_slice_uninit(p.size());
        check(loan.has_value(), "iceoryx2 request loan failed");
        auto sent = iox2::send(std::move(loan.value()).write_from_slice(source));
        check(sent.has_value(), "iceoryx2 request send failed");
        pending_.emplace(std::move(sent.value()));
    }
    Poll poll(const std::string &p)
    {
        auto received = pending_->receive();
        check(received.has_value(), "iceoryx2 response receive failed");
        if (!received.value().has_value())
            return Poll::Pending;
        auto bytes = received.value()->payload();
        const auto result = compare(bytes.data(), bytes.number_of_bytes(), p);
        pending_.reset();
        return result;
    }
    void echo(lab::microseconds work)
    {
        auto received = server_->receive();
        check(received.has_value(), "iceoryx2 request receive failed");
        if (!received.value().has_value())
            return;
        auto &active = received.value().value();
        auto source = active.payload();
        lab::handlerWork(work);
        auto loan = active.loan_slice_uninit(source.number_of_bytes());
        check(loan.has_value(), "iceoryx2 response loan failed");
        check(iox2::send(std::move(loan.value()).write_from_slice(source)).has_value(),
              "iceoryx2 response send failed");
    }
};
#endif

int main(int argc, char **argv)
{
    try {
        check(argc >= 4, "usage: ipc-ENGINE NAME LANES server|client|cleanup [lab flags]");
        const std::string name = argv[1], count = argv[2];
        check(!name.empty() && name.size() < 64
                  && name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
                         == std::string::npos,
              "invalid namespace");
        int lanes{};
        const auto parsed = std::from_chars(count.data(), count.data() + count.size(), lanes);
        check(parsed.ec == std::errc{} && parsed.ptr == count.data() + count.size() && lanes > 0 && lanes <= 128,
              "invalid lanes");
        if (std::string_view(argv[3]) == "cleanup") {
            for (int i = 0; i < lanes; ++i)
                Transport::cleanup(name + "_" + std::to_string(i));
            return 0;
        }
        auto options = lab::parse(argc - 2, argv + 2);
        check(options.handler_workers == 0, "no separate handler pool");
        check(options.server || (options.concurrency == lanes && options.payload >= 16),
              "client concurrency must match lanes; payload >=16");
        if (options.server)
            lab::blockShutdownSignals();
        const int workers = std::min(options.workers, lanes);
        // Each transport (including its iceoryx2 node) has exactly one worker owner.
        std::vector<std::unique_ptr<Transport>> endpoints;
        for (int i = 0; i < lanes; ++i)
            endpoints.push_back(std::make_unique<Transport>(name + "_" + std::to_string(i), options.server));
        std::vector<std::exception_ptr> failures(workers);
        std::atomic<bool> stop{ false };
        if (options.server) {
            std::vector<std::thread> threads;
            for (int w = 0; w < workers; ++w)
                threads.emplace_back([&, w] {
                    try {
                        while (!stop.load(std::memory_order_relaxed)) {
                            for (int i = w; i < lanes; i += workers)
                                endpoints[i]->echo(lab::microseconds(options.handler_us));
                        }
                    } catch (...) {
                        failures[w] = std::current_exception();
                    }
                });
            lab::ready();
            lab::waitForShutdown();
            stop = true;
            for (auto &t : threads)
                t.join();
            for (auto &e : failures)
                if (e)
                    std::rethrow_exception(e);
            return 0;
        }
        std::vector<std::string> payloads(lanes, lab::makePayload(options.payload));
        std::vector<std::uint64_t> sequences(lanes, 0);
        auto run = [&](const lab::Phase &phase, std::vector<lab::Stats> &stats) {
            std::vector<std::thread> threads;
            for (int w = 0; w < workers; ++w)
                threads.emplace_back([&, w] {
                    try {
                        std::vector<lab::Clock::time_point> sent(lanes);
                        std::vector<bool> pending(lanes, false), failed(lanes, false);
                        std::this_thread::sleep_until(phase.start);
                        bool active = true;
                        while (active) {
                            active = false;
                            for (int i = w; i < lanes; i += workers) {
                                if (failed[i])
                                    continue;
                                auto now = lab::Clock::now();
                                if (!pending[i] && now < phase.end) {
                                    sent[i] = now;
                                    const std::uint64_t lane = i, sequence = ++sequences[i];
                                    std::memcpy(payloads[i].data(), &lane, 8);
                                    std::memcpy(payloads[i].data() + 8, &sequence, 8);
                                    endpoints[i]->send(payloads[i]);
                                    pending[i] = true;
                                }
                                if (!pending[i])
                                    continue;
                                const auto response = endpoints[i]->poll(payloads[i]);
                                now = lab::Clock::now();
                                if (response != Poll::Pending) {
                                    stats[i].record(
                                        response == Poll::Success ? lab::Result::Success : lab::Result::Mismatch,
                                        sent[i], now, phase);
                                    pending[i] = false;
                                } else if (now - sent[i] >= lab::milliseconds(options.timeout_ms)) {
                                    stats[i].record(lab::Result::RpcError, sent[i], now, phase);
                                    pending[i] = false;
                                    failed[i] = true;
                                }
                                active |= pending[i] || (!failed[i] && now < phase.end);
                            }
                        }
                    } catch (...) {
                        failures[w] = std::current_exception();
                    }
                });
            for (auto &t : threads)
                t.join();
            for (auto &e : failures)
                if (e)
                    std::rethrow_exception(e);
        };
        std::vector<lab::Stats> warmup(lanes), measured(lanes);
        run(lab::schedulePhase(lab::seconds(options.warmup)), warmup);
        lab::finishWarmup(warmup);
        auto phase = lab::schedulePhase(lab::seconds(options.duration));
        run(phase, measured);
        return lab::report(engine, options, phase, measured);
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
