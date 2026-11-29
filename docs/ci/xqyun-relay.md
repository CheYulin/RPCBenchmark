# xqyun 中继上线手册

公开仓 PR 的 GitHub 格式检查和 tiantiyun Core 验收分别运行。由 `xqyun-32c32g` 轮询所有者批准的 PR 评论，并通过专用 SSH 通道派发到 `tiantiyun-80c128g`。[CI 设计](../rfc/0002-github-ci-tiantiyun.md)

## 公开 PR 验收

在目标为 `master` 的同仓、开放且非草稿 PR 上，由 `CheYulin/RPCBenchmark` 的所有者发布新评论。正文只保留下面一行，并替换为当前 PR head 的完整 40 位小写 SHA。

```text
/tiantiyun core <full-lowercase-sha>
```

服务每次结束 3 分钟后再次轮询，每轮选一条符合条件的评论。候选范围为启用时间之后、最近 24 小时内的最新 100 条仓库评论。更新 head 后，重新发表当前 SHA 的批准评论。

```bash
systemctl list-timers rpcbenchmark-pr-relay.timer
sudo journalctl -u rpcbenchmark-pr-relay.service -n 60 --no-pager
comment_id=7252686559
sudo cat "/var/lib/rpcbench-dispatch/state/$comment_id.json"
```

Linux 接收端以 child subreaper 身份接管退出进程的后代。回收所有残余 worker 后才归档并释放作业锁，覆盖另起会话的测试进程。

接收端按 `verification.json` 的 schema 判定构建步骤。v1 要求模块检查、历史归档检查和构建，v2 要求模块检查和构建。升级移除历史归档检查的验证入口前，先安装支持 v2 的接收端。

xqyun 保存按评论 ID 命名的调度记录和回执。tiantiyun 在 `/home/ci/rpcbench-ingest/<comment-id>/` 保存 `receipt.json`、`verify.log` 和核对后的 `evidence.tar.gz`。失败日志超过 128 KiB 时，归档保留原大小标记和末尾诊断。源码包只用于当次传输。发送前的临时错误和回执回写遇到的临时错误会在后续轮询中重试，已取得回执时复用该回执。如果 xqyun 已有 `.sent` 标记且缺少 JSON 回执，先查 tiantiyun 同一 ID 的状态，确认结果后再用新评论发起再次验收。

新版回执分别记录 Build 与 Verify。Build 覆盖源码预检、编译和构建回执校验。构建成功后执行 Verify 的离线 UT 与 CTest。构建失败时 Verify 为 `skipped`，证据不完整时对应阶段为 `error`。旧的一阶段回执可原样查询或补报。

## 配置 tiantiyun

准备专用非 root 账号 `rpcbench-ingest`，使用可执行登录 shell、root 所有的 home `/var/empty/rpcbench-ingest` 和仅该账号可写的 `0700` 状态目录 `/home/ci/rpcbench-ingest`。确认账号可访问仓库 [tiantiyun 预设](../../experiments/environments/tiantiyun.json) 的工具链和依赖。由管理员安装接收端脚本。下方安装命令在仓库根目录执行。

```bash
sudo install -d -m 0755 /usr/local/libexec/rpcbenchmark-ci
sudo install -m 0644 python/rpcbench/ci_relay.py python/rpcbench/ci_relay_receiver.py \
  /usr/local/libexec/rpcbenchmark-ci/
```

在 root 管理的 `/var/empty/rpcbench-ingest/.ssh/authorized_keys` 安装一条专用公钥，使用以下单行格式。把公钥替换成 xqyun 的中继公钥。

```text
restrict,command="/usr/bin/python3 /usr/local/libexec/rpcbenchmark-ci/ci_relay_receiver.py --state-dir /home/ci/rpcbench-ingest --source-ref refs/heads/ci-approved" ssh-ed25519 <public-key>
```

