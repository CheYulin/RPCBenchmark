# 原生 RPC Echo

原生 bRPC 和 coro_rpc 各自启动 Server 与 Client，用相同二进制数据做 Linux TCP 回环 Echo。

## 手动启动 Server 和 Client

在两个终端运行 Server 和 Client。更换框架时，两个命令使用同一个框架的二进制。

```bash
./build/rpc_brpc server --port 18081 --workers 4
```

```bash
./build/rpc_brpc client --port 18081 --workers 4 --concurrency 16 \
  --payload 64 --warmup 1 --seconds 3 --timeout-ms 1000
```

两端都绑定或连接 IPv4 `127.0.0.1`。Server 打印 `READY` 后接受连接，收到 SIGTERM 或 SIGINT 后停止。Client 打印 `WARMUP_DONE` 至 stderr，退出前输出一行 JSON。退出码 `0` 表示所有参与 lane 有有效样本且无 RPC 错误和数据校验错误，`1` 表示配置、启动或预热失败，`2` 表示已输出结果但测量阶段出现错误或空 lane。

- `--workers` 在 bRPC 中设置进程 bthread 运行池的并发度，取值至少 4，在 coro_rpc 中设置 Asio I/O 线程数。两框架辅助线程数量与职责由框架管理。可对 Server 和 Client 分别限制 CPU 亲和性。
- `--concurrency` 是独立长连接数。每条连接每次只保留一条未完成的 RPC。bRPC 为每个 Channel 设置独立 `connection_group`，通过 bthread 同步等待，关闭 RPC 重试。coro_rpc 每条连接持有一个客户端和一个所属 I/O executor，通过协程等待。
- `--payload` 是应用层请求和响应各自的有效字节数，包含 NUL 等非文本内容。服务器复制同样的数据作为响应，客户端逐次检查完整响应内容。协议头、元数据和编码字节由框架决定。
- `--handler-us` 给 Server 的 handler 增加指定微秒的忙等，默认 0。这个参数按单调时钟计时，目标是构造处理线程占用。被操作系统抢占的时间也会计入忙等目标。
- `rpc_coro server --handler-workers N` 让同一个 Echo 路由经 `coro_io::post` 切换到独立 Asio handler 池，模拟 Mooncake Store metadata handler 的调度结构。默认 0 走框架内联 handler。比较这两个模式时，外部 CPU 预算应单独固定或注明。

计数采用闭环负载。预热使用同一组连接，预热 RPC 不计入测量。Client 在约定时点开始测量，每个 lane 到测量截止时停止发起新请求，并等待已发请求返回。JSON 中 `drained` 是截止后完成的请求数，`elapsed_s` 至少为指定的测量时长，包含最后请求的排空时间。`rps = success / elapsed_s`。每个成功样本的耗时从发起到 RPC 返回且数据校验完成。全量成功样本写入逐 lane 的直方图，再合并生成 P50、P95、P99 和 P99.9；`histogram` 条目为 `[微秒上界, 次数]`。当前 `us1_then_log64_v2` 口径在 1,024 µs 以内桶宽 1 µs，之后每个 2 倍区间分为 64 桶，相对桶宽不超过约 1.6%。长尾量化上界在输出时不超过实测最大值向上取整。均值与最大值直接从成功样本计算。早期未带 `histogram_schema` 的历史结果使用较粗的 2 的幂分桶；与新版分位数分开解释。

该负载用于对比框架调度、编解码、拷贝和 TCP 路径的合计成本。一次 Echo 的延迟无法直接拆成这些阶段。应用层重试、队列、连接池、缓存/对象接口、跨机网络、TLS、共享内存和 RDMA 均属于另外的实验条件。

## 固定 CPU 布局的历史矩阵

历史矩阵使用 Linux、cgroup v2、systemd 和 `ss`。服务端绑定 CPU 16–23，客户端绑定 CPU 24–31，监控使用 CPU 15。每端 4 worker 的用例取各自 CPU 列表的前四个。统一入口见 [Benchmark 工具](../../benchmark/README.md)。

    mkdir -p results
    sudo env "PATH=$PATH" "LD_LIBRARY_PATH=${LD_LIBRARY_PATH:-}" \
      RPC_SECONDS=4 RPC_WARMUP=1 bash tools/run-host.sh build results main
    python3 tools/summarize.py results/main/cases results/summary

驱动在用例和轮次之间交替切换框架，校验 TCP 连接数，并记录两端 cgroup CPU、线程统计、进程 RSS 和主机计数。用 `python3 tools/run_matrix.py --help` 查看 CPU 布局参数。`tools/profile_one.sh` 单独运行采样。
