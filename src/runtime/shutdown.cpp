#include "shutdown.h"
#include <csignal>
#include <pthread.h>
#include <stdexcept>

namespace lab {
namespace {
sigset_t shutdownSignals()
{
    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, SIGINT);
    sigaddset(&set, SIGTERM);
    return set;
}

}  // namespace

void blockShutdownSignals()
{
    auto signals = shutdownSignals();
    if (pthread_sigmask(SIG_BLOCK, &signals, nullptr) != 0) {
        throw std::runtime_error("pthread_sigmask failed");
    }
}

void waitForShutdown()
{
    auto signals = shutdownSignals();
    int received{};
    if (sigwait(&signals, &received) != 0) {
        throw std::runtime_error("sigwait failed");
    }
}

}  // namespace lab
