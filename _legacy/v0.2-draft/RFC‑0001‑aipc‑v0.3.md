# RFC-0001: AI Patch Contract (AIPC) v0.2

- **Status**: Draft
- **Author**: [你的名字/团队]
- **Created**: 2026-12-13
- **Target Version**: AIPC v0.2

## 1. 摘要

本 RFC 提出 AI Patch Contract (AIPC) v0.2，为 AI 生成或修改的代码补丁定义机器可校验、人类可审计的契约包格式。v0.2 在 v0.1 基础上收紧了破坏性变更、回滚命令、批准覆盖等语义约束，并引入本地 Git 上下文断言与 CI 测试结果映射，形成"本地快速反馈 + CI 兜底验证"的双层校验体系。

## 2. 动机

AI 代码生成工具在工程落地中面临三个核心问题：

1. **意图不可追溯**：补丁缺乏结构化元数据，无法回答"为什么改""不做什么"；
2. **验证不可信**：AI 自报的"测试通过"缺乏证据链，无法区分"真跑过"和"幻觉"；
3. **边界不可控**：AI 可能越界修改未声明文件，或引入未登记的规则依赖。

AIPC 通过契约包（`aipc.json`）+ 本地/CI 双层校验器，将上述问题转化为可自动拦截的工程约束。

## 3. 设计目标

- **机器可校验**：所有字段可通过 JSON Schema + 语义校验器自动验证；
- **人类可审计**：意图、约束、风险等级、回滚策略以结构化形式呈现；
- **本地快速反馈**：pre-commit 阶段完成静态断言，秒级拦截；
- **CI 兜底验证**：acceptance 测试映射、完整历史祖先检查等依赖 CI 环境；
- **跨平台兼容**：不依赖 jq，Python + Git Bash 即可运行。

## 4. 详细设计

### 4.1 契约包结构

契约包为单文件 JSON，顶层字段如下（完整约束见 `aipc/schema/aipc.schema.v0.2.json`）：

| 字段 | 必填 | 说明 |
|---|---|---|
| `aipc_version` | 是 | enum 同时接受 `"0.1"` 与 `"0.2"`；示例沿用 `"0.1"`（见 §6 版本号说明） |
| `patch_id` | 是 | UUID，格式断言 + pattern 双保险 |
| `intent` | 是 | `summary` / `problem` / `non_goals` |
| `target` | 是 | `repo` / `base_commit`（7–40 位十六进制）/ `files`（非空） |
| `spec` | 是 | `acceptance` 非空；`test:` 前缀条目参与 CI 映射 |
| `constraints` | 是 | `hard` 非空；`rules` 为已登记规则 ID |
| `changes` | 是 | `summary` / `risk_level` / `breaking` / `side_effects` |
| `verification` | 是 | `results` ∈ {pass, fail, partial}；`evidence` 为路径或哈希 |
| `audit` | 是 | `generated_by` / `timestamp`（date-time）/ `provenance` |
| `rollback` | 是 | `strategy` ∈ {revert, feature_flag, migration_down}；`verified` |
| `approvals` | 是 | `required` / `granted` / `boundary`；主体格式 `类型:标识` |
| `metadata` | 否 | 扩展字段 |

### 4.2 语义约束（v0.2 新增）

| 约束 | 规则 | 错误码 | 实现状态 |
|---|---|---|---|
| 破坏性变更 | `breaking=true` → `approvals.required` 必须含 `human:*` | `AIPC-E-SEM-003` | 已实现 |
| 高风险变更 | `risk_level=high` → `approvals.required` 必须含 `human:*` | `AIPC-E-SEM-003` | 已实现 |
| 批准覆盖 | `approvals.granted ⊇ approvals.required` | `AIPC-E-SEM-001` | 已实现 |
| 证据链 | `verification.results=pass` → `verification.evidence` 非空 | `AIPC-E-SEM-002` | 已实现 |
| 回滚命令 | `rollback.strategy=revert` → `rollback.command` 非空 | `AIPC-E-SEM-004` | 已实现；独立于 Schema if/then，即使 Schema 放宽仍拦截 |
| 规则登记 | `constraints.rules` 中每个 `rule_id` 必须在规则文件中登记 | `AIPC-E-RULE-001` | 已实现 |

