# 反例与演示说明
JSON 不支持注释，故模式差异在此说明。
| 文件 | run_mode | 期望行为 | 触发的码 |
|---|---|---|---|
| `bad‑uuid.json` | ai_autonomous | 硬阻断 | `AIPC‑E‑SCHEMA‑001` |
| `bad‑breaking‑no‑human.json` | **human_review** | 硬阻断 | `AIPC‑E‑SEM‑001` + `AIPC‑E‑SEM‑003` |
| `bad‑unregistered‑rule.json` | ai_autonomous | 硬阻断 | `AIPC‑E‑RULE‑001`（安全层，永不降级） |
| `bad‑revert‑no‑command.json` | ai_autonomous | 硬阻断 | `AIPC‑E‑SEM‑004`（安全层，永不降级） |
| `demo/ai‑autonomous‑breaking‑warning.json` | ai_autonomous | **仅警告，不阻断** | `AIPC‑W‑SEM‑*`（退出码 0） |

## 为什么 bad‑breaking‑no‑human 要显式写 human_review
该反例的语义是“破坏性变更缺少人工批准”。在 `ai_autonomous` 模式下，人工批准不再是强制项，此文件若保持默认模式就不会被阻断，“反例”身份失效。显式声明 `run_mode: human_review` 后：
- `--demo` 框架主体不用改，它仍然期望此文件被拦截；
- 模式差异由 `demo/ai‑autonomous‑breaking‑warning.json` 对照演示；
- 回归覆盖“两种模式下 breaking 的行为差异”，比单一反例更强。

## 安全层不受 run_mode 影响
`AIPC‑E‑SCHEMA‑*`、`AIPC‑E‑GIT‑000..004`、`AIPC‑E‑RULE‑001`、`AIPC‑E‑SEM‑002`、`AIPC‑E‑SEM‑004` 在所有模式下都是硬阻断，不因 `ai_autonomous` 降级。
