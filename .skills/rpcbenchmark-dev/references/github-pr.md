# RPCBenchmark GitHub PR

目标仓库为 `CheYulin/RPCBenchmark`，默认 base 为 `master`。PR 的 head 使用 `codex/` 前缀开发分支或用户指定的分支。同仓分支使用分支名，fork 使用 `owner:branch`。提交、推送、创建 PR、请求评审和合并分别按用户授权执行。

## 提交前

1. 每个 PR 关联至少一个本仓 GitHub Issue，类型为 RFC 提案或 Bugfix 报告。检查 Issue 真实存在，且目标与本次 diff 一致。优先复用已有 Issue。范围尚无对应 Issue 时，按 [RFC 与缺陷 Issue 模板](github-issues.md) 起草，在已获授权的前提下创建。已有相关 RFC 文档时，在 Issue 中附链接。
2. 检查工作区、当前分支和远端地址，保留未提交的用户改动。确认 PR 目标后更新 base，按 [仓库约定](../../../agent.md) 对齐并审阅最终 diff。默认目标可用下列检查。

   ```bash
   git status --short --branch
   git remote -v
   git fetch origin master
   git rev-list --left-right --count origin/master...HEAD
   git log --oneline origin/master..HEAD
   git diff --stat origin/master...HEAD
   git diff --check origin/master...HEAD
   ```

3. 在最终 head 执行受影响的构建、UT/ST 和真实运行。性能改动记录同口径基线与分支的输入和资源，区分开发环境检查、tiantiyun 实测和 GitHub CI。发布已确认的报告时按 [网页发布流程](../SKILL.md#网页发布) 验证公开地址。
4. 中文标题可加 `type(scope):` 前缀，例如 `ci: 接入 Core 验收`。按 [PR 模板](../../../.github/pull_request_template.md) 用 `/kind <类型>` 记录分类，写清问题、方案、构建/运行/测试计划、实测结果和待处理项。自检按改动范围保留构建、正确性、性能、部署和兼容性等相关项，按证据勾选。默认分支上的完整交付用 `Closes #编号` 或 `Fixes #编号`，分阶段实现或非默认目标分支用 `Refs #编号` 保留交叉引用。结果用具体样本或用例计数，列出未执行项和原因。性能条件较多时表格只呈现直接支撑结论的组合，链接完整公开证据。基线 SHA、验证 head SHA 和 `run_id` 可用于定位回执。
5. 从提交说明、正文和附件中移除令牌、内网地址、用户数据和本地绝对路径。保留仓库相对路径、环境别名及必要哈希。

## 创建与核对

1. 用户要求开 PR 时，推送包含已验证提交的开发分支。`push_remote` 为目标远端，`source_branch` 为源分支名。用普通推送，确认返回的远端 SHA 与本地 head 一致。

   ```bash
   git push "$push_remote" "HEAD:refs/heads/$source_branch"
   git ls-remote --exit-code --heads "$push_remote" "refs/heads/$source_branch"
   git rev-parse HEAD
   ```

2. 按 base、源分支和源仓查询现有 open PR，已有则继续使用。新建优先使用已认证的 GitHub 连接器，显式传入 `repository_full_name`、`base`、`head`、`title` 和 `body`。按用户请求选择草稿。如果创建响应中断，先按相同条件查找，再决定是否重试。
3. 使用已登录的 GitHub CLI 时，将审阅后的正文写入临时文件，用 `--body-file` 提交。

   ```bash
   gh pr create --repo CheYulin/RPCBenchmark --base "$base_branch" --head "$pr_head" \
     --title "$pr_title" --body-file "$pr_body_file"
   ```

4. 通过 GitHub 连接器或 CLI 核对 URL、base、head SHA、合并冲突和检查状态。打开正文中的 Issue 引用检查编号和目标，使用关闭关键词时还需核对 GitHub 识别的关闭关系。检查运行中或状态未知时如实记录。回报 PR、Issue 链接和验证证据。

   ```bash
   gh pr view "$pr_url" --json url,baseRefName,headRefName,headRefOid,mergeable,statusCheckRollup,closingIssuesReferences
   ```

提交前复核及结果记录参考 DataSystem，提交和关联操作使用 GitHub。[DataSystem 创建 PR 技能](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.skills/ds-create-pr/SKILL.md) · [DataSystem 中文 PR 模板](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.gitee/PULL_REQUEST_TEMPLATE/PULL_REQUEST_TEMPLATE.zh-cn.md)

GitHub 的提交和核对参数见官方文档。[GitHub 创建 PR](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/creating-a-pull-request) · [GitHub 关联 Issue](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue) · [GitHub CLI 创建](https://cli.github.com/manual/gh_pr_create) · [GitHub CLI 检查](https://cli.github.com/manual/gh_pr_checks)
