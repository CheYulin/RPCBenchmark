# RPCBenchmark 代码规范

## C/C++ 格式

仓库根目录的 [`.clang-format`](../.clang-format) 与 DataSystem 配置逐字一致。使用 4 空格缩进、120 列上限，函数定义的左花括号另起一行，指针和引用符号靠变量名。配置保留 `#include` 顺序。命令检查 `src/` 与 `tests/` 中由 Git 跟踪的 C/C++ 源文件、头文件及 `.inc`，涵盖 BPF C。[`.clang-format-ignore`](../.clang-format-ignore) 排除历史复现材料和复现实验锁定哈希的源码目标。

在仓库根目录执行。用 `clang-format` 23.1.5 验证过这套配置，命令通过 `PATH` 选择格式化工具。

```bash
clang-format --version

git ls-files -z -- 'src/*.[ch]' 'src/*.[ch]pp' 'src/*.inc' \
  'tests/*.[ch]' 'tests/*.[ch]pp' 'tests/*.inc' |
  xargs -0 clang-format --style=file --dry-run --Werror
```

修复时将同一命令中的 `--dry-run --Werror` 换成 `-i`，日常开发可以直接传入本次改动的文件。批量调整格式时单独提交，便于核对功能差异。复核冻结材料及锁定源码字节时，运行 `PYTHONPATH=python python3 -B -m rpcbench.build.check_reproduction --check-alias-bytes`。

## 编写与检视

- C++ 新代码沿用所在模块的命名，类型和新增公开方法优先用 `UpperCamelCase`，命名常量用 `kCamelCase`。Shell 和 Python 局部变量用 `snake_case`，Shell 共享环境和只读路径用 `UPPER_SNAKE_CASE`。已有 ABI、CLI 和配置字段遵守原契约。
- 按对应头文件、标准库、第三方库、本仓头文件分组组织 `#include`，并保持有依赖的包含顺序。用短英文注释说明代码看不出的约束，例如缓冲区所有权、内存序或锁顺序。函数超过约 50 行时检查能否按单一职责拆分。为超时、批大小、协议值等赋予包含工程含义的名字，并在配置和诊断输出中写清单位。
- 用 RAII 管理资源。对共享对象、异步回调、线程和进程，写清所有权、生命周期、同步和退出边界。热点改动核对分配、拷贝、锁、系统调用和日志，按相同输入与 CPU 预算验收。[开发约定](../agent.md) · [开发视图](DEVELOPMENT.md)

## 来源

格式配置与工程规则来自 openYuanrong DataSystem 的 `691515644560a7f09e491acd3828e146cc4f656c`。本页将命名、注释、热路径与复验要点落到 RPCBenchmark 的目录和验证流程。[.clang-format](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.clang-format) · [工程原则](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.repo_context/modules/overview/engineering-principles.md) · [PR 检视清单](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.repo_context/playbooks/reviews/pr-review-checklist.md) · [中文 PR 模板](https://gitcode.com/openeuler/yuanrong-datasystem/blob/691515644560a7f09e491acd3828e146cc4f656c/.gitee/PULL_REQUEST_TEMPLATE/PULL_REQUEST_TEMPLATE.zh-cn.md)