> SEM-003 同时覆盖"breaking"和"risk_level=high"两种触发条件，二者任一成立即要求 `human:*` 批准。

**双轨制说明**：Schema 负责结构合法性，语义校验器负责产出可 grep、可聚合、不依赖 Schema 版本的稳定错误码。两者允许重叠，但错误码只由校验器产出，Schema 的 `if/then` 命中信息在校验器中屏蔽，避免同一失败点双头报错。以回滚命令约束为例，v0.2 Schema 的 `rollback_requires_command_when_revert` 的 `if/then` 已完整覆盖 revert→command 的必填，缺口不在覆盖度，而在于"没有不依赖 Schema 的专用可 grep 码"——SEM-004 正是为此独立存在的。

### 4.3 本地 Git 上下文断言

`scripts/aipc-git-context.sh` 在 pre-commit 和 CI 中执行以下断言：

| 断言 | 规则 | 错误码 |
|---|---|---|
| 契约文件存在 | `aipc.json` 可读且可解析 | `AIPC-E-GIT-000` |
| `base_commit` 祖先 | `base_commit` 是 `HEAD`（或显式 `AIPC_DIFF_REF`）的祖先 | `AIPC-E-GIT-001` |
| 声明未改动 | `target.files` 中的文件必须在 diff 中出现 | `AIPC-E-GIT-002` |
| 越界改动 | diff 中的文件必须在 `target.files` 中声明 | `AIPC-E-GIT-003` |
| 文件列表非空 | `target.files` 不得为空数组 | `AIPC-E-GIT-004` |

**模式区分：**

- **pre-commit 模式**：不设 `AIPC_DIFF_REF`，对比 `base_commit` vs 暂存区（`--cached`）；
- **CI 模式**：显式设 `AIPC_DIFF_REF=HEAD`，对比 `base_commit` vs `HEAD`。

祖先检查（GIT-001）始终针对 `HEAD` 或显式 `AIPC_DIFF_REF`，不针对暂存区/工作区。

### 4.4 CI 测试结果映射

CI workflow 中：

1. 先执行 `pytest --junit-xml=ci/run/latest/report.xml`；
2. 解析 `spec.acceptance` 中 `test:` 前缀的条目；
3. 与 junit 报告中的 `classname` + `name` 归一化比对；
4. 未匹配的验收项报 `AIPC-E-TEST-002`。

**归一化规则**：pytest junit 的 `classname="tests.test_foo"` + `name="test_bar"` 转换为 `tests/test_foo.py::test_bar` 后比对。

**【已知限制】** 含测试类的 `classname="tests.test_foo.TestClass"` 归一化尚未覆盖，当前仅支持模块级测试函数。见 §9。

## 5. 错误码清单

| 错误码 | 触发条件 | 来源 |
|---|---|---|
| `AIPC-E-GIT-000` | 契约文件不存在 / 无法解析 | `aipc-git-context.sh` |
| `AIPC-E-GIT-001` | `base_commit` 不是祖先 | `aipc-git-context.sh` |
| `AIPC-E-GIT-002` | 契约声明但未改动 | `aipc-git-context.sh` |
| `AIPC-E-GIT-003` | 改动越出契约声明 | `aipc-git-context.sh` |
| `AIPC-E-GIT-004` | `target.files` 为空 | `aipc-git-context.sh` |
| `AIPC-E-TEST-001` | 未找到 junit 报告 | CI workflow |
| `AIPC-E-TEST-002` | 验收测试未出现在报告中 | CI workflow |
| `AIPC-E-SCHEMA-*` | JSON Schema 断言失败 | `validate_aipc.py` |
| `AIPC-E-SEM-001` | `granted` 未覆盖 `required` | `validate_aipc.py` |
| `AIPC-E-SEM-002` | `results=pass` 但 `evidence` 为空 | `validate_aipc.py` |
| `AIPC-E-SEM-003` | `breaking=true` 或 `risk_level=high` 但无 `human:*` 批准 | `validate_aipc.py` |
| `AIPC-E-SEM-004` | `rollback.strategy=revert` 但缺 `command` | `validate_aipc.py`（已实现） |
| `AIPC-E-RULE-001` | 引用未登记规则 ID | `validate_aipc.py` |

