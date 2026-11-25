#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
deps=${1:?Usage: build.sh DEPS_DIR BUILD_DIR}
build=${2:?Usage: build.sh DEPS_DIR BUILD_DIR}
mkdir -p "$build/bin"
deps=$(cd "$deps" && pwd)
build=$(cd "$build" && pwd)
cxx=${CXX:-g++}
cpp="$deps/cpp-ipc-2e28547cd32b22c2e1f2c85d22d0882810838503"
boost="$deps/boost_1_87_0"
cmake -S "$cpp" -B "$build/cpp-ipc" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CXX_COMPILER="$cxx" -DLIBIPC_BUILD_TESTS=OFF -DLIBIPC_BUILD_DEMOS=OFF
cmake --build "$build/cpp-ipc" -j 4
"$cxx" -std=c++20 -O3 -DNDEBUG -pthread -I"$repo/src" -I"$boost" \
  "$repo/src/transports/ipc/boost_probe_main.cpp" "$repo/src/lab.cpp" -lrt -o "$build/bin/boost-mq"
"$cxx" -std=c++20 -O3 -DNDEBUG -pthread -I"$repo/src" -I"$cpp/include" \
  "$repo/src/transports/ipc/cpp_probe_main.cpp" "$repo/src/lab.cpp" \
  "$build/cpp-ipc/lib/libipc.a" -lrt -o "$build/bin/cpp-ipc-probe"
"$cxx" --version > "$build/compiler.txt"
sha256sum "$build/bin/boost-mq" "$build/bin/cpp-ipc-probe" > "$build/binary-sha256.txt"
