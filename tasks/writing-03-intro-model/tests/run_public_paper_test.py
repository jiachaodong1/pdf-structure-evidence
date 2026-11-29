#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
公开 arXiv PDF 端到端测试（不联网；需自备公开 PDF）。

流程：
1. 构造 case.json + task.md，放入公开 PDF；
2. run_case.py 解析 PDF，只输出证据包与 pending 语义字段；
3. apply 一份示例模型 answers（默认适配 arXiv:1706.03762）；
4. compose 导出正文/文献表；validate 必须 ok、evidence_failed=0。

示例：
  python3 -B tests/run_public_paper_test.py \
    --pdf /data/papers/1706.03762.pdf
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
SCRIPTS = SKILL / "scripts"
DEFAULT_ANSWERS = HERE / "fixtures" / "public_1706_answers.json"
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True, help="公开 arXiv 论文 PDF 路径")
    ap.add_argument("--answers", default=str(DEFAULT_ANSWERS),
                    help="示例模型 answers（默认适配 1706.03762）")
    ap.add_argument("--case-id", default="public-arxiv-1706.03762")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    pdf = Path(args.pdf)
    if not pdf.exists():
        raise SystemExit("找不到 PDF：%s" % pdf)
    answers = Path(args.answers)
    if not answers.exists():
        raise SystemExit("找不到示例 answers：%s" % answers)

    root = Path(tempfile.mkdtemp(prefix="w3v3-pub-"))
    inp = root / "input"
    inp.mkdir()
    shutil.copy(str(pdf), str(inp / pdf.name))
    contract = {k: k for k in (
        "introduction", "related_work", "research_gap", "gap_derivation",
        "contributions", "related_work_groups", "contribution_map",
        "claim_ledger", "citations", "evidence", "bibliography")}
    (inp / "case.json").write_text(json.dumps({
        "case_id": args.case_id,
        "task": "Write the Introduction and Related Work for this paper.",
        "language": "en", "citation_style": "ieee",
        "output_contract": contract,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    (inp / "task.md").write_text(
        "# Task\nWrite an Introduction and Related Work for the paper.\n",
        encoding="utf-8")

    out, work = root / "out", root / "work"
    print("[1/4] run_case.py 解析公开 PDF（不得自动写正文）")
    proc = run([SCRIPTS / "run_case.py", "--input", inp,
                "--output", out, "--work", work])
    summary = json.loads(proc.stdout)
    print("  status=%s pending=%s bibliography=%s facts=%s groups=%s evidence=%s"
          % (summary["status"], len(summary["pending_fields"]),
             summary["bibliography"], summary["source_facts"],
             summary["groups"], summary["evidence_items"]))
    assert summary["status"] == "partial", summary
    assert summary["bibliography"] > 0, "PDF 参考文献未解析"
    assert summary["evidence_items"] > 0, "未抽取证据"
    result = load(out / "result.json")
    assert result["introduction"] == "" and result["related_work"] == ""

    print("[2/4] 示例模型 answers -> apply")
    run([SCRIPTS / "contract.py", "apply", "--result", out / "result.json",
         "--patch", answers, "--case", inp / "case.json", "--work", work])

    print("[3/4] compose.py 导出正文/文献表")
    run([SCRIPTS / "compose.py", "--result", out / "result.json",
         "--case", inp / "case.json", "--work", work, "--output", out])

    print("[4/4] validate 必须 ok（PDF 元数据缺口只允许 warning）")
    run([SCRIPTS / "contract.py", "validate", "--result", out / "result.json",
         "--case", inp / "case.json", "--work", work,
         "--out", out / "validation.json"])
    report = load(out / "validation.json")
    assert report["ok"], report["errors"]
    assert report["metrics"]["evidence_failed"] == 0
    assert report["metrics"]["citations_used"] > 0
    print("  ok=True errors=0 warnings=%d evidence=%d/%d citations=%d"
          % (report["warning_count"],
             report["metrics"]["evidence_verified"],
             report["metrics"]["evidence_checked"],
             report["metrics"]["citations_used"]))
    if report["warnings"]:
        print("  已知 PDF 元数据 warning（示例）：")
        for w in report["warnings"][:5]:
            print("    - %s" % w.get("code"))
    print("  示例输出（非正式案例结果）：%s" % out)
    if args.keep:
        print("保留目录：%s" % root)
    else:
        shutil.rmtree(root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
