# RPCBenchmark 重构验证与性能报告

## 1. 版本与范围

性能采样提交 `33d65aaf7791cd4491df658fca4571facee302d2` 已 rebase 到 master `111ffc6f0d11895fb3b5c3e02ca6933e16e55745`，在 tiantiyun-80c128g 从干净 checkout 构建和运行。维护代码按负载、执行、传输、测量、结果校验、采集与分析归入功能模块。旧入口继续兼容，冻结源码和补丁保留原始身份。[开发视图](../../DEVELOPMENT.md) · [全仓清单](../refactor-inventory-20261125.json)

IPC 复用通知传输和进程测量模块，保留 blocking/adaptive 的等待时序。原生 pipeline 与 mixed 负载链接统一实现。SDK 共享源码绑定、计数和几何校验，保持四种 profile 的准入/迟到/欠账规则。观察器、采集与诊断保有独立测试目的。[采集报告](CAPTURE.md) · [诊断报告](DIAGNOSTICS.md)

最终源码 `9a46dfd868b33aebf456d1f268d54ddffb60eb02` 在同一 master 基线上重新完成干净构建和运行验收。CMake 原生 13 项、IPC 2 套件、Bazel 13 项及 365 项离线测试通过。两个 GCC 11 兼容入口的严格编译与实际回环通过。最新提交同时完成 6 个 64B/C32 的 benchmark 冒烟 case。[最终提交验收](head-verification.json) · [C32 执行 manifest](head-c32-manifest.json)

## 2. UT 与离线契约

Linux 上 13 个 Python 套件通过，共 365 项。先使用测试清单按模块核对路径与别名，再在隔离进程中执行。源码/参数改变、0 tests、跳过和不符合预期的 RED 都使对应验收失败。[离线回执](rebased-offline-contracts.json)

| 套件 | 目的 | 通过项 |
|---|---|---:|
| pipeline-counters | 拒绝错误的计数、lane 深度及样本归并。 | 3 |
| bulk-validator | 验证混合负载分组守恒、配对门槛和失败传播。 | 7 |
| finite-contracts | 验证有限 closed-loop、计数守恒与 capture 身份。 | 73 |
| fixed32-contracts | 验证 strict/bounded 下校验、到达与欠账上限。 | 81 |
| owner8-contracts | 验证八 owner 的映射、配对身份和记录拒绝规则。 | 25 |
| queued-contracts | 验证队列准入、完成及 debt 验收。 | 28 |
| sdk-source-bundle | 验证源码摘要不匹配和 staging 期间的源码变化会被拒绝。 | 2 |
| pod-contracts | 验证 POD 样本选择、时钟、连表和错误丢弃。 | 47 |
| sampled-contracts | 验证采样调度事件解码、连接和采集器失败清理。 | 34 |
| sched-contracts | 验证 sched 事件归属、时间窗口与不完整证据。 | 31 |
| perf-parser | 验证 perf 调用栈、计权和丢失事件的解析。 | 9 |
| benchmark-report-contracts | 核对配置与矩阵、证据校验、排名资格、版本历史及输出页面。报告流程用隔离的子进程数据夹具。 | 14 |
| module-gate-contracts | 核对归属与套件登记、隔离、筛选、跳过、失败和超时门槛以及源码追溯。 | 11 |

C++ 原生 UT 检查直方图、参数/负载/输出与排空状态机。RED 驱动校验四个明确的失效场景。SDK C++ 离线策略覆盖 pacing/priming、finite、bounded32、owner8、queued8 和语义负例。额外 selector 34 个 golden 和单独语义负例符合预期，五组固定 SDK legacy 契约通过。server marker 覆盖阶段、并发、饱和、失败提交和关闭分支。[SDK C++ 回执](sdk-cpp-ut.json) · [诊断回执](diagnostic-runtime.json)

## 3. ST 与构建

