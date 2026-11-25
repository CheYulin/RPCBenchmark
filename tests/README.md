# 开发验证入口

功能模块与完整测试矩阵见 [开发视图](../docs/DEVELOPMENT.md)。

- `unit/`：模块契约，避免真实服务依赖。
- `integration/`：真实 Asio / RPC 生命周期；必须显式提供产物或通过 CTest 运行。
- `support/`：测试专用进程夹具。生产代码禁止依赖这里。
- 根目录中已迁移的旧文件名仅用于兼容旧脚本；CMake/Bazel 只注册规范路径，不能同时 discover 新旧两份入口。
- benchmark 工具与目录工具测试尚在根目录；迁移源码时再迁移对应单测，不为目录一致性重复造测试。

生产结果校验位于 `python/rpcbench/validation`。普通 Echo 与 pipeline 共用计数验收；pipeline/caller IO/lifecycle 保留各自的专有用例。不要合并 GREEN/RED 预期，不要让 skip、0 tests 或缺二进制被当成成功。
