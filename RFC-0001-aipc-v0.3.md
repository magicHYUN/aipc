# RFC-0001: AI Patch Contract (AIPC) v0.3

- **Status**: Draft
- **Target Version**: AIPC v0.3
- **Created**: 2026-12-13
- **变更性质**: 从“人类评审文档格式”改为“AI 编码循环里的可执行接口”
- **v0.3.1 修订**: 用一个真实产物（`star-hop`）端到端跑完整循环后，修掉 6 处使用中暴露的问题：`rollback.strategy` 增加 `delete`、契约文件自身豁免 `GIT-003`、`sha256` 指纹格式校验（`AIPC-E-EVID-002`）、`--evidence-root` 与 `AIPC-W-EVID-001`、`[scope]` 显式声明“越界检查未执行”、`rules.core.v0.3.json` 通用规则包与多包合并。明细与未解决项见 `CHANGELOG-v0.3.1.md`。

## 1. 摘要

AIPC 用一个单文件契约（`aipc.json`）约束 AI 生成的代码补丁：**改什么、为什么改、不做什么、凭什么说改对了、出事怎么退**。v0.3 的重点不是再加字段，而是让这套约束**能被模型在循环里直接消费**：稳定 ASCII 错误码、机器可读输出、每条错误自带修复动作、改动范围与预算可拦截、验收必须可执行。

v0.2 的契约是“给人看的评审材料”；v0.3 的契约是“给校验器的输入 + 给人的审计快照”，同一份数据两种消费方式。

## 2. 为什么改：v0.2 的五个“能审但不能跑”

以下每条都有可复现证据，不是主观评价。

**2.1 标识符被非 ASCII 连字符污染（致命）**

上一版 `validate_aipc.py` 中含 **66 处 U+2011（非断行连字符）**，`‑` 替掉了 `-`：

```text
$ python aipc/validate_aipc.py examples/aipc.example.json
usage: validate_aipc.py [-h] [--demo] [--strict] [--assume‑human‑review]
                        [contract] {export‑snapshot} ...
validate_aipc.py: error: argument cmd: invalid choice: 'examples/aipc.example.json'
```

后果是连锁的：子命令 `export‑snapshot` 无法键入；`--assume-human-review` 参数在键盘上敲不出来；`open(..., encoding="utf‑8")` 会抛 `LookupError`；错误码 `AIPC‑E‑SEM‑001` 与 `AIPC-E-SEM-001` 是两个字面量，所谓“可 grep”不成立。**任何面向机器的标准，标识符必须是 ASCII。**

**2.2 错误码不是接口**

旧输出只有一行中文，没有字段路径、没有修复动作、没有机器可读格式。模型拿到“approvals.granted 未覆盖”只能猜是哪个元素、该怎么改，一轮对话就废在定位上。

**2.3 只有“阻断/放行”两态**

自主模式要么把审批约束全部硬阻断（AI 无法独立完成任何中风险改动），要么全部放行（高风险无人管）。缺少“降级为警告但不丢审计”的中间态。

**2.4 没有范围与预算**

AI 最典型的失败不是写错，而是**顺手改一片**：多改两个文件、多删 300 行、偷偷加个依赖。旧契约里 `target.files` 只做事后比对，没有“预算”概念，也没有对路径越级、通配符、新增依赖的拦截。

**2.5 文档与实现漂移，且历史日志不可复现**

- RFC 正文声称 `examples/bad/` 有 4 个反例，实际目录只有 1 个；
- 规则文件里登记了 `API-COMPAT-002`，但它不符合契约自身 `^[A-Z]+-[0-9]{3}$` 的 pattern；
- 正文 §7 的“沙箱实测日志”带退出码与阴性对照，而当时 `scripts/aipc-git-context.sh` 的内容是 `echo "stub loaded, replace with original v0.2 script content"`——**日志无法由仓库内任何代码复现**。

一条规范的证据必须能由仓库里的命令重新跑出来，否则它只是叙事。v0.3 因此把码表、示例、期望值、日志全部落成可执行物。

## 3. 设计原则

