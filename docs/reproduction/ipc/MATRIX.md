# 五库完整 Echo：payload、并发与开销

正式结果见 [在线交互报告](https://yche.me/perf/ipc-rpc-comparison-20261111/index.html) 和 [聚合证据](../../../docs/benchmark/evidence/ipc/matrix-v3/summary.json)。

最终 v3：**300 轮、265,321,137 次成功回显、0 请求错误及数据不一致**。远端聚合与本地重新聚合逐字节一致；结束后本轮 namespace 的 cgroup 与共享内存名称均为 0。

## 配置与口径

- tiantiyun-80c128g，双路 Xeon Gold 6138；GCC 11.5 Release。server CPUs 16/18/20/22，client 24/26/28/30，同 NUMA，无共用 SMT sibling。taskset 是预算，不是独占预留。
- bRPC 1.15.0、coro_rpc/YLT 45c6463、Boost 1.87、cpp-ipc 2e28547、iceoryx2 6d03340（main 快照 0.10.999）。完整提交见发布页；二进制 SHA256 见环境证据。
- 两端独立进程，每 lane 最多一个在途请求，concurrency 是活跃 lane 数上限，不保证任一时刻都满在途。RTT 不含完成到下一次发起的扫描间隙，吞吐包含驱动间隙。RPC 原生 bthread/Asio，IPC 固定 min(4, lanes) worker 轮询。适配器共享同一计时/直方图，IPC 每请求含 lane ID/序号并全量 memcmp，RPC 全量字符串比较。
- C1 payload：64、256、1024、4096、16384、65536、262144、1048576 B。64 B/4 KiB/64 KiB/1 MiB 另跑 C8/32/128。5 库 × 20 配置 × 3 重复 = 300 轮；1 s 预热、2 s 测量；轮换引擎顺序。
- 请求/响应各 N 字节，RTT 包括校验。iceoryx2 接收侧借用，但请求及响应各一次应用写入；不是只传 descriptor。闭环负载不是恒定到达率过载测试。
- 1 µs 桶至 1024 µs，之后每翻倍区间 64 细分；P99/P99.9 取桶上界（不超过 ceil(max)），图中为各轮分位数的中位数，不是池化分位数。小于 10000 样本/轮的 P999 标注尾部不足约 10 个观察值。
- CPU 来自各端 cgroup v2，WARMUP_DONE 至 client flush 结果，包含约 30 ms lead-in、排空和结果输出，排除随后的析构。CPU cores 按实际 CPU 采样窗口墙钟时长计算。CPU/request 仍是包含 lead-in 的诊断值。另记录 flush 至退出的墙钟与两端 CPU（server 此时仍轮询，不是纯析构成本）。PSS/RSS 是预热后时点采样，不是峰值；只合计 PSS，RSS 两端单列。线程、FD 包括框架和适配器。
- iceoryx2 每 lane 每端独立 Node，每 lane 独立 service；128 lane 不是一个共享 service 上的 128 clients，Node/服务元数据成本包含在内。
- Boost 每 lane 每端初始化 1 MiB 接收缓冲区，队列容量 1、最大消息 1 MiB；其小包 PSS 包含这项配置成本。
- cpp-ipc 默认 prefix 的大消息池跨通道共享。1 MiB/C32 冒烟发送失败；每 lane 独立 prefix 后 C32/C128 通过。正式结果使用隔离池，其额外内存成本保留。仅据此不能证明默认模式所有并发都失败。

## 最小集成与复现

轮询适配器 [polling_main.cpp](../../../src/transports/ipc/polling_main.cpp) 使用 iceoryx2 **C++** API。Rust 用于构建其上游核心依赖。`ldd build-concurrent/ipc-iox` 仅列出系统 C/C++ 运行库，C++ 与 Rust FFI 核心静态链接；运行测试不依赖 Cargo/Rust 编译器。固定源码包 SHA256：

`iceoryx2.tar.gz`: `0e4d2de7b20d9679255c1a6988b4fe1e819f304a9b2caad91c99202760cd2e2c`

构建树位于 `/home/cache/rpc-ipc-iceoryx2-20261111`，Rust 1.89 隔离安装在该目录的 `toolchain`，不改变全局工具链。源码在 `deps/iceoryx2-6d0334061cd2f1494fee9c1661b1dc13f3caea55`；`build-iceoryx2.sh` 固定 cargo `--locked` 构建 FFI、CMake Release 构建 C++。实际构建日志保留 `rust-build.log`、`cxx-build.log`。因网络限制使用 rsproxy cargo registry 镜像；Rust 工具链包按官方 manifest SHA256 校验。

在实验机的仓库根目录复现。依赖绝对路径沿用实验机布局：

```bash
bash experiments/ipc/build-iceoryx2.sh
bash experiments/ipc/build-rpc-v2.sh "$PWD/build-rpc-v2"
cmake -S experiments/ipc -B build-concurrent -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH=/home/cache/rpc-ipc-iceoryx2-20261111/install \
  -DBOOST_HEADERS=/opt/rpc-ipc-validation-20261111/deps/boost_1_87_0 \
  -DCPP_IPC_SOURCE=/opt/rpc-ipc-validation-20261111/deps/cpp-ipc-2e28547cd32b22c2e1f2c85d22d0882810838503 \
  -DCPP_IPC_LIBRARY=/opt/rpc-ipc-validation-20261111/build-gcc11/cpp-ipc/lib/libipc.a
cmake --build build-concurrent -j4
PYTHONPATH=python python3 -m rpcbench.runners.ipc.concurrency --rpc-bin "$PWD/build-rpc-v2" \
  --ipc-bin "$PWD/build-concurrent" --output results/new-matrix --seconds 2 --repeats 3
python3 experiments/ipc/aggregate_matrix.py results/new-matrix summary.json
python3 experiments/ipc/plot_matrix.py summary.json exported-plots
```

默认路径可用 `RPCBENCH_LEGACY_RPC_ROOT` 和 `RPCBENCH_LEGACY_RPC_HEADERS` 指向内容相同的已准备闭包。输出目录必须新建。RPC 构建脚本复用 `/opt/rpc-framework-lab-tiantiyun-20261108` 的固定 libbrpc/protobuf 和 `/home/cache/rpc-ipc-iceoryx2-20261111/rpc-deps` 的固定源码头文件；不是独立下载器。Boost/cpp-ipc 依赖准备见 [IPC 指南](README.md)。实验机 cgroup v2 需可创建子组；其他机器必须重选核列表。输出目录须不存在，避免覆盖原始证据。

## 验证与范围

- 正式矩阵前，五库均通过 64 B/C1、64 B/C128、1 MiB/C32、1 MiB/C128 冒烟。
- 聚合器要求 300 个唯一配置轮次、100 个聚合点、零错误、所有 lane 活跃、成功数与直方图样本数一致、分位数有序、资源读数有效。
- `tests/histogram.cpp` 在 tiantiyun 使用 GCC 11.5 通过，且根 CMake 的 `ctest --test-dir build-histogram` 1/1 通过，覆盖分桶边界和尾部分位数。Mac 本地缺少 Xcode command line tools，CMake 编译器探测未通过，不宣称本地 CTest 成功。
- 原始 JSON、stdout/stderr 和 cleanup 日志：实验机 `/opt/rpc-ipc-validation-20261111/concurrent-matrix-v3`；本地 `results/ipc-tiantiyun-20261111/concurrent-matrix-v3`。`summary.json` 包含逐轮 SHA256。
- 早期阻塞 C1 的 48 轮、Boost 功能检查、空闲 SIGKILL 检查见 [C1 探针结果](RESULTS.md)，不混入曲线，不等价于新驱动或 iceoryx2 故障恢复验证。
- 未测多客户端进程竞争同一 service、跨 NUMA、事件驱动 IPC、纯 UDS、只传引用、固定到达率、长时运行及更充分的大消息 P999 收敛。上述均不能由本轮推断。

首轮 `concurrent-matrix-v2` 300 轮的 CPU 窗口延伸至 client 退出，iceoryx2 高并发资源析构使得其 CPU 成本混入退出阶段；v3 修正截点并完整重跑。首轮时延有效但不混入最终曲线，原始证据仍保留。

## 64 B / C1 摘要（三轮中位数）

| 库 | Echo/s | P50 µs | P99 µs | P99.9 µs | CPU µs/Echo（两端） | PSS MiB（两端时点） |
|---|---:|---:|---:|---:|---:|---:|
| brpc | 30,458.69 | 32.00 | 64.00 | 82.00 | 31.01 | 57.04 |
| coro | 35,676.40 | 28.00 | 39.00 | 67.00 | 27.76 | 7.73 |
| boost | 192,799.48 | 6.00 | 9.00 | 19.00 | 10.44 | 2.90 |
| cpp | 336,006.55 | 3.00 | 4.00 | 9.00 | 5.99 | 3.84 |
| iox | 362,443.91 | 3.00 | 4.00 | 6.00 | 5.55 | 9.52 |
