#!/usr/bin/env python3
"""AIPC v0.3 validator — AI‑first 改造版.
相对 v0.2 的改动:
  [1] run_mode 缺失时默认 ai_autonomous（JSON Schema 的 default 只是注解，必须在此实现）
  [2] 三态输出: error / warning / pass。warning 前缀 AIPC‑W‑*，不改变退出码
  [3] SEM‑001 / SEM‑003 分模式:
        ai_autonomous  -> 警告（不阻断）
        human_review   -> 阻断错误
  [4] 新增 export‑snapshot 子命令: 导出人类审计快照，不参与校验
  [5] 新增 --assume‑human‑review: 兼容开关，让存量 CI 恢复 v0.2 行为
  [6] 新增 --strict: 把 warning 也视为 error
  [7] --demo 扩展: 支持"警告期望"断言（demo/ 目录）
安全层完全不削弱:
  SCHEMA‑* / GIT‑* / RULE‑001 / SEM‑002 / SEM‑004 在所有模式下都是硬阻断。
未实跑验证项（诚实标注）:
  本文件逻辑自洽，但沙箱无 jsonschema 与 git 仓库，未实跑。
  运行前需: pip install jsonschema；--demo 的期望输出需在真实环境确认。
"""
import argparse
import glob
import json
import os
import sys
BASE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(BASE, "schema", "aipc.schema.v0.3.json")
RULES_PATH = os.path.join(BASE, "rules", "rules.example.v0.1.json")
EXAMPLES = os.path.join(BASE, "..", "examples")
# 审批类约束: 分模式
APPROVAL_CODES = {"AIPC‑E‑SEM‑001", "AIPC‑E‑SEM‑003"}
# 安全类约束: 永不降级
SECURITY_CODES = {"AIPC‑E‑SEM‑002", "AIPC‑E‑SEM‑004", "AIPC‑E‑RULE‑001"}

def load_json(p):
    with open(p, encoding="utf‑8") as f:
        return json.load(f)

def resolve_run_mode(contract, assume_human_review):
    if assume_human_review:
        return "human_review"
    return contract.get("run_mode", "ai_autonomous")

def check_semantics(contract, rules, run_mode):
    """返回 (errors, warnings)，元素为 (code, msg)。"""
    errors, warnings = [], []
    appr = contract.get("approvals", {}) or {}
    req = appr.get("required", []) or []
    got = appr.get("granted", []) or []
    changes = contract.get("changes", {}) or {}
    ver = contract.get("verification", {}) or {}
    rb = contract.get("rollback", {}) or {}

    def emit(code, msg):
        # 审批类: 分模式; 安全类: 永远 error
        if code in APPROVAL_CODES and run_mode == "ai_autonomous":
            warnings.append(("AIPC‑W‑" + code.split("-", 2)[2], msg))
        else:
            errors.append((code, msg))

    # SEM‑001: granted ⊇ required
    missing = [p for p in req if p not in got]
    if missing:
        emit("AIPC‑E‑SEM‑001",
             "approvals.granted 未覆盖 approvals.required: " + ", ".join(missing))

    # SEM‑003: breaking / high risk 的审批要求
    is_breaking = bool(changes.get("breaking")) or changes.get("risk_level") == "high"
    if is_breaking:
        if run_mode == "human_review":
            if not any(p.startswith("human:") for p in req):
                emit("AIPC‑E‑SEM‑003",
                     "human_review 模式下 breaking/high 变更必须在 required 中含 human:* 批准")
        else:
            # 精化版: 自主模式不强制人类，但要求至少一个审批主体
            if not req:
                emit("AIPC‑E‑SEM‑003",
                     "ai_autonomous 模式下 breaking/high 变更必须声明至少一个审批主体 (human:/ai:/policy_engine:)")

    # SEM‑002: pass 必须有证据 (安全层，永不降级)
    if ver.get("results") == "pass" and not (ver.get("evidence") or []):
        emit("AIPC‑E‑SEM‑002", "verification.results=pass 但 evidence 为空")

    # SEM‑004: revert 必须有 command (安全层)
    if rb.get("strategy") == "revert" and not (rb.get("command") or "").strip():
        emit("AIPC‑E‑SEM‑004", "rollback.strategy=revert 但 rollback.command 缺失")

    # RULE‑001: 规则必须登记 (安全层)
    registered = set((rules or {}).get("rules", {}).keys()) if isinstance(rules, dict) else set()
    for rid in (contract.get("constraints", {}) or {}).get("rules", []) or []:
        if registered and rid not in registered:
            emit("AIPC‑E‑RULE‑001", f"规则 rule_id '{rid}' 未在规则文件中登记")
    return errors, warnings

def validate_contract(path, rules, strict=False, assume_human_review=False):
    contract = load_json(path)
    run_mode = resolve_run_mode(contract, assume_human_review)
    errors, warnings = [], []
    # 1. Schema
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        sys.stderr.write("需要 jsonschema: pip install jsonschema\n")
        sys.exit(2)
    schema = load_json(SCHEMA_PATH)
    validator = Draft202012Validator(schema)
    for e in sorted(validator.iter_errors(contract), key=lambda x: list(x.path)):
        errors.append(("AIPC‑E‑SCHEMA‑001", e.message))
    # 2. 语义
    sem_err, sem_warn = check_semantics(contract, rules, run_mode)
    errors.extend(sem_err)
    warnings.extend(sem_warn)
    if strict:
        errors.extend((w[0].replace("AIPC‑W‑", "AIPC‑E‑"), "[strict] " + w[1]) for w in warnings)
        warnings = []
    return contract, run_mode, errors, warnings

