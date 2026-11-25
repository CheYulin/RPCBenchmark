# 功能模块与开发视图

整体重构决策见 [重构方案](REFACTORING.md)；[在线版](https://yche.me/design/rpcbenchmark-refactoring-20261125.html) 控制为六章，适合先了解全貌。

本页描述代码开发视图。[supplemental/MODULES.md](../supplemental/MODULES.md) 索引实验领域与历史证据。[全仓验证报告](benchmark/full-refactor-20261125/REPORT.md) 记录当前构建、UT/ST、性能与待验收项。

## 1. 功能视图：一次 benchmark 由什么构成

```mermaid
flowchart LR
  Config[实验配置] --> Runner[运行编排]
  Runner --> Workload[负载：数据 / 到达计划 / 校验]
  Workload --> Execution[执行模型：并发 / IO owner / drain]
  Execution --> Transport[传输：bRPC / coro / IPC]
  Transport --> Measure[测量：时间 / 计数 / 直方图]
  Measure --> Result[结果输出与契约校验]
  Result --> Evidence[证据 / 聚合 / 页面]
  Observe[可选采集与观察器] -.-> Execution
  Observe -.-> Result
```

模块边界按职责划分，不按某次实验名划分。`native-rpc`、`sdk-workloads`、`core-diagnostics` 是实验领域；它们可以组合相同的测量/生命周期能力，但不能共享错误的负载或验收口径。

| 功能 | 应持有的内容 | 不应持有的内容 |
|---|---|---|
| 配置 | 参数结构、取值校验、显式策略/profile | 启动服务、读结果后改变实验配置 |
| 负载 | payload、请求关联/字节校验、到达/完成协议 | socket、cgroup、页面格式 |
| 执行模型 | lane/owner、调度、准入、排空与销毁顺序 | 报表结论、采样接受门槛 |
| 传输适配 | bRPC/coro/IPC 的连接与收发 | 业务 SDK profile、默认性能排名 |
| 测量 | phase 边界、错误计数、histogram、分位数 | 部署、传输选择、性能提升门槛 |
| 结果契约 | 数据解码、计数守恒、窗口与 schema 校验 | 从 tests 导入逻辑、启动测试服务 |
| 编排/观察 | 所属进程、READY/GO、资源测量、可选 observer | 修改负载协议、隐藏失败窗口 |
| 报告 | 原始证据链接、同口径分组与展示 | 重解释失败样本、缺失值填零 |

## 2. 开发视图：代码现在放在哪里

```text
src/
  benchmark/
    config.{h,cpp}                # Options / CLI 解析              已落地
    time.h                       # Clock / Phase / 时间单位         已落地
    measurement.{h,cpp}           # Stats / histogram / phase        已落地
  workload/
    echo.{h,cpp}                  # Echo payload / handler work     已落地
  runtime/
    shutdown.{h,cpp}              # 进程退出信号                    已落地
  execution/
    caller_owned_io/drain.h       # caller IO 排空契约              已落地
  transports/
    brpc/echo_main.cpp            # bRPC 应用入口与适配             已落地
    coro/echo_main.cpp            # coro Echo 入口与适配            已落地
    coro/pipeline.{h,cpp}         # pipeline/mixed 共用入口与运行时
    coro/{pipeline,mixed}_main.cpp # 独立入口
    ipc/                         # polling、blocking、adaptive、probe
    coro/caller_owned_main.cpp    # 从 supplemental 移入            已落地
  reporting/
    json_report.{h,cpp}           # READY / warmup / JSON 输出      已落地
  capture/{abi,core,client}/      # 采集 ABI、核心与客户端
  execution/{admission,dispatch}/ # SDK 准入、调度诊断
  workload/sdk/                  # SDK profile、到达计划及驱动
  rpcbench/{validation,analysis,observe,build,runners}/ # Python 运行及证据契约
  CMakeLists.txt                 # 功能库目标与依赖                 已落地
  lab.{h,cpp}, brpc.cpp, ...      # 旧手工构建的薄兼容入口

benchlib/                        # 现有配置/runner/HTML 编排；待进一步拆适配器
experiments/                     # 实验参数文件，不放公共 C++ 实现
supplemental/                    # 实验入口、冻结源码/补丁、复现文档和历史证据
```

`pipeline` 与 mixed 共享 `rpcbench::runPipeline`，正常 CMake 和 Bazel 路径编译同一库。历史单 TU 入口保留转发。IPC 阻塞和退让共享通知传输模块，保持各自的调度策略与指标。SDK/采集/诊断的固定源码按清单保留字节身份，重构后的实时系统验收按当前产物独立记录。

依赖规则：

```mermaid
flowchart TD
  App[transports/*/*_main.cpp] --> Config[rpc_lab_config]
  App --> Workload[rpc_lab_workload]
  App --> Measure[rpc_lab_measurement]
  App --> Runtime[rpc_lab_runtime]
  App --> Execution[execution/caller_owned_io]
  App --> Report[rpc_lab_reporting]
  Report --> Config
  Report --> Measure
  Runner[supplemental/run-native-pipeline.py] --> Contract[src/rpcbench/validation/native.py]
  Unit[tests/unit/validation] --> Contract
  Integration[tests/integration/rpc] --> Contract
  Integration --> Fixture[tests/support/rpc_process.py]
```

公共 C++ 模块不依赖 transport、supplemental 或 tests。Python 生产 runner 不依赖 tests。`rpc_lab_common` 是保留旧消费者的聚合目标，CMake 实际编译各模块；Bazel 的 `:lab` 同样是聚合依赖。`src/lab.cpp` 仅供历史“单 TU 手工编译”脚本使用，不和模块 `.cpp` 同时编入一个目标。

## 3. tests 的归属与去重规则

```text
tests/
  unit/
    benchmark/histogram_test.cpp       # 直方图边界、P99/P999
    benchmark/core_contract_test.cpp   # 参数/负载/计数/JSON 合同
    execution/caller_io_drain_test.cpp # 排空状态机；GREEN 与 RED 共用源
    validation/pipeline_counters_test.py # 错误计数/深度的拒绝合同
  integration/
    execution/caller_io_asio_test.cpp  # 真实 Asio context
    rpc/smoke.py                       # bRPC/coro 共享 Echo 用例
    rpc/pipeline_smoke.py              # 多在途/逆序/错字节/超时
    rpc/pipeline_lifecycle.py          # 128 连接反复退出/失败
    rpc/caller_io_smoke.py             # caller owner/TID/drain/重连
  support/
    rpc_process.py                    # 服务启动/READY/停止/client 夹具
  *.py / *.cpp                        # 已迁移项只剩兼容入口；其他项待迁移
```

本轮真正去重的是：

- 从 `pipeline_smoke.py` 抽出 `parse_output/validate/counters` 到生产 `src/rpcbench/validation/native.py`；runner 和测试共用一份契约，校验在 `python -O` 下仍生效。
- 普通 Echo smoke 与 pipeline 共用计数/直方图验收函数 `validate_stats`。
- 普通 Echo、pipeline、lifecycle、caller IO 共用测试进程夹具；不再让一个测试 import 另一个测试的实现。
- CMake/Bazel 注册规范路径。旧脚本名保留单行 include 或 runpy 转发，不复制测试实现，不重复注册。

**相同夹具应合并，不同验证目的不能删。** caller 的纯 drain 状态机、真实 Asio 回调释放、真实 RPC 生命周期分别覆盖不同层；不能因为都涉及 shutdown 就合成一个“全能测试”。同理，strict/bounded/queued 虽有相似 JSON，迟到和 debt 的期望不同，必须保持 profile 的独立负例。

后续去重原则：一个公共 decoder/计数守恒规则只写一套单测，各 profile 只测差异；同一 transport 的 payload/concurrency/等待策略用参数表驱动；测试夹具放 support，生产 validator 放 src；RED 与 GREEN 可共享输入和驱动，但预期必须显式。

## 4. supplemental 源码如何逐步进入 src

| 当前源码 | 建议归位 | 抽取前必须锁住的行为 | 本轮状态 |
|---|---|---|---|
| caller-owned-io/client + drain | transports/coro + execution/caller_owned_io | IO owner、自然排空、退出顺序 | 已迁入，旧路径转发 |
| ds-latency30/pacer、priming；fixed/owner8/queued admission | workload/sdk + execution/admission | global-ID、到达时钟、迟到/debt、完整 cohort | 准入/计划及驱动已迁入，分 profile 测试 |
| capture ABI/core/helper | capture/abi、capture/core、capture/client | ABI 版本、capacity、seal/close、镜像身份 | 采集模块迁入，冻结 ABI/客户端快照保留 |
| POD/perf/scheduler Python 解析 | rpcbench/analysis、rpcbench/validation | 时钟域、样本集合、缺失/歧义拒绝 | 解析与观察器已迁入，延续独立用例 |
| IPC adapters / backoff | transports/ipc、execution/wait | 共享资源生命周期、超时、拷贝与等待策略 | 入口与共享通知已迁入，保留复现路径 |
| parent-dispatch/native-notify | execution/dispatch 下的 opt-in 组件 | task 生命周期、native TLS、flush 与失败回退 | 组件与探针已归位，继续 opt-in |
| build_local/stage_sources | rpcbench/build/source_bundle | 原始/补丁后 SHA、依赖闭包、全新输出目录 | 共享源码绑定工具已迁入，冻结 builder 按原身份保留 |

不建议建立一个几乎所有实验都依赖的 `src/common`。共享能力必须有明确名称和稳定合同。已被 SHA 绑定的历史 snapshot 可以保留在 supplemental；新版本组件进入 src 后，用显式 manifest 记录身份，不宣称旧二进制证据自动覆盖新源码。

## 5. 从需求到验证的开发路径

1. **新增传输/执行策略**：实现进入 `src/transports` 或 `src/execution`，配置选择进入 experiment/runner；保留默认行为，先测资源与失败路径。
2. **新增 SDK profile**：先登记不可变 profile ID、完整输入/输出及迟到/debt 规则，再写参数化 fixture 和拒绝用例；不靠继承放松旧 gate。
3. **修改统计或输出**：改 measurement/reporting/validation，先跑边界单测，再比对固定输入的完整 JSON；最后才跑真实 endpoint smoke。
4. **修改编排/页面**：用已有 raw fixture 测，不为 UI/格式变化重跑长性能矩阵；解析必须记录 schema 和计时窗口。
5. **性能结论**：只有通过当前源码、当前产物的正确性/校准，再做预声明的正式矩阵；功能测试通过不代表性能提升。

基本检查（C++ 构建需工作编译器；真实 RPC 测试按 Linux 环境运行）：

```bash
cmake -S . -B build-core -DRPC_LAB_BUILD_BRPC=OFF -DRPC_LAB_BUILD_CORO=OFF
cmake --build build-core -j 4
ctest --test-dir build-core --output-on-failure
python3 -B tools/check_modules.py test --out results/contracts-new
python3 -O tests/unit/validation/pipeline_counters_test.py
```

原生 endpoint 功能测试仍通过 CMake 的 `RPC_LAB_BUILD_PIPELINE_EXPERIMENT` / `RPC_LAB_BUILD_CALLER_IO_EXPERIMENT` 显式启用。Bazel 运行根包测试可用 `bazel test //:all`，避免递归发现同一目录下 CMake 的外部依赖。发布验收以实际记录为准。

本轮验证摘要见 [2026-11-25 重构验证](benchmark/module-refactor-20261125.json)。旧 11-24 目录审计是历史快照，不代表当前本地仍落后主干。

最终交付必须 rebase 到 RPCBenchmark 最新 origin/master，并在最终提交上完成干净构建、测试与 benchmark 冒烟。完整门槛见 [重构方案第 5 章](REFACTORING.md#5-迁移顺序与完成条件)；已有阶段记录不能代替 rebase 后验收。