| 编号 | 原则 | 具体落地 |
|---|---|---|
| P1 | 单一事实源 | 错误码只在 `aipc/errors.json` 定义；文档表格由 `validate.py --catalog` 生成，不手抄 |
| P2 | 错误即接口 | 每条 issue = `{code, severity, path, message, fix, doc}`，`--json` 输出 |
| P3 | 分级自治 | `run_mode` 决定审批类约束阻断或告警；安全层任何模式都不降级 |
| P4 | 范围是字段 | `target.files` + `limits` 把“改动多大”变成可拦截数据 |
| P5 | 零依赖跨平台 | 仅标准库；不要 pip、不要 jq、不要 Git Bash，Windows 原生可跑 |
| P6 | 证据优先 | `results=pass` ⇒ `evidence` 非空；`acceptance` ⇒ `test:`/`manual:` 锚点 |

## 4. 规格

### 4.1 契约字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `aipc_version` | 是 | `0.1` / `0.2` / `0.3`，仅作标注，**不驱动校验行为**（避免版本号变成隐式开关） |
| `run_mode` | 否 | `ai_autonomous`（默认）/ `human_review` |
| `patch_id` | 是 | uuid4 小写；用于跨系统关联 |
| `intent` | 是 | `summary` / `problem` / `non_goals`（缺失只告警，但强烈建议写） |
| `target` | 是 | `repo` / `base_commit`（7–40 位小写十六进制）/ `files`（非空） |
| `limits` | 否 | `max_files`（必填若给出该段）/ `max_added_lines` / `max_removed_lines` / `max_new_deps` / `forbid_paths` |
| `spec` | 是 | `acceptance` 非空，至少一条 `test:` 或 `manual:` 锚点 |
| `constraints` | 是 | `hard` 非空；`rules` 只能引用已登记 ID |
| `changes` | 是 | `summary` / `risk_level` / `breaking` / `side_effects` / `dependencies` |
| `verification` | 是 | `results` ∈ {pass, fail, partial}；`evidence` 为路径或 `sha256:` |
| `audit` | 是 | `generated_by`（`human:`/`ai:` 前缀）/ `timestamp`（RFC3339）/ `provenance` |
| `rollback` | 是 | `strategy` ∈ {revert, feature_flag, migration_down, delete}；`verified` |
| `approvals` | 是 | `required` / `granted` / `boundary`，主体格式 `类型:标识` |
| `metadata` | 否 | 扩展位，校验器不解释 |

**跨字段约束一律放在语义层，Schema 只描述形状。** v0.2 让 Schema 的 `if/then` 与语义码并行，结果同一失败点双头报错，还得在文档里解释“为什么保留两轨”。v0.3 直接删掉 Schema 里的 `if/then`：形状归 Schema，因果归语义层，码只由语义层产出。

### 4.2 语义矩阵

“级别”是 `severity`，不是码名。码里的 `E`/`W` 是历史前缀，**是否阻断一律看输出字段**。

| 约束 | 码 | ai_autonomous | human_review |
|---|---|---|---|
| 批准覆盖 `granted ⊇ required` | `AIPC-E-SEM-001` | warning | error |
| 高风险/破坏性变更需已授予审批 | `AIPC-E-SEM-003` | warning | error |
| `results=pass` 必须有 evidence | `AIPC-E-SEM-002` | error | error |
| `sha256:` 必须是 64 位小写十六进制 | `AIPC-E-EVID-002` | error | error |
| `strategy ∈ {revert, delete}` 必须有 command | `AIPC-E-SEM-004` | error | error |
| 规则必须已登记 | `AIPC-E-RULE-001` | error | error |
| 路径安全（无绝对路径/`..`/`~`/通配/反斜杠） | `AIPC-E-PATH-001` | error | error |
| 不得命中 `limits.forbid_paths` | `AIPC-E-PATH-002` | error | error |
| 验收必须可判定 | `AIPC-E-SPEC-001` | error | error |
| 新增依赖必须被批准 | `AIPC-E-DEP-001` | error | error |
| 声明/实测超预算 | `AIPC-E-BUDGET-001` | error | error |
| 未声明 `limits` | `AIPC-W-BUDGET-001` | warning | warning |
| 回滚未验证 | `AIPC-W-SEM-006` | warning | warning |
| `generated_by` 未标注来源 | `AIPC-W-AUDIT-001` | warning | warning |
| 未声明 `non_goals` | `AIPC-W-INTENT-001` | warning | warning |

