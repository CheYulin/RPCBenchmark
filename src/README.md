# 源码入口

功能划分、依赖图和开发流程见 [开发视图](../docs/DEVELOPMENT.md)。

- `benchmark`：配置、阶段时间与测量统计。
- `workload`：负载语义；当前为 Echo。
- `execution`：调用者/IO 执行与排空策略。
- `transports`：传输适配及当前应用入口。
- `runtime`：进程退出等运行期能力。
- `reporting`：输出协议。
- `rpcbench/validation`：Python 生产结果契约，runner 与测试共同使用。

根目录的 `lab.*`、`brpc.cpp`、`coro.cpp`、`coro_pipeline.cpp` 为旧脚本兼容入口。规范 CMake/Bazel 构建直接使用模块源；不要把 `lab.cpp` 与模块实现重复链接。
