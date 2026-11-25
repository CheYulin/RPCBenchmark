# RPCBenchmark 重构方案

2026-11-25 · 功能模块、实验配置与测试开发视图

## 1 目标与现状

**目标：源码按功能组织，实验用配置描述，测试按契约分层，报告从同一份结果生成。** 新增一个实验应主要增加配置和必要的适配器，不再复制一套构建、压测、校验及页面脚本。

当前已有 YAML/JSON benchmark 入口、离线测试清单和 CTest，但尚未统一全部 SDK、采集及历史实验。第一批源码已拆分，仍是工作区改动，不能描述为已发布的软件版本。

| 当前问题 | 重构决策 |
|---|---|
| supplemental 按实验历史堆积，源码与报告混放 | 可维护实现进入 src；实验入口和历史证据分开 |
| runner 从 tests 导入公共校验 | 生产结果契约放 src，测试只依赖契约 |
| 测试夹具与统计检查重复 | 共用夹具、参数化用例；保留不同失败语义 |
| 配置与 gate 分散，成功含义不清 | 分离实验、验证套件、验收策略三个描述 |

本轮不建设远程调度平台，也不把不同 SDK profile 合成一个大基类。历史源码哈希和失败证据继续保留。

## 2 功能模块与开发视图

依赖方向为：**配置 → 编排 → 负载 / 执行模型 / 传输 → 测量与结果 → 报告**。生产模块不依赖 tests；基础统计不依赖具体传输。

| 功能模块 | 源码归属 | 职责 |
|---|---|---|
| 配置与测量 | src/benchmark | 参数、phase、计数、直方图 |
| 负载 | src/workload | Echo / SDK 请求、到达计划、字节校验 |
| 执行与生命周期 | src/execution、src/runtime | owner、并发、准入、等待、排空和退出 |
| 传输适配 | src/transports | bRPC、coro、IPC 的连接与收发 |
| 采集与分析 | src/capture、src/rpcbench | ABI、解码、关联、结果契约和离线分析 |
| 输出与编排 | src/reporting、benchlib | JSON、runner 适配、证据归档和 HTML |

**已落地：**配置、测量、Echo、退出处理、JSON 输出，以及 bRPC/coro/pipeline/caller IO 源码归位；公共 Python 校验进入 src/rpcbench/validation。传输入口仍包含专有循环，尚未全部抽成可组合接口。

**待迁移：**SDK workload、capture、IPC 和观察器。表中是目标布局，不表示这些目录均已实现。需要稳定的边界是 WorkloadProfile、SourceBundle、OwnedRun 和 CaseResult；先明确各自输入/输出与生命周期，再按实际复用需求提取接口。

```text
src/          功能实现；只有一份可维护代码
experiments/  实验配置、profile 和验收引用
tests/       unit / integration / support
supplemental/ 兼容入口、冻结实验、补丁和历史结论
results/      每次运行生成的日志与证据，不作为源码
```

strict、bounded、owner8、queued 的迟到、债务和排空规则不同，应作为独立、带版本的 profile；只能抽取共用机制，不能通过放宽参数替旧失败补出通过结论。

**开发视图与关键接口。** 实线表示当前可追踪的调用或数据流；虚线框表示待统一的设计接口。

![开发视图](diagrams/rpcbenchmark-development-20261125.svg)

图 2-2 开发视图：模块依赖与关键接口

| 边界 | 接口 | 协作约定 |
|---|---|---|
| I1 / 配置 → 编排 | load → plan → execute | 规范化配置、argv、case 矩阵；计划阶段不启动进程。 |
| I2 / 编排 → 被测程序 | binary + argv；parse → Options | 运行参数进入进程；READY、WARMUP_DONE 和退出码由 runner 读取。 |
| I3 / 请求循环 → 功能模块 | makePayload；caller_io::drain | 负载语义与 IO owner/退出生命周期分离。统一 workload/wait 接口尚待抽取。 |
| I4 / 请求循环 → 测量与输出 | Stats.record / merge；report | Phase 内计数、直方图和排空；输出 JSON、错误和样本总数。 |
| I5 / 结果 → 验证与报告 | records；validate_stats / validate；report | 原始结果归档并按 runner 校验；规范化 dataset → summary / HTML。当前各 runner 的校验并非全由同一入口完成。 |
| I6 / 测试 → 模块 | unit / integration + support | 单元调用公开契约；集成测试以共享夹具启动真实进程。生产代码不反向依赖测试。 |

