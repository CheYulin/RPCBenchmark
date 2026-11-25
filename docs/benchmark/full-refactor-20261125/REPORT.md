# 全仓重构验证记录（持续更新）

范围：原生 RPC、IPC、SDK workload、capture、观察器、组件诊断、编排/报告、构建与测试。全仓逐文件清单见 [inventory](../refactor-inventory-20261125.json)；登记不代表完成，冻结补丁与历史快照须逐项说明用途和身份。最终 rebase、CMake/Bazel 和性能验收尚未完成。

## 已完成改动

- IPC 五个入口迁入 `src/transports/ipc`；旧路径为薄转发。阻塞/退让共用 `notification_transport.h`，保留 clear → scan → wait 和 publish → notify 的时序；CMake 链接功能库，不再编译兼容 `lab.cpp`。
- 阻塞/退让 ST 合为 `tests/integration/ipc/wait_lifecycle.py --strategy ...`，共享测试驱动，保持不同 worker 数及等待参数。
- perf 离线解析归入 `src/rpcbench/analysis/perf.py`，旧模块兼容导入；迁移后观察器 119 项离线契约再次通过。
- 离线报告记录 src、分层 tests、编排、工具、配置和 supplemental 的哈希；测试期间新增、删除或修改源码会使验证失败。

## UT / ST 的目的与证据

| 类型/套件 | 目的 | 本轮结果及边界 |
|---|---|---|
| UT：模块目录/执行器 8 项 | 路径归属、隔离、失败/跳过/超时判定、模块源码变化追踪 | 本地通过；不代表网络/SDK 可用 |
| 离线契约：native 10 项 | pipeline 计数与 bulk 数据验收 | 通过 |
| 离线契约：SDK 207 项 | finite/fixed/owner8/queued 的到达、迟到、债务及数据完整性；含 fixture、补丁与子进程检查 | 通过；并非真实 SDK/Worker ST，不能将全部离线测试都称为纯 UT |
| 离线契约：观察器 119 项 | POD/调度/perf 解码、时钟与缺失数据拒绝 | 通过；未证明实际 BPF 挂载及观察器校准 |
| 构建：IPC 7 个目标 | polling 三个库、blocking/adaptive 各两个库的模块链接 | tiantiyun Release 新目录构建通过 |
| ST：IPC 阻塞/退让，每种 6 个场景 | 两个库各两轮 idle 退出/命名空间复用，外加 peer 暂停后的请求超时 | 新产物、原测试入口通过；去重后的共享测试驱动待重新运行 |
| Benchmark：72 case | Boost/iceoryx2 × poll/block × 64/4096 B × C1/C32/C128 × 3 轮；每端 1 worker，3s 测量 | 72/72，退出 0，全部样本守恒。详见下方 |

迁移后的总清单通过 365 项、13 个离线套件。模块目录检查覆盖 520 个文件与 91 个测试登记。阶段 336 项与当前 365 项分别保留证据。[当前离线回执](module-gate-365.json) · [早期离线回执](offline-contracts.json)。IPC 原始运行目录为 `tiantiyun-80c128g:/opt/rpc-full-refactor-20261125`，独立于历史 `/opt/rpc-ipc-validation-20261111`；只复用锁定依赖，不复用被测二进制。

## IPC 性能结果

2026-11-25 07:44:01–07:52:06 UTC，tiantiyun。每组展示三轮的中位数，图中误差线为最小至最大值。单轮最少 87,816 个成功样本。CPU 为双端 cgroup 合计核数，从预热结束标记测到报告刷出。PSS 为预热后的双端点采样。

![并发变化下的 P99、P999、吞吐与 CPU](ipc-benchmark.png)

并发 32 的结果如下。

| Payload | 实现 | P99 µs | P999 µs | 百万请求/s | CPU 核数 | CPU µs/请求 | PSS MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| 64 B | boost-poll | 16 | 32 | 1.627 | 1.98 | 1.23 | 67.5 |
| 4096 B | boost-poll | 26 | 40 | 0.904 | 1.99 | 2.22 | 67.9 |
| 64 B | boost-block | 20 | 32 | 1.351 | 1.71 | 1.28 | 67.5 |
| 4096 B | boost-block | 30 | 48 | 0.837 | 1.77 | 2.13 | 67.9 |
| 64 B | iox-poll | 48 | 85 | 0.515 | 1.99 | 3.90 | 83.0 |
| 4096 B | iox-poll | 54 | 97 | 0.425 | 1.99 | 4.72 | 83.4 |
| 64 B | iox-block | 64 | 126 | 0.400 | 1.94 | 4.91 | 83.0 |
| 4096 B | iox-block | 79 | 177 | 0.337 | 1.94 | 5.78 | 83.4 |

