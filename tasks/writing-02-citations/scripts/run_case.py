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
import citation_analyzer  # noqa: E402
import styles as styles_mod  # noqa: E402

PDF_KEYS = ("input_files", "inputFiles", "files", "materials", "attachments",
            "pdfs", "pdf", "documents", "resources", "data")

MANUSCRIPT_EXTS = (".txt", ".md", ".docx")
BIB_EXTS = (".bib", ".ris")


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


def discover_other_files(input_dir, case_path=None, task_path=None):
    """收集稿件（.txt/.md/.docx）与文献库（.bib/.ris）；排除 case/task/说明文件。"""
    skip = set()
    for p in (case_path, task_path):
        if p:
            skip.add(str(Path(p).resolve()))
    found = []
    for p in sorted(Path(input_dir).rglob("*")):
        if p.is_dir() or p.suffix.lower() not in MANUSCRIPT_EXTS + BIB_EXTS:
            continue
        if any(part in ("work", "output", ".git", "parses") for part in p.parts):
            continue
        if str(p.resolve()) in skip:
            continue
        name = p.name.lower()
        if re.match(r"^(case|task|readme)[._-]", name):
            continue
        found.append(p)
    return found


def docx_text(path):
    """极简 .docx 文本抽取（zipfile + document.xml 段落标签，标准库实现）。"""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception as exc:
        return "", "docx 解析失败：%s" % exc
    out = []
    for para in re.split(r"</w:p>", xml):
        texts = re.findall(r"<w:t[^>]*>([^<]*)</w:t>", para)
        line = "".join(texts).strip()
        if line:
            out.append(line)
    return "\n\n".join(out), None


def refs_from_text(text):
    """从纯文本稿件的 References 段提取条目（无 bib/ris/PDF 文献表时兜底）。"""
    m = re.search(r"(?im)^\s*(references?|bibliography|参考文献)\s*:?\s*$", text or "")
    if not m:
        return None
    tail = text[m.end():]
    entries = []
    cur = None
    for line in tail.splitlines():
        lm = re.match(r"^\s*\[?(\d{1,3})\]?[\.\)]\s+(.+)", line)
        if lm:
            if cur:
                entries.append(cur)
            cur = lm.group(2)
        elif cur is not None and line.strip():
            cur += " " + line.strip()
        elif cur is not None:
            entries.append(cur)
            cur = None
    if cur:
        entries.append(cur)
    return [{"text": e} for e in entries if e.strip()]


def apply_renumbering(text, mapping, proposal):
    """把重编号提案应用到稿件文本（只替换能干净映射的数字制标记）。"""
    spans = []
    for m in mapping or []:
        if m.get("kind") != "numeric":
            continue
        numbers = [x["entry_index"] for x in m.get("maps_to") or []
                   if isinstance(x, dict) and isinstance(x.get("entry_index"),
                                                         int)
                   and not x.get("note")]
        if not numbers:
            continue  # 缺失引用不重编号
        # 保留原标记内格式（空格/区间符），仅替换数字
        new_marker = m["marker"]
        for n in sorted(set(numbers), reverse=True):
            if n in proposal:
                new_marker = re.sub(r"(?<!\d)%d(?!\d)" % n,
                                    str(proposal[n]), new_marker)
        if new_marker == m["marker"]:
            continue
        for pos in re.finditer(re.escape(m["marker"]), text):
            spans.append((pos.start(), pos.end(), new_marker))
    spans.sort(key=lambda s: -s[0])
    for s, e, nm in spans:
        text = text[:s] + nm + text[e:]
    return text


