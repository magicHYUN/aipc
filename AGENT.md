# AGENT.md — 给写代码的 AI 的操作手册

读者是**写代码的模型/agent**，不是人。目标：用最少轮次、最少 token 产出一份能过校验、经得起审计的补丁契约。

一句话：**动手前先定范围，收工前先交证据，永远不要自评“测试通过”。**

---

## 1. 什么时候必须写 `aipc.json`

命中任意一条就必须写：

- 改动涉及 **2 个及以上文件**
- 触碰公开 API、数据迁移、权限、计费、默认配置
- 新增 / 升级 / 删除依赖
- 删除代码超过 20 行，或重命名文件
- 你自己判断 `risk_level` ≥ medium

都不命中（单文件、无行为变化、纯注释）时可以跳过，但仍建议跑一次 `git_context.py` 确认没越界。

## 2. 六步循环

1. **读约束**：`aipc/rules/rules.example.v0.3.json` 的已登记规则 + 仓库 CONTRIBUTING。
2. **先定范围**：先写 `target.files`，再改代码。**写不进 files 的文件，就是不该改的文件。**
3. **写契约**：复制 `examples/aipc.min.json`，填 `intent` / `spec` / `limits`。
4. **静态校验**：`python aipc/validate.py aipc.json`。
5. **按 `fix` 改**：每条 issue 都带 `path` 和 `fix`，照做即可；**不要通过删字段、改 run_mode 绕开**。
6. **交证据**：`verification.evidence` 写报告路径或 `sha256:<hash>`；再跑 `python aipc/git_context.py aipc.json` 做 Git 断言。

CI 里再补两步：`python aipc/test_map.py aipc.json --report <junit>`（验收锚点映射）、`git_context.py --mode head`。

## 3. 最小可用骨架

```json
{
  "aipc_version": "0.3",
  "run_mode": "ai_autonomous",
  "patch_id": "<uuid4>",
  "intent": { "summary": "一句话说改什么", "problem": "为什么必须改", "non_goals": ["明确不做的事"] },
  "target": { "repo": "org/repo", "base_commit": "<merge-base>", "files": ["src/x.py"] },
  "limits": { "max_files": 5, "max_added_lines": 200, "max_new_deps": 0 },
  "spec": { "acceptance": ["test:tests/test_x.py::test_case"] },
  "constraints": { "hard": ["可机械判定的硬约束"], "rules": [] },
  "changes": { "summary": "改动摘要", "risk_level": "low", "breaking": false },
  "verification": { "results": "partial", "evidence": [] },
  "audit": { "generated_by": "ai:<你的名字>", "timestamp": "2026-12-13T19:00:00+08:00" },
  "rollback": { "strategy": "revert", "command": "git revert <sha> --no-edit", "verified": false },
  "approvals": { "required": [], "granted": [], "boundary": "改动边界" }
}
```

新建项目（本提交只创建文件、还没进历史）别硬写 `git revert`：用 `"strategy": "delete"`，命令写 `rm <paths>` / `Remove-Item <paths>`，同样要求可执行。

先写 `partial` + 空 evidence 是合法的；跑完测试拿到报告再改成 `pass` 并填证据。

## 3.1 证据怎么写

- `test:` 锚点 → 报告路径（如 `ci/run/latest/report.xml`）+ `sha256:<64 位小写十六进制>` 指纹；
- `sha256:` 格式不对会被 `AIPC-E-EVID-002` 拦，写个短 sha 等于没写证据；
- CI 里加 `--evidence-root .`：证据里的相对路径必须真实存在，否则 `AIPC-W-EVID-001`，专拦“报告没跑出来就签 pass”；
- 本地没跑过就别改 `pass`，`partial` 更便宜。

## 4. 默认预算

没有特别理由就用这组，别自己放宽：

| 项 | 默认 | 说明 |
|---|---|---|
| `max_files` | 5 | 超了先拆补丁 |
| `max_added_lines` | 200 | 机械性重排不算改善，拆出去 |
| `max_removed_lines` | 100 | 大段删除要单独走审批 |
| `max_new_deps` | 0 | 能不用就不用；要用先拿批准 |

## 5. 常见拦截与动作

| 看到什么 | 你要做什么 |
|---|---|
| `AIPC-E-GIT-003` 改动越出声明 | 把文件加进 `target.files` 并说明，或撤销该文件的改动 |
| `AIPC-E-SEM-002` 自报通过 | 填 `evidence`，或把 `results` 改成 `partial` |
| `AIPC-E-SPEC-001` 验收不可判定 | 改写成 `test:<路径>::<用例>` 或 `manual:<一句检查步骤>` |
| `AIPC-E-BUDGET-001` 超预算 | 拆补丁；不要改大 `limits` |
| `AIPC-E-DEP-001` 依赖未批 | 换成标准库实现，或挂 `human:` 批准 |
| `AIPC-E-PATH-001` 路径不安全 | 改成仓库相对 POSIX 路径，逐个列文件 |
| `AIPC-W-SEM-006` 回滚未验证 | 在预发跑一次，或保持 false 并在 boundary 写明 |
| `AIPC-E-EVID-002` 指纹格式错 | 改成 `sha256:` + 64 位小写十六进制；短 sha 不算证据 |
| `AIPC-W-EVID-001` 证据文件不存在 | 先跑出报告再签契约；`--evidence-root` 没给时不会报这条 |
| `[scope] 未检测到 git` | 越界检查根本没做，别把 `validate` 通过当成“没越界”；有 git 就跑 `git_context.py` |

规则包默认合并 `rules/rules.core.v0.3.json` 与 `rules/rules.example.v0.3.json`；要用自己的规则就 `--rules a.json,b.json`（ID 冲突会直接报错退出）。

完整码表：`python aipc/validate.py --catalog`；单条解释：`--explain <CODE>`。

## 6. 硬红线（任何 `run_mode` 都不降级）

`pass` 必须有证据 · `revert` 必须有命令 · 规则必须已登记 · 路径不得出仓库或含通配 · 新增依赖必须被批准 · 改动不得越出 `target.files`。

## 7. 必须停手交人的情况

破坏性变更 / 高风险 / 新增依赖 / 动迁移、权限、密钥、CI 配置 / 回滚无法验证 / 需要扩容预算。
这些情况下把 `run_mode` 设为 `human_review`，并在 `approvals.required` 写 `human:<owner>`，不要自己给自己盖章。

## 8. 反模式

- `non_goals` 写成“不影响其他功能”——它不是免责声明，而是**排除清单**。
- 验收写“性能更好”“代码更清晰”——不可判定，等于没写。
- 拿“全部测试都绿”替代 `test:` 锚点——CI 无法映射到具体验收项。
- 为了让校验通过而删字段、调 `run_mode`、放宽 `limits`。
- 顺手重构：`GIT-003` 就是专门拦这个的。
