# GitHub 行内评论

1. 读取当前 PR 元数据、完整 patch 与行内线程，包含已解决线程。对比发现的触发条件与影响，跳过已有问题。若旧讨论需要补充实测，按当前授权在原线程回复。
2. 用 GitHub patch 的 hunk 确认可评论行。新增或保留行使用 `RIGHT`，删除行使用 `LEFT`。`line` 是对应文件的行号。发布前核对 PR 仍开放且 head 未变，变化时更新差异并重新定位。
3. 用当前 PR 的语言按下方模板起草。引用真实代码行为和脱敏证据。无法定位到改动行的发现放在本地报告。
4. 有发布授权时，优先用 GitHub 连接器的 `add_review_to_pr` 提交 `COMMENT` review。传入审核过的 `commit_id` 和每条评论的 `path`、`line`、`side`、`body`。review 正文只放提交所需的简短说明，详细结论用行内评论。修改自己已发的评论时用 `update_review_comment` 更新原评论 ID，保留原线程。已有登录的 GitHub CLI 可用下述等价 API。没有发现时不发送 review。
5. 发布后重新读取线程，核对评论的内容、路径和行号并保存链接。若响应中断，先查已发出的评论，再补发缺失项。凭据、权限或锚点阻塞时，在本地报告中保留发现并注明发布结果。

准备好包含 `commit_id`、`event: "COMMENT"`、`body`、`comments` 的 JSON 文件。每个 `comments` 元素包含 `path`、`line`、`side`、`body`。用已认证的 CLI 发送。[GitHub 创建 PR 审查](https://docs.github.com/en/rest/pulls/reviews#create-a-review)

```bash
gh api --method POST "repos/$repo/pulls/$pr_number/reviews" --input "$review_file"
```

## 评论模板

沿用 DataSystem 的严重度和类型标题。RPCBenchmark 在标题内保留 P 级，便于排序。类型按问题选择正确性、构建、兼容性、安全、性能、设计、文档或测试。[DataSystem 评论格式](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.skills/ds-pr-review/scripts/comment_formatter.py)

| 等级 | 标签 | 评估依据 |
| --- | --- | --- |
| P0 | 严重 | 可用凭据暴露、大范围不可用或不可恢复的数据损坏。 |
| P1 | 严重 | 明确破坏核心正确性、作业隔离、数据安全或可用性，影响可延伸到其他请求或作业。 |
| P2 | 警告 | 触发条件明确的功能、兼容性、验证或运维问题，有局部恢复途径。 |
| P3 | 建议 | 低风险的可维护性或可读性改进，按审查范围决定是否发布。 |

```markdown
**[P2 警告][正确性] 指向改动的短标题**

**证据**

引用改动行、相关调用方或可复现的结果。

**问题**

写明触发条件，以及当前行为在哪里偏离预期。

**影响**

说明受影响的用户、作业、数据或证据范围。

**修改建议**

指出要改的入口、字段或状态转换，写明期望行为。必要时附短代码示例。

**验证**

给出回归条件和可断言的结果。实际已执行的验证写明结果，建议新增的用例写明预期。
```
