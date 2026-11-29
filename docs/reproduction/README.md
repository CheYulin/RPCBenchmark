# 实验复现指南

按要验证的问题选择文档。每份指南对应仓库内的运行入口、依赖、参数和结果记录。通用 RPC/IPC 使用根目录 `build.sh`、`verify.sh` 和 `bench.py`。[构建与验收](../BUILDING.md) · [开发视图](../DEVELOPMENT.md) · [实验与套件清单](../../experiments/modules.json)

## 按实验领域查阅

| 实验领域 | 验证的问题 | 指南 |
|---|---|---|
| 原生 RPC | Echo 的调用模型、I/O 调度与变体筛选 | [原生 Echo](native-rpc/echo.md) · [pipeline](native-rpc/pipeline.md) · [caller-owned IO](native-rpc/caller-owned-io/README.md) · [bulk IO gate](native-rpc/bulk-io-gate.md) · [write256](native-rpc/write256.md) · [singleflight](native-rpc/singleflight.md) · [buffered singleflight](native-rpc/buffered-singleflight.md) · [idle coalescing](native-rpc/idle-coalescing.md) · [server poll](native-rpc/server-poll.md) |
| 本机 IPC | 进程间 Echo、等待策略与资源开销 | [选型与入口](ipc/README.md) · [五库矩阵](ipc/MATRIX.md) · [阻塞](ipc/BLOCKING.md) · [退让](ipc/ADAPTIVE.md) · [历史结果](ipc/RESULTS.md) |
| SDK/Worker | Get/Set、到达与准入、不同 owner profile | [paced](sdk/paced/README.md) · [priming](sdk/paced/priming-design.md) · [finite](sdk/finite.md) · [fixed32 strict](sdk/fixed-owner/README.md) · [bounded](sdk/fixed-owner/bounded.md) · [owner8](sdk/fixed-owner/owner8/README.md) · [queued](sdk/fixed-owner/owner8/queued.md) · [单测夹具](sdk/fixed-owner/unit-tests.md) |
| 采集与观测 | C ABI、BPF、调度观察与 CPU 归因 | [采集核心](observability/capture/README.md) · [paced SDK 采集](observability/capture/paced-sdk.md) · [POD](observability/capture/pod.md) · [全量调度](observability/full-scheduler.md) · [采样调度](observability/sampled-scheduler.md) · [用户态 CPU](observability/perf-usercpu.md) · [服务端埋点](observability/server-request-markers.md) |
| 组件诊断 | coro core、bthread 通知与线程位置 | [coro core](diagnostics/coro/README.md) · [parent dispatch](diagnostics/coro/parent-dispatch.md) · [native notify](diagnostics/coro/native-notify/README.md) · [通知组件回环](diagnostics/coro/native-notify/component.md) · [bthread 初始化](diagnostics/bthread-init-order.md) · [线程位置探针](diagnostics/coro-thread-probe.md) |
| 业务容量 | 实际 DataSystem Get/Set 的容量与尾延迟 | [2026-11-16 容量实验](capacity/datasystem-20261116.md) |

## 源码、用例与历史记录

| 用途 | 位置 |
|---|---|
| RPC/IPC、SDK 实现与采集 ABI | [src](../../src/) |
| 单元契约、SDK 策略与真实进程验证 | [tests](../../tests/) |
| 公共配置与专项实验的脚本、输入和补丁 | [experiments](../../experiments/) |
| 历史测量、失败样本和图表汇总 | [按实验分组的证据](../benchmark/evidence/) |

从当前 checkout 运行时，SDK 构建器读取当前源码。通用验收使用 `./verify.sh --profile smoke --preset tiantiyun`。历史报告中的路径、参数和命令对应各自的 Git 提交。需要旧目录完整布局时，可从仓库根目录创建独立工作树。

```bash
git worktree add --detach ../rpcbenchmark-historical 6b615b5
```

[早期实验索引](EXPERIMENTS.md) · [验收与性能报告](../benchmark/repro-layout-20261125/REPORT.md)
