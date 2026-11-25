# Supplemental 模块边界与验证路线

> 2026-11-25 更新：本地已快进至审阅主干，并开始将实现迁入 src。**源码功能模块与测试开发视图以 [DEVELOPMENT.md](../docs/DEVELOPMENT.md) 为准**；以下 11-24 记录保留为实验域划分与第一轮验证快照。

审阅基线：`origin/master@111ffc6f0d11895fb3b5c3e02ca6933e16e55745`（2026-11-24）。
当前主工作区仍在旧提交，另有未提交的 IPC / benchmark 工具；因此本次使用主干导出的源码快照审查和运行离线测试，IPC 单独检查。目录的实际名称是 `supplemental`。

本次落地的是**逻辑模块、依赖清单、测试分层与可执行的离线验证入口**。没有移动冻结源码、改变实验语义、合并 SDK profile 或重写历史证据。目录搬迁与共享实现抽取按下述次序进行，不能把本次整理称为全部重构完成。

## 1. 当前混乱在哪里

1. `supplemental/README.md` 原来主要介绍一个线程探针，`experiments.md` 只索引早期少量实验，无法导航后来增加的 SDK、core 和观察器工作。
2. 文件按实验历史增长，而不是按职责分层：`ds-latency30` 同时有 pacer、driver、采集 ABI/helper 和单测；`fixed-owner-sdk-rpc` 同时有到达策略、builder、数据校验、观察器及多个子 profile。
3. `fixed32 strict → bounded → owner8 → queued` 是不同协议，不是后一个完全取代前一个。它们的迟到、排空、样本集合及验收条件不同；统一成几个松散 bool 容易让旧失败被新口径“修正”。
4. 代码复用隐藏在路径中：`stage_sources.py` 调用 fixed-owner builder；owner8/queued 逐级调用父 builder；native pipeline 使用 `tools/run_matrix.py` 与 `tests` 中的辅助代码；`mixed_entry.cpp` 直接 include `src/coro_pipeline.cpp`。
5. Python 工具依赖 cwd、`sys.path` 和动态文件导入。多个目录有同名 `selection`、`build_local` 等模块，跨目录在同一进程自动 discover 不可靠。
6. 实现、测试、补丁、网页脚本和证据混放。尤其 IPC 下 build/run/check/aggregate/plot/report 各自有多个版本，报告代码又与一次实验的固定目录、字段和版式耦合。
7. 有意保留的源码副本与可抽取的重复代码混在一起。`source-identities.json`、builder 内置 SHA 与补丁结果 SHA 绑定了原始字节；简单去重会改变可复现身份。

## 2. 建议的七个模块

机器可读目录是 [modules.json](modules.json)，它同时驱动测试。路径嵌套采用“最长匹配归属”，例如 `fixed-owner-sdk-rpc/full-sched-get` 归观察器，`ds-latency30/capture_helper.cpp` 归采集模块。

| 模块 ID | 职责 | 当前归属 | 不承担的工作 |
|---|---|---|---|
| `native-rpc` | 原生 Echo、传输与调用执行模型 | pipeline、caller-owned-io、bulk/write256、singleflight/buffered、idle/server-poll、thread probe | 不推导真实 SDK 性能 |
| `sdk-workloads` | SDK Get/Set 负载、到达/准入契约、完整 cohort 校验 | ds-latency30 驱动、finite diagnostic、fixed32 strict/bounded、owner8/queued | 不隐式选择后端或放宽旧门槛 |
| `capture` | 采集 ABI、纯采集核心、客户端 helper | ds-rpc-capture 核心、ds-latency30 中的 capture 文件 | 不部署服务、不决定性能验收 |
| `observability` | 离线解析、调度观察、实验埋点 | observe-pod、sampled-api-scheduler、full-sched-get、perf-usercpu、server-request-markers | CPU 栈/调度残差不直接证明 P99 因果 |
| `core-diagnostics` | DataSystem coro core 内存 Echo 与 bthread 调度诊断 | coro-core-component 及 parent/native-notify、bthread-init-order | 不等同于 SDK Get/Set 或生产优化 |
| `ipc` | 本地进程间传输、阻塞/轮询/退让策略 | 未提交的 supplemental/ipc | 不与 RPC 编解码成本直接画等号 |
| `evidence` | 保留历史业务实验与拒绝结论 | datasystem-capacity-20261116 | 结果文件不充当可复用 runtime |

`bench.py/benchlib` 属于仓库级编排层：读取配置、选择 runner、留存结果和生成报告；`tools/check_modules.py` 属于开发验证入口。两者不应互相调用以“顺便”启动真实负载。`src/lab.*` 属于基础 benchmark 统计与协议，不能让 SDK profile 的特殊门槛进入默认实现。

