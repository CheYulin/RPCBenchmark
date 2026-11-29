# RPCBenchmark

在 Linux 上跑真实的 RPC 和本机共享内存 IPC Echo。提供 CMake/Bazel 构建、端到端验收，以及可通过 YAML/JSON 配置的性能比较和报告。

## RPC 性能

tiantiyun-80c128g，64 B、C32、TCP 回环、每端配置 4 workers。每种实现预热 1 秒、测量 3 秒，重复 3 轮取中位数。CPU 核数为两端合计。

| 实现 | P99 / P999（µs） | 吞吐（万请求/s） | CPU 核数 |
| --- | ---: | ---: | ---: |
| bRPC | 1696 / 1792 | 5.45 | 1.54 |
| coro_rpc | 142 / 272 | 28.8 | 6.11 |

在这组 Echo 测试中，coro_rpc 的吞吐约为 bRPC 的 **5.3 倍**，P99 低约 **92%**，总 CPU 约为 bRPC 的 **4 倍**。完整报告还覆盖 4 KiB 和 C1/C128。[性能矩阵](docs/benchmark/full-refactor-20261125/REPORT.md#5-原生-rpc-性能与排名) · [C32 复测](docs/benchmark/repro-layout-20261125/c32-replay.md)

## IPC 性能

同一台主机上，64 B、C32、满载闭环 Echo，每端 1 worker。以下指标同样取三轮中位数。

| 实现 | P99 / P999（µs） | 吞吐（万请求/s） | CPU 核数 |
| --- | ---: | ---: | ---: |
| Boost MQ 轮询 | 22 / 30 | 160.6 | 1.99 |
| Boost MQ 阻塞 | 26 / 32 | 132.3 | 1.71 |
| iceoryx2 C++ 轮询 | 51 / 96 | 49.5 | 1.99 |
| iceoryx2 C++ 阻塞 | 62 / 110 | 39.0 | 1.94 |

Boost MQ 在这组满载测试中吞吐最高、尾延迟最低。Boost 阻塞比轮询少用约 **14% 的双端 CPU**，吞吐低约 **18%**，P99 从 22 µs 升到 26 µs。历史 C32、1,000 请求/s 的节拍实验中，Boost 双端退让将 CPU 从 **1.99 核降到 1.14 核**，RTT P99/P999 从 **5/7 µs 升到 7/14 µs**。[C32 复测](docs/benchmark/repro-layout-20261125/c32-replay.md) · [阻塞与退让报告](https://yche.me/perf/ipc-rpc-blocking-20261111/index.html) · [含 cpp-ipc 的五库对比](https://yche.me/perf/ipc-rpc-comparison-20261111/index.html)

## 可写共享内存布局

四种布局使用相同小对象，在独立进程跨地址映射后读写并回读校验。1 KiB 以内的镜像在预触页后的热读 P99 为 25–36 ns、P999 为 39–52 ns。Boost 紧凑列式适合频繁打开和等长更新，Boost 行式可用预留空间增长 payload，避免搬移后续记录。

启用可选 CMake 目标 `rpc_shared_layout`，通过专用矩阵对比 Boost 行式与列式、Arrow IPC 和 FlatBuffers。[构建与复现](docs/benchmark/shared-memory-layouts.md#4-复现) · [性能对比图](https://yche.me/perf/rpcbenchmark-shared-layout-20261129.html)

## 验证覆盖

| 验证层级 | 覆盖内容 |
| --- | --- |
| 离线与单元测试 | 模块和套件登记、配置与报表、直方图、数据与计数契约、超时和排空 |
| 真实进程集成测试 | bRPC/coro 回环、连接与 handler 调度、IPC 轮询/阻塞/退让、数据校验及资源清理 |
| 性能矩阵 | 默认 108 个用例。RPC 36 个、IPC 72 个，覆盖 64 B / 4 KiB、C1/C32/C128 和 3 轮重复。报告包含吞吐、P99/P999、CPU 和内存 |
| 专项验证 | SDK/Worker Get/Set 与回读、capture ABI、BPF 及调度观测。各专项使用自己的依赖和入口 |

目录迁移在 tiantiyun 通过了 **373 项离线测试、15 项 CTest、6 个 RPC/IPC smoke 用例和 13 项 Bazel 测试**。上面的 C32 性能复测另跑了 18 个用例，错误为 0。[迁移验收](https://github.com/CheYulin/RPCBenchmark/pull/9) · [专项验证入口](docs/reproduction/README.md)

## 端到端构建与验证

在 Linux 的仓库根目录执行。tiantiyun 预设提供依赖位置和 CPU 布局，`verify.sh` 会构建并使用本次产物执行 UT、ST 和 benchmark。

```bash
# 快速验收，包含 6 个 64 B / C32 smoke 用例
./verify.sh --profile smoke --preset tiantiyun -- -j 10

# 完整验收，包含 108 个性能矩阵用例
./verify.sh --preset tiantiyun -- -j 10
```

每次运行输出到独立目录，默认位于 `results/`。从 `verification.json` 查看各步状态，从 `benchmark/index.html` 查看性能报告与排行榜。只编译时运行 `./build.sh --preset tiantiyun -j 10`。

使用其他环境、Bazel 或自定义 YAML/JSON 矩阵时，按对应指南配置依赖与 CPU 布局。[构建说明](docs/BUILDING.md) · [Benchmark 工具](docs/benchmark/README.md) · [开发视图](docs/DEVELOPMENT.md)
