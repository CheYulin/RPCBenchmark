# 实验复现指南

按要验证的问题选择文档。每份指南对应仓库内的运行入口、依赖、参数和结果记录。通用 RPC/IPC 使用根目录 `build.sh`、`verify.sh` 和 `bench.py`。[构建与验收](../BUILDING.md) · [开发视图](../DEVELOPMENT.md) · [实验与套件清单](../../experiments/modules.json)

## 按实验领域查阅

| 实验领域 | 验证的问题 | 指南 |
|---|---|---|
| 原生 RPC | Echo 的调用模型、I/O 调度与变体筛选 | [pipeline](native-rpc/pipeline.md) · [caller-owned IO](native-rpc/caller-owned-io/README.md) · [bulk IO gate](native-rpc/bulk-io-gate.md) · [write256](native-rpc/write256.md) · [singleflight](native-rpc/singleflight.md) · [buffered singleflight](native-rpc/buffered-singleflight.md) · [idle coalescing](native-rpc/idle-coalescing.md) · [server poll](native-rpc/server-poll.md) |
| 本机 IPC | 进程间 Echo、等待策略与资源开销 | [选型与入口](ipc/README.md) · [五库矩阵](ipc/MATRIX.md) · [阻塞](ipc/BLOCKING.md) · [退让](ipc/ADAPTIVE.md) · [历史结果](ipc/RESULTS.md) |
| SDK/Worker | Get/Set、到达与准入、不同 owner profile | [paced](sdk/paced/README.md) · [priming](sdk/paced/priming-design.md) · [finite](sdk/finite.md) · [fixed32 strict](sdk/fixed-owner/README.md) · [bounded](sdk/fixed-owner/bounded.md) · [owner8](sdk/fixed-owner/owner8/README.md) · [queued](sdk/fixed-owner/owner8/queued.md) · [单测夹具](sdk/fixed-owner/unit-tests.md) |
| 采集与观测 | C ABI、BPF、调度观察与 CPU 归因 | [采集核心](observability/capture/README.md) · [paced SDK 采集](observability/capture/paced-sdk.md) · [POD](observability/capture/pod.md) · [全量调度](observability/full-scheduler.md) · [采样调度](observability/sampled-scheduler.md) · [用户态 CPU](observability/perf-usercpu.md) · [服务端埋点](observability/server-request-markers.md) |
| 组件诊断 | coro core、bthread 通知与线程位置 | [coro core](diagnostics/coro/README.md) · [parent dispatch](diagnostics/coro/parent-dispatch.md) · [native notify](diagnostics/coro/native-notify/README.md) · [通知组件回环](diagnostics/coro/native-notify/component.md) · [bthread 初始化](diagnostics/bthread-init-order.md) · [线程位置探针](diagnostics/coro-thread-probe.md) |
| 业务容量 | 实际 DataSystem Get/Set 的容量与尾延迟 | [2026-11-16 容量实验](capacity/datasystem-20261116.md) |

## 源码与复现材料

根 CMake 和 Bazel 直接引用 `src/` 的实现和 `tests/` 的用例。冻结输入、补丁、专用脚本和原始证据保存在 `repro/`。历史实验锁定的 C/C++ 字节保存在 `repro/frozen-sources/`，文件名为 SHA-256。旧路径链接到对应的归档对象，SDK staging 和组件构建可以继续通过旧文件名读取原始字节。维护中的 C/C++ 使用 [统一格式检查](../CODE_STYLE.md)，`verify.sh` 在构建前另外校验归档字节和链接目标。[模块归属与验证](../DEVELOPMENT.md) · [源码及文档迁移映射](../../repro/relocation.json)

运行旧实验时，先用迁移映射定位输入，再按指南指定的目录运行命令。旧路径 `supplemental/<实验>/<文件>` 通常先映射到 `repro/<实验>/<文件>`。文档的新路径见 `documentation_paths`，特殊执行入口见 `active_entrypoints`，已移除的转发路径在 `retired_paths` 指向规范源码。需要原路径和字节时，按历史回执的源版本检出；本次清理前的完整目录在提交 `d84f09f`。

| 旧入口 | 当前入口 |
|---|---|
| `supplemental/modules.json` | `experiments/modules.json` |
| `supplemental/run-native-pipeline.py` | `tools/run_native_pipeline.py` |
| `supplemental/ipc/CMakeLists.txt` | 根 `build.sh` 或独立 `cmake -S repro/ipc -B build/ipc` |
| `supplemental/ipc/build.sh` | `repro/ipc/build.sh` |
| `supplemental/ipc/build-rpc-v2.sh` | `repro/ipc/build-rpc-v2.sh` |

重新运行时，为构建、运行和图表各自保存新回执。只复算历史数据时选用对应的解析器和归档结果。[验收与性能报告](../benchmark/repro-layout-20261125/REPORT.md) · [早期实验索引](EXPERIMENTS.md) · [第一轮模块审阅快照](MODULES-SNAPSHOT.md)
