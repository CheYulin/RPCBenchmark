# 配置驱动的 Benchmark 工具

入口为仓库根目录的 `bench.py`。它复用现有 runner，提供配置校验、执行计划、串行运行、证据归档和离线 HTML 对比报告。实际运行需要 Linux、预先编译的二进制、cgroup v2 和相应权限；JSON 不需要额外 Python 包。YAML 可安装 `requirements-benchmark-yaml.txt`。

共享内存小对象另有专用配置和 runner，见 [可写共享内存布局对比](shared-memory-layouts.md)。

```bash
python3 bench.py catalog
python3 bench.py plan experiments/ipc-c32.json
# 在 tiantiyun-80c128g 的源码目录执行；先根据机器修改 CPU 和二进制路径
python3 bench.py run experiments/ipc-c32.json --out results/ipc-c32-new
python3 bench.py report results/ipc-c32-new
```

`plan` 不创建输出目录、不启动进程，会列出缺失文件、完整 argv、实验轮次和最短测试阶段时间。相对二进制路径以仓库根目录为基准，可用 `--repo` 指定。`run` 拒绝覆盖已有结果，失败即停止后续实验，保留日志和部分结果。默认输出到 `results/<名称>-<时间>-<随机串>/index.html`。配置可直接从 `experiments/ipc-c32.yaml` 或对应 JSON 修改。

## 配置结构

```yaml
schema_version: 1
name: blocking-c32
host:
  server_cpus: [16, 18, 20, 22]
  client_cpus: [24, 26, 28, 30]
  monitor_cpu: 15
experiments:
  - id: blocking
    runner: ipc-blocking
    binary_dir: build-concurrent
    parameters:
      engines: [boost-block, iox-block]
      profile: full
      payloads: [64, 4096]
      concurrencies: [1, 32, 128]
      workers: 1
      seconds: 10
      repeats: 3
```

字段和选项严格校验，不接受任意 shell 命令。CPU 列表不可重叠；运行时检查允许的亲和性以及 SMT 兄弟核。monitor_cpu 用于 RPC，现有 IPC runner 不使用此字段。

| runner | 现有实现 | 可配置内容 |
|---|---|---|
| ipc-adaptive | Boost MQ / iceoryx2，两端各 1 worker | variants、profiles、payloads、concurrencies、seconds、repeats、rate |
| ipc-blocking | 两库阻塞 / 轮询 | engines、profile、workers、payloads、concurrencies、seconds、repeats、rate |
| rpc-matrix | 原生 bRPC / coro_rpc | engines、预设 cases、seconds、warmup、repeats、timeout_ms |
| native-pipeline | coro 原生 pipeline / sync caller | binary、depths、callers、concurrencies、payloads、seconds、warmup、repeats、timeout_ms |

`catalog` 给出默认配置。退让策略沿用现有 8 个预设；RPC cases 沿用 runner 预设，不支持配置中任意新增用例。pipeline 需要 opt-in 构建产物。SDK 实验通过各自的 profile、入口和校验规则运行。

## 数据与页面

每次输出包括解析后的配置、计划、manifest（主机/Git 状态/源码及二进制 SHA256）、原始日志与结果、标准化 dataset、summary，以及独立 HTML。源码或二进制在运行中变化会令整次运行失败。同一用户的本工具运行有互斥锁，但不保证整机独占。

页面支持按实验、负载、payload 选择，绘制随并发变化的 P99、P999、吞吐、CPU 和计划发送至完成时延，可切换对数轴。各轮分位数取中位数并保留范围，不把分位数池化；缺失 CPU 数据不填零。直方图版本和测量窗口不同的数据分组保存。少于 10000 样本的单轮标记尾部统计不足。

页面链接既有 [IPC/RPC 对比](https://yche.me/perf/ipc-rpc-comparison-20261111/index.html)、[阻塞/退让实验](https://yche.me/perf/ipc-rpc-blocking-20261111/index.html) 和 [RPC lab](https://yche.me/perf/rpc-framework-lab-20261107/index.html)，历史数字不自动混入本次结果。沿用现有页面的章节导航和对比展示，报告离线可打开；未加入网页服务端执行按钮。确认结果后再按 wb-html-publish 流程发布整个证据目录，工具不自动发布。

后续可以增加网页配置表单（导出同一 schema）、自定义 RPC 用例和 SDK adapter。远程队列、构建缓存、服务端任务执行与访问控制不属于本版范围。

## 排行与版本记录

原生 RPC 示例 `experiments/native-rpc-leaderboard.json` 覆盖 64 B、4 KiB 与并发 1/32/128。IPC 示例 `experiments/ipc-leaderboard.json` 共享结果契约。schema v2 可设置 `acceptance` 的最低轮次、尾延迟样本、并列范围及 P99 门槛，并在任务的 `builds` 中按二进制文件名填写 SHA256、源码版本、依赖、编译器与参数。运行时校验二进制身份。schema v1 配置仍可运行。

`leaderboard.json` 保存可比条件、候选版本、分指标排名、资格原因、范围与原始证据。用 `python3 bench.py history RUN_A RUN_B --out NEW_DIR` 生成版本历史页面。跨批次按环境/参数分组，解释性能变化时需要重新测量配对基线。当前验证与实测结果见[全仓报告](full-refactor-20261125/REPORT.md)。

## 验证

2026-11-11：7 项 Python 测试通过，涵盖配置错误、YAML/JSON 等价、参数安全传递、矩阵规模、结果完整性、CPU 缺失、分组及 HTML 转义。`experiments/runner-smoke.json` 在 tiantiyun-80c128g 完成 6 个真实 case、三个 runner，全量返回 complete。原始证据保存在该主机 `/opt/rpc-ipc-validation-20261111/results/tool-smoke-v2/`，本地副本在忽略目录 `results/tool-smoke-v2/`。

这是各 1 秒、单轮的功能验证，不能用于性能排名。native-pipeline 只验证计划生成（36 个 case），未通过本入口重跑。正式 C32 配置为 72 个 case，本次未重新跑完整性能矩阵。

分支覆盖审计见 [BRANCH_AUDIT.md](BRANCH_AUDIT.md)。
