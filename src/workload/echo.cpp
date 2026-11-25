#include "echo.h"

namespace lab {
void handlerWork(microseconds duration)
{
    if (duration != microseconds::zero()) {
        const auto end = Clock::now() + duration;
        while (Clock::now() < end) {
        }
    }
}

std::string makePayload(int bytes)
{
    std::string data(bytes, '\0');
    for (std::size_t i = 0; i < data.size(); ++i) {
        data[i] = static_cast<char>(i % 251);
    }
    return data;
}


}  // namespace lab
