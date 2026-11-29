---
name: rpcbenchmark-dev
description: 用于 RPCBenchmark 的开发、代码风格检查、RFC 设计、GitHub Issue、Linux 实验验证、yche.me 报告和 GitHub PR。先定位源码与实验契约，再按改动范围留存可追溯证据。
---

# RPCBenchmark 开发

## 定位与修改

1. 检查工作区和当前提交。按 [Repo Index](../../.repo_context/index.md) 读取相关入口，核对 [开发约定](../../agent.md)。
2. 找到受影响的 C++ 或 Python 模块、调用方和 UT/ST。复用现有 runner、校验和测试夹具。涉及热路径时写清改变的是拷贝、编解码、I/O、调度还是等待策略，以及保持可比的输入与资源。涉及复现闭包时核对材料和哈希。
3. 完成后审阅本次 diff，核对受影响的调用与重放入口。按实际结果记录已执行的命令、版本和验证范围。

## 代码风格

修改或检视代码时读 [代码规范](../../docs/CODE_STYLE.md)，使用仓库的 [`.clang-format`](../../.clang-format)。用 `bash tools/check_cpp_format.sh` 检查整个仓库内由 Git 跟踪的 C/C++ 和 BPF 普通文件，GitHub CI 按同一退出码判定。沿用模块命名和现有 ABI、CLI、配置字段。批量格式化独立提交，复验受影响的构建和测试，通过历史报告的 Git 提交定位旧版源码。

## 构建与实验验证

- 本地编辑和执行离线检查。Linux 构建、原生 UT/ST、SDK/BPF 专项及 benchmark 在 `tiantiyun-80c128g` 跑。以待验证提交创建独立 checkout 和输出目录，按 [环境预设](../../experiments/environments/tiantiyun.json) 绑定已有依赖。需要传输本地未公开提交时可用 Git bundle。在 SSH 断开后先依据远端目录和进程状态找回本次运行，再决定是否重试。
- 目录迁移后执行 `python3 -B tools/check_modules.py check --require-workspace`、离线契约和受影响的专项入口。通过 Git 版本重放历史实验。
- 核心逻辑用相应 UT/ST。构建、验收编排或真实运行链路改变时用 `./verify.sh --profile smoke --preset tiantiyun`，正式 RPC/IPC 矩阵用 `./verify.sh --preset tiantiyun`。Bazel 或专项依赖按 [构建说明](../../docs/BUILDING.md) 和 [复现指南](../../docs/reproduction/README.md) 验证。
- 性能对照先用 `bench.py plan` 核对 YAML/JSON 输入、并发和 CPU 布局。隔离计时窗口，按相同资源与统计口径比较 P99/P999、吞吐及 CPU/内存。证据保留源码与产物身份、命令/退出码、UTC 时间、`run_id` 和原始结果。按 [Benchmark 工具约定](../../docs/benchmark/README.md) 生成报告及排行榜。

## 网页发布

用户要求发布时，从本仓根目录定位 `../yuanrong-datasystem-agent-workbench/.skills/wb-html-publish/SKILL.md`，读取发布流程及紧凑导航参考。站点源码在 `xqyun-32c32g:/var/www/html`。开始前读服务器上的 `CLAUDE.md` 和 `assets/template.html`，沿用 yche.me 现有布局。

发布已确认的结论、图表和可公开引用的证据。设计方案按用户约定控制在六个正文主章节以内。按站点规则注册入口与索引，保留既有页面和站点改动，通过线上地址检查桌面和移动导航、关键交互与证据链接。回报 URL 和对应证据。

## RFC、Issue 与 GitHub PR

- 起草或更新 GitHub Issue 时，按 [网页表单与 Markdown 正文指南](references/github-issues.md) 使用 RFC 或缺陷格式，优先复用范围匹配的 Issue。
- 编写设计时使用 [RFC 文档模板](references/rfc-template.md)，文档放在 `docs/rfc/`。Issue 与设计文档互相链接。
- 准备、创建或复核 PR 时使用 [PR 模板](../../.github/pull_request_template.md) 和 [GitHub PR 流程](references/github-pr.md)。每个 PR 关联本仓 RFC 或 Bugfix Issue，默认 base 为 `master`。按实际交付范围选择关闭关键词或交叉引用。
- 审查改动、敏感信息或发布行内评论时，使用 [PR 审查技能](../rpcbenchmark-pr-review/SKILL.md)。
- 创建 Issue、提交、推送、创建 PR 和合并分别按当前授权执行。

## 触发 PR CI

PR 创建、重新打开或推送新提交时，GitHub Actions 自动运行 `PR quality / C/C++ format`。

触发 tiantiyun Core 时，确认 PR 来自本仓、已开放、非草稿且目标为 `master`。由仓库所有者在 PR 的 **Conversation** 新发一条顶层评论，正文仅一行 `/tiantiyun core <当前 PR head 的完整 40 位小写 SHA>`。推送或 rebase 改变 head 后，按新 SHA 另发评论；中继会跳过编辑过的评论。

已用所有者账号登录 GitHub CLI 时，将 `pr_url` 设为目标 PR 地址，执行以下命令。

```bash
head_sha=$(gh pr view "$pr_url" --json headRefOid --jq '.headRefOid') &&
  gh pr comment "$pr_url" --body "/tiantiyun core $head_sha"
```

保存评论链接。`xqyun-32c32g` 轮询批准并派发至 `tiantiyun-80c128g`。在受测提交上核对 `tiantiyun/core` 的状态和详情链接是否指向本次评论；在 Actions 的 `tiantiyun Core results` 中看 **Build** 和 **Verify**。Core 覆盖构建、离线测试和核心 CTest，完整 smoke 使用上文的 `verify.sh` 入口。等待超时或状态缺失时，按评论 ID 核对中继和接收端回执。[后端验收手册](../../docs/ci/xqyun-relay.md)
