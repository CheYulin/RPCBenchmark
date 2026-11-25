# SDK 离线测试

| 套件 | 验证目的 |
| --- | --- |
| pacing / priming | 绝对时刻到达不受前次完成影响，预热通过后才公布测量 epoch。旧模型须触发指定的语义 RED。 |
| finite-plan | 闭环 caller/arrival 归属、样本选择、容量上限、直方图及合并。 |
| bounded32 / owner8 | 守住各自的迟到和排空约束，覆盖迟到边界、先前中止和所有计划 ID 的留存。 |
| queued8 | FIFO 处理，保留迟到及队列债务数据，并拒绝非法时钟、数据错误和回调异常。 |
| source bundle | 检查输入绑定、隔离复制和构建期间的文件变化。 |

```sh
python3 tests/unit/sdk/run_policy_tests.py --out results/sdk-policy-new --compiler c++
python3 -B tests/unit/sdk/test_source_bundle.py
python3 -B tools/check_modules.py test --module sdk-workloads --out results/sdk-contracts-new
```

C++ 套件在 Linux 上使用假时钟。owner8 和 queued8 由现有构建器按锁定的哈希生成语义 RED。四组 Python 契约还覆盖原始容器、SDK 映射标识、计数、外部进程入口和重复输出路径拒绝。

真实 SDK 测试须记录 SDK/Worker 和公共头文件的身份，并使用隔离的 Worker、日志与端口。READY 后核验进程归属，再发送 GO。收集 Get/Set、字节/计数守恒、退出与清理证据。启用采集的验证还须使用匹配的 ABI2 SDK 和 Worker。
