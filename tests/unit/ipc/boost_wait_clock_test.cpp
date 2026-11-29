#include "transports/ipc/notification_transport.h"
#include <iostream>
#include <unistd.h>

namespace {
lab::Clock::time_point expectedDeadline;
unsigned waitCalls = 0;
}  // namespace

// Interrupt the first wait, then expire it. Both calls must use the original monotonic deadline.
extern "C" int __wrap_sem_clockwait(sem_t *, clockid_t clock, const timespec *deadline)
{
    const auto absolute = std::chrono::seconds(deadline->tv_sec) + std::chrono::nanoseconds(deadline->tv_nsec);
    if (clock != CLOCK_MONOTONIC || absolute != expectedDeadline.time_since_epoch()) {
        errno = EINVAL;
        return -1;
    }
    errno = ++waitCalls == 1 ? EINTR : ETIMEDOUT;
    return -1;
}

int main()
{
    const auto name = "rpcbench_wait_clock_" + std::to_string(::getpid());
    try {
        Wakeup receiver(name, true);
        expectedDeadline = lab::Clock::now() + lab::milliseconds(300);
        receiver.wait(expectedDeadline);
        check(waitCalls == 2, "expected an interrupted and a timed out monotonic wait");
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        Wakeup::cleanup(name);
        return 1;
    }
    Wakeup::cleanup(name);
    return 0;
}
