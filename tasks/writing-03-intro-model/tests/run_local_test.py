#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地回归测试（不联网）：
1. mock 案例：run_case -> pending -> 模型示例 answers -> apply -> compose -> validate 全绿；
2. 空输入 / 无契约 / 缺文献库：run_case 不崩，状态与缺口如实记录；
3. 空值模板不得冒充完成（apply 后仍 partial）。

运行：
  python3 -B tests/run_local_test.py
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
FIXTURE = HERE / "fixtures" / "mock_case" / "input"
FIXTURE_ZH = HERE / "fixtures" / "mock_case_zh"
EXAMPLE_ANSWERS = SKILL / "examples" / "example-answers-mock.json"
PY = sys.executable


def run(cmd, expect=0):
    proc = subprocess.run([PY, "-B"] + [str(x) for x in cmd],
                          text=True, capture_output=True)
    if proc.returncode != expect:
        raise AssertionError("命令失败（%d，期望 %d）：%s\nSTDOUT:\n%s\nSTDERR:\n%s"
                             % (proc.returncode, expect,
                                " ".join(str(x) for x in cmd),
                                proc.stdout, proc.stderr))
    return proc


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def copy_fixture(dst):
    shutil.copytree(str(FIXTURE), str(dst))


def test_mock_flow(root):
    inp = root / "mock-input"
    out = root / "mock-out"
    work = root / "mock-work"
    copy_fixture(inp)

    print("[1/4] run_case：只输出证据与 pending")
    proc = run([SCRIPTS / "run_case.py", "--input", inp,
                "--output", out, "--work", work])
    summary = json.loads(proc.stdout)
    assert summary["status"] == "partial", summary
    assert summary["bibliography"] == 12, summary
    assert summary["groups"] >= 3, summary
    assert summary["evidence_items"] > 0, summary
    result = load(out / "result.json")
    assert result["introduction"] == "" and result["related_work"] == "", result
    assert result["claim_ledger"] == [] and result["evidence"] == []
    assert "introduction" in result["pending_fields"]
    for name in ("evidence_pack.json", "answers.template.json",
                 "answers.skeleton.json", "case_brief.md"):
        assert (work / name).exists(), name
    template = load(work / "answers.template.json")
    for name in ("introduction", "related_work", "claim_ledger", "evidence"):
        entry = template[name]
        assert entry["_status"] == "PENDING_MODEL_WRITE", name
        assert entry["_requirements"], name
        assert entry["_outline"], name
        assert entry["_checklist"], name
        assert entry["value"] is None, name
    assert template["introduction"]["_evidence"], "引言字段缺少可用证据"
    print("  status=%s pending=%d 证据=%d 分组=%d"
          % (summary["status"], len(result["pending_fields"]),
             summary["evidence_items"], summary["groups"]))

    print("[2/4] query --field 可逐字段读要求与证据")
    proc = run([SCRIPTS / "query.py", "--pack", work / "evidence_pack.json",
                "--field", "introduction", "--limit", "5"])
    assert "要求" in proc.stdout and "可用证据" in proc.stdout
    assert "自查清单" in proc.stdout

    print("[3/4] 空值模板 apply 后仍 partial（不能留空）")
    empty_answers = work / "answers.empty.json"
    shutil.copy(str(work / "answers.skeleton.json"), str(empty_answers))
    run([SCRIPTS / "contract.py", "apply", "--result", out / "result.json",
         "--patch", empty_answers, "--case", inp / "case.json", "--work", work])
    r = load(out / "result.json")
    assert r["status"] == "partial", r["status"]
    assert r["pending_fields"], "空答案不得被当作完成"

    print("[4/4] 示例模型 answers -> apply/compose/validate 全绿")
    run([SCRIPTS / "contract.py", "apply", "--result", out / "result.json",
         "--patch", EXAMPLE_ANSWERS, "--case", inp / "case.json", "--work", work])
    run([SCRIPTS / "compose.py", "--result", out / "result.json",
         "--case", inp / "case.json", "--work", work, "--output", out])
    run([SCRIPTS / "contract.py", "validate", "--result", out / "result.json",
         "--case", inp / "case.json", "--work", work,
         "--out", out / "validation.json"])
    report = load(out / "validation.json")
    assert report["ok"], report["errors"]
    assert report["error_count"] == 0, report["errors"]
    assert report["warning_count"] == 0, report["warnings"]
    assert report["metrics"]["evidence_failed"] == 0
    assert report["metrics"]["citations_used"] > 0
    assert report["metrics"]["semantic_fields_written"] >= 10
    assert (out / "introduction.md").exists()
    assert (out / "related_work.md").exists()
    assert (out / "references.md").exists()
    assert (out / "writing_report.md").exists()
    print("  ok=%s 引用=%d 证据=%d/%d 论断=%d 贡献=%d 分组=%d"
          % (report["ok"], report["metrics"]["citations_used"],
             report["metrics"]["evidence_verified"],
             report["metrics"]["evidence_checked"],
             report["metrics"]["claims"],
             report["metrics"]["contributions"],
             report["metrics"]["groups"]))
    return summary, report


