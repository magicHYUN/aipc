# 安全策略

本仓库只包含**校验逻辑与文档**，不运行服务、不持有凭证。安全面只有两处：

## 1. 校验器被绕过

AIPC 的威胁模型是“AI 为了过检查而伪造声明”，不是外部攻击者。所以绕过方式通常长得像合规：

- 把 `results` 从 `pass` 改成 `partial` 让 `SEM-002` 不触发；
- `evidence` 填一个格式正确但无关的 sha256；
- 扩 `limits` 让 `BUDGET-001` 不触发；
- `--assume-human-review` 只在 CI 用，本地却按 `ai_autonomous` 跑。

**这些都不算漏洞，算使用问题**，靠评审与 CI 的 `--strict` 兜。真正的漏洞是：同一份契约在校验器与 `git_context.py` 中得出矛盾结论、`test_map.py` 把 skip 当通过、schema 子集引擎漏检必填字段。发现这类问题请开 issue，附最小可复现 JSON。

## 2. 提交里夹带密钥

`rules.core.v0.3.json` 的 `SEC-011` 是硬规则：出现 `api_key=...`、`-----BEGIN ... PRIVATE KEY-----`、`.env` 内容即失败。仓库本身不含密钥；如果你的下游项目复用这套规则，把 `SEC-011` 接到 pre-commit 或 CI 的 grep 步骤上，别只写在契约里。

## 3. 发布用的临时令牌

用细粒度 PAT 走 REST API 发布时，权限按需给到最小，并且**发完即撤**：

| 权限 | 级别 | 用途 |
|---|---|---|
| `Administration` | Read and write | 创建仓库 |
| `Contents` | Read and write | blob / tree / commit / Release |
| `Workflows` | Read and write | 仓库里含 `.github/workflows/` 时必需，否则建 tree 一律 403 |

- 作用域选 `All repositories`（新仓库在 token 创建之后才出现，选 `Only select repositories` 会漏）；
- 有效期给最短，发布完在 Settings → Developer settings → Fine-grained tokens 里直接 Delete，不要只靠过期；
- 令牌不要贴进 issue、commit message、脚本参数或日志，通过环境变量传入（`$env:AIPC_GH_TOKEN`），进程结束即失效；
- 令牌一旦出现在聊天记录或截图里，视同已泄露，先撤销再补发。

## 报告方式

开 issue 并在标题加 `[security]`。不要在公开 issue 里贴真实令牌，贴脱敏后的片段。
