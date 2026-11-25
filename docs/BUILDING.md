# 构建与依赖

根目录的 `build.sh` 是 CMake 入口。Linux 上的默认 `full` 构建 bRPC、coro、pipeline、mixed、caller-owned IO，以及 Boost、cpp-ipc、iceoryx2 的 IPC poll、blocking、adaptive 和 probes。 `native` 选取原生 RPC 和对应测试。 `core` 只构建共享模块与核心单测。

从 tiantiyun 的独立目录执行：

```bash
./build.sh --preset tiantiyun --build-dir build/full --jobs 10
ctest --test-dir build/full -L '^UT$' --output-on-failure --no-tests=error
ctest --test-dir build/full -L '^ST$' --output-on-failure --no-tests=error
```

[tiantiyun 预设](../experiments/environments/tiantiyun.json) 记录固定依赖位置和用于 benchmark 的核布局。该预设保持原有 sysroot、bRPC/YLT 归档和 IPC 依赖。构建时将选定 sysroot 加入子进程的动态库查找路径，给目标配置 CMake build RPATH。当前 shell 的环境不变。验收脚本可从构建回执的 `runtime_environment.LD_LIBRARY_PATH` 继承相同路径。

在新环境准备 C++20 编译器、Python 和 CMake 3.20 以上版本。原生 RPC 需要相容的 protobuf/protoc、gflags、LevelDB、OpenSSL 和 zlib。IPC 需要 Boost 1.87.0、cpp-ipc `2e28547` 的头文件和静态库、iceoryx2 `6d03340` 的 C++ 安装。共享的 bRPC/YLT 依赖归档由 CMake 检查 SHA256。编译器通过 `CC`/`CXX` 或 `--compiler` 选择：

```bash
./build.sh --build-dir build/full \
  --brpc-archive /deps/apache-brpc-1.15.0-src.tar.gz \
  --ylt-archive /deps/ylt-45c6463.tar.gz \
  --boost-headers /deps/boost_1_87_0 \
  --cpp-ipc-source /deps/cpp-ipc-2e28547 \
  --cpp-ipc-library /deps/lib/libipc.a \
  --iceoryx2-prefix /deps/iceoryx2/install
```

`--prefix-path` 可重复指定 CMake 查找前缀。`--cmake-arg=-DNAME=VALUE` 用于额外选项。显式选项优先于预设。指定已有共享 bRPC 安装时用 `--brpc-root`，并确保其库与头文件和 protobuf ABI 一致。构建可使用 CMake 默认编译器路径和已下载的依赖。

可执行程序落在选定构建目录的根层。保留该目录中的 `build-receipt.json`、`CMakeCache.txt`、`compile_commands.json`（Make/Ninja）和 `rpcbench-{configure,build}.log` 以核对实际源提交、工具链、命令、退出码、时间、依赖文件和二进制摘要。最终验收使用新构建目录。

Bazel 继续构建并测试原生目标：

```bash
bazel test --test_output=errors //:all
```

独立 IPC 构建仍可使用 `cmake -S repro/ipc -B build/ipc`。它与根目录 CMake 共享目标定义，接收 `BOOST_HEADERS`、`CPP_IPC_SOURCE`、`CPP_IPC_LIBRARY` 和 `CMAKE_PREFIX_PATH`。
