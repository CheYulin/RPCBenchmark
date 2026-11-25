# SDK workload 和准入协议

此处维护 paced、finite、fixed32 strict/bounded、owner8 和 queued8 驱动及计划源码。执行策略由 `src/execution/admission` 持有。编译时，历史构建器将命名的 driver、计划、准入和采集源文件复制到新目录，使相对头文件和补丁仍按原编译单元解析。

| 入口 | 公共机制及变体 |
| --- | --- |
| `paced_sdk.cpp` | 绝对时间生成的 offered load，调用者预热和有界 FIFO |
| `closed_loop_sdk.cpp` | 每个 caller 完成固定调用次数，使用共享的 `closed_loop_plan.h` |
| `paced_callers_sdk.cpp` / `bounded_callers_sdk.cpp` | 32-owner 到达与验证几何，分别保留 1ms 严格迟到和 bounded 策略 |
| `owner8_callers_sdk.cpp` / `owner8_queued_callers_sdk.cpp` | 八 owner 几何，区分早醒后自旋与 FIFO 排队语义 |

Python 原始容器检查由 `src/rpcbench/validation/sdk/case.py` 实现，几何和 cohort 守恒由 `geometry.py` 实现，profile 显式绑定迟到、队列和启动协议。有限闭环继续使用独立的验证口径。paced 与 finite 构建入口共用 `SourceBundle`，其回执记录快照和输入漂移检查。

旧 C++ 入口路径指向同字节文件，以保留已有的阶段源文件 SHA。固定 owner 的构建脚本和补丁是历史复现输入，owner8、queued 与 coro-core 仍校验这些脚本的 SHA。旧严格到达验证器的原始字节保存在 `supplemental/fixed-owner-sdk-rpc/frozen/validate_fixed_arrival.py`。实验的历史 SHA 和结果文件继续记录当时的实现。新验证器应按当前提交及源码 SHA 记录一份新证据。
