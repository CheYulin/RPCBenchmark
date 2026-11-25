// Single-translation-unit compatibility for historical manual builds.
#if defined(__GNUC__) && !defined(__clang__)
// GCC 11 diagnoses anonymous-namespace members of the included coroutine frames.
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wsubobject-linkage"
#endif
#include "pipeline.cpp"
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC diagnostic pop
#endif
