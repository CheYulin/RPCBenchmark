#pragma once
#include <string>

namespace lab {
struct Options {
    bool server;
    int port = 18081;
    int workers = 4;
    int concurrency = 1;
    int payload = 64;
    int warmup = 1;
    int duration = 3;
    int timeout_ms = 1000;
    int handler_us = 0;
    int handler_workers = 0;
};

Options parse(int argc, char **argv);

}  // namespace lab
