# AIPC — AI Patch Contract v0.3

一套**给 AI 写代码用的约束格式**：AI 在动手前后各交一份 `aipc.json`，声明改什么、为什么、不做什么、凭什么说对了、怎么退；校验器在本地和 CI 里把这份声明变成可拦截的检查。

设计取向只有一句：**契约首先是给校验器的输入，其次才是给人的审计材料。**

## 三条命令上手

```bash
python aipc/validate.py examples/aipc.example.json   # 校验一份契约
python aipc/validate.py --demo                       # 跑全部正例 + 反例 + 警告演示
python aipc/validate.py --explain AIPC-E-BUDGET-001  # 某个码为什么会拦、怎么改
python aipc/validate.py aipc.json --evidence-root .  # 顺带核对证据文件是否存在（CI 用）
```

零依赖：只要 Python 3.9+，不需要 pip、jq、Git Bash，Windows 原生可用。

## 仓库结构

```text
aipc/
  validate.py            契约校验器（结构 + 语义 + 路径 + 预算 + 证据格式）
  git_context.py         Git 断言（声明 vs 实际 diff，含实测预算）
  test_map.py            验收锚点 ↔ junit 报告映射
  errors.json            错误码唯一事实源（码 / 级别 / 触发 / 修法）
  schema/                契约 JSON Schema（只描述形状）
  rules/
    rules.core.v0.3.json     通用规则包（真实项目直接引用）
    rules.example.v0.3.json  示例规则包；默认与 core 合并加载
examples/
  aipc.example.json      完整正例
  aipc.min.json          最小正例
  bad/                   9 个反例，各带同名 .expect 期望码
  demo/                  分级自治演示（warning 不阻断 / --strict 升级）
AGENT.md                 写给编码 agent 的操作手册
RFC-0001-aipc-v0.3.md    规范正文（含实测日志与未决项）
CHANGELOG-v0.3.1.md      用 star-hop 真做一遍游戏后改掉的问题
_legacy/                 上一版草稿归档（含非 ASCII 文件名，已作废）
```

## 它能拦住什么

- **范围失控**：改了没声明的文件、声明了没改、路径越出仓库或含通配符、改动超过预算（契约文件自身按隐式已声明处理，不会每个补丁都误报）；
- **自评通过**：`results=pass` 却没有证据；证据里的 `sha256:` 不是 64 位小写十六进制；验收项无法映射到具体用例（skip/failed 也不算证据）；
- **悄悄加依赖**：新增依赖必须有 `human:`/`policy_engine:` 批准；
- **不可回滚**：`revert` / `delete` 都必须有可执行命令；回滚未验证会被标记；
- **规则幽灵**：引用了未登记的规则 ID。

## 它不检查什么（别误读成通过）

`validate.py` 只做静态校验。**越界检查（GIT-001..005）由 `git_context.py` 负责**，它没跑就等于没查——所以 `validate.py` 的文本输出末尾会有一行 `[scope]`，`--json` 里有 `scope.diff_check`，明确写“本次未执行”，不假装查过。

## 两种模式

`run_mode=ai_autonomous`（默认）把审批类约束降级为 warning：AI 可以自己跑完整个循环，风险留在审计里；`human_review` 全部硬阻断。安全层（证据、回滚命令、规则、路径、依赖、预算）**任何模式都不降级**。

## 当前证据状态

已实测：校验器全量回归（2 正例 + 9 反例 + 1 警告演示 + strict 升级）、Git 断言 16 个模拟用例、验收映射自检；并用一个真实产物（`star-hop`，桌面上可双击玩的小游戏）端到端跑过一遍完整循环，改动见 `CHANGELOG-v0.3.1.md`。
未实测：真实 git 端到端、GitHub Actions 实跑、jest/go 归一化。完整清单见 RFC §7.7 与 §9。

## 许可

MIT，见 `LICENSE`。仓库只收标准与工具；那个用来验证标准的游戏以 Release 附件分发，不占目录。
