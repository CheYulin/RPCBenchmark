# DataSystem coro core 诊断

这组实验使用内存 Echo 核对 DataSystem coro unary 的 owner、调度和生命周期。当前入口在 `experiments/coro-core-component/`，原始说明、编译命令和结果保留在 [冻结记录](frozen/README.md)。

## 按当前路径准备

在 Linux 上从仓库根目录执行。使用匹配的 DataSystem 源码和实际编译命令记录，输出目录须是一个父目录已存在的新路径。依赖和输入哈希见 [实验设计](../../../../experiments/coro-core-component/design.json) 与 [源码身份](https://github.com/CheYulin/RPCBenchmark/blob/6b615b542b83397eb25548c844fe7eb5f270fec4/repro/coro-core-component/source-identities.json)。

```sh
MODULE="$PWD/experiments/coro-core-component"
DS_SOURCE=/path/to/matching-datasystem-source
BUILD=/path/to/new-component-build
python3 -B "$MODULE/stage_sources.py" --datasystem-source "$DS_SOURCE" \
  --core-compile-command /path/to/core-command.json --output "$BUILD"
```

编译命令 JSON 包含 `argv` 和 `cwd`。也可改用 `--compile-commands` 指定包含 `coro_unary.cpp` 的编译数据库。此步骤生成 `compile-flags.json` 和 `component-stage-result.json`。

开启 Bash，在同一 shell 内保留 `MODULE`、`DS_SOURCE` 和 `BUILD` 后执行 [冻结编译配方](frozen/README.md#stage-and-build-on-linux) 的手工构建段。它会切换到 `$BUILD` 编译。在冻结配方内沿用上面的 `MODULE`，以便源码生成 UT 回到实际实验目录。

## 专用变体

- [常驻 parent bthread 调度](parent-dispatch.md) 说明如何在同一个 staging 目录应用独立适配补丁。
- [native notify helper](native-notify/README.md) 说明正负例的构建与生命周期约束。
- [native notify 组件试验](native-notify/component.md) 记录组件对照与归档身份。
