# 实验复现材料

这里保存冻结源码、补丁、专用脚本及原始证据。按实验领域查阅 [复现指南](../docs/reproduction/README.md)，旧路径和文件哈希见 [迁移清单](relocation.json)。

锁定的历史 C/C++ 字节保存在 `frozen-sources/<SHA256>.source`。旧文件名通过软链接读取对应归档，运行命令可以沿用。`check_reproduction` 核验链接目标和字节摘要，活跃源码可独立使用仓库格式规范。
