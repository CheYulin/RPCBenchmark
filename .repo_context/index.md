# RPCBenchmark Repo Index

按任务查找入口，再以实际源码、实验配置和运行回执核对。仓库级约定见 [agent.md](../agent.md)。

| 任务 | 首读 | 需要核对的入口 |
|---|---|---|
| 定位模块、修改源码或测试 | [开发视图](../docs/DEVELOPMENT.md) | [C/C++ 与 BPF](../src/) · [Python](../python/rpcbench/) · [UT/ST](../tests/) · [模块与套件清单](../experiments/modules.json) |
| 命名、格式化和代码检视 | [代码规范](../docs/CODE_STYLE.md) | [DataSystem 格式配置](../.clang-format) · [开发约定](../agent.md) |
| 构建和验证 | [构建说明](../docs/BUILDING.md) | [build.sh](../build.sh) · [verify.sh](../verify.sh) · [CMake](../cmake/) · [Bazel](../BUILD.bazel) · [tiantiyun 预设](../experiments/environments/tiantiyun.json) |
| 配置实验、对比性能或生成排行榜 | [Benchmark 工具](../docs/benchmark/README.md) | [bench.py](../bench.py) · [YAML/JSON 配置](../experiments/) · [统计与报告](../python/rpcbench/benchmark/) |
| 编写 RFC 或 GitHub Issue | [RFC 与缺陷 Issue 模板](../.skills/rpcbenchmark-dev/references/github-issues.md) | [RFC 文档模板](../.skills/rpcbenchmark-dev/references/rfc-template.md) · [已有 RFC](../docs/rfc/) |
| 重放 SDK、观测与专项实验 | [实验复现指南](../docs/reproduction/README.md) | [实验入口](../experiments/) · [历史结果](../docs/benchmark/evidence/) |
| 发布已确认的设计或实验结果 | [网页发布流程](../.skills/rpcbenchmark-dev/SKILL.md#网页发布) | [已有设计页](https://yche.me/design/rpcbenchmark-reproducible-layout-20261125.html) · [既有性能报告](https://yche.me/perf/rpcbenchmark-refactor-20261125.html) |
| 准备 GitHub PR | [GitHub PR 流程](../.skills/rpcbenchmark-dev/references/github-pr.md) | [PR 模板](../.github/pull_request_template.md) · [GitHub 仓库](https://github.com/CheYulin/RPCBenchmark) |
| 审查 PR 和发布行内评论 | [PR 审查技能](../.skills/rpcbenchmark-pr-review/SKILL.md) | [GitHub 行内评论](../.skills/rpcbenchmark-pr-review/references/github-review.md) |
| 触发和追踪 PR 后端验收 | [xqyun 中继手册](../docs/ci/xqyun-relay.md) | [GitHub 格式检查](../.github/workflows/quality.yml) · [tiantiyun 预设](../experiments/environments/tiantiyun.json) |

入口或目录变化时同步更新对应行。每个模块的职责与复现细节维护在所链接的开发文档和实验指南里。
