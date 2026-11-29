#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
安装自检（不依赖外部材料）：

1. 在临时目录构造一个合成案例：作者-年份稿件 + BibTeX（含重复条目、缺失引用、缺 DOI 条目）；
2. 运行 run_case.py；
3. 断言契约字段自动填充、去重/问题/映射/证据非空、稿件文件存在；
4. 运行 contract.validate，断言 0 错误、0 未回查证据。

用法：
  python3 scripts/selftest.py
  python3 scripts/selftest.py --keep   # 保留临时目录便于排查
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import contract as contract_mod  # noqa: E402

MANUSCRIPT = """Citation Management Self Test

Recent surveys (Smith & Doe, 2020) cover the main challenges. Zhang and Li extended the framework (Zhang & Li, 2021).

A missing reference (Jones, 2019) illustrates the failure mode. The protocol follows Chen et al. (2022).
"""

BIB = """@article{smith2020,
  author = {Smith, John and Doe, Jane},
  title = {A Study of Citation Networks},
  journal = {Journal of Citation Science},
  year = {2020},
  volume = {12},
  number = {3},
  pages = {100--110},
  doi = {10.1000/xyz123}
}
@article{smith2020cnki,
  author = {Smith, J. and Doe, J.},
  title = {A Study of Citation Networks},
  journal = {J. Citation Sci.},
  year = {2020},
  volume = {12},
  number = {3},
  pages = {100-110},
  doi = {10.1000/xyz123}
}
@article{zhang2021,
  author = {Zhang, Wei and Li, Na},
  title = {Extending Citation Management to Chinese Journals},
  journal = {Chinese Journal of Information Science},
  year = {2021},
  volume = {45},
  number = {2},
  pages = {88--95}
}
@inproceedings{chen2022,
  author = {Chen, Yu and Wang, Lei and Liu, Qiang},
  title = {A Protocol for Citation Consistency Checking},
  booktitle = {Proceedings of the ACM Symposium on Document Engineering},
  year = {2022},
  pages = {55--60},
  doi = {10.1145/example.2022}
}
"""

CASE = {
    "case_id": "selftest-001",
    "task": "按 APA 7th 整理文献表并检查一致性。",
    "input_files": ["manuscript.md", "refs.bib"],
    "citation_style": "APA 7th",
    "output_contract": {
        "formatted_references": "APA 文献表",
        "citation_issues": "问题清单",
        "citation_map": "引用映射",
        "in_text_citations": "正文引用",
        "dedup_report": "去重报告",
        "style_used": "样式",
        "manuscript": "可编辑稿件",
        "verification_notes": "核验说明",
        "deduplication_decision": "去重决策",
        "evidence": "证据",
    },
}


def main():
    ap = argparse.ArgumentParser(description="citation-reference-manager 安装自检")
    ap.add_argument("--keep", action="store_true", help="保留临时目录")
    args = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="citation-selftest-"))
    try:
        (tmp / "case.json").write_text(
            json.dumps(CASE, ensure_ascii=False, indent=1), encoding="utf-8")
        (tmp / "task.md").write_text("# 任务\n目标样式：APA 7th。\n",
                                     encoding="utf-8")
        (tmp / "manuscript.md").write_text(MANUSCRIPT, encoding="utf-8")
        (tmp / "refs.bib").write_text(BIB, encoding="utf-8")
        out = tmp / "out"
        work = tmp / "work"
        cmd = [sys.executable, str(HERE / "run_case.py"),
               "--input", str(tmp), "--output", str(out),
               "--work", str(work)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            print(proc.stdout)
            print(proc.stderr)
            raise SystemExit("run_case.py 运行失败")
        summary = json.loads(proc.stdout)
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))

        checks = []
        checks.append(("status=success", result.get("status") == "success"))
        checks.append(("pending 为空", not (result.get("pending_fields") or [])))
        checks.append(("formatted_references ≥ 3",
                       len(result.get("formatted_references") or []) >= 3))
        issue_types = {i.get("type") for i in result.get("citation_issues") or []}
        checks.append(("检出 missing_reference", "missing_reference" in issue_types))
        checks.append(("检出 duplicate_reference", "duplicate_reference" in issue_types))
        checks.append(("citation_map 非空",
                       bool(result.get("citation_map"))))
        checks.append(("dedup 合并 1 组",
                       len((result.get("dedup_report") or {}).get(
                           "merge_groups") or []) == 1))
        checks.append(("evidence ≥ 5", len(result.get("evidence") or []) >= 5))
        ms = result.get("manuscript") or {}
        checks.append(("稿件文件存在", bool(ms.get("path"))
                       and Path(ms["path"]).exists()))
        checks.append(("style_used 含 APA",
                       "APA" in str(result.get("style_used"))))

        docs = contract_mod.collect_docs(work)
        val = contract_mod.validate(result, CASE, docs)
        checks.append(("validate ok", val.get("ok")))
        checks.append(("证据全部可回查",
                       val.get("evidence_unverified") == 0))

        failed = [name for name, ok in checks if not ok]
        print(json.dumps({
            "ok": not failed,
            "checks": [{"check": n, "ok": ok} for n, ok in checks],
            "failed": failed,
            "status": result.get("status"),
            "entries": len(result.get("formatted_references") or []),
            "issues": len(result.get("citation_issues") or []),
            "evidence": len(result.get("evidence") or []),
            "validate_errors": val.get("errors"),
            "validate_warnings": val.get("warnings"),
            "tmp_dir": str(tmp) if args.keep else None,
        }, ensure_ascii=False, indent=1))
        return 0 if not failed else 1
    finally:
        if not args.keep:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
