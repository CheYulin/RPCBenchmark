# 新增阻塞 IPC 实现

本实验使用独立的阻塞适配器。原轮询目标 `ipc-boost`、`ipc-cpp` 和 `ipc-iox` 对应 [轮询适配器](../../../src/transports/ipc/polling_main.cpp)，五库历史结果单独保留。

## 接口与构建

目标 `ipc-boost-blocking`、`ipc-iox-blocking` 由 [blocking_main.cpp](../../../src/transports/ipc/blocking_main.cpp) 构建，复用固定 Boost 1.87 和 iceoryx2 6d03340 C++ 静态依赖。

以下命令从仓库根目录执行。首次构建按 [五库矩阵](MATRIX.md#最小集成与复现) 配置依赖。

```bash
# 沿用已配置依赖的 CMake cache
cmake -S experiments/ipc -B build-concurrent
cmake --build build-concurrent --target ipc-boost-blocking ipc-iox-blocking -j4
```

CLI：`ipc-ENGINE-blocking NAME LANES server|client|cleanup [原 lab 参数]`。client 的 `--concurrency` 必须等于 LANES；payload 为 16 B 至 1 MiB。两端必须使用相同 NAME、LANES、workers 和 IPC_WAIT_MODE；当前未实现运行时配置协商。

- `IPC_WAIT_MODE=block` 默认：通知 + 阻塞；`poll` 是同一新驱动的匹配轮询对照。两者保留同一通知对象布局，poll 模式不发送、不等待通知。这不是替换旧轮询二进制。
- `IPC_PROFILE=full|idle|paced|burst`。paced 使用 `IPC_RATE`（默认合计 1000/s），按 lane 错开、固定节拍、跳过错过的槽位；仍是闭环，不积累无限请求。
- burst 每 100 ms 发 10 ms、休息 90 ms。idle 不发送请求，时延为空。
- `IPC_NOTIFY_DELAY_US` 只用于正确性故障窗口注入，正式测量为 0。

手工运行示例（两个终端；先 server，再 client）：

```bash
IPC_WAIT_MODE=block build-concurrent/ipc-boost-blocking demo_blocking 8 server --workers 4
IPC_WAIT_MODE=block IPC_PROFILE=paced IPC_RATE=1000 \
  build-concurrent/ipc-boost-blocking demo_blocking 8 client \
  --workers 4 --concurrency 8 --payload 64 --warmup 1 --seconds 10
# client 完成后正常停止 server，再清理自己的 namespace
build-concurrent/ipc-boost-blocking demo_blocking 8 cleanup
```

iceoryx2 使用相同参数，替换二进制为 `ipc-iox-blocking`；不要与另一个运行中的测试共用 namespace。

## 通知协议与线程

每个 worker 扫描自己的 lane 集合，每端至多 4 个 worker，避免每 lane 一个阻塞线程。

Boost 的 blocking 和 adaptive 适配器在结果中标记为 `boost_mq_handoff`。每个 lane 仍用两个容量为一的 MQ 传输 payload，另用一个映射的跨进程原子状态交接访问权。客户端写完请求后发布 Request，服务端写完响应后发布 Reply，客户端收完响应后恢复 Idle。双方只在取得访问权后进入 MQ。对端暂停期间，等待响应的 worker 可以继续检查单调时钟上的请求截止时间。每个 worker 每个方向使用一个命名信号量，先清理已有通知，再扫描自己的 lane，最后等待通知或截止时间。两端须使用同一协议版本。

历史报告中的 `boost_mq_notification` 使用 MQ 承载通知，worker 也会扫描尚无请求的队列。复测旧协议可检出该报告记录的提交。

**从旧版 Boost 升级。** 先停止使用该 namespace 的客户端和服务端，保留旧二进制，以原来的 `NAME` 和 `LANES` 执行 `"$old_binary" "$name" "$lanes" cleanup`。在 Linux 上核对该 namespace 在 `/dev/shm` 中的旧请求、响应和通知队列均已清除，然后替换两端二进制，用原 namespace 启动新版并执行一次 echo。新版 `cleanup` 只识别新版协议对象。

**超时的时钟边界。** 对端暂停测试在系统实时时钟正常前进时验证 `--timeout-ms`。请求计时使用单调时钟，Boost 阻塞和 hybrid 模式的信号量等待则使用 `CLOCK_REALTIME` 绝对截止时间。若实时时钟在等待期间回拨且没有通知，worker 可能推迟报告超时。要支持校时期间的超时保证，需要改用单调时钟等待并增加可控时钟测试。

iceoryx2：原 C++ request-response 数据通道不变；每 worker 每方向另有 Event service。Listener `try_wait` 清旧事件，扫描全部 lane，无进展时 `timed_wait` 等通知。数据先于通知发布；事件计数不作为消息计数。单 worker 一个 Listener，不需要额外 WaitSet。固定版本 recommended Ipc Event 为 UnixDatagramShmCountingBitSet；唤醒走 UDS、事件状态与数据走共享内存。当前每轮先清通知再扫描，未做额外通知批处理优化。

server 正常退出时主线程设置 stop，并显式唤醒全部 worker。iceoryx2 使用独立 shutdown Notifier，不与 worker 的 peer Notifier 共用一个句柄。

client 有在途请求时按最早请求超时、下一发送时刻和阶段结束等待通知；没有在途请求时只有本地定时器可能产生工作，用 steady_clock `sleep_until`。初版曾把接收超时同时用于发送节拍，iceoryx2 C1 目标 1000/s 实际约 500/s；该探索轮被排除。修正为本地单调时钟定时和固定节拍后，重新测量全部正式配置。底层超时精度不是应用发送节拍的保证。

## 验证与正式矩阵

实验机 `tiantiyun-80c128g`；两端 CPU 16/18/20/22 与 24/26/28/30；GCC 11.5 Release，原 hist v2。输出 JSON flush 前截取 CPU，析构另计。

正式配置（每配置 3 次，4 个实现/模式）共 240 轮：

- full：64 B / 4 KiB / 64 KiB / 1 MiB × C1/8/32/128，预热 1 s、测量 2 s，共 192 轮。
- idle：64 B 参数、C128，无流量，预热 1 s、观察 3 s，共 12 轮。
- paced：64 B、C1/C128、目标 1000/s，预热 1 s、观察 10 s，共 24 轮。聚合要求实际 RPS 在 950–1010 之间。
- burst：64 B、C128，预热 1 s、测量 3 s，共 12 轮。

```bash
python3 tools/run_ipc_blocking.py --ipc-bin "$PWD/build-concurrent" \
  --output results/blocking-full --profile full --concurrencies 1,8,32,128 --repeats 3 --seconds 2
python3 tools/run_ipc_blocking.py --ipc-bin "$PWD/build-concurrent" \
  --output results/blocking-idle --profile idle --payloads 64 --concurrencies 128 --repeats 3 --seconds 3
python3 tools/run_ipc_blocking.py --ipc-bin "$PWD/build-concurrent" \
  --output results/blocking-paced --profile paced --payloads 64 --concurrencies 1,128 --repeats 3 --seconds 10
python3 tools/run_ipc_blocking.py --ipc-bin "$PWD/build-concurrent" \
  --output results/blocking-burst --profile burst --payloads 64 --concurrencies 128 --repeats 3 --seconds 3
python3 experiments/ipc/aggregate_blocking.py results results/blocking-summary.json
```

独立正确性检查覆盖空闲 server SIGTERM、worker 唤醒、完整退出和同 namespace 清理重建。预热排空后 SIGSTOP server，验证 300 ms 请求超时并恢复 server 正常清理。历史通知竞态验证另用 200 µs 数据到通知延迟运行两库 C1/C128 四轮。故意延迟和故障轮不进入性能曲线。

```bash
python3 tests/integration/ipc/wait_lifecycle.py build-concurrent --strategy blocking
```

RTT 从实际发送到全量校验，不包含发送前的节拍调度延误。P999 每轮不足 10000 样本时标注尾部样本不足；三轮指标中位数不代表长期尾延迟收敛。CPU 窗口含 lead-in、排空、报告输出；内存包含适配器统计/缓冲区/通知对象，PSS 是时点而非峰值。

## 边界

这是新增、可复现的等待适配器，不是生产 RPC 完整性声明。仍为单 client/server 进程、每 lane 独立服务；未验证多进程共享服务路由、动态扩缩容、长时负载、慢消费者/满队列、持非 robust 锁时进程死亡、任意时刻崩溃恢复和混合自旋策略。Boost 的绝对等待依赖 system_clock，系统时钟跳变另待验证。iceoryx2 128 lane 的端点析构可能明显长于 worker 唤醒。

最终证据目录：实验机 `/opt/rpc-ipc-validation-20261111/blocking-v2/`。此前根目录 `blocking-idle`、`blocking-paced` 等为定时修正前探索，不进入新报告。[正式聚合、版本和功能检查](../../../docs/benchmark/evidence/ipc/blocking/)

## 已确认结果（2026-11-11）

在 tiantiyun-80c128g 完成 240 轮、327,232,621 次完整回显，0 错误。C128 空闲两端 CPU：Boost 轮询 7.943 核 → 阻塞 0.000617 核；iceoryx2 7.944 核 → 0.000964 核。64 B、C128、实际 1000 Echo/s，Boost 阻塞 0.110 核、P99/P999 129/150 µs；iceoryx2 阻塞 0.309 核、271/281 µs。为三轮指标中位数。

[已发布报告](https://yche.me/perf/ipc-rpc-blocking-20261111/index.html)包含负载/并发/payload 曲线、CPU/PSS/RSS/线程/FD/析构成本，以及可下载 PNG/SVG。旧五库报告与本页的匹配轮询对照分开。

## 可配置直接轮询 worker（新增验证）

C++ 端已有 `--workers N`，Python 驱动现也开放同名参数（默认 4，范围 1…128），并记录 configured_workers / effective_workers；实际 worker 数为 min(N, lanes)。两端必须配置相同数量。`IPC_WAIT_MODE=poll` 下 worker 直接扫描、收发与校验，不通知、不唤醒其他处理线程。

```bash
python3 tools/run_ipc_blocking.py --ipc-bin "$PWD/build-concurrent" \
  --output single-poll-v1/blocking-full --workers 1 \
  --engines boost-poll,iox-poll --concurrencies 1,8,32,128 --repeats 3 --seconds 2
```

每端 1 个 worker 是双方合计 2 个忙轮询线程，另有各 1 个控制主线程。CPU 亲和范围沿用原测试，线程可在允许的同 NUMA CPU 上调度；没有声称物理核独占。新增 120 轮使用相同二进制，旧 240 轮数据独立保留。

单线程正式结果：120 轮、73,366,899 次正确回显、0 错误。64 B、C128、1000 Echo/s，Boost P99/P999 11/17 µs、CPU 1.994 核；iceoryx2 30/38 µs、1.993 核（三轮中位数）。C128 突发场景单线程 P99 62/286 µs，比4T阻塞的53/222 µs更高，吞吐也更低；不能把低请求率结果推广到所有负载。另有 `--workers 2` 两库功能检查。网页原9图已扩展为6组系列，原始240轮summary及旧图保留。[单线程证据](../../../docs/benchmark/evidence/ipc/single-poll/)

新增空转退让试验见 [ADAPTIVE.md](ADAPTIVE.md)：可配置短休眠与timer slack，并补测包含发送迟到的尾延迟，原默认不变。
