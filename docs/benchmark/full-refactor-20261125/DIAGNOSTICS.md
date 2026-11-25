# 核心诊断与 server marker 验证

可维护实现已按执行、传输、运行时和报告归位。固定版本的补丁、变体生成和外部构建配方仍在原实验目录，旧源码入口通过相对链接读取同一份字节。

| 归属 | 代码 |
|---|---|
| `src/execution/dispatch` | parent-dispatch 与 native-notify-batch 的执行逻辑 |
| `src/transports/coro/diagnostics` | DataSystem coro 探针、server 入口和带计数的 notify 诊断变体 |
| `src/runtime/diagnostics` | 独立 bthread 初始化顺序探针 |
| `src/reporting/diagnostics` | 私有请求序号和 server phase 协议 |
| `tests/integration/execution`、`tests/unit/reporting` | 执行诊断语义和 marker seam |

逐字节核对 35 个冻结源码、补丁、测试及证据文件，检查 18 条源码链接与 28 个清单指纹。server marker 的 seam 是冻结候选文件中的唯一精确片段。fixed-owner staging 已实际应用 helper 补丁，新目录中的 plan 与 capture 产物哈希符合源锁。单独的诊断 notify 变体增加 flush 计数，原实现与诊断变体继续各自按现有哈希生成。 [源码审计](diagnostic-source-audit.json)

## 已运行的验证

| 类型和套件 | 目的 | 结果 |
|---|---|---|
| UT server marker | 检查 admitted request 的序号与阶段、失败提交、异常路径、并发和饱和。关闭分支检查原业务路径与诊断符号 | tiantiyun GCC 11.5。规范和兼容入口均 7 项启用检查、1 项关闭检查通过。输出一致，关闭后二进制无请求计数器和 marker 函数 |
| ST standalone bthread | 用真实 bRPC 库初始化 Channel、启动和回收 bthread，核对进程内配置调用。每个模式使用独立新进程 | 两个入口构建成功，4 次运行 exit 0。early8 的初始/最终配置为 9/8，late8 为 9/9，late setter 返回 1。回调完成数分别为 8、9，按该产物记录 |
| Source staging | 检查 frozen patch 能应用且 plan/ABI 身份可追溯 | 本地通过，记录源 SHA。完整组件的 core 生成依赖外部 DataSystem 文件 |

远端原始证据在 `tiantiyun-80c128g:/opt/rpc-full-refactor-20261125/diagnostics-W2HIJU`。独立 bRPC 诊断前两次因头文件路径不全在编译阶段退出，复用同一 CMake bRPC 安装及依赖 sysroot 后通过。独立进程的内存映射保存在远端私有目录。 [诊断运行记录](diagnostic-runtime.json)

## 外部组件待验证

- Core 变体生成 UT 需要原始 `coro_unary.cpp` 的 SHA256 `23bb0057…`。完整组件 staging 同时需要 `coro_unary.h` 的 SHA256 `91d46287…`、匹配的编译记录、DataSystem SDK 和其依赖闭包。
- parent-dispatch 与 native-notify 的语义负例需要匹配的 DataSystem `bthread_utils.h`、补丁后的 YLT/Asio 及 bRPC。closed/core/notify 的 CLI 和组件测试需要新编译的对应二进制。过去的 private receipts 继续绑定原产物。
- marker 完整 Worker 翻译单元启用分支使用 GNU C++15+ 及同一 DataSystem 构建闭包。另有初始化 patch 的 SDK/Worker 两端检查、实际选中代码和观察器校准待跑。当前 standalone 数据用于说明本机 bthread 配置行为，性能矩阵和 SDK/Worker 比较另行验收。
