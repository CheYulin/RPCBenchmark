# 本机多进程 IPC 选型与验证

调研日期：2026-11-11。目标是与本仓的 coro_rpc / bRPC Echo 对照，区分 TCP、框架调度、共享内存拷贝和借用缓冲区的不同成本。

## 当前矩阵与历史探针

新增的五库 payload / 并发扫描、iceoryx2 C++ 最小集成和运行开销见 [MATRIX.md](MATRIX.md)。新增的固定 worker 阻塞通知实现见 [BLOCKING.md](BLOCKING.md)，不替换旧轮询目标。以下 48 组是历史阻塞 C1 探针，不能与新固定 worker 轮询曲线混合。新矩阵使用更细的 `us1_then_log64_v2` 直方图，旧证据保留旧格式及原始源码 SHA。

## 历史 tiantiyun-80c128g C1 实测结果

已完成 [48 组结果](RESULTS.md)，测量阶段合计 **8,132,165 次成功回显，错误及数据不一致均为 0**。机器为双路 Xeon Gold 6138，Linux 5.14，统一 GCC 11.5；两端分别限定 CPU `16,18,20,22` / `24,26,28,30`，均属 NUMA node 0，且未互用 SMT sibling。

64 B 的三轮中位数：cpp-ipc 280,923 RPS / P50 4 µs，Boost 120,314 RPS / 9 µs，coro_rpc 35,595 RPS / 28 µs，bRPC 31,121 RPS / 32 µs。1 MiB 的中位吞吐分别为 4,490 / 2,351 / 407 / 547 RPS。这些是本适配器的完整 Echo 路径结果，不能作为库在所有负载上的排名。

cpp-ipc 在小消息闭环下每端接近占用 1 个核。其 4 KiB、64 KiB 的吞吐高于 Boost，但两端 CPU/request 也高于 Boost；延迟优先与 CPU 预算优先会得到不同选择。大消息实现的数据拷贝方式亦不同，详见下文。

最终 GCC 11 产物另通过 Boost 15 组功能检查（含空消息）；两种 IPC 的空闲服务端 SIGKILL 检查均在约 238 ms 内失败退出，显式清理后同 namespace 重建成功。结束后检查没有遗留本轮 `rpc_ipc_*` 共享内存名称或 cgroup。

原始证据：[48 组逐请求直方图与指标](../../../docs/benchmark/evidence/ipc/cases.jsonl)、[主机环境与二进制 SHA256](../../../docs/benchmark/evidence/ipc/environment.json)、[版本和源码清单](../../../docs/benchmark/evidence/ipc/manifest.json)、[功能检查](../../../docs/benchmark/evidence/ipc/boost-functional.jsonl)、[故障检查](../../../docs/benchmark/evidence/ipc/failures.jsonl)。详细进程日志在本仓 `results/ipc-tiantiyun-20261111/`；远端保留于 `/opt/rpc-ipc-validation-20261111/`。GCC 15 探索轮和最初时钟错误轮未进入上述结果。

在仓库根目录复算报告：`python3 experiments/ipc/summarize.py docs/benchmark/evidence/ipc/cases.jsonl /tmp/ipc-summary.md`。

## 开源候选