| 套件 | 目的 | 结果 |
|---|---|---|
| 原生 CMake 与 Bazel | 真实 bRPC/coro Echo、独立 handler 池、深度和逆序、错误与超时、caller IO、mixed 两个负载类和退出 | 两种构建各 13 项通过，包含原生 UT |
| IPC CMake | 7 个 poll/block/adaptive 目标，阻塞/退让在两库上的空闲退出、复用和超时 | 构建通过，2 个 ST 共 12 个场景 |
| IPC/runner smoke | 三库轮询、C1 legacy probe、adaptive C32 与 native pipeline 通过统一入口 | 新产物运行通过 |
| Capture DSO | C ABI、跨 DSO/TLS、容量、所有权、发布与失败语义 | 22 步达到预期 |
| 真实 SDK/Worker | 真实 Get/Set、readback、采集 identity、进程退出 | 锁定产物上 20 个 ST 通过。finite 的采集开关以及 strict32/bounded32/owner8/queued8 的 bRPC 与 coro Get/Set 共 9,216 次成功调用，1,280 次键值回读通过 |
| 外部 core/观察器 | 精确源码生成、真实组件行为与 BPF 校准 | 精确源码生成、60 条构建/测试命令与六组真实回环通过，核验 1,204,224 条请求。POD 自建 fixture 的正常和读失败校准通过。full scheduler 核对 512 次调用和 25,232 条事件，sampled scheduler 核对 8,192 次调用边界和 124 个区间 |

[CMake 原生回执](rebased-rpc-tests.xml) · [CMake IPC 回执](rebased-ipc-tests.xml) · [Bazel 日志](rebased-bazel-rpc.log) · [DSO 回执](rebased-capture-dso.json) · [finite SDK](sdk-finite-st.json) · [coro SDK](sdk-fixed-coro-st.json) · [bRPC SDK](sdk-fixed-brpc-st.json) · [core](core-live-st.json) · [POD](pod-live-calibration.json) · [调度观察器](scheduler-live-st.json)

单飞、缓冲单飞、轮询和 idle 的冻结 overlay 分别通过 30、39、6 和 9 个场景，另有 4 个真实 idle 生命周期场景通过。write256 首次在 GCC 11 的混合旧入口编译失败。恢复作用域诊断后，两种写块均通过预检和 mixed smoke。最终源码随后统一两个旧入口的兼容适配。最新提交也修复了 caller-owned IO 自检中 Linux TID 回收窗口的瞬态误判。复现中 FD 始终是 4，额外 TID 约 1ms 后消失。修复要求 FD 立即回到基线，TID 集合在 100ms 内精确回到基线。修复后 250 个独立进程各重复 128 轮，通过压力复验。性能数据仍绑定 `33d65aa`。后续修改集中在旧入口和 caller-owned IO 自检，108-case 的原生 Echo 和 IPC 目标继续使用原测量路径。[overlay 回执](native-overlays.json) · [修复复验](write256-gcc11-fix.json)

SDK 补测保留两种独立失败记录。stock SDK 缺少 `KVClient::RegisterCudaFuncs`。finite 额外设置路由模式时会发出 `QUERY_AND_GET`，触发该采集协议的 `MISSING_PRIMARY`。按锁定协议配置执行的 20 个 case 通过。[stock SDK 回执](sdk-stock-st.json)

## 4. IPC 性能

Boost/iceoryx2 × 轮询/阻塞 × 64B/4KiB × 并发 1/32/128 × 3 轮，共 72 case。每端 1 worker。CPU 计到报告刷出，PSS 为预热后的点采样。图中取三轮中位数，误差线为最小至最大值。

![本地 IPC 并发曲线](rebased-ipc.png)

