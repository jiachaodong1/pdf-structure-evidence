#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
材料摄取：把 case.json / task.md 与配套材料统一成可检索、可引用的块与文献库。

支持：
- PDF（PyMuPDF，复用 pdf_structure.py）：正文块、章节、图表题注、参考文献
- Markdown / 纯文本 / LaTeX / docx：标题、段落、列表、参考文献区
- BibTeX / RIS / JSON 文献库 / 纯文本文献表
- case.json 内嵌字段（摘要、大纲、文献表、贡献、结果等）

所有块都有稳定 block_id；PDF 块保留 page 与 bbox，文本块保留行号。
"""

import hashlib
import json
import os
import re
import zipfile
from pathlib import Path

import citation_analyzer
import pdf_structure

TEXT_EXTS = (".md", ".markdown", ".txt", ".tex", ".rst")
BIB_EXTS = (".bib", ".ris")
DOC_EXTS = (".docx",)
SKIP_PARTS = {"work", "output", "parses", "__pycache__", ".git", "node_modules"}

REF_HEADING_RE = re.compile(
    r"^\s*(?:\d+\.?\s*)?(references?|bibliography|works\s+cited|参考文献|引用文献)\s*$",
    re.I)
ABSTRACT_HEADING_RE = re.compile(
    r"^\s*(?:\d+\.?\s*)?(abstract|summary|摘要)\s*$", re.I)
OUTLINE_HINT_RE = re.compile(
    r"(outline|大纲|写作提纲|section\s*plan|structure\s*plan|提纲)", re.I)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path):
    p = Path(path)
    if p.suffix.lower() == ".docx":
        return read_docx(p)
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            with open(p, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, UnicodeError):
            continue
        except OSError:
            return ""
    return ""


def read_docx(path):
    """标准库读取 docx 正文段落（不保留样式）。"""
    try:
        with zipfile.ZipFile(str(path)) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception:
        return ""
    xml = re.sub(r"<w:p[ >]", "\n<w:p ", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&quot;", '"').replace("&apos;", "'")
    return "\n".join(line.strip() for line in text.splitlines())


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def norm_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


def cjk_ratio(text):
    if not text:
        return 0.0
    cjk = len(re.findall(r"[一-鿿]", text))
    return cjk / max(len(text), 1)


def find_case_file(input_dir):
    root = Path(input_dir)
    for name in ("case.json", "case.jsonc"):
        p = root / name
        if p.exists():
            return p
    candidates = [p for p in root.rglob("*.json")
                  if p.name.lower().startswith("case")
                  and not (set(p.parts) & SKIP_PARTS)]
    if candidates:
        return sorted(candidates, key=lambda x: (len(x.parts), str(x)))[0]
    return None


def find_task_file(input_dir, case_path=None):
    root = Path(input_dir)
    for name in ("task.md", "TASK.md", "task.txt"):
        p = root / name
        if p.exists():
            return p
    candidates = [p for p in root.rglob("*")
                  if p.name.lower() in ("task.md", "task.txt")
                  and not (set(p.parts) & SKIP_PARTS)]
    if candidates:
        return sorted(candidates, key=lambda x: len(x.parts))[0]
    return None


def discover_files(input_dir, case_path=None, task_path=None):
    root = Path(input_dir)
    skip = {str(Path(p).resolve()) for p in (case_path, task_path) if p}
    found = []
    for p in sorted(root.rglob("*")):
        if p.is_dir() or (set(p.parts) & SKIP_PARTS):
            continue
        if str(p.resolve()) in skip:
            continue
        if p.suffix.lower() not in TEXT_EXTS + BIB_EXTS + DOC_EXTS + (".pdf", ".json"):
            continue
        found.append(p)
    return found


# ---------------------------------------------------------------- 文本块

def split_sentences(text):
    """中英文句子切分；保护缩写、数字小数点与引用编号。"""
    t = norm_ws(text)
    if not t:
        return []
    protected = t
    for abbr in ("et al.", "e.g.", "i.e.", "Fig.", "Figs.", "Eq.", "Eqs.",
                 "Sec.", "Tab.", "vs.", "Dr.", "Prof.", "U.S.", "No.",
                 "Exec.", "Acc.", "approx.", "cf."):
        protected = protected.replace(abbr, abbr.replace(".", "․"))
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[一-鿿])|(?<=[。！？])\s*",
                     protected)
    out = []
    for p in parts:
        p = p.replace("․", ".").strip()
        if p:
            out.append(p)
    return out


def _heading_level(line):
    m = re.match(r"^(#{1,6})\s+(.*)$", line)
    if m:
        return len(m.group(1)), m.group(2).strip()
    m = re.match(r"^(\d+(?:\.\d+)*)\.?\s+([A-Z一-鿿][^\n]{1,90})$", line)
    if m and len(m.group(2).split()) <= 14:
        return m.group(1).count(".") + 1, line.strip()
    return None


def text_blocks_from_text(text, doc_id, kind="manuscript"):
    """把 Markdown/纯文本切成块：标题、段落、列表项。返回 (blocks, sections, refs)。"""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks, sections, refs = [], [], []
    section = ""
    buf = []
    buf_start = 0
    in_refs = False
    ref_lines = []

    def flush(end_line):
        nonlocal buf, buf_start
        body = "\n".join(buf).strip()
        if body:
            blocks.append({
                "id": "%s-b%d" % (doc_id, len(blocks) + 1),
                "doc_id": doc_id, "page": None, "section": section,
                "type": "list" if body.lstrip().startswith(("-", "*", "•")) else "paragraph",
                "text": norm_ws(body), "line_start": buf_start + 1, "line_end": end_line,
            })
        buf = []
        buf_start = end_line

    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        if not stripped:
            if buf:
                flush(i)
            i += 1
            continue
        h = _heading_level(stripped)
        if h and not in_refs:
            if buf:
                flush(i)
            level, title = h
            if REF_HEADING_RE.match(title):
                in_refs = True
                section = title
            else:
                section = title
                sections.append({"title": title, "level": level,
                                 "block_id": None, "page": None,
                                 "line": i + 1})
            i += 1
            continue
        if in_refs:
            ref_lines.append(stripped)
            i += 1
            continue
        is_bullet = bool(re.match(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+", line))
        if is_bullet and buf:
            flush(i)
        if not buf:
            buf_start = i
        buf.append(line)
        i += 1
    if buf:
        flush(len(lines))

    if in_refs and ref_lines:
        refs = split_reference_lines(ref_lines)
    for sec in sections:
        sec["block_id"] = None
    # 标题块也进入 blocks，便于证据引用
    for idx, sec in enumerate(sections):
        b = {
            "id": "%s-h%d" % (doc_id, idx + 1), "doc_id": doc_id, "page": None,
            "section": sec["title"], "type": "heading", "text": sec["title"],
            "line_start": sec.get("line"), "line_end": sec.get("line"),
        }
        blocks.append(b)
        sec["block_id"] = b["id"]
    blocks.sort(key=lambda b: (b.get("line_start") or 0, b["id"]))
    return blocks, sections, refs


def split_reference_lines(lines):
    """把参考文献区行合并成条目：优先 [n] / n. 开头，其次空行。"""
    entries, cur = [], []
    for line in lines:
        if re.match(r"^\s*\[\d{1,3}\]\s*", line) or re.match(r"^\s*\d{1,3}[\.\)]\s+", line):
            if cur:
                entries.append(" ".join(cur).strip())
            cur = [line]
        else:
            cur.append(line)
    if cur:
        entries.append(" ".join(cur).strip())
    return [e for e in entries if len(e) > 20]


def normalize_pdf_doc(doc, doc_id, source_path, outdir):
    """把 pdf_structure 输出整理成统一块结构。"""
    blocks, sections = [], []
    sec_list = doc.get("document", {}).get("sections") or []
    for s in sec_list:
        sections.append({"title": s.get("title") or "", "level": s.get("level", 1),
                         "page": s.get("page"), "block_id": s.get("block_id")})
    # 用 (page, order) 给块归属最近章节
    ordered_secs = sorted(
        [s for s in sec_list if s.get("page")],
        key=lambda s: (s.get("page") or 0, _block_order(doc, s.get("block_id"))))
    for p in doc.get("pages", []):
        for b in p.get("blocks", []):
            text = norm_ws(b.get("text"))
            if not text:
                continue
            section = ""
            for s in ordered_secs:
                if (s.get("page") or 0) > (p.get("page") or 0):
                    break
                if (s.get("page") or 0) == (p.get("page") or 0):
                    if _block_order(doc, s.get("block_id")) <= b.get("order", 0):
                        section = s.get("title") or section
                    else:
                        break
                else:
                    section = s.get("title") or section
            blocks.append({
                "id": b.get("id") or "p%d-b%d" % (p.get("page"), b.get("order", 0)),
                "doc_id": doc_id, "page": p.get("page"), "section": section,
                "type": b.get("type") or "paragraph", "text": text,
                "bbox": b.get("bbox"), "font_size": b.get("font_size"),
            })
    for b in blocks:
        b["id"] = "%s:%s" % (doc_id, b["id"]) if doc_id != "paper" else b["id"]
    for s in sections:
        if s.get("block_id"):
            s["block_id"] = "%s:%s" % (doc_id, s["block_id"]) if doc_id != "paper" else s["block_id"]

    meta = dict(doc.get("document", {}) or {})
    src_meta = (doc.get("source") or {}).get("metadata") or {}
    # 作者/年份/标题的元数据兜底（正文启发式失败时仍可回查）
    if not meta.get("authors") and src_meta.get("author"):
        meta["authors"] = [a.strip() for a in re.split(r"\s*;\s*", src_meta["author"])
                           if a.strip()]
    if not meta.get("title") and src_meta.get("title"):
        meta["title"] = src_meta["title"]
    if not meta.get("creationDate") and src_meta.get("creationDate"):
        meta["creationDate"] = src_meta["creationDate"]
    refs = []
    for r in meta.get("references") or []:
        refs.append({
            "text": r.get("text") or "",
            "page": r.get("page"),
            "block_id": ("%s:%s" % (doc_id, r.get("block_id"))
                         if doc_id != "paper" and r.get("block_id") else r.get("block_id")),
            "printed_number": r.get("printed_number"),
        })
    abstract = meta.get("abstract") or ""
    abstract_block = meta.get("abstract_block")
    if abstract_block and doc_id != "paper":
        abstract_block = "%s:%s" % (doc_id, abstract_block)
    # PDF 的 abstract 字段在部分版式（如双栏会议模板）会截断/乱序；
    # 只要能按 Abstract 标题重建出完整段落，就优先使用块级重建结果。
    rebuilt, rebuilt_block = _abstract_from_blocks(blocks)
    if rebuilt and (not abstract or len(rebuilt) >= max(80, len(abstract))):
        abstract, abstract_block = rebuilt, rebuilt_block
    elif not abstract or len(abstract) < 60:
        abstract, abstract_block = rebuilt, (rebuilt_block or abstract_block)
    return {
        "doc_id": doc_id, "kind": "paper", "path": str(source_path),
        "format": "pdf", "blocks": blocks, "sections": sections,
        "references": refs, "figures": doc.get("figures") or [],
        "tables": doc.get("tables") or [], "meta": meta,
        "title": meta.get("title") or "", "abstract": abstract,
        "abstract_block": abstract_block,
        "keywords": [k for k in (meta.get("keywords") or []) if len(str(k)) > 1],
        "authors": _authors_from_meta(meta),
        "coverage": doc.get("coverage") or {}, "warnings": doc.get("warnings") or [],
    }


def _block_order(doc, block_id):
    if not block_id:
        return -1
    for p in doc.get("pages", []):
        for b in p.get("blocks", []):
            if b.get("id") == block_id:
                return b.get("order", 0)
    return -1


ABSTRACT_STOP_RE = re.compile(
    r"^\s*(ccs\s+concepts|keywords?|acm\s+reference\s+format|"
    r"\d+\.?\s+introduction|introduction|关键词|引言)\s*[:：]?\s*$", re.I)


def _abstract_from_blocks(blocks):
    """在摘要标题之后、下一个一级章节之前拼接正文。

    双栏会议模板常把摘要尾段排到右栏顶部，块顺序不等于阅读顺序；
    对 PDF 块按“栏（x0 分桶）→ y”重排，文本块保持原顺序。
    """
    out, start = [], None
    for b in blocks:
        sec = (b.get("section") or "").strip()
        if start is None:
            if ABSTRACT_HEADING_RE.match(sec) or ABSTRACT_HEADING_RE.match(b.get("text") or ""):
                start = b
                if b.get("type") != "heading" and not ABSTRACT_HEADING_RE.match(b.get("text") or ""):
                    out.append(b)
            continue
        if b.get("type") == "heading" and b.get("section") == b.get("text"):
            break
        txt = (b.get("text") or "").strip()
        if ABSTRACT_STOP_RE.match(txt):
            break
        if any(k in sec.lower() for k in ("introduction", "keywords", "引言", "关键词")):
            break
        out.append(b)
        if sum(len(x.get("text") or "") for x in out) > 5000:
            break
    if not out:
        return "", None
    if any(b.get("bbox") for b in out):
        def key(b):
            bb = b.get("bbox") or [0, 0, 0, 0]
            return (round(float(bb[0]) / 60.0), round(float(bb[1]) / 4.0))
        out = sorted(out, key=key)
    text = norm_ws(" ".join((b.get("text") or "") for b in out))
    if not text:
        return "", None
    return text, (start["id"] if start else None)


def _authors_from_meta(meta):
    raw = meta.get("authors") or []
    if isinstance(raw, str):
        raw = re.split(r"\s*(?:;|,| and )\s*", raw)
    out = []
    for a in raw:
        if isinstance(a, dict):
            name = a.get("name") or a.get("text") or ""
            if name:
                out.append(name)
        elif isinstance(a, str) and a.strip():
            out.append(a.strip())
    return out


# ---------------------------------------------------------------- 文献库

def _entry_from_dict(d, source="json"):
    authors = d.get("authors") or d.get("author") or []
    if isinstance(authors, str):
        authors = [x.strip() for x in re.split(r"\s+and\s+|;\s*", authors) if x.strip()]
    year = d.get("year") or d.get("date") or d.get("published")
    if year:
        m = re.search(r"(19|20)\d{2}", str(year))
        year = m.group(0) if m else str(year)
    return {
        "bibkey": d.get("bibkey") or d.get("key") or d.get("id"),
        "source": source,
        "authors": [str(a) for a in authors] if isinstance(authors, list) else [],
        "year": year, "title": d.get("title") or d.get("name") or "",
        "journal": d.get("journal") or d.get("venue") or d.get("booktitle")
                   or d.get("container_title") or d.get("publisher") or "",
        "volume": d.get("volume"), "issue": d.get("issue") or d.get("number"),
        "pages": d.get("pages"), "doi": d.get("doi") or d.get("DOI"),
        "type": d.get("type") or "journal",
        "raw": d.get("raw") or json.dumps(d, ensure_ascii=False)[:800],
    }


def parse_library_file(path, doc_id):
    """解析 .bib/.ris/JSON/文本文献表，返回 (entries, blocks, warnings)。"""
    p = Path(path)
    suffix = p.suffix.lower()
    text = read_text(p)
    warnings = []
    entries, blocks = [], []
    if suffix == ".bib" or re.search(r"^\s*@\w+\s*\{", text, re.M):
        entries = citation_analyzer.parse_bibtex(text)
    elif suffix == ".ris":
        entries = citation_analyzer.parse_ris(text)
    elif suffix == ".json":
        try:
            data = json.loads(text)
        except Exception:
            data = None
        items = data
        if isinstance(data, dict):
            for key in ("references", "bibliography", "literature", "items",
                        "entries", "works"):
                if isinstance(data.get(key), list):
                    items = data[key]
                    break
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    entries.append(_entry_from_dict(item, source="json"))
                elif isinstance(item, str):
                    entries.append(citation_analyzer.parse_reference_entry(
                        item, source="json"))
        else:
            warnings.append("JSON 文献库未找到列表字段：%s" % p.name)
    else:
        raw_entries = split_reference_lines([l.strip() for l in text.splitlines() if l.strip()])
        for raw in raw_entries:
            entries.append(citation_analyzer.parse_reference_entry(raw, source="text"))

    for i, e in enumerate(entries):
        e["source_file"] = str(p)
        e["source_doc"] = doc_id
        e["ref_quote"] = norm_ws(e.get("raw") or text[:400])
        e["ref_page"] = e.get("page")
        e["ref_block_id"] = "%s-r%d" % (doc_id, i + 1)
        e["index"] = i + 1
        blocks.append({
            "id": e["ref_block_id"], "doc_id": doc_id, "page": e.get("page"),
            "section": "References", "type": "reference",
            "text": e["ref_quote"],
        })
    return entries, blocks, warnings


# ---------------------------------------------------------------- case 内嵌字段

CASE_TEXT_KEYS = {
    "abstract": ("abstract", "summary", "摘要"),
    "title": ("title", "paper_title", "论文标题"),
    "authors": ("authors", "author", "作者"),
    "year": ("year", "年份"),
    "venue": ("venue", "journal", "conference", "期刊", "会议"),
    "doi": ("doi", "DOI"),
    "keywords": ("keywords", "关键词"),
    "outline": ("outline", "section_outline", "大纲", "提纲", "structure"),
    "references": ("references", "bibliography", "literature", "文献库", "参考文献"),
    "contributions": ("contributions", "contribution", "贡献"),
    "research_gap": ("research_gap", "gap", "研究空白", "研究缺口"),
    "key_results": ("key_results", "results", "main_results", "关键结果"),
    "language": ("language", "语言"),
    "citation_style": ("citation_style", "style", "引用格式"),
    "audience": ("audience", "target_audience", "受众"),
    "venue_style": ("target_venue", "target_journal", "目标期刊"),
    "notes": ("notes", "materials", "facts", "fact_sheet", "事实底稿"),
}
PROTECTED_KEYS = {"output_contract", "outputContract", "output_schema",
                  "outputSchema", "required_outputs", "outputs", "deliverables",
                  "case_id", "caseId", "input_files", "inputFiles", "task"}


def collect_embedded(case):
    """收集 case.json 中可直接使用的材料字段（避免把契约当事实）。"""
    out = {}
    if not isinstance(case, dict):
        return out

    def walk(obj, depth=0):
        if depth > 4:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in PROTECTED_KEYS:
                    continue
                kl = str(k).lower()
                for name, keys in CASE_TEXT_KEYS.items():
                    if name in out:
                        continue
                    if any(kl == x.lower() or kl.replace("_", "") == x.lower().replace("_", "")
                           for x in keys):
                        if isinstance(v, (str, list, dict)) and v:
                            out[name] = v
                walk(v, depth + 1)
        elif isinstance(obj, list):
            for v in obj[:30]:
                walk(v, depth + 1)
    walk(case)
    return out


REF_START_RE = re.compile(
    r"^\s*(?:\[\d{1,3}\]|\d{1,3}[.)])\s+|"
    r"^\s*[A-Z][A-Za-z'’\-]+,\s*[A-Z]|"
    r"^\s*[A-Z][A-Za-z'’\-]+(?:\s+[A-Z][A-Za-z'’\-]+){1,3}\s+and\s+[A-Z]|"
    r"^\s*[A-Z][A-Za-z'’\- ]{2,40}\.\s*(?:19|20)\d{2}")


def references_from_pdftotext(path):
    """PDF 结构化解析没拿到参考文献区时的兜底：从 -layout 文本重建条目。"""
    import shutil
    import subprocess
    exe = shutil.which("pdftotext")
    if not exe:
        return []
    try:
        proc = subprocess.run([exe, "-layout", str(path), "-"],
                              capture_output=True, timeout=180)
        text = proc.stdout.decode("utf-8", "replace")
    except Exception:
        return []
    lines = text.replace("\r", "").split("\n")
    start = None
    for i, line in enumerate(lines):
        if re.match(r"^\s*references\s*$", line, re.I):
            start = i + 1
    if start is None:
        return []
    entries, cur = [], []
    stop_re = re.compile(r"^\s*(appendix|appendices|supplementary|"
                         r"a\s+additional|acknowledg|about the authors)\b", re.I)
    for line in lines[start:]:
        s = line.strip()
        if not s:
            if cur:
                entries.append(" ".join(cur))
                cur = []
            continue
        if stop_re.match(s):
            break
        if re.match(r"^\d{1,3}$", s):  # 页码
            continue
        is_start = bool(REF_START_RE.match(line)) and (
            not cur or cur[-1].rstrip().endswith((".", "”", ")", "。")))
        if is_start and cur:
            entries.append(" ".join(cur))
            cur = [s]
        else:
            cur.append(s)
    if cur:
        entries.append(" ".join(cur))
    out = []
    for e in entries:
        e = norm_ws(e)
        if len(e) < 40:
            continue
        if re.match(r"^(references|appendix|supplementary)", e, re.I):
            continue
        out.append(e)
    return out


def fallback_pdf_doc(path, doc_id):
    """PyMuPDF 不可用时的兜底：pdftotext -layout 转文本，再做块切分。"""
    import shutil
    import subprocess
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    try:
        proc = subprocess.run([exe, "-layout", str(path), "-"],
                              capture_output=True, timeout=120)
        text = proc.stdout.decode("utf-8", "replace")
    except Exception:
        return None
    if len(text.strip()) < 200:
        return None
    blocks, sections, refs = text_blocks_from_text(text, doc_id, kind="paper")
    title = ""
    for b in blocks:
        if b.get("type") == "heading" and b.get("text"):
            title = b["text"]
            break
    abstract, abstract_block = _abstract_from_blocks(blocks)
    ref_items = [{"text": r, "page": None, "block_id": None} for r in refs]
    return {
        "doc_id": doc_id, "kind": "paper", "path": str(path), "format": "pdf",
        "blocks": blocks, "sections": sections, "references": ref_items,
        "figures": [], "tables": [], "meta": {}, "title": title,
        "abstract": abstract, "abstract_block": abstract_block, "keywords": [],
        "authors": [], "coverage": {"pages": None, "source": "pdftotext"},
        "warnings": ["pdftotext 兜底：无版式/表格/图表结构"],
    }


def ingest(input_dir, outdir, ocr_mode="off", max_pages=None):
    """主入口：返回 (pack, material_index, warnings)。"""
    input_dir = Path(input_dir)
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    case_path = find_case_file(input_dir)
    task_path = find_task_file(input_dir)
    case = load_json(case_path) if case_path else {}
    task_text = read_text(task_path) if task_path else ""
    if not task_text:
        task_text = str(case.get("task") or case.get("task_statement") or "")

    files = discover_files(input_dir, case_path, task_path)
    embedded = collect_embedded(case)
    warnings = []
    materials = []
    docs = {}
    all_blocks = []
    bibliography = []
    outline = None
    pdf_count = 0

    # 先分类文件
    classified = []
    for p in files:
        low = p.name.lower()
        suffix = p.suffix.lower()
        content = ""
        if suffix in TEXT_EXTS + (".json",):
            content = read_text(p)[:4000]
        if suffix == ".pdf":
            kind = "paper"
        elif suffix in BIB_EXTS or re.search(r"^\s*@\w+\s*\{", content, re.M):
            kind = "bibliography"
        elif "outline" in low or "大纲" in low or "提纲" in low or OUTLINE_HINT_RE.search(content[:500]):
            kind = "outline"
        elif "ref" in low or "bib" in low or "literature" in low or "参考文献" in low or \
                REF_HEADING_RE.search(content[:2000]):
            kind = "bibliography"
        elif "abstract" in low or "摘要" in low:
            kind = "abstract"
        elif "notes" in low or "fact" in low or "底稿" in low:
            kind = "notes"
        elif suffix == ".json":
            kind = "notes"
        else:
            kind = "manuscript"
        classified.append((p, kind))

    # 优先把最像论文正文的 PDF 标为 paper，其余 PDF 用 doc_id 区分
    for p, kind in classified:
        doc_id = "paper" if (kind == "paper" and pdf_count == 0) else "%s%d" % (kind, len(docs) + 1)
        if kind == "paper" and pdf_count == 0:
            pdf_count += 1
        materials.append({
            "id": doc_id, "path": str(p), "kind": kind,
            "format": p.suffix.lower().lstrip("."), "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        })
        if p.suffix.lower() == ".pdf":
            try:
                doc, paths = pdf_structure.parse_one(
                    str(p), str(outdir / "parses"), ocr_mode=ocr_mode,
                    max_pages=max_pages)
                nd = normalize_pdf_doc(doc, doc_id, p, outdir)
                nd["parse_json"] = paths["parse_json"]
                nd["parse_md"] = paths["parse_md"]
                if not nd.get("references"):
                    raw_refs = references_from_pdftotext(p)
                    if raw_refs:
                        nd["references"] = []
                        for i, raw in enumerate(raw_refs):
                            bid = "%s-ref%d" % (doc_id, i + 1)
                            nd["references"].append({
                                "text": raw, "page": None, "block_id": bid,
                                "printed_number": None})
                            nd["blocks"].append({
                                "id": bid, "doc_id": doc_id, "page": None,
                                "section": "References", "type": "reference",
                                "text": raw})
                        warnings.append(
                            "PDF 参考文献区由 pdftotext 兜底重建（%d 条）："
                            "作者/标题切分需人工核对" % len(raw_refs))
                docs[doc_id] = nd
                all_blocks.extend(nd["blocks"])
                for r in nd["references"]:
                    e = citation_analyzer.parse_reference_entry(
                        r.get("text") or "", page=r.get("page"),
                        block_id=r.get("block_id"), source="pdf",
                        printed_number=r.get("printed_number"))
                    e["source_file"] = str(p)
                    e["source_doc"] = doc_id
                    e["ref_quote"] = norm_ws(r.get("text") or "")
                    e["ref_page"] = r.get("page")
                    e["ref_block_id"] = r.get("block_id")
                    bibliography.append(e)
                warnings.extend(nd.get("warnings") or [])
            except Exception as exc:  # noqa: BLE001
                warnings.append("PyMuPDF 解析失败：%s（%s），尝试 pdftotext 兜底"
                                % (p.name, exc))
                nd = fallback_pdf_doc(p, doc_id)
                if nd:
                    docs[doc_id] = nd
                    all_blocks.extend(nd["blocks"])
                    for i, r in enumerate(nd.get("references") or []):
                        e = citation_analyzer.parse_reference_entry(
                            r.get("text") or "", source="pdf")
                        e["source_file"] = str(p)
                        e["source_doc"] = doc_id
                        e["ref_quote"] = norm_ws(r.get("text") or "")
                        e["ref_page"] = None
                        e["ref_block_id"] = "%s-r%d" % (doc_id, i + 1)
                        bibliography.append(e)
                    warnings.append("PDF 使用 pdftotext 纯文本兜底：版式/表格/图表结构不可用")
                else:
                    docs[doc_id] = {"doc_id": doc_id, "kind": "paper", "path": str(p),
                                    "format": "pdf", "blocks": [], "sections": [],
                                    "references": [], "figures": [], "tables": [],
                                    "meta": {}, "title": "", "abstract": "",
                                    "abstract_block": None, "keywords": [],
                                    "authors": [], "coverage": {},
                                    "warnings": [str(exc)]}
            continue

        if kind == "bibliography":
            entries, blocks, lib_warn = parse_library_file(p, doc_id)
            bibliography.extend(entries)
            all_blocks.extend(blocks)
            docs[doc_id] = {
                "doc_id": doc_id, "kind": "bibliography", "path": str(p),
                "format": p.suffix.lower().lstrip("."), "blocks": blocks,
                "sections": [], "references": [], "entries": entries,
            }
            warnings.extend(lib_warn)
            continue

        text = read_text(p)
        blocks, sections, refs = text_blocks_from_text(text, doc_id, kind=kind)
        docs[doc_id] = {
            "doc_id": doc_id, "kind": kind, "path": str(p),
            "format": p.suffix.lower().lstrip("."), "blocks": blocks,
            "sections": sections, "references": refs, "text": text,
        }
        all_blocks.extend(blocks)
        if refs:
            for i, raw in enumerate(refs):
                e = citation_analyzer.parse_reference_entry(raw, source="text")
                e["source_file"] = str(p)
                e["source_doc"] = doc_id
                e["ref_quote"] = norm_ws(raw)
                e["ref_page"] = None
                e["ref_block_id"] = "%s-r%d" % (doc_id, i + 1)
                bibliography.append(e)
        if kind == "outline":
            outline = parse_outline(blocks, sections, embedded.get("outline"))

    # case.json 内嵌文献
    emb_refs = embedded.get("references")
    if emb_refs:
        items = emb_refs
        if isinstance(items, dict):
            for key in ("references", "bibliography", "items", "entries"):
                if isinstance(items.get(key), list):
                    items = items[key]
                    break
        if isinstance(items, list):
            for i, item in enumerate(items):
                if isinstance(item, dict):
                    e = _entry_from_dict(item, source="case")
                else:
                    e = citation_analyzer.parse_reference_entry(str(item), source="case")
                e["source_file"] = str(case_path) if case_path else "case.json"
                e["source_doc"] = "case"
                e["ref_quote"] = norm_ws(e.get("raw") or str(item))
                e["ref_block_id"] = "case-r%d" % (i + 1)
                bibliography.append(e)
                all_blocks.append({
                    "id": e["ref_block_id"], "doc_id": "case", "page": None,
                    "section": "References", "type": "reference",
                    "text": e["ref_quote"],
                })
    if not outline and embedded.get("outline"):
        outline = parse_outline([], [], embedded.get("outline"))

    # 去重 + 唯一 key + 索引
    bibliography, dedup_report = citation_analyzer.dedup_entries(bibliography)
    used = set()
    for i, e in enumerate(bibliography):
        key = e.get("bibkey") or _auto_key(e, i + 1)
        key = re.sub(r"[^A-Za-z0-9_.:-]+", "-", str(key)).strip("-") or "ref%d" % (i + 1)
        if key in used:
            j = 2
            while "%s-%d" % (key, j) in used:
                j += 1
            key = "%s-%d" % (key, j)
        used.add(key)
        e["bibkey"] = key
        e["index"] = i + 1
        e["ref_page"] = e.get("page")
        e["ref_block_id"] = e.get("block_id") or e.get("ref_block_id")
        e["ref_quote"] = e.get("raw") or e.get("ref_quote") or ""
        if not e.get("source_file"):
            e["source_file"] = "unknown"

    # 论文画像
    paper = build_paper_profile(case, task_text, docs, bibliography, embedded, warnings)
    language = detect_language(case, task_text, paper, embedded)
    style = detect_style(case, task_text, embedded, bibliography)
    if not bibliography:
        warnings.append("未发现文献库条目：相关工作无法落到真实文献，需在 uncertainty 说明")
    materials.append({
        "id": "case", "path": str(case_path) if case_path else "",
        "kind": "case", "format": "json", "bytes": case_path.stat().st_size if case_path else 0,
        "sha256": sha256_file(case_path) if case_path else "",
    })
    materials.append({
        "id": "task", "path": str(task_path) if task_path else "",
        "kind": "task", "format": "md", "bytes": task_path.stat().st_size if task_path else 0,
        "sha256": sha256_file(task_path) if task_path else "",
    })

    # 去重 block id
    seen = set()
    for b in all_blocks:
        base = b["id"]
        if base in seen:
            prefix = b.get("doc_id") or "b"
            cand = "%s:%s" % (prefix, base)
            n = 2
            while cand in seen:
                cand = "%s:%s-%d" % (prefix, base, n)
                n += 1
            b["id"] = cand
        seen.add(b["id"])

    pack = {
        "schema_version": "1.0",
        "case_id": case.get("case_id") or case.get("caseId") or (case_path.stem if case_path else "unknown"),
        "case": case,
        "task": {"text": task_text, "path": str(task_path) if task_path else ""},
        "language": language,
        "style": style,
        "paper": paper,
        "embedded": embedded,
        "materials": materials,
        "docs": {k: {kk: vv for kk, vv in v.items() if kk != "text"} for k, v in docs.items()},
        "blocks": all_blocks,
        "bibliography": bibliography,
        "dedup_report": dedup_report,
        "outline": outline,
        "warnings": warnings,
    }
    return pack


def _auto_key(entry, n):
    authors = entry.get("authors") or []
    surname = ""
    if authors:
        a = authors[0]
        surname = re.sub(r"[^A-Za-z一-鿿]+", "", str(a).split()[-1] if str(a).split() else "")
    year = entry.get("year") or ""
    if surname:
        return "%s%s" % (surname.lower(), year)
    return "ref%d" % n


def parse_outline(blocks, sections, embedded=None):
    """解析大纲：支持 Markdown 列表、标题、JSON 列表/字典。"""
    items = []
    if isinstance(embedded, list):
        for i, x in enumerate(embedded):
            if isinstance(x, str):
                items.append({"section": x, "level": 1, "points": [], "source": "case"})
            elif isinstance(x, dict):
                items.append({
                    "section": x.get("section") or x.get("title") or x.get("name") or "",
                    "level": x.get("level", 1),
                    "points": x.get("points") or x.get("bullets") or [],
                    "description": x.get("description") or "",
                    "source": "case",
                })
    elif isinstance(embedded, dict):
        for k, v in embedded.items():
            items.append({"section": str(k), "level": 1,
                          "points": v if isinstance(v, list) else [str(v)],
                          "source": "case"})
    elif isinstance(embedded, str):
        for line in embedded.splitlines():
            line = line.strip()
            if not line:
                continue
            m = re.match(r"^([#*\-•]*)\s*(.+)$", line)
            if m:
                items.append({"section": m.group(2), "level": 1, "points": [],
                              "source": "case"})
    if not items:
        for sec in sections or []:
            items.append({"section": sec.get("title"), "level": sec.get("level", 1),
                          "points": [], "block_id": sec.get("block_id"),
                          "source": "document"})
        for b in blocks or []:
            if b.get("type") == "list":
                items.append({"section": b.get("section") or "", "level": 2,
                              "points": [b.get("text")], "block_id": b.get("id"),
                              "source": "document"})
    # 合并列表项到大纲节
    return {"items": items, "count": len(items)}


def build_paper_profile(case, task_text, docs, bibliography, embedded, warnings):
    paper_doc = docs.get("paper") or {}
    meta = paper_doc.get("meta") or {}
    title = (_first_str(embedded.get("title")) or case.get("title")
             or paper_doc.get("title") or meta.get("title") or "")
    if not title:
        # 从第一页最大字号块推断
        cand = [b for b in paper_doc.get("blocks", []) if b.get("type") == "heading"]
        if cand:
            title = cand[0].get("text") or ""
    authors = embedded.get("authors") or paper_doc.get("authors") or []
    if isinstance(authors, str):
        authors = [x.strip() for x in re.split(r"\s*;\s*|\s+and\s+", authors) if x.strip()]
    year = _first_year(embedded.get("year")) or _first_year(case.get("year"))
    if not year:
        year = _year_from_text(task_text) or _year_from_meta(meta)
    venue = _first_str(embedded.get("venue")) or _first_str(case.get("venue")) or ""
    doi = _first_str(embedded.get("doi")) or _first_str(case.get("doi"))
    if not doi:
        for b in paper_doc.get("blocks", [])[:80]:
            m = re.search(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", b.get("text") or "")
            if m:
                doi = m.group(1).rstrip(".,;)")
                break
    abstract = _first_str(embedded.get("abstract")) or paper_doc.get("abstract") or ""
    if not abstract:
        for d in docs.values():
            if d.get("kind") == "abstract":
                parts = []
                for b in d.get("blocks", []):
                    if b.get("type") == "heading" or not b.get("text"):
                        continue
                    if re.match(r"^\s*(source|note|说明|注)[:：]", b["text"], re.I):
                        continue
                    parts.append(b["text"])
                abstract = norm_ws(" ".join(parts))
                break
    keywords = embedded.get("keywords") or paper_doc.get("keywords") or []
    if isinstance(keywords, str):
        keywords = [x.strip() for x in re.split(r"[,;，；]", keywords) if x.strip()]
    if not title:
        warnings.append("未识别论文标题：需 Agent 从材料中确认")
    if not authors:
        warnings.append("未识别作者：作者字段需人工确认或留空，不臆测")
    if not abstract:
        warnings.append("未识别摘要：研究背景需从正文材料提取")
    title_block, title_quote = None, title
    best = 0
    for b in (paper_doc.get("blocks") or [])[:60]:
        t = (b.get("text") or "").strip()
        if not t:
            continue
        if t in title or title in t:
            if len(t) > best:
                best, title_block, title_quote = len(t), b.get("id"), t
    if not title_block and paper_doc.get("blocks"):
        title_block = paper_doc["blocks"][0].get("id")
        title_quote = paper_doc["blocks"][0].get("text") or title
    return {
        "title": title, "authors": authors, "year": year, "venue": venue,
        "doi": doi, "abstract": abstract, "keywords": keywords,
        "source_doc": "paper" if paper_doc else ("case" if embedded else ""),
        "title_block": title_block, "title_quote": title_quote,
        "abstract_block": paper_doc.get("abstract_block"),
        "reference_count": len(bibliography),
    }


def _first_str(v):
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, list) and v:
        return _first_str(v[0])
    if isinstance(v, dict):
        for k in ("value", "text", "name", "title"):
            if isinstance(v.get(k), str):
                return v[k].strip()
    return ""


def _first_year(v):
    if isinstance(v, int) and 1900 <= v <= 2100:
        return v
    if isinstance(v, str):
        m = re.search(r"(19|20)\d{2}", v)
        return int(m.group(0)) if m else None
    return None


def _year_from_text(text):
    years = [int(y) for y in re.findall(r"\b(20[0-2]\d)\b", text or "")]
    return max(years) if years else None


def _year_from_meta(meta):
    for key in ("creationDate", "modDate"):
        m = re.search(r"(19|20)\d{2}", str(meta.get(key) or ""))
        if m:
            return int(m.group(0))
    return None


def detect_language(case, task_text, paper, embedded):
    lang = _first_str(embedded.get("language")) or _first_str(case.get("language"))
    if lang:
        low = lang.lower()
        if "zh" in low or "中文" in low or "chinese" in low:
            return "zh"
        if "en" in low or "英文" in low or "english" in low:
            return "en"
    sample = " ".join([task_text or "", paper.get("abstract") or "",
                       paper.get("title") or ""])
    return "zh" if cjk_ratio(sample) > 0.15 else "en"


def detect_style(case, task_text, embedded, bibliography):
    hint = (_first_str(embedded.get("citation_style"))
            or _first_str(case.get("citation_style"))
            or _first_str(case.get("citation_style_name")))
    style, reasons = citation_analyzer.detect_style(case, task_text or "")
    if hint:
        s = citation_analyzer.styles_mod.normalize_style(hint) if hasattr(
            citation_analyzer, "styles_mod") else None
        if s:
            return s
    return style or "ieee"
