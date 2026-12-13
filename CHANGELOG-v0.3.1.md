# v0.3.1 — 用一个真产物把标准跑了一遍

v0.3 之前只有示例和模拟用例。这次不是写示例，而是**按契约从零做一个能双击游玩的横版跳跃游戏**（`star-hop`，桌面 `星跳冒险.html`），走完 `写 files → 改代码 → 写证据 → validate → test_map → git 断言` 全流程。下面每条改动都是被这次实操逼出来的，不是推演。

## 结论先行

标准在它宣称的那件事上是有效的：**“我说测试通过了”必须变成“哪份报告、哪条用例、哪次哈希”**，这一条比 PR 模板、DoD 清单都硬，因为不达标是机器拦，不是人提醒。

但在真实使用里，v0.3 有 3 处会直接让人放弃的地方，已修；另有 4 处是结构性局限，写在这里备查，没有假装解决。

## 已修（本次改动）

### 1. `rollback.strategy` 没有“删除”这一态 —— 新项目无法诚实回滚

**撞上的方式**：star-hop 是全新目录，没有 git 历史，`git revert` 无从 revert。契约里只能写一条自己都不信的 `git revert HEAD --no-edit`，然后 `verified=false` 吃一个警告。这不是使用者的错，是枚举少了一态。

**改动**：`schema` 的 `strategy` 增加 `"delete"`；`SEM-004` 从“仅 revert 需要命令”扩展为 “revert 与 delete 都必须给可执行命令”（新码表文案同步）；star-hop 契约改用 `delete` + `Remove-Item` 真实命令。

**验证**：`--demo` 全绿；构造 `delete` 但命令为空的契约，确认报 `AIPC-E-SEM-004`。

### 2. 契约文件自己被判“改动越出声明”

**撞上的方式**：`aipc.json` 随补丁一起提交，但它不在 `target.files` 里，`git_context.py` 必然报 `GIT-003`。要么每个补丁都多写一行 `aipc.json`（忘了就红），要么把 `aipc.json` 加进 `files` 从而虚增预算文件数——两种都很别扭。

**改动**：`run_checks(..., contract_path=)`，契约文件按“隐式已声明”处理；不计入 `max_files` 实测数；其他未声明文件照旧报 `GIT-003`。

**验证**：`git_context.py --self-test` 从 14 条增到 16 条，新增“契约文件自身 → 不报 GIT-003”和“同一 diff 里别的文件仍要报”。

### 3. 证据只校验“非空”，`sha256:abc` 也能过

**撞上的方式**：`results=pass` 只要有任意一条 evidence 就算有证据，指纹长度、大小写、是不是 md5 一概不看。等于给“自报通过”留了个后门：写个 `sha256:9f2c` 就能过。

**改动**：新增 `AIPC-E-EVID-002`（指纹必须是 `sha256:` + 64 位小写十六进制）；新增 `AIPC-W-EVID-001` 与 `--evidence-root DIR`，CI 里证据里的相对路径必须真实存在；新增反例 `bad/bad-evidence-hash.json`。

**验证**：反例 8 → 9，`--demo` 仍全绿；对 star-hop 加 `--evidence-root .`，junit 路径被正确解析。

### 4. “没做越界检查”没有任何痕迹

**撞上的方式**：本机没有 git，`validate.py` 通过得干干净净，看起来一切正常，实际 `GIT-001..005` 一条都没跑。这正是标准最该避免的“虚假安全感”，只不过方向反了——不是自报通过，是自报没风险。

**改动**：`validate.py` 输出末尾固定一行 `[scope]`，`--json` 增加 `scope: {git, diff_check, note}`，明确写“本次未执行”，并给出下一步该跑哪条命令。

### 5. 规则登记表里只有示例规则，真项目引用不了

**撞上的方式**：`constraints.rules` 只能引用 `rules.example.v0.3.json` 里的 3 条假想规则（权限校验、API 兼容、热路径复杂度），star-hop 一个都用不上，只能留空——这一栏等于没生效。

**改动**：新增 `rules.core.v0.3.json`（5 条可落地规则：明文密钥、锚点必须命中报告、默认零新增依赖、单文件体积预算、契约与说明同批更新）；`--rules` 支持逗号分隔多包合并，ID 冲突直接报错退出；默认合并 core + example。

### 6. 输出路径有两套写法

`path` 是点号（`rollback.verified`），JSON Schema 世界用 JSON Pointer（`/rollback/verified`）。工具消费方要写两套解析。现在 `path` 保留点号兼容，每条 issue 多一个 `pointer` 字段。

至此：`TOOL_VERSION 0.3.0 → 0.3.1`，30 个错误码，9 反例，16 条 git 自检。

## 与程序员现有标准的对照

| 现有做法 | 它解决什么 | AIPC 强在哪 | AIPC 弱在哪 |
|---|---|---|---|
| PR 模板 / Convention | 让人写清楚改了什么 | 声明被机器校验，且能对上 diff 与报告 | 模板零成本，契约要写 40 行 JSON |
| DoD 清单 | 团队对齐“完成”的定义 | 勾选变成 `test:` 锚点 + junit 命中，不能自评 | manual 类验收仍然靠人 |
| ADR | 记录决策 | 粒度更细，跟单次改动绑定 | ADR 记录“为什么这么设计”，契约不替代它 |
| Conventional Commits | 可生成 changelog | 能锁文件范围与预算 | 提交信息本来就轻，契约重得多 |
| SLSA / OpenSSF | 供应链来源可信 | 更轻，能落到每次 PR | 不解决构建可复现、签名 |
| ITIL 变更审批 | 责任与授权 | `run_mode` 分级，AI 可自跑但留痕 | 没有真正的双人复核流程 |

一句话：**AIPC 不是替代这些，它补的是中间那段空白——“改动范围 + 证据 + 回滚”三件事的机器可判定版本。** 代价是要模型愿意写 40 行 JSON；收益是 CI 能在合并前把“我觉得没问题”打回去。

## 还没解决（别当成已解决）

1. **回滚只有 true/false 两态**。真实流程有“演练过但没在生产的”中间态，现在只能填 false + 一段边界说明，警告常驻会让人对警告脱敏。v0.3.2 候选：`verified: true|false|"drilled"`。
2. **`manual:` 锚点没有格式约束**。`manual:压测一下` 也能过。可以要求“操作 → 可观察结果”，但这属于文案警察，先不加。
3. **规则包的 `check` 只是一句话**，校验器不做规则引擎，规则是否真被执行靠人。想硬起来需要把 check 表达式化（例如绑定到某条命令的退出码），那是另一个项目的量级。
4. **只吃 junit**。Node 项目必须自己包一层 `unittest → junit`（这次就是），TAP / JSON 报告还不支持。
5. **`--demo` 的正例要求 0 warning**，所以任何新增的“提示类”检查都会破正例，逼着维护者要么改示例要么放弃检查。这个约束过紧，v0.3.2 应改成“正例的 warnings 必须在 `.expect` 里显式列出”。

## 复现方式

```bash
cd aipc-v0.3
python aipc/validate.py --demo            # 2 正例 + 9 反例 + 1 警告演示 + strict
python aipc/git_context.py --self-test    # 16/16
python aipc/test_map.py --self-test       # 5/5

cd ../star-hop
python ../aipc-v0.3/aipc/validate.py aipc.json --evidence-root .
python ../aipc-v0.3/aipc/test_map.py aipc.json --report ci/run/latest/report.xml
```