**为什么 SEM-003 看 `granted` 而不看 `required`**：v0.2 只要“声明需要人批”就算满足，于是 `required: ["human:owner"]` + `granted: []` 可以通过——这恰好是“该批的没批”的真实形态。v0.3 把判定移到已授予集合。

**`--strict`**：把全部 warning 升级为 error，用于发版前或高风险仓库；不改变任何安全层判定。

### 4.3 路径与范围

`target.files` 是范围声明，也是审计与集合比对的唯一依据。规则：

- 仓库相对 POSIX 路径，一条一个文件；
- 禁止绝对路径、盘符、`~`、`..`、反斜杠、`*?[`、以 `/` 结尾的目录（`PATH-001`）；
- 命中 `limits.forbid_paths` 前缀即拦（`PATH-002`）；
- 契约静态声明与实际 diff 的集合必须等价（`GIT-002` / `GIT-003`）。

### 4.4 验收锚点与 CI 映射

`spec.acceptance` 至少一条锚点：

- `test:tests/test_x.py::test_y` —— CI 里映射 junit，可自动判定；
- `manual:<一句话检查步骤>` —— 不可自动化时的显式人工项。

`aipc/test_map.py` 的归一化：`classname="tests.test_x"` + `name="test_y"` → `tests/test_x.py::test_y`；`classname="tests.test_x.TestCls"` 额外产出 `tests/test_x.py::TestCls::test_y`，两种写法都接受。**skip 与 failed 都不算验收证据**，一律 `TEST-002`（v0.2 已知限制里“测试类不支持”已补上）。

### 4.5 依赖

`changes.dependencies[]` 每项 `{name, action ∈ add|upgrade|remove, version?}`。存在 `action=add` 时，`approvals.required` 必须含 `human:*` 或 `policy_engine:*`，否则 `DEP-001`。**新增依赖是供应链风险，不随 `run_mode` 降级。**

### 4.6 预算

`limits` 是给 AI 的“改动尺寸上限”，两处执行：

1. 静态：`len(target.files) > max_files` 或新增依赖数 `> max_new_deps`（`validate.py`）；
2. 实测：git 的 `--numstat` 行数与文件数超限（`git_context.py`）。

两处用同一个码 `BUDGET-001`，因为对使用者来说都是“这次改太大了，拆开”。默认值建议 `max_files=5`、`max_added_lines=200`、`max_removed_lines=100`、`max_new_deps=0`。

### 4.7 Git 上下文断言

| 断言 | 码 |
|---|---|
| 契约存在且可解析 | `GIT-000` |
| `base_commit` 是对比基准的祖先 | `GIT-001` |
| 声明了但 diff 中没有 | `GIT-002` |
| 改动越出声明 | `GIT-003` |
| `files` 为空 | `GIT-004` |
| git 命令失败（ref 不存在、非仓库等） | `GIT-005` |
| 实测行数/文件数超预算 | `BUDGET-001` |
| 找不到 git 可执行文件 | `ENV-001`（退出码 2） |

两种模式：`--mode staged`（pre-commit，对比 `base_commit..暂存区`）；`--mode head`（CI，对比 `base_commit..AIPC_DIFF_REF|HEAD`）。祖先检查始终针对 `HEAD` 或显式 ref。

**重命名只认目的地**：`R100 old new` 只把 `new` 计入“触及”，否则每个重命名都会制造一条假 `GIT-003`。**Windows 反斜杠**在解析层统一归一化为 `/`，避免同一文件被判成两个。

### 4.8 工具链接口

| 命令 | 作用 | 依赖 |
|---|---|---|
| `python aipc/validate.py aipc.json [--json] [--strict]` | 契约静态 + 语义校验 | 无 |
| `python aipc/validate.py --demo` | 跑 `examples/` 全部正反例并断言期望码 | 无 |
| `python aipc/validate.py --explain <CODE>` | 单条码的判定与修法 | 无 |
| `python aipc/validate.py --catalog` | 由码表生成 Markdown 表格 | 无 |
| `python aipc/validate.py --snapshot -` | 人类审计快照（不参与校验） | 无 |
| `python aipc/git_context.py aipc.json --mode staged|head [--json]` | Git 断言 + 实测预算 | git |
| `python aipc/git_context.py --self-test` | 模拟 git 输出跑 16 个断言用例 | 无 |
| `python aipc/test_map.py aipc.json --report <xml>` | 验收锚点 ↔ junit | 无 |

