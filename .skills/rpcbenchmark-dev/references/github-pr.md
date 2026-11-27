# RPCBenchmark GitHub PR

目标仓库是 `CheYulin/RPCBenchmark`，默认 base 为 `master`。通过 GitHub 确认实际目标和当前状态。PR 的 head 来自包含变更的 topic 分支。

## 提交前

1. 查看 `git status --short --branch`，核对 `origin`。更新目标基线，审阅基线之后的提交和 diff。默认目标可用下列检查。

   ```bash
   git fetch origin master
   git rev-list --left-right --count origin/master...HEAD
   git log --oneline origin/master..HEAD
   git diff --stat origin/master...HEAD
   git diff --check origin/master...HEAD
   ```

2. 按 [仓库约定](../../../agent.md) 在需要时对齐最新 base，并复验受影响的路径。按 [PR 模板](../../../.github/pull_request_template.md) 填写实际改动和验证结果。标明被验证的 head SHA，附可公开的报告或回执。性能变更说明测量条件、基线和差异。公开描述使用仓库相对路径，保留所需的环境别名和哈希。

## 创建与核对

1. 用户要求开 PR 时，将已确认的 topic 分支推送到有权限的远端。使用普通 Git 推送，核对远端 head SHA。对同仓分支使用分支名作为 GitHub head，对 fork 使用 `owner:branch`。
2. 按同一 base/head 查询 open PR。已存在时继续使用该 PR。需要新建时优先用已认证的 GitHub 连接器，显式传入 `repository_full_name`、`base`、`head`、`title` 和 `body`。请求草稿时使用 `draft`。如果提交响应中断，先查同一 base/head 再重试。
3. 使用已登录的 GitHub CLI 时，可将审阅后的正文写入临时文件并显式指定比较分支。

   ```bash
   gh pr create --repo CheYulin/RPCBenchmark --base "$base_branch" --head "$pr_head" \
     --title "$pr_title" --body-file "$pr_body_file"
   ```

4. 通过 GitHub 连接器或已登录的 CLI 核对实际 PR。分别报告 GitHub 的检查状态和 tiantiyun 回执，注明待完成或不可见的检查。合并按用户授权及仓库规则执行。

   ```bash
   gh pr view "$pr_url" --json url,baseRefName,headRefName,headRefOid,mergeable,statusCheckRollup
   ```

参见 [GitHub 创建 PR](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/creating-a-pull-request) · [GitHub CLI 创建](https://cli.github.com/manual/gh_pr_create) · [GitHub CLI 检查](https://cli.github.com/manual/gh_pr_checks)。