def test_zh_flow(root):
    """中文 + GB/T 7714 路径：run_case -> 中文模板 -> 中文示例 answers -> 全绿。"""
    inp = root / "zh-input"
    out = root / "zh-out"
    work = root / "zh-work"
    shutil.copytree(str(FIXTURE_ZH / "input"), str(inp))
    print("[zh] run_case（中文材料）")
    proc = run([SCRIPTS / "run_case.py", "--input", inp,
                "--output", out, "--work", work])
    summary = json.loads(proc.stdout)
    assert summary["status"] == "partial"
    assert summary["bibliography"] == 3, summary
    template = load(work / "answers.template.json")
    assert any("写 4-6 段" in x for x in template["introduction"]["_requirements"]), \
        template["introduction"]["_requirements"][:2]
    print("[zh] 中文示例 answers -> apply/compose/validate")
    run([SCRIPTS / "contract.py", "apply", "--result", out / "result.json",
         "--patch", FIXTURE_ZH / "answers.json", "--case", inp / "case.json",
         "--work", work])
    run([SCRIPTS / "compose.py", "--result", out / "result.json",
         "--case", inp / "case.json", "--work", work, "--output", out])
    run([SCRIPTS / "contract.py", "validate", "--result", out / "result.json",
         "--case", inp / "case.json", "--work", work,
         "--out", out / "validation.json"])
    report = load(out / "validation.json")
    assert report["ok"], report["errors"]
    assert report["warning_count"] == 0, report["warnings"]
    assert report["metrics"]["citations_used"] == 3
    intro = (out / "introduction.md").read_text(encoding="utf-8")
    assert "科学论文" in intro and "[1]" in intro
    print("  ok=%s 引用=%d 证据=%d/%d 中文正文=%d 字符"
          % (report["ok"], report["metrics"]["citations_used"],
             report["metrics"]["evidence_verified"],
             report["metrics"]["evidence_checked"], len(intro)))
    return summary, report


def test_alias_contract(root):
    """契约字段别名（citation_evidence_map / source_trace / 重复 std）应正确映射。"""
    inp = root / "alias-input"
    out = root / "alias-out"
    work = root / "alias-work"
    shutil.copytree(str(FIXTURE), str(inp))
    case = load(inp / "case.json")
    case["case_id"] = "alias-contract"
    case["output_contract"] = {
        "introduction": "引言",
        "related_work": "相关工作",
        "research_gap": "空白",
        "contributions": "贡献",
        "citation_evidence_map": "论断证据映射",
        "source_trace": "来源定位",
        "related_literature": "文献分组",
        "contribution_evidence_map": "贡献对照",
    }
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False),
                                   encoding="utf-8")
    run([SCRIPTS / "run_case.py", "--input", inp,
         "--output", out, "--work", work])
    run([SCRIPTS / "contract.py", "apply", "--result", out / "result.json",
         "--patch", EXAMPLE_ANSWERS, "--case", inp / "case.json", "--work", work])
    run([SCRIPTS / "compose.py", "--result", out / "result.json",
         "--case", inp / "case.json", "--work", work, "--output", out])
    run([SCRIPTS / "contract.py", "validate", "--result", out / "result.json",
         "--case", inp / "case.json", "--work", work,
         "--out", out / "validation.json"])
    report = load(out / "validation.json")
    assert report["ok"], report["errors"]
    assert report["error_count"] == 0
    print("  ok=%s（citation_evidence_map -> claim_ledger，source_trace -> evidence）"
          % report["ok"])


