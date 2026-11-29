#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
非 PDF 材料的最小结构化解析器（v2 新增）。

目标：当输入材料不是 PDF（.txt/.md/.markdown/.tex/.docx）时，仍然生成与
pdf_structure 对齐的最小伪文档（pages / blocks / sections / references），
让 segments.py、glossary.py、verify.py、contract.py 可以继续工作。

设计原则：
- 只用标准库，不依赖 python-docx / pandoc / LaTeX 工具链；
- 页码是按段落顺序生成的“伪页”（每页约 PAGE_CHARS 字符），在 warnings 中如实声明，
  不冒充原论文页码；
- 不猜内容：文本里没有的东西（表格对象、图片、公式编号）不伪造；
- PDF 缺少 PyMuPDF 时，可用 pdftotext / mutool / pypdf 做纯文本兜底，
  页码以分页符为准，解析方法写入 source.material_type 与 warnings。

对外接口：
  parse_text(path, outdir) -> (doc, paths)
  parse_pdf_fallback(path, outdir) -> (doc, paths)
"""

import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SCHEMA_VERSION = "1.0"
TOOL_VERSION = "2.0.0"

TEXT_EXTS = {".txt", ".md", ".markdown", ".tex", ".docx", ".rst"}
PAGE_CHARS = 3200          # 每个伪页的目标字符数
MAX_BLOCK_CHARS = 1800     # 单个翻译单元的最大字符数（超长按句子切）
PAGE_W, PAGE_H = 612.0, 792.0

# 常见章节名（用于纯文本材料识别标题）
HEADING_NAME_RE = re.compile(
    r"^(?:(?:\d+(?:\.\d+)*)[\.\)]?\s+)?(?:abstract|summary|introduction|background|"
    r"related\s+work|materials?\s+and\s+methods?|methods?|methodology|results?|"
    r"discussion|conclusions?|references?|bibliography|acknowledg(?:e)?ments?|"
    r"appendix|keywords?|摘\s*要|引\s*言|绪\s*论|相关工作|材料与方法|方\s*法|"
    r"结\s*果|讨\s*论|结\s*论|参考文献|致\s*谢|关键词)\s*[:：]?$",
    re.IGNORECASE,
)
NUMBERED_HEADING_RE = re.compile(r"^\d+(?:\.\d+)*[\.\)]?\s+[A-Z][^.!?。！？]{2,80}$")
ALLCAPS_HEADING_RE = re.compile(r"^[A-Z][A-Z0-9 \-:&/]{2,60}$")

REF_HEADING_RE = re.compile(
    r"^(?:references?|bibliography|参\s*考\s*文\s*献)\s*$", re.IGNORECASE)
ABS_HEADING_RE = re.compile(r"^(?:abstract|summary|摘\s*要)\s*[:：]?$", re.IGNORECASE)
ACK_HEADING_RE = re.compile(
    r"^(?:acknowledg(?:e)?ments?|appendix|supplement(?:al|ary)?|致\s*谢|附\s*录)",
    re.IGNORECASE)
KW_RE = re.compile(r"^(?:keywords?|关\s*键\s*词)\s*[:：]\s*(.+)$", re.IGNORECASE)
SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？；;])\s+")
REF_ITEM_RE = re.compile(r"(?=\[\d{1,3}\]\s)")
CN_NUM_REF_RE = re.compile(r"(?=^\s*\d{1,3}\.\s+[A-Z])")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_ws(text):
    """折叠空白（保留标点与公式符号）。"""
    return re.sub(r"\s+", " ", text or "").strip()


def read_text_file(path):
    """多编码读取文本；无法解码时用替换字符，绝不抛错。"""
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def _split_long(text, limit=MAX_BLOCK_CHARS):
    """超长段落按句子边界切分，避免单个翻译单元过大。"""
    text = norm_ws(text)
    if len(text) <= limit:
        return [text] if text else []
    chunks = []
    cur = ""
    for sent in SENT_SPLIT_RE.split(text):
        sent = sent.strip()
        if not sent:
            continue
        if cur and len(cur) + len(sent) + 1 > limit:
            chunks.append(cur)
            cur = sent
        else:
            cur = (cur + " " + sent).strip()
    if cur:
        chunks.append(cur)
    # 极端情况：单句仍超长，按固定长度硬切（保留可回查性）
    out = []
    for c in chunks:
        while len(c) > limit:
            out.append(c[:limit])
            c = c[limit:]
        if c:
            out.append(c)
    return out


def _plain_units(text):
    """纯文本/LaTeX 转成 [{kind,text,level}]；空行分段，标题行单独成段。"""
    units = []
    for raw_block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        block = raw_block.strip("\n")
        if not block.strip():
            continue
        lines = [ln.rstrip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        first = lines[0].strip()
        is_heading = bool(
            HEADING_NAME_RE.match(first)
            or NUMBERED_HEADING_RE.match(first)
            or (ALLCAPS_HEADING_RE.match(first) and sum(c.isalpha() for c in first) >= 3)
        )
        if is_heading and len(first) <= 120:
            units.append({"kind": "heading", "text": norm_ws(first), "level": 1})
            rest = " ".join(ln.strip() for ln in lines[1:]).strip()
            if rest:
                for piece in _split_long(rest):
                    units.append({"kind": "body", "text": piece, "level": 0})
            continue
        # 行内标题：多行块的第一行像标题且后面是正文
        if (len(lines) > 1 and len(first) <= 90
                and not re.search(r"[.。!?！？;；,，]$", first)
                and (HEADING_NAME_RE.match(first) or NUMBERED_HEADING_RE.match(first))):
            units.append({"kind": "heading", "text": norm_ws(first), "level": 1})
            rest = " ".join(ln.strip() for ln in lines[1:]).strip()
            for piece in _split_long(rest):
                units.append({"kind": "body", "text": piece, "level": 0})
            continue
        body = " ".join(ln.strip() for ln in lines)
        for piece in _split_long(body):
            units.append({"kind": "body", "text": piece, "level": 0})
    return units


def _markdown_units(text):
    """Markdown：标题层级来自 # 数量，其余按空行分段。"""
    units = []
    for raw_block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        block = raw_block.strip("\n")
        if not block.strip():
            continue
        m = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", block.strip(), re.DOTALL)
        if m and "\n" not in block.strip():
            units.append({"kind": "heading", "text": norm_ws(m.group(2)),
                          "level": len(m.group(1))})
            continue
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        body = " ".join(lines)
        for piece in _split_long(body):
            units.append({"kind": "body", "text": piece, "level": 0})
    return units


