# RPCBenchmark 第二轮重构方案

基线为 master `687a52c`。第一轮已验证功能模块、真实 SDK/Worker 和 108 个 RPC/IPC 性能窗口。[第一轮验证报告](benchmark/full-refactor-20261125/REPORT.md)

## 1. 目标与现状

第二轮交付三个可执行结果。C/C++ 与 Python 各有唯一源码根，现有实验能从干净 checkout 复现，根目录提供 `build.sh` 与一键验收入口 `verify.sh`。

在基线中，`src/rpcbench` 混放 Python 与 BPF C 源码，Python 编排又分散在 `benchlib`。直接移除 `supplemental/` 会让两个 IPC runner、native pipeline、IPC CMake、测试目录清单和 SDK 锁定源码闭包丢失。迁移完成后按新目录执行这些路径，并逐项核对历史实验的依赖、补丁和口径。

## 2. 模块与依赖

| 目录 | 持有内容 | 依赖边界 |
|---|---|---|
| `src/` | C/C++、BPF C、Proto、各模块 CMake 定义 | measurement、workload、runtime、reporting、capture、transport 分层；只在需要时链接对应库 |
| `python/rpcbench/` | 配置、编排、runner、结果契约、观察器控制、源码绑定与报告 | 包内绝对或相对导入；通过 argv、退出码、READY/GO、结构化结果和 C ABI 与原生产物交互 |
| `experiments/` | 版本化运行配置、环境参数、套件与试验清单 | 用配置引用 runner 和既有产物；历史依赖有明确版本与来源 |
| `tests/` | UT、ST、共享夹具 | 测试依赖生产模块；生产模块独立于测试 |
| `repro/` | 按实验成组的冻结输入、补丁、专用脚本和历史证据 | 专项复现显式运行，`verify.sh` 检查归档身份；锁定文件保留字节与依赖闭包 |
| `docs/reproduction/` | 按实验领域归类的运行指南、诊断说明和历史文档 | 通过链接指向源码、命令和对应证据 |

`python/rpcbench/benchmark` 接管原 `benchlib`。持续维护的 runner、校验和工具只有一个实现。冻结实验可有独立源码与入口，其用途、依赖和哈希由清单说明。文件只改路径时，仍需验证相对定位、符号链接和 staging 产物。

```mermaid
flowchart LR
    Config[实验配置与套件清单] --> Python[Python 编排与 runner]
    Python -->|argv 和进程协议| Native[C/C++ 负载与传输]
    Native -->|计数、直方图和 JSON| Verify[结果契约与验收]
    BPF[BPF C 及 ABI] -->|事件记录| Verify
    Verify --> Report[归档、报告与排行榜]
    Repro[冻结输入与补丁] -->|显式选取的闭包| Build[根目录构建入口]
    Build --> Native
```

## 3. 复现与环境

已有 YAML/JSON v1/v2 配置、命令参数、profile、模式、负例和证据身份继续有效。IPC 的阻塞、轮询、退让，原生 Echo/pipeline/caller IO，以及 SDK finite/strict/bounded/owner8/queued 分别保留自己的窗口和正确性约定。不同 CPU 窗口和负载方式分别排名。

维护一份实验迁移映射和复现入口。通用 RPC/IPC 通过 `bench.py plan/run/report/history`，专用 SDK/Worker、capture/BPF、组件及冻结实验使用各自锁定的输入，显式指定源码树、SDK/Worker、编译器和依赖。构建器验证原始源码及打补丁后的身份。历史原始结果、失败和图表各自保留。验收对照基线的用例矩阵、预期退出码、输出 schema 和哈希绑定。

```mermaid
flowchart LR
    Dev[提交与锁定依赖] --> Host[tiantiyun Linux]
    Host --> Build[build.sh]
    Build --> Verify[verify.sh]
    Verify -->|UT / ST / benchmark| Processes[独立 client、server、Worker 或 fixture]
    Processes --> Evidence[独立结果目录与哈希]
    Evidence --> Web[确认后发布到 yche.me]
```

## 4. 根目录入口

| 命令 | 约定 |
|---|---|
| `./build.sh` | 构建原生 RPC 和 IPC，启用 pipeline/caller IO；支持显式选择构建目录、并行度、编译器和依赖。根目录 CMake 负责通用目标，Bazel 复验其支持目标 |
| `./verify.sh` | 调用同一构建入口，顺序完成 UT、ST、正式 RPC/IPC benchmark，保留逐步命令、退出码、UTC、构建身份与原始结果 |
| `./verify.sh --profile smoke` | 同样运行 UT/ST，并用 64 B、C32 的真实 benchmark 快速验证执行链路 |
| `./verify.sh --profile core` | 显式选择无外部 RPC/IPC 依赖的构建和契约检查，适合开发者预检 |
| `./verify.sh --benchmark-config FILE` | 选择既有 YAML/JSON 矩阵，按选定构建路径定位通用产物，并保存解析后配置 |

在 tiantiyun 可直接执行 `./verify.sh --preset tiantiyun`。需要覆盖依赖路径和并行度时，把构建参数放在 `--` 之后。

构建使用锁定版本与可核对的依赖路径。测试产物和结果写入独立目录。Linux 实跑检查 cgroup 和 CPU 预算。缺产物、错误、超时、无用例、被跳过的必需步骤或测量数据不完整均可在回执中定位并使验收失败。

## 5. 迁移顺序

1. 先更新本文、开发视图和仓库约定，记录现有入口、测试数与实验快照。
2. 拆分语言源码根，集中 Python 包和 BPF C 源码，更新所有 import、构建和 runfiles。
3. 把通用 runner、CMake 与套件清单切换到新入口。迁移冻结复现包并核对锁定字节、相对路径和旧命令映射，移除 `supplemental/`。
4. 接通 `build.sh`、`verify.sh`、标准配置与证据，验证选择、失败传播和报告生成。
5. 在最新 master 上 rebase 后从干净 checkout 验证。依赖变更须记录来源、版本、哈希和适用的实验。

## 6. 完成条件

- Git 跟踪文件中 `src/` 没有 Python，`python/` 没有 C/C++；`supplemental/` 已移除，活跃入口、测试和构建查找不依赖旧路径。历史回执允许保留当时路径。
- 已登记实验与源码闭包有新路径和复现命令。冻结文件、补丁后的输入与旧版 manifest 对照有证据。现有配置可生成等价 case；UT/ST 实测保留负例、退出、资源清理及采集校准。
- 在 tiantiyun 使用根目录入口执行干净构建、UT、ST 和真实 benchmark。验证 CMake/Bazel 支持目标，以及 C32 快速路径和 64B/4KiB × C1/C32/C128 正式矩阵。专项 SDK/BPF/历史实验用锁定依赖独立完成验证，保留环境范围。
- 报告记录源码 SHA、工具链、依赖/产物哈希、配置与运行时间。正式比较给出 P99/P999、吞吐、CPU/内存和各轮波动，通过条件分组呈现优劣。最终回执绑定最新源码与实际运行记录。
