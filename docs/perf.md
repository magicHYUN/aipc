# 性能

`PERF-003`（热路径不得引入 O(n^2) 以上复杂度）同样是给下游复用的规则。本仓库的性能事实只有一条：**校验必须是常数级文件 IO，不联网、不装包**。

现状基线（Windows 11 + Python 3.13，本机实测，非承诺）：

| 操作 | 量级 |
|---|---|
| 单份契约静态校验 | 30–60 ms |
| `--demo`（2 正例 + 9 反例 + 1 演示 + strict） | < 1 s |
| `git_context.py --self-test`（16 例，无真实 git） | < 100 ms |

设计约束，改代码时别破：

- 不引入网络请求、不拉远程 schema；
- 不做全仓文件遍历，只看 `target.files` 与 diff；
- `walk_schema` 只实现 schema 用到的那几个关键字，不做通用 JSON Schema 引擎。

如果哪天需要校验上千个文件的仓库，先量 `git_context.py` 的 diff 解析，而不是先上缓存。
