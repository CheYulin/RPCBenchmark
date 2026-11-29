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

xqyun 保存按评论 ID 命名的调度记录和回执。tiantiyun 在 `/home/ci/rpcbench-ingest/<comment-id>/` 保存 `receipt.json`、`verify.log` 和通过后生成的 `evidence.tar.gz`。如果 xqyun 已有 `.sent` 标记且缺少 JSON 回执，先查 tiantiyun 同一 ID 的状态，确认结果后再用新评论发起再次验收。

## 配置 tiantiyun

准备专用非 root 账号 `rpcbench-ingest`，使用可执行登录 shell、root 所有的 home `/var/empty/rpcbench-ingest` 和仅该账号可写的 `0700` 状态目录 `/home/ci/rpcbench-ingest`。确认账号可访问仓库 [tiantiyun 预设](../../experiments/environments/tiantiyun.json) 的工具链和依赖。由管理员安装接收端脚本。下方安装命令在仓库根目录执行。

```bash
sudo install -D -m 0755 python/rpcbench/ci_relay_receiver.py \
  /usr/local/libexec/rpcbenchmark-ci/ci_relay_receiver.py
```

管理员在 `/etc/ssh/authorized_keys/rpcbench-ingest` 配置中继专用的 `restrict ssh-ed25519 …` 公钥。结合现有 sshd 配置包含规则配置该账号。

```sshdconfig
Match User rpcbench-ingest
    AuthorizedKeysFile /etc/ssh/authorized_keys/%u
    AuthenticationMethods publickey
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    DisableForwarding yes
    PermitTTY no
    ForceCommand /usr/bin/python3 /usr/local/libexec/rpcbenchmark-ci/ci_relay_receiver.py --state-dir /home/ci/rpcbench-ingest --source-ref refs/heads/ci-approved
```

保留管理连接，用 `sshd -t` 和 `sshd -T -C` 核对配置和该账号的生效规则，再由管理员 reload sshd。[OpenSSH 授权公钥](https://man.openbsd.org/sshd.8#AUTHORIZED_KEYS_FILE_FORMAT)

## 配置 xqyun

准备专用非 root 账号 `rpcbench-dispatch`，状态写入仅该账号可访问的 `/var/lib/rpcbench-dispatch/state`。生成一对专用 SSH 密钥，将公钥交给 tiantiyun 管理员，私钥仅供该账号读取。通过管理通道核对 tiantiyun 的 host key，并按 `rpcbench-tiantiyun-ci` 别名放入专用 `known_hosts`。以下为 root 管理的 `/usr/local/libexec/rpcbenchmark-ci/ssh_config` 示例。

```sshconfig
Host rpcbench-tiantiyun-ci
    HostName <tiantiyun-address>
    User rpcbench-ingest
    IdentityFile /var/lib/rpcbench-dispatch/tiantiyun_ed25519
    HostKeyAlias rpcbench-tiantiyun-ci
    UserKnownHostsFile /var/lib/rpcbench-dispatch/known_hosts
```

在仓库根目录安装三个发送端模块和 systemd 单元。在管理员持有的 `/etc/rpcbenchmark-ci/relay.env` 中设置 `RPCBENCH_RELAY_SINCE`，值为允许接收评论的起始 UTC 时间，格式为 `YYYY-MM-DDTHH:MM:SSZ`。首次启用取当前时间。已有部署保留原值和状态文件。

```bash
sudo install -d -m 0755 /usr/local/libexec/rpcbenchmark-ci /etc/rpcbenchmark-ci
sudo install -m 0644 python/rpcbench/ci_relay.py python/rpcbench/ci_pr_relay.py \
  python/rpcbench/ci_pr_watch.py /usr/local/libexec/rpcbenchmark-ci/
sudo install -m 0644 docs/ci/rpcbenchmark-pr-relay.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rpcbenchmark-pr-relay.timer
```

通过 `systemctl list-timers rpcbenchmark-pr-relay.timer` 核对计划时间，再用真实 PR 的批准评论核对两端回执 SHA 和证据摘要。暂停后续轮询使用 `sudo systemctl disable --now rpcbenchmark-pr-relay.timer`。已经启动的服务可按原 ID 查结果。
