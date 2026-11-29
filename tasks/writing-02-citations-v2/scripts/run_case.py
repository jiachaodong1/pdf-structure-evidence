#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口（v2）：读取 /input/case.json 与材料，确定性生成完整引用管理结果。

v2 相对 v1 的关键变化：
1. 材料发现更完整：PDF、.txt/.md、.docx、BibTeX、RIS、EndNote(.enw)、
   PubMed(.nbib)、纯文本文献表，以及 case.json 内联的稿件/文献库。
2. 稿件与文献库自动区分；文本稿件与 PDF 内容相似时用 PDF 的 page+block 证据，
   不相似时把 PDF 视为来源文档，避免把来源论文的引用混入稿件。
3. 契约字段全部确定性自动填充：formatted_references / citation_issues /
   citation_map / in_text_citations / dedup_report / style_used / manuscript /
   verification_notes / deduplication_decision / renumbering_proposal 等；
   只有真正无法从材料推导的字段才 pending。
4. 生成可编辑稿件：manuscript.md（主交付）、manuscript_annotated.md、
   manuscript_renumbered.md（编号更新）、manuscript_converted.md（样式转换）。
5. 生成 bibliography.md/json、citation_report.md、verification_report.md，
   并保留 page/block_id/quote 或 source_file/raw 证据链。

用法：
  python run_case.py --input /input --output /app/output --work /app/work
  python run_case.py --input ./case_input --output ./out --work ./work
