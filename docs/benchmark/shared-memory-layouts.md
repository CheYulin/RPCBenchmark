# 可写共享内存布局对比

## 1. 数据结构与选型

目标是让进程映射同一份数据后直接读字段，并能受控更新。计数器包含两个 64 位字段，变长记录再加一段 payload。小对象矩阵覆盖单条记录、多个短记录和计数器数组。多行记录的 payload 在 1 B 至配置上限间变化，单条记录取指定长度。按行号定位，ID 保持稳定。

| 方案 | 访问方式与更新边界 |
|---|---|
| Boost 行式相对指针 | 行内保存 ID 和计数，变长数据通过 `offset_ptr` 定位。每行预留 16 B，槽内增长只改该条记录。共享 C++ 布局需匹配 ABI。[Boost 相对指针](https://www.boost.org/doc/libs/1_87_0/doc/html/interprocess/offset_ptr.html) |
| Boost 紧凑列式 | 独立 ID 列、计数列、`uint32` 偏移表和连续 payload。缓冲区尾部预留 16 B，非尾记录增长要移动后续字节并调整偏移。 |
| Apache Arrow IPC | 未压缩 IPC 文件提供列缓冲区，校验打开解析 schema 和 batch 元数据。实验只在独占期写入 mmap 中已存在的字段字节。Arrow C++ 数组公开语义为不可变，常规增长适合由写入方发布新批次。[列格式](https://arrow.apache.org/docs/format/Columnar.html) · [C++ 数组](https://arrow.apache.org/docs/cpp/arrays.html) · [IPC](https://arrow.apache.org/docs/cpp/ipc.html) |
| FlatBuffers | 固定宽度用 struct 向量，变长记录用 table 向量。生成可写访问器并保留可写字段。普通原位更新保持已有字段和向量长度。[C++ 访问与修改](https://flatbuffers.dev/languages/cpp/#direct-memory-access) |
| Cap’n Proto | 非 packed 消息支持 mmap 直接读。公开 C++ API 的常规 mmap 用途是读取，更新与增长由写入方构造和发布新消息。[mmap 说明](https://capnproto.org/cxx.html#using-mmap) |
| SBE、FlexBuffers | SBE 的固定字段 flyweight 适合协议式记录布局，变长字段与重复组依序遍历。FlexBuffers 支持自描述布局，原位更新受现有宽度或长度约束。[SBE C++](https://github.com/aeron-io/simple-binary-encoding/wiki/Cpp-User-Guide) · [FlexBuffers C++](https://github.com/google/flatbuffers/blob/master/include/flatbuffers/flexbuffers.h) |

实测前四种。Arrow C Data Interface 的视图含进程内指针和回调，跨进程共享的是缓冲区和偏移，视图在各进程中打开。[C Data Interface](https://arrow.apache.org/docs/format/CDataInterface.html)

## 2. 修改协议与正确性

写入方用 Linux `memfd_create` 创建匿名共享对象并建好镜像。接收进程从 exec 继承的描述符重新映射，在不同虚拟地址打开、读取、更新并退出。进程组被终止时，内核回收描述符和映射。父进程重新解析镜像，逐行验证 ID、值、长度及所有 payload 字节。更新覆盖 64 位值和 payload 首字节，不改变字段宽度。Boost 两种布局还在中间行追加 16 B。基准按阶段独占共享区域，生产多读写者需要另行定义快照发布、读写协调与进程失效回收。

## 3. 指标与口径

- `image_bytes` 是格式实际占用，包括定义的预留容量、元数据及 padding。`logical_bytes` 只累计两个 64 位字段和原始 payload。两者均不计测试进程的共享控制区和 mmap 的页对齐容量。
- 打开按各实现的校验路径计时，从镜像已经映射开始。记录新进程首次打开，并在预触页后重复打开同一镜像 256 次，每次读取一个值并释放视图。随机读通过借用视图取 ID、值、长度和 payload 首尾字节。`initial_lookup` 是校验打开后的首轮随机读，历史回执使用 `first_lookup`。各格式的打开路径会触页，首轮也包含重复访问。首轮与完整验证每个字节后的热读分别记录 minor page faults。
- 扫描 64 次 value 列，报告平均每行耗时。完整复制将所有记录和 payload 物化为本地 C++ 对象，含实际分配。
- 小对象矩阵的首轮随机读、预触页后读和原位写各采样 200,000 次，报告单轮 P50/P99/P999。空操作计时作为分辨率参考。热读和写另有不逐次取时间戳的整批循环，用于估算 CPU ns/操作。三轮按格式轮换顺序，汇总取逐轮中位数。
- 变长追加记录耗时、已搬移字节和重写偏移项。Arrow 和 FlatBuffers 的本次实现只测定宽写和等长修改，增长单元格留空。

## 4. 复现

小对象配置 `experiments/shared-memory-layouts-small.json` 为每组约定实际镜像字节上限，其中九组要求四种格式均在 1 KiB 内。大规模对照保留在 `experiments/shared-memory-layouts.json`。可选目标 `rpc_shared_layout` 使用 Linux、C++20、Boost 1.87.0、Arrow C++ 21.0.0、FlatBuffers 25.2.10 和匹配的 `flatc`。

```bash
./build.sh --profile core -B build/shared-layout -r -j 6 \
  --boost-headers /deps/boost_1_87_0 \
  --cmake-arg=-DRPC_LAB_BUILD_SHARED_LAYOUT=ON \
  --cmake-arg=-DRPC_LAB_ARROW_INCLUDE=/deps/pyarrow/include \
  --cmake-arg=-DRPC_LAB_ARROW_LIBRARY=/deps/pyarrow/libarrow.so.2100 \
  --cmake-arg=-DRPC_LAB_FLATBUFFERS_INCLUDE=/deps/flatbuffers/include \
  --cmake-arg=-DRPC_LAB_FLATC=/deps/flatc
ctest --test-dir build/shared-layout -L '^shared-layout$' --output-on-failure --no-tests=error
python3 tools/run_shared_layout_matrix.py --binary build/shared-layout/rpc_shared_layout \
  --config experiments/shared-memory-layouts-small.json \
  --cpu 16 --dependencies build/shared-layout/build-receipt.json \
  --out results/shared-layout-new
```

传入构建回执时，执行器先核对成功状态、干净的源码版本和受测二进制 SHA256。省略回执时，输出仅记录 runner 的 Git 版本和实测二进制摘要，二进制源码版本为空。执行器输出逐条原始 JSON、参数、执行时间、Git 和二进制 SHA、汇总 CSV 及运行 manifest。Tiantiyun 验证可用 GCC 11.5，Arrow C++ ELF 和头文件从同一个官方 PyArrow 21.0.0 manylinux 轮包解包，执行代码为 C++。

## 5. 1 KiB 为主的实测结果

在 `tiantiyun-80c128g` 上绑定逻辑 CPU 16，针对同一份逻辑数据测四种格式。16 个输入、四种格式、三轮共 **192 组**，其中九个输入的 **108 组实际镜像小于等于 1 KiB**，最大镜像 15,992 B。全部通过跨进程映射和写后回读。Linux core 构建与 11 项 CTest 通过，其中 8 项覆盖四种格式的定宽和变长记录。本地 373 项离线契约测试通过。[实验回执](shared-memory-layouts-20261129/verification.json) · [完整数据](shared-memory-layouts-20261129/summary.csv)

![四种布局的镜像大小、重复打开及热读写尾延迟](shared-memory-layouts-20261129/tail-latency.png)

实际镜像字节数随数据结构变化。即使两种输入都有 1,024 B 逻辑数据，64 条定宽计数器与一条变长记录的格式开销仍有差别。

| 输入 | 逻辑 B | Boost 行式 B | Boost 列式 B | Arrow IPC B | FlatBuffers B |
|---|---:|---:|---:|---:|---:|
| 1 条计数器 | 16 | 32 | 32 | 618 | 48 |
| 26 条计数器 | 416 | 432 | 432 | 1,018 | 448 |
| 8 条短记录，payload ≤16 B | 196 | 468 | 264 | 1,002 | 408 |
| 64 条计数器 | 1,024 | 1,040 | 1,040 | 1,626 | 1,056 |
| 1 条记录，payload 1,008 B | 1,024 | 1,072 | 1,064 | 1,794 | 1,088 |
| 960 条计数器 | 15,360 | 15,376 | 15,376 | 15,962 | 15,392 |
| 144 条记录，payload ≤128 B | 11,368 | 15,992 | 11,980 | 12,714 | 14,232 |

8 条短记录均在 1 KiB 预算内。延迟为逐轮分位数的中位数，CPU 开销来自无逐次取时间戳的批量循环。

| 布局 | 热读 P99 / P999（ns） | 原位写 P99 / P999（ns） | 读 / 写 CPU（ns/操作） | 首次 / 重复打开（µs/镜像） | 完整复制（µs/镜像） |
|---|---:|---:|---:|---:|---:|
| Boost 行式 | 29 / 43 | 36 / 47 | 3.8 / 10.1 | 0.50 / 0.061 | 0.67 |
| Boost 列式 | 27 / 41 | 31 / 42 | 4.7 / 9.7 | 0.67 / 0.064 | 0.59 |
| Arrow IPC | 28 / 43 | 31 / 35 | 4.6 / 10.1 | 271 / 9.26 | 0.41 |
| FlatBuffers | 35 / 50 | 37 / 49 | 6.5 / 11.0 | 4.02 / 0.130 | 0.73 |

1 KiB 内热读 P99 为 25–36 ns、P999 为 39–52 ns。空操作计时中位数为 18–20 ns，热读未观察到 minor faults。纳秒级小差异结合批量 CPU 数据看，单独用来排序容易受计时开销影响。频繁打开小对象时，解析开销远大于单字段读取。Arrow 已打开后读写字段与 Boost 接近，960 条计数器扫单列为 0.25 ns/行，Boost 列式为 0.31 ns/行，FlatBuffers 为 0.26 ns/行。

在第 5 条短记录末尾追加 16 B，Boost 行式占用预留槽，原有 8 条记录无需搬移或改偏移。Boost 列式搬移后续 29 B、重写 4 项偏移。到 144 条记录时，Boost 列式追加要搬移 4,523 B、重写 72 项偏移，保存的镜像比行式少 4,012 B。每轮只做一次追加，这组验证主要看搬移量和偏移数量。

同一应用内部的频繁打开和等长更新优先用 Boost 紧凑列式。payload 经常在预留容量内增长时用 Boost 行式。需要 schema 和生成的原位更新接口时可用 FlatBuffers。Arrow IPC 适合以批为单位交付给列式计算工具，并在打开后复用视图。这里的 Arrow 写入是实验中的独占字节更新协议。[FlatBuffers 可写访问器](https://flatbuffers.dev/languages/cpp/#direct-memory-access) · [Arrow C++ 数组](https://arrow.apache.org/docs/cpp/arrays.html)

验证源码为 `7f926130f1dc0e77c26797c6bc1945213d49b25b`，运行标识 `22dc94f1a2454905bf63481480641566`。原始 JSON、构建和测试日志位于 `tiantiyun-80c128g:/opt/rpcbench-shared-layout-7f92613.9CsSEI`，本地副本在 `results/shared-layout-7f92613/`。

### 1 KiB 内的跨进程组合负载

`rpc_shared_layout_workload` 从已准备好的原生记录生成镜像。生产者和 worker 在不同虚拟地址映射同一个匿名共享区，用 Unix socket 交换请求和完成信号。发送方在收到完成信号后回读，核对记录 ID、值、payload 和索引。端到端从生产者开始序列化到收到完成信号，回读另计。每笔请求使用同一主机的单调时钟记录发布、请求交接、worker 执行和响应交接四段，逐笔校验四段之和。两段交接包含 socket 调用、唤醒和等待。空握手使用相同报文和绑核配置。双端 CPU 统计包含计时、握手和回读检查。

- **顺序容器**使用 6 条短记录，每条含 64 位 ID、64 位 value 和最多 16 B payload。依次编码、校验打开、物化为固定大小的原生记录、遍历 ID/value/全部 payload 字节、原位更新全部 value，再追加到 8 条。紧凑 vector 和索引链表从 7 个预留槽开始，分别计一次预留槽追加和一次满容量扩容追加。四种既有格式用第二个缓冲区重建 8 条记录镜像。
- **键值容器**使用相同的 16 个 64 位键值对。对照有序数组、32 桶内联开放寻址和密集记录数组加 32 个单字节索引槽。每次处理完整编码和物化、初遍历、32 次查找（16 次命中）、16 次更新、32 对连续插入与删除、最终遍历。插删保持活动规模在 16 和 17 之间。
- **两条独立读路径**使用重建前的相同数据，每笔重新打开镜像。`direct` 从打开开始，直接在视图上处理完整对象。`owned` 从打开开始，先物化到固定大小的原生记录，再处理物化记录。两条路径均在处理完成停表，返回后校验结果。组合负载中的阶段耗时继续单独记录。
- **空间边界**。初始和最终单镜像各受 1,024 B 硬限制。共享镜像峰值累计同时存活的发布镜像。编码临时峰值分别统计首次编码和重建，Arrow 记录传入其列构建、IPC 写入和成品输出的内存池最大在用字节，FlatBuffers 记录 builder 分配器中同时存活的容量。共享加编码缓冲上界按阶段求最大值，口径截至已计的缓冲区。映射请求长度和各进程峰值 RSS 各自另列。

按本页的依赖和构建命令启用共享布局目标。使用匹配的构建回执，从干净 checkout 运行。

```bash
python3 -B tools/run_shared_layout_workloads.py \
  --binary build/shared-layout/rpc_shared_layout_workload \
  --dependencies build/shared-layout/build-receipt.json \
  --cpus 16 17 --samples 50000 --rounds 5 --out results/shared-layout-workloads-new
```

预热 256 次后每轮取 50,000 个对象样本，重复 5 轮。报告为逐轮 P50、P99 和 P999 的中位数，同时保留 P99 的轮间范围。每个组合负载和读路径直接计时。交接占比按每轮端到端最慢 1% 的同一组请求求耗时比例，再取轮间中位数。阶段分位数分别统计。

当前复跑见 [阶段分位数、交接占比与空间、CPU 数据](shared-memory-workloads-20261130-timing/summary.csv) 和 [受测版本与摘要回执](shared-memory-workloads-20261130-timing/verification.json)。[初版组合负载](shared-memory-workloads-20261130/summary.csv)保留原计时口径。
