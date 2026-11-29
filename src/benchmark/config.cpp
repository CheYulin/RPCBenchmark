#include "config.h"
#include <charconv>
#include <stdexcept>

namespace lab {
namespace {
int parseInt(std::string_view name, std::string_view input, int min, int max)
{
    int value{};
    const auto result = std::from_chars(input.data(), input.data() + input.size(), value);
    if (result.ec != std::errc{} || result.ptr != input.data() + input.size() || value < min || value > max) {
        throw std::invalid_argument("invalid value for " + std::string(name));
    }
    return value;
}

}  // namespace

Options parse(int argc, char **argv)
{
    if (argc < 2 || (std::string_view(argv[1]) != "server" && std::string_view(argv[1]) != "client")) {
        throw std::invalid_argument(
            "usage: rpc_{brpc,coro} server --port N --workers N [--handler-us N] [--handler-workers N]\n"
            "       rpc_{brpc,coro} client --port N --workers N --concurrency N --payload N "
            "--warmup N --seconds N [--timeout-ms N]");
    }
    Options options{ std::string_view(argv[1]) == "server" };
    for (int i = 2; i < argc; i += 2) {
        const std::string_view name(argv[i]);
        if (i + 1 == argc) {
            throw std::invalid_argument("missing value for " + std::string(name));
        }
        const std::string_view value(argv[i + 1]);
        if (name == "--port") {
            options.port = parseInt(name, value, 1, 65535);
        } else if (name == "--workers") {
            options.workers = parseInt(name, value, 1, 128);
        } else if (name == "--handler-us" && options.server) {
            options.handler_us = parseInt(name, value, 0, 10000);
        } else if (name == "--handler-workers" && options.server) {
            options.handler_workers = parseInt(name, value, 0, 128);
        } else if (name == "--concurrency" && !options.server) {
            options.concurrency = parseInt(name, value, 1, 1024);
        } else if (name == "--payload" && !options.server) {
            options.payload = parseInt(name, value, 0, 1024 * 1024);
        } else if (name == "--warmup" && !options.server) {
            options.warmup = parseInt(name, value, 1, 600);
        } else if (name == "--seconds" && !options.server) {
            options.duration = parseInt(name, value, 1, 600);
        } else if (name == "--timeout-ms" && !options.server) {
            options.timeout_ms = parseInt(name, value, 1, 10000);
        } else {
            throw std::invalid_argument("unknown option for this mode " + std::string(name));
        }
    }
    return options;
}

}  // namespace lab
