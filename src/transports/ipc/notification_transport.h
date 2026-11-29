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
#include <boost/atomic/ipc_atomic.hpp>
#include <boost/interprocess/ipc/message_queue.hpp>
#include <boost/interprocess/mapped_region.hpp>
#include <boost/interprocess/shared_memory_object.hpp>
#include <cerrno>
#include <fcntl.h>
#include <semaphore.h>
#include <sys/mman.h>
#include <system_error>
#include <new>
namespace bip = boost::interprocess;
constexpr auto engine = "boost_mq_handoff";

static void removeShm(const std::string &name)
{
    if (::shm_unlink(("/" + name).c_str()) == -1 && errno != ENOENT)
        throw std::system_error(errno, std::generic_category(), "shm_unlink " + name);
}
class Transport {
    // One client, one server and at most one outstanding request per lane.
    // Only the owner enters Boost MQ, whose try operations also take a shared mutex.
    enum class Turn : unsigned char { Idle, Request, Reply };
    using SharedTurn = boost::ipc_atomic<Turn>;
    static_assert(SharedTurn::is_always_lock_free);
    bip::mapped_region control_;
    SharedTurn *turn_;
    std::unique_ptr<bip::message_queue> in_, out_;
    std::string buffer_ = std::string(maxBytes, '\0');

public:
    Transport(const std::string &name, bool server)
    {
        const auto ctl = name + "_turn", req = name + "_req_v2", rep = name + "_rep_v2";
        auto object = server ? bip::shared_memory_object(bip::create_only, ctl.c_str(), bip::read_write)
                             : bip::shared_memory_object(bip::open_only, ctl.c_str(), bip::read_write);
        if (server)
            object.truncate(sizeof(SharedTurn));
        control_ = bip::mapped_region(object, bip::read_write);
        turn_ = static_cast<SharedTurn *>(control_.get_address());
        if (server)
            ::new (turn_) SharedTurn(Turn::Idle);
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
        for (const auto *suffix : { "_turn", "_req_v2", "_rep_v2", "_req", "_rep" })
            removeShm(n + suffix);
    }
    void send(const std::string &p)
    {
        check(turn_->load(boost::memory_order_acquire) == Turn::Idle, "Boost lane has an outstanding request");
        check(out_->try_send(p.data(), p.size(), 0), "Boost queue full");
        turn_->store(Turn::Request, boost::memory_order_release);
    }
    Poll poll(const std::string &p)
    {
        if (turn_->load(boost::memory_order_acquire) != Turn::Reply)
            return Poll::Pending;
        bip::message_queue::size_type size{};
        unsigned priority{};
        check(in_->try_receive(buffer_.data(), buffer_.size(), size, priority), "Boost reply missing");
        turn_->store(Turn::Idle, boost::memory_order_release);
        return compare(buffer_.data(), size, p);
    }
    bool echo(lab::microseconds work)
    {
        if (turn_->load(boost::memory_order_acquire) != Turn::Request)
            return false;
        bip::message_queue::size_type size{};
        unsigned priority{};
        check(in_->try_receive(buffer_.data(), buffer_.size(), size, priority), "Boost request missing");
        lab::handlerWork(work);
        check(out_->try_send(buffer_.data(), size, 0), "Boost response queue full");
        turn_->store(Turn::Reply, boost::memory_order_release);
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
    struct CloseSemaphore {
        void operator()(sem_t *semaphore) const noexcept
        {
            ::sem_close(semaphore);
        }
    };
    using Semaphore = std::unique_ptr<sem_t, CloseSemaphore>;
    Semaphore incoming_, outgoing_;

    static Semaphore Open(const std::string &name, bool server)
    {
        auto *sem = server ? ::sem_open(name.c_str(), O_CREAT | O_EXCL, 0644, 0) : ::sem_open(name.c_str(), 0);
        if (sem == SEM_FAILED)
            throw std::system_error(errno, std::generic_category(), "sem_open " + name);
        return Semaphore(sem);
    }

    static void Post(sem_t *sem)
    {
        if (::sem_post(sem) == -1)
            throw std::system_error(errno, std::generic_category(), "sem_post");
    }

public:
    Wakeup(const std::string &name, bool server)
        : incoming_(Open("/" + name + (server ? "_wake_req" : "_wake_rep"), server)),
          outgoing_(Open("/" + name + (server ? "_wake_rep" : "_wake_req"), server))
    {
    }
    static void cleanup(const std::string &name)
    {
        for (const auto *suffix : { "_wake_req", "_wake_rep" }) {
            const auto key = name + suffix;
            removeShm(key);  // The original Boost notification was a message queue.
            if (::sem_unlink(("/" + key).c_str()) == -1 && errno != ENOENT)
                throw std::system_error(errno, std::generic_category(), "sem_unlink " + key);
        }
    }
    void clear()
    {
        while (::sem_trywait(incoming_.get()) == 0 || errno == EINTR) {
        }
        if (errno != EAGAIN)
            throw std::system_error(errno, std::generic_category(), "sem_trywait");
    }
    void notify_peer()
    {
        Post(outgoing_.get());
    }
    void wake_self()
    {
        Post(incoming_.get());
    }
    void wait(lab::Clock::time_point until)
    {
        // On Linux steady_clock and CLOCK_MONOTONIC share the same epoch.
        const auto sinceEpoch = until.time_since_epoch();
        const auto sec = std::chrono::duration_cast<std::chrono::seconds>(sinceEpoch);
        const timespec deadline{ sec.count(),
                                 std::chrono::duration_cast<std::chrono::nanoseconds>(sinceEpoch - sec).count() };
        while (::sem_clockwait(incoming_.get(), CLOCK_MONOTONIC, &deadline) == -1) {
            if (errno == ETIMEDOUT)
                return;
            if (errno != EINTR)
                throw std::system_error(errno, std::generic_category(), "sem_clockwait");
        }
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