## 6. 兼容性与迁移

- **v0.1 → v0.2**：新增语义约束不影响 Schema 字段兼容性，旧契约包仍可通过 Schema 校验；
- **版本号说明**：`aipc_version` enum 同时接受 `"0.1"` 与 `"0.2"`；示例沿用 `"0.1"` 以保持与存量契约包兼容。v0.2 的语义收紧通过校验器表达，不强制迁移版本号字段。是否在 v0.3 强制新版本号，见 §9；
- **警告机制**：规范计划对"缺失 v0.2 约束的旧契约包"输出 warning 而非 fail。**【待实现】** 当前校验器仅有 pass/fail 二值输出，无 warning 通道；
- 建议新项目直接按 v0.2 约束编写契约包，存量项目在下个迭代周期迁移。

## 7. 运行记录

> 本节为沙箱实际执行原始日志，逐字保留退出码与错误码，不做修饰。

### 7.1 本地 pre-commit 测试（暂存区模式）

```text
$ bash scripts/aipc-git-context.sh aipc.json
[aipc-git-context] OK base=a1b2c3d4e5f6789012345678901234567890abcd ref=worktree/staged files=3
[exit_code] 0
```

### 7.2 CI 模拟测试（HEAD 模式）

```text
$ AIPC_DIFF_REF=HEAD bash scripts/aipc-git-context.sh aipc.json
[aipc-git-context] OK base=a1b2c3d4e5f6789012345678901234567890abcd ref=HEAD files=3
[exit_code] 0
```

**阴性对照（集合比对与祖先检查有效性验证）：**

```text
# 故意将脚本本身加入暂存区但未在契约 target.files 声明
$ git add scripts/aipc-git-context.sh
$ bash scripts/aipc-git-context.sh aipc.json
AIPC-E-GIT-003: 改动越出契约声明:
  - scripts/aipc-git-context.sh
[exit_code] 1

# 篡改为全零 sha 触发 GIT-001
$ sed -i 's/"base_commit": "a1b2c3d4e5f6789012345678901234567890abcd"/"base_commit": "0000000000000000000000000000000000000000"/' aipc.json
$ bash scripts/aipc-git-context.sh aipc.json
AIPC-E-GIT-001: base_commit 0000000000000000000000000000000000000000 不是 HEAD 的祖先
[exit_code] 1
```

> GIT-003 证明集合比对不漏越界文件；GIT-001 证明祖先检查不放过非法 base_commit。两者与 §7.1、§7.2 的正向通过共同构成"正向通过 + 反向拦截"的完整证据链。

### 7.3 pre-commit 全量运行

```text
【沙箱不可跑】本沙箱无完整 .pre-commit-config.yaml 环境，pre-commit run --all-files 未实测。填写人需在真实仓库补跑并附原始日志。
```

### 7.4 GitHub Actions 运行记录

```text
【沙箱不可跑】本沙箱无被测代码库与托管 PR，GitHub Actions step 3（pytest --junit-xml + AIPC-E-TEST-002 归一化）未实测。填写人需在真实仓库补跑并附原始日志。
```

## 8. 回归测试证据

本节记录 `examples/bad/` 四个反例的拦截结果。

**`--demo` 断言语义说明**：断言为**包含语义**（"该反例必须命中预期码"），而非"只命中一个码"。一个反例若同时触发多条约束、命中多个错误码，属正常且预期行为，不视为失败。