| Payload | 实现 | P99 µs | P999 µs | 百万请求/s | CPU 核数 | CPU µs/请求 | PSS MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| 4096 B | boost-block | 30 | 37 | 0.843 | 1.75 | 2.11 | 67.9 |
| 4096 B | boost-poll | 30 | 39 | 0.912 | 1.99 | 2.20 | 67.9 |
| 4096 B | iox-block | 64 | 141 | 0.340 | 1.93 | 5.75 | 83.3 |
| 4096 B | iox-poll | 54 | 100 | 0.428 | 1.98 | 4.69 | 83.3 |
| 64 B | boost-block | 18 | 29 | 1.391 | 1.71 | 1.24 | 67.5 |
| 64 B | boost-poll | 15 | 29 | 1.608 | 1.99 | 1.25 | 67.5 |
| 64 B | iox-block | 54 | 107 | 0.405 | 1.94 | 4.86 | 82.9 |
| 64 B | iox-poll | 48 | 87 | 0.506 | 1.99 | 3.96 | 82.9 |

64B / C32 下，Boost 阻塞 P99 为 **18 µs**（三轮均为 18），P999 中位数 29 µs。双端 CPU 从轮询的 1.99 核降至 1.71 核，吞吐从 161 万降至 139 万请求/s。4KiB / C32 下，两种 Boost 等待策略的 P99 均为 30 µs。单 lane 与高并发的排序见曲线。内存为点采样，成本比较同时看总 CPU 和每请求 CPU。

## 5. 原生 RPC 性能与排名

bRPC/coro × 64B/4KiB × 并发 1/32/128 × 3 轮，共 36 case，每端 4 workers。CPU 计到客户端退出，内存为预热后 RSS。两种框架各自使用 bthread/protobuf 与 Asio/struct_pack。IPC 与原生 RPC 的线程预算和 CPU 计时截止时间不同，各自在同条件内排名。

![原生 RPC 并发曲线](rebased-native.png)

| Payload | 实现 | P99 µs | P999 µs | 百万请求/s | CPU 核数 | CPU µs/请求 | RSS MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| 4096 B | brpc | 1920 | 2080 | 0.050 | 1.55 | 31.75 | 77.6 |
| 4096 B | coro | 140 | 207 | 0.273 | 6.17 | 23.01 | 19.3 |
| 64 B | brpc | 1680 | 1776 | 0.058 | 1.54 | 26.67 | 75.1 |
| 64 B | coro | 130 | 180 | 0.304 | 6.10 | 20.45 | 17.3 |

在 64B / C32 的这套 Echo 配置中，coro 中位 P99 为 130 µs、吞吐约 30.4 万请求/s，bRPC 为 1,680 µs 和约 5.84 万请求/s。coro 使用更多总 CPU。完整输入集支持按指标和条件门槛查看排名，12 个分组均保留每轮数据和版本。[排行榜](rebased-leaderboard.json) · [三轮汇总](rebased-summary.json)

## 6. 可复现证据

运行 `90bf0f75fd844663823916ae22e712e3`，UTC 2026-11-25T08:54:10.499937+00:00 至 2026-11-25T09:04:49.671252+00:00。108 个原始结果逐个核验 SHA256，所有数据绑定同一候选提交，单轮最少 76,192 个成功样本，错误为 0。完整证据在 `tiantiyun-80c128g:/opt/rpc-full-refactor-20261125/rebased-eGHPe9`。源码、编译选项、二进制、依赖、确认版配置、时钟口径和各轮原始相对路径见 manifest。[运行 manifest](rebased-manifest.json) · [证据回执](rebased-evidence.json)

`bench.py report RUN_DIR` 重建 HTML 和 JSON，`bench.py history … --out NEW_DIR` 跟踪不同批次/版本。阶段实验仍可按原产物追溯。[IPC 阶段样本](ipc-benchmark.json) · [原生阶段样本](native-stage1-summary.json)

线上报告已通过 1440、900、390 px 的图表、目录、横滑和排行榜筛选验证。[线上报告](https://yche.me/perf/rpcbenchmark-refactor-20261125.html) · [浏览器回执](website-browser.json)

观察器使用自有 fixture 验收挂载、事件、读取失败和退出。实际 SDK 负载下的 BPF 开销和规模上限需按单独测量口径评估。
