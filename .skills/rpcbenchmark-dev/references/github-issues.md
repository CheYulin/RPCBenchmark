# RPCBenchmark GitHub Issue

先搜索本仓现有 Issue，范围一致时继续用原 Issue。新能力和设计变更用 RFC，现有行为偏离预期时用缺陷报告。标题写清模块、场景和待解决的问题。发布前移除凭据、内网地址和业务数据。仓库已有对应标签时可用 `RFC` 或 `bug`。[DataSystem RFC Issue](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.gitee/ISSUE_TEMPLATE/004-RFC.yml) · [DataSystem 缺陷 Issue](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.gitee/ISSUE_TEMPLATE/001-bug-report.yml)

## RFC 提案

标题格式为 `[RFC] 模块与提案目标`。有设计文档时，在 Issue 和 [RFC 文档](rfc-template.md) 中互相链接。需要讨论的取舍、反馈时间和相关方可写在关联部分。

```markdown
## 背景与目标

说明现状、使用场景与可观察的预期收益，给出相关代码或已有测量。

## 建议方案与接口影响

说明关键机制和选择理由，列出受影响的模块、API、CLI 或配置字段。注明新增、变更和兼容方式。

## 测试与验收

列出验证入口和通过条件。涉及性能时记录基线和共同输入、资源预算、统计口径与目标。

## 关联与待讨论事项

按需附设计文档、现有 Issue、实验报告和希望获得反馈的决策。
```

## 缺陷报告

标题格式为 `[Bug] 模块在触发场景下的异常`。涉及回归时尽量给出最后正常版本和首次异常版本。

```markdown
## 版本与运行环境

记录提交 SHA、操作系统和 CPU 架构，以及相关构建模式、依赖版本和运行预设。

## 问题现象与最小复现

按执行顺序给出命令、配置、输入和实际输出。标明触发频率，有证据时附脱敏的错误码、关键日志或运行回执。

## 期望结果与修复验收

写明相同步骤应得到的结果，以及能覆盖该场景的回归检查。

## 关联与补充信息

按需附正常版本、相关 Issue、PR、已有证据或临时规避方法。
```

PR 关联和关闭方式见 [GitHub PR 流程](github-pr.md#提交前)。