**部署视图。** 控制端显式操作 Linux 测试机，client/server 独立运行；验证后的结果再发布到报告站点。

![部署视图](diagrams/rpcbenchmark-deployment-20261125.svg)

图 2-3 部署视图：执行环境、进程与发布边界

| 边界 | 通道 | 协作约定 |
|---|---|---|
| D1 / 控制端 → 测试机 | SSH / 文件同步 | 操作者传递提交、配置与依赖身份，显式构建和启动；不表示已有远程调度服务。 |
| D2 / runner ↔ 进程 | argv / stdout / stderr / signals | READY、WARMUP_DONE、超时与退出清理。SDK 的 READY/GO 属于独立路径。 |
| D3 / client ↔ server | TCP 或共享内存 IPC | 发送请求、接收响应并校验；CPU/NUMA、并发和等待策略属于实验条件。 |
| D4 / runner → 证据 | raw JSON + logs + manifest | 保存来源、窗口、样本及退出状态；失败也留档，不以报告生成代替结果有效。 |
| D5 / 证据 → 报告站点 | 审核后的文件 + Git 发布 | 显式发布到 xqyun/yche.me；页面服务不参与 benchmark 计时或负载执行。 |

## 3 Benchmark：用配置描述实验

**现有机制：**bench.py 读取 YAML/JSON，校验参数并展开矩阵，经 runner 启动已编译二进制，生成原始结果、manifest 和 HTML。当前支持 ipc-adaptive、ipc-blocking、rpc-matrix、native-pipeline；SDK/BPF 仍使用独立入口。

下面是当前 schema_version: 1 可识别的完整示例。二进制和 CPU 布局需与运行机器匹配；配置不会自动编译或部署。

```yaml
schema_version: 1
name: ipc-blocking-matrix
host:
  server_cpus: [16, 18, 20, 22]
  client_cpus: [24, 26, 28, 30]
  monitor_cpu: 15
experiments:
  - id: blocking
    runner: ipc-blocking
    binary_dir: build-concurrent
    parameters:
      engines: [boost-block, iox-block]
      profile: full
      payloads: [64, 4096]
      concurrencies: [1, 32, 128]
      workers: 1
      seconds: 10
      repeats: 3
```

展开为 2 个实现 × 2 个 payload × 3 个并发 × 3 轮，即 **36 个 case**。

将上面的示例保存为 experiments/ipc-blocking-matrix.yaml 后执行：

```bash
python3 bench.py plan experiments/ipc-blocking-matrix.yaml
python3 bench.py run experiments/ipc-blocking-matrix.yaml
```

**后续统一三个描述，但不混成一个执行脚本：**

| 描述 | 回答的问题 | 主要内容 |
|---|---|---|
| ExperimentSpec | 跑什么？ | runner、产物、profile、矩阵、资源、轮次 |
| TestSuiteSpec | 怎样检查正确？ | 用例入口、依赖、超时、预期退出和所需层级 |
| AcceptanceSpec | 结果能否接受？ | 完整性、校准、配对顺序、漂移、性能阈值 |

suite 和 acceptance 的版本及内容摘要应写入执行计划。新字段需升级 schema，旧 v1 保持兼容；上述三个名称是目标设计，当前配置尚未实现完整关联。


**排行榜：同参数比较实现，同实现追踪版本。**

排行榜作为目标能力加入统一报告：相同验证套件与参数集可接收多组输入、多个实现及其不同版本。先按可比 case 排名，再汇总整个输入集；保留历史运行，不用最新一次覆盖旧结果。当前入口尚未实现以下排行榜配置与聚合接口。