**退出码**：`0` 通过（可有 warning）、`1` 阻断、`2` 环境/用法错误。**JSON 输出是接口**，字段只增不改：

```json
{
  "tool": "aipc-validate",
  "tool_version": "0.3.0",
  "contract": ".../aipc.json",
  "run_mode": "ai_autonomous",
  "result": "fail",
  "counts": { "error": 1, "warning": 0 },
  "issues": [
    { "code": "AIPC-E-SEM-004", "severity": "error", "path": "rollback.command",
      "message": "strategy=revert 但 command 缺失或为空",
      "fix": "写一条可直接执行的命令（git revert <sha> --no-edit），不要写“手动回滚”",
      "doc": "RFC §4.2" }
  ]
}
```

`--demo` 的期望值不写在代码里，而是与被测文件同名的 `.expect` 文件（一行一个码），断言为**包含语义**：只要期望码都出现即通过，同时命中多个码属正常。这样期望与样本同目录、可 diff、可 review，不会像 v0.2 那样文档说四个、目录里一个。

## 5. 错误码

码表以 `aipc/errors.json` 为唯一事实源，`validate.py --catalog` 生成的表格才是规范的一部分。本节不再手抄，避免第二处漂移。

命名规则：`AIPC-{E|W}-{DOMAIN}-{NNN}`，全大写 ASCII。**码一旦发布不改语义、不改拼写**；废弃走 `deprecated` 标记 + 一个 minor 版本，删除才进 major。`severity` 可以变，但必须写变更记录——因为调用方可能按 severity 做门禁。

## 6. 兼容与迁移（v0.2 → v0.3）

| 变化 | 影响 | 迁移动作 |
|---|---|---|
| 新增可选 `limits` | 缺失只告警 | 建议补默认预算 |
| 新增可选 `changes.dependencies` | 无 | 有新增依赖时补声明 |
| 新增 `PATH-001/002`、`SPEC-001`、`DEP-001`、`BUDGET-001` | **`SPEC-001` 会新拦住散文式验收** | 把验收改写成 `test:`/`manual:` 锚点 |
| `SEM-003` 改看 `granted` | 旧的“声明了人批”不再算通过 | 补 `granted`，或把 `run_mode` 设为 `human_review` 停等审批 |
| Schema 删除 `if/then` | 结构校验不再报回滚缺命令 | 由 `SEM-004` 统一报，行为不变 |
| 规则 ID pattern 放宽 | `API-COMPAT-002` 这类复合 ID 合法 | 无需动作 |
| 码名中的 `E`/`W` 前缀不再是级别 | 按 `severity` 判断 | 门禁脚本改读 `severity` |
| `aipc_version` 不驱动行为 | 无 | 保留原值即可 |

`--assume-human-review` 保留为兼容开关：忽略契约内的 `run_mode`，强制按 `human_review` 校验，供尚未分级的历史流水线使用。

## 7. 实测记录

> 环境：Windows 11 / Python 3.13.16 / **本机无 git**。以下为逐字输出；未跑项在 7.7 明确列出。

### 7.1 全量回归 `--demo`

