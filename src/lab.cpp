// Legacy single-TU build entry. CMake/Bazel compile the module sources separately.
// Do not compile this file together with those sources.
#include "benchmark/config.cpp"
#include "benchmark/measurement.cpp"
#include "workload/echo.cpp"
#include "runtime/shutdown.cpp"
#include "reporting/json_report.cpp"
