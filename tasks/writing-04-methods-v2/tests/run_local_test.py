#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v2 本地自测：验证 baseline 确定性生成、validate、负例与双语/PDF 路径。

与 v1 的关键差异：
- 不再需要 answers.json；run_case.py 单独产出 status=success 的完整 baseline；
- 正向断言直接检查 result.json 的契约字段、证据回查、数字对账与覆盖度；
- 增加确定性（两次运行核心字段一致）与中文语言路径测试；
- 负例从 baseline 结果单点破坏，验证检查器仍能拦住。

用法（在 skill/ 目录下）：
  python3 tests/run_local_test.py
  python3 tests/run_local_test.py --pdf /path/to/public/arxiv.pdf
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


def run(args, ok_codes=(0,)):
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode not in ok_codes:
        print("命令失败(%s)：%s\nSTDOUT:\n%s\nSTDERR:\n%s"
              % (r.returncode, " ".join(str(a) for a in args),
                 r.stdout[-2000:], r.stderr[-2000:]))
        raise SystemExit(1)
    return r


def json_out(r):
    try:
        return json.loads(r.stdout)
    except Exception:
        print("输出不是 JSON：\n%s\n%s" % (r.stdout[-1500:], r.stderr[-1500:]))
        raise SystemExit(1)


def run_case(py, input_dir, out, work, extra=None):
    args = [py, str(SKILL / "scripts/run_case.py"),
            "--input", str(input_dir), "--output", str(out),
            "--work", str(work)]
    if extra:
        args += extra
    return json_out(run(args))


def validate(py, result, case, work):
    return json_out(run([py, str(SKILL / "scripts/contract.py"), "validate",
                         "--result", str(result), "--case", str(case),
                         "--work", str(work)]))


def checks(py, result, work):
    return json_out(run([py, str(SKILL / "scripts/methods_checks.py"), "all",
                         "--work", str(work), "--answers", str(result)]))


