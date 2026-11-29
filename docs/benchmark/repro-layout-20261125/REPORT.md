# RPCBenchmark 第二轮重构验收

## 1. 迁移范围

在远端 master `687a52cf3b1bf5e224566a78f57bdaf8e7ca066f` 上完成重构。本轮验收使用干净 checkout `00c2f8712da4f65ce7e14a11b403c0cd1fba0d2f`，环境为 tiantiyun-80c128g。[第二轮方案](../../REFACTORING.md) · [线上开发与部署视图](https://yche.me/design/rpcbenchmark-reproducible-layout-20261125.html)

旧 `supplemental/` 的 308 个跟踪路径均已迁移。常规构建、runner 和套件清单分别进入根目录 CMake、`tools/` 与 `experiments/`，历史闭包进入 `repro/`。123 个冻结文件和 51 个链接目标逐项核对 SHA256，与迁移前一致。旧路径已从活跃入口移除，历史回执中的原始路径可以通过映射定位。原目录已清理。[复现索引](../../reproduction/README.md) · [迁移映射](https://github.com/CheYulin/RPCBenchmark/blob/00c2f8712da4f65ce7e14a11b403c0cd1fba0d2f/repro/relocation.json) · [兼容性回执](compatibility.json)

六份已有 YAML/JSON 配置在新旧版本生成相同的用例、实验参数和验收条件。使用固定 DataSystem 输入时，core、owner8、queued 的源码、编译参数、补丁和 staging 产物分别有 19、18、17 个文件与基线逐字节一致。[staging 回执](replay-stage-equivalence.json)

## 2. 一键验收

```bash
./build.sh --preset tiantiyun
./verify.sh --profile smoke --preset tiantiyun
./verify.sh --preset tiantiyun
```

smoke 从新构建目录开始，正式矩阵复用该构建目录并重新配置和检查。两次均通过 367 项 Python UT、5 项 C++ UT、10 项 CTest ST。smoke 运行 6 个真实 64B/C32 case，正式矩阵运行 108 个 case。正式矩阵包括原生 RPC 36 个和 IPC 72 个，覆盖 64B/4KiB、C1/C32/C128 和三轮重复。108 份原始结果逐一核对 SHA256，错误为 0，单轮最少 74,883 个成功样本。排行榜按条件生成 12 组。[构建说明](../../BUILDING.md) · [一键验收回执](verification.json)

`repro/ipc` 从空构建目录独立编译，两项生命周期 ST 通过。Bazel 首次被宿主机 ccache 的只读临时目录阻断。保持 Bazel 沙箱，显式选择 `/usr/bin/gcc` 和 `/usr/bin/g++` 后，13 项测试全部通过。[构建复验回执](verification.json)

## 3. 专项复现

| 验证 | tiantiyun 结果 |
|---|---|
| SDK C++ 策略 | 17 条命令达到预期，包含两个应拒绝的语义负例 |
| Capture DSO | 22 条命令达到预期 |
| 锁定 SDK/Worker | Get/Set × 采集关闭/开启共 4 个场景通过。成功次数、回读和 7 个 staging 源码哈希与旧版一致 |
| POD/BPF 自有夹具 | 正常与 NULL 读失败两组各保留 64 条有效记录，负例识别 32 次读失败，无丢失回调或残留 perf FD |

专项验证在正式矩阵完成后启动。POD 测试覆盖自有夹具的事件、错误计数和清理；历史性能数据继续使用各自采样版本。[SDK 与 DSO 回执](sdk-capture.json) · [POD 回执](pod.json)

## 4. 64B / C32 性能复测

数值为正式矩阵逐轮指标的中位数。CPU 为双端总核数，IPC 每端 1 worker，原生 RPC 每端 4 workers，两组按各自的资源和计时条件排名。[三轮统计、范围与完整输入集](full-summary.json)

| 实现 | P99 µs | P999 µs | 万请求/s | CPU 核 | CPU µs/请求 | 内存 MiB |
|---|---:|---:|---:|---:|---:|---:|
| Boost MQ 轮询 | 15 | 30 | 162.3 | 1.99 | 1.24 | 67.5 PSS |
| Boost MQ 阻塞 | 20 | 33 | 135.4 | 1.71 | 1.26 | 67.5 PSS |
| iceoryx2 轮询 | 46 | 82 | 51.3 | 1.99 | 3.91 | 83.0 PSS |
| iceoryx2 阻塞 | 55 | 114 | 40.7 | 1.93 | 4.82 | 83.0 PSS |
| coro_rpc | 132 | 282 | 30.0 | 6.11 | 20.78 | 15.3 RSS |
| bRPC | 1680 | 1760 | 5.7 | 1.53 | 27.09 | 78.8 RSS |

Boost MQ 阻塞的 P99 三轮范围为 18–21 µs，双端 CPU 比轮询低约 14%。coro_rpc 的 P99 三轮为 130–133 µs，P999 为 193–308 µs。[第一轮实测](../full-refactor-20261125/REPORT.md)

## 5. 证据与复查

正式运行 `31ec31446cb4477794ef384855965b8c` 的 benchmark 窗口为 2026-11-25 15:21:16–15:31:53 UTC。完整原始结果、构建回执和 JUnit 在 `tiantiyun-80c128g:/opt/rpc-layout-v2-20261125-yHYPaX`。其中 `full/benchmark/index.html` 为可离线打开的图表和排行榜。也可用 `python3 bench.py report <full/benchmark>` 重新生成报告。[验收与归档哈希](verification.json) · [方案发布回执](website.json)
