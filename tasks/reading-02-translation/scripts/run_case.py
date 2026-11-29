#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口（文献翻译版）：读取 /input/case.json 与 PDF 材料，生成翻译流水线草稿。

流程：
1. 定位 case.json / task.md / PDF 材料
2. 解析每个 PDF（文本层、阅读顺序、章节、表格、图注、公式、参考文献）
3. 从解析结果构建翻译单元（segments）与术语候选表（glossary 模板）
4. 读取 output_contract，生成 /app/output/result.json 草稿
5. 输出 case_brief.md（给 Agent 的下一步说明）与 parse/segments 索引

Agent 之后只需：确认术语表 → 按 segments 逐段翻译 → segments.py merge →
contract.py apply → verify.py check → contract.py validate。

用法：
  python run_case.py --input /input --output /app/output --work /app/work
  python run_case.py --input ./case_input --output ./out --work ./work
"""

import argparse
import glob
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pdf_structure  # noqa: E402
import contract as contract_mod  # noqa: E402
import segments as segments_mod  # noqa: E402
import glossary as glossary_mod  # noqa: E402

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
    """从 case.json 中递归收集 PDF 路径。"""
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
    # 去重
    out = []
    seen = set()
    for p in found:
        key = str(p.resolve()) if p.exists() else str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def discover_pdfs(case, input_dir):
    """优先用 case.json 声明的材料；否则递归扫描输入目录。"""
    pdfs = _collect_pdf_strings(case, input_dir) if case else []
    pdfs = [p for p in pdfs if p.exists()]
    if not pdfs:
        for p in sorted(Path(input_dir).rglob("*.pdf")):
            if any(part in ("work", "output", ".git") for part in p.parts):
                continue
            pdfs.append(p)
    return pdfs


def extract_question_lines(text):
    """从题面中提取可能的问题/编号要求，帮助 Agent 不漏答。"""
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
                seg_paths=None, glossary_paths=None):
    lines = ["# 案例运行简报", ""]
    lines.append("## 输入")
    lines.append("- case.json：`%s`" % case_path)
    lines.append("- 解析文档数：%d" % len(docs))
    for p in parse_paths:
        lines.append("  - `%s`" % p)
    lines.append("")
    if task_text:
        lines.append("## 题面（task.md）")
        lines.append("")
        excerpt = task_text.strip()
        if len(excerpt) > 6000:
            excerpt = excerpt[:6000] + "\n\n...[题面过长，完整内容请直接读取 task.md]"
        lines.append(excerpt)
        lines.append("")
        hints = extract_question_lines(task_text)
        if hints:
            lines.append("### 题面问题线索（可能需要在 answers.json 中回答）")
            for h in hints:
                lines.append("- %s" % h)
            lines.append("")
    lines.append("## 输出契约字段")
    if not result.get("_meta", {}).get("contract_found", True):
        lines.append("")
        lines.append("**注意**：未在 case.json 中发现 `output_contract`，已按默认翻译字段输出。"
                     "请核对 task.md 是否有额外问题或字段要求；有则写入 answers.json 并用 apply 合并。")
    fields = result.get("_meta", {}).get("field_count", 0)
    lines.append("- 字段数：%s" % fields)
    for key, val in result.items():
        if key in ("case_id", "status", "pending_fields", "evidence", "uncertainty",
                   "sources", "change_log", "_meta"):
            continue
        kind = type(val).__name__
        if val is None:
            lines.append("- `%s`：**待补答**（null）" % key)
        else:
            lines.append("- `%s`：已自动填充（%s）" % (key, kind))
    pending = result.get("pending_fields") or []
    if pending:
        lines.append("")
        lines.append("## 待补答字段")
        lines.append("以下字段无法只靠版式解析得出，需要 Agent 依据 task.md 与解析结果回答：")
        for p in pending:
            lines.append("- `%s`" % p)
        lines.append("")
        lines.append("已生成补答模板：`/app/work/answers.template.json`（字段已列出）。"
                     "翻译类字段的补答顺序见下方「翻译流水线」。")
    lines.append("")
    lines.append("## 解析质量")
    for d in docs:
        cov = d.get("coverage", {})
        lines.append("- `%s`：%s 页，文本页 %s，表格 %s，图 %s，公式 %s，参考文献 %s"
                     % (Path(d.get("source", {}).get("path", "?")).name,
                        cov.get("pages"), cov.get("pages_with_text"),
                        cov.get("tables"), cov.get("figures"), cov.get("formulas"),
                        cov.get("references")))
        for w in (d.get("warnings") or []):
            lines.append("  - 警告：%s" % w)
    lines.append("")
    if seg_paths or glossary_paths:
        lines.append("## 翻译流水线产物")
        for p in (seg_paths or []):
            lines.append("- 翻译单元：`%s`（按 segment_id 顺序翻译；view 分批查看）" % p)
        for p in (glossary_paths or []):
            lines.append("- 术语候选表：`%s`（确认候选并填写译名后另存为 glossary.json）" % p)
        lines.append("")
    lines.append("## 下一步")
    lines.append("1. 确认术语表：读 `glossary.template.json`，填写译名，存为 "
                 "`/app/work/glossary.json`。")
    lines.append("2. 逐段翻译：用 `segments.py view` 按范围读 `segments.json`，"
                 "把译文写入 `/app/work/answers.json`（每项只需 segment_id/translation/"
                 "notes/flags）。")
    lines.append("3. 合并并校验（命令里的 <segments> 用上面列出的 segments.json 路径替换）：")
    skill_dir = str(HERE.parent)
    lines.append("```bash")
    lines.append("python3 \"%s/scripts/segments.py\" merge --segments <segments> "
                 "--patch /app/work/answers.json --out /app/work/answers.full.json"
                 % skill_dir)
    lines.append("python3 \"%s/scripts/contract.py\" apply "
                 "--result /app/output/result.json --patch /app/work/answers.full.json "
                 "--case %s" % (skill_dir, case_path or "/input/case.json"))
    lines.append("python3 \"%s/scripts/verify.py\" check "
                 "--result /app/output/result.json --work /app/work "
                 "--case %s --glossary /app/work/glossary.json"
                 % (skill_dir, case_path or "/input/case.json"))
    lines.append("python3 \"%s/scripts/contract.py\" validate "
                 "--result /app/output/result.json --case %s --work /app/work"
                 % (skill_dir, case_path or "/input/case.json"))
    lines.append("```")
    lines.append("4. 若无法补答：保持 `status=partial`，在 `uncertainty` 写明原因，不要编造。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="案例入口：case.json + PDF → result.json 草稿")
    ap.add_argument("--input", default="/input", help="输入目录（默认 /input）")
    ap.add_argument("--output", default="/app/output", help="输出目录（默认 /app/output）")
    ap.add_argument("--work", default="/app/work", help="工作目录（默认 /app/work）")
    ap.add_argument("--case", default=None, help="case.json 路径（默认自动查找）")
    ap.add_argument("--ocr", choices=["auto", "off"], default="auto")
    ap.add_argument("--src-lang", choices=["auto", "en", "zh"], default="auto",
                    help="术语抽取的源语言（默认按字符比例自动判断）")
    ap.add_argument("--max-pages", type=int, default=0)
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
        case_warnings.append("未找到 case.json；将使用默认结构化字段集")

    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.exists() else ""
    if not task_text:
        for p in sorted(input_dir.glob("*.md")):
            task_text = read_text(p)
            task_path = p
            break

    pdfs = discover_pdfs(case, input_dir)
    docs = []
    parse_paths = []
    parse_errors = []
    seg_paths = []
    glossary_paths = []
    for pdf in pdfs:
        try:
            doc, paths = pdf_structure.parse_one(
                str(pdf), str(parses_dir), ocr_mode=args.ocr,
                max_pages=args.max_pages or None)
            docs.append(doc)
            parse_paths.append(paths["parse_json"])
            # 翻译单元与术语候选
            seg_out = parses_dir / (Path(pdf).stem + ".segments.json")
            segs, seg_stats = segments_mod.build_segments(doc)
            cov = segments_mod.coverage_report(doc, segs)
            segments_mod.save_json(seg_out, {
                "tool": "segments",
                "tool_version": segments_mod.TOOL_VERSION,
                "source": doc.get("source", {}).get("path"),
                "segments": segs, "stats": seg_stats, "coverage": cov})
            seg_paths.append(str(seg_out))
            gl_out = parses_dir / (Path(pdf).stem + ".glossary.template.json")
            tpl = glossary_mod.build_glossary_template(doc, args.src_lang)
            glossary_mod.save_json(gl_out, tpl)
            glossary_paths.append(str(gl_out))
        except Exception as exc:
            parse_errors.append({"input": str(pdf), "error": str(exc)})

    spec, cpath, _ = contract_mod.find_contract(case) if case else (None, None, None)
    result = contract_mod.build_result(case or {}, case_path, docs, spec, cpath)
    if case_warnings or parse_errors:
        extra = [{"note": w} for w in case_warnings]
        extra += [{"note": "解析失败：%s (%s)" % (e["input"], e["error"])}
                  for e in parse_errors]
        result.setdefault("uncertainty", [])
        result["uncertainty"].extend(extra)
        if parse_errors and not docs:
            result["status"] = "failed"

    output_result = output_dir / "result.json"
    contract_mod.save_json(output_result, result)

    template_path = work_dir / "answers.template.json"
    if result.get("pending_fields"):
        template = contract_mod.build_answer_template(case or {}, result)
        contract_mod.save_json(template_path, template)

    brief_path = work_dir / "case_brief.md"
    write_brief(brief_path, case_path, case, docs, parse_paths, result, task_text,
                seg_paths=seg_paths, glossary_paths=glossary_paths)

    index = {
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "pdfs": [str(p) for p in pdfs],
        "parses": parse_paths,
        "parse_errors": parse_errors,
        "segments": seg_paths,
        "glossary_templates": glossary_paths,
        "brief": str(brief_path),
        "result": str(output_result),
    }
    contract_mod.save_json(work_dir / "parse_index.json", index)

    summary = {
        "ok": bool(docs) and not parse_errors,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": result.get("pending_fields"),
        "documents": len(docs),
        "result": str(output_result),
        "brief": str(brief_path),
        "answers_template": str(template_path) if result.get("pending_fields") else None,
        "coverage": [{
            "path": d.get("source", {}).get("path"),
            "pages": d.get("coverage", {}).get("pages"),
            "tables": d.get("coverage", {}).get("tables"),
            "figures": d.get("coverage", {}).get("figures"),
            "references": d.get("coverage", {}).get("references"),
            "warnings": d.get("warnings"),
        } for d in docs],
        "errors": parse_errors + case_warnings,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if summary["ok"] or docs else 1


if __name__ == "__main__":
    sys.exit(main())
