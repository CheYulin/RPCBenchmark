---
name: rpcbenchmark-dev
description: 用于 RPCBenchmark 的开发、代码风格检查、RFC 设计、Linux 实验验证、yche.me 报告和 GitHub PR。先定位源码与实验契约，再按改动范围留存可追溯证据。
---

# RPCBenchmark 开发

## 定位与修改

1. 检查工作区和当前提交。按 [Repo Index](../../.repo_context/index.md) 读取相关入口，核对 [开发约定](../../agent.md)。
2. 找到受影响的 C++ 或 Python 模块、调用方和 UT/ST。复用现有 runner、校验和测试夹具。涉及热路径时写清改变的是拷贝、编解码、I/O、调度还是等待策略，以及保持可比的输入与资源。涉及复现闭包时核对材料和哈希。
3. 完成后审阅本次 diff，核对受影响的调用与重放入口。按实际结果记录已执行的命令、版本和验证范围。

## 代码风格

修改或检视代码时读 [代码规范](../../docs/CODE_STYLE.md)，使用仓库的 [`.clang-format`](../../.clang-format)。用 `bash tools/check_cpp_format.sh` 检查整个仓库内由 Git 跟踪的 C/C++ 和 BPF 普通文件，GitHub CI 按同一退出码判定。沿用模块命名和现有 ABI、CLI、配置字段。批量格式化独立提交，复验受影响的构建和测试，核对历史实验归档的字节身份。

## 构建与实验验证

- 本地编辑和执行离线检查。Linux 构建、原生 UT/ST、SDK/BPF 专项及 benchmark 在 `tiantiyun-80c128g` 跑。以待验证提交创建独立 checkout 和输出目录，按 [环境预设](../../experiments/environments/tiantiyun.json) 绑定已有依赖。需要传输本地未公开提交时可用 Git bundle。在 SSH 断开后先依据远端目录和进程状态找回本次运行，再决定是否重试。
- 根据改动选验证层级。目录与归档变更检查链接、离线契约及冻结身份。可独立运行 `python3 -B tools/check_modules.py check --require-workspace` 和 `PYTHONPATH=python python3 -B -m rpcbench.build.check_reproduction`。
- 核心逻辑用相应 UT/ST。构建、验收编排或真实运行链路改变时用 `./verify.sh --profile smoke --preset tiantiyun`，正式 RPC/IPC 矩阵用 `./verify.sh --preset tiantiyun`。Bazel 或专项依赖按 [构建说明](../../docs/BUILDING.md) 和 [复现指南](../../docs/reproduction/README.md) 验证。
- 性能对照先用 `bench.py plan` 核对 YAML/JSON 输入、并发和 CPU 布局。隔离计时窗口，按相同资源与统计口径比较 P99/P999、吞吐及 CPU/内存。证据保留源码与产物身份、命令/退出码、UTC 时间、`run_id` 和原始结果。按 [Benchmark 工具约定](../../docs/benchmark/README.md) 生成报告及排行榜。

## 网页发布

用户要求发布时，从本仓根目录定位 `../yuanrong-datasystem-agent-workbench/.skills/wb-html-publish/SKILL.md`，读取发布流程及紧凑导航参考。站点源码在 `xqyun-32c32g:/var/www/html`。开始前读服务器上的 `CLAUDE.md` 和 `assets/template.html`，沿用 yche.me 现有布局。

发布已确认的结论、图表和可公开引用的证据。设计方案按用户约定控制在六个正文主章节以内。按站点规则注册入口与索引，保留既有页面和站点改动，通过线上地址检查桌面和移动导航、关键交互与证据链接。回报 URL 和对应证据。

## RFC、Issue 与 GitHub PR

- 编写或修改设计时使用 [RFC 模板](references/rfc-template.md)，将文档放在 `docs/rfc/`。RFC Issue 概括需求范围与可验证的目标，已有设计文档时互相链接。缺陷修复可以直接用 Bugfix Issue 记录最小复现和验收条件。
- 准备、创建或复核 PR 时使用 [PR 模板](../../.github/pull_request_template.md) 和 [GitHub PR 流程](references/github-pr.md)。每个 PR 关联本仓 RFC 或 Bugfix Issue，默认 base 为 `master`。按实际交付范围选择关闭关键词或交叉引用。
- PR 验证的格式检查在 GitHub Actions 运行。需要 tiantiyun Core 验收时，按 [后端验收手册](../../docs/ci/xqyun-relay.md) 使用当前完整 SHA 触发并核对回执。
- 创建 Issue、提交、推送、创建 PR 和合并分别按当前授权执行。
