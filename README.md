# RPCBenchmark

在 Linux 上用真实进程比较 bRPC 与 coro_rpc 的原生 TCP Echo、同机 IPC 的轮询与阻塞策略，以及小对象的共享内存布局。每类实验提供可运行配置和结果，便于按相同负载复查尾时延、吞吐、CPU 和内存开销。

## 实测结论

- **原生 RPC Echo**。64 B、32 条并发长连接、每端 4 workers 时，coro_rpc 的 P99/P999 为 130/180 µs、吞吐约 30.4 万请求/s，bRPC 为 1,680/1,776 µs、约 5.84 万请求/s。coro_rpc 在这组配置下用了更多总 CPU。延迟从客户端发起计至响应数据校验完成。[TCP Echo 与并发曲线](https://yche.me/perf/rpcbenchmark-refactor-20261125.html)
- **同机 IPC**。64 B、并发 32、每端 1 worker 时，Boost 从轮询改为阻塞后，双端 CPU 从 1.99 核降至 1.71 核，P99 从 15 µs 升至 18 µs，P999 都是 29 µs。选择等待策略时同时看 CPU 预算与吞吐。[IPC 对照与测量条件](docs/benchmark/full-refactor-20261125/REPORT.md#4-ipc-性能)
- **1 KiB 共享内存对象**。镜像已映射且预触页后，四种布局的热读 P99 为 25–36 ns，P999 为 39–52 ns。Boost 紧凑列式更适合频繁打开、等长更新的短记录。Boost 行式可用每条记录的预留空间完成增长，后续记录留在原位。[线上对比图](https://yche.me/perf/rpcbenchmark-shared-layout-20261129.html) · [布局、配置与复现](docs/benchmark/shared-memory-layouts.md)

## 快速运行

准备 Linux、C++20 编译器、CMake 3.20+、Python 3.9+。从仓库根目录构建核心库并运行单元测试。[完整依赖与 Bazel 入口](docs/BUILDING.md)

```bash
./build.sh --profile core -B build/core -j 6
ctest --test-dir build/core --output-on-failure --no-tests=error
```

要试真实 TCP Echo，按构建说明安装原生 RPC 依赖，然后用 `./build.sh --profile native -B build/native -j 6` 构建。在一个终端启动服务端，看到 `READY` 后在另一个终端运行客户端。比较 coro_rpc 时，两端都切换为 `rpc_coro`。

```bash
./build/native/rpc_brpc server --port 18081 --workers 4
```

```bash
./build/native/rpc_brpc client --port 18081 --workers 4 --concurrency 16 \
  --payload 64 --warmup 1 --seconds 3 --timeout-ms 1000
```

客户端在 IPv4 回环上以闭环负载运行，每条连接最多有一个请求在途，结束时输出包含错误数和分位数的 JSON。

## 运行对照实验

`bench.py` 接受 JSON 或 YAML。`plan` 检查配置并列出所需二进制，`run` 生成原始结果、运行回执和可离线打开的 `index.html`。以下 IPC 示例使用 tiantiyun 的环境预设，换机器时先核对配置中的 CPU 和二进制路径。实际运行需要 Linux、cgroup v2 及相应权限。[配置、报告与排行榜](docs/benchmark/README.md)

```bash
python3 bench.py plan experiments/ipc-c32.json
./build.sh --preset tiantiyun -B build-concurrent -j 6
python3 bench.py run experiments/ipc-c32.json --out results/ipc-c32-new
```

在 tiantiyun 上，`./verify.sh --profile smoke --preset tiantiyun` 执行 UT、ST 和 6 个 C32 冒烟用例。`./verify.sh --preset tiantiyun` 运行 108 组完整 RPC/IPC 对照。共享内存布局是可选 CMake 目标，使用专用的 [1 KiB / 16 KiB 矩阵](docs/benchmark/shared-memory-layouts.md#4-复现)。

## 开发入口

```bash
python3 tools/check_modules.py list
python3 tools/check_modules.py check --require-workspace
```

功能模块、测试归属及常用命令见 [开发视图](docs/DEVELOPMENT.md) 和 [Repo Index](.repo_context/index.md)。格式化与代码检视见 [代码规范](docs/CODE_STYLE.md)，设计提案见 [RFC](docs/rfc/)。历史依赖版本、完整实验输入与证据见 [复现索引](docs/reproduction/README.md)。