def _strip_tex_comments(text):
    """去掉未转义的 % 注释（保留 \\%）。"""
    out = []
    for line in text.splitlines():
        cut = len(line)
        for i, ch in enumerate(line):
            if ch == "%" and (i == 0 or line[i - 1] != "\\"):
                cut = i
                break
        out.append(line[:cut])
    return "\n".join(out)


def _latex_to_units(text):
    """LaTeX：识别 title/section/subsection 与 abstract，其余按空行分段。"""
    text = _strip_tex_comments(text)
    units = []
    title_m = re.search(r"\\title\s*\{([^{}]*)\}", text)
    if title_m:
        units.append({"kind": "heading", "text": norm_ws(title_m.group(1)), "level": 0,
                      "_title": True})
    # 只解析 document 环境内的正文，避免把导言区命令当成正文
    body_m = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", text, re.DOTALL)
    if body_m:
        text = body_m.group(1)
    text = re.sub(r"\\(?:maketitle|tableofcontents|bibliographystyle)\s*(?:\{[^{}]*\})?",
                  " ", text)
    abs_m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", text, re.DOTALL)
    abstract_text = norm_ws(abs_m.group(1)) if abs_m else ""
    # 章节命令替换为标题单元，正文按空行切分
    parts = re.split(r"\\(section|subsection|subsubsection)\*?\s*\{([^{}]*)\}", text)
    # parts[0] 为首个命令前内容，其后每 3 个一组
    head = parts[0]
    for seg in _plain_units(head):
        if not seg.get("_title"):
            units.append(seg)
    for i in range(1, len(parts), 3):
        level = {"section": 1, "subsection": 2, "subsubsection": 3}.get(parts[i], 1)
        units.append({"kind": "heading", "text": norm_ws(parts[i + 1]),
                      "level": level})
        for seg in _plain_units(parts[i + 2] if i + 2 < len(parts) else ""):
            units.append(seg)
    if abstract_text:
        units.append({"kind": "heading", "text": "Abstract", "level": 1})
        for piece in _split_long(abstract_text):
            units.append({"kind": "body", "text": piece, "level": 0})
    return units