"""

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pdf_structure  # noqa: E402
import contract as contract_mod  # noqa: E402
import citation_analyzer as analyzer  # noqa: E402
import styles as styles_mod  # noqa: E402

PDF_KEYS = ("input_files", "inputFiles", "files", "materials", "attachments",
            "pdfs", "pdf", "documents", "resources", "data")
TEXT_EXTS = (".txt", ".md", ".markdown", ".text")
DOC_EXTS = (".docx",)
BIB_EXTS = (".bib", ".ris", ".enw", ".nbib", ".csv", ".xml")
SKIP_DIRS = ("work", "output", ".git", "parses", "__pycache__")
CONTRACT_SKIP_KEYS = ("output_contract", "outputContract", "output_schema",
                      "outputSchema", "required_outputs", "requiredOutputs",
                      "fields", "properties")


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def docx_text(path):
    """极简 .docx 文本抽取（zipfile + document.xml 段落标签，标准库实现）。"""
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


def _collect_pdf_strings(obj, base_dir, depth=0):
    """从 case.json 中递归收集 PDF 路径。"""
    found = []

    def add(val):
        if not isinstance(val, str):
            return
        val = val.strip()
        if val.lower().endswith(".pdf"):
            p = Path(val)
            if not p.is_absolute():
                p = Path(base_dir) / p
            found.append(p)

    def walk(val, d=0):
        if d > 6:
            return
        if isinstance(val, str):
            add(val)
        elif isinstance(val, list):
            for v in val:
                walk(v, d + 1)
        elif isinstance(val, dict):
            for k, v in val.items():
                if k in CONTRACT_SKIP_KEYS:
                    continue
                if k in PDF_KEYS or isinstance(v, (dict, list)):
                    walk(v, d + 1)
                elif isinstance(v, str) and v.lower().endswith(".pdf"):
                    add(v)

    walk(obj, depth)
    out = []
    seen = set()
    for p in found:
        key = str(p.resolve()) if p.exists() else str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def discover_pdfs(case, input_dir):
    pdfs = _collect_pdf_strings(case, input_dir)
    pdfs = [p for p in pdfs if p.exists()]
    if not pdfs:
        for p in sorted(Path(input_dir).rglob("*.pdf")):
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            pdfs.append(p)
    return pdfs


def discover_files(input_dir, case_path=None, task_path=None):
    """扫描输入目录中的稿件/文献库文件（排除 case/task 与运行目录）。"""
    skip = set()
    for p in (case_path, task_path):
        if p:
            skip.add(str(Path(p).resolve()))
    found = []
    for p in sorted(Path(input_dir).rglob("*")):
        if p.is_dir() or p.suffix.lower() not in (
                TEXT_EXTS + DOC_EXTS + BIB_EXTS):
            continue
        if p.suffix.lower() == ".pdf":
            continue
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if str(p.resolve()) in skip:
            continue
        if re.match(r"^(case|task|readme)[._-]", p.name.lower()):
            continue
        if p.name in ("SKILL.md", "README.md"):
            continue
        found.append(p)
    return found


def _looks_like_reference_file(name, text):
    """判断 .txt/.md 是文献表还是稿件。"""
    low = name.lower()
    if re.search(r"(ref|bib|reference|bibliograph|文献|参考文献)", low):
        return True
    head = text[:4000]
    numbered = len(re.findall(r"(?m)^\s*\[?\d{1,3}\]?[\.\)、]\s+\S", head))
    years = len(re.findall(r"(?:19|20)\d{2}", head))
    dois = len(re.findall(r"10\.\d{4,9}/", head))
    cites = len(analyzer.NUM_CITE_RE.findall(head))
    ay = len(re.findall(r"[A-Z][a-z]+(?:\s+et\s+al\.?)?,\s*(?:19|20)\d{2}",
                        head))
    has_heading = bool(re.search(r"(?im)^\s*(references?|bibliography|"
                                 r"参考文献)\s*:?\s*$", head))
    if has_heading:
        return False  # 带 References 段的稿件仍按稿件处理
    if re.search(r"(?m)^RT\s+\S", head) and re.search(r"(?m)^(?:T1|TI)\s+\S",
                                                       head):
        return True  # RefWorks/CNKI 标签式导出
    ref_signal = numbered + years + dois
    cite_signal = cites + ay
    if numbered >= 3 and cite_signal == 0:
        return True
    if years >= 6 and dois >= 2 and cite_signal <= 1 and len(text) < 30000:
        return True
    return False


def _refs_from_text_section(text):
    """从稿件的 References/参考文献 段提取条目。"""
    m = re.search(r"(?im)^\s*(references?|bibliography|参考文献)\s*:?\s*$",
                  text or "")
    if not m:
        return []
    tail = (text or "")[m.end():]
    raw_items = analyzer.split_plain_reference_text(tail)
    out = []
    for i, item in enumerate(raw_items):
        e = analyzer.parse_reference_entry(
            item.get("text", ""), index=i + 1, source="manuscript_refs",
            printed_number=item.get("printed_number"))
        out.append(e)
    return out


def _inline_entry(item, i, case_path):
    """把 case.json 内联文献记录转成条目结构。"""
    if isinstance(item, str):
        e = analyzer.parse_reference_entry(item, index=i + 1, source="inline")
        e["source_file"] = None
        return e
    if not isinstance(item, dict):
        return None
    authors = item.get("authors") or item.get("author") or []
    if isinstance(authors, str):
        authors = [a.strip() for a in re.split(r";| and ", authors) if a.strip()]
    e = {
        "index": i + 1, "source": "inline", "source_file": None,
        "bibkey": item.get("key") or item.get("id") or item.get("bibkey"),
        "authors": authors, "year": item.get("year"),
        "title": item.get("title") or "",
        "journal": item.get("journal") or item.get("venue") or "",
        "volume": item.get("volume"), "issue": item.get("issue"),
        "pages": item.get("pages"), "doi": analyzer.clean_doi(item.get("doi")),
        "doi_declared": item.get("doi"),
        "type": item.get("type") or "journal",
        "raw": item.get("raw") or json.dumps(item, ensure_ascii=False),
    }
    return e


def collect_inline_materials(case, case_path):
    """从 case.json 收集内联稿件/文献库（跳过 output_contract 子树）。"""
    manuscripts = []
    bib_texts = []
    ris_texts = []
    ref_items = []
    ms_keys = {"manuscript", "manuscript_text", "manuscripttext", "draft",
               "article_text", "document_text", "full_text", "body",
               "稿件", "正文"}
    ref_keys = {"references", "bibliography", "reference_list", "referencelist",
                "library", "citation_library", "文献库", "参考文献",
                "reference_entries"}
    bib_keys = {"bibtex", "bib_text", "bibtex_text", "references_bibtex",
                "bibliography_bibtex", "bibtex_library", "library_bibtex"}

    def walk(obj, depth=0):
        if depth > 5:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in CONTRACT_SKIP_KEYS:
                    continue
                lk = str(k).lower()
                if isinstance(v, str):
                    if lk in bib_keys and "@" in v:
                        bib_texts.append(v)
                    elif v.strip().startswith("TY  -"):
                        ris_texts.append(v)
                    elif lk in ms_keys and len(v) > 80:
                        manuscripts.append(v)
                elif isinstance(v, list) and lk in ref_keys:
                    ref_items.extend(v)
                elif isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, depth + 1)

    walk(case)
    entries = []
    for t in bib_texts:
        entries += analyzer.parse_bibtex(t, source_file=None)
    for t in ris_texts:
        entries += analyzer.parse_ris(t, source_file=None)
    for i, item in enumerate(ref_items):
        e = _inline_entry(item, len(entries) + i, case_path)
        if e:
            entries.append(e)
    return manuscripts, entries


def _tokens(text):
    return set(re.findall(r"[A-Za-z0-9一-鿿]+", (text or "").lower()))


def _pdf_matches_manuscript(doc, ms_text):
    """PDF 正文与稿件文本的包含度，用于判断 PDF 是否就是该稿件。"""
    ms_tokens = _tokens(ms_text[:6000])
    if not ms_tokens:
        return 0.0
    pdf_text = []
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("type") in ("body", "heading"):
                pdf_text.append(b.get("text") or "")
        if len(" ".join(pdf_text)) > 8000:
            break
    pdf_tokens = _tokens(" ".join(pdf_text))
    if not pdf_tokens:
        return 0.0
    return len(ms_tokens & pdf_tokens) / max(1, len(ms_tokens))


def build_pseudo_doc(text, source_path, title=None):
    """把纯文本稿件包装成与 parse.json 同构的 doc（含块级证据）。"""
    blocks = []
    for i, para in enumerate(re.split(r"\n\s*\n", text or "")):
        t = analyzer.norm_ws(para)
        if not t:
            continue
        btype = ("heading" if analyzer.REF_HEADING_RE.match(t)
                 else "body")
        blocks.append({
            "id": "ms-p1-b%d" % (len(blocks) + 1),
            "type": btype, "text": t, "page": 1, "bbox": None,
            "source": (Path(source_path).name if source_path
                       else "inline-manuscript"),
            "lines": [], "superscripts": [],
            "order": len(blocks),
        })
    first = (blocks[0].get("text") if blocks else "") or ""
    doc_title = title or (first if len(first) < 200 else "")
    return {
        "source": {
            "path": str(source_path) if source_path else "inline-manuscript",
            "sha256": (pdf_structure.sha256_file(str(source_path))
                       if source_path and Path(source_path).exists()
                       else "inline"),
            "pages": 1, "pages_parsed": 1, "metadata": {},
        },
        "document": {"title": doc_title, "references": [],
                     "sections": [], "authors": [], "affiliations": []},
        "pages": [{"page": 1, "blocks": blocks}],
        "coverage": {"pages": 1, "pages_with_text": 1, "tables": 0,
                     "figures": 0, "formulas": 0, "sections": 0,
                     "references": 0, "total_chars": len(text or ""),
                     "low_text_pages": [], "ocr_pages": []},
        "tables": [], "figures": [], "formulas": [],
        "warnings": (["纯文本稿件输入，无 PDF；证据以稿件文本块（ms-p1-bN）为准"]
                     if (text or "").strip() else []),
    }


def _entry_records_to_refs(entries):
    return [{"text": e.get("raw") or "", "page": e.get("page"),
             "block_id": e.get("block_id"),
             "printed_number": e.get("printed_number")} for e in entries]


def merge_reports(reports):
    """把多个文档的引用报告合并为一份（用于生成文献表/报告产物）。"""
    if not reports:
        return None
    if len(reports) == 1:
        return reports[0]
    merged = dict(reports[0])
    for key in ("in_text_citations", "citation_map", "citation_issues",
                "formatted_references"):
        merged[key] = []
    for i, r in enumerate(reports):
        for key in ("in_text_citations", "citation_map", "citation_issues",
                    "formatted_references"):
            for item in r.get(key) or []:
                item = dict(item)
                item["source_doc"] = r.get("_source") or i + 1
                merged[key].append(item)
    merged["dedup_report"] = [r.get("dedup_report") for r in reports]
    merged["verification"] = {
        "offline_only": True,
        "reports": [r.get("verification") for r in reports],
    }
    merged["verification_notes"] = "\n\n".join(
        r.get("verification_notes") or "" for r in reports)
    merged["deduplication_decision"] = "\n\n".join(
        r.get("deduplication_decision") or "" for r in reports)
    merged["summary"] = {
        "in_text_citation_count": sum(
            (r.get("summary") or {}).get("in_text_citation_count", 0)
            for r in reports),
        "numeric_markers": sum((r.get("summary") or {}).get("numeric_markers", 0)
                               for r in reports),
        "author_year_markers": sum(
            (r.get("summary") or {}).get("author_year_markers", 0)
            for r in reports),
        "entry_count": sum((r.get("summary") or {}).get("entry_count", 0)
                           for r in reports),
        "issue_count": sum((r.get("summary") or {}).get("issue_count", 0)
                           for r in reports),
        "error_count": sum((r.get("summary") or {}).get("error_count", 0)
                           for r in reports),
        "warning_count": sum((r.get("summary") or {}).get("warning_count", 0)
                             for r in reports),
        "dedup_input_count": sum(
            (r.get("summary") or {}).get("dedup_input_count", 0)
            for r in reports),
        "dedup_merged": any((r.get("summary") or {}).get("dedup_merged")
                            for r in reports),
        "renumbering_needed": any((r.get("summary") or {}).get(
            "renumbering_needed") for r in reports),
        "conversion_needed": any((r.get("summary") or {}).get(
            "conversion_needed") for r in reports),
    }
    return merged


def apply_renumbering_text(text, mapping):
    """按 citation_map 把正文数字制标记更新为最终文献编号。"""
    spans = []
    for m in mapping or []:
        if m.get("kind") not in ("numeric", "superscript"):
            continue
        targets = m.get("maps_to") or []
        if not targets or any(t.get("entry_index") is None for t in targets):
            continue
        new_nums = sorted({t["entry_index"] for t in targets})
        new_marker = "[%s]" % ",".join(str(n) for n in new_nums)
        if new_marker == m.get("marker"):
            continue
        for pos in re.finditer(re.escape(m["marker"]), text):
            spans.append((pos.start(), pos.end(), new_marker))
    spans.sort(key=lambda s: -s[0])
    last_start = None
    for s, e, new in spans:
        if last_start is not None and e > last_start:
            continue
        text = text[:s] + new + text[e:]
        last_start = s
    return text


def build_manuscript_files(report, ms_text, ms_name, pdf_doc, out_dir):
    """生成可编辑稿件各版本，返回契约 manuscript 描述符。"""
    out_dir = Path(out_dir)
    mapping = report.get("citation_map") or []
    style = report.get("style")
    style_display = report.get("style_display") or style
    variants = {}
    annotated_text = None
    source_text = ms_text
    if source_text is None and pdf_doc is not None:
        parts = []
        for pg in pdf_doc.get("pages", []):
            for b in pg.get("blocks", []):
                if b.get("type") in ("body", "heading"):
                    parts.append(b.get("text") or "")
        source_text = "\n\n".join(parts)
    if source_text is not None and not source_text.strip():
        source_text = None
    if source_text is None:
        return None
    header = ("<!-- 可编辑稿件 | 目标样式：%s | 由 citation-reference-manager v2 "
              "生成；HTML 注释为核对信息，不影响正文 -->\n\n" % style_display)

    # 1) 带引用注释版本
    if source_text is not None:
        annotated_text = analyzer.annotate_text(
            source_text, mapping, source=ms_name or "manuscript")
        path = out_dir / "manuscript_annotated.md"
        path.write_text(header + annotated_text + "\n", encoding="utf-8")
        variants["annotated"] = str(path)

    # 2) 样式转换版本（数字制 ↔ 著者-出版年；纯重编号不生成转换版本）
    converted_path = None
    conv = report.get("conversion") or {}
    replacements = conv.get("replacements") or {}
    conv_mode = (conv.get("stats") or {}).get("mode")
    if source_text is not None and replacements and conv_mode != "renumber":
        converted = analyzer.apply_marker_replacements(source_text, replacements)
        if converted != source_text:
            converted_path = out_dir / "manuscript_converted.md"
            note = ("<!-- 已按目标样式 %s 转换正文引用标记；未解析标记保留原样，"
                    "详见 citation_report.md 与 uncertainty -->\n\n" % style_display)
            converted_path.write_text(note + converted + "\n", encoding="utf-8")
            variants["converted"] = str(converted_path)

    # 3) 编号更新版本（数字制且存在重编号提案）
    renumbered_path = None
    if source_text is not None and report.get("renumbering_proposal") \
            and styles_mod.is_numeric_style(style):
        renumbered = apply_renumbering_text(source_text, mapping)
        if renumbered != source_text:
            renumbered_path = out_dir / "manuscript_renumbered.md"
            note = ("<!-- 已按首次出现顺序更新正文编号；文献表编号见 "
                    "bibliography.md -->\n\n")
            renumbered_path.write_text(note + renumbered + "\n", encoding="utf-8")
            variants["renumbered"] = str(renumbered_path)

    # 4) 选择主交付
    main_path = out_dir / "manuscript.md"
    if converted_path is not None:
        body = converted_path.read_text(encoding="utf-8")
        main_path.write_text(body, encoding="utf-8")
        main_kind = "converted"
    elif renumbered_path is not None:
        body = renumbered_path.read_text(encoding="utf-8")
        main_path.write_text(body, encoding="utf-8")
        main_kind = "renumbered"
    elif annotated_text is not None:
        main_path.write_text(header + annotated_text + "\n", encoding="utf-8")
        main_kind = "annotated"
    else:
        return None
    variants["main"] = str(main_path)
    return {
        "path": str(main_path),
        "format": "markdown",
        "style": style_display,
        "kind": main_kind,
        "annotated": main_kind == "annotated",
        "converted": main_kind == "converted",
        "renumbered": main_kind == "renumbered",
        "chars": len(main_path.read_text(encoding="utf-8")),
        "variants": variants,
        "note": "主交付为 %s 版本；annotated 版本含逐条引用核对注释，"
                "converted 版本按目标样式转换正文标记，renumbered 版本已更新编号。"
                % main_kind,
    }


def build_bibliography_files(report, out_dir):
    """写出 bibliography.md / bibliography.json（可继续编辑的文献表快照）。"""
    out_dir = Path(out_dir)
    entries = report.get("formatted_references") or []
    lines = ["# 参考文献（%s）" % (report.get("style_display")
                                  or report.get("style_name") or ""), ""]
    for e in entries:
        line = "[%s] %s" % (e.get("index"), e.get("formatted"))
        if e.get("status") == "merged":
            line += "  <!-- 由输入条目 %s 归并：%s -->" % (
                e.get("merged_from"), e.get("merge_reasons"))
        if e.get("doi"):
            line += "  <!-- doi: %s -->" % e["doi"]
        lines.append(line)
    (out_dir / "bibliography.md").write_text("\n".join(lines) + "\n",
                                             encoding="utf-8")
    contract_mod.save_json(out_dir / "bibliography.json", {
        "style": report.get("style"),
        "style_display": report.get("style_display"),
        "entries": entries,
        "citation_map": report.get("citation_map"),
        "citation_issues": report.get("citation_issues"),
        "dedup_report": report.get("dedup_report"),
        "renumbering_proposal": report.get("renumbering_proposal"),
        "verification": report.get("verification"),
        "note": "权威结果见 result.json；本文件是便于继续编辑的文献表快照。",
    })
    return {
        "bibliography_md": str(out_dir / "bibliography.md"),
        "bibliography_json": str(out_dir / "bibliography.json"),
    }


def build_verification_file(report, out_dir):
    out_dir = Path(out_dir)
    lines = ["# 离线核验与去重决策", ""]
    lines.append("## 离线核验说明")
    lines.append(report.get("verification_notes") or "")
    lines.append("")
    lines.append("## 去重决策")
    lines.append(report.get("deduplication_decision") or "")
    lines.append("")
    ver = report.get("verification") or {}
    if ver:
        lines.append("## 结构化核验")
        lines.append("```json")
        lines.append(json.dumps(ver, ensure_ascii=False, indent=1))
        lines.append("```")
    path = out_dir / "verification_report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def write_brief(path, case_path, case, docs, result, task_text, reports,
                gaps):
    lines = ["# 案例运行简报（v2 自动填充）", ""]
    lines.append("## 输入")
    lines.append("- case.json：`%s`" % case_path)
    lines.append("- 解析文档数：%d" % len(docs))
    for d in docs:
        cov = d.get("coverage", {})
        lines.append("  - `%s`：%s 页，参考文献 %s"
                     % (Path(d.get("source", {}).get("path", "?")).name,
                        cov.get("pages"), cov.get("references")))
    lines.append("")
    lines.append("## 自动填充结果")
    for rep in reports:
        s = rep.get("summary") or {}
        lines.append("- 样式：%s；正文引用 %d 处；文献表 %d 条；"
                     "问题 %d（错误 %d / 警告 %d）"
                     % (rep.get("style_display"), s.get("in_text_citation_count"),
                        s.get("entry_count"), s.get("issue_count"),
                        s.get("error_count"), s.get("warning_count")))
        lines.append("  - 去重：%d → %d 条；重编号：%s；样式转换标记：%d"
                     % (s.get("dedup_input_count"), s.get("entry_count"),
                        bool(rep.get("renumbering_proposal")),
                        len((rep.get("conversion") or {}).get("replacements")
                            or {})))
    lines.append("")
    if gaps:
        lines.append("## 数据缺口")
        for g in gaps:
            lines.append("- %s" % g)
        lines.append("")
    pending = result.get("pending_fields") or []
    lines.append("## 待补答字段")
    if pending:
        lines.append("以下字段无法从材料自动推导（其余已确定性自动填充）：")
        for p in pending:
            lines.append("- `%s`" % p)
        lines.append("")
        lines.append("补答模板：`/app/work/answers.template.json`；补答后运行：")
        lines.append("```bash")
        lines.append("python3 scripts/contract.py apply --result "
                     "/app/output/result.json --patch /app/work/answers.json "
                     "--case %s" % (case_path or "/input/case.json"))
        lines.append("```")
    else:
        lines.append("无。所有契约字段均已自动填充；仍需人工复核的内容见 "
                     "`uncertainty` 与 `data_gaps`。")
    lines.append("")
    lines.append("## 自检")
    lines.append("```bash")
    lines.append("python3 scripts/contract.py validate --result "
                 "/app/output/result.json --case %s --work /app/work"
                 % (case_path or "/input/case.json"))
    lines.append("```")
    lines.append("")
    lines.append("## 说明")
    lines.append("- 本 Skill 不联网：DOI 真实性、数据库元数据与正文论断的语义匹配"
                 "未核验，已在 verification_notes/uncertainty 如实标注。")
    lines.append("- 条目字段解析为启发式；高价值引用请按 citation_map 与原文复核。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(
        description="案例入口 v2：case.json + 材料 → 完整引用管理结果")
    ap.add_argument("--input", default="/input", help="输入目录（默认 /input）")
    ap.add_argument("--output", default="/app/output",
                    help="输出目录（默认 /app/output）")
    ap.add_argument("--work", default="/app/work", help="工作目录（默认 /app/work）")
    ap.add_argument("--case", default=None, help="case.json 路径（默认自动查找）")
    ap.add_argument("--ocr", choices=["auto", "off"], default="auto")
    ap.add_argument("--max-pages", type=int, default=0)
    args = ap.parse_args()

    input_dir = Path(args.input).resolve()
    work_dir = Path(args.work).resolve()
    output_dir = Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    parses_dir = work_dir / "parses"
    parses_dir.mkdir(parents=True, exist_ok=True)

    case_path = Path(args.case) if args.case else contract_mod.find_case_file(
        input_dir)
    case = None
    case_warnings = []
    if case_path and case_path.exists():
        try:
            case = load_json(case_path)
        except Exception as exc:
            case_warnings.append("case.json 解析失败：%s" % exc)
    else:
        case_warnings.append("未找到 case.json；将使用默认引用管理字段集")

    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.exists() else ""
    if not task_text:
        for p in sorted(input_dir.glob("*.md")):
            task_text = read_text(p)
            task_path = p
            break

    gaps = []

    # ---- 1) 材料发现 ----
    files = discover_files(input_dir, case_path, task_path)
    ms_files, lib_files, ref_text_files = [], [], []
    for f in files:
        ext = f.suffix.lower()
        if ext in BIB_EXTS:
            lib_files.append(f)
        elif ext in DOC_EXTS:
            ms_files.append(f)
        elif ext in TEXT_EXTS:
            text = read_text(f)
            if _looks_like_reference_file(f.name, text):
                ref_text_files.append(f)
            else:
                ms_files.append(f)
    inline_ms, inline_entries = collect_inline_materials(case or {}, case_path)
    if inline_ms:
        gaps.append("case.json 含内联稿件文本，已作为稿件输入")
    if inline_entries:
        gaps.append("case.json 含内联文献记录 %d 条，已并入文献库" % len(inline_entries))

    # 主稿件：最长文本；其余记为补充分稿
    ms_text = None
    ms_source = None
    ms_name = None
    for p in ms_files:
        if p.suffix.lower() in DOC_EXTS:
            text, err = docx_text(p)
            if err:
                gaps.append("材料 %s：%s" % (p.name, err))
                continue
        else:
            text = read_text(p)
        if not text.strip():
            continue
        if ms_text is None or len(text) > len(ms_text):
            if ms_text is not None:
                gaps.append("发现多份稿件，取最长的一份；忽略 %s"
                            % (ms_source.name if ms_source else "其他"))
            ms_text, ms_source = text, p
            ms_name = p.name
    if inline_ms:
        inline_text = max(inline_ms, key=len)
        if ms_text is None or len(inline_text) > len(ms_text):
            if ms_text is not None:
                gaps.append("case.json 内联稿件长于文件稿件，取内联稿件")
            ms_text, ms_source, ms_name = inline_text, None, "inline-manuscript"

    # ---- 2) 文献库解析 ----
    library_entries = []
    library_sources = []
    for f in lib_files:
        text = read_text(f)
        ext = f.suffix.lower()
        try:
            if ext == ".bib":
                ents = analyzer.parse_bibtex(text, source_file=str(f))
            elif ext == ".ris":
                ents = analyzer.parse_ris(text, source_file=str(f))
            elif ext == ".enw":
                ents = analyzer.parse_enw(text, source_file=str(f))
            elif ext == ".csv":
                ents = analyzer.parse_csv(text, source_file=str(f))
            elif ext == ".xml":
                ents = analyzer.parse_endnote_xml(text, source_file=str(f))
            else:
                ents = analyzer.parse_nbib(text, source_file=str(f))
            library_entries += ents
            library_sources.append(str(f))
        except Exception as exc:
            gaps.append("文献库 %s 解析失败：%s" % (f.name, exc))
    for f in ref_text_files:
        text = read_text(f)
        try:
            if analyzer.looks_like_refworks(text):
                ents = analyzer.parse_refworks(text, source_file=str(f))
            else:
                ents = analyzer.parse_plain_reference_file(
                    text, source_file=str(f))
            library_entries += ents
            library_sources.append(str(f))
        except Exception as exc:
            gaps.append("文本文献表 %s 解析失败：%s" % (f.name, exc))
    library_entries += inline_entries

    # 稿件自带 References 段兜底（无 .bib/.ris 且无 PDF 文献表时）
    ms_ref_entries = _refs_from_text_section(ms_text) if ms_text else []

    # ---- 3) PDF 解析 ----
    pdfs = discover_pdfs(case, input_dir)
    pdf_docs = []
    for pdf in pdfs:
        try:
            doc, paths = pdf_structure.parse_one(
                str(pdf), str(parses_dir), ocr_mode=args.ocr,
                max_pages=args.max_pages or None)
            doc["_parse_json"] = paths["parse_json"]
            pdf_docs.append(doc)
        except Exception as exc:
            gaps.append("PDF 解析失败：%s（%s）" % (pdf.name, exc))

    # 稿件与 PDF 的相似度：相似 → 用 PDF 证据；不相似 → PDF 视为来源文档
    matched_doc = None
    source_docs = []
    if ms_text and pdf_docs:
        scored = sorted(
            ((_pdf_matches_manuscript(d, ms_text), d) for d in pdf_docs),
            key=lambda x: -x[0])
        if scored[0][0] >= 0.35:
            matched_doc = scored[0][1]
            source_docs = [d for _, d in scored[1:]]
        else:
            source_docs = list(pdf_docs)
            gaps.append("输入 PDF 与稿件文本相似度低，按来源文档处理，"
                        "未把其正文引用计入稿件")

    # ---- 4) 选择分析文档 ----
    analysis_docs = []
    if matched_doc is not None:
        analysis_docs = [matched_doc] + source_docs
    elif ms_text is not None:
        pseudo = build_pseudo_doc(ms_text, ms_source)
        pseudo["_pseudo"] = True
        if ms_ref_entries and not library_entries:
            pseudo["document"]["references"] = _entry_records_to_refs(
                ms_ref_entries)
            pseudo["coverage"]["references"] = len(ms_ref_entries)
        analysis_docs = [pseudo] + source_docs
        # 保存伪解析结果，便于 validate --work 回查 block 证据
        stem = "manuscript" if ms_source is None else Path(ms_source).stem
        pseudo_path = parses_dir / (stem + ".parse.json")
        contract_mod.save_json(pseudo_path, pseudo)
        pseudo["_parse_json"] = str(pseudo_path)
    elif pdf_docs:
        analysis_docs = list(pdf_docs)
    else:
        # 无稿件/PDF：若只有文献库，构造空稿件文档承载分析；否则记录空输入
        pseudo = build_pseudo_doc("", None,
                                  title="文献库导入" if library_entries else "空输入")
        pseudo["_pseudo"] = True
        if library_entries:
            pseudo["warnings"].append(
                "输入只有文献库，无稿件正文；正文引用字段为空")
            gaps.append("未找到稿件正文，仅有文献库（%d 条）；"
                        "in_text_citations 为空属预期" % len(library_entries))
        else:
            pseudo["warnings"].append("输入中没有可解析的稿件/文献库/PDF")
            gaps.append("输入中没有可解析的稿件/文献库/PDF")
        analysis_docs = [pseudo]

    # 文献库优先；否则用稿件 References 段；否则用 PDF 自带文献表
    extra_entries = library_entries or ms_ref_entries or None
    if not library_entries and ms_ref_entries:
        gaps.append("未提供独立文献库，使用稿件 References 段解析出 %d 条"
                    % len(ms_ref_entries))
    if (not library_entries and not ms_ref_entries and matched_doc is None
            and (pdf_docs or ms_text)):
        gaps.append("未提供独立文献库；文献表将从 PDF 自带文献表/内联材料中提取")

    # ---- 5) 分析 ----
    reports = []
    parse_paths = []
    for i, doc in enumerate(analysis_docs):
        is_primary = (i == 0)
        # 来源文档只解析结构，不做引用分析，避免污染稿件的引用字段
        if not is_primary and (ms_text is not None or matched_doc is not None):
            parse_paths.append(doc.get("_parse_json"))
            continue
        doc_extra = extra_entries
        if doc_extra is None and doc.get("document", {}).get("references"):
            doc_extra = None  # 让 analyze_doc 使用该 PDF 自带文献表
        manuscript_blocks = None
        try:
            report = analyzer.analyze_doc(
                doc, style_hint=None, extra_entries=doc_extra,
                manuscript_blocks=manuscript_blocks, case=case,
                task_text=task_text)
        except Exception as exc:
            gaps.append("文档 %s 引用分析失败：%s"
                        % (Path(doc.get("source", {}).get("path", "?")).name,
                           exc))
            continue
        report["_source"] = doc.get("source", {}).get("path")
        doc["citations"] = report
        if doc.get("_parse_json"):
            contract_mod.save_json(doc["_parse_json"], doc)
            parse_paths.append(doc["_parse_json"])
        reports.append(report)

    merged = merge_reports(reports)
    if merged is None:
        # 兜底：即使分析失败也产出契约字段（空列表）并如实标注
        pseudo = build_pseudo_doc(ms_text or "", ms_source)
        pseudo["_pseudo"] = True
        merged = analyzer.analyze_doc(pseudo, extra_entries=extra_entries,
                                      case=case, task_text=task_text)
        merged["_source"] = pseudo["source"]["path"]
        reports = [merged]
        gaps.append("引用分析进入兜底流程，结果可能不完整")

    # ---- 6) 产物 ----
    cite_files = {}
    cite_dir = work_dir / "citations"
    for rep in reports:
        stem = Path(rep.get("_source") or "report").stem
        contract_mod.save_json(cite_dir / (stem + ".citations.json"), rep)
    cite_files.update(build_bibliography_files(merged, output_dir))
    cite_files["citation_report"] = str(output_dir / "citation_report.md")
    (output_dir / "citation_report.md").write_text(
        analyzer.render_citation_report(merged), encoding="utf-8")
    cite_files["verification_report"] = build_verification_file(
        merged, output_dir)

    primary_doc = analysis_docs[0] if analysis_docs else None
    ms_desc = build_manuscript_files(
        merged, ms_text, ms_name, primary_doc, output_dir)
    if ms_desc:
        for rep in reports:
            rep["manuscript"] = ms_desc
        merged["manuscript"] = ms_desc
        cite_files["manuscript"] = ms_desc["path"]
        cite_files.update({k: v for k, v in (ms_desc.get("variants") or {}).items()
                           if k != "main"})
    else:
        gaps.append("未能生成可编辑稿件（无稿件文本且无 PDF 正文）")

    # 转换未解析标记的如实标注
    conv = merged.get("conversion") or {}
    stats = conv.get("stats") or {}
    if stats.get("skipped") and (conv.get("replacements") or {}):
        gaps.append("样式转换时有 %d 处引用标记无法完全解析，已保留原文"
                    % stats["skipped"])

    # ---- 7) result.json ----
    spec, cpath, _ = contract_mod.find_contract(case) if case else (None, None,
                                                                     None)
    if spec is None and task_text:
        spec, cpath, _ = contract_mod.find_contract_in_text(task_text)
        if spec is not None:
            if not isinstance(case, dict):
                case = {}
            case.setdefault("output_contract", spec)
            gaps.append("output_contract 未在 case.json 中找到，已从 task.md "
                        "提取；字段名以该契约为准")
    no_usable_material = (not ms_text and not library_entries and not pdf_docs)
    result_docs = ([] if no_usable_material else
                   [d for d in analysis_docs if d.get("citations")])
    result = contract_mod.build_result(case or {}, case_path, result_docs,
                                       spec, cpath, data_gaps=gaps)
    if case_warnings:
        result.setdefault("uncertainty", []).extend(
            [{"note": w} for w in case_warnings])
    log = result.get("change_log")
    if not isinstance(log, list):
        log = []
    log.append({"action": "citation_analysis_v2",
                "tool": "citation_analyzer",
                "style": merged.get("style"),
                "summary": merged.get("summary"),
                "at": json.dumps({"auto_filled": True})})
    result["change_log"] = log
    if not reports:
        result["status"] = "failed"
    if no_usable_material:
        result["status"] = "failed"
        result.setdefault("uncertainty", []).append({
            "note": "输入中没有可解析的稿件、文献库或 PDF；未产出可核验的引用管理结果。"})
    contract_mod.save_json(output_dir / "result.json", result)

    template_path = work_dir / "answers.template.json"
    if result.get("pending_fields"):
        template = contract_mod.build_answer_template(case or {}, result)
        contract_mod.save_json(template_path, template)

    brief_path = work_dir / "case_brief.md"
    write_brief(brief_path, case_path, case,
                [d for d in analysis_docs if d.get("citations")],
                result, task_text, reports, gaps)

    index = {
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "pdfs": [str(p) for p in pdfs],
        "manuscript_source": str(ms_source) if ms_source else None,
        "library_sources": library_sources,
        "parses": [p for p in parse_paths if p],
        "brief": str(brief_path),
        "result": str(output_dir / "result.json"),
        "citation_files": cite_files,
        "gaps": gaps,
        "style_hint": merged.get("style"),
        "style_display": merged.get("style_display"),
    }
    contract_mod.save_json(work_dir / "parse_index.json", index)

    summary = {
        "ok": bool(reports),
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": result.get("pending_fields"),
        "style": merged.get("style"),
        "style_display": merged.get("style_display"),
        "documents": len([d for d in analysis_docs if d.get("citations")]),
        "summary": merged.get("summary"),
        "result": str(output_dir / "result.json"),
        "brief": str(brief_path),
        "answers_template": (str(template_path)
                             if result.get("pending_fields") else None),
        "citation_files": cite_files,
        "gaps": gaps,
        "errors": [],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if reports else 1


if __name__ == "__main__":
    sys.exit(main())
