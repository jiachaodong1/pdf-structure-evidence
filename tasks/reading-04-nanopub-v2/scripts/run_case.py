#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v2 案例入口：一次运行完成「解析 → 确定性断言抽取 → 质量门禁 → 契约填充
→ finalize → validate → JSONL 导出」，不再依赖 Agent 补答。

流程：
1. 定位 case.json / task.md / PDF 材料
2. pdf_structure 确定性解析（块/章节/表格/图注/公式/参考文献）
3. contract.build_result 读取 output_contract；extract.py 自动生成
   nanopublications / assertions / evidence / provenance / pubinfo /
   publication / quality_report
4. nanopub.finalize：编号、C1–C11 质量检查、去重、置信度、状态
5. contract.validate：契约完整性 + quote 回查；报告写入 work/validation.json
6. 导出 output/nanopubs.jsonl（每条 np 一行，下游可直接解析）

用法：
  python run_case.py --input /input --output /app/output --work /app/work
  python run_case.py --input ./case_input --output ./out --work ./work --max-claims 16
"""

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pdf_structure  # noqa: E402
import contract as contract_mod  # noqa: E402
import nanopub as nanopub_mod  # noqa: E402
import extract as extract_mod  # noqa: E402

PDF_KEYS = ("input_files", "inputFiles", "files", "materials", "attachments",
            "pdfs", "pdf", "documents", "resources", "data")


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def _collect_pdf_strings(obj, base_dir):
    found = []

    def add(val):
        if not isinstance(val, str):
            return
        low = val.lower()
        if low.endswith(".pdf") or ".pdf" in low:
            p = Path(val)
            if not p.is_absolute():
                p = Path(base_dir) / p
            found.append(p)

    def walk(val, depth=0):
        if depth > 6:
            return
        if isinstance(val, str):
            add(val)
        elif isinstance(val, list):
            for v in val:
                walk(v, depth + 1)
        elif isinstance(val, dict):
            for k, v in val.items():
                if k in PDF_KEYS or isinstance(v, (dict, list)):
                    walk(v, depth + 1)
                elif isinstance(v, str) and v.lower().endswith(".pdf"):
                    add(v)

    walk(obj)
    out, seen = [], set()
    for p in found:
        key = str(p.resolve()) if p.exists() else str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def discover_pdfs(case, input_dir):
    pdfs = _collect_pdf_strings(case, input_dir) if case else []
    pdfs = [p for p in pdfs if p.exists()]
    if not pdfs:
        for p in sorted(Path(input_dir).rglob("*.pdf")):
            if any(part in ("work", "output", ".git") for part in p.parts):
                continue
            pdfs.append(p)
    return pdfs


def extract_question_lines(text):
    lines = []
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or len(s) > 300:
            continue
        if ("?" in s or "？" in s
                or re.match(r"^(?:[-*]|\d+[\.、)])\s*", s)):
            lines.append(s)
    return lines[:15]


def write_brief(path, case_path, case, docs, parse_paths, result, task_text,
                validation, quality, result_path):
    lines = ["# 案例运行简报（v2：断言已自动生成）", ""]
    lines.append("## 输入")
    lines.append("- case.json：`%s`" % case_path)
    lines.append("- 解析文档数：%d" % len(docs))
    for p in parse_paths:
        lines.append("  - `%s`" % p)
    lines.append("")
    if task_text:
        lines.append("## 题面（task.md，节选）")
        lines.append("")
        excerpt = task_text.strip()
        if len(excerpt) > 5000:
            excerpt = excerpt[:5000] + "\n\n...[完整内容请直接读取 task.md]"
        lines.append(excerpt)
        lines.append("")
        hints = extract_question_lines(task_text)
        if hints:
            lines.append("### 题面问题线索")
            for h in hints:
                lines.append("- %s" % h)
            lines.append("")
    lines.append("## 自动填充结果")
    lines.append("- nanopublications：%d 条" % len(result.get("nanopublications") or []))
    lines.append("- assertions：%d 条" % len(result.get("assertions") or []))
    lines.append("- evidence：%d 条" % len(result.get("evidence") or []))
    lines.append("- status：`%s`" % result.get("status"))
    lines.append("- pending_fields：%s" % (result.get("pending_fields") or []))
    lines.append("")
    lines.append("## 抽取质量（quality_report）")
    for d in (quality or {}).get("documents", []):
        lines.append("- `%s`：扫描 %s 句，候选 %s 条，入选 %s 条，接受 %s 条，拒绝 %s 条"
                     % (Path(str(d.get("source_document") or "?")).name,
                        d.get("sentences_scanned"), d.get("candidates_after_dedup"),
                        d.get("selected"), d.get("accepted"),
                        d.get("rejected_count")))
        for g in (d.get("gaps") or []):
            lines.append("  - 缺口：%s" % g)
    rejects = []
    for d in (quality or {}).get("documents", []):
        rejects.extend(d.get("rejected") or [])
    if rejects:
        lines.append("")
        lines.append("### 被拒绝的候选（可复现的质量门禁）")
        for r in rejects[:15]:
            lines.append("- [%s] p.%s %s：%s" % (r.get("reason"), r.get("page"),
                                                r.get("block_id") or "-",
                                                (r.get("sentence") or "")[:120]))
    lines.append("")
    lines.append("## 校验（contract.validate）")
    lines.append("- ok：`%s`；errors：%d；warnings：%d；quote 未回查：%d"
                 % (validation.get("ok"), len(validation.get("errors") or []),
                    len(validation.get("warnings") or []),
                    validation.get("evidence_unverified", 0)))
    for e in (validation.get("errors") or [])[:10]:
        lines.append("  - error：%s" % e)
    for w in (validation.get("warnings") or [])[:10]:
        lines.append("  - warn：%s" % w)
    lines.append("")
    lines.append("## 下一步（可选人工精修，不是完成前提）")
    lines.append("1. 逐条复核 `nanopublications[].assertion.triple` 与 evidence。")
    lines.append("2. 低置信度条目已标 `confidence.review_required=true`，可人工确认或删除。")
    lines.append("3. 如需补充断言，写 `answers.json` 后运行：")
    lines.append("```bash")
    lines.append("python3 scripts/contract.py apply --result %s --patch answers.json --case %s"
                 % (result.get("_meta", {}).get("case_file") or "/input/case.json",
                    case_path or "/input/case.json"))
    lines.append("python3 scripts/nanopub.py finalize --result %s --parses <work>/parses"
                 % result_path)
    lines.append("```")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="v2 案例入口：PDF → 断言 → 契约结果")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--case", default=None)
    ap.add_argument("--ocr", choices=["auto", "off"], default="auto")
    ap.add_argument("--max-pages", type=int, default=0)
    ap.add_argument("--max-claims", type=int, default=16,
                    help="最多输出多少条断言（默认 16）")
    args = ap.parse_args()

    input_dir = Path(args.input)
    work_dir = Path(args.work)
    output_dir = Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    parses_dir = work_dir / "parses"
    parses_dir.mkdir(parents=True, exist_ok=True)

    case_path = Path(args.case) if args.case else contract_mod.find_case_file(input_dir)
    case = None
    case_warnings = []
    if case_path and case_path.exists():
        try:
            case = load_json(case_path)
        except Exception as exc:
            case_warnings.append("case.json 解析失败：%s" % exc)
    else:
        case_warnings.append("未找到 case.json；将使用默认 nanopub 字段集")

    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.exists() else ""
    if not task_text:
        for p in sorted(input_dir.glob("*.md")):
            task_text = read_text(p)
            task_path = p
            break

    pdfs = discover_pdfs(case, input_dir)
    docs, parse_paths, parse_errors = [], [], []
    for pdf in pdfs:
        try:
            doc, paths = pdf_structure.parse_one(
                str(pdf), str(parses_dir), ocr_mode=args.ocr,
                max_pages=args.max_pages or None)
            docs.append(doc)
            parse_paths.append(paths["parse_json"])
        except Exception as exc:
            parse_errors.append({"input": str(pdf), "error": str(exc)})

    spec, cpath, _ = contract_mod.find_contract(case) if case else (None, None, None)
    result = contract_mod.build_result(
        case or {}, case_path, docs, spec, cpath,
        default_fields=contract_mod.DEFAULT_NANOPUB_FIELDS)
    if case_warnings or parse_errors:
        extra = [{"note": w} for w in case_warnings]
        extra += [{"note": "解析失败：%s (%s)" % (e["input"], e["error"])}
                  for e in parse_errors]
        result.setdefault("uncertainty", [])
        result["uncertainty"].extend(extra)
        if parse_errors and not docs:
            result["status"] = "failed"

    # 仅当契约含无法确定性回答的额外字段时，才生成补答模板
    template_path = work_dir / "answers.template.json"
    if result.get("pending_fields"):
        contract_mod.save_json(
            template_path,
            contract_mod.build_answer_template(case or {}, result))

    result_path = output_dir / "result.json"
    # 先落盘草稿：即使后续 finalize/validate 异常，也有可用的部分结果
    contract_mod.save_json(result_path, result)

    # finalize：编号 / C1–C11 检查 / 去重 / 置信度 / 聚合 / 状态
    try:
        result, np_errors, np_warnings = nanopub_mod.finalize(result, docs)
        # 刷新顶层 assertions / evidence（finalize 可能补充 confidence 等字段）
        extract_mod.aggregate_fields(result)
    except Exception as exc:
        result.setdefault("uncertainty", []).append(
            {"note": "finalize 异常：%s；已保留解析/抽取草稿" % exc})
        result["status"] = "partial"
    contract_mod.save_json(result_path, result)

    # 校验：契约完整性 + quote 回查
    try:
        validation = contract_mod.validate(result, case, docs)
    except Exception as exc:
        validation = {"ok": False, "errors": ["validate 异常：%s" % exc],
                      "warnings": [], "evidence_unverified": None}
    contract_mod.save_json(work_dir / "validation.json", validation)

    # JSONL 导出（每条 np 一行）
    nps = result.get("nanopublications") or []
    jsonl_path = output_dir / "nanopubs.jsonl"
    try:
        with open(jsonl_path, "w", encoding="utf-8") as f:
            for np_ in nps:
                f.write(json.dumps(np_, ensure_ascii=False) + "\n")
    except Exception as exc:
        result.setdefault("uncertainty", []).append(
            {"note": "JSONL 导出失败：%s（result.json 仍可用）" % exc})

    quality = result.get("quality_report") or {}
    brief_path = work_dir / "case_brief.md"
    try:
        write_brief(brief_path, case_path, case, docs, parse_paths, result,
                    task_text, validation, quality, result_path)
    except Exception as exc:
        result.setdefault("uncertainty", []).append(
            {"note": "case_brief 生成失败：%s" % exc})
        contract_mod.save_json(result_path, result)

    index = {
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "pdfs": [str(p) for p in pdfs],
        "parses": parse_paths,
        "parse_errors": parse_errors,
        "brief": str(brief_path),
        "result": str(result_path),
        "jsonl": str(jsonl_path),
        "validation": str(work_dir / "validation.json"),
    }
    contract_mod.save_json(work_dir / "parse_index.json", index)

    summary = {
        "ok": bool(docs) and not parse_errors and validation.get("ok", False),
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": result.get("pending_fields"),
        "documents": len(docs),
        "nanopublications": len(nps),
        "assertions": len(result.get("assertions") or []),
        "evidence": len(result.get("evidence") or []),
        "quality": (quality.get("totals") if isinstance(quality, dict) else None),
        "validation": {"ok": validation.get("ok"),
                       "errors": (validation.get("errors") or [])[:10],
                       "warnings": len(validation.get("warnings") or []),
                       "evidence_unverified": validation.get("evidence_unverified")},
        "result": str(result_path),
        "jsonl": str(jsonl_path),
        "brief": str(brief_path),
        "answers_template": (str(template_path)
                             if result.get("pending_fields") else None),
        "errors": parse_errors + case_warnings,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    # 即使无 PDF/解析失败，也已写出 result.json；对 Harbor 始终返回 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
