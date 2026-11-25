# 采集与观察器重构验证

采集 ABI、collector、SDK client 已有明确源码归属。Linux 观察器和离线分析分开维护，历史入口继续转发。当前验证覆盖 Python 离线契约、C11 ABI 和真实 fixture DSO。SDK/Worker 联调、BPF 校准与采集开销仍待真实运行。

| 模块 | 归属与职责 |
|---|---|
| 采集 ABI 与核心 | `src/capture/abi`、`src/capture/core`，固定 ABI2 布局和单 provider 的 TLS、容量、发布及封存语义 |
| SDK client | `src/capture/client`，提供 SDK 镜像身份检查与各 caller 的 Session。历史 SDK staging 继续使用受哈希约束的旧快照 |
| Linux 观察器 | `src/rpcbench/observe`，负责 POD、sampled scheduler 和 owned scheduler 的 probe 资源与生命周期 |
| 离线分析 | `src/rpcbench/analysis`，负责 POD/调度/perf 解码、区间、同 cohort 关联和数据完整性 |
| 测试夹具 | `tests/support` 保存合成输入、独立编码与 gate 模型。DSO 测试源码位于 `tests/integration/capture` |

POD 与 sampled scheduler 共用 seed 17、mod 64 的选择算法。sampled 保留 phase 1/2 检查，POD 保留原 phase 接口。采集核心只调整头文件路径，BPF C 文件内容保持原字节。SDK 构建读取的 helper 与 ABI 快照已按 Git 版本和 SHA256 核对。

## 测试目的与结果

| 类型和套件 | 目的 | 本轮证据 |
|---|---|---|
| UT POD 47 项 | 验证线格式、保留坏行、丢失和计数守恒、唯一调用关联、跨 phase 前缀与 fake FD 生命周期 | macOS Python，正常和优化模式通过 |
| UT sampled scheduler 34 项 | 验证 selector、半开区间和时钟边界、所有权、预热前绑定、未知时间保留和失败路径 | 包括新增的能力缺失和部分 attach 两项负例，优化模式通过 |
| UT full scheduler 31 项 | 验证 gate 关闭/排空、附件关闭、owner/提交顺序和原 ledger 的精确回放 | macOS Python，正常和优化模式通过 |
| UT perf 9 项 | 验证 leaf/inclusive 聚合、读取边界、丢失和截断、脱敏与不确定性 | macOS Python，优化模式通过 |
| UT C11 header | 用 C 编译器实际编译并运行 ABI 头文件布局契约 | tiantiyun GNU11，编译及执行均 exit 0 |
| ST capture DSO | 用真实 `dlopen` fixture 验证单 provider、ABI 拒绝、TLS 负例、异常封存竞态、热路径分配负例和导出闭包 | tiantiyun GNU11，22 步均符合期望，包含 12 组正向语义检查和预期非零退出的负例 |
| 迁移等价性 | 验证共享 selector、历史源码指纹与代表性 replay 输出 | 200,000 个 phase/arrival ID 的选择完全一致，共选中 3,056 个。14 个历史哈希与 Git blob 一致，5 组合成 replay 输出摘要一致 |

Linux DSO 测试使用内核 `5.14.0-514.el9.x86_64`，UTC 2026-11-25 07:53:02 至 07:53:06。原始命令、输出和编译器版本留在 `tiantiyun-80c128g:/opt/rpc-full-refactor-20261125/capture-uyoDKv/dso-evidence`。归档包含源码和新产物哈希、期望与实际退出码。[DSO receipt](capture-dso.json)

历史原路径对应 Git 版本 `111ffc6f0d11895fb3b5c3e02ca6933e16e55745`。`validation.json`、`contract.json` 和既有负例继续记录原验证对象，重构版本保留独立证据。[等价性记录](capture-equivalence.json)

复测入口：

```sh
python3 -B tools/check_modules.py test --module observability --out results/observation-new
CC=/usr/bin/gcc CXX=/usr/bin/g++ python3 tests/integration/capture/run_dso.py --out results/capture-dso-new
```

## 待验证

实际 SDK/Worker 的 provider 装载、POD+BPF 同 cohort 校准、原生观察器 bind/unbind 和负载下丢失监测仍需在 tiantiyun 上验收。采集性能须使用相同负载做 stock、disabled、enabled 三组对照，记录窗口、CPU、尾时延与样本。以上单测、fixture ST 和历史观察结果不计入本轮性能排名。