64 B / C32 下 Boost 阻塞从 1.99 核降至 1.71 核，吞吐从 163 万降至 135 万请求/s，P99 从 16 到 20 µs。此时每请求 CPU 从 1.23 到 1.28 µs。满载时降低总 CPU 用量会伴随处理速率变化。4 KiB / C32 下四个候选的 P99 均高于 20 µs。

本组产物来自阶段源码快照。数据含各轮范围、二进制哈希、原始 JSON 哈希及时间戳。[完整结果](ipc-benchmark.json)

## 原生 RPC 性能结果

tiantiyun 的阶段源码产物完成 36/36 个 case，覆盖 64 B、4 KiB、并发 1/32/128、每端 4 workers 和三轮配对。排行榜生成 6 个同条件分组，均有两个实现。2026-11-25 08:27:20–08:29:51 UTC。以下为并发 32 的中位数。CPU 计到 client 退出，内存为 RSS 点采样。IPC 的 CPU 截止点和内存指标不同，分别呈现。

| Payload | 实现 | P99 µs | P999 µs | 百万请求/s | CPU 核数 | CPU µs/请求 | RSS MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| 4096 B | brpc | 1936 | 2144 | 0.050 | 1.56 | 31.61 | 78.4 |
| 4096 B | coro | 143 | 309 | 0.271 | 6.15 | 23.16 | 17.3 |
| 64 B | brpc | 1664 | 1744 | 0.059 | 1.54 | 26.65 | 78.3 |
| 64 B | coro | 127 | 174 | 0.303 | 6.10 | 20.48 | 18.6 |

[运行 manifest](native-stage1-manifest.json) · [排行榜](native-stage1-leaderboard.json) · [数值和波动](native-stage1-summary.json)。原始证据位于 tiantiyun 的 `/opt/rpc-full-refactor-20261125/native-stage1/native-ranked`。

## 模块专项验证

| 类型 | 套件 | 目的与本轮结果 |
|---|---|---|
| UT | SDK 调度/准入 | pacing、priming、finite、bounded32、owner8、queued8。保留迟到和欠账边界，RED 匹配预期退出和断言。 [回执](sdk-cpp-ut.json) |
| ST | SDK / Worker | 检查真实 Get/Set、采集助手与 SDK 版本绑定。现有 stock SDK 缺少 `KVClient::RegisterCudaFuncs`，编译退出 1，未启动 Worker。 [回执](sdk-stock-st.json) |
| UT/ST | Capture | 观察器契约、选择等价、跨 DSO ABI/所有权及负例。121 项观察 UT、22 个 DSO 验证步骤达到预期。 [报告](CAPTURE.md) |
| UT/ST | 诊断 | marker 默认关闭与启用 seam，独立 bthread 初始化次序、回调和退出。8 项 marker 检查和 4 次真实进程验证。 [报告](DIAGNOSTICS.md) |
| UT | Native CMake | 直方图分位、参数/负载/输出契约和 drain 控制。 [逐项回执](native-stage1-ctest.xml) |
| ST | Native CMake | bRPC/coro 回环字节校验、线程池、pipeline 停机、混合负载两种样本范围、实际 caller IO。13 项 CTest 总体通过。 [逐项回执](native-stage1-ctest.xml) |
| UT/ST | Native Bazel | 根包 8 个阶段测试通过，包含独立 bRPC/coro、pipeline、mixed 与统计契约。原始日志在 `native-stage1/verification/bazel-root-targets.log`。 |

## 后续必须完成

1. 所有源码逐项迁移/抽象或说明冻结依据；SDK、capture、观察器、诊断、编排均在范围内，不能只完成原生 RPC/IPC。
2. 核对依赖边界与测试注册，清理重复实现，补功能差异的 UT 和真实协作/失败路径 ST；保留原有 profile 契约。
3. 完成配置/套件/验收关联、可比较结果与排行榜、时间/版本/证据追溯；完善跨输入和版本回归测试。
4. 新产物完成 RPC/IPC 性能矩阵、时延/CPU/内存与波动报告，必要观察器单独校准；对历史对照明确产物身份。
5. rebase 最新 master 后在最终提交上通过支持目标的 CMake/Bazel、UT/ST 与实际 benchmark；确认结果后发布网页。
