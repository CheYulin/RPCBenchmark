#!/usr/bin/env bash
set -euo pipefail
cd /opt/rpc-ipc-validation-20261111
base=/opt/rpc-framework-lab-tiantiyun-20261108
headers=/home/cache/rpc-ipc-iceoryx2-20261111/rpc-deps
ylt=$(find "$headers" -maxdepth 1 -type d -name 'yalantinglibs-*' -print -quit)
brpc=$(find "$headers" -maxdepth 1 -type d -name '*brpc*' -print -quit)
mkdir -p build-rpc-v2/butil
sed "s/#cmakedefine BRPC_WITH_GLOG @WITH_GLOG_VAL@/\/\* #undef BRPC_WITH_GLOG *\//" "$brpc/config.h.in" > build-rpc-v2/butil/config.h
export LD_LIBRARY_PATH="$base/bin/lib:$base/sysroot/usr/lib64"
"$base/sysroot/usr/bin/protoc" -Isrc --cpp_out=build-rpc-v2 src/echo.proto
find "$brpc/src" -name "*.proto" -print0 | xargs -0 "$base/sysroot/usr/bin/protoc" -I"$brpc/src" -I"$base/sysroot/usr/include" --cpp_out=build-rpc-v2
g++ -std=c++20 -O3 -DNDEBUG -pthread -Isrc -Ibuild-rpc-v2 -I"$brpc/src" -I"$base/sysroot/usr/include" src/brpc.cpp src/lab.cpp build-rpc-v2/echo.pb.cc -L"$base/bin/lib" -L"$base/sysroot/usr/lib64" -Wl,-rpath,"$base/bin/lib:$base/sysroot/usr/lib64" -lbrpc -lprotobuf -o build-rpc-v2/rpc_brpc
g++ -std=c++20 -O3 -DNDEBUG -pthread -Isrc -I"$ylt/include" -I"$ylt/include/ylt/thirdparty" -I"$ylt/include/ylt/standalone" src/coro.cpp src/lab.cpp -o build-rpc-v2/rpc_coro
sha256sum build-rpc-v2/rpc_brpc build-rpc-v2/rpc_coro
