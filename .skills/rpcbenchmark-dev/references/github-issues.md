# RPCBenchmark GitHub Issue

先搜索本仓现有 Issue，范围一致时继续用原 Issue。新能力和设计变更用 RFC，现有行为偏离预期时用缺陷报告。标题写清模块、场景和问题。发布前移除凭据、内网地址和业务数据。[DataSystem RFC Issue](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.gitee/ISSUE_TEMPLATE/004-RFC.yml) · [DataSystem 缺陷 Issue](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.gitee/ISSUE_TEMPLATE/001-bug-report.yml)

网页创建时选择仓库的 [RFC 表单](../../../.github/ISSUE_TEMPLATE/rfc.yml) 或 [缺陷表单](../../../.github/ISSUE_TEMPLATE/bug-report.yml)。通过 CLI 或 GitHub 连接器起草正文时，使用下面同名字段。已有设计文档时，与对应 Issue 互相链接。PR 的关联与关闭方式见 [GitHub PR 流程](github-pr.md#提交前)。

## RFC 提案

标题使用 `[RFC]: 模块与提案目标`。背景与目标、建议方案和测试验证是主要字段。按需补充接口影响和反馈事项。

```markdown
## 背景与目标

说明现状、使用场景与可观察的预期收益，给出相关代码或已有测量。

## 建议方案

说明关键机制、考虑过的方案和取舍。

## 对外接口与兼容性

列出受影响的 API、CLI、配置或数据格式，以及兼容和迁移方式。

## 测试验证

列出验证入口和通过条件。涉及性能时记录基线、共同输入、资源预算和统计口径。

## 关联与反馈

按需附设计文档、关联 Issue/PR、实验报告和希望获得反馈的决策。
```

## 缺陷报告

标题使用 `[Bug] 模块在触发场景下的异常`，可使用仓库的 `bug` 标签。回归问题尽量给出最后正常版本和首次异常版本。日志与证据、关联与补充信息按需填写。

```markdown
## 版本

记录提交 SHA 或版本号。

## 运行环境

记录操作系统和 CPU 架构，以及相关构建模式、依赖版本和运行预设。

## 问题现象

描述触发条件、实际行为、影响范围和出现频率。

## 最小复现

按顺序列出可以执行的命令、配置、输入和步骤。

## 期望结果

写明相同步骤下的正确结果和修复验收条件。

## 日志与证据

附脱敏的错误码、关键日志、测试结果或运行回执。

## 关联与补充信息

按需附相关 Issue、PR、版本回归范围或临时规避方法。
```
