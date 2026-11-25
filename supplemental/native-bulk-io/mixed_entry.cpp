// Compatibility entry for the historical GCC 11 overlay preflight.
#if defined(__GNUC__) && !defined(__clang__)
// GCC 11 diagnoses anonymous-namespace members of the included coroutine frames.
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wsubobject-linkage"
#endif
#include "../../src/transports/coro/pipeline.cpp"
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC diagnostic pop
#endif
#include "../../src/transports/coro/mixed_main.cpp"
