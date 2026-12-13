#!/usr/bin/env python3
"""AIPC v0.3 验收锚点 ↔ junit 报告映射（CI 用，零依赖）。

契约里的 `test:tests/test_x.py::test_y` 必须能在 junit 报告里找到且未 skip，
否则视为“自报通过”（AIPC-E-TEST-002）。报告缺失报 AIPC-E-TEST-001。

用法：
  python aipc/test_map.py aipc.json --report ci/run/latest/report.xml
  python aipc/test_map.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET

BASE = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(BASE, "errors.json")


def load_catalog():
    with open(CATALOG_PATH, encoding="utf-8-sig") as f:
        return json.load(f)["codes"]


def candidates(classname, name):
    """pytest junit 的 classname+name → 可能的契约锚点写法集合。"""
    classname = (classname or "").strip()
    if not classname:
        return {name}
    parts = [p for p in classname.split(".") if p]
    if not parts:
        return {name}
    if parts[-1][:1].isupper():  # 测试类：tests.test_foo.TestClass
        module = "/".join(parts[:-1]) + ".py"
        cls = parts[-1]
        return {"%s::%s::%s" % (module, cls, name), "%s::%s" % (module, name)}
    module = "/".join(parts) + ".py"
    return {"%s::%s" % (module, name)}


def parse_report(xml_text):
    """→ {(anchor_candidate, status)}，status ∈ {passed, skipped, failed}"""
    root = ET.fromstring(xml_text)
    out = {}
    for case in root.iter("testcase"):
        status = "passed"
        for child in case:
            tag = child.tag.lower()
            if tag in ("failure", "error"):
                status = "failed"
            elif tag == "skipped":
                status = "skipped"
        for cand in candidates(case.get("classname"), case.get("name")):
            out[cand] = status if status != "passed" else out.get(cand, "passed")
    return out


def anchors_of(contract):
    out = []
    for item in (contract.get("spec") or {}).get("acceptance") or []:
        if isinstance(item, str) and item.startswith("test:"):
            out.append(item[5:].strip())
    return out


def check(contract, report_map, catalog):
    issues = []

    def add(code, path, message):
        entry = catalog.get(code, {})
        issues.append({"code": code, "severity": "error", "path": path,
                       "message": message, "fix": entry.get("fix", ""),
                       "doc": entry.get("doc", "")})

    for i, anchor in enumerate(anchors_of(contract)):
        status = report_map.get(anchor)
        if status is None:
            add("AIPC-E-TEST-002", "spec.acceptance[%d]" % i,
                "报告中没有用例 %s（检查锚点写法或该用例是否根本没跑）" % anchor)
        elif status == "skipped":
            add("AIPC-E-TEST-002", "spec.acceptance[%d]" % i,
                "用例 %s 被 skip，skip 不算验收证据" % anchor)
        elif status == "failed":
            add("AIPC-E-TEST-002", "spec.acceptance[%d]" % i,
                "用例 %s 在报告中为 failed，但契约声明 results=pass" % anchor)
    return issues


def render(issues, as_json):
    if as_json:
        payload = {
            "tool": "aipc-test-map",
            "result": "fail" if issues else "pass",
            "counts": {"error": len(issues), "warning": 0},
            "issues": issues,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1 if issues else 0
    for i in issues:
        print("%s: %s" % (i["code"], i["message"]))
        if i.get("fix"):
            print("  fix: %s" % i["fix"])
    if not issues:
        print("[aipc-test-map] OK: 所有验收锚点均在报告中通过")
    return 1 if issues else 0


SAMPLE_XML = """<?xml version="1.0"?>
<testsuites>
  <testsuite name="pytest">
    <testcase classname="tests.test_query_cache" name="test_cache_hit_increment"/>
    <testcase classname="tests.test_query_cache" name="test_cache_miss"/>
    <testcase classname="tests.test_api" name="test_contract"/>
    <testcase classname="tests.test_api.TestRoutes" name="test_list"/>
    <testcase classname="tests.test_api" name="test_slow"><skipped/></testcase>
    <testcase classname="tests.test_api" name="test_broken"><failure/></testcase>
  </testsuite>
</testsuites>
"""


def self_test():
    cat = load_catalog()
    report = parse_report(SAMPLE_XML)
    contract = {"spec": {"acceptance": [
        "test:tests/test_query_cache.py::test_cache_hit_increment",   # 命中
        "test:tests/test_api.py::TestRoutes::test_list",               # 测试类
        "test:tests/test_api.py::test_slow",                           # skip
        "test:tests/test_api.py::test_broken",                         # failed
        "test:tests/test_api.py::test_missing",                        # 不存在
        "manual:压测 p99 不退化",                                       # 非 test 锚点，不参与
    ]}}
    issues = check(contract, report, cat)
    codes = [i["code"] for i in issues]
    cases = [
        ("命中 2 条（模块级 + 测试类）", len(codes) == 3),
        ("skip 被判不可用", any("skip" in i["message"] for i in issues)),
        ("failed 被判不可用", any("failed" in i["message"] for i in issues)),
        ("缺失用例被报", any("test_missing" in i["message"] for i in issues)),
        ("manual 锚点不参与映射", len(anchors_of(contract)) == 5),
    ]
    ok = all(v for _, v in cases)
    for name, v in cases:
        print("[%s] %s" % ("PASS" if v else "FAIL", name))
    print("\nself-test: %s" % ("通过" if ok else "失败"))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="test_map.py")
    ap.add_argument("contract", nargs="?", default="aipc.json")
    ap.add_argument("--report", default="ci/run/latest/report.xml")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    catalog = load_catalog()

    if args.self_test:
        return self_test()

    if not os.path.exists(args.report):
        issues = [{"code": "AIPC-E-TEST-001", "severity": "error", "path": args.report,
                   "message": "未找到 junit 报告: %s" % args.report,
                   "fix": "确认 pytest 以 --junit-xml 运行且路径一致",
                   "doc": "RFC §4.4"}]
        return render(issues, args.json)
    with open(args.contract, encoding="utf-8-sig") as f:
        contract = json.load(f)
    with open(args.report, encoding="utf-8-sig") as f:
        report = parse_report(f.read())
    return render(check(contract, report, catalog), args.json)


if __name__ == "__main__":
    sys.exit(main())