def _docx_units(path):
    """docx：用标准库解析 word/document.xml，按段落生成单元。"""
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    root = ET.fromstring(xml)
    body = root.find(w + "body")
    if body is None:
        return []
    units = []
    for p in body.iter(w + "p"):
        texts = [t.text or "" for t in p.iter(w + "t")]
        text = norm_ws("".join(texts))
        if not text:
            continue
        style = ""
        ppr = p.find(w + "pPr")
        if ppr is not None:
            ps = ppr.find(w + "pStyle")
            if ps is not None:
                style = (ps.get(w + "val") or "").strip()
        low = style.lower()
        level = 0
        is_title = False
        if low.startswith("heading") or low.startswith("标题"):
            m = re.search(r"(\d+)", low)
            level = int(m.group(1)) if m else 1
        elif low == "title":
            level, is_title = 1, True
        elif low == "subtitle":
            level = 1
        if level:
            item = {"kind": "heading", "text": text, "level": level}
            if is_title:
                item["_title"] = True
            units.append(item)
            continue
        else:
            for piece in _split_long(text):
                units.append({"kind": "body", "text": piece, "level": 0})
    return units


def build_document_from_units(path, units, material_type, tool_method,
                              source_pages=None, warnings=None):
    """把 [{kind,text,level}] 组装成与 pdf_structure 对齐的最小伪文档。"""
    warnings = list(warnings or [])
    fixed_pages = source_pages is not None

    def make_block(text, kind, level, page_no, idx_in_page):
        y = 60.0 + (idx_in_page % 40) * 17.0
        bbox = [72.0, y, 540.0, min(780.0, y + 15.0)]
        bid = "p%d-b%d" % (page_no, idx_in_page)
        return {
            "id": bid,
            "order": idx_in_page,
            "type": "heading" if kind == "heading" else "body",
            "text": text,
            "bbox": bbox,
            "font_size": 14.0 if kind == "heading" else 11.0,
            "bold_ratio": 0.8 if kind == "heading" else 0.0,
            "lines": [{"text": text, "bbox": bbox}],
            "chars": len(text),
            "_level": int(level or 0),
            "evidence": {"page": page_no, "bbox": bbox, "block_id": bid,
                         "method": tool_method},
        }

    def make_page(page_no, blocks):
        for i, b in enumerate(blocks):
            b["id"] = "p%d-b%d" % (page_no, i)
            b["order"] = i
            b["evidence"]["block_id"] = b["id"]
            b["evidence"]["page"] = page_no
        return {
            "page": page_no, "width": PAGE_W, "height": PAGE_H, "rotation": 0,
            "text_layer": True, "ocr": False,
            "chars": sum(b["chars"] for b in blocks),
            "margins": [], "blocks": blocks, "tables": [], "figures": [],
        }

    pages = []
    if fixed_pages:
        # PDF 文本兜底：按工具给出的真实分页组装
        page_map = {}
        for u in units:
            text = norm_ws(u.get("text"))
            if not text:
                continue
            pno = max(1, int(u.get("page") or 1))
            page_map.setdefault(pno, [])
            blocks = page_map[pno]
            blocks.append(make_block(text, u.get("kind") or "body",
                                     u.get("level") or 0, pno, len(blocks)))
        pages = [make_page(pno, page_map[pno]) for pno in sorted(page_map)]
    else:
        # 文本材料：按目标字符数生成伪页
        page_no = 1
        blocks, chars = [], 0

        def flush():
            nonlocal blocks, chars
            if blocks or not pages:
                pages.append(make_page(page_no, blocks))
            blocks, chars = [], 0

        for u in units:
            text = norm_ws(u.get("text"))
            if not text:
                continue
            if blocks and chars + len(text) > PAGE_CHARS:
                flush()
                page_no += 1
            blocks.append(make_block(text, u.get("kind") or "body",
                                     u.get("level") or 0, page_no, len(blocks)))
            chars += len(text)
            if chars >= PAGE_CHARS and len(blocks) >= 4:
                flush()
                page_no += 1
        if blocks or not pages:
            flush()

    total_chars = sum(pg["chars"] for pg in pages)

    all_blocks = [b for pg in pages for b in pg["blocks"]]
    title, title_block = None, None
    for b in all_blocks:
        if b["type"] == "heading" and len(b["text"]) <= 200:
            title, title_block = b["text"], b["id"]
            break
    if not title:
        first = next((b for b in all_blocks if b.get("text")), None)
        if first:
            title = first["text"][:160]
            title_block = first["id"]
    # 首个标题若是章节名而非论文标题：优先取它之前的正文首行（常见为标题行）
    if title and HEADING_NAME_RE.match(title) and not re.match(r"^\d", title):
        prefix = []
        for b in all_blocks:
            if b["type"] == "heading" and HEADING_NAME_RE.match(b["text"]):
                break
            prefix.append(b)
        candidate = None
        for b in prefix:
            t = b.get("text") or ""
            if (b["type"] == "body" and 5 <= len(t) <= 200
                    and not KW_RE.match(t)
                    and not re.match(r"^(?:keywords?|关\s*键\s*词)\s*[:：]",
                                     t, re.IGNORECASE)):
                candidate = b
                break
        if candidate:
            title, title_block = candidate["text"], candidate["id"]
        else:
            title, title_block = Path(path).stem, None

    # 章节结构
    sections = []
    path_stack = []
    for b in all_blocks:
        if b["type"] != "heading":
            continue
        level = max(1, min(4, int(b.get("_level") or 1)))
        title_txt = b["text"]
        if level == 0:
            level = 1
        path_stack = path_stack[: level - 1] + [title_txt]
        num_m = re.match(r"^(\d+(?:\.\d+)*)", title_txt)
        sections.append({"title": title_txt, "level": level, "page": b["evidence"]["page"],
                         "block_id": b["id"], "bbox": b["bbox"],
                         "number": num_m.group(1) if num_m else None})
    first_page = pages[0]["page"] if pages else 1
    sections = [s for s in sections
                if not (s["page"] == first_page and title and s["title"] == title)]

    # 摘要
    abstract, abstract_block = "", None
    for i, b in enumerate(all_blocks):
        if ABS_HEADING_RE.match(b["text"]):
            abstract_block = b["id"]
            parts = []
            for nb in all_blocks[i + 1:i + 8]:
                if nb["type"] == "heading":
                    break
                parts.append(nb["text"])
                if sum(len(p) for p in parts) > 2000:
                    break
            abstract = " ".join(parts).strip()
            break

    keywords = []
    for b in all_blocks[:40]:
        m = KW_RE.match(b["text"])
        if m:
            keywords = [k.strip() for k in re.split(r"[;；,，]\s*", m.group(1)) if k.strip()]
            break

    # 参考文献：标题后到下一个一级标题之前的块
    references = []
    ref_idx = None
    for i, b in enumerate(all_blocks):
        if b["type"] == "heading" and REF_HEADING_RE.match(b["text"]):
            ref_idx = i
            break
    if ref_idx is not None:
        for b in all_blocks[ref_idx + 1:]:
            if b["type"] == "heading" and ACK_HEADING_RE.match(b["text"]):
                break
            pieces = [p for p in REF_ITEM_RE.split(b["text"]) if p.strip()]
            if len(pieces) <= 1:
                pieces = [b["text"]]
            for piece in pieces:
                piece = norm_ws(piece)
                if not piece:
                    continue
                m = re.match(r"^\[(\d{1,3})\]\s*", piece)
                references.append({
                    "index": int(m.group(1)) if m else len(references) + 1,
                    "text": piece,
                    "page": b["evidence"]["page"],
                    "block_id": b["id"],
                })

    source = {
        "path": str(Path(path).resolve()),
        "sha256": sha256_file(path),
        "bytes": Path(path).stat().st_size,
        "pages": len(pages),
        "pages_parsed": len(pages),
        "metadata": {"title": title or "", "material_type": material_type},
        "material_type": material_type,
        "parser": {"name": "text_structure", "version": TOOL_VERSION,
                   "method": tool_method},
    }
    doc = {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "text_structure", "version": TOOL_VERSION},
        "source": source,
        "document": {
            "title": title or "",
            "title_block": title_block,
            "abstract": abstract,
            "abstract_block": abstract_block,
            "keywords": keywords,
            "authors": [],
            "affiliations": [],
            "authors_method": None,
            "affiliations_method": None,
            "authors_confidence": 0.0,
            "affiliations_confidence": 0.0,
            "body_font_size": 11.0,
            "sections": sections,
            "references": references,
            "reference_count": len(references),
        },
        "pages": pages,
        "tables": [],
        "figures": [],
        "formulas": [],
        "coverage": {
            "pages": len(pages),
            "pages_with_text": len([p for p in pages if p["chars"] > 0]),
            "ocr_pages": [],
            "low_text_pages": [],
            "total_chars": total_chars,
            "tables": 0,
            "figures": 0,
            "formulas": 0,
            "sections": len(sections),
            "references": len(references),
        },
        "warnings": warnings,
    }
    if not fixed_pages:
        doc["warnings"].append(
            "文本材料：页码为按段落顺序生成的伪页（每页约 %d 字符），不是原论文页码；"
            "引用时请以 block_id 与原文为准。" % PAGE_CHARS)
    doc["warnings"].append(
        "文本材料无原始版面信息：表格/公式按文本行处理，图与表格对象未单独抽取。")
    return doc