def merge_citation_reports(reports):
    """多文档报告合并（用于报告类产物；result.json 由 contract 按文档合并）。"""
    if not reports:
        return None
    if len(reports) == 1:
        return reports[0]
    merged = dict(reports[0])
    for key in ("in_text_citations", "citation_map", "citation_issues",
                "formatted_references"):
        merged[key] = []
    for i, r in enumerate(reports):
        tag = {"source_doc": i + 1}
        for key in ("in_text_citations", "citation_map", "citation_issues",
                    "formatted_references"):
            for item in r.get(key) or []:
                item = dict(item)
                item["source_doc"] = i + 1
                merged[key].append(item)
    merged["summary"] = {
        "in_text_citation_count": sum(
            (r.get("summary") or {}).get("in_text_citation_count", 0)
            for r in reports),
        "entry_count": sum((r.get("summary") or {}).get("entry_count", 0)
                           for r in reports),
        "issue_count": sum((r.get("summary") or {}).get("issue_count", 0)
                           for r in reports),
        "error_count": sum((r.get("summary") or {}).get("error_count", 0)
                           for r in reports),
        "warning_count": sum((r.get("summary") or {}).get("warning_count", 0)
                             for r in reports),
    }
    return merged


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
        lines.append("python scripts/contract.py apply --result %s --patch answers.json "
                     "--case %s --work %s"
                     % ("<输出 result.json>", case_path, Path(path).parent))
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
        rep = d.get("citations")
        if rep:
            s = rep.get("summary") or {}
            lines.append("  - 引用分析：样式 %s，正文引用 %d 处（数字制 %d / 著者-出版年 %d），"
                         "文献表 %d 条，问题 %d（错误 %d / 警告 %d）"
                         % (rep.get("style"), s.get("in_text_citation_count", 0),
                            s.get("numeric_markers", 0),
                            s.get("author_year_markers", 0),
                            s.get("entry_count", 0), s.get("issue_count", 0),
                            s.get("error_count", 0), s.get("warning_count", 0)))
    lines.append("")
    lines.append("## 下一步")
    lines.append("1. 用 `query.py` 按页/章节/关键词检索 `parse.json`（不要整份读入上下文）。")
    lines.append("2. 把题面要求的答案写入 `/app/work/answers.json`，每条结论带 page + block_id。")
    skill_dir = str(HERE.parent)
    lines.append("3. 合并并校验：")
    lines.append("```bash")
    lines.append("python3 \"%s/scripts/contract.py\" apply "
                 "--result /app/output/result.json --patch /app/work/answers.json "
                 "--case %s --work /app/work" % (skill_dir,
                                                 case_path or "/input/case.json"))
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

    # 稿件与文献库材料
    other_files = discover_other_files(input_dir, case_path, task_path)
    extra_entries = []
    ms_blocks = None
    ms_text = None
    ms_source = None
    for f in other_files:
        ext = f.suffix.lower()
        if ext == ".bib":
            extra_entries += citation_analyzer.parse_bibtex(read_text(f))
        elif ext == ".ris":
            extra_entries += citation_analyzer.parse_ris(read_text(f))
        elif ms_blocks is None:
            if ext == ".docx":
                text, err = docx_text(f)
                if err:
                    case_warnings.append("材料 %s：%s" % (f.name, err))
                    continue
            else:
                text = read_text(f)
            if text.strip():
                ms_blocks = citation_analyzer.text_to_blocks(text, source=f.name)
                ms_text = text
                ms_source = f

    pdfs = discover_pdfs(case, input_dir)
    docs = []
    parse_paths = []
    parse_errors = []
    style_hint, _ = citation_analyzer.detect_style(case or {}, task_text)
    for pdf in pdfs:
        try:
            doc, paths = pdf_structure.parse_one(
                str(pdf), str(parses_dir), ocr_mode=args.ocr,
                max_pages=args.max_pages or None)
            # 无文献表时，从稿件文本的 References 段兜底提取
            bib_texts = None
            if not extra_entries and not doc.get("document", {}).get("references"):
                if ms_text:
                    bib_texts = refs_from_text(ms_text)
            report = citation_analyzer.analyze_doc(
                doc, style_hint=style_hint,
                extra_entries=(extra_entries or bib_texts) or None,
                manuscript_blocks=ms_blocks, case=case, task_text=task_text)
            doc["citations"] = report
            contract_mod.save_json(paths["parse_json"], doc)  # 回写带引用分析的解析
            docs.append(doc)
            parse_paths.append(paths["parse_json"])
        except Exception as exc:
            parse_errors.append({"input": str(pdf), "error": str(exc)})

    # 纯稿件输入（无 PDF）：构造伪 doc 承载引用分析
    if not docs and ms_text is not None:
        pseudo = {
            "source": {
                "path": str(ms_source) if ms_source else "/input/manuscript.txt",
                "sha256": pdf_structure.sha256_file(str(ms_source)) if ms_source
                else "manuscript-only",
                "pages": 1,
                "metadata": {},
            },
            "document": {"references": refs_from_text(ms_text) or []},
            "pages": [],
            "coverage": {"pages": 1, "pages_with_text": 1, "tables": 0,
                         "figures": 0, "formulas": 0, "references":
                             len(refs_from_text(ms_text) or [])},
            "warnings": ["纯文本稿件输入，无 PDF；块级证据以稿件文件为来源"],
        }
        try:
            report = citation_analyzer.analyze_doc(
                pseudo, style_hint=style_hint,
                extra_entries=extra_entries or None,
                manuscript_blocks=ms_blocks, case=case, task_text=task_text)
            pseudo["citations"] = report
            docs.append(pseudo)
        except Exception as exc:
            parse_errors.append({"input": "manuscript", "error": str(exc)})

    # ---- 引用分析产物（可复核、可继续编辑）----
    cit_reports = [d.get("citations") for d in docs if d.get("citations")]
    merged = merge_citation_reports(cit_reports)
    citation_files = {}
    if merged:
        cite_dir = work_dir / "citations"
        for d in docs:
            if d.get("citations"):
                stem = Path(d["source"]["path"]).stem
                contract_mod.save_json(cite_dir / (stem + ".citations.json"),
                                       d["citations"])
        bib_json = {
            "style": merged.get("style"),
            "style_name": merged.get("style_name"),
            "entries": [],
            "citation_map": merged.get("citation_map"),
            "citation_issues": merged.get("citation_issues"),
            "renumbering_proposal": merged.get("renumbering_proposal"),
            "dedup_report": [r.get("dedup_report")
                             for r in cit_reports],
            "_note": "条目与证据的权威来源是 result.json 与 parses/*.parse.json；"
                     "本文件是便于编辑的文献表快照。",
        }
        bib_md_lines = ["# 参考文献（%s）" % merged.get("style_name", merged.get("style"))]
        for r in cit_reports:
            for e in r.get("formatted_references") or []:
                line = "[%d] %s" % (e.get("index"), e.get("formatted"))
                if e.get("doi"):
                    line += "  <!-- doi: %s -->" % e["doi"]
                if e.get("status") == "merged":
                    line += "  <!-- 由条目 %s 归并：%s -->" % (
                        e.get("merged_from"), e.get("merge_reasons"))
                bib_md_lines.append(line)
                bib_json["entries"].append(e)
        bib_md = output_dir / "bibliography.md"
        bib_md.write_text("\n".join(bib_md_lines) + "\n", encoding="utf-8")
        contract_mod.save_json(output_dir / "bibliography.json", bib_json)
        (output_dir / "citation_report.md").write_text(
            citation_analyzer.render_citation_report(merged), encoding="utf-8")
        citation_files["bibliography"] = str(bib_md)
        citation_files["bibliography_json"] = str(output_dir / "bibliography.json")
        citation_files["citation_report"] = str(output_dir / "citation_report.md")

        # 可编辑稿件：优先注释用户提供的稿件文本，否则按 PDF 阅读顺序渲染
        ms_path = output_dir / "manuscript.md"
        if ms_text is not None:
            ann = citation_analyzer.annotate_text(ms_text,
                                                  merged.get("citation_map") or [],
                                                  source=ms_source.name if ms_source else "manuscript")
            ms_path.write_text("# 稿件（带引用注释，样式：%s）\n\n%s\n"
                               % (merged.get("style"), ann), encoding="utf-8")
            if merged.get("renumbering_proposal"):
                rn_text = apply_renumbering(ms_text,
                                            merged.get("citation_map") or [],
                                            merged.get("renumbering_proposal") or {})
                if rn_text and rn_text != ms_text:
                    (output_dir / "manuscript_renumbered.md").write_text(
                        "# 稿件（已按首次出现顺序重排编号，样式：%s）\n\n%s\n"
                        % (merged.get("style"), rn_text), encoding="utf-8")
                    citation_files["manuscript_renumbered"] = str(
                        output_dir / "manuscript_renumbered.md")
        else:
            for d in docs:
                if d.get("citations"):
                    ms_path.write_text(citation_analyzer.build_annotated_manuscript(
                        d, d["citations"].get("citation_map") or [],
                        d["citations"].get("style")), encoding="utf-8")
                    break
        citation_files["manuscript"] = str(ms_path)
        # 契约 manuscript 字段的取值描述符（避免把全文塞进 result.json）
        for d in docs:
            if d.get("citations"):
                d["citations"]["manuscript"] = {
                    "path": str(ms_path),
                    "format": "markdown",
                    "annotated": True,
                    "note": "带引用注释的可编辑稿件；注释形如 "
                            "<!--引用 [n] → 文献[n] 作者 (年) | ok/missing-->；"
                            "若存在 manuscript_renumbered.md 则为应用重编号提案的版本。",
                }
                d["citations"]["manuscript"]["chars"] = len(
                    read_text(ms_path)) if ms_path.exists() else 0
                break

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
    if merged:
        log = result.get("change_log")
        if not isinstance(log, list):
            log = []
        log.append({"action": "citation_analysis",
                    "tool": "citation_analyzer",
                    "style": merged.get("style"),
                    "at": json.dumps({"issues": merged.get("summary", {})})})
        result["change_log"] = log

    output_result = output_dir / "result.json"
    pending_state = result.get("pending_fields") or []

    template_path = work_dir / "answers.template.json"
    if pending_state:
        template = contract_mod.build_answer_template(case or {}, result)
        contract_mod.save_json(template_path, template)

    brief_path = work_dir / "case_brief.md"
    write_brief(brief_path, case_path, case, docs, parse_paths, result, task_text)

    # 内部状态留在 work：最终 result.json 不输出 pending_fields
    contract_mod.save_json(work_dir / "pending_fields.json", {
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": pending_state,
    })
    contract_names = ([f["name"] for f in contract_mod.contract_fields(spec)]
                      if spec else [])
    if "pending_fields" not in contract_names:
        result.pop("pending_fields", None)
    run_meta = result.pop("_meta", None)
    if run_meta is not None:
        contract_mod.save_json(work_dir / "run_meta.json", run_meta)
    contract_mod.save_json(output_result, result)

    index = {
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "pdfs": [str(p) for p in pdfs],
        "parses": parse_paths,
        "parse_errors": parse_errors,
        "brief": str(brief_path),
        "result": str(output_result),
        "citation_files": citation_files,
    }
    contract_mod.save_json(work_dir / "parse_index.json", index)

    summary = {
        "ok": bool(docs) and not parse_errors,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": pending_state,
        "documents": len(docs),
        "result": str(output_result),
        "brief": str(brief_path),
        "answers_template": str(template_path) if pending_state else None,
        "citation_files": citation_files,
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
