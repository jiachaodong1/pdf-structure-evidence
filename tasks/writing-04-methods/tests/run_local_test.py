#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地自测：跑通「摄取 → 补答 → 复核 → apply → validate → export」，
并执行 5 个负例验证检查器能拦住常见错误。

用法（在 skill/ 目录下）：
  python3 tests/run_local_test.py
  python3 tests/run_local_test.py --python python3
  python3 tests/run_local_test.py --pdf /path/to/public.pdf

说明：mock 材料为公开论文节选 + 合成配置/日志/数据说明/脚本；
answers.json 是模拟 Agent 的补答（测试数据，不是正式案例答案）。
"""

import argparse
import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
CASE = SKILL / "tests/mock_case/input"
ANSWERS = SKILL / "tests/mock_case/answers.json"


def run(args, ok_codes=(0,)):
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode not in ok_codes:
        print("命令失败(%s)：%s\nSTDOUT:\n%s\nSTDERR:\n%s"
              % (r.returncode, " ".join(str(a) for a in args),
                 r.stdout[-1500:], r.stderr[-1500:]))
        raise SystemExit(1)
    return r


def json_out(r):
    try:
        return json.loads(r.stdout)
    except Exception:
        print("输出不是 JSON：\n%s\n%s" % (r.stdout[-1000:], r.stderr[-1000:]))
        raise SystemExit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default="python3")
    ap.add_argument("--pdf", help="可选：公开 PDF 路径，额外测试 PDF 摄取")
    args = ap.parse_args()
    py = args.python
    tmp = Path(tempfile.mkdtemp(prefix="methods-test-"))
    work, out = tmp / "work", tmp / "output"
    results = {}

    print("== 1. run_case.py（摄取 + 事实抽取 + 契约草稿）")
    r = run([py, str(SKILL / "scripts/run_case.py"),
             "--input", str(CASE), "--output", str(out), "--work", str(work)])
    d = json_out(r)
    assert d["materials"] == 5, d
    assert d["facts"]["facts"] > 40, d["facts"]
    assert d["facts"]["parameters"] >= 20, d["facts"]
    assert d["facts"]["conflicts"] == 1, d["facts"]
    assert set(["methods_section", "experimental_setup", "parameters",
                "evidence"]).issubset(set(d["contract_fields"])), d
    assert (work / "facts.json").is_file()
    assert (work / "answers.template.json").is_file()
    assert (work / "case_brief.md").is_file()
    results["run_case"] = {"materials": d["materials"],
                           "facts": d["facts"],
                           "conflicts": d["conflicts"],
                           "gaps": d["gaps"],
                           "status": d["status"]}
    print("   materials=%d facts=%d params=%d conflicts=%d gaps=%d status=%s"
          % (d["materials"], d["facts"]["facts"], d["facts"]["parameters"],
             d["conflicts"], d["gaps"], d["status"]))

    print("== 2. methods_checks.py all（正向）")
    r = run([py, str(SKILL / "scripts/methods_checks.py"), "all",
             "--work", str(work), "--answers", str(ANSWERS)])
    c = json_out(r)
    assert c["ok"], json.dumps(c, ensure_ascii=False)[:1200]
    assert c["score"] >= 75, c["score"]
    assert c["params"]["unknown_count"] == 0, c["params"]
    assert c["evidence"]["unverified_count"] == 0, c["evidence"]
    results["checks"] = {"ok": c["ok"], "score": c["score"],
                         "unknown_numbers": c["params"]["unknown_count"],
                         "evidence_verified": c["evidence"]["verified"]}
    print("   ok=True score=%d unknown=0 evidence=%d"
          % (c["score"], c["evidence"]["verified"]))

    print("== 3. apply + validate")
    run([py, str(SKILL / "scripts/contract.py"), "apply",
         "--result", str(out / "result.json"),
         "--patch", str(ANSWERS), "--case", str(CASE / "case.json")])
    r = run([py, str(SKILL / "scripts/contract.py"), "validate",
             "--result", str(out / "result.json"),
             "--case", str(CASE / "case.json"), "--work", str(work)])
    v = json_out(r)
    assert v["ok"], json.dumps(v["issues"], ensure_ascii=False)[:1500]
    assert v["status"] == "success", v["status"]
    assert v["pending_fields"] == [], v["pending_fields"]
    assert v["evidence_unverified"] == 0, v
    assert v["parameter_issues"] == 0, v
    assert v["coverage"]["score"] >= 75, v["coverage"]
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["pending_fields"] == [], result["pending_fields"]
    assert len(result["parameters"]) >= 20
    results["validate"] = {"ok": v["ok"], "status": v["status"],
                           "evidence_checked": v["evidence_checked"],
                           "parameter_rows": v["parameter_rows"],
                           "coverage": v["coverage"]["score"]}
    print("   ok=True status=success evidence=%d params=%d coverage=%d"
          % (v["evidence_checked"], v["parameter_rows"], v["coverage"]["score"]))

    print("== 4. export")
    r = run([py, str(SKILL / "scripts/contract.py"), "export",
             "--result", str(out / "result.json"), "--out", str(out)])
    e = json_out(r)
    assert Path(e["outputs"]["methods"]).is_file()
    assert Path(e["outputs"]["review_notes"]).is_file()
    methods_md = Path(e["outputs"]["methods"]).read_text(encoding="utf-8")
    assert "Parameter table" in methods_md or "参数表" in methods_md
    assert "Methods and Experimental Setup" in methods_md
    results["export"] = e["outputs"]
    print("   methods.md / review_notes.md 已生成")

    print("== 5. 负例（单点破坏，检查器应失败）")
    answers = json.loads(ANSWERS.read_text(encoding="utf-8"))

    # 5.1 编造数字
    bad = copy.deepcopy(answers)
    bad["methods_section"] = bad["methods_section"].replace(
        "batch size 32", "batch size 64")
    p = tmp / "neg1.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    r = run([py, str(SKILL / "scripts/methods_checks.py"), "params",
             "--work", str(work), "--answers", str(p)], ok_codes=(0, 1))
    n = json_out(r)
    assert not n["ok"] and n["unknown_count"] >= 1, n
    results["neg_fabricated_number"] = {"unknown": n["unknown_count"]}

    # 5.2 静默冲突
    bad = copy.deepcopy(answers)
    bad["methods_section"] = "We train a Transformer on WMT 2014 English-German."
    bad["confirm_items"] = []
    bad["uncertainty"] = []
    p = tmp / "neg2.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    r = run([py, str(SKILL / "scripts/methods_checks.py"), "params",
             "--work", str(work), "--answers", str(p)], ok_codes=(0, 1))
    n = json_out(r)
    assert not n["ok"] and n["conflicts_uncovered"], n
    results["neg_silent_conflict"] = n["conflicts_uncovered"]

    # 5.3 缺六要素
    bad = copy.deepcopy(answers)
    bad["controls"] = []
    bad["limitations"] = []
    p = tmp / "neg3.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    r = run([py, str(SKILL / "scripts/methods_checks.py"), "coverage",
             "--answers", str(p)], ok_codes=(0, 1))
    n = json_out(r)
    assert not n["ok"] and set(["controls", "limitations"]).issubset(
        set(n["missing"])), n
    results["neg_missing_elements"] = n["missing"]

    # 5.4 证据 quote 不存在
    bad = copy.deepcopy(answers)
    bad["evidence"] = [{"field": "methods_section",
                        "material": "paper_methods_excerpt.md",
                        "locator": "lines 15-15",
                        "quote": "This sentence does not exist in any material."}]
    p = tmp / "neg4.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    r = run([py, str(SKILL / "scripts/methods_checks.py"), "evidence",
             "--work", str(work), "--answers", str(p)], ok_codes=(0, 1))
    n = json_out(r)
    assert not n["ok"] and n["unverified_count"] == 1, n
    results["neg_bad_quote"] = n["unverified_count"]

    # 5.5 占位符
    bad = copy.deepcopy(answers)
    bad["limitations"] = ["TODO: add limitations later."]
    p = tmp / "neg5.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    r = run([py, str(SKILL / "scripts/methods_checks.py"), "placeholders",
             "--answers", str(p)], ok_codes=(0, 1))
    n = json_out(r)
    assert not n["ok"] and n["hits"], n
    results["neg_placeholder"] = len(n["hits"])

    # 5.6 可选：PDF 摄取
    if args.pdf:
        pdf = Path(args.pdf).resolve()
        assert pdf.is_file(), pdf
        pin = tmp / "pdf_input"
        pin.mkdir()
        shutil.copy(str(pdf), str(pin / pdf.name))
        for name in ("config.json", "train_log.txt", "dataset_note.md", "analyze.py"):
            shutil.copy(str(CASE / name), str(pin / name))
        case = json.loads((CASE / "case.json").read_text(encoding="utf-8"))
        case["case_id"] = "mock-methods-pdf"
        case["materials"] = [pdf.name, "config.json", "train_log.txt",
                             "dataset_note.md", "analyze.py"]
        (pin / "case.json").write_text(json.dumps(case, ensure_ascii=False),
                                       encoding="utf-8")
        r = run([py, str(SKILL / "scripts/run_case.py"), "--input", str(pin),
                 "--output", str(tmp / "pdf_out"),
                 "--work", str(tmp / "pdf_work"), "--max-pages", "5"])
        d = json_out(r)
        assert d["materials"] == 5, d
        assert d["facts"]["facts"] > 0, d
        assert d["facts"]["parameters"] > 0, d
        results["pdf_case"] = {"materials": d["materials"],
                               "facts": d["facts"]["facts"],
                               "params": d["facts"]["parameters"],
                               "conflicts": d["conflicts"]}
        print("   PDF：materials=5 facts=%d params=%d conflicts=%d"
              % (d["facts"]["facts"], d["facts"]["parameters"], d["conflicts"]))

    print("\n== 全部测试通过")
    print(json.dumps(results, ensure_ascii=False, indent=1))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