def render_snapshot(contract, run_mode, errors, warnings):
    """人类审计快照。只读，不参与校验。"""
    L = []
    L.append(f"# AIPC 审计快照")
    L.append("")
    L.append(f"- patch_id: `{contract.get('patch_id')}`")
    L.append(f"- run_mode: `{run_mode}`")
    L.append(f"- 意图: {contract.get('intent', {}).get('summary', '')}")
    L.append(f"- 风险: `{contract.get('changes', {}).get('risk_level')}` / breaking={contract.get('changes', {}).get('breaking')}")
    L.append(f"- 回滚: `{contract.get('rollback', {}).get('strategy')}` verified={contract.get('rollback', {}).get('verified')}")
    L.append("")
    L.append("## 校验结果")
    for c, m in errors:
        L.append(f"- ❌ `{c}`: {m}")
    for c, m in warnings:
        L.append(f"- ⚠️ `{c}`: {m}")
    if not errors and not warnings:
        L.append("- ✅ 无 error / 无 warning")
    L.append("")
    L.append("> 本快照仅为人类阅读导出，不参与校验，删除不影响 CI。")
    return "\n".join(L)

def run_demo(assume_human_review):
    """目录即测试集。
    - examples/*.json        正例: 期望 0 error
    - examples/bad/*.json    反例: 期望 >=1 error
    - examples/demo/*.json   警告演示: 期望 0 error 且 >=1 warning
    """
    rules = load_json(RULES_PATH)
    ok = True
    summary = {"pos": 0, "bad": 0, "demo": 0}
    for p in sorted(glob.glob(os.path.join(EXAMPLES, "*.json"))):
        _, _, errs, _ = validate_contract(p, rules, assume_human_review=assume_human_review)
        status = "PASS" if not errs else "FAIL"
        print(f"[正例] {p}: {status}")
        if errs:
            ok = False
            for c, m in errs:
                print(f"  {c}: {m}")
        else:
            summary["pos"] += 1
    for p in sorted(glob.glob(os.path.join(EXAMPLES, "bad", "*.json"))):
        _, _, errs, warns = validate_contract(p, rules, assume_human_review=assume_human_review)
        status = "拦截 ✓" if errs else "未拦截 ✗"
        print(f"[反例] {p}: {status}")
        if not errs:
            ok = False
        else:
            summary["bad"] += 1
            for c, m in errs:
                print(f"  {c}: {m}")
    for p in sorted(glob.glob(os.path.join(EXAMPLES, "demo", "*.json"))):
        _, _, errs, warns = validate_contract(p, rules, assume_human_review=assume_human_review)
        status = "警告演示 ✓" if (not errs and warns) else "警告演示 ✗"
        print(f"[演示] {p}: {status}")
        if errs or not warns:
            ok = False
        else:
            summary["demo"] += 1
            for c, m in warns:
                print(f"  {c}: {m}")
    print(f"\n汇总: 正例 {summary['pos']} 通过, 反例 {summary['bad']} 拦截, 警告演示 {summary['demo']} 符合预期")
    return 0 if ok else 1

def main():
    ap = argparse.ArgumentParser(prog="validate_aipc.py")
    ap.add_argument("contract", nargs="?")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--strict", action="store_true", help="warning 也视为 error")
    ap.add_argument("--assume‑human‑review", action="store_true",
                    help="兼容开关: 忽略契约里的 run_mode，强制按 human_review 校验")
    sub = ap.add_subparsers(dest="cmd")
    sp = sub.add_parser("export‑snapshot", help="导出人类审计快照（不参与校验）")
    sp.add_argument("contract")
    sp.add_argument("-o", "--out", default="-")
    args = ap.parse_args()
    if args.cmd == "export‑snapshot":
        rules = load_json(RULES_PATH)
        contract, run_mode, errs, warns = validate_contract(
            args.contract, rules, strict=args.strict,
            assume_human_review=args.assume_human_review)
        text = render_snapshot(contract, run_mode, errs, warns)
        if args.out == "-":
            print(text)
        else:
            with open(args.out, "w", encoding="utf‑8") as f:
                f.write(text)
            print(f"[snapshot] 已写出 {args.out}")
        return 0
    if args.demo:
        return run_demo(args.assume_human_review)
    if not args.contract:
        ap.error("需要契约文件路径，或使用 --demo")
    contract, run_mode, errs, warns = validate_contract(
        args.contract, load_json(RULES_PATH), strict=args.strict,
        assume_human_review=args.assume_human_review)
    print(f"[run_mode] {run_mode}")
    for c, m in errs:
        print(f"{c}: {m}", file=sys.stderr)
    for c, m in warns:
        print(f"{c}: {m}", file=sys.stderr)
    if errs:
        print(f"[exit_code] 1")
        return 1
    print(f"[exit_code] 0")
    return 0

if __name__ == "__main__":
    sys.exit(main())
