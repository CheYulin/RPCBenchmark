# 冻结实验与复现入口

通用构建用仓库根目录的 `build.sh`，UT、ST 和标准矩阵由 `verify.sh` 执行。这里保存按实验成组的输入、补丁、专用入口和历史证据。通用 runner 及其依赖单独维护，按清单显式选择历史方案。[当前开发视图](../docs/DEVELOPMENT.md) · [实验与测试目录](../experiments/modules.json)

| 实验闭包 | 复现说明 |
|---|---|
| 原生 RPC 优化与负例 | [pipeline](native-pipeline.md) · [caller IO](caller-owned-io/README.md) · [write256](native-write256/README.md) · [singleflight](native-singleflight/README.md) · [buffered](native-buffered-singleflight/README.md) · [idle](native-idle-coalescing/README.md) · [server poll](native-server-poll/README.md) |
| IPC Echo 与等待策略 | [五库矩阵](ipc/MATRIX.md) · [阻塞](ipc/BLOCKING.md) · [退让](ipc/ADAPTIVE.md) · [历史输入与结果](ipc/RESULTS.md) |
| 绑定 SDK/Worker | [paced](ds-latency30/README.md) · [finite](finite-sdk-rpc-diagnostic/README.md) · [fixed32 strict](fixed-owner-sdk-rpc/README.md) · [bounded](fixed-owner-sdk-rpc/README-bounded.md) · [owner8](fixed-owner-sdk-rpc/owner8/README.md) · [queued](fixed-owner-sdk-rpc/owner8/queued/README.md) |
| 采集与回环夹具 | [capture ABI/DSO](ds-rpc-capture/README.md) · [POD](ds-rpc-capture/observe-pod/README.md) · [sampled](sampled-api-scheduler/README.md) · [full sched](fixed-owner-sdk-rpc/full-sched-get/README.md) · [perf 分析](perf-usercpu/README.md) |
| Core 与调度诊断 | [core](coro-core-component/README.md) · [parent dispatch](coro-core-component/parent-dispatch/README.md) · [native notify](coro-core-component/native-notify/README.md) · [server marker](server-request-markers/README.md) · [bthread 初始化](bthread-init-order/README.md) |

## 读取历史路径与身份

旧路径 `supplemental/<实验>/<文件>` 通常对应 `repro/<实验>/<文件>`。以前运行的 JSON 回执保留其原始路径。若锁定文档中仍写旧路径，执行时按下表换成新路径。新生成的构建回执会记录当前步骤、产物和哈希。[机器可读迁移映射](relocation.json)

| 旧入口 | 新入口 |
|---|---|
| `supplemental/modules.json` | `experiments/modules.json` |
| `supplemental/run-native-pipeline.py` | `tools/run_native_pipeline.py` |
| `supplemental/ipc/CMakeLists.txt` | 根构建入口 `./build.sh`，保留 `repro/ipc` 的独立 CMake 配置 |
| `supplemental/ipc/build.sh` | `repro/ipc/build.sh`，原脚本身份在 `repro/ipc/frozen/build.sh` |
| `supplemental/ipc/build-rpc-v2.sh` | `repro/ipc/build-rpc-v2.sh [NEW_BUILD_DIR]`，原配方在 `repro/ipc/frozen/build-rpc-v2.sh` |

从仓库根目录复现 DataSystem core 组件时，用新路径执行源码 staging。编译参数和依赖锁见 [core 复现说明](coro-core-component/README.md)。

```bash
MODULE="$PWD/repro/coro-core-component"
DS_SOURCE=/path/to/matching-datasystem-source
BUILD=/path/to/new-component-build
python3 "$MODULE/stage_sources.py" --datasystem-source "$DS_SOURCE" \
  --core-compile-command /path/to/core-command.json --output "$BUILD"
```

SDK 路由、采集模式、负例、锁定编译参数和执行窗口以单项闭包的说明为准。仅重放历史数据时使用对应解析器和归档结果。重新生成结果时使用独立工作目录，并为新构建、运行和图表保存独立回执。[第一轮验收示例](../docs/benchmark/full-refactor-20261125/REPORT.md) · [早期模块审阅快照](MODULES.md)

## coro_rpc 线程位置与队头阻塞探针

其他实验、验证入口及结果边界见 [实验索引](experiments.md)。

使用 Mooncake Store `v0.3.14` 固定的 yaLanTingLibs `45c6463c0afbcc46262e373effa30635be3846a0`。源码归档的 SHA-256 为 `baa6b5c9ffcc0af8252742bba8f0fb9c6d37387c13b2ff5b26d29c6aaff6ee37`。[Mooncake 依赖锁](https://github.com/kvcache-ai/Mooncake/blob/e1ea5d31bb5e46ff2df9f90e7c2fbaf52fcdee8c/mooncake-common/FindYLT.cmake#L20-L25)

将对应源码解压后，在本目录运行。工具链需支持 Linux C++20。

```bash
CXX=g++-13 bash run-coro-thread-probe.sh /path/to/yalantinglibs
```

每次运行启动一个独立进程，服务端在 loopback 上监听临时端口。服务端只有一个 I/O 线程，客户端有两条分别预热的 TCP 连接。慢 handler 通知控制线程自己已进入，然后等待信号量。另一条连接发出 fast 请求，控制线程观察最多 100 ms，再放行慢 handler。五组试验交替运行两种模式。

| 模式 | 慢 handler 位置 | 期望的返回顺序 |
| --- | --- | --- |
| `direct` | 同一个连接 I/O 线程 | 放行后 fast 才能返回 |
| `offload` | `coro_io::post` 投递到一个独立 Asio worker | 放行前 fast 已返回，慢 RPC 仍在等待 |

通过条件还包括两个 RPC 都成功，fast handler TID 等于慢 handler 入站 I/O TID，慢 handler TID 与 I/O TID 的关系符合所选模式。`fast_rpc_us` 是诊断字段，直接模式会包含实验故意插入的观察等待。快慢请求的先后关系与线程位置是这组实验的验证对象，报告中的吞吐、CPU、尾延迟采用独立的压测矩阵。

## 实测记录

2026-11-07 20:19–20:21（UTC+8），本地 WSL2，Linux `6.6.87.2-microsoft-standard-WSL2`，x86_64，GCC `13.3.0`。先用 `-O2` 单独完成 1024 B 回显冒烟验证。带多个 handler 的探针首次 `-O2` 构建到达 120 秒限制，随后按脚本以 `-std=c++20 -O0 -DNDEBUG` 完成构建并运行。进程之间逐个启动，使用同一 YLT 源码与 loopback TCP。

| 模式 | fast 在放行前返回 | 线程位置 | 两个 RPC 都成功 |
| --- | ---: | --- | ---: |
| `direct` | 0/5 | I/O、fast、slow 同 TID，5/5 | 5/5 |
| `offload` | 5/5 | fast 与 I/O 同 TID，slow 为不同 TID，5/5 | 5/5 |

10/10 次慢请求在放行前仍未返回。原始观测为 `coro-thread-probe-wsl2.jsonl`。该记录来自本地线程探针，主实验使用独立环境与 Release 构建。
