# API 兼容策略

本仓库没有对外 HTTP API，`rules.example.v0.3.json` 的 `API-COMPAT-002` 是给下游项目复用的模板，不是本仓库的自检项。

真正的事实 API 是**校验器的输出契约**——CI 与 agent 都按它写解析：

| 面 | 稳定承诺 |
|---|---|
| 退出码 | `0` = 无 error；`1` = 有 error；`2` = 参数/规则文件错误 |
| `--json` 顶层字段 | `tool` / `tool_version` / `contract` / `run_mode` / `result` / `counts` / `issues` / `scope` |
| issue 字段 | `code` / `severity` / `path` / `pointer` / `message` / `fix` / `doc` |
| 错误码 | `AIPC-{E|W}-{DOMAIN}-{NNN}`；**码只增不改**，语义变化必须换新码 |
| 错误码文案 | `message` 可改，`code` 不可改；解析方禁止匹配 message |

破坏性改动（删字段、改枚举、改退出码语义）必须提升 `TOOL_VERSION` 次版本并在 `CHANGELOG` 里写迁移方式。