def render_markdown(doc):
    """伪文档的可读渲染（含页码与 block_id），字段与 pdf_structure 对齐。"""
    src = doc["source"]
    lines = ["# %s" % (doc["document"].get("title") or Path(src["path"]).stem), ""]
    lines.append("> 来源：`%s`  " % src["path"])
    lines.append("> 页数：%d | 类型：%s | SHA-256：`%s`  "
                 % (src["pages"], src.get("material_type", "text"), src["sha256"]))
    lines.append("")
    sections = doc["document"].get("sections", [])
    if sections:
        lines.append("## 章节结构")
        for s in sections:
            lines.append("%s- [L%d] %s（第 %d 页，`%s`）"
                         % ("  " * max(0, s["level"] - 1), s["level"],
                            s["title"], s["page"], s["block_id"]))
        lines.append("")
    if doc["document"].get("abstract"):
        lines.append("## 摘要（原文）")
        lines.append(doc["document"]["abstract"])
        lines.append("")
    for pg in doc["pages"]:
        lines.append("## 第 %d 页" % pg["page"])
        lines.append("")
        for b in pg["blocks"]:
            lines.append("<!-- block:%s type:%s bbox:%s -->"
                         % (b["id"], b["type"], b["bbox"]))
            if b["type"] == "heading" and b.get("_level") == 0:
                lines.append("# %s" % b["text"])
            elif b["type"] == "heading":
                lines.append("### %s" % b["text"])
            else:
                lines.append(b["text"])
            lines.append("")
    if doc["document"].get("references"):
        lines.append("## 参考文献")
        for r in doc["document"]["references"]:
            lines.append("%d. %s  （第 %s 页，`%s`）"
                         % (r["index"], r["text"], r["page"], r["block_id"]))
        lines.append("")
    if doc["warnings"]:
        lines.append("## 解析警告")
        for w in doc["warnings"]:
            lines.append("- %s" % w)
        lines.append("")
    return "\n".join(lines)


