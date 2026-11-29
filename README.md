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

**单个镜像上限为 1,024 B。** tiantiyun-80c128g 上生产者和 worker 分别绑定 CPU 16、17，在不同虚拟地址映射共享区并回读校验。顺序容器处理 6 条短记录的所有字段和 payload 字节，更新 value 后追加到 8 条。键值容器处理 16 个键值对，再执行 32 次查找、16 次更新、32 对连续插删和最终遍历。

| 布局 | 初始 / 最终 / 峰值镜像（B） | 编码 / 物化 / 完整遍历 P99（ns） | 端到端 P99 / P999（µs） | 双端 CPU（µs/操作） |
| --- | ---: | ---: | ---: | ---: |
| 紧凑 vector | 288 / 568 / 856 | 372 / 195 / 106 | 34.38 / 112.28 | 20.23 |
| 槽位索引 list | 288 / 568 / 856 | 431 / 296 / 92 | 32.35 / 45.77 | 19.72 |
| Boost 行式 | 345 / 468 / 813 | 577 / 195 / 120 | 33.10 / 96.70 | 19.93 |
| Boost 列式 | 197 / 264 / 461 | 402 / 210 / 114 | 32.88 / 43.58 | 19.50 |
| Arrow IPC | 938 / 1002 / 1940 | 26713 / 335 / 188 | 94.73 / 156.86 | 73.10 |
| FlatBuffers | 312 / 408 / 720 | 871 / 296 / 192 | 34.45 / 47.97 | 21.06 |
| 有序数组 | 288 / 288 / 288 | 565 / 190 / 53 | 33.50 / 97.86 | 19.48 |
| 内联哈希 | 528 / 528 / 528 | 557 / 392 / 157 | 36.02 / 67.22 | 21.03 |
| 密集数组 + 哈希索引 | 312 / 312 / 312 | 543 / 197 / 51 | 32.44 / 45.00 | 19.83 |

- **顺序容器**。预留槽内追加 P99/P999 为 vector **44 / 77 ns**、list **48 / 72 ns**。容量用尽后扩容追加为 **565 / 861 ns** 和 **556 / 889 ns**。Boost 列式重建到 8 条后的镜像为 **264 B**。Arrow IPC 最终为 **1,002 B**，校验打开 P99 **30.71 µs**，双镜像同时存在时占 **1,940 B**。
- **键值容器**。32 键混合查找 P99 为有序数组 **429 ns**、内联哈希 **309 ns**、密集索引 **233 ns**。密集索引的 16 次更新和 32 对连续插删 P99 分别为 **184 ns** 和 **1.285 µs**，峰值镜像 **312 B**。内联哈希插删 P99 为 **1.168 µs**，峰值 **528 B**。

端到端从生产者开始编码计到 worker 发回完成信号，包含握手与全部处理阶段。物化从已打开的视图复制到固定大小的原生记录。每种布局跑 5 轮，每轮 50,000 个对象，表中为逐轮分位数的中位数。复测源码 `2c2722b`，运行标识 `585ff86c6738409fafa2f705ff8c678c`。[方法与复现](docs/benchmark/shared-memory-layouts.md#1-kib-内的跨进程组合负载) · [各阶段 P50/P99/P999](docs/benchmark/shared-memory-workloads-20261130/summary.csv) · [回执](docs/benchmark/shared-memory-workloads-20261130/verification.json)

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
