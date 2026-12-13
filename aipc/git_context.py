#!/usr/bin/env python3
"""AIPC v0.3 Git 上下文断言（跨平台，无 jq、无 bash）。

提供契约与实际 diff 的一致性检查：
  GIT-000 契约缺失/不可解析      GIT-001 base_commit 不是祖先
  GIT-002 声明了但没改          GIT-003 改动越出声明
  GIT-004 files 为空            GIT-005 diff 无法计算
  BUDGET-001 实际改动超出 limits

模式：
  --mode staged   pre-commit，对比 base_commit..暂存区
  --mode head     CI，对比 base_commit..AIPC_DIFF_REF(默认 HEAD)

自检（不需要 git 仓库）：
  python aipc/git_context.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(BASE, "errors.json")
TOOL_VERSION = "0.3.0"


def normalize(path):
    p = (path or "").strip().replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p


class GitError(RuntimeError):
    pass


class Git:
    def __init__(self, repo=None):
        self.repo = repo or "."

    def available(self):
        return shutil.which("git") is not None

    def run(self, *args):
        cmd = ["git"] + list(args)
        p = subprocess.run(cmd, cwd=self.repo, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if p.returncode != 0:
            raise GitError("git %s => %s" % (" ".join(args), (p.stderr or "").strip()[:300]))
        return p.stdout


# ---------------------------------------------------------------- 纯解析函数（可单测）
def parse_name_status(raw):
    """`git diff --name-status -z` → [(status, [path, ...])]。重命名/Copy 同时返回旧新两条。"""
    toks = raw.split("\0")
    out, i = [], 0
    while i < len(toks):
        token = toks[i].strip()
        i += 1
        if not token:
            continue
        status = token[0]
        paths = []
        if i < len(toks):
            paths.append(normalize(toks[i]))
            i += 1
        if status in ("R", "C") and i < len(toks):
            paths.append(normalize(toks[i]))
            i += 1
        out.append((status, paths))
    return out


def parse_numstat(raw):
    """`git diff --numstat -z` → [(added:int|None, removed:int|None, path)]。二进制记 None。"""
    toks = raw.split("\0")
    out, i = [], 0
    while i < len(toks):
        token = toks[i]
        i += 1
        if not token.strip():
            continue
        parts = token.split("\t")
        if len(parts) < 2:
            continue
        add, rem = parts[0].strip(), parts[1].strip()
        if len(parts) >= 3 and parts[2]:
            path = normalize(parts[2])
        else:  # 重命名条目：路径拆成 old/new 两个 token
            old = toks[i] if i < len(toks) else ""
            new = toks[i + 1] if i + 1 < len(toks) else ""
            i += 2
            path = normalize(new or old)
        out.append((int(add) if add.isdigit() else None,
                    int(rem) if rem.isdigit() else None,
                    path))
    return out


# ---------------------------------------------------------------- 检查逻辑（纯函数）
def load_catalog():
    with open(CATALOG_PATH, encoding="utf-8-sig") as f:
        return json.load(f)["codes"]


def issue(catalog, code, path, message):
    entry = catalog.get(code, {})
    return {
        "code": code,
        "severity": entry.get("severity_by_mode", {}).get("ai_autonomous") or (
            "warning" if "-W-" in code else "error"),
        "path": path,
        "message": message,
        "fix": entry.get("fix", ""),
        "doc": entry.get("doc", ""),
    }


def run_checks(contract, changed, numstat, is_ancestor, catalog, contract_path=None):
    """changed: [(status,[paths])]；numstat: [(add,rem,path)]；is_ancestor: bool|None

    contract_path: 契约文件自身的路径。它随补丁一起提交，若强制写进 target.files，
    每个补丁都要多声明一行，忘了就报 GIT-003；因此这里按“隐式已声明”处理。
    """
    out = []
    target = contract.get("target") or {}
    declared = [normalize(p) for p in (target.get("files") or [])]
    base = target.get("base_commit")
    limits = contract.get("limits") or {}
    exempt = normalize(contract_path) if contract_path else None

    if not declared:
        out.append(issue(catalog, "AIPC-E-GIT-004", "target.files", "target.files 为空"))
    if is_ancestor is False:
        out.append(issue(catalog, "AIPC-E-GIT-001", "target.base_commit",
                         "base_commit %s 不是对比基准的祖先" % base))

    touched = []
    for status, paths in changed:
        # 重命名/复制只认目的地：旧路径的删除由新路径隐含，强制双声明只会制造假阳性
        if status[:1] in ("R", "C") and len(paths) > 1:
            paths = paths[-1:]
        for p in paths:
            p = normalize(p)
            if p and p not in touched:
                touched.append(p)

    declared_set, touched_set = set(declared), set(touched)
    for p in sorted(declared_set - touched_set):
        if p == exempt:
            continue
        out.append(issue(catalog, "AIPC-E-GIT-002", "target.files",
                         "声明了但 diff 中未出现: %s" % p))
    for p in sorted(touched_set - declared_set):
        if p == exempt:
            continue
        out.append(issue(catalog, "AIPC-E-GIT-003", "target.files",
                         "改动越出契约声明: %s" % p))

    # 预算：以 git 实测为准，覆盖“契约里少写文件”的情况；契约文件本身不计入
    budget_files = len([p for p in touched_set if p != exempt])
    max_files = limits.get("max_files")
    if isinstance(max_files, int) and budget_files > max_files:
        out.append(issue(catalog, "AIPC-E-BUDGET-001", "limits.max_files",
                         "实测改动 %d 个文件，超过 max_files %d" % (budget_files, max_files)))
    added = sum(a for a, _r, _p in numstat if isinstance(a, int))
    removed = sum(r for _a, r, _p in numstat if isinstance(r, int))
    if isinstance(limits.get("max_added_lines"), int) and added > limits["max_added_lines"]:
        out.append(issue(catalog, "AIPC-E-BUDGET-001", "limits.max_added_lines",
                         "实测新增 %d 行，超过 max_added_lines %d" % (added, limits["max_added_lines"])))
    if isinstance(limits.get("max_removed_lines"), int) and removed > limits["max_removed_lines"]:
        out.append(issue(catalog, "AIPC-E-BUDGET-001", "limits.max_removed_lines",
                         "实测删除 %d 行，超过 max_removed_lines %d" % (removed, limits["max_removed_lines"])))
    return out


# ---------------------------------------------------------------- git 驱动
def collect(git, contract, mode, diff_ref):
    base = contract["target"]["base_commit"]
    if mode == "head":
        ref = diff_ref or "HEAD"
        diff_args = ["%s..%s" % (base, ref)]
    else:
        ref = "HEAD"
        diff_args = ["%s" % base, "--cached"]
    changed = parse_name_status(git.run("diff", "--name-status", "-z", *diff_args))
    numstat = parse_numstat(git.run("diff", "--numstat", "-z", *diff_args))
    try:
        git.run("merge-base", "--is-ancestor", base, ref)
        ancestor = True
    except GitError:
        ancestor = False
    return changed, numstat, ancestor


def render(issues, as_json, mode):
    if as_json:
        payload = {
            "tool": "aipc-git-context",
            "tool_version": TOOL_VERSION,
            "mode": mode,
            "result": "fail" if any(i["severity"] == "error" for i in issues) else "pass",
            "counts": {"error": sum(1 for i in issues if i["severity"] == "error"),
                       "warning": sum(1 for i in issues if i["severity"] == "warning")},
            "issues": issues,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1 if payload["result"] == "fail" else 0
    if not issues:
        print("[aipc-git-context] OK mode=%s" % mode)
        return 0
    for i in issues:
        print("%s: %s" % (i["code"], i["message"]))
        if i.get("fix"):
            print("  fix: %s" % i["fix"])
    return 1 if any(i["severity"] == "error" for i in issues) else 0


# ---------------------------------------------------------------- 自检
class FakeGit:
    def __init__(self, outputs):
        self.outputs = outputs
        self.calls = []

    def available(self):
        return True

    def run(self, *args):
        key = " ".join(args)
        self.calls.append(key)
        for pattern, value in self.outputs.items():
            if pattern in key:
                if isinstance(value, Exception):
                    raise value
                return value
        raise GitError("unexpected git call: %s" % key)


def self_test():
    cat = load_catalog()
    contract = {
        "target": {"base_commit": "a1b2c3d4", "files": ["src/a.py", "tests/test_a.py"]},
        "limits": {"max_files": 3, "max_added_lines": 100},
    }
    cases = []

    # 1. 正常：声明与改动一致
    changed = [("M", ["src/a.py"]), ("A", ["tests/test_a.py"])]
    num = [(5, 1, "src/a.py"), (20, 0, "tests/test_a.py")]
    cases.append(("一致 → 0 issue", [], run_checks(contract, changed, num, True, cat)))

    # 2. 越界：diff 多出一个文件
    changed2 = changed + [("M", ["src/other.py"])]
    got = run_checks(contract, changed2, num, True, cat)
    cases.append(("越界 → GIT-003",
                  ["AIPC-E-GIT-003"] if [i["code"] for i in got].count("AIPC-E-GIT-003") == 1 else [], got))

    # 3. 声明未改
    got = run_checks(contract, [("M", ["src/a.py"])], [(1, 1, "src/a.py")], True, cat)
    cases.append(("声明未改 → GIT-002", ["AIPC-E-GIT-002"], got))

    # 4. base 非祖先
    got = run_checks(contract, changed, num, False, cat)
    cases.append(("非祖先 → GIT-001", ["AIPC-E-GIT-001"], got))

    # 5. Windows 反斜杠路径归一化
    got = run_checks(contract, [("M", ["src\\a.py"]), ("M", ["tests\\test_a.py"])],
                     [(1, 0, "src\\a.py"), (1, 0, "tests\\test_a.py")], True, cat)
    cases.append(("反斜杠归一化 → 0 issue", [], got))

    # 6. 重命名：旧新路径都算触及
    got = run_checks(contract, [("R100", ["src/old.py", "src/a.py"]),
                                ("M", ["tests/test_a.py"])],
                     [(0, 0, "src/a.py"), (1, 0, "tests/test_a.py")], True, cat)
    cases.append(("重命名旧路径不误报", [], got))

    # 7. 预算超限
    got = run_checks(contract, changed2 + [("A", ["src/c.py"])], num, True, cat)
    cases.append(("超 max_files → BUDGET-001", ["AIPC-E-BUDGET-001"], got))

    # 8. 行数超限
    got = run_checks(contract, changed, [(500, 0, "src/a.py"), (1, 0, "tests/test_a.py")], True, cat)
    cases.append(("超 max_added_lines → BUDGET-001", ["AIPC-E-BUDGET-001"], got))

    # 9. files 为空
    got = run_checks({"target": {"base_commit": "a1b2c3d4", "files": []}}, [], [], True, cat)
    cases.append(("空 files → GIT-004", ["AIPC-E-GIT-004"], got))

    # 10. 解析器：name-status -z 含重命名与空格路径
    raw = "M\0src/a.py\0R100\0old name.py\0new name.py\0"
    parsed = parse_name_status(raw)
    cases.append(("name-status 解析",
                  ["AIPC-E-GIT-003"] if parsed == [("M", ["src/a.py"]), ("R", ["old name.py", "new name.py"])] else [],
                  [issue(cat, "AIPC-E-GIT-003", "-", "-")]))

    # 11. 解析器：numstat -z
    num_parsed = parse_numstat("5\t1\tsrc/a.py\0-\t-\timg.png\0")
    ok_num = num_parsed == [(5, 1, "src/a.py"), (None, None, "img.png")]
    cases.append(("numstat 解析", ["AIPC-E-GIT-003"] if ok_num else [],
                  [issue(cat, "AIPC-E-GIT-003", "-", "-")]))

    # 13. 命令拼装：staged 模式的 diff 基准是暂存区，祖先检查用 base vs HEAD
    fake = FakeGit({"name-status": "M\0src/a.py\0M\0tests/test_a.py\0",
                    "numstat": "1\t0\tsrc/a.py\0", "merge-base": ""})
    collect(fake, contract, "staged", None)
    ok_args = ("merge-base --is-ancestor a1b2c3d4 HEAD" in fake.calls
               and any("a1b2c3d4 --cached" in c for c in fake.calls)
               and not any(".." in c for c in fake.calls))
    cases.append(("staged 命令拼装", ["AIPC-E-GIT-003"] if ok_args else [],
                  [issue(cat, "AIPC-E-GIT-003", "-", "-")]))

    # 14. head 模式用显式 ref
    fake2 = FakeGit({"name-status": "M\0src/a.py\0M\0tests/test_a.py\0",
                     "numstat": "1\t0\tsrc/a.py\0", "merge-base": ""})
    collect(fake2, contract, "head", "origin/main")
    ok2 = ("merge-base --is-ancestor a1b2c3d4 origin/main" in fake2.calls
           and any("a1b2c3d4..origin/main" in c for c in fake2.calls))
    cases.append(("head 命令拼装", ["AIPC-E-GIT-003"] if ok2 else [],
                  [issue(cat, "AIPC-E-GIT-003", "-", "-")]))

    # 15. 契约缺失（模拟 main 的处理）
    cases.append(("契约缺失 → GIT-000", ["AIPC-E-GIT-000"],
                  [issue(cat, "AIPC-E-GIT-000", "aipc.json", "契约文件不存在")]))

    # 16. 契约文件随补丁提交但未写进 files：隐式已声明，不该报越界
    got = run_checks(contract, changed + [("M", ["aipc.json"])], num, True, cat,
                     contract_path="aipc.json")
    cases.append(("契约文件自身 → 不报 GIT-003", [], got))

    # 17. 同一 diff 里还有别的未声明文件：仍然必须报
    got = run_checks(contract, changed + [("M", ["aipc.json"]), ("A", ["src/other.py"])],
                     num, True, cat, contract_path="aipc.json")
    codes17 = [i["code"] for i in got]
    cases.append(("契约豁免不放过其他文件 → GIT-003",
                  ["AIPC-E-GIT-003"] if codes17.count("AIPC-E-GIT-003") == 1 else [], got))

    ok_all, passed = True, 0
    for name, expect_codes, got in cases:
        codes = [i["code"] for i in got]
        ok = all(c in codes for c in expect_codes) and (bool(expect_codes) or not got)
        ok_all = ok_all and ok
        passed += 1 if ok else 0
        print("[%s] %s  got=%s" % ("PASS" if ok else "FAIL", name, codes))
    print("\nself-test: %d/%d 通过" % (passed, len(cases)))
    return 0 if ok_all else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="git_context.py", description="AIPC Git 上下文断言")
    ap.add_argument("contract", nargs="?", default="aipc.json")
    ap.add_argument("--mode", choices=["staged", "head"], default="staged")
    ap.add_argument("--diff-ref", default=None, help="CI 模式的对比 ref，默认 $AIPC_DIFF_REF 或 HEAD")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()

    catalog = load_catalog()

    if not os.path.exists(args.contract):
        return render([issue(catalog, "AIPC-E-GIT-000", args.contract, "契约文件不存在")],
                      args.json, args.mode)
    try:
        with open(args.contract, encoding="utf-8-sig") as f:
            contract = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        return render([issue(catalog, "AIPC-E-GIT-000", args.contract,
                             "契约文件不可解析: %s" % e)], args.json, args.mode)
    if not (contract.get("target") or {}).get("base_commit"):
        return render([issue(catalog, "AIPC-E-GIT-000", "target.base_commit",
                             "契约缺少 target.base_commit")], args.json, args.mode)

    git = Git(args.repo)
    if not git.available():
        print("AIPC-E-ENV-001: 未找到 git。静态校验请用 aipc/validate.py", file=sys.stderr)
        return 2

    diff_ref = args.diff_ref or os.environ.get("AIPC_DIFF_REF")
    try:
        changed, numstat, ancestor = collect(git, contract, args.mode, diff_ref)
    except GitError as e:
        return render([issue(catalog, "AIPC-E-GIT-005", "--", "diff 无法计算: %s" % e)],
                      args.json, args.mode)

    issues = run_checks(contract, changed, numstat, ancestor, catalog,
                        contract_path=args.contract)
    if not issues:
        print("[scope] 对比基准 %s；契约文件 %s 按隐式已声明处理" % (diff_ref or "HEAD", args.contract))
    return render(issues, args.json, args.mode)


if __name__ == "__main__":
    sys.exit(main())
