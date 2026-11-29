# RFC 0001 可写共享内存小对象布局

待评审（实验已实现并验证） · 2026-11-29 · [RFC Issue #2](https://github.com/CheYulin/RPCBenchmark/issues/2) · [实现 PR #1](https://github.com/CheYulin/RPCBenchmark/pull/1)

## 1. 背景与范围

同机进程传递小对象时，可以发布一份共享内存镜像，由接收进程直接访问。布局选择影响实际占用、校验打开和更新成本。已有 [IPC/RPC 对照](https://yche.me/perf/ipc-rpc-comparison-20261111/index.html) 测量传输链路，本 RFC 聚焦镜像映射之后的操作，以实际镜像 **1 KiB** 为重点，上限 **16 KiB**。

大多数用例是计数器、状态字段或几条带短 payload 的记录。定宽记录含两个 64 位字段 `id` 和 `value`，变长记录在此基础上加 payload。逻辑字节数只计字段与 payload，实际镜像还计入格式头、对齐和预留空间。

## 2. 使用场景与验收目标

| 场景 | 目标与验收 |
|---|---|
| 频繁打开计数器数组或短记录批次 | 独立进程在不同虚拟地址校验打开同一镜像，随机访问结果准确。在约定的小对象配置中，9 个输入的四种布局实际镜像均不超过 1 KiB。 |
| 更新计数器值和已有 payload 字节 | 测量原位写开销，接收进程退出后由原进程重新打开，全量验证 ID、值、长度与 payload。 |
| 给中间记录追加 16 B | 对支持增长的两种 Boost 布局计数后续字节搬移量和改写偏移数，并验证其他记录在追加后仍可读取。 |

## 3. 总体设计

```mermaid
sequenceDiagram
    participant P as 生产进程
    participant M as 共享镜像
    participant C as 独立接收进程
    P->>M: Build 写入镜像并记录实际大小
    P->>C: fork 后 exec 并等待退出
    C->>M: 在不同虚拟地址映射并 Open 校验
    C->>M: Read 和 Scan 后独占执行 Update 或 Grow
    C-->>P: 退出并交回镜像使用权
    P->>M: 重新 Open 并逐条核对全部内容
```

| 边界 | 职责与接口 |
|---|---|
| 布局适配器 | `Build(span, Shape)` 构建镜像并返回实际字节数。`Open(span, Shape)` 校验并建立本进程的 `View`。 |
| 进程内 `View` | `Read(row)` 返回 ID、值及借用的 payload，`Scan()` 扫描 value 列，`Update(row, value, first_byte)` 更新已有字段，`Grow(row)` 返回追加支持情况与搬移量。 |
| 运行和校验 | `rpc_shared_layout` 管理共享对象和进程生命周期。`run_shared_layout_matrix.py` 调度用例并记录命令、回执及汇总。 |

接收进程通过继承的描述符映射同一匿名共享对象，镜像中的引用使用相对地址或偏移。映射地址以及 `View` 中的引用都属于本进程。借用的 payload 依赖映射生命周期，涉及搬移的 `Grow` 后须重新获取记录。[布局接口](../../src/shared_layout/layout.h) · [跨进程入口](../../src/shared_layout/main.cpp)

## 4. 布局选择

| 选择 | 代价与适用条件 |
|---|---|
| Boost 紧凑列式 | 连续 payload 通过 32 位偏移表索引，镜像末尾总共预留 16 B。适合频繁打开和等长更新，增长中间记录会移动后缀并改写偏移。8 条短记录的镜像为 264 B，追加会搬移 29 B 并改写 4 项偏移。 |
| Boost 行式 | 每条记录用相对指针定位 payload 并预留 16 B。在槽内增长只修改当前记录，8 条短记录的镜像为 468 B。两个 Boost 实现均依赖匹配的布局和 ABI。 |
| FlatBuffers | 固定宽度用 `struct` 向量，变长记录用 `table`。适用于需要 schema 和生成访问器的调用方，原位写限于已有字段和等长向量。 |
| Arrow IPC | 用未压缩 IPC 镜像共享列缓冲区，适合复用已打开的视图并批量扫描。字段修改采用实验的独占字节更新协议，Arrow C++ 数组接口仍按不可变语义使用。 |

两种 Boost 布局分别保留，以便用同一输入比较空间与增长成本。生产选型还需带入调用方的打开频率、批大小与更新分布。[Boost 相对指针](https://www.boost.org/doc/libs/1_87_0/doc/html/interprocess/offset_ptr.html) · [FlatBuffers C++](https://flatbuffers.dev/languages/cpp/#direct-memory-access) · [Arrow C++ 数组](https://arrow.apache.org/docs/cpp/arrays.html)

## 5. 配置与验证

[小对象矩阵](../../experiments/shared-memory-layouts-small.json) 定义每个输入的 `rows`、`max_payload`、`max_image_bytes`，实跑时检查镜像大小是否超出上限。按相同逻辑数据和 CPU 资源轮换四种布局，校验打开后的首轮随机读、热读和原位写各采样 20 万次，三轮取逐轮分位数的中位数。测量镜像字节数、校验打开与完整复制的耗时、热读和原位写 P99/P999，以及无逐次计时的批量 CPU 开销。构建使用 Linux `core` profile 并启用 `RPC_LAB_BUILD_SHARED_LAYOUT`。[完整构建和运行命令](../benchmark/shared-memory-layouts.md#4-复现)

`tiantiyun-80c128g` 绑定逻辑 CPU 16 的复验通过 11 项 CTest 和 192 组矩阵，其中 108 组实际镜像在 1 KiB 内，最大镜像为 15,992 B。提交 `520b9b1` 对应的 1 KiB 内热读 P99 为 25–36 ns，P999 为 39–67 ns。该范围用于描述实测数据，比较布局时还要结合计时分辨率和打开开销。[实测报告与首轮图表](https://yche.me/perf/rpcbenchmark-shared-layout-20261129.html) · [复验回执](https://yche.me/perf/assets/rpcbenchmark-shared-layout-20261129/pr-verification.json)

## 6. 集成边界与后续

目前交付可选 CMake 实验目标与矩阵执行器，验证单生产者和单接收者按阶段独占写入。镜像占用按格式自身字节数统计。进程启动、建立映射、页对齐容量、跨进程通知以及 RPC 收发属于其他测量阶段。

生产接入需先确定版本兼容、共享对象所有权、读写同步和进程异常后的回收，再按真实记录分布验证端到端时延与内存预算。并发读写、崩溃恢复和传输层接入留给后续设计。

文档结构采用 DataSystem 概要设计中的背景、目标、场景、模块交互和边界划分，合并为适合本实验的六节。[DataSystem 概要设计模板](https://gitcode.com/openeuler/yuanrong-datasystem/blob/master/.skills/ds-design/templates/overview-design.md)
