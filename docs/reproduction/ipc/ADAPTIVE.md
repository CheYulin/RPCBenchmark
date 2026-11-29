# 新增可配置空转退让实验

[adaptive_main.cpp](../../../src/transports/ipc/adaptive_main.cpp) 构建为独立目标 `ipc-boost-adaptive` 和 `ipc-iox-adaptive`。每端一个 worker 直接收发，数据路径和校验沿用阻塞实验的驱动。仅在完整扫描无进展时考虑退让；有进展立即继续，避免每请求强制休眠。

当前 Boost 适配器的队列访问权与通知协议见[阻塞实现](BLOCKING.md#通知协议与线程)。历史结果按报告的提交重放。

在仓库根目录使用 [五库矩阵](MATRIX.md#最小集成与复现) 的 `build-concurrent` 构建目录。替换 `NAME` 为两端共用的测试名称。

```bash
# 两端均设置；--workers 数量也必须一致
IPC_WAIT_MODE=poll IPC_BACKOFF=sleep IPC_SPIN_US=20 \
 IPC_SLEEP_NS=1000 IPC_TIMER_SLACK_NS=1 \
 build-concurrent/ipc-boost-adaptive NAME 128 server --workers 1
# 客户端同环境，角色 client，另加 --concurrency 128 等实验选项。
```

- `IPC_BACKOFF=poll|yield|sleep|park|hybrid`：纯轮询、空扫描yield、空扫描后短sleep、仅client无在途时按自身发送deadline休眠、空转后事件阻塞。
- `IPC_SPIN_US`：距上次取得进展的最短空转窗口；不是每次休眠前重新空转20µs。长期空闲时可连续短sleep，工作到来后重置。
- `IPC_SLEEP_NS`：sleep策略请求的休眠时长；实际唤醒受内核调度影响。
- `IPC_TIMER_SLACK_NS=0`：保留继承值；正数通过prctl设置当前主线程并由新worker继承，日志记录实际值。没有改变全系统timer slack、调度优先级或CPU电源策略。
- 本实验使用 `IPC_WAIT_MODE=poll`；hybrid 策略自身启用通知。旧的 block 模式也仍可选择，但不作为这些非hybrid策略的测试配置。

Linux [sched_yield](https://man7.org/linux/man-pages/man2/sched_yield.2.html)不保证普通调度下让出后不立即继续运行；[timer slack](https://man7.org/linux/man-pages/man2/PR_SET_TIMERSLACK.2const.html)会影响nanosleep等定时器，收紧它不等于给唤醒时延设置硬上限。

## 测量口径

使用相同新增二进制比较poll与退让，额外记录paced计划发送→实际发送lateness及计划发送→回显完成。原有RTT从实际send前时间戳起，不把客户端睡晚的时间藏在结果外。仍是每lane最多一个在途的闭环节拍负载，不是完整开放到达排队模型；三轮分位数取中位数，不池化。

CPU窗口在JSON flush时截止；PSS为预热后时点。额外统计使用相同instrumentation，和前两批旧二进制结果分开展示。28轮初筛（7策略×2库×C1/C128），不作为三轮结论。正式paced 24轮（10s），idle/full/burst C128共36轮（2s），各1s预热，64 B、每端1worker。另测退出、同namespace复用和停止peer后的超时；不宣称生产崩溃恢复。

为减少客户端定时唤醒对发送时刻的扰动，另测 `server-spin20-sleep1`：server使用上述sleep参数，client保持`IPC_BACKOFF=poll`（其余参数一致）。这是角色配置差异，不新增转发线程；相同二进制。本轮C128低请求率额外三轮对照，不外推到其他负载。

## 已确认结果

正式66轮、30,183,109次正确回显、0错误；另28轮初筛84000次。所有paced实际约1000/s。64B、C128、Boost：纯轮询CPU1.994核，RTT P99/P999 9/12µs；双端退让1.479核、12/22µs；仅server退让1.721核、13/21µs。计划发送至完成P999三轮中位数分别16/64/26µs，范围15–17/21–71/25–125µs。P99目标可作为折中，P999基本不变未实现。

iceoryx2 C128双端退让CPU1.627核、RTT P99/P99935/42µs；未达到20µs。C1双端退让Boost/iox CPU0.915/0.931核，RTT P99 9/12µs。结果不是硬实时或电功耗结论。

[在线报告](https://yche.me/perf/ipc-rpc-blocking-20261111/index.html#adaptive) · [C1/C128 实验与初筛证据](../../../docs/benchmark/evidence/ipc/adaptive/)

## C32 补测

72轮、41,748,888次正确回显、0错误，二进制与C1/C128相同。每端1worker、32lane、64B；3策略×4负载×2库×3重复，paced10s/其他2s，预热1s。

1000/s双端退让：Boost CPU1.140核、RTT P99/P9997/14µs，计划至完成10/21µs；iceoryx2 CPU1.242核、RTT19/28µs，计划至完成22/30µs。纯轮询两端均1.994核，RTT分别5/7与17/26µs。CPU节省约43%/38%，但并不代表所有尾延迟不变。满载CPU仍约1.97–1.98核；突发iox双端退让P99 89µs，纯轮询67µs。

并发图可切换 C1/C32/C128。[C32 报告](https://yche.me/perf/ipc-rpc-blocking-20261111/index.html#adaptive-c32) · [C32 实验证据](../../../docs/benchmark/evidence/ipc/adaptive-c32/)