现有依赖与未来抽取方向：

```mermaid
flowchart TD
  CLI[bench.py / 配置与编排] --> Native[原生 RPC runner]
  CLI --> IPC[IPC runner]
  SDK[SDK workload / 独立入口] --> Capture[采集 ABI 与 helper]
  Core[Core staging / 诊断] --> Stage[当前 fixed-owner staging]
  Stage --> Capture
  Observer[观察器与离线分析] --> Capture
  Observer --> Contract[SDK profile 数据契约]
  Checks[check_modules.py] --> Offline[隔离的离线测试进程]
  Native --> Evidence[原始证据 / 版本与口径]
  IPC --> Evidence
  SDK --> Evidence
  Evidence --> Report[标准化数据与报告]
```

箭头是源码/契约依赖，不表示全部模块已经接入统一 benchmark CLI。SDK/core 的真实运行仍使用各自显式入口。

## 3. 可抽取的接口与禁止混用的部分

### 3.1 负载协议：显式 profile，而不是隐式继承

将来为新实现定义不可变的 `WorkloadProfile`：ID/版本、closed/open loop、owners、payload、arrival schedule、warmup/measure 规模、迟到策略、drain 和 histogram schema。每一份结果必须携带 profile ID；旧 profile 的样本与失败不能改归新 profile。

| profile | 不可抹平的区别 |
|---|---|
| finite closed loop | 下一次调用在上一调用结束后开始；没有固定 offered rate，结束阶段会 taper |
| fixed32 strict | 固定 global-ID 到达计划；超过 1 ms 迟到使 case 无效 |
| fixed32 bounded | 独立的迟到预算与到达周期契约；不能给 strict 实验补通过结论 |
| owner8 | 8 owners、16 ms owner 周期与提前唤醒；不等同于原 32 owners |
| owner8 queued | 保留迟到和债务，在 owner 内 FIFO 执行；必须计入队列等待和尾部排空 |

先保留当前各 validator，通过黄金 fixture 显式锁住差异，再抽取公共的 ID 集合、计数、时钟单调性与完整 cohort 校验。数值验收门槛是 profile policy，不进入通用 decoder。

### 3.2 生命周期与源码准备

- `SourceBundle`：输入源码身份、patch、生成文件身份、编译参数和输出目录。当前 fixed-owner → owner8 → queued 的 staging 链可逐步变成组合；不能先替换已经冻结的 builder。
- `OwnedRun`：READY/GO、所属 PID/TID、超时、退出和资源清理；进程退出成功与数据完整是两个独立判断。共享的是生命周期协议，不是硬编码的主机 CPU/端口。
- `TransportAdapter`：setup、request/response、drain、close；原生 TCP 与 IPC 可以共用编排契约，但不能假设有相同的拷贝、连接、notify 或崩溃恢复语义。
- `WaitStrategy`：只负责 poll/block/spin/yield/sleep 的等待行为。策略、spin budget、sleep/slack、server/client 配置必须进入结果；不能把 busy poll 与节省 CPU 的版本混作一个库名。

### 3.3 采集与报告

采集 ABI、二进制 POD 解码、样本关联和 profile 校验分层。`capture_abi.h` 等历史快照先保持字节不变；新公共 ABI 包必须有版本与兼容测试，而不是直接删掉重复头文件。

标准化 `CaseResult` 至少保留：profile/transport/源码与二进制身份、并发/worker/连接数、payload、等待策略、成功/失败/样本计数、RTT 与 scheduled latency、histogram schema、CPU 测量窗口、完整性/校准/性能门槛状态、raw evidence 引用。报告只读这些数据，不从文件名猜口径，也不把缺失值填 0。

现有 `benchlib.engine.records` 与 `benchlib.report` 是可继续演进的入口；IPC 的历史 aggregate/plot/report 先保留为复算工具。以后新增实验接入 schema，旧页面按原口径留档，不要求一口气重写所有历史报告。

## 4. 测试验证的五层

