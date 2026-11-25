#!/usr/bin/env bash
# Prerequisites: pinned source extracted under task_root/deps, Rust 1.89,
# GCC 11.5, CMake and cargo registry access. No global toolchain changes.
set -euo pipefail
task_root=${1:-/home/cache/rpc-ipc-iceoryx2-20261111}
source_root="$task_root/deps/iceoryx2-6d0334061cd2f1494fee9c1661b1dc13f3caea55"
export PATH="$task_root/toolchain/bin:$PATH"
export CARGO_HOME="$task_root/cargo-home"
export CARGO_BUILD_JOBS=6
cd "$source_root"
cargo build --release --locked --package iceoryx2-ffi-c
cmake -S . -B "$task_root/build-cxx" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$task_root/install" \
  -DRUST_BUILD_ARTIFACT_PATH="$source_root/target/release" \
  -DBUILD_TESTING=OFF -DBUILD_EXAMPLES=OFF
cmake --build "$task_root/build-cxx" -j6
cmake --install "$task_root/build-cxx"