| 规则 | 约定 |
|---|---|
| 比较分组 | comparison_key = 输入内容摘要 + 规范化公共参数 + workload/测量/验证契约版本 + 环境指纹。包含 payload、并发、CPU/NUMA 配额、到达模型、预热与计时窗口；实现与候选版本不进入分组键。 |
| 输入与候选 | input_id + input_sha256 标识数据或生成器版本、种子；implementation_id + variant + revision 标识候选。公共参数完全一致；库专有参数显式记录，等待策略可作为候选差异，线程和 CPU 预算必须受同一约束。 |
| 跨输入汇总 | 不同输入分别成榜；同一预声明输入集与参数矩阵才可汇总。显示有效/计划 case 数、胜/平/负与相对基线倍率；可选固定权重的倍率几何均值，公开权重、方向和公式，不混合不同量纲。缺测候选只展示，不进入完整总榜。 |
| 排名与优劣 | 默认给出 P99、P999、吞吐、CPU core-equivalents、CPU 时间/成功请求、内存各分榜及 Pareto 前沿。可另设 P99 ≤ 20µs 的低 CPU 榜；先满足门槛再按 CPU 排序，不给所有场景强造唯一冠军。 |
| 可重复比较 | 预声明轮次、配对/随机顺序和基线；展示各轮值、轮次中位数、离散度与样本数。P99/P999 逐轮计算，分位数不拼接；尾部样本不足时标记证据不足。接近或波动重叠的结果标为接近/不确定，不宣称显著领先。 |
| 资格与失败 | 正确性、完整性及测量验收通过才参与排名。错误、超时、缺指标、跳过及不支持都保留原因；缺 CPU 不当成零。同预算下的 busy-poll、阻塞和退让实现可比较成本，预算或计时口径改变则分榜。 |
| 时间与版本 | 每次保存 run_id、batch_id、UTC 开始/结束时间、单调时钟耗时、源码 SHA/分支/dirty 与补丁哈希、库/依赖 SHA、编译器/flags、二进制 SHA256、配置与输入摘要、suite/acceptance/统计器版本、主机 CPU/内核/拓扑/资源布局。时间与提交同时展示，不用分支名代替版本。 |
| 历史与页面 | 支持按输入、payload、并发（含 32）、预算、日期、实现/版本筛选；每行显示排名、指标与波动、资格、版本、运行时间并链接原始证据。固定批次快照可复现，历史曲线按环境分组；不同日期比较须有基线复测与漂移检查。 |

| 模块边界 | 目标接口 | 职责 |
|---|---|---|
| CaseResult → compare | build_cohorts(results, policy) → cohorts / exclusions | 规范化公共参数、核验身份和资格，返回不可比原因。 |
| cohorts → leaderboard | rank(cohort, policy) → rows / ties / coverage | 按指标和门槛排序；缺测不补零，聚合只用约定完整矩阵。 |
| leaderboard → report | render(snapshot) → HTML / JSON | 不可变快照记录 policy 版本、结果 ID 和生成时间；同一数据生成表格、对比曲线与历史趋势。 |

目标归属：benchlib.compare 负责分组和排名，benchlib.report 只展示，src/rpcbench/validation 负责结果契约；tests/unit 用小型固定结果验证分组、排序、并列、缺测和版本追踪，integration 验证从结果到页面的流程，不为排行榜重复运行同一性能实验。LeaderboardPolicy 引用 ExperimentSpec / TestSuiteSpec / AcceptanceSpec，声明基线、输入集、排名指标、门槛、权重及最低样本要求；新增字段升级 schema，不能直接塞进现有 v1 配置。

排行榜验收：同一批结果重复生成快照得到相同排名；不兼容环境/输入不会混榜，失败与缺测不能赢；每条排名能追溯到配置、输入、版本、时间和原始证据。用同一候选两个版本验证回归展示，再以多个实现验证同参数对照。此处定义机制，不代表已获得新的性能名次。

## 4 Test：按契约分层，避免重复

**断言留在测试代码里；清单负责选择和调度。** Python 离线 suite 由 supplemental/modules.json 登记，C++/RPC 用例由 CMake/CTest 注册。未来统一查询和结果格式，底层继续复用 unittest 与 CTest。

| 层级 | 内容 | 通过能说明什么 |
|---|---|---|
| 单元测试 | 参数、计数、到达/准入、POD、负例 | 模块契约符合预期 |
| 集成测试 | Asio、真实 RPC、SDK、资源退出 | 指定产物与环境下能正确协作 |
| 性能验收 | 校准、完整矩阵、配对与漂移检查 | 该实验条件下的性能结论 |

```text
tests/unit/<功能>/         公共规则只测一次，profile 只测差异
tests/integration/<功能>/  明确二进制和外部环境要求
tests/support/            共享夹具，不放生产 validator
```

同一 transport 的 payload、并发、等待策略适合参数化；进程启动/停止、synthetic ledger 等夹具共享。纯 drain 状态机、真实 Asio 回调释放、真实 RPC 退出覆盖不同层，不因名称相似而删除。RED/GREEN 可共用输入，预期必须分别保留。