def _write_parse_outputs(doc, outdir, stem):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    json_path = outdir / (stem + ".parse.json")
    md_path = outdir / (stem + ".parse.md")
    report_path = outdir / (stem + ".report.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(doc))
    report = {
        "source": doc["source"]["path"],
        "sha256": doc["source"]["sha256"],
        "material_type": doc["source"].get("material_type"),
        "coverage": doc["coverage"],
        "warnings": doc["warnings"],
        "title": doc["document"]["title"],
    }
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    return {"parse_json": str(json_path), "parse_md": str(md_path),
            "report": str(report_path)}


def parse_text(path, outdir):
    """解析文本类材料（.txt/.md/.tex/.docx），返回 (doc, paths)。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".docx":
        units = _docx_units(path)
        method = "docx-xml"
    elif suffix == ".tex":
        text, _ = read_text_file(path)
        units = _latex_to_units(text)
        method = "latex-heuristic"
    elif suffix in (".md", ".markdown"):
        text, _ = read_text_file(path)
        units = _markdown_units(text)
        method = "markdown-heading"
    else:
        text, _ = read_text_file(path)
        units = _plain_units(text)
        method = "text-heuristic"
    if not units:
        raise ValueError("材料中没有可提取的文本段落：%s" % path)
    doc = build_document_from_units(path, units, suffix.lstrip("."), method)
    paths = _write_parse_outputs(doc, outdir, path.stem)
    return doc, paths


def extract_pdf_text_with_tools(path):
    """无 PyMuPDF 时的 PDF 文本兜底：pdftotext → mutool → pypdf。
    返回 (pages_text, method)；全部失败返回 (None, None)。"""
    path = str(path)
    exe = shutil.which("pdftotext")
    if exe:
        for cmd in ([exe, "-layout", path, "-"], [exe, path, "-"]):
            try:
                proc = subprocess.run(cmd, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, timeout=120)
                if proc.returncode == 0 and proc.stdout.strip():
                    text = proc.stdout.decode("utf-8", "replace")
                    pages = text.split("\f")
                    if pages and not pages[-1].strip():
                        pages = pages[:-1]
                    return pages, "pdftotext"
            except Exception:
                continue
    exe = shutil.which("mutool")
    if exe:
        try:
            proc = subprocess.run([exe, "draw", "-F", "txt", "-o", "-", path],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=120)
            if proc.returncode == 0 and proc.stdout.strip():
                text = proc.stdout.decode("utf-8", "replace")
                pages = text.split("\f")
                if pages and not pages[-1].strip():
                    pages = pages[:-1]
                return pages, "mutool"
        except Exception:
            pass
    try:  # 纯 Python 兜底（若环境恰好装了 pypdf）
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(path)
        pages = [(pg.extract_text() or "") for pg in reader.pages]
        if any(p.strip() for p in pages):
            return pages, "pypdf"
    except Exception:
        pass
    return None, None


def parse_pdf_fallback(path, outdir):
    """PyMuPDF 不可用时，用外部工具抽取 PDF 文本并组装伪文档。"""
    pages_text, method = extract_pdf_text_with_tools(path)
    if not pages_text:
        raise RuntimeError(
            "缺少 PyMuPDF，且 pdftotext/mutool/pypdf 均不可用；无法读取该 PDF")
    units = []
    for i, text in enumerate(pages_text):
        for u in _plain_units(text or ""):
            u = dict(u)
            u["page"] = i + 1
            units.append(u)
    if not units:
        raise ValueError("PDF 无可用文本层（可能为扫描件）：%s" % path)
    warnings = [
        "PyMuPDF 不可用，已用 %s 抽取纯文本；表格/图片/公式结构未解析，页码来自 PDF 分页符。"
        % method]
    doc = build_document_from_units(path, units, "pdf", "pdf-text-%s" % method,
                                    source_pages=len(pages_text), warnings=warnings)
    doc["source"]["pages"] = len(pages_text)
    doc["source"]["pages_parsed"] = len(pages_text)
    doc["coverage"]["pages"] = len(pages_text)
    doc["coverage"]["pages_with_text"] = len([p for p in pages_text if p.strip()])
    paths = _write_parse_outputs(doc, outdir, Path(path).stem)
    return doc, paths