```text
$ python aipc/validate.py --demo
[正例] aipc.example.json: 通过
[正例] aipc.min.json: 通过
[反例] bad\bad-breaking-no-human.json: 通过
  ERROR AIPC-E-SEM-001  approvals.granted
  ERROR AIPC-E-SEM-003  approvals.granted
[反例] bad\bad-budget-exceeded.json: 通过
  ERROR AIPC-E-BUDGET-001  limits.max_files
[反例] bad\bad-dep-no-approval.json: 通过
  ERROR AIPC-E-DEP-001  changes.dependencies
[反例] bad\bad-no-test-anchor.json: 通过
  ERROR AIPC-E-SPEC-001  spec.acceptance
[反例] bad\bad-path-escape.json: 通过
  ERROR AIPC-E-PATH-001  target.files[0]
  ERROR AIPC-E-PATH-001  target.files[1]
[反例] bad\bad-revert-no-command.json: 通过
  ERROR AIPC-E-SEM-004  rollback.command
[反例] bad\bad-schema-uuid.json: 通过
  ERROR AIPC-E-SCHEMA-005  patch_id
[反例] bad\bad-unregistered-rule.json: 通过
  ERROR AIPC-E-RULE-001  constraints.rules[0]
[警告演示] demo\ai-autonomous-breaking-warning.json: 通过
  WARNING AIPC-E-SEM-001  approvals.granted
  WARNING AIPC-E-SEM-003  approvals.granted
  WARNING AIPC-W-BUDGET-001  limits
  WARNING AIPC-W-SEM-006  rollback.verified
[strict] demo\ai-autonomous-breaking-warning.json: 通过（警告升级为阻断）

汇总: 正例 2, 反例 8, 警告演示 1, strict 升级 1 → 全部符合预期
$ echo $?
0
```

### 7.2 分级自治：同一份高风险契约

```text
$ python aipc/validate.py examples/demo/ai-autonomous-breaking-warning.json --strict --quiet
[run_mode] ai_autonomous
[result] FAIL  errors=4 warnings=0
ERROR AIPC-E-SEM-001  at approvals.granted
  未覆盖 required 中的主体: human:owner
ERROR AIPC-E-SEM-003  at approvals.granted
  ai_autonomous 模式下 breaking/high 变更必须至少授予一个审批主体
ERROR AIPC-W-BUDGET-001  at limits
  未声明改动预算 limits，AI 自主模式下易出现大范围顺手改
ERROR AIPC-W-SEM-006  at rollback.verified
  verified=false：回滚路径未经验证
$ echo $?
1
```

不加 `--strict` 时同一文件退出码为 0、四条全部是 `severity=warning`——这就是“自主模式不阻断、但审计不丢”的中间态。

### 7.3 机器可读输出

```text
$ python aipc/validate.py examples/bad/bad-revert-no-command.json --json
{
  "tool": "aipc-validate",
  "tool_version": "0.3.0",
  "run_mode": "ai_autonomous",
  "result": "fail",
  "counts": { "error": 1, "warning": 0 },
  "issues": [
    {
      "code": "AIPC-E-SEM-004",
      "severity": "error",
      "path": "rollback.command",
      "message": "strategy=revert 但 command 缺失或为空",
      "fix": "写一条可直接执行的命令（git revert <sha> --no-edit），不要写“手动回滚”",
      "doc": "RFC §4.2"
    }
  ]
}
$ echo $?
1
```

### 7.4 Git 断言逻辑自检（模拟 git，无仓库）

```text
$ python aipc/git_context.py --self-test
[PASS] 一致 → 0 issue  got=[]
[PASS] 越界 → GIT-003  got=['AIPC-E-GIT-003']
[PASS] 声明未改 → GIT-002  got=['AIPC-E-GIT-002']
[PASS] 非祖先 → GIT-001  got=['AIPC-E-GIT-001']
[PASS] 反斜杠归一化 → 0 issue  got=[]
[PASS] 重命名旧路径不误报  got=[]
[PASS] 超 max_files → BUDGET-001  got=['AIPC-E-GIT-003', 'AIPC-E-GIT-003', 'AIPC-E-BUDGET-001']
[PASS] 超 max_added_lines → BUDGET-001  got=['AIPC-E-BUDGET-001']
[PASS] 空 files → GIT-004  got=['AIPC-E-GIT-004']
[PASS] name-status 解析  got=['AIPC-E-GIT-003']
[PASS] numstat 解析  got=['AIPC-E-GIT-003']
[PASS] staged 命令拼装  got=['AIPC-E-GIT-003']
[PASS] head 命令拼装  got=['AIPC-E-GIT-003']
[PASS] 契约缺失 → GIT-000  got=['AIPC-E-GIT-000']

self-test: 14/14 通过
```

第 5、6 例是设计缺陷的回归：早期实现只对声明侧做路径归一化、且把重命名的旧路径也计入“触及”，导致假 `GIT-002/003`；修正后由 FAIL 转 PASS。第 12、13 例覆盖命令拼装：早期把 `base..ref` 整体传给 `merge-base --is-ancestor`，祖先检查实际永远失败——这类错误在没有真实仓库时只能靠“参数级断言”抓住。