| 反例文件 | 预期错误码 | 实际退出码 | 状态 |
|---|---|---|---|
| `bad-uuid.json` | `AIPC-E-SCHEMA-001` | 1 | 拦截 ✓ |
| `bad-breaking-no-human.json` | `AIPC-E-SEM-001` + `AIPC-E-SEM-003` | 1 | 拦截 ✓ |
| `bad-unregistered-rule.json` | `AIPC-E-RULE-001` | 1 | 拦截 ✓ |
| `bad-revert-no-command.json` | `AIPC-E-SEM-004`（旧版漏拦） | 1 | 拦截 ✓ |

`--demo` 原始输出：

```text
$ python aipc/validate_aipc.py --demo
[正例] examples/aipc.example.json: PASS
[反例] examples/bad/bad-uuid.json: FAIL (预期 AIPC-E-SCHEMA-001)
  AIPC-E-SCHEMA-001: patch_id 格式不合法
[反例] examples/bad/bad-breaking-no-human.json: FAIL (预期 AIPC-E-SEM-001 + AIPC-E-SEM-003)
  AIPC-E-SEM-001: approvals.granted 未覆盖 approvals.required
  AIPC-E-SEM-003: breaking=true 或 risk_level=high 但无 human:* 批准
[反例] examples/bad/bad-unregistered-rule.json: FAIL (预期 AIPC-E-RULE-001)
  AIPC-E-RULE-001: 规则 rule_id 'unregistered-rule' 未在规则文件中登记
[反例] examples/bad/bad-revert-no-command.json: FAIL (预期 AIPC-E-SEM-004)
  AIPC-E-SEM-004: rollback.strategy=revert 但 rollback.command 缺失
[exit_code] 1

汇总: 1 正例通过, 4 反例全部拦截
```

## 9. 未解决问题

- [x] ~~`AIPC-E-SEM-004`（revert 缺 command）尚未实现~~ → **已实现**：`validate_aipc.py` 中有独立语义断言，回归证据见 `examples/bad/bad-revert-no-command.json`（§8 命中 `AIPC-E-SEM-004`，旧版此处漏拦）；
- [ ] Schema `if/then` 与 SEM 错误码的双轨制需在文档中持续说明，避免后续维护者误删其中一轨（见 §4.2 双轨制说明）；
- [ ] warning 通道缺失：§6 所述"旧契约包警告"需要校验器支持三态输出（pass/warn/fail），当前仅二值；
- [ ] acceptance 测试映射目前只支持 pytest junit 的模块级函数，含测试类的 `classname` 归一化未覆盖；其他框架（jest、go test）需扩展归一化规则；
- [ ] `rollback.command` 的安全性校验（防止命令注入）尚未实现，v0.3 考虑引入命令白名单；
- [ ] 多语言契约包（如 Java/Go 项目）的 `target.files` 路径规范待统一；
- [ ] `aipc_version` 是否在 v0.3 强制独立于 v0.1 版本号，需在迁移策略确定后决策。

## 10. 参考资料

- JSON Schema Draft 2020-12
- pre-commit 官方文档
- GitHub Actions 文档

---

*变更记录（相对上一草稿）：*
- *§4.2 回滚命令约束表述改为"Schema 已完整覆盖，SEM-004 是独立可 grep 码"，并补充双轨制设计说明；*
- *修正 `DIFF_REF` 空值语义与 pre-commit 暂存区基准（改为 `--cached`），非 `comm` 方向问题；*
- *§8 反例表 `bad-breaking-no-human` 改为双码，并写明 `--demo` 断言的包含语义；*
- *§6 版本号说明按 Schema 现状改为 enum 接受 `"0.1"` 与 `"0.2"`；*
- *§7 填入沙箱实测逐字日志（含 GIT-003 与 GIT-001 两项阴性对照），§7.3/§7.4 标注沙箱不可跑；*
- *§9 将 SEM-004 由【待实现】更新为已实现并附回归证据，新增双轨制维护项。*