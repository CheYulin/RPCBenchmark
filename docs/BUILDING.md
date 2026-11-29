# 构建与依赖

根目录的 `build.sh` 是 CMake 入口。Linux 上的默认 `full` 构建 bRPC、coro、pipeline、mixed、caller-owned IO，以及 Boost、cpp-ipc、iceoryx2 的 IPC poll、blocking、adaptive 和 probes。 `native` 选取原生 RPC 和对应测试。 `core` 只构建共享模块与核心单测。

按 [tiantiyun 预设](../experiments/environments/tiantiyun.json) 配置构建和运行。以下命令在仓库根执行：

```bash
./build.sh --preset tiantiyun --build-dir build/full --jobs 10
ctest --test-dir build/full -L '^UT$' --output-on-failure --no-tests=error
ctest --test-dir build/full -L '^ST$' --output-on-failure --no-tests=error
```

入口沿用 DataSystem 的常用短参数。`-B` 等价于 `--build-dir`，`-j` 等价于 `--jobs`，`-r` 和 `-d` 对应 Release 和 Debug。长参数使用完整拼写。构建回执记录 CMake 缓存中的各构建类型编译选项，benchmark 使用当前构建类型的选项标记产物。[DataSystem 构建入口](https://gitcode.com/openeuler/yuanrong-datasystem/blob/master/build.sh)

[tiantiyun 预设](../experiments/environments/tiantiyun.json) 记录固定依赖位置和用于 benchmark 的核布局。该预设保持原有 sysroot、bRPC/YLT 归档和 IPC 依赖。构建时将选定 sysroot 加入子进程的动态库查找路径，给目标配置 CMake build RPATH。当前 shell 的环境不变。验收脚本可从构建回执的 `runtime_environment.LD_LIBRARY_PATH` 继承相同路径。

在新环境准备 C++20 编译器和 Python 3.9 以上版本。构建使用 CMake，`verify.sh` 使用 CTest 3.21 以上版本的 JUnit 输出。离线套件和 YAML 配置使用 [已锁定的 PyYAML 依赖](../requirements-benchmark-yaml.txt)。原生 RPC 需要相容的 protobuf/protoc、gflags、LevelDB、OpenSSL 和 zlib。IPC 需要 Boost 1.87.0、cpp-ipc `2e28547` 的头文件和静态库、iceoryx2 `6d03340` 的 C++ 安装。共享的 bRPC/YLT 依赖归档由 CMake 检查 SHA256。编译器通过 `CC`/`CXX` 或 `--compiler` 选择：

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

## 一键验收

默认验收从独立构建目录开始，也可指定已有构建目录并触发配置/增量构建。

```bash
./verify.sh --preset tiantiyun
./verify.sh --profile smoke --preset tiantiyun -- --jobs 10
./verify.sh --profile core
```

`verify.sh -B` 指定本次验收绑定的构建目录。`-u`（`--test-jobs`）单独设置 CTest UT/ST 并行度，省略时采用 CTest 默认调度。IPC 生命周期测试按 CTest 的 `RUN_SERIAL` 约束执行。构建并行度传给 `--` 后的 `-j`，benchmark 仍使用实验配置中的并发与线程数。[DataSystem CTest 入口](https://gitcode.com/openeuler/yuanrong-datasystem/blob/master/scripts/build_cmake.sh)

```bash
./verify.sh --profile smoke --preset tiantiyun -B build/full -u 2 -- -j 10 -r
```

Release smoke 和 Debug core 已在 tiantiyun 从干净 checkout 验证，回执包含两种构建的编译选项、测试命令和 smoke 原始结果哈希。[构建入口复验](benchmark/repro-layout-20261125/build-entry-datasystem.json)

`--out` 可选指定一个新证据目录。默认目录在 `results/` 下，包含 `verification.json`、构建回执、UT/ST 日志、JUnit 和 benchmark 报告。默认 108-case 矩阵与 smoke 的 6 个实际 C32 case 分开记录。自定义矩阵用 `--benchmark-config`，通用产物按本次构建目录查找。有关外部 SDK、Worker、BPF 和冻结实验的专用环境与命令，见 [复现索引](reproduction/README.md)。

Bazel 原生目标单独复验。

```bash
bazel test --test_output=errors //:all
```

tiantiyun 的编译器路径如果经过 ccache，可用 `--repo_env=CC=/usr/bin/gcc --repo_env=CXX=/usr/bin/g++ --action_env=CCACHE_DISABLE=1` 选择系统编译器。第二轮 Bazel 复验使用该设置。

独立 IPC 构建仍可使用 `cmake -S experiments/ipc -B build/ipc`。它与根目录 CMake 共享目标定义，接收 `BOOST_HEADERS`、`CPP_IPC_SOURCE`、`CPP_IPC_LIBRARY` 和 `CMAKE_PREFIX_PATH`。