| 方案 | 数据路径 / 使用方式 | 本仓适配判断 |
| --- | --- | --- |
| [iceoryx2](https://github.com/eclipse-iceoryx/iceoryx2) | Rust 核心，C/C++ binding，共享内存 loan/send/take；上游已提供 C++ request-response 和动态长度示例 | 已通过 C++ request-response 最小集成和并发矩阵验证（固定 main 快照，见 MATRIX.md）。选用 release 时仍需确认该版本 C++ API，不能把早期版本“只有 pub/sub”的结论套到当前 main |
| [iceoryx classic](https://github.com/eclipse-iceoryx/iceoryx) | C++ 共享内存，request-response、WaitSet/Listener，RouDi 管理资源和发现 | 不希望引入 Rust 工具链时的备选；把 RouDi 的资源消耗也计入部署成本 |
| [cpp-ipc / libipc](https://github.com/mutouyun/cpp-ipc) | C++17，共享内存环形结构，route/channel；默认广播，可配读写组合 | 轻量基线；不是完整 RPC，需要补请求关联、响应路由、错误/超时语义。此次测试固定为一个发送者和一个接收者的双通道 Echo |
| [Boost.Interprocess](https://www.boost.org/doc/libs/latest/doc/html/interprocess.html) | 共享内存、相对指针、跨进程同步、message_queue | 成熟的基础设施基线。message_queue 有锁和拷贝，不等于零拷贝；自建环形队列是另一种实现，不能代表 Boost message_queue |
| [ZeroMQ](https://libzmq.readthedocs.io/en/latest/zmq_ipc.html) | REQ/REP 等消息模式；`ipc://` 使用 Unix domain socket | 可作 UDS 中间件对照；`inproc://` 只能进程内使用，不能混入多进程结果 |
| [Aeron](https://github.com/aeron-io/aeron) | IPC/UDP 消息传输，C/C++/Java 生态 | 面向持续消息流的备选；要另行设计 RPC 请求关联、应答和 idle strategy，不作为这轮最小接入项 |

建议第一梯队为 iceoryx2、cpp-ipc、Boost message_queue，加 UDS 对照；已有工程依赖和部署限制再决定 classic iceoryx / Aeron 是否进入下一轮。选择排序是工程判断，不是上游性能排名。

源码核查：

- [iceoryx2 示例清单](https://github.com/eclipse-iceoryx/iceoryx2/blob/main/examples/README.md)包含 C++ request-response / dynamic data；共享类型不能直接含普通堆指针。原来的 `std::string` 不能原样放进共享内存充当跨进程对象。
- [classic request-response 示例](https://github.com/eclipse-iceoryx/iceoryx/blob/main/iceoryx_examples/request_response/README.md)展示 RouDi 注册、loan、请求序号、WaitSet 和 Listener。
- [Boost 1.87 message_queue 源码](https://github.com/boostorg/interprocess/blob/boost-1.87.0/include/boost/interprocess/ipc/message_queue.hpp)使用 mutex/condition，发送和接收各有 memcpy。
- [cpp-ipc 固定版 API](https://github.com/mutouyun/cpp-ipc/blob/2e28547cd32b22c2e1f2c85d22d0882810838503/include/libipc/ipc.h)注明 `send()` 超时后可能 force-push；本探针使用 `try_send()` 并检查失败，防止用覆盖消息换吞吐。
- cpp-ipc 固定版的 `large_msg_limit=64`。超过 64 B 时，源码有发送端复制到共享存储、接收端借用该存储的路径；小消息则走环形队列。因此不能把它与 Boost 的逐跳复制模型视为相同，也不能声称此次 cpp-ipc 测量完全无拷贝。

## 公平对比边界

两组实验必须分别报告：

1. **完整 Echo**：请求 N 字节、响应 N 字节，服务端读取并产生响应，客户端全量校验。复用 `src/lab.cpp` 的闭环、预热、排空、直方图和错误统计。IPC 没有 protobuf/struct_pack 编解码，因此这是整条实现路径的比较，不能据此单独计算 TCP 或序列化成本。
2. **共享缓冲区借用**：直接在共享区生成数据，接收方只借用读取；单列“仅传 descriptor”和“全量读取/校验”。如果响应只返回 8 B handle，不能和双向 N 字节 Echo 放在同一排行榜。全量读取自身仍随 payload 增长。

独立 server/client 进程；同机、相同 CPU 预算、明确 NUMA/SMT 关系；记录忙轮询或阻塞等待。至少报告 RPS、P50/P99/P99.9、错误和两端 CPU/request。共享内存容量、队列深度、借用数量上限、辅助进程也应记录。

历史探针只有 concurrency=1。IPC 每端 1 个数据处理线程，RPC workers=4；每个进程都限定同样的 4 个物理核预算。这能验证单个在途请求的路径开销，不能得出多核饱和吞吐结论。不可将 workers 数解释为总线程数。

## 可复现探针

探针适配器位于 [src/transports/ipc](../../../src/transports/ipc)，专用脚本和历史证据位于 [experiments/ipc](../../../experiments/ipc)。后续矩阵使用更细的公共直方图，根 CMake 提供直方图检查。历史主矩阵数据不回写。

| 依赖 | 固定版本 | 源码包 SHA256 |
| --- | --- | --- |
| Boost | 1.87.0 | `af57be25cb4c4f4b413ed692fe378affb4352ea50fbe294a11ef548f4d527d89` |
| cpp-ipc | `2e28547cd32b22c2e1f2c85d22d0882810838503`，CMake 标注 1.4.1 | `23e9d01096294d1510f6d42fba05079612d63e041edf39004743ec9881c99c3a` |

[Boost 官方校验信息](https://archives.boost.io/release/1.87.0/source/boost_1_87_0.tar.bz2.json)。Boost 版本是实验固定值，不声称为最新版本。

在 Linux 仓库根目录运行（准备源码包的机器需有网络）：

```bash
mkdir -p build-ipc/deps
curl -fL https://archives.boost.io/release/1.87.0/source/boost_1_87_0.tar.bz2 -o build-ipc/deps/boost_1_87_0.tar.bz2
curl -fL https://codeload.github.com/mutouyun/cpp-ipc/tar.gz/2e28547cd32b22c2e1f2c85d22d0882810838503 -o build-ipc/deps/cpp-ipc.tar.gz
printf '%s  %s\n' af57be25cb4c4f4b413ed692fe378affb4352ea50fbe294a11ef548f4d527d89 build-ipc/deps/boost_1_87_0.tar.bz2 23e9d01096294d1510f6d42fba05079612d63e041edf39004743ec9881c99c3a build-ipc/deps/cpp-ipc.tar.gz | sha256sum -c -
tar -xjf build-ipc/deps/boost_1_87_0.tar.bz2 -C build-ipc/deps boost_1_87_0/boost boost_1_87_0/LICENSE_1_0.txt
tar -xzf build-ipc/deps/cpp-ipc.tar.gz -C build-ipc/deps
CXX=g++ bash experiments/ipc/build.sh build-ipc/deps build-ipc
PYTHONPATH=python python3 -m rpcbench.runners.ipc.probe build-ipc/bin/boost-mq results/boost-functional
```

探针验证 Boost 的 0、64、4096、65536、1048576 B，每组 3 次。功能验证不设亲和性。每次唯一 namespace，create_only/open_only 双队列，容量各 1，最大消息 1 MiB。正常退出和异常退出后均由 harness 删除自己的资源。cpp-ipc 探针不支持空 payload，因为其接收 API 用空 buffer 表示无消息。

Boost 1.87 POSIX 条件变量的绝对超时参数使用 `system_clock`；阶段和延迟统计使用 `steady_clock`。初版适配曾把单调时钟传给该 API，导致预热失败，修正后重跑；错误轮次不纳入比较。系统时钟大幅调整或进程在持有非 robust 锁时被杀，仍可能突破普通操作超时；harness 另设进程级 watchdog。

Linux 比较脚本需要对 cgroup v2 创建子组的权限：

```bash
PYTHONPATH=python python3 -m rpcbench.runners.ipc.linux --rpc-bin /path/to/rpc/bin \
  --ipc-bin build-ipc/bin --output results/ipc-c1 --cpp-ipc \
  --server-cpus 16,18,20,22 --client-cpus 24,26,28,30
```

CPU 列表是 tiantiyun-80c128g 的布局，其他机器须重新检查。脚本轮换引擎顺序，每 case 预热 1 s、测量 3 s，4 种 payload、3 次重复。每个 case 留存 JSON 和进程日志，环境记录含二进制 SHA256。cgroup CPU 采样窗口从 `WARMUP_DONE` 到 client 退出，包含 30 ms lead-in、排空和结果输出，CPU/request 是近似诊断值。CPU 预算通过 taskset 限定，不是独占 CPU 预留。

```bash
python3 experiments/ipc/check_failure.py build-ipc/bin/boost-mq build-ipc/bin/cpp-ipc-probe
python3 experiments/ipc/summarize.py results/ipc-c1 results/ipc-summary.md
```

故障探针只覆盖空闲服务端 SIGKILL、客户端有界失败、显式 cleanup 后同 namespace 重建。cpp-ipc 的幂等清理可能记录 `shm_unlink[2]`（资源已不存在），清理日志与请求错误分开保留；不能据此推断数据传输失败或自动故障恢复。

## 后续验收

- iceoryx2 main 固定快照的 C++ Echo 已实测；稳定发布版、事件驱动配置仍待验证。
- 增加 raw UDS 或 ZeroMQ IPC 对照，不能从本轮结果直接归因“全部收益来自绕过 TCP”。
- 单客户端进程的并发 1/8/32/128 已测；客户端进程数 4/16 尚未测；分别测每 lane 独立队列和共享请求队列，检测响应路由、丢失、重复、乱序。
- 队列满、慢消费者、超时后迟到响应、服务端 SIGKILL/重启、消费者死亡后资源回收，以及共享区耗尽；探针的失败退出并不等于库本身具备自动恢复能力。
- 同 NUMA / 跨 NUMA、固定核数、重复至少 5 次；持续负载和 burst 独立记录。闭环延迟不能代替过载情况下的排队延迟。

历史探针仅运行 Boost / cpp-ipc。新增矩阵实际运行 iceoryx2 C++；classic、ZeroMQ、Aeron 仍只有文档/源码层面的候选核查。
