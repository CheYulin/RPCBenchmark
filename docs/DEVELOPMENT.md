# RPCBenchmark 开发视图

目录迁移、复现协议和运行结果见 [重构方案](REFACTORING.md) 与 [第二轮验收](benchmark/repro-layout-20261125/REPORT.md)。

## 源码与依赖

```text
src/
  benchmark/      C++ 参数、时间、计数、直方图
  workload/       Echo、SDK 驱动与到达计划
  execution/      owner、排空、准入和调度诊断
  transports/     bRPC、coro、IPC；各自保有协议与 I/O 模型
  runtime/        退出和进程级诊断
  reporting/      READY、测量边界、JSON
  capture/        C ABI、collector 和 SDK 绑定
  observe/bpf/    BPF C 源码
python/rpcbench/
  benchmark/      plan、execute、normalize、compare、report
  runners/       按协议和环境启动已编译进程
  validation/    结果与配置契约
  analysis/      离线解析、关联和视图
  observe/       观察器控制、生命周期和内核适配
  build/         构建入口、源码选择与 staging
experiments/     运行配置、专项实验、环境预设与套件映射
docs/benchmark/evidence/  历史实验的原始记录与汇总
docs/reproduction/  按实验领域组织的复现指南
tests/           unit、integration、support
```

C++ 热路径独立运行。Python 通过明确的 argv、进程信号、stdout/stderr 与 JSON 驱动它。跨语言的版本边界是进程输出、事件记录和 capture C ABI。通用 Python runner 不依赖测试夹具。测试可在同一包上复用校验，专用 SDK profile 保留独立的迟到、债务和排空约定。BPF 字节和事件格式同时受源码哈希、内核兼容性和采集校准约束。

## 开发入口与验证

本仓 C/C++ 与 BPF C 使用 DataSystem 的 `.clang-format`。格式化命令、范围和命名约定见 [代码规范](CODE_STYLE.md)。

构建入口 `./build.sh` 管理 CMake 配置及构建。CMake 和 Bazel 直接引用 `src/`、`tests/` 及 Python 包。验收入口 `./verify.sh` 先检查模块清单与测试注册，再执行构建、UT、ST 和正式矩阵。快速路径用 `./verify.sh --profile smoke`，核心构建与单元契约用 `--profile core`。[归档材料与复现指南](reproduction/README.md)

| 层级 | 验证内容 | 结果解释 |
|---|---|---|
| UT | 计数、POD/ABI、准入、数据完整性、参数和错误判定 | 保持模块契约和已有负例 |
| ST | 独立进程字节正确性、并发、排空、重连、资源清理和专用环境 | 验证真实模块配合与运行边界 |
| Benchmark | 固定输入、CPU 资源、窗口、三轮及结果契约 | 验证符合口径的性能比较和版本追踪 |

已有实验可按原参数由 `bench.py plan` 检查，再由 `bench.py run` 执行。复现冻结实验要先查阅清单中的依赖锁与原始证据。修改实现后重新运行受影响的验证，再更新证据中二进制与配置的身份。
