# RPCBenchmark 开发约定

目标：以可复现的实验解释 RPC / IPC 实现差异，兼顾性能与模块化；不以单次最快值代替结论。入口见 [README](README.md)，模块与目标设计见 [开发视图](docs/DEVELOPMENT.md)、[重构方案](docs/REFACTORING.md)。设计中的能力不得标为已实现。

## 环境与入口

- 本地用于编辑、配置检查和离线测试；Linux 构建、真实进程及性能验证使用 `tiantiyun-80c128g`，采用独立构建/结果目录，依赖与工具链按 README 锁定。
- 根目录 `build.sh` 构建，`verify.sh` 驱动 UT、ST、benchmark。实验使用 `bench.py plan` 审阅，再 `bench.py run` 执行。专用实验由锁定清单选择。
- 构建与验收沿用 DataSystem 的 `-B`、`-j`、`-r/-d`、`-u` 习惯，编译任务数、CTest 任务数和 benchmark 并发独立指定。[构建说明](docs/BUILDING.md)
- 报告发布到 `xqyun-32c32g:/var/www/html` → `yche.me`，沿用已有页面及 workbench 的 `wb-html-publish` skill；站点不执行压测。

## 代码与模块

- `src/` 与 `tests/` 的 C/C++（含 BPF C）使用 DataSystem 的 `.clang-format`。格式检查、命名和检视约定见 [代码规范](docs/CODE_STYLE.md)。
- `src/` 只放 C/C++、BPF C 与 Proto，按功能划分。Python 实现统一放入 `python/rpcbench/`，公共校验由生产模块提供，生产代码独立于 `tests/`。
- `tests/unit` 测契约，`tests/integration` 测真实协作，`tests/support` 共享夹具；参数化输入，不复制测试或同时注册新旧兼容入口。
- 冻结输入、补丁、专用脚本和原始证据按闭包归入 `repro/`；复现指南按实验领域放在 [docs/reproduction](docs/reproduction/README.md)。迁移保持锁定字节和旧实验参数，CMake/Bazel 对支持目标同步维护。
- Shell 的共享环境和只读路径使用 `UPPER_SNAKE_CASE`，Shell、Python 的局部变量使用描述性的 `snake_case`，例如 `build_dir`、`test_jobs`。CMake 缓存和环境变量保持原接口拼写。
- 热路径关注分配、拷贝、锁、系统调用、线程切换和缓存竞争；避免逐请求日志。优化不得破坏数据校验、所有权、超时、排空和退出语义；新增等待策略可配置，保留基线实现。

## 性能对比逻辑

- 先写清假设和改动变量：编解码/协议、拷贝、TCP/共享内存、连接与在途请求、IO/handler 调度、轮询/阻塞/退让。多项变化须拆对照，不能将 Echo 总时延直接归因于某一阶段。
- 公共输入、payload、并发、CPU/NUMA 预算、负载模型、预热/测量窗口与校验口径一致；库专有参数单独记录。同名 `workers` 不保证同样线程数或资源成本。
- 并发矩阵包含 `1/32/128`（不支持须说明）；报告吞吐、P99/P999、样本/错误数、CPU 与内存开销。标清 RTT/单向、闭环/开环、排空、拷贝与统计边界，禁止直接混榜。
- 预声明重复轮次及配对/交替顺序，报告波动；分位数不直接池化，尾部样本不足明确标记。正确性与测量验收通过后才排名；缺测不补零，不挑最好一轮，不用补跑覆盖失败。
- 不同输入分别比较，同参数集完整矩阵再汇总；同时呈现不同实现与同一实现的版本变化。优劣按时延、吞吐和资源约束解释，例如 P99 ≤ 20µs 下的 CPU 成本，不强造唯一冠军。

## 流程与证据

- 每次保存 `run_id`、UTC 起止时间/耗时、源码 SHA/dirty 补丁摘要、依赖版本、编译参数、二进制哈希、输入/配置/验证策略摘要、主机布局、命令/退出码、原始日志及结果；页面结论链接对应证据。
- 修改前检查工作区，保留他人改动与历史产物；按改动运行相关契约测试、真实 smoke 和必要性能对照。分别记录测试通过、数据有效、性能达标；skip、缺依赖、0 tests、旧产物均不算通过。
- 最终分支 rebase 到最新 `origin/master` 后，在最终提交上重新完成受影响的 CMake/Bazel 构建、测试及真实运行，记录 master/最终 SHA；此前结果不能替代最终验收。
