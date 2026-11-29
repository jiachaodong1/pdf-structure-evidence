#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口：读取 /input/case.json 与 PDF 材料，生成结构化解析结果草稿。

流程：
1. 定位 case.json / task.md / PDF 材料
2. 解析每个 PDF（文本层、阅读顺序、章节、表格、图注、公式、参考文献）
3. 读取 output_contract，生成 /app/output/result.json 草稿
4. 输出 case_brief.md（给 Agent 的下一步说明）与 parse 索引

Agent 之后只需：依据题面补答 pending_fields，然后用 contract.py apply 合并，
再用 contract.py validate 自检。

用法：
  python run_case.py --input /input --output /app/output --work /app/work
  python run_case.py --input ./case_input --output ./out --work ./work
"""

import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

try:
    import pdf_structure  # noqa: E402
except Exception as exc:  # 缺第三方库时不崩：降级为纯文本兜底，结果标注 failed/partial
    pdf_structure = None
    _PDF_IMPORT_ERROR = str(exc)
else:
    _PDF_IMPORT_ERROR = None

import contract as contract_mod  # noqa: E402
import notes as notes_mod  # noqa: E402

PDF_KEYS = ("input_files", "inputFiles", "files", "materials", "attachments",
            "pdfs", "pdf", "documents", "resources", "data")
TEXT_SUFFIXES = (".txt", ".md", ".markdown")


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


def discover_texts(case, input_dir):
    """收集纯文本 / Markdown 材料（与 PDF 并列，避免文本类案例被静默漏掉）。

    指令文件（task.md）与案例清单（case.json）不是科研材料，不纳入笔记解析。
    """
    skip_names = {"task.md", "case.json", "caseId.json"}
    texts = []
    seen = set()

    def add(val):
        if not isinstance(val, str):
            return
        low = val.lower()
        if low.endswith(TEXT_SUFFIXES):
            p = Path(val)
            if p.name in skip_names:
                return
            if not p.is_absolute():
                p = Path(input_dir) / p
            if p.exists() and str(p) not in seen:
                seen.add(str(p))
                texts.append(p)

    def walk(val, depth=0):
        if depth > 6:
            return
        if isinstance(val, str):
            add(val)
        elif isinstance(val, list):
            for v in val:
                walk(v, depth + 1)
        elif isinstance(val, dict):
            for v in val.values():
                walk(v, depth + 1)

    if case:
        walk(case)
    for p in sorted(Path(input_dir).rglob("*")):
        if any(part in ("work", "output", ".git") for part in p.parts):
            continue
        if p.name in skip_names:
            continue
        if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES and str(p) not in seen:
            seen.add(str(p))
            texts.append(p)
    return texts


def parse_text_document(path):
    """纯文本/Markdown 兜底：包成与 parse.json 同构的最小文档，章节/锚点粒度下降并标注。"""
    text = read_text(path)
    try:
        sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except Exception:
        sha = None
    doc = {
        "schema_version": "1.0",
        "tool": {"name": "text_fallback", "version": "1.0.0"},
        "source": {"path": str(path), "sha256": sha, "pages": 1,
                   "pages_parsed": 1, "metadata": {}},
        "document": {
            "title": Path(path).stem, "title_block": "", "abstract": "",
            "abstract_block": "", "keywords": [], "authors": [], "affiliations": [],
            "sections": [], "references": [],
        },
        "pages": [{
            "page": 1, "width": 0, "height": 0, "rotation": 0,
            "blocks": [{"id": "p1-b0", "type": "body", "text": text,
                        "bbox": None, "chars": len(text), "lines": []}],
            "chars": len(text), "text_layer": True, "error": None,
        }],
        "tables": [], "figures": [], "formulas": [],
        "coverage": {"pages": 1, "pages_with_text": 1, "tables": 0,
                     "figures": 0, "formulas": 0, "sections": 0,
                     "references": 0, "low_text_pages": []},
        "warnings": ["纯文本/Markdown 输入：按单页正文块摄取，章节切分与锚点粒度下降，需 Agent 复核。"],
    }
    return doc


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


def write_brief(path, case_path, case, docs, parse_paths, result, task_text):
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
        lines.append("**注意**：未在 case.json 中发现 `output_contract`，已按默认结构化字段输出。"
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
                     "把每个 pending 字段填好（不要留 null），再运行：")
        lines.append("```bash")
        lines.append("python scripts/contract.py apply --result %s --patch answers.json --case %s"
                     % ("<输出 result.json>", case_path))
        lines.append("```")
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
    lines.append("## 下一步")
    lines.append("1. 用 `query.py` 按页/章节/关键词检索 `parse.json`（不要整份读入上下文）。")
    lines.append("2. 把题面要求的答案写入 `/app/work/answers.json`，每条结论带 page + block_id。")
    skill_dir = str(HERE.parent)
    lines.append("3. 合并并校验：")
    lines.append("```bash")
    lines.append("python3 \"%s/scripts/contract.py\" apply "
                 "--result /app/output/result.json --patch /app/work/answers.json "
                 "--case %s" % (skill_dir, case_path or "/input/case.json"))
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
    ap.add_argument("--max-pages", type=int, default=0)
    args = ap.parse_args()
    try:
        return _run(args)
    except Exception as exc:  # 顶层兜底：未预期异常也落一份 partial/failed 结果，不裸奔退出
        return _on_entry_exception(args, exc)


def _run(args):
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
    texts = discover_texts(case, input_dir)
    docs = []
    parse_paths = []
    parse_errors = []
    notes_errors = []
    if pdf_structure is None and pdfs:
        parse_errors.append({"input": ",".join(str(p) for p in pdfs),
                             "error": "缺少 PyMuPDF 解析库：%s" % _PDF_IMPORT_ERROR})
    for pdf in pdfs:
        if pdf_structure is None:
            break
        try:
            doc, paths = pdf_structure.parse_one(
                str(pdf), str(parses_dir), ocr_mode=args.ocr,
                max_pages=args.max_pages or None)
            # 结构化笔记：paper_card + 章节笔记 + 证据锚点
            notes_path = parses_dir / (Path(pdf).stem + ".notes.json")
            notes_md = parses_dir / (Path(pdf).stem + ".notes.md")
            try:
                doc["notes"] = notes_mod.build(
                    paths["parse_json"], str(notes_path), str(notes_md))
            except Exception as exc:
                notes_errors.append({"input": str(pdf), "error": str(exc)})
            docs.append(doc)
            parse_paths.append(paths["parse_json"])
        except Exception as exc:
            parse_errors.append({"input": str(pdf), "error": str(exc)})

    # 纯文本 / Markdown 材料：走最小兜底文档，不静默漏材料
    for txt in texts:
        try:
            doc = parse_text_document(txt)
            parse_json = parses_dir / (Path(txt).stem + ".parse.json")
            notes_path = parses_dir / (Path(txt).stem + ".notes.json")
            notes_md = parses_dir / (Path(txt).stem + ".notes.md")
            contract_mod.save_json(parse_json, doc)
            try:
                doc["notes"] = notes_mod.build(
                    str(parse_json), str(notes_path), str(notes_md))
            except Exception as exc:
                notes_errors.append({"input": str(txt), "error": str(exc)})
            docs.append(doc)
            parse_paths.append(str(parse_json))
        except Exception as exc:
            parse_errors.append({"input": str(txt), "error": str(exc)})

    spec, cpath, _ = contract_mod.find_contract(case) if case else (None, None, None)
    result = contract_mod.build_result(case or {}, case_path, docs, spec, cpath)

    # 论文卡片语义槽为空时强制 partial：必须由 Agent 依据候选句补答
    card_missing = {}
    for key, val in list(result.items()):
        if contract_mod.resolve_field(key) != "paper_card" or not isinstance(val, dict):
            continue
        slots = ["research_question", "background", "methods", "data",
                 "key_results", "limitations", "conclusion"]
        missing = [s for s in slots if not val.get(s)]
        if missing:
            card_missing[key] = missing
            result["status"] = "partial"
            pending = result.setdefault("pending_fields", [])
            if key not in pending:
                pending.append(key)
            result.setdefault("uncertainty", []).append({
                "note": "paper_card 语义槽为空：%s；请依据 notes.json 的 "
                        "paper_card_candidates 补答后 apply。" % missing})
    if case_warnings or parse_errors or notes_errors:
        extra = [{"note": w} for w in case_warnings]
        extra += [{"note": "解析失败：%s (%s)" % (e["input"], e["error"])}
                  for e in parse_errors]
        extra += [{"note": "笔记生成失败：%s (%s)" % (e["input"], e["error"])}
                  for e in notes_errors]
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
    write_brief(brief_path, case_path, case, docs, parse_paths, result, task_text)

    index = {
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "pdfs": [str(p) for p in pdfs],
        "texts": [str(p) for p in texts],
        "parses": parse_paths,
        "parse_errors": parse_errors,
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
        "errors": parse_errors + notes_errors + case_warnings,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    # 只要 result.json 已落盘即返回 0：partial/failed 也是可复核的部分结果；
    # 仅当结果文件都写不出来时才返回非 0。
    return 0


def _on_entry_exception(args, exc):
    """顶层异常兜底：尽力写一份 failed/partial result.json，不把未预期异常变成非 0 崩溃。"""
    work_dir = Path(getattr(args, "work", "/app/work"))
    output_dir = Path(getattr(args, "output", "/app/output"))
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)
        result = {
            "case_id": "unknown-case",
            "status": "failed",
            "pending_fields": [],
            "evidence": [],
            "uncertainty": [{"note": "入口未预期异常，已生成部分结果，请人工接管：%s: %s"
                                    % (type(exc).__name__, exc)}],
            "sources": [],
            "change_log": [{"action": "entry_exception",
                            "error": "%s: %s" % (type(exc).__name__, exc),
                            "at": datetime.datetime.now(datetime.timezone.utc).isoformat()}],
        }
        contract_mod.save_json(output_dir / "result.json", result)
        (work_dir / "case_brief.md").write_text(
            "# 入口异常\n\n%s: %s\n\n请人工接管后重新运行。\n"
            % (type(exc).__name__, exc), encoding="utf-8")
    except Exception:
        pass
    print(json.dumps({"ok": False, "status": "failed",
                      "error": "%s: %s" % (type(exc).__name__, exc)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