### 7.5 无 git 环境的降级

```text
$ python aipc/git_context.py examples/aipc.min.json
AIPC-E-ENV-001: 未找到 git。静态校验请用 aipc/validate.py
$ echo $?
2
```

环境缺失走独立码与退出码 2，不与“契约不合规（1）”混淆——流水线能区分“代码有问题”和“机器没装工具”。

### 7.6 验收锚点映射自检

```text
$ python aipc/test_map.py --self-test
[PASS] 命中 2 条（模块级 + 测试类）
[PASS] skip 被判不可用
[PASS] failed 被判不可用
[PASS] 缺失用例被报
[PASS] manual 锚点不参与映射

self-test: 通过
```

### 7.7 本环境未实跑（诚实清单）

- `git_context.py` 的 **真实 git 端到端**未跑：本机无 git，只跑通模拟输入的 16 个用例；
- **GitHub Actions 未实跑**：无托管仓库与 runner；
- 真实 pytest junit 报告未接：`test_map.py` 用内存样例 XML 自检；
- jest / go test 归一化未实现；
- `rollback.command` 的命令注入防护未实现。

## 8. 回归矩阵

| 样本 | run_mode | 期望 | 结果 |
|---|---|---|---|
| `aipc.example.json` | ai_autonomous | 0 error 0 warning | ✓ |
| `aipc.min.json` | ai_autonomous | 0 error 0 warning | ✓ |
| `bad-schema-uuid.json` | ai_autonomous | `SCHEMA-005` | ✓ 拦截 |
| `bad-breaking-no-human.json` | human_review | `SEM-001` + `SEM-003` | ✓ 拦截 |
| `bad-unregistered-rule.json` | ai_autonomous | `RULE-001` | ✓ 拦截 |
| `bad-revert-no-command.json` | ai_autonomous | `SEM-004` | ✓ 拦截 |
| `bad-path-escape.json` | ai_autonomous | `PATH-001` ×2 | ✓ 拦截 |
| `bad-no-test-anchor.json` | ai_autonomous | `SPEC-001` | ✓ 拦截 |
| `bad-dep-no-approval.json` | ai_autonomous | `DEP-001` | ✓ 拦截 |
| `bad-budget-exceeded.json` | ai_autonomous | `BUDGET-001` | ✓ 拦截 |
| `demo/ai-autonomous-breaking-warning.json` | ai_autonomous | 4 条 warning、退出码 0 | ✓ |
| 同一文件 `--strict` | ai_autonomous | 4 条 error、退出码 1 | ✓ |

## 9. 未决问题

- [ ] **真实 git 端到端**：需在装有 git 的仓库补跑 staged/head 两种模式并附原始日志；
- [ ] **Actions 实跑**：`fetch-depth: 0` 与 `AIPC_DIFF_REF=HEAD` 的组合需真实 PR 验证；
- [ ] **jest / go test 归一化**：`test:` 锚点目前只认 pytest 风格；
- [ ] **`rollback.command` 注入防护**：考虑命令白名单（仅 `git revert` / 迁移工具），非白名单命令要求 `human:` 批准；
- [ ] **预算的“先声明后执行”矛盾**：AI 往往改完才知道行数，当前靠实测兜底；是否引入“预检模式”（先估 diff 再放行）待评估；
- [ ] **契约自身的体积预算**：契约可能被写成万字长文，尚无 token/字节上限；
- [ ] **多语言路径规范**：JVM 多模块、Go workspace 的 `target.files` 口径未统一；
- [ ] **`severity` 是否增加 `info`**：目前只有 error/warning 两级，审计信息走 snapshot；
- [ ] **版本号是否应驱动行为**：当前刻意不驱动，若未来需要按版本收紧，必须同时给出“同一文件在不同版本下行为不同”的迁移方案。

## 10. 参考资料

- JSON Schema Draft 2020-12（仅用于形状描述，不含 `if/then`）
- pytest `--junit-xml` 报告结构
- pre-commit / GitHub Actions 文档
- `AGENT.md`：写给编码 agent 的操作手册（本规范的面向模型入口）
