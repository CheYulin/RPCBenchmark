#pragma once
#include "lab.h"
#include <chrono>
#include <cstring>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
// Shared request/response and notification contracts for blocking and adaptive runners.
// Notification counts are hints; consumers must clear, scan, then wait.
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
constexpr auto engine = "boost_mq_notification";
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
    bool echo(lab::microseconds work)
    {
        bip::message_queue::size_type size{};
        unsigned priority{};
        if (!in_->try_receive(buffer_.data(), buffer_.size(), size, priority))
            return false;
        lab::handlerWork(work);
        check(out_->try_send(buffer_.data(), size, 0), "Boost response queue full");
        return true;
    }
};
#elif defined(IPC_IOX)
#include <iox2/iceoryx2.hpp>
constexpr auto engine = "iceoryx2_notification";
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
    bool echo(lab::microseconds work)
    {
        auto received = server_->receive();
        check(received.has_value(), "iceoryx2 request receive failed");
        if (!received.value().has_value())
            return false;
        auto &active = received.value().value();
        auto source = active.payload();
        lab::handlerWork(work);
        auto loan = active.loan_slice_uninit(source.number_of_bytes());
        check(loan.has_value(), "iceoryx2 response loan failed");
        check(iox2::send(std::move(loan.value()).write_from_slice(source)).has_value(),
              "iceoryx2 response send failed");
        return true;
    }
};
#endif

// Clear notifications BEFORE scanning data. A notification arriving during or
// after the scan remains pending for wait(). Data is always published before
// notify(). Notification counts are hints, never treated as message counts.
#if defined(IPC_BOOST)
class Wakeup {
    std::unique_ptr<bip::message_queue> incoming_, outgoing_;

public:
    Wakeup(const std::string &name, bool server)
    {
        const auto a = name + "_wake_req", b = name + "_wake_rep";
        if (server) {
            incoming_ = std::make_unique<bip::message_queue>(bip::create_only, a.c_str(), 1, 1);
            outgoing_ = std::make_unique<bip::message_queue>(bip::create_only, b.c_str(), 1, 1);
        } else {
            incoming_ = std::make_unique<bip::message_queue>(bip::open_only, b.c_str());
            outgoing_ = std::make_unique<bip::message_queue>(bip::open_only, a.c_str());
        }
    }
    static void cleanup(const std::string &name)
    {
        bip::message_queue::remove((name + "_wake_req").c_str());
        bip::message_queue::remove((name + "_wake_rep").c_str());
    }
    void clear()
    {
        char token;
        bip::message_queue::size_type n;
        unsigned priority;
        incoming_->try_receive(&token, 1, n, priority);
    }
    void notify_peer()
    {
        const char token = 1;
        outgoing_->try_send(&token, 1, 0);
    }
    void wake_self()
    {
        const char token = 1;
        incoming_->try_send(&token, 1, 0);
    }
    void wait(lab::Clock::time_point until)
    {
        const auto remaining = until - lab::Clock::now();
        if (remaining <= lab::Clock::duration::zero())
            return;
        char token;
        bip::message_queue::size_type n;
        unsigned priority;
        // Boost POSIX conditions use an absolute system-clock deadline.
        incoming_->timed_receive(&token, 1, n, priority, std::chrono::system_clock::now() + remaining);
    }
};
#elif defined(IPC_IOX)
class Wakeup {
    iox2::Node<ipcType> node_;
    iox2::PortFactoryEvent<ipcType> incoming_, outgoing_;
    iox2::Listener<ipcType> listener_;
    iox2::Notifier<ipcType> peer_, shutdown_;

public:
    Wakeup(const std::string &name, bool server)
        : node_(iox2::NodeBuilder().signal_handling_mode(iox2::SignalHandlingMode::Disabled).create<ipcType>().value()),
          incoming_(node_
                        .service_builder(
                            iox2::ServiceName::create((name + (server ? "_wake_req" : "_wake_rep")).c_str()).value())
                        .event()
                        .open_or_create()
                        .value()),
          outgoing_(node_
                        .service_builder(
                            iox2::ServiceName::create((name + (server ? "_wake_rep" : "_wake_req")).c_str()).value())
                        .event()
                        .open_or_create()
                        .value()),
          listener_(incoming_.listener_builder().create().value()),
          peer_(outgoing_.notifier_builder().create().value()),
          shutdown_(incoming_.notifier_builder().create().value())
    {
    }
    static void cleanup(const std::string &)
    {
    }
    void clear()
    {
        check(listener_.try_wait([](auto) {}).has_value(), "event clear failed");
    }
    void notify_peer()
    {
        auto notified = peer_.notify();
        check(notified.has_value() && notified.value() > 0, "peer notification failed");
    }
    // shutdown_ is owned by the main thread; it is distinct from worker peer_.
    void wake_self()
    {
        check(shutdown_.notify().has_value(), "shutdown notification failed");
    }
    void wait(lab::Clock::time_point until)
    {
        auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(until - lab::Clock::now()).count();
        if (ns <= 0)
            return;
        check(listener_.timed_wait([](auto) {}, iox2::bb::Duration::from_nanos(ns)).has_value(), "event wait failed");
    }
};
#endif