skip、缺依赖、0 tests 和 manual-only 都不能算验收通过。生产数据校验在 Python 优化模式下仍必须生效。

```bash
python3 tools/check_modules.py test \
  --module native-rpc --out results/native-contracts-new
ctest --test-dir build-native --output-on-failure
```

## 5 迁移顺序与完成条件

| 阶段 | 主要工作 | 完成条件 |
|---|---|---|
| A 基础模块 | 拆分 lab，迁移原生适配器和公共校验 | 单测/真实 smoke 通过，固定输入输出一致；第一批已完成 |
| B 共享数据与构建 | 抽取 SourceBundle、POD 解码、cohort 校验 | 黄金 fixture 等价；原始/补丁后身份可追踪 |
| C SDK / IPC / 执行策略 | 分离 workload、admission、wait 与 transport | 每个 profile 保持原契约；生命周期与负例通过 |
| D 配置与交付 | 关联实验、测试套件和验收策略，统一报告 | plan 可审阅，失败可追溯，同口径结果可对比 |

每次迁移一个模块，先建立等价性测试，再替换消费者，最后保留薄兼容入口。CMake 与 Bazel 同步更新，但分别记录实际构建结果。旧脚本只转发，不复制实现；旧实验不默认改用新策略。

回退以模块提交为单位；不覆盖冻结二进制、原始结果或共享依赖。失败窗口留档，不能通过补跑替换原预声明矩阵。配置计划只接受受支持的组合，不静默忽略无效参数。

### 最终合入门槛：rebase 后构建、运行通过

重构分支最终必须 rebase 到 RPCBenchmark 最新的 origin/master，解决冲突后，在最终提交上重新验证；rebase 前的通过记录不能替代最终验收。

1. 先保存现有工作为可审阅提交，再 fetch 并 rebase；最终提交必须包含验收时的最新 master，记录两者的 SHA。
2. 在 tiantiyun 的独立干净构建目录，按文档准备固定依赖；CMake 与 Bazel 对本次重构涉及、声明支持的目标均须实际构建和测试通过，不能复用旧二进制代替。
3. 运行离线契约、组件和生命周期测试，以及 bRPC/coro、pipeline/caller IO 和 IPC 的实际 benchmark 冒烟；IPC 至少包含并发 32。核对成功、错误、样本守恒、退出清理及报告生成。
4. 保存最终提交、依赖和二进制身份、编译参数、执行命令、退出码与原始结果。缺依赖、跳过、只通过配置检查，均不计为构建运行通过。
5. 若验收期间 master 前进，或冲突处理后又修改代码，需更新基线并重跑受影响的验证；全部通过后才可合入 master。

现有结果仍是阶段验证；最终 rebase 后的构建与运行验收尚未完成。功能门槛通过也不自动代表性能提升。

## 6 验证与交付边界

第一批重构已有以下验证：**336 项离线测试通过；tiantiyun 上 11 项 CTest 通过；bRPC 独立构建与 Echo smoke 通过。** 固定输入在拆分前、新模块构建、兼容入口三种实现下的 JSON 输出完全一致。

这些是功能验证，不是新的性能排名。Bazel 配置已更新但未实际构建；SDK、BPF、性能矩阵、Sanitizer/Memcheck 未在本轮重新验收。新源码不继承历史二进制的运行资格。

统一 CaseResult 至少保留 profile/源码/产物身份、并发与 worker、payload、等待策略、成功/错误/样本数、P99/P999、CPU 窗口及原始证据引用。各轮分位数不能直接池化，缺失 CPU 不填零，不同负载或采样口径不能放进同一排名。

最终应独立呈现 **测试通过、数据有效、观察器已校准、性能达标** 四种状态。交付包含解析后的配置、执行计划、版本/哈希、逐 case 日志、验证结果和网页；验收策略未完成时明确标为未验证。

关联阅读：[原生 RPC 对照实验](https://yche.me/perf/rpc-framework-lab-20261107/index.html)、[IPC/RPC 对比](https://yche.me/perf/ipc-rpc-comparison-20261111/index.html)、[阻塞与退让实验](https://yche.me/perf/ipc-rpc-blocking-20261111/index.html)。本文为 benchmark 工程组织方案，不对 DataSystem 产品性能作新的结论。