| 层级 | 内容 | 环境 | 本次统一入口 |
|---|---|---|---|
| L0 目录/契约登记 | 路径归属、缺失模块、未知依赖、未登记 Python 单测 | Python 标准库 | `check` |
| L1 离线单测 | 计数/ID、POD/时间、迟到、数据文件、mock builder/observer、校准门槛 | Python；部分 staging 测试需要 `patch` | `test`，10 suites |
| L2 native/component | C++ GREEN/RED、生命周期、内存检查、真正 pinned headers | 对应 Linux 编译器/依赖/二进制 | 各模块文档显式执行 |
| L3 SDK/observer integration | 真 SDK/Worker、映射与路由、READY/GO、BPF attach/cleanup | 受控 Linux 环境 | 手动明确配置，不自动 discover |
| L4 性能/校准 | 完整矩阵、off/on 配对、漂移、P99/P999、CPU、有效窗口 | 固定机器与负载协议 | benchmark/campaign 显式运行 |

L1 通过不能升级为 L2–L4 通过；`manual-only`、缺文件、0 tests、skip 均不是验收成功。观察器数据有效、观察器开销合格、后端性能目标达成必须分别记录。被拒绝的 write256/singleflight/idle 实验保留；buffered singleflight 的 native C32 筛选通过也不等于 SDK 的 30% 目标通过。

## 5. 现在可用的入口

```bash
# 模块及缺失文件；当前旧 checkout 会明确显示主干新增模块缺失
python3 tools/check_modules.py list

# --repo 是要检查的源码根目录，不移动当前工作区
python3 tools/check_modules.py check --repo /path/to/latest-master
python3 tools/check_modules.py test --repo /path/to/latest-master \
  --out results/module-check-new

# 只验证 SDK 离线契约；不会启动 SDK/Worker
python3 tools/check_modules.py test --repo /path/to/latest-master \
  --module sdk-workloads --out results/sdk-contracts-new

# 未提交 IPC 模块在主干里缺失是已知状态；显式要求它存在时必须通过
python3 tools/check_modules.py check --module ipc --require-workspace
python3 -B tests/module_catalog_test.py
```

完整主干快照的 `check` 允许缺失标记为 `workspace` 的 IPC，但会在输出中列出；正式纳入主干后应把它改成 `main`。`test` 仅运行清单内的离线 suites，并不会自动递归执行 dependencies 或 manual tests；要覆盖整个清单就不传 `--module`。目录全局归属和未登记测试检查不因模块筛选而隐藏。

每个 suite 独立 cwd/进程，显式 import 路径，屏蔽外部 PYTHONPATH；发现超时则停止该进程组并记录失败。输出目录必须新建，包含清单副本、逐 suite 命令/日志/计数、源文件 SHA256 和 summary；结果不自动进入现网网页。根 unittest 测试覆盖命名冲突、错误/跳过/空 suite、超时、目录归属和依赖异常。

## 6. 本次验证和下一步

在上述主干源码快照上，10 个离线 suites 共 336 tests 通过：pipeline 3、bulk 7、finite 73、fixed32 81、owner8 25、queued 28、POD 47、sampled 32、full-sched 31、perf 9。统一入口另有 7 项测试通过。没有重跑 C++、真实 SDK、BPF 或性能矩阵。

证据在 `results/module-review-20261124-v2/`；可追踪摘要见 `docs/benchmark/module-review-20261124.json`。这些是本次离线验证结果，不覆盖历史 private ELF 的运行资格。

后续按以下次序收敛：

1. **集成基线**：先独立保存未提交 IPC/benchmark 工作，再与最新主干集成；不要在当前落后且有修改的 checkout 上批量搬目录。
2. **共享数据与构建接口**：抽取新版本的 `SourceBundle`、POD decoder、cohort/identity 校验；用当前 336 个离线测试加黄金 fixture 做对照，旧 profile 继续可复算。
3. **执行层分离**：为新代码拆分 transport、workload、wait policy、OwnedRun；优先解除 native runner 对 `tests/` 的运行时依赖及 `.cpp` 直接 include。
4. **IPC 整理**：新增实现采用 `transports/`、`policies/`、`runners/`、`validation/`；分析/报告走仓库级 schema。对外旧脚本保留兼容入口，冻结源码与 evidence 不移动。
5. **按域迁移目录**：新模块采用下列布局，历史实验由 registry 导航；每次只迁一个模块，重算路径/编译依赖并重新绑定验证证据。

```text
modules/<domain>/<component>/   # 新的可复用实现，不自动把旧 snapshot 当库
  src/                         # 公共接口与实现
  tests/unit/                  # 纯契约
  tests/integration/           # 显式依赖环境
experiments/<profile>/         # 配置、gate、入口与复现说明
analysis/                      # decoder、validator、统计与报告适配
supplemental/...               # 冻结实验、补丁、旧入口与历史证据
```

不建议先做一个包揽全部传输/SDK/observer 的大基类，也不建议按文件扩展名机械分 cpp/python/json。边界应围绕生命周期、数据契约和证据身份来划分。