按主机当前 SELinux 策略标记该账号的 `.ssh` 路径。验证专用身份能通过 SSH 认证，并由接收端拒绝自定义命令。[OpenSSH 授权公钥](https://man.openbsd.org/sshd.8#AUTHORIZED_KEYS_FILE_FORMAT)

## 配置 xqyun

准备专用非 root 账号 `rpcbench-dispatch`，状态写入仅该账号可访问的 `/var/lib/rpcbench-dispatch/state`。生成一对专用 SSH 密钥，将公钥交给 tiantiyun 管理员，私钥仅供该账号读取。通过管理通道核对 tiantiyun 的 host key，并按 `rpcbench-tiantiyun-ci` 别名放入专用 `known_hosts`。以下为 root 管理的 `/usr/local/libexec/rpcbenchmark-ci/ssh_config` 示例。

```sshconfig
Host rpcbench-tiantiyun-ci
    HostName <tiantiyun-address>
    User rpcbench-ingest
    IdentityFile /var/lib/rpcbench-dispatch/tiantiyun_ed25519
    HostKeyAlias rpcbench-tiantiyun-ci
    UserKnownHostsFile /usr/local/libexec/rpcbenchmark-ci/known_hosts
    StrictHostKeyChecking yes
    IdentitiesOnly yes
    ForwardAgent no
```

在仓库根目录安装三个发送端模块和 systemd 单元。升级已有部署时先更新 xqyun 读取端，再更新 tiantiyun 接收端。在管理员持有的 `/etc/rpcbenchmark-ci/relay.env` 中设置 `RPCBENCH_RELAY_SINCE`，值为允许接收评论的起始 UTC 时间，格式为 `YYYY-MM-DDTHH:MM:SSZ`。首次启用取当前时间。已有部署保留原值和状态文件。

```bash
sudo install -d -m 0755 /usr/local/libexec/rpcbenchmark-ci /etc/rpcbenchmark-ci
sudo install -m 0644 python/rpcbench/ci_relay.py python/rpcbench/ci_pr_relay.py \
  python/rpcbench/ci_pr_watch.py /usr/local/libexec/rpcbenchmark-ci/
sudo install -m 0644 docs/ci/rpcbenchmark-pr-relay.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rpcbenchmark-pr-relay.timer
```

通过 `systemctl list-timers rpcbenchmark-pr-relay.timer` 核对计划时间，再用真实 PR 的批准评论核对两端回执 SHA 和证据摘要。暂停后续轮询使用 `sudo systemctl disable --now rpcbenchmark-pr-relay.timer`。已经启动的服务可按原 ID 查结果。

## 回写 GitHub 状态

由仓库所有者仅为 `CheYulin/RPCBenchmark` 签发带 `Commit statuses: write` 的细粒度 PAT，由管理员以 `root:root`、`0600` 放到 xqyun 的 `/etc/rpcbenchmark-ci/github-status-token`。在 `/etc/systemd/system/rpcbenchmark-pr-relay.service.d/status.conf` 安装以下配置，执行 `systemctl daemon-reload`。下一轮轮询会加载凭据。[GitHub 提交状态](https://docs.github.com/en/rest/commits/statuses#create-a-commit-status) · [systemd 凭据](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#LoadCredential=ID:PATH)

```ini
[Service]
LoadCredential=github-status-token:/etc/rpcbenchmark-ci/github-status-token
Environment=RPCBENCH_STATUS_FLAGS=--status-token-file=%d/github-status-token
```

中继保存回执后，才按其中的精确 SHA 写入 `tiantiyun/core`，状态为 `success` 或 `failure`，详情指向批准评论。若日志显示已保存回执且回写失败，管理员可用同一 PR 和评论 ID 重试回写。已有回执会复用，接收端无须重跑。

[`tiantiyun Core results`](../../.github/workflows/tiantiyun-results.yml) 接收新版终态，显示 Build 和 Verify 两个 job。摘要附受测 SHA、批准评论及测试数，构建失败时 Verify 在 Actions 中跳过。状态事件从默认分支加载工作流。[GitHub status 事件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#status)

改动工作流本身的同仓 PR 可以在合入前预览。Build 最多等待 60 分钟，覆盖一个在运行的作业、定时轮询及本次执行。按当前 PR 和 head SHA 匹配回执，Verify 使用同一份结果。若预览 PR 还叠在前置分支上，管理员可在下方单次命令附 `--base-branch <实际目标分支>`，保留仓库所有者、完整 SHA 和同仓校验。日常定时轮询仍使用 `master`。

```bash
sudo systemd-run --unit=rpcbenchmark-pr-status-retry --wait --pipe --collect --uid=rpcbench-dispatch \
  --property=LoadCredential=github-status-token:/etc/rpcbenchmark-ci/github-status-token \
  /usr/bin/python3 /usr/local/libexec/rpcbenchmark-ci/ci_pr_relay.py \
  --pr-number "$pr_number" --comment-id "$comment_id" \
  --state-dir /var/lib/rpcbench-dispatch/state \
  --ssh-config /usr/local/libexec/rpcbenchmark-ci/ssh_config \
  --status-token-file=/run/credentials/rpcbenchmark-pr-status-retry.service/github-status-token
```
