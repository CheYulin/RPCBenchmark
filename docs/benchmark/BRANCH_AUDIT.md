# 主干覆盖审计（2026-11-11）

在 fetch origin --prune 后检查所有本地/远端分支的祖先关系，并查看各 worktree 状态。机器可读证据：`branch-audit-20261111.json`；复查入口：`python3 tools/branch_audit.py --help`。

**远端主干覆盖全部实验分支的已提交内容；当前本地 master 不是最新主干，且 IPC 工作尚未提交。**

| 引用 | 检查到的提交 | origin/master 之外的提交 |
|---|---|---:|
| origin/master | 411bf81c77bf | 0 |
| 本地 master | 02cce72d0c6c | 0，落后主干 14 个提交 |
| codex/coro-ds-overhead-20261111 | 3ac63f022fe5 | 0 |
| codex/coro-bulk-io-20261111 | e37160a09b4e | 0 |
| codex/coro-caller-io-20261111 | 0340f0f65fb0 | 0 |

远端分支也没有主干之外的独有提交。DS 本地分支虽领先自己的远端 1 个提交，这个提交也已进入主干。四个其他 worktree 检查时均干净。

主干已有 native pipeline、SDK pacing、write-cap opt-in、caller-owned IO 和 priming 的合并提交。检查了各实验特有文件；主干中的差异主要来自后续 CMake、文档和 priming 更新。**代码被合并不等于性能方案被接受**：256 KiB write 候选在已有实验中被否决，保留的是 opt-in overlay；部分 pipeline Bazel / SDK 高速率验证仍有边界，不能宣传为全部通过或达成 P99 优化目标。

## 尚未进入主干

审计开始时当前 checkout 有 `CMakeLists.txt`、`README.md`、`src/lab.cpp`、`src/lab.h` 的已修改内容，以及未跟踪的 `supplemental/ipc/`、`tests/histogram.cpp`。这些包含之前的 IPC 对比/阻塞/退让实验和新版 `us1_then_log64_v2` 时延直方图。远端主干仍是旧直方图，不能声称主干已经包含这些工作。

本次新增的 bench.py、benchlib、配置示例、测试和工具文档也尚未提交。审计 JSON 是新增工具前后的一个时间点快照；之后工作区文件变化是正常的。

## 集成建议

先将 IPC/直方图工作整理成独立提交，再在最新主干上集成，解决 CMake/README 等交集，保留所有 opt-in 实验开关，并同步检查 CMake 与 Bazel 的测试覆盖。统一工具应在该集成版本上构建和复验后合入。不要直接 reset 或覆盖当前工作区。

本次仅 fetch 和审计，没有 checkout、merge、reset、提交或 push；工作区现有修改均保留。工具在旧 checkout 中可运行 IPC/RPC；最新主干的 pipeline adapter 需通过 --repo 指向具备对应源码和产物的 checkout。