def core_snapshot(result):
    keys = ["methods_section", "experimental_setup", "steps", "controls",
            "reproducibility", "limitations", "datasets", "parameters",
            "evidence", "confirm_items"]
    return {k: result.get(k) for k in keys}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default="python3")
    ap.add_argument("--pdf", help="可选：公开 PDF 路径，额外测试 PDF-only 路径")
    args = ap.parse_args()
    py = args.python
    tmp = Path(tempfile.mkdtemp(prefix="methods-v2-test-"))
    work, out = tmp / "work", tmp / "output"
    results = {}

    print("== 1. run_case.py（确定性 baseline，无需补答）")
    d = run_case(py, CASE, out, work)
    assert d["materials"] == 5, d
    assert d["status"] == "success", d
    assert d["pending_fields"] == [], d
    assert d["facts"]["facts"] > 40, d["facts"]
    assert d["facts"]["parameters"] >= 20, d["facts"]
    assert d["facts"]["conflicts"] == 1, d["facts"]
    assert d["baseline"]["counts"]["steps"] >= 4, d["baseline"]
    assert (out / "result.json").is_file()
    assert (out / "methods.md").is_file()
    assert (out / "review_notes.md").is_file()
    assert (work / "facts.json").is_file()
    assert (work / "answers.template.json").is_file()
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    for field in ("methods_section", "experimental_setup", "steps", "parameters",
                  "datasets", "controls", "reproducibility", "limitations",
                  "evidence", "confirm_items", "status", "uncertainty"):
        assert result.get(field) not in (None, "", [], {}), field
    assert len(result["methods_section"]) > 1500, len(result["methods_section"])
    results["run_case"] = {"materials": d["materials"], "facts": d["facts"],
                           "baseline": d["baseline"]["counts"],
                           "status": d["status"]}
    print("   materials=%d facts=%d params=%d steps=%d status=%s pending=%s"
          % (d["materials"], d["facts"]["facts"], d["facts"]["parameters"],
             d["baseline"]["counts"]["steps"], d["status"], d["pending_fields"]))

    print("== 2. methods_checks.py all（baseline 直接复核）")
    c = checks(py, out / "result.json", work)
    assert c["ok"], json.dumps(c, ensure_ascii=False)[:2000]
    assert c["score"] >= 95, c["score"]
    assert c["params"]["unknown_count"] == 0, c["params"]
    assert c["params"]["conflicts_uncovered"] == [], c["params"]
    assert c["evidence"]["unverified_count"] == 0, c["evidence"]
    assert c["placeholders"]["ok"], c["placeholders"]
    assert c["limits"]["ok"], c["limits"]
    results["checks"] = {"ok": c["ok"], "score": c["score"],
                         "unknown_numbers": c["params"]["unknown_count"],
                         "evidence_verified": c["evidence"]["verified"],
                         "limitations_specific": "%d/%d" % (
                             c["coverage"]["elements"]["limitations"]["specific_count"],
                             c["coverage"]["elements"]["limitations"]["count"])}
    print("   ok=True score=%d unknown=0 evidence=%d limits=%s"
          % (c["score"], c["evidence"]["verified"],
             results["checks"]["limitations_specific"]))

    print("== 3. validate + export（无 Agent 补答）")
    v = validate(py, out / "result.json", CASE / "case.json", work)
    assert v["ok"], json.dumps(v["issues"], ensure_ascii=False)[:2000]
    assert v["status"] == "success", v["status"]
    assert v["pending_fields"] == [], v["pending_fields"]
    assert v["evidence_unverified"] == 0, v
    assert v["parameter_issues"] == 0, v
    assert v["coverage"]["score"] >= 95, v["coverage"]
    methods_md = (out / "methods.md").read_text(encoding="utf-8")
    assert "Methods and Experimental Setup" in methods_md
    assert "Parameter table" in methods_md
    assert "Reproducibility checklist" in methods_md
    assert "Limitations" in methods_md
    results["validate"] = {"ok": v["ok"], "status": v["status"],
                           "evidence_checked": v["evidence_checked"],
                           "parameter_rows": v["parameter_rows"],
                           "coverage": v["coverage"]["score"]}
    print("   ok=True status=success evidence=%d params=%d coverage=%d"
          % (v["evidence_checked"], v["parameter_rows"],
             v["coverage"]["score"]))

    print("== 4. 确定性（两次运行核心字段一致）")
    d2 = run_case(py, CASE, tmp / "out2", tmp / "work2")
    result2 = json.loads((tmp / "out2/result.json").read_text(encoding="utf-8"))
    assert core_snapshot(result) == core_snapshot(result2)
    results["determinism"] = {"identical_core_fields": True,
                              "methods_chars": len(result["methods_section"])}
    print("   identical core fields; methods_chars=%d"
          % len(result["methods_section"]))

    print("== 5. 中文路径（case.language=zh）")
    zh_in = tmp / "zh_input"
    zh_in.mkdir()
    for p in CASE.iterdir():
        if p.is_file():
            shutil.copy(str(p), str(zh_in / p.name))
    case_zh = json.loads((CASE / "case.json").read_text(encoding="utf-8"))
    case_zh["language"] = "zh"
    (zh_in / "case.json").write_text(json.dumps(case_zh, ensure_ascii=False),
                                     encoding="utf-8")
    dz = run_case(py, zh_in, tmp / "zh_out", tmp / "zh_work")
    assert dz["status"] == "success" and dz["pending_fields"] == [], dz
    assert dz["baseline"]["language"] == "zh", dz["baseline"]
    zh_md = (tmp / "zh_out/methods.md").read_text(encoding="utf-8")
    assert "方法与实验设置" in zh_md and "参数表" in zh_md
    vz = validate(py, tmp / "zh_out/result.json", zh_in / "case.json",
                  tmp / "zh_work")
    assert vz["ok"] and vz["coverage"]["score"] >= 95, vz
    results["chinese"] = {"status": dz["status"],
                          "coverage": vz["coverage"]["score"]}
    print("   status=success coverage=%d" % vz["coverage"]["score"])

    print("== 6. 负例（单点破坏，检查器应失败）")
    answers = result

    # 6.1 编造数字
    bad = copy.deepcopy(answers)
    bad["methods_section"] = bad["methods_section"].replace(
        "batch size = 32", "batch size = 64")
    if "batch size = 64" not in bad["methods_section"]:
        bad["methods_section"] += "\n\nbatch size = 64."
    p = tmp / "neg1.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    n = json_out(run([py, str(SKILL / "scripts/methods_checks.py"), "params",
                      "--work", str(work), "--answers", str(p)],
                     ok_codes=(0, 1)))
    assert not n["ok"] and n["unknown_count"] >= 1, n
    results["neg_fabricated_number"] = {"unknown": n["unknown_count"]}

    # 6.2 静默冲突
    bad = copy.deepcopy(answers)
    bad["methods_section"] = "We train a model."
    bad["experimental_setup"] = {}
    bad["limitations"] = []
    bad["confirm_items"] = []
    bad["uncertainty"] = []
    p = tmp / "neg2.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    n = json_out(run([py, str(SKILL / "scripts/methods_checks.py"), "params",
                      "--work", str(work), "--answers", str(p)],
                     ok_codes=(0, 1)))
    assert not n["ok"] and n["conflicts_uncovered"], n
    results["neg_silent_conflict"] = n["conflicts_uncovered"]

    # 6.3 缺六要素
    bad = copy.deepcopy(answers)
    bad["controls"] = []
    bad["limitations"] = []
    p = tmp / "neg3.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    n = json_out(run([py, str(SKILL / "scripts/methods_checks.py"), "coverage",
                      "--answers", str(p)], ok_codes=(0, 1)))
    assert not n["ok"] and {"controls", "limitations"}.issubset(
        set(n["missing"])), n
    results["neg_missing_elements"] = n["missing"]

    # 6.4 证据 quote 不存在
    bad = copy.deepcopy(answers)
    bad["evidence"] = [{"field": "methods_section",
                        "material": "paper_methods_excerpt.md",
                        "locator": "lines 15-15",
                        "quote": "This sentence does not exist in any material."}]
    p = tmp / "neg4.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    n = json_out(run([py, str(SKILL / "scripts/methods_checks.py"), "evidence",
                      "--work", str(work), "--answers", str(p)],
                     ok_codes=(0, 1)))
    assert not n["ok"] and n["unverified_count"] == 1, n
    results["neg_bad_quote"] = n["unverified_count"]

    # 6.5 占位符
    bad = copy.deepcopy(answers)
    bad["limitations"] = ["TODO: add limitations later."]
    p = tmp / "neg5.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    n = json_out(run([py, str(SKILL / "scripts/methods_checks.py"),
                      "placeholders", "--answers", str(p)],
                     ok_codes=(0, 1)))
    assert not n["ok"] and n["hits"], n
    results["neg_placeholder"] = len(n["hits"])

    if args.pdf:
        print("== 7. 公开 arXiv PDF-only 路径")
        pdf = Path(args.pdf).resolve()
        assert pdf.is_file(), pdf
        pin = tmp / "pdf_input"
        pin.mkdir()
        shutil.copy(str(pdf), str(pin / pdf.name))
        case = {
            "case_id": "public-arxiv-pdf-only",
            "language": "en",
            "task": "Write a methods section from the public paper.",
            "materials": [pdf.name],
            "output_contract": {
                "methods_section": "Methods and Experimental Setup",
                "experimental_setup": "setup",
                "steps": "steps",
                "parameters": "parameters",
                "datasets": "datasets",
                "controls": "controls",
                "reproducibility": "reproducibility",
                "limitations": "limitations",
                "evidence": "evidence",
                "confirm_items": "confirm items",
                "status": "status",
                "uncertainty": "uncertainty",
            },
        }
        (pin / "case.json").write_text(json.dumps(case, ensure_ascii=False),
                                       encoding="utf-8")
        dp = run_case(py, pin, tmp / "pdf_out", tmp / "pdf_work",
                      extra=["--max-pages", "12"])
        assert dp["status"] == "success" and dp["pending_fields"] == [], dp
        assert dp["materials"] == 1 and dp["facts"]["facts"] > 20, dp
        vp = validate(py, tmp / "pdf_out/result.json", pin / "case.json",
                      tmp / "pdf_work")
        assert vp["ok"], vp["issues"]
        assert vp["evidence_unverified"] == 0, vp
        assert vp["coverage"]["score"] >= 75, vp["coverage"]
        pdf_md = (tmp / "pdf_out/methods.md").read_text(encoding="utf-8")
        assert "Methods and Experimental Setup" in pdf_md
        results["pdf_case"] = {"materials": dp["materials"],
                               "facts": dp["facts"]["facts"],
                               "params": dp["facts"]["parameters"],
                               "coverage": vp["coverage"]["score"],
                               "evidence_checked": vp["evidence_checked"]}
        print("   PDF-only：materials=1 facts=%d params=%d coverage=%d"
              % (dp["facts"]["facts"], dp["facts"]["parameters"],
                 vp["coverage"]["score"]))

    print("\n== 全部测试通过")
    print(json.dumps(results, ensure_ascii=False, indent=1))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
