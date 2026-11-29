# RFC 0002 GitHub PR 的 tiantiyun Core 验收

Core 试运行 · 2026-11-29 · [RFC Issue #3](https://github.com/CheYulin/RPCBenchmark/issues/3)

## 1. 触发与执行

公开 PR 的 C/C++ 格式检查由 [GitHub Actions](../../.github/workflows/quality.yml) 执行。后端验收由同仓非草稿 PR 上的仓库所有者评论触发。批准命令为 `/tiantiyun core <完整 head SHA>`，目标分支固定为 `master`。具体安装与运行见 [xqyun 中继手册](../ci/xqyun-relay.md)。

```mermaid
flowchart LR
    PR[GitHub PR] --> Format[GitHub Actions 格式检查]
    PR --> Approval[所有者批准当前 head SHA]
    Approval -->|公开 API| Watch[xqyun systemd 定时轮询]
    Watch -->|锁定 SHA 的 Git bundle · SSH| Core[tiantiyun Core 验收]
    Core -->|按评论 ID 查阅| Receipt[回执与证据]
```

## 2. 执行边界

- xqyun 使用公开只读 GitHub API，核验评论原文、作者、PR 和 head SHA。中继只拉取指定 PR head，打包前后核对批准内容，推送新提交后需重新批准。
- 两台主机分别使用非 root 专用账号。SSH 接收端由管理员安装，通过固定命令接收唯一 ref 为 `refs/heads/ci-approved` 的 bundle，检查请求 ID、字节数、摘要和 SHA。独立临时 checkout 执行 `./verify.sh --profile core --preset tiantiyun`，全局互斥串行执行。
- xqyun 记录每条已处理评论。tiantiyun 用评论 ID 关联运行、日志和回执。已完成的相同请求可查阅原回执，网络断开时先核对接收端，再决定是否以新评论重跑。

## 3. 试运行证据

PR #1 的 `c4d45812762cf3f1a16368c639032d4330783953` 在 tiantiyun Core 验收中通过 373 项离线测试及 3 项 CTest。评论 ID `7252686559` 与接收端作业目录和 xqyun 回执一致。随后核对 xqyun 的 timer 已启用，服务按间隔成功执行。[PR 批准评论](https://github.com/CheYulin/RPCBenchmark/pull/1#issuecomment-7252686559)

## 4. GitHub 状态回写

回执和证据可按评论 ID 查询。xqyun 从 systemd 凭据读取仅授权本仓 `Commit statuses: write` 的 PAT，按回执中的实际 SHA 回写 `tiantiyun/core`。成功和测试失败分别登记为 `success` 与 `failure`。连接错误或证据不全时，保留日志供排查。回写失败可按同一评论 ID 使用已有回执补发。[GitHub 提交状态 API](https://docs.github.com/en/rest/commits/statuses#create-a-commit-status)

确认真实成功、失败及过期 SHA 的状态行为后，再将后端结果设为合并所需检查。