def test_robustness(root):
    cases = []

    # 空输入
    d = root / "empty-input"
    d.mkdir()
    out, work = root / "empty-out", root / "empty-work"
    proc = run([SCRIPTS / "run_case.py", "--input", d,
                "--output", out, "--work", work])
    s = json.loads(proc.stdout)
    assert s["status"] == "partial" and s["bibliography"] == 0
    r = load(out / "result.json")
    assert r["introduction"] == "" and r["evidence"] == []
    cases.append("empty_input")

    # 无契约
    d = root / "nocontract-input"
    d.mkdir()
    shutil.copy(str(FIXTURE / "fact_sheet.md"), str(d / "fact_sheet.md"))
    shutil.copy(str(FIXTURE / "library.bib.txt"), str(d / "library.bib.txt"))
    (d / "case.json").write_text(
        json.dumps({"case_id": "no-contract", "task": "Write intro."}),
        encoding="utf-8")
    out, work = root / "nocontract-out", root / "nocontract-work"
    proc = run([SCRIPTS / "run_case.py", "--input", d,
                "--output", out, "--work", work])
    s = json.loads(proc.stdout)
    assert s["status"] == "partial"
    assert "introduction" in s["contract_fields"]
    r = load(out / "result.json")
    assert r["introduction"] == ""
    cases.append("no_contract")

    # 缺文献库
    d = root / "nolib-input"
    d.mkdir()
    shutil.copy(str(FIXTURE / "fact_sheet.md"), str(d / "fact_sheet.md"))
    case = load(FIXTURE / "case.json")
    case["case_id"] = "missing-library"
    (d / "case.json").write_text(json.dumps(case, ensure_ascii=False),
                                 encoding="utf-8")
    out, work = root / "nolib-out", root / "nolib-work"
    proc = run([SCRIPTS / "run_case.py", "--input", d,
                "--output", out, "--work", work])
    s = json.loads(proc.stdout)
    assert s["bibliography"] == 0
    r = load(out / "result.json")
    assert any(f.get("field") == "citations"
               for f in r.get("review_flags") or [])
    cases.append("missing_library")

    # 空结果 validate 不崩，返回 ok=false
    proc = run([SCRIPTS / "contract.py", "validate",
                "--result", root / "empty-out" / "result.json",
                "--work", root / "empty-work",
                "--out", root / "empty-val.json"], expect=1)
    report = load(root / "empty-val.json")
    assert report["ok"] is False and report["error_count"] > 0
    cases.append("validate_empty_reports_partial")
    return cases


def main():
    root = Path(tempfile.mkdtemp(prefix="w3v3-test-"))
    try:
        print("== mock 全流程 ==")
        summary, report = test_mock_flow(root)
        print("== 中文 + GB/T 7714 路径 ==")
        test_zh_flow(root)
        print("== 契约别名 ==")
        test_alias_contract(root)
        print("== 健壮性 ==")
        cases = test_robustness(root)
        print("  通过：%s" % ", ".join(cases))
        print("\n全部测试通过。mock 示例（非正式案例结果）："
              "status=%s, citations=%d, evidence=%d/%d"
              % (report["status"], report["metrics"]["citations_used"],
                 report["metrics"]["evidence_verified"],
                 report["metrics"]["evidence_checked"]))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
