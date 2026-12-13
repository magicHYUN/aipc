#!/usr/bin/env python3
"""AIPC v0.3 契约校验器（零依赖）。

面向 AI 写代码的三个硬要求：
1) 只依赖标准库：无 pip / 无 jq / 无 Git Bash，Windows 原生可跑；
2) 稳定 ASCII 错误码 + 每条码带 fix：模型看完输出就能改，不必回读文档；
3) --json 输出：agent 直接解析，不用正则刮日志。

用法：
  python aipc/validate.py aipc.json
  python aipc/validate.py aipc.json --json
  python aipc/validate.py --demo
  python aipc/validate.py --explain AIPC-E-SEM-002
  python aipc/validate.py --catalog
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import sys
from datetime import datetime

TOOL_VERSION = "0.3.1"
BASE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(BASE, "schema", "aipc.schema.v0.3.json")
RULES_DIR = os.path.join(BASE, "rules")
# 默认同时加载“通用规则包”和“示例规则包”：前者给真实项目用，后者给示例契约用
DEFAULT_RULE_FILES = ["rules.core.v0.3.json", "rules.example.v0.3.json"]
RULES_PATH = os.path.join(RULES_DIR, "rules.example.v0.3.json")
CATALOG_PATH = os.path.join(BASE, "errors.json")
EXAMPLES = os.path.normpath(os.path.join(BASE, "..", "examples"))

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
ANCHOR_RE = re.compile(r"^(test|manual):\s*\S")
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


# ---------------------------------------------------------------- 基础工具
def load_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def pointer(parts):
    out = ""
    for p in parts:
        if isinstance(p, int):
            out += "[%d]" % p
        else:
            out += ("." if out else "") + str(p)
    return out or "(root)"


def json_pointer(parts):
    out = ""
    for p in parts:
        out += "/" + (str(p).replace("~", "~0").replace("/", "~1"))
    return out or "/"


def load_catalog():
    return load_json(CATALOG_PATH)["codes"]


def load_rules(spec=None):
    """spec 可以是 None（默认两个规则包）、单个路径、或逗号分隔的多个路径。"""
    paths = []
    if not spec:
        paths = [os.path.join(RULES_DIR, n) for n in DEFAULT_RULE_FILES]
    else:
        for part in str(spec).split(","):
            part = part.strip()
            if not part:
                continue
            paths.append(part if os.path.isabs(part) or os.path.exists(part)
                         else os.path.join(RULES_DIR, part))
    merged = {}
    origin = {}
    for p in paths:
        if not os.path.exists(p):
            raise FileNotFoundError(p)
        data = load_json(p)
        for rid, entry in (data.get("rules") or {}).items():
            if rid in merged and merged[rid] != entry:
                raise ValueError("规则 %s 在 %s 与 %s 中定义冲突" % (rid, origin[rid], p))
            merged[rid] = entry
            origin[rid] = p
    return {"rules_version": "0.3", "rules": merged,
            "note": "由 %s 合并而成" % ", ".join(os.path.basename(p) for p in paths)}


def severity_of(code, run_mode, strict, catalog):
    entry = catalog.get(code, {})
    sev = entry.get("severity_by_mode", {}).get(run_mode)
    if sev is None:
        sev = "warning" if "-W-" in code else entry.get("severity", "error")
    if strict and sev == "warning":
        return "error"
    return sev


# ---------------------------------------------------------------- Schema 子集引擎
def _type_ok(value, t):
    if t == "object":
        return isinstance(value, dict)
    if t == "array":
        return isinstance(value, list)
    if t == "string":
        return isinstance(value, str)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "null":
        return value is None
    return True


def _format_ok(value, fmt):
    if fmt == "uuid":
        return bool(UUID_RE.match(value))
    if fmt == "date-time":
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            return "T" in value
        except ValueError:
            return False
    return True


def walk_schema(instance, schema, path=()):
    """返回 [(code, path_tuple, message)]。只实现 v0.3 schema 用到的关键字。"""
    out = []
    t = schema.get("type")
    if t and not _type_ok(instance, t):
        out.append(("AIPC-E-SCHEMA-001", path,
                    "期望 %s，实际 %s" % (t, type(instance).__name__)))
        return out

    if "const" in schema and instance != schema["const"]:
        out.append(("AIPC-E-SCHEMA-003", path,
                    "取值 %r 不等于常量 %r" % (instance, schema["const"])))
    if "enum" in schema and instance not in schema["enum"]:
        out.append(("AIPC-E-SCHEMA-003", path,
                    "取值 %r 不在允许集合 %s 中" % (instance, schema["enum"])))

    if isinstance(instance, str):
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            out.append(("AIPC-E-SCHEMA-005", path,
                        "字符串 %r 不匹配 pattern %s" % (instance[:80], schema["pattern"])))
        if "format" in schema and not _format_ok(instance, schema["format"]):
            out.append(("AIPC-E-SCHEMA-005", path,
                        "字符串 %r 不是合法 %s" % (instance[:80], schema["format"])))
        if "minLength" in schema and len(instance) < schema["minLength"]:
            out.append(("AIPC-E-SCHEMA-004", path,
                        "长度 %d 小于 minLength %d" % (len(instance), schema["minLength"])))

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            out.append(("AIPC-E-SCHEMA-004", path,
                        "数组长度 %d 小于 minItems %d" % (len(instance), schema["minItems"])))
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, v in enumerate(instance):
                out.extend(walk_schema(v, item_schema, path + (i,)))

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                out.append(("AIPC-E-SCHEMA-002", path + (key,),
                            "缺少必填字段 %r" % key))
        for key, sub in (schema.get("properties") or {}).items():
            if key in instance:
                out.extend(walk_schema(instance[key], sub, path + (key,)))
    return out


# ---------------------------------------------------------------- 语义层
def count_deps(contract, action):
    deps = (contract.get("changes") or {}).get("dependencies") or []
    return sum(1 for d in deps if isinstance(d, dict) and d.get("action") == action)


def check_semantics(contract, run_mode, rules, evidence_root=None):
    """返回 [(code, path_tuple, message)]，不含 severity（由码表决定）。"""
    out = []
    intent = contract.get("intent") or {}
    target = contract.get("target") or {}
    spec = contract.get("spec") or {}
    cons = contract.get("constraints") or {}
    changes = contract.get("changes") or {}
    ver = contract.get("verification") or {}
    audit = contract.get("audit") or {}
    rb = contract.get("rollback") or {}
    appr = contract.get("approvals") or {}
    limits = contract.get("limits")
    req = appr.get("required") or []
    got = appr.get("granted") or []
    files = target.get("files") or []

    # PATH-001 路径安全
    for i, p in enumerate(files):
        if not isinstance(p, str):
            continue
        reason = None
        if p != p.strip() or not p:
            reason = "空路径或首尾有空白"
        elif re.match(r"^[A-Za-z]:", p):
            reason = "盘符绝对路径"
        elif p.startswith(("/", "\\")):
            reason = "绝对路径"
        elif p.startswith("~"):
            reason = "家目录展开路径"
        elif "\\" in p:
            reason = "含反斜杠，应使用 POSIX 分隔符"
        elif ".." in p.split("/"):
            reason = "含 .. 越级"
        elif any(ch in p for ch in "*?["):
            reason = "含通配符，必须逐一列出"
        elif p.endswith("/"):
            reason = "指向目录而非文件"
        if reason:
            out.append(("AIPC-E-PATH-001", ("target", "files", i),
                        "%r %s" % (p, reason)))

    # SPEC-001 验收必须可判定
    acceptance = spec.get("acceptance") or []
    if not any(isinstance(a, str) and ANCHOR_RE.match(a) for a in acceptance):
        out.append(("AIPC-E-SPEC-001", ("spec", "acceptance"),
                    "没有任何 test:/manual: 锚点，验收无法被执行或复核"))

    # SEM-001 批准覆盖
    missing = [p for p in req if p not in got]
    if missing:
        out.append(("AIPC-E-SEM-001", ("approvals", "granted"),
                    "未覆盖 required 中的主体: " + ", ".join(missing)))

    # SEM-003 高风险审批：看“已授予”而不是“已声明”
    high = bool(changes.get("breaking")) or changes.get("risk_level") == "high"
    if high:
        if run_mode == "human_review":
            if not any(str(p).startswith("human:") for p in got):
                out.append(("AIPC-E-SEM-003", ("approvals", "granted"),
                            "human_review 模式下 breaking/high 变更必须在 granted 中含 human:*"))
        elif not got:
            out.append(("AIPC-E-SEM-003", ("approvals", "granted"),
                        "ai_autonomous 模式下 breaking/high 变更必须至少授予一个审批主体"))

    # SEM-002 证据链
    evidence = ver.get("evidence") or []
    if ver.get("results") == "pass" and not evidence:
        out.append(("AIPC-E-SEM-002", ("verification", "evidence"),
                    "results=pass 但 evidence 为空，等同自报通过"))

    # EVID-002 指纹格式：写了 sha256 就必须是 64 位小写十六进制，否则等于没写
    for i, item in enumerate(evidence):
        if isinstance(item, str) and item.lower().startswith(("sha256", "sha-256")):
            if not SHA256_RE.match(item):
                out.append(("AIPC-E-EVID-002", ("verification", "evidence", i),
                            "证据指纹 %r 不是 sha256:<64 位小写十六进制>" % item[:90]))

    # W-EVID-001 证据文件存在性：只在显式给了 --evidence-root 时判定
    if evidence_root:
        for i, item in enumerate(evidence):
            if not isinstance(item, str) or item.startswith("sha256:") or "://" in item:
                continue
            if not os.path.isabs(item) and not os.path.exists(os.path.join(evidence_root, item)):
                out.append(("AIPC-W-EVID-001", ("verification", "evidence", i),
                            "证据文件在 %s 下不存在: %s" % (evidence_root, item)))

    # SEM-004 回滚命令：revert 与 delete 都必须给可执行命令
    if rb.get("strategy") in ("revert", "delete") and not str(rb.get("command") or "").strip():
        out.append(("AIPC-E-SEM-004", ("rollback", "command"),
                    "strategy=%s 但 command 缺失或为空" % rb.get("strategy")))

    # W-SEM-006 回滚未验证
    if rb.get("verified") is False:
        out.append(("AIPC-W-SEM-006", ("rollback", "verified"),
                    "verified=false：回滚路径未经验证"))

    # RULE-001 规则登记
    registry = (rules or {}).get("rules") or {}
    for i, rid in enumerate(cons.get("rules") or []):
        if rid not in registry:
            out.append(("AIPC-E-RULE-001", ("constraints", "rules", i),
                        "rule_id %r 未在已加载的规则包中登记" % rid))

    # DEP-001 新增依赖
    if count_deps(contract, "add"):
        if not any(str(p).startswith(("human:", "policy_engine:")) for p in req):
            out.append(("AIPC-E-DEP-001", ("changes", "dependencies"),
                        "存在 action=add 的依赖，但 required 中没有 human:* 或 policy_engine:* 批准"))

    # 预算
    if not isinstance(limits, dict):
        out.append(("AIPC-W-BUDGET-001", ("limits",),
                    "未声明改动预算 limits，AI 自主模式下易出现大范围顺手改"))
    else:
        max_files = limits.get("max_files")
        if isinstance(max_files, int) and len(files) > max_files:
            out.append(("AIPC-E-BUDGET-001", ("limits", "max_files"),
                        "声明文件数 %d 超过 max_files %d" % (len(files), max_files)))
        max_deps = limits.get("max_new_deps")
        new_deps = count_deps(contract, "add")
        if isinstance(max_deps, int) and new_deps > max_deps:
            out.append(("AIPC-E-BUDGET-001", ("limits", "max_new_deps"),
                        "新增依赖 %d 个超过 max_new_deps %d" % (new_deps, max_deps)))
        for forbidden in limits.get("forbid_paths") or []:
            prefix = str(forbidden).strip().lstrip("./")
            if not prefix:
                continue
            for i, p in enumerate(files):
                if isinstance(p, str) and p.lstrip("./").startswith(prefix):
                    out.append(("AIPC-E-PATH-002", ("target", "files", i),
                                "%r 命中禁止路径 %r" % (p, forbidden)))

    # W-AUDIT-001 生成者标注
    gen = str(audit.get("generated_by") or "")
    if gen and not gen.startswith(("human:", "ai:")):
        out.append(("AIPC-W-AUDIT-001", ("audit", "generated_by"),
                    "generated_by=%r 未以 human:/ai: 开头，无法按来源聚合" % gen))

    # 意图缺 non_goals 不算错，但值得提示（AI 最容易“顺手多做”）
    if not (intent.get("non_goals") or []):
        out.append(("AIPC-W-INTENT-001", ("intent", "non_goals"),
                    "未声明 non_goals，审计时无法判断哪些事被有意排除"))
    return out


# ---------------------------------------------------------------- 校验主流程
class Issue(dict):
    pass


def build_issue(code, path, message, run_mode, strict, catalog):
    entry = catalog.get(code, {})
    return Issue(
        code=code,
        severity=severity_of(code, run_mode, strict, catalog),
        path=pointer(path),
        pointer=json_pointer(path),
        message=message,
        fix=entry.get("fix", ""),
        doc=entry.get("doc", ""),
    )


def diff_scope():
    """越界检查是 git_context.py 的职责；这里如实说明“本次没查”，而不是静默假装查过。"""
    git = shutil.which("git")
    return {
        "git": "found" if git else "missing",
        "diff_check": "not_run",
        "note": ("本命令只做静态校验；GIT-001..005（越界/预算实测）请跑 git_context.py"
                 if git else "未检测到 git：GIT-001..005 全部未执行，本次契约没有越界证据"),
    }


def validate(path, rules, strict=False, assume_human_review=False, catalog=None,
             evidence_root=None):
    catalog = catalog or load_catalog()
    try:
        contract = load_json(path)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        return None, "unknown", [build_issue(
            "AIPC-E-GIT-000", (), "契约文件不可解析: %s" % e,
            "ai_autonomous", strict, catalog)]
    if not isinstance(contract, dict):
        return contract, "unknown", [build_issue(
            "AIPC-E-SCHEMA-001", (), "顶层必须是 object，实际是 %s" % type(contract).__name__,
            "ai_autonomous", strict, catalog)]
    run_mode = "human_review" if assume_human_review else contract.get("run_mode", "ai_autonomous")
    raw = list(walk_schema(contract, load_json(SCHEMA_PATH)))
    raw += check_semantics(contract, run_mode, rules, evidence_root=evidence_root)
    issues, seen = [], set()
    for code, p, msg in raw:
        key = (code, pointer(p))
        if key in seen:
            continue
        seen.add(key)
        issues.append(build_issue(code, p, msg, run_mode, strict, catalog))
    issues.sort(key=lambda i: (i["code"], i["path"]))
    return contract, run_mode, issues


def result_of(issues):
    if any(i["severity"] == "error" for i in issues):
        return "fail"
    if any(i["severity"] == "warning" for i in issues):
        return "warn"
    return "pass"


# ---------------------------------------------------------------- 输出
def render_text(path, run_mode, issues, as_json=False, quiet=False):
    if as_json:
        payload = {
            "tool": "aipc-validate",
            "tool_version": TOOL_VERSION,
            "contract": os.path.abspath(path),
            "run_mode": run_mode,
            "result": result_of(issues),
            "counts": {
                "error": sum(1 for i in issues if i["severity"] == "error"),
                "warning": sum(1 for i in issues if i["severity"] == "warning"),
            },
            "issues": issues,
            "scope": diff_scope(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["result"] != "fail" else 1
    lines = ["[run_mode] %s" % run_mode]
    lines.append("[result] %s  errors=%d warnings=%d" % (
        result_of(issues).upper(),
        sum(1 for i in issues if i["severity"] == "error"),
        sum(1 for i in issues if i["severity"] == "warning")))
    for i in issues:
        mark = "ERROR" if i["severity"] == "error" else "WARN "
        lines.append("%s %s  at %s" % (mark, i["code"], i["path"]))
        lines.append("  %s" % i["message"])
        if i.get("fix") and not quiet:
            lines.append("  fix: %s" % i["fix"])
    if not issues:
        lines.append("AIPC OK: 契约结构、语义、路径、预算全部通过")
    scope = diff_scope()
    lines.append("[scope] %s" % scope["note"])
    print("\n".join(lines))
    return 1 if result_of(issues) == "fail" else 0


def render_snapshot(contract, run_mode, issues):
    appr = contract.get("approvals") or {}
    L = [
        "# AIPC 审计快照",
        "",
        "- patch_id: `%s`" % contract.get("patch_id"),
        "- run_mode: `%s`" % run_mode,
        "- 生成者: `%s`" % (contract.get("audit") or {}).get("generated_by"),
        "- 意图: %s" % (contract.get("intent") or {}).get("summary", ""),
        "- 风险: `%s` breaking=%s" % ((contract.get("changes") or {}).get("risk_level"),
                                       (contract.get("changes") or {}).get("breaking")),
        "- 回滚: `%s` verified=%s" % ((contract.get("rollback") or {}).get("strategy"),
                                       (contract.get("rollback") or {}).get("verified")),
        "- 审批: required=%s granted=%s" % (appr.get("required"), appr.get("granted")),
        "- 边界: %s" % appr.get("boundary", ""),
        "",
        "## 文件范围",
    ]
    for p in (contract.get("target") or {}).get("files") or []:
        L.append("- `%s`" % p)
    L += ["", "## 校验结果"]
    if not issues:
        L.append("- 无 error / 无 warning")
    for i in issues:
        icon = "x" if i["severity"] == "error" else "!"
        L.append("- [%s] `%s` @ `%s`: %s" % (icon, i["code"], i["path"], i["message"]))
    L += ["", "> 只读导出，不参与校验；删除不影响流水线。"]
    return "\n".join(L)


# ---------------------------------------------------------------- 目录即测试集
def read_expect(json_path):
    side = os.path.splitext(json_path)[0] + ".expect"
    if not os.path.exists(side):
        return None
    codes = []
    with open(side, encoding="utf-8-sig") as f:
        for line in f:
            line = line.split("#")[0].strip()
            if line:
                codes.append(line)
    return codes


def run_demo(rules, strict=False):
    catalog = load_catalog()
    ok = True
    totals = {"pos": 0, "bad": 0, "demo": 0, "strict": 0}

    def check_one(path, kind):
        nonlocal ok
        _, run_mode, issues = validate(path, rules, strict=strict, catalog=catalog)
        codes = [i["code"] for i in issues]
        errs = [i for i in issues if i["severity"] == "error"]
        warns = [i for i in issues if i["severity"] == "warning"]
        expect = read_expect(path)
        rel = os.path.relpath(path, EXAMPLES)
        if expect is None and kind != "正例":
            print("[%s] %s: 缺少 .expect 期望文件，无法判定" % (kind, rel))
            return False
        expected = expect or []
        if kind == "正例":
            good = not errs and not warns
            detail = "" if good else "errors=%s warnings=%s" % (
                [i["code"] for i in errs], [i["code"] for i in warns])
        elif kind == "反例":
            good = bool(errs) and all(c in [i["code"] for i in errs] for c in expected)
            detail = "" if good else "errors=%s 期望含 %s" % ([i["code"] for i in errs], expected)
        else:  # 警告演示
            good = not errs and all(c in [i["code"] for i in warns] for c in expected)
            detail = "" if good else "errors=%s warnings=%s 期望警告 %s" % (
                [i["code"] for i in errs], [i["code"] for i in warns], expected)
        print("[%s] %s: %s %s" % (kind, rel, "通过" if good else "失败", detail))
        for i in issues:
            print("  %-5s %s  %s" % (i["severity"].upper(), i["code"], i["path"]))
        return good

    for p in sorted(glob.glob(os.path.join(EXAMPLES, "*.json"))):
        if check_one(p, "正例"):
            totals["pos"] += 1
        else:
            ok = False
    for p in sorted(glob.glob(os.path.join(EXAMPLES, "bad", "*.json"))):
        if check_one(p, "反例"):
            totals["bad"] += 1
        else:
            ok = False
    for p in sorted(glob.glob(os.path.join(EXAMPLES, "demo", "*.json"))):
        if check_one(p, "警告演示"):
            totals["demo"] += 1
        else:
            ok = False

    # --strict 语义：警告升级为阻断，同一演示文件必须从 0 变 1
    demo_files = sorted(glob.glob(os.path.join(EXAMPLES, "demo", "*.json")))
    if demo_files and not strict:
        for p in demo_files:
            _, _, issues = validate(p, rules, strict=True, catalog=catalog)
            good = result_of(issues) == "fail"
            print("[strict] %s: %s（警告升级为阻断）" % (
                os.path.relpath(p, EXAMPLES), "通过" if good else "失败"))
            if good:
                totals["strict"] += 1
            else:
                ok = False

    print("\n汇总: 正例 %d, 反例 %d, 警告演示 %d, strict 升级 %d → %s" % (
        totals["pos"], totals["bad"], totals["demo"], totals["strict"],
        "全部符合预期" if ok else "存在偏差"))
    return 0 if ok else 1


# ---------------------------------------------------------------- 码表导出
def catalog_markdown(catalog):
    L = ["| 错误码 | 级别 | 触发条件 | 修复动作 |", "|---|---|---|---|"]
    for code in sorted(catalog):
        e = catalog[code]
        sev = "error"
        if "-W-" in code:
            sev = "warning"
        if "severity_by_mode" in e:
            sev = "autonomous→warning / review→error"
        L.append("| `%s` | %s | %s | %s |" % (
            code, sev,
            str(e.get("when", "")).replace("|", "\\|"),
            str(e.get("fix", "")).replace("|", "\\|")))
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="validate.py", description="AIPC v0.3 契约校验器")
    ap.add_argument("contract", nargs="?", help="契约文件路径，通常是 aipc.json")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON（agent 用）")
    ap.add_argument("--strict", action="store_true", help="把 warning 升级为 error")
    ap.add_argument("--assume-human-review", action="store_true",
                    help="忽略 run_mode，强制按 human_review 校验（旧 CI 兼容）")
    ap.add_argument("--demo", action="store_true", help="跑 examples/ 全部正反例")
    ap.add_argument("--explain", metavar="CODE", help="打印某条错误码的判定与修法")
    ap.add_argument("--catalog", action="store_true", help="以 Markdown 输出完整码表")
    ap.add_argument("--snapshot", metavar="OUT", help="导出人类审计快照（不参与校验）")
    ap.add_argument("--rules", default=None,
                    help="规则包路径，可用逗号分隔多个；缺省合并 rules.core + rules.example")
    ap.add_argument("--evidence-root", default=None, metavar="DIR",
                    help="给了就检查 evidence 里的相对路径在该目录下是否存在（CI 用）")
    ap.add_argument("--quiet", action="store_true", help="文本输出省略 fix 行")
    args = ap.parse_args(argv)

    catalog = load_catalog()

    if args.explain:
        entry = catalog.get(args.explain)
        if not entry:
            print("未知错误码 %r。可用码见 --catalog" % args.explain, file=sys.stderr)
            return 2
        print("错误码: %s" % args.explain)
        print("标题: %s" % entry.get("title", ""))
        print("触发: %s" % entry.get("when", ""))
        print("修法: %s" % entry.get("fix", ""))
        print("文档: %s" % entry.get("doc", ""))
        return 0

    if args.catalog:
        print(catalog_markdown(catalog))
        return 0

    try:
        rules = load_rules(args.rules)
    except FileNotFoundError as e:
        print("规则文件不存在: %s" % e, file=sys.stderr)
        return 2
    except ValueError as e:
        print("规则包冲突: %s" % e, file=sys.stderr)
        return 2

    if args.demo:
        if args.strict:
            print("--demo 已内置 strict 用例，不要与 --strict 组合", file=sys.stderr)
            return 2
        return run_demo(rules)

    if not args.contract:
        ap.error("需要契约文件路径，或使用 --demo / --explain / --catalog")
    if not os.path.exists(args.contract):
        print("AIPC-E-GIT-000: 契约文件不存在 %s" % args.contract, file=sys.stderr)
        return 1

    contract, run_mode, issues = validate(
        args.contract, rules, strict=args.strict,
        assume_human_review=args.assume_human_review, catalog=catalog,
        evidence_root=args.evidence_root)

    if args.snapshot:
        if contract is None:
            return render_text(args.contract, run_mode, issues)
        text = render_snapshot(contract, run_mode, issues)
        if args.snapshot == "-":
            print(text)
        else:
            with open(args.snapshot, "w", encoding="utf-8") as f:
                f.write(text)
            print("[snapshot] 已写出 %s" % args.snapshot)
        return 0 if result_of(issues) != "fail" else 1

    return render_text(args.contract, run_mode, issues, as_json=args.json, quiet=args.quiet)


if __name__ == "__main__":
    sys.exit(main())
