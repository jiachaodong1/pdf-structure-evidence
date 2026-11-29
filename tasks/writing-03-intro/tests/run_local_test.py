#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地端到端测试（不需要联网）：
1. run_case.py 摄取 mock 材料并生成契约草稿/简报/补答模板；
2. contract.py apply 合并 tests/mock_case/answers.json；
3. compose.py 归一化引用并导出正文/文献表/核对报告；
4. contract.py validate 必须 ok；
5. 负例：未知引用、伪造 quote 必须被拦截；
6. 自定义契约字段必须进入 pending 与 answers.template.json。

用法：python3 tests/run_local_test.py
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
CASE = HERE / "mock_case" / "input"
ANSWERS = HERE / "mock_case" / "answers.json"
RUN = HERE / "mock_case" / "test_run"


def run(cmd, expect=0):
    proc = subprocess.run(cmd, text=True, capture_output=True)
    if proc.returncode != expect:
        raise AssertionError("命令失败（%d，期望 %d）：\n%s\nSTDOUT:\n%s\nSTDERR:\n%s"
                             % (proc.returncode, expect, " ".join(cmd),
                                proc.stdout, proc.stderr))
    return proc


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def main():
    if RUN.exists():
        shutil.rmtree(RUN)
    work = RUN / "work"
    out = RUN / "out"
    python = sys.executable

    print("[1/6] run_case.py 摄取与契约草稿")
    proc = run([python, str(SCRIPTS / "run_case.py"),
                "--input", str(CASE), "--output", str(out), "--work", str(work)])
    summary = json.loads(proc.stdout)
    assert summary["ok"] and summary["status"] == "partial"
    assert summary["bibliography"] >= 10
    assert "introduction" in summary["pending_fields"]
    assert "related_work" in summary["pending_fields"]
    assert (work / "case_brief.md").exists()
    tpl = load(work / "answers.template.json")
    assert "introduction" in tpl and "claim_ledger" in tpl
    print("  - 文献库 %d 条，事实 %d 条，分组 %d 个，pending=%s"
          % (summary["bibliography"], summary["source_facts"],
             summary["groups"], summary["pending_fields"]))

    print("[2/6] apply 合并补答")
    run([python, str(SCRIPTS / "contract.py"), "apply",
         "--result", str(out / "result.json"), "--patch", str(ANSWERS),
         "--case", str(CASE / "case.json"), "--work", str(work)])
    res = load(out / "result.json")
    assert "introduction" in res and len(res["introduction"]) > 1500
    assert "related_work" in res and len(res["related_work"]) > 1500
    assert res["pending_fields"] == ["citations"], res["pending_fields"]

    print("[3/6] compose 引用归一化与导出")
    proc = run([python, str(SCRIPTS / "compose.py"),
                "--result", str(out / "result.json"),
                "--case", str(CASE / "case.json"), "--work", str(work),
                "--output", str(out)])
    csum = json.loads(proc.stdout)
    assert csum["status"] == "success" and csum["pending_fields"] == []
    assert csum["citations"] == 12
    for name in ("introduction.md", "related_work.md", "references.md",
                 "manuscript_section.md", "writing_report.md"):
        assert (out / name).exists(), name
    res = load(out / "result.json")
    assert res["citations"] and all(c.get("title") and c.get("year")
                                    for c in res["citations"])
    assert "[1]" in res["introduction"]

    print("[4/6] validate 必须 ok")
    proc = run([python, str(SCRIPTS / "contract.py"), "validate",
                "--result", str(out / "result.json"),
                "--case", str(CASE / "case.json"), "--work", str(work),
                "--out", str(out / "validation.json")])
    report = json.loads(proc.stdout)
    assert report["ok"], report["errors"]
    assert report["metrics"]["evidence_failed"] == 0
    assert report["metrics"]["citations_used"] == 12
    assert report["metrics"]["claims_supported"] >= 8
    print("  - 引用 %d，证据 %d/%d，论断支持 %d，分组 %d"
          % (report["metrics"]["citations_used"],
             report["metrics"]["evidence_verified"],
             report["metrics"]["evidence_checked"],
             report["metrics"]["claims_supported"],
             report["metrics"]["groups"]))

    print("[5/6] 负例：未知引用与伪造 quote 必须被拦截")
    bad = load(out / "result.json")
    bad["introduction"] += " A fabricated claim cites a missing work [@not_in_library]."
    bad["evidence"].append({"field": "introduction", "block_id": "notes2-b5",
                            "quote": "This quote does not appear anywhere in the inputs."})
    save(RUN / "bad_result.json", bad)
    proc = run([python, str(SCRIPTS / "contract.py"), "validate",
                "--result", str(RUN / "bad_result.json"),
                "--case", str(CASE / "case.json"), "--work", str(work)],
               expect=1)
    bad_report = json.loads(proc.stdout)
    codes = {e["code"] for e in bad_report["errors"]}
    assert "unresolved_citation" in codes, codes
    assert "quote_not_found" in codes, codes
    print("  - 已拦截：%s" % ", ".join(sorted(codes)))

    bad2 = load(out / "result.json")
    bad2["pending_fields"] = ["citations"]
    bad2["status"] = "success"
    save(RUN / "bad_status.json", bad2)
    proc = run([python, str(SCRIPTS / "contract.py"), "validate",
                "--result", str(RUN / "bad_status.json"),
                "--case", str(CASE / "case.json"), "--work", str(work)],
               expect=1)
    codes2 = {e["code"] for e in json.loads(proc.stdout)["errors"]}
    assert "status_mismatch" in codes2, codes2
    print("  - 已拦截：status_mismatch")

    print("[6/6] 自定义契约字段进入 pending 与模板")
    custom = RUN / "custom_input"
    custom.mkdir(parents=True, exist_ok=True)
    shutil.copy(CASE / "abstract.md", custom / "abstract.md")
    shutil.copy(CASE / "library.bib.txt", custom / "library.bib.txt")
    case = load(CASE / "case.json")
    case["case_id"] = "mock-custom-field"
    case["output_contract"] = {
        "intro_text": "自定义字段：引言正文",
        "related_literature": "自定义字段：相关工作",
        "citations": "引用列表",
        "evidence": "证据",
    }
    save(custom / "case.json", case)
    (custom / "task.md").write_text("Write intro and related work.\n", encoding="utf-8")
    cwork = RUN / "custom_work"
    cout = RUN / "custom_out"
    proc = run([python, str(SCRIPTS / "run_case.py"),
                "--input", str(custom), "--output", str(cout), "--work", str(cwork)])
    csum = json.loads(proc.stdout)
    assert "intro_text" in csum["pending_fields"]
    assert "related_literature" in csum["pending_fields"]
    ctpl = load(cwork / "answers.template.json")
    assert "intro_text" in ctpl and "related_literature" in ctpl
    print("  - 自定义字段已列入 pending 并生成模板")

    print("\n全部通过。测试产物目录：%s" % RUN)


if __name__ == "__main__":
    main()
