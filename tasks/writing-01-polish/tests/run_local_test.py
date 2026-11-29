#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地自测入口：跑通「摄取 → 补答 → 双通道复核 → apply → validate」全流程，
并执行三个负例（数字/图表指向/限定词被改、整段重写无记录、术语变体残留），
验证 checks.py 能抓住违规改写。

材料说明：sample_en.md / sample_zh.md 为合成测试段落（明确标注“合成”），
arxiv_2301.11270.txt 为公开 arXiv 摘要（export.arxiv.org/abs/2301.11270）。
answers.json 是模拟 Agent 输出的补答（测试数据，不是正式案例答案）。

用法（在 skill/ 目录下）：
  python3 tests/run_local_test.py [--python python3]
PDF/docx 路径的本地测试见 references/ab-comparison.md（需 PyMuPDF / pandoc）。
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent


def run(args, cwd=None):
    r = subprocess.run(args, capture_output=True, text=True, cwd=cwd)
    if r.returncode not in (0, 2):
        print("命令失败(%s)：%s\n%s\n%s"
              % (r.returncode, " ".join(args), r.stdout[-500:], r.stderr[-500:]))
        sys.exit(1)
    return r


def checks_ok(py, work, answers):
    r = run([py, str(SKILL / "scripts/checks.py"), "all",
             "--work", work, "--answers", answers])
    d = json.loads(r.stdout)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default="python3")
    args = ap.parse_args()
    py = args.python

    tmp = Path(tempfile.mkdtemp(prefix="polish-test-"))
    work, out = tmp / "work", tmp / "output"
    case = SKILL / "tests/mock_case/input"
    print("== 1. run_case.py（摄取 + 契约草稿）")
    r = run([py, str(SKILL / "scripts/run_case.py"),
             "--input", str(case), "--output", str(out), "--work", str(work)])
    d = json.loads(r.stdout)
    assert d["documents"] == 3, d
    print("   documents=3, status=%s, pending=%s" % (d["status"], d["pending_fields"]))

    print("== 2. checks.py all（正向补答）")
    d = checks_ok(py, work, SKILL / "tests/mock_case/answers.json")
    assert d["ok"], json.dumps(d["reports"], ensure_ascii=False)[:800]
    print("   ok=True（守恒/术语/差异/位置/记录 全部通过）")

    print("== 3. apply + validate")
    run([py, str(SKILL / "scripts/contract.py"), "apply",
         "--result", str(out / "result.json"),
         "--patch", str(SKILL / "tests/mock_case/answers.json"),
         "--case", str(case / "case.json")])
    r = run([py, str(SKILL / "scripts/contract.py"), "validate",
             "--result", str(out / "result.json"),
             "--case", str(case / "case.json"), "--work", str(work)])
    v = json.loads(r.stdout)
    assert v["ok"] and v["change_records_unverified"] == 0, v
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "success", result["status"]
    print("   status=success, 修改记录 %d 条全部可回查" % len(result["changes"]))

    print("== 4. export")
    run([py, str(SKILL / "scripts/contract.py"), "export",
         "--result", str(out / "result.json"),
         "--field", "revised_text", "--out", str(out / "revised.md")])
    print("   revised.md 已导出")

    print("== 5. 负例（checks 必须抓到违规改写）")
    answers = json.loads(
        (SKILL / "tests/mock_case/answers.json").read_text(encoding="utf-8"))

    bad = dict(answers)
    bad["revised_text"] = (bad["revised_text"]
                           .replace("23.5%", "25.3%")
                           .replace("may improve", "prove")
                           .replace("Fig. 2 and Table 1", "Fig. 3 and Table 1"))
    d = checks_ok(py, work, _write(tmp / "bad1.json", bad))
    cons = next(r for r in d["reports"] if r["check"] == "conservation")
    assert not d["ok"] and cons["missing_from_revised"], d
    print("   负例1（改数字/图表/限定词）被抓：missing=%s"
          % [(t["class"], t["token"]) for t in cons["missing_from_revised"]])

    bad = dict(answers)
    bad["revised_text"] = bad["revised_text"].replace(
        "Recent studies have indicated that single-cell RNA sequencing "
        "(scRNA-seq) data often contain technical noise.",
        "Technical noise in scRNA-seq data is a pervasive limitation, as "
        "numerous investigations have established.")
    bad["changes"] = []
    d = checks_ok(py, work, _write(tmp / "bad2.json", bad))
    rec = next(r for r in d["reports"] if r["check"] == "record")
    assert not d["ok"] and rec["problems"], d
    print("   负例2（重写且无记录）被抓：%s" % [p["issue"] for p in rec["problems"]])

    bad = dict(answers)
    bad["revised_text"] = bad["revised_text"].replace("PD-1抑制剂", "PD-1 抑制剂")
    bad["terminology_table"][2]["variants"] = ["PD-1 抑制剂"]
    d = checks_ok(py, work, _write(tmp / "bad3.json", bad))
    term = next(r for r in d["reports"] if r["check"] == "terminology")
    assert not d["ok"] and term["problems"], d
    print("   负例3（术语变体残留）被抓：%s" % [p["issue"] for p in term["problems"]])

    shutil.rmtree(tmp, ignore_errors=True)
    print("全部通过。测试产物已清理。")
    return 0


def _write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    return str(path)


if __name__ == "__main__":
    sys.exit(main())
