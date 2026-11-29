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

Boost.Interprocess 创建和映射同一个共享对象。写入方建好镜像，另一个通过 exec 启动的进程在不同虚拟地址打开、读取、更新并退出。父进程重新解析镜像，逐行验证 ID、值、长度及所有 payload 字节。更新覆盖 64 位值和 payload 首字节，不改变字段宽度。Boost 两种布局还在中间行追加 16 B。基准按阶段独占共享区域，生产多读写者需要另行定义快照发布、读写协调与进程失效回收。

## 3. 指标与口径

- `image_bytes` 是格式实际占用，包括定义的预留容量、元数据及 padding。`logical_bytes` 只累计两个 64 位字段和原始 payload，不含共享控制区和 mmap 上界。
- 校验打开分别走各格式的校验器。记录新进程首次打开，并在预触页后重复打开同一镜像 256 次，区分库的首次初始化和重复解析成本。随机读通过借用视图取 ID、值、长度和 payload 首尾字节。首次读和完整验证每个字节后的热读分别记录 minor page faults。
- 扫描 64 次 value 列，报告平均每行耗时。完整复制将所有记录和 payload 物化为本地 C++ 对象，含实际分配。
- 小对象矩阵的首次读、预触页后读和原位写各采样 200,000 次，报告单轮 P50/P99/P999。空操作计时作为分辨率参考。热读和写另有不逐次取时间戳的整批循环，用于估算 CPU ns/操作。三轮按格式轮换顺序，汇总取逐轮中位数。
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
  --cpu 16 --out results/shared-layout-new
```

执行器输出逐条原始 JSON、参数、执行时间、Git 和二进制 SHA、汇总 CSV 及运行 manifest。Tiantiyun 验证可用 GCC 11.5，Arrow C++ ELF 和头文件从同一个官方 PyArrow 21.0.0 manylinux 轮包解包，执行代码为 C++。
