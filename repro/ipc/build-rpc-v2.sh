#!/usr/bin/env bash
# Rebuild the historical native pair with its recorded headers and shared libraries.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
base=${RPCBENCH_LEGACY_RPC_ROOT:-/opt/rpc-framework-lab-tiantiyun-20261108}
headers=${RPCBENCH_LEGACY_RPC_HEADERS:-/home/cache/rpc-ipc-iceoryx2-20261111/rpc-deps}
out=${1:-"$repo/build-rpc-v2"}
cxx=${CXX:-g++}

if [[ $# -gt 1 || -e "$out" ]]; then
  printf 'Usage: %s [NEW_BUILD_DIR]\n' "$0" >&2
  exit 2
fi
ylt=$(find "$headers" -maxdepth 1 -type d -name 'yalantinglibs-45c6463*' -print -quit)
brpc=$(find "$headers" -maxdepth 1 -type d -name '*brpc*1.15.0*' -print -quit)
if [[ -z "$ylt" || -z "$brpc" || ! -x "$base/sysroot/usr/bin/protoc" ]]; then
  printf 'Missing the pinned YLT 45c6463 / bRPC 1.15.0 headers or the recorded sysroot under %s.\n' "$base" >&2
  exit 2
fi

mkdir -p "$out/butil"
out=$(cd "$out" && pwd)
src="$repo/src"
sysroot="$base/sysroot/usr"
library_path="$base/bin/lib:$sysroot/lib64"
export LD_LIBRARY_PATH="$library_path"
sed 's/#cmakedefine BRPC_WITH_GLOG @WITH_GLOG_VAL@/\/\* #undef BRPC_WITH_GLOG *\//' "$brpc/config.h.in" > "$out/butil/config.h"
"$sysroot/bin/protoc" -I"$src" --cpp_out="$out" "$src/echo.proto"
find "$brpc/src" -name '*.proto' -print0 |
  xargs -0 "$sysroot/bin/protoc" -I"$brpc/src" -I"$sysroot/include" --cpp_out="$out"
common=(-std=c++20 -O3 -DNDEBUG -pthread -I"$src")
"$cxx" "${common[@]}" -I"$out" -I"$brpc/src" -I"$sysroot/include"   "$src/brpc.cpp" "$src/lab.cpp" "$out/echo.pb.cc" -L"$base/bin/lib" -L"$sysroot/lib64"   -Wl,-rpath,"$library_path" -lbrpc -lprotobuf -o "$out/rpc_brpc"
"$cxx" "${common[@]}" -I"$ylt/include" -I"$ylt/include/ylt/thirdparty" -I"$ylt/include/ylt/standalone"   "$src/coro.cpp" "$src/lab.cpp" -o "$out/rpc_coro"
sha256sum "$out/rpc_brpc" "$out/rpc_coro"
