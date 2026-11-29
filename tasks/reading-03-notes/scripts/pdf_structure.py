#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
科研 PDF 结构化解析器（SKILL 核心脚本）。

目标：把论文 PDF 解析成可复核的结构化结果，而不是一段"看起来像全文"的文本。
覆盖：
- 正文逐块提取（保留每块页码与 bbox）
- 页眉/页脚识别并从正文剔除（保留在 margins 中）
- 多栏阅读顺序（递归 XY-cut）
- 章节层级（字号 + 编号 + 常见标题名）
- 表格（PyMuPDF find_tables，输出 cells + Markdown + bbox）
- 图与题注（图片 bbox + 最近题注）
- 公式编号（行尾 (n) + 数学符号）
- 参考文献拆分
- 扫描页检测与可选 Tesseract OCR（没有 OCR 工具时如实标注，不编造）

本 Skill 版在 pdf-structure-evidence 1.1.0 基础上增加了 3 处保守修复：
1. 竖排条幅（arXiv 左缘旋转文本等）识别为页边装饰，不再破坏整页 XY-cut；
2. XY-cut 容差规则：少量侵入切分空隙的块归入重叠更多的一侧；侵入较深的
   全宽块只有整体位于两侧上方/下方时才允许切分（标题区 + 双栏正文版式）；
3. 摘要收集跳过脚注/图注块，避免污染。

依赖：Python 3.8+，PyMuPDF（`import pymupdf` 或旧版 `import fitz`）。
可选：Tesseract（OCR）、pdfplumber（表格兜底，未安装时自动跳过）。
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

try:
    import pymupdf as fitz  # PyMuPDF >= 1.24 推荐写法
except ImportError:  # 兼容旧版本
    try:
        import fitz
    except ImportError:
        fitz = None

SCHEMA_VERSION = "1.0"
TOOL_VERSION = "1.2.0"

# 常见连字与特殊空格，仅用于生成可检索的归一化文本，不覆盖原始文本
LIGATURE_MAP = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
    "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st",
    "\u00a0": " ", "\u2007": " ", "\u202f": " ",
}

CAPTION_RE = re.compile(
    r"^(fig(?:ure)?\.?|table|scheme|chart|supplementary\s+fig(?:ure)?\.?|图|表)\s*\.?\s*"
    r"(?:[A-Z]?\d+[A-Za-z]?|[IVXLC]+)\b",
    re.IGNORECASE,
)
HEADING_NAME_RE = re.compile(
    r"^(abstract|summary|摘\s*要|keywords?|关\s*键\s*词|introduction|引\s*言|background|"
    r"materials?\s+and\s+methods?|methods?|method\s+details|方\s*法|results?|结\s*果|"
    r"discussion|讨\s*论|conclusions?|结\s*论|references?|bibliography|参\s*考\s*文\s*献|"
    r"acknowledg(?:e)?ments?|致\s*谢|author\s+contributions|funding|"
    r"conflict\s+of\s+interest|supplement(?:al|ary)?(?:\s+figures?)?|appendix|"
    r"star\s*[★*]?\s*methods|experimental\s+model|quantification\s+and\s+statistical|"
    r"data\s+and\s+code\s+availability|resource\s+availability|materials\s+availability|"
    r"lead\s+contact|highlights|graphical\s+abstract|in\s+brief|缩\s*略\s*语|缩\s*写)\b",
    re.IGNORECASE,
)
EQ_NUM_RE = re.compile(r"(?:\(|（)\s*(\d{1,3}[a-zA-Z]?)\s*(?:\)|）)\s*$")
EQ_ALT_RE = re.compile(
    r"(?:^|\s)(?:eq(?:uation)?\.?)\s*\(?(\d{1,3}[a-zA-Z]?)\)?\s*$", re.IGNORECASE)
PAGE_NUM_RE = re.compile(
    r"^(?:page\s*)?[\(\[]?\d{1,4}[\)\]]?(?:\s*(?:/|of|of\s+)\s*\d{1,4})?$",
    re.IGNORECASE,
)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
MATH_CHARS = set("=∑∫∏√±×÷≤≥≠≈∞∂∇αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΦΨΩ→←↔⇒⇔∈∉⊂⊃∪∩")
INSTITUTION_RE = re.compile(
    r"(universit|institut|department|laborator|school|college|hospital|academy|"
    r"cent(?:er|re)|大学|学院|研究所|实验室|医院|中心|系)", re.IGNORECASE)
REF_NUM_RE = re.compile(r"^\s*\[?(\d{1,3})\]?[\.\)]?\s+(?=\S)")
REF_YEAR_RE = re.compile(r"^\s*[A-Z][A-Za-z'\-]+.{0,120}\((?:19|20)\d{2}[a-z]?\)")


def sha256_file(path):
    """计算输入文件哈希，用于来源追溯。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_ws(text):
    """压缩空白；保留上下标与数学符号（仅做 NFC，不做 NFKC 扁平化）。"""
    if not text:
        return ""
    text = "".join(LIGATURE_MAP.get(ch, ch) for ch in text)
    text = text.replace("­", "")  # 软连字符
    text = unicodedata.normalize("NFC", text)
    return re.sub(r"\s+", " ", text).strip()


def norm_margin_key(text):
    """页眉/页脚归一化键：数字变 #，去掉行首页码，便于跨页比对。"""
    t = norm_ws(text).lower()
    t = re.sub(r"^\s*(?:page\s*)?[\(\[]?\d{1,4}[\)\]]?\s*", "", t)
    t = re.sub(r"\d+", "#", t)
    return t


def round_bbox(bbox):
    return [round(float(v), 2) for v in bbox]


def merge_line_texts(lines):
    """把同一文本块的多行合并成段落；处理行尾连字符。"""
    out = ""
    for raw in lines:
        t = raw.strip()
        if not t:
            continue
        if not out:
            out = t
            continue
        prev = out.rstrip()
        if prev.endswith("­"):
            out = prev[:-1] + t
        elif (prev.endswith("-") and len(prev) > 1 and not prev.endswith("--")
                and t[:1].islower()):
            out = prev[:-1] + t
        elif prev.endswith(("/", "–", "—")):
            out = prev + t
        else:
            out = prev + " " + t
    return out.strip()


def extract_raw_pages(doc, max_pages=None):
    """第一遍：逐页提取文本块（不排序、不分类）。"""
    limit = doc.page_count
    if max_pages:
        limit = min(limit, int(max_pages))
    pages = []
    for pno in range(limit):
        page = doc[pno]
        rect = page.rect
        item = {
            "page": pno + 1,
            "width": round(float(rect.width), 2),
            "height": round(float(rect.height), 2),
            "rotation": int(page.rotation or 0),
            "blocks": [],
            "chars": 0,
            "text_layer": True,
            "error": None,
        }
        try:
            data = page.get_text("dict", sort=False)
        except Exception as exc:  # 单页失败不影响整篇
            item["error"] = "get_text failed: %s" % exc
            item["text_layer"] = False
            pages.append(item)
            continue
        for b in data.get("blocks", []):
            if b.get("type") != 0:
                continue
            lines = []
            block_chars = 0
            max_size = 0.0
            bold_chars = 0
            for ln in b.get("lines", []):
                spans = ln.get("spans", [])
                text = "".join(sp.get("text", "") for sp in spans)
                if not text.strip():
                    continue
                lb = ln.get("bbox") or b.get("bbox")
                lines.append({"text": text, "bbox": round_bbox(lb)})
                for sp in spans:
                    t = sp.get("text", "")
                    n = len(t)
                    block_chars += n
                    if n:
                        try:
                            max_size = max(max_size, float(sp.get("size", 0) or 0))
                        except (TypeError, ValueError):
                            pass
                    try:
                        flags = int(sp.get("flags", 0) or 0)
                    except (TypeError, ValueError):
                        flags = 0
                    if flags & 16:  # PyMuPDF span flags: bit 4 = bold
                        bold_chars += n
            if not lines:
                continue
            text = merge_line_texts([l["text"] for l in lines])
            if not text:
                continue
            bbox = b.get("bbox") or lines[0]["bbox"]
            item["blocks"].append({
                "raw_index": len(item["blocks"]),
                "bbox": round_bbox(bbox),
                "lines": lines,
                "text": text,
                "chars": block_chars,
                "max_size": round(max_size, 2),
                "bold_ratio": round(bold_chars / max(block_chars, 1), 3),
            })
        item["chars"] = sum(b["chars"] for b in item["blocks"])
        item["text_layer"] = item["chars"] >= 20
        pages.append(item)
    return pages


def estimate_body_size(pages):
    """按字符数加权估计正文字号（0.5pt 粒度）。"""
    weights = {}
    for pg in pages:
        for b in pg["blocks"]:
            key = round(b["max_size"] * 2) / 2.0
            weights[key] = weights.get(key, 0) + max(b["chars"], 1)
    if not weights:
        return 10.0
    return max(weights.items(), key=lambda kv: kv[1])[0]


def detect_running_margins(pages, body_size):
    """识别跨页重复的页眉/页脚与页码。返回 (running_keys, per_page_margin_idx)。"""
    n = len(pages)
    counts = {}
    per_page = {}
    for pg in pages:
        h = pg["height"]
        keys = []
        for b in pg["blocks"]:
            y0, y1 = b["bbox"][1], b["bbox"][3]
            in_margin = (y1 <= h * 0.11) or (y0 >= h * 0.94)
            if not in_margin:
                continue
            text = norm_ws(b["text"])
            if not text or len(text) > 300 or CAPTION_RE.match(text):
                continue
            key = norm_margin_key(text)
            if not key:
                continue
            keys.append({"raw_index": b["raw_index"], "key": key,
                         "text": b["text"], "zone": "header" if y1 <= h * 0.11 else "footer"})
            counts[key] = counts.get(key, 0) + 1
        per_page[pg["page"]] = keys
    threshold = max(2, int(0.15 * n + 0.999)) if n > 1 else 2
    running = {k for k, c in counts.items() if c >= threshold}
    return running, per_page


def is_margin_block(block, body_size, page_width, page_height, running_keys, margin_entry):
    """判断文本块是否应作为页眉/页脚剔除（跨页重复、页码或明显的版式噪声）。"""
    y0, y1 = block["bbox"][1], block["bbox"][3]
    x0, x1 = block["bbox"][0], block["bbox"][2]
    text = norm_ws(block["text"])
    # 竖排条幅（如 arXiv 页面左缘旋转 90° 的论文编号）：极窄且极高，绝不可能是正文
    if page_width and (x1 - x0) < page_width * 0.07 and (y1 - y0) > page_height * 0.15:
        return True
    if re.match(r"^(ll\s+)?resource\b", text, re.I) and y0 <= page_height * 0.15:
        return True  # Cell 等期刊的文章类型标签
    in_margin = (y1 <= page_height * 0.11) or (y0 >= page_height * 0.94)
    if not in_margin:
        return False
    if margin_entry and margin_entry["key"] in running_keys:
        return True
    if PAGE_NUM_RE.match(text) and len(text) <= 12:
        return True
    if re.fullmatch(r"[lI|]{2,4}", text):  # 期刊版式里的竖排噪声
        return True
    # 页面最底部的版权/期刊信息（脚注通常位置更高，不在此列）
    if y0 >= page_height * 0.96 and block["max_size"] <= body_size * 1.0:
        return True
    if (re.search(r"all rights reserved|copyright|©|https?://|doi:\s*10\.", text, re.I)
            and y0 >= page_height * 0.9):
        return True
    return False


def _axis_gaps(intervals):
    """在已排序的区间中找空隙。intervals: [(start, end), ...]"""
    gaps = []
    if not intervals:
        return gaps
    cur_end = intervals[0][1]
    for start, end in intervals[1:]:
        if start - cur_end > 0:
            gaps.append((cur_end, start))
        cur_end = max(cur_end, end)
    return gaps


def xy_cut_order(blocks, min_gap=8.0, depth=0):
    """递归 XY-cut：先竖切分栏（左→右），再横切分段（上→下）。

    容差规则（本版新增）：跨切分空隙的块如果只是少量侵入空隙（≤15pt），
    归入重叠更多的一侧；侵入较深的全宽块只有整体位于两侧上方/下方时才
    允许切分。这解决了「全宽标题区 + 双栏正文」与「栏间个别块少量越界」
    两类常见版式下的顺序错乱。
    """
    if len(blocks) <= 1 or depth > 24:
        return sorted(blocks, key=lambda b: (b["bbox"][1], b["bbox"][0]))
    total_chars = sum(max(b.get("chars", 0), 1) for b in blocks)
    gap_eps = 15.0

    def try_split(axis, mgap=None):
        """axis=0 竖切（左→右），axis=1 横切（上→下）。返回顺序或 None。"""
        if mgap is None:
            mgap = min_gap
        if axis == 0:
            coords = sorted((b["bbox"][0], b["bbox"][2]) for b in blocks)
        else:
            coords = sorted((b["bbox"][1], b["bbox"][3]) for b in blocks)
        for g0, g1 in sorted(_axis_gaps(coords),
                             key=lambda g: g[1] - g[0], reverse=True):
            if g1 - g0 < mgap:
                continue
            first, second, span = [], [], []
            for b in blocks:
                lo, hi = (b["bbox"][0], b["bbox"][2]) if axis == 0 \
                    else (b["bbox"][1], b["bbox"][3])
                if hi <= g0 + 1e-6:
                    first.append(b)
                elif lo >= g1 - 1e-6:
                    second.append(b)
                else:
                    span.append(b)
            if not first or not second:
                continue
            if span:
                f2, s2 = list(first), list(second)
                ok = True
                for b in span:
                    lo, hi = (b["bbox"][0], b["bbox"][2]) if axis == 0 \
                        else (b["bbox"][1], b["bbox"][3])
                    over_gap = max(0.0, min(hi, g1) - max(lo, g0))
                    over_first = max(0.0, min(hi, g0) - lo)
                    over_second = max(0.0, hi - max(lo, g1))
                    if over_gap <= gap_eps:
                        (f2 if over_first >= over_second else s2).append(b)
                    else:
                        ok = False
                        break
                if not ok:
                    # 侵入较深的全宽块：只能整体位于两侧上方/下方
                    bound_top = min(min(b["bbox"][1] for b in first),
                                    min(b["bbox"][1] for b in second))
                    bound_bot = max(max(b["bbox"][3] for b in first),
                                    max(b["bbox"][3] for b in second))
                    above = [b for b in span if b["bbox"][3] <= bound_top + 1e-6]
                    below = [b for b in span if b["bbox"][1] >= bound_bot - 1e-6]
                    if len(above) + len(below) != len(span):
                        continue
                    c1 = sum(max(b.get("chars", 0), 1) for b in first)
                    c2 = sum(max(b.get("chars", 0), 1) for b in second)
                    if (min(c1, c2) < (c1 + c2) * 0.08
                            and min(len(first), len(second)) < 2):
                        continue
                    return (sorted(above, key=lambda b: (b["bbox"][1], b["bbox"][0]))
                            + xy_cut_order(first, mgap, depth + 1)
                            + xy_cut_order(second, mgap, depth + 1)
                            + sorted(below, key=lambda b: (b["bbox"][1], b["bbox"][0])))
                first, second = f2, s2
            c1 = sum(max(b.get("chars", 0), 1) for b in first)
            c2 = sum(max(b.get("chars", 0), 1) for b in second)
            if min(c1, c2) < total_chars * 0.08 and min(len(first), len(second)) < 2:
                continue
            return (xy_cut_order(first, mgap, depth + 1)
                    + xy_cut_order(second, mgap, depth + 1))
        return None

    # 标准切分都失败时，用放宽阈值（6pt）再试一次横切；
    # 段落合并步骤（vgap≤14）会兜底同段误切。
    order = try_split(0) or try_split(1) or try_split(1, 6.0)
    if order is not None:
        return order
    return sorted(blocks, key=lambda b: (b["bbox"][1], b["bbox"][0]))


def is_heading(block, body_size):
    """标题判定：字号、粗体、常见标题名、编号；排除作者行、邮箱行与项目符号行。"""
    text = norm_ws(block["text"])
    if not text or len(text) < 3 or len(text) > 160:
        return False
    if CAPTION_RE.match(text):
        return False
    if text[0] in "•·-–—*" or "•" in text:
        return False
    if re.match(r"^\([a-zA-Z0-9]\)\s*", text):  # 子图编号 (a)/(b)
        return False
    if "@" in text:
        return False
    if re.match(r"^(keywords?|关\s*键\s*词)\s*[:：]", text, re.I):
        return False  # 关键词行不是章节
    if re.match(r"^(ccs concepts|acm reference format|arxiv:\d)", text, re.I):
        return False  # 论文元信息行
    if HEADING_NAME_RE.match(text):
        return len(text) <= 80
    if text.count(",") >= 3 or text.count("，") >= 3:  # 作者/单位列表
        return False
    # 单个词只有在字号明显更大时才视为标题（避免把图内标签当章节）
    if (len(text.split()) <= 1 and len(text) <= 30
            and block["max_size"] < body_size * 1.3):
        return False
    if (re.match(r"^\d+(\.\d+){0,3}\.?\s+[A-Z一-鿿]", text)
            and len(text) <= 120 and block["max_size"] >= body_size * 0.98):
        return True
    if (block["max_size"] >= body_size * 1.15 and len(text) <= 120
            and not text.endswith((".", "。", "!", "?", "！", "？", ";", "；", ","))):
        return True
    if (block["bold_ratio"] >= 0.7 and len(text) <= 60
            and block["max_size"] >= body_size * 0.95
            and text.count(",") <= 2 and text.count("，") <= 2
            and not re.search(r"[。.!?！？]$", text)):
        return True
    return False


def heading_level(block, body_size, size_ranks):
    """估计标题层级（1 最高）：常见章节名与编号优先，其次按字号。"""
    text = norm_ws(block["text"])
    if HEADING_NAME_RE.match(text):
        return 1
    m = re.match(r"^(\d+(?:\.\d+)*)", text)
    if m:
        return min(4, m.group(1).count(".") + 1)
    size = round(block["max_size"] * 2) / 2.0
    rank = size_ranks.get(size, len(size_ranks))
    return min(3, max(2, rank))


def _ends_sentence(text):
    return bool(re.search(r"[.!?。！？:：;；]\s*$", text.strip()))


def _starts_continuation(text):
    # 英文小写、中文、开引号/括号都可能是上一段的续行
    return bool(re.match(r"^[a-z(\[\"'“‘一-鿿]", text.strip()))


def merge_adjacent_body(blocks):
    """合并被 PDF 文本块边界切断的同一段落（仅正文，同栏、紧邻、上一块无句末标点）。"""
    out = []
    for b in blocks:
        if out:
            prev = out[-1]
            same_type = prev.get("type") == "body" and b.get("type") == "body"
            overlap = (min(prev["bbox"][2], b["bbox"][2])
                       - max(prev["bbox"][0], b["bbox"][0]))
            min_width = min(prev["bbox"][2] - prev["bbox"][0],
                            b["bbox"][2] - b["bbox"][0])
            vgap = b["bbox"][1] - prev["bbox"][3]
            if (same_type and min_width > 0 and overlap > 0.5 * min_width
                    and -2 <= vgap <= 14
                    and not _ends_sentence(prev["text"])
                    and _starts_continuation(b["text"])):
                prev["text"] = prev["text"].rstrip() + " " + b["text"].lstrip()
                prev["lines"] = prev.get("lines", []) + b.get("lines", [])
                prev["bbox"] = [
                    min(prev["bbox"][0], b["bbox"][0]),
                    prev["bbox"][1],
                    max(prev["bbox"][2], b["bbox"][2]),
                    max(prev["bbox"][3], b["bbox"][3]),
                ]
                prev["chars"] = prev.get("chars", 0) + b.get("chars", 0)
                continue
        out.append(b)
    return out


def is_formula_line(text):
    """行级公式判定：含数学符号且（可选）行尾有编号。"""
    t = text.strip()
    if not t:
        return False
    math_hits = sum(1 for ch in t if ch in MATH_CHARS)
    has_eq_num = bool(EQ_NUM_RE.search(t) or EQ_ALT_RE.search(t))
    if has_eq_num and (math_hits >= 1 or len(t) < 80):
        return True
    if math_hits >= 3 and "=" in t:
        return True
    return False


def rows_to_markdown(rows):
    """二维单元格 → Markdown 表格。"""
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    norm_rows = []
    for r in rows:
        r = list(r) + [""] * (width - len(r))
        norm_rows.append(r)

    def esc(cell):
        s = "" if cell is None else str(cell)
        s = s.replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()
        return s

    lines = ["| " + " | ".join(esc(c) for c in norm_rows[0]) + " |",
             "| " + " | ".join(["---"] * width) + " |"]
    for r in norm_rows[1:]:
        lines.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(lines)


def _tables_from_finder(finder, pno, page_area, method):
    """把 PyMuPDF TableFinder 的识别结果转成统一结构。"""
    tables = []
    try:
        raw_tables = list(finder.tables)
    except Exception:
        return tables
    for i, tab in enumerate(raw_tables):
        try:
            data = tab.extract()
        except Exception:
            continue
        if not data or len(data) < 2:
            continue
        cells = [["" if c is None else str(c) for c in row] for row in data]
        n_rows = len(cells)
        n_cols = max(len(r) for r in cells)
        if n_cols < 2 or n_rows < 2:
            continue
        try:
            bbox = round_bbox(tab.bbox)
        except Exception:
            continue
        area = max((bbox[2] - bbox[0]) * (bbox[3] - bbox[1]), 0)
        if area < page_area * 0.005:
            continue
        filled = sum(1 for r in cells for c in r if str(c).strip())
        fill_ratio = filled / max(n_rows * n_cols, 1)
        if fill_ratio < 0.2:
            continue
        tables.append({
            "id": "p%d-t%d" % (pno, len(tables) + 1),
            "page": pno,
            "bbox": bbox,
            "rows": n_rows,
            "cols": n_cols,
            "cells": cells,
            "markdown": rows_to_markdown(cells),
            "fill_ratio": round(fill_ratio, 3),
            "method": method,
            "confidence": round(min(1.0, 0.5 + 0.5 * fill_ratio), 3),
        })
    return tables


def extract_tables(page, pno, body_size):
    """提取页面表格：先用线条策略，再退回文本策略（复杂无框线表格）。"""
    rect = page.rect
    page_area = max(rect.width * rect.height, 1.0)
    tables = []
    for strategy, method in (("lines", "pymupdf-find_tables-lines"),
                             ("text", "pymupdf-find_tables-text")):
        try:
            finder = page.find_tables(strategy=strategy)
        except Exception:
            continue
        tables = _tables_from_finder(finder, pno, page_area, method)
        if tables:
            break
    return tables


def attach_table_metadata(tables, blocks):
    """给表格配题注，并建立跨页续表关联（只关联，不物理合并单元格）。"""
    captions = []
    for b in blocks:
        text = norm_ws(b.get("text"))
        if len(text) > 400:
            continue
        if (re.match(r"^(table|表)\s*\.?\s*[A-Z]?\d+", text, re.IGNORECASE)
                or re.match(r"^(key\s+resources\s+table|resource\s+table)$",
                            text, re.IGNORECASE)):
            captions.append(b)
    for t in tables:
        best = None
        best_dist = 1e9
        tb = t.get("bbox")
        if not tb:
            continue
        for c in captions:
            if c.get("page") != t.get("page"):
                continue
            cb = c.get("bbox")
            if not cb:
                continue
            if cb[1] >= tb[3]:
                dist = cb[1] - tb[3]
                pos = "below"
            elif cb[3] <= tb[1]:
                dist = tb[1] - cb[3]
                pos = "above"
            else:
                dist = 0
                pos = "overlap"
            if dist < best_dist and dist <= 150:
                best_dist = dist
                best = (c, pos)
        if best:
            c, pos = best
            t["caption"] = norm_ws(c.get("text"))
            t["caption_block"] = c.get("id")
            t["caption_position"] = pos

    by_number = {}
    for t in sorted(tables, key=lambda x: (x.get("page", 0),
                                           (x.get("bbox") or [0, 0, 0, 0])[1])):
        caption = t.get("caption") or ""
        m = re.match(r"^(?:table|表)\s*\.?\s*(\d+)", caption, re.IGNORECASE)
        if not m:
            continue
        number = m.group(1)
        prev = by_number.get(number)
        if prev and (t.get("page") == prev.get("page", 0) + 1
                     or re.search(r"continued|续", caption, re.IGNORECASE)):
            t["continued_from"] = prev.get("id")
        by_number[number] = t

    # Cell STAR Methods 的 KEY RESOURCES TABLE 常跨多页且后续页无题注
    anchor = None
    for t in tables:
        if re.match(r"^(key\s+resources\s+table|resource\s+table)$",
                    t.get("caption") or "", re.IGNORECASE):
            anchor = t
            break
    if anchor:
        for t in tables:
            page_gap = t.get("page", 0) - anchor.get("page", 0)
            if (t is not anchor and not t.get("continued_from")
                    and 1 <= page_gap <= 2):
                t["continued_from"] = anchor.get("id")


def extract_figures(page, pno, blocks, page_height):
    """图片 bbox + 题注配对；没有图片但有题注时也输出图位置。"""
    figures = []
    rects = []
    try:
        for img in page.get_images(full=True):
            xref = img[0]
            try:
                for r in page.get_image_rects(xref):
                    area = (r.x1 - r.x0) * (r.y1 - r.y0)
                    if area < page.rect.width * page.rect.height * 0.005:
                        continue
                    rects.append(round_bbox([r.x0, r.y0, r.x1, r.y1]))
            except Exception:
                continue
    except Exception:
        pass
    # 去重（同一图片可能重复引用）
    uniq = []
    for r in rects:
        if not any(abs(r[0] - u[0]) < 2 and abs(r[1] - u[1]) < 2
                   and abs(r[2] - u[2]) < 2 and abs(r[3] - u[3]) < 2 for u in uniq):
            uniq.append(r)
    captions = [b for b in blocks if CAPTION_RE.match(norm_ws(b["text"]))
                and re.match(r"^(fig(?:ure)?|scheme|图)", norm_ws(b["text"]), re.I)]
    used = set()
    for ci, cap in enumerate(captions):
        best = None
        best_dist = 1e9
        cx = (cap["bbox"][0] + cap["bbox"][2]) / 2.0
        cy = (cap["bbox"][1] + cap["bbox"][3]) / 2.0
        for ri, r in enumerate(uniq):
            if ri in used:
                continue
            rx = (r[0] + r[2]) / 2.0
            ry = (r[1] + r[3]) / 2.0
            # 题注通常在图片下方或上方，优先垂直距离
            vdist = min(abs(cy - r[1]), abs(cy - r[3]), abs(ry - cap["bbox"][1]))
            hdist = abs(cx - rx)
            dist = vdist + hdist * 0.25
            if dist < best_dist and vdist <= 180:
                best_dist = dist
                best = ri
        fig_bbox = list(uniq[best]) if best is not None else list(cap["bbox"])
        if best is not None:
            used.add(best)
        figures.append({
            "id": "p%d-f%d" % (pno, len(figures) + 1),
            "page": pno,
            "bbox": fig_bbox,
            "image_bbox": uniq[best] if best is not None else None,
            "caption": norm_ws(cap["text"]),
            "caption_block": "p%d-b%s" % (pno, cap.get("order", "?")),
            "image_present": best is not None,
            "confidence": 0.9 if best is not None else 0.6,
        })
    # 有图片但没有题注：仍然报告图片位置，不编造说明
    for ri, r in enumerate(uniq):
        if ri in used:
            continue
        figures.append({
            "id": "p%d-f%d" % (pno, len(figures) + 1),
            "page": pno,
            "bbox": list(r),
            "image_bbox": list(r),
            "caption": "",
            "caption_block": None,
            "image_present": True,
            "confidence": 0.4,
            "note": "未找到对应题注",
        })
    return figures


def extract_formulas(blocks, pno):
    """从已排序块中提取带编号公式。"""
    formulas = []
    for b in blocks:
        for ln in b.get("lines", []):
            text = norm_ws(ln["text"])
            if not text:
                continue
            m = EQ_NUM_RE.search(text) or EQ_ALT_RE.search(text)
            if not m:
                continue
            hits = sum(1 for ch in text if ch in MATH_CHARS)
            if hits < 1 and len(text) < 40:
                continue
            formulas.append({
                "id": "p%d-eq%d" % (pno, len(formulas) + 1),
                "page": pno,
                "number": m.group(1),
                "text": text[: m.start()].strip(),
                "bbox": round_bbox(ln["bbox"]),
                "block_id": b.get("block_id"),
            })
    return formulas


def split_references(blocks, ref_heading_index):
    """参考文献条目拆分（数字编号优先，作者-年份尽力而为）。"""
    entries = []
    buf = ""
    for b in blocks[ref_heading_index + 1:]:
        text = norm_ws(b["text"])
        if not text:
            continue
        m = REF_NUM_RE.match(text)
        starts_new = bool(m) or (bool(REF_YEAR_RE.match(text)) and bool(buf))
        if starts_new:
            if buf:
                entries.append({"text": buf, "page": b.get("page"),
                                "block_id": b.get("block_id")})
            if m:
                text = text[m.end():].strip()  # 去掉条目自带编号，渲染时统一编号
            buf = text
        else:
            buf = (buf + " " + text).strip() if buf else text
        if len(buf) > 4000:
            entries.append({"text": buf, "page": b.get("page"),
                            "block_id": b.get("block_id")})
            buf = ""
    if buf:
        entries.append({"text": buf, "page": blocks[-1].get("page") if blocks else None,
                        "block_id": blocks[-1].get("block_id") if blocks else None})
    out = []
    for i, e in enumerate(entries):
        doi = DOI_RE.search(e["text"])
        out.append({
            "index": i + 1,
            "text": e["text"],
            "page": e["page"],
            "block_id": e["block_id"],
            "doi": doi.group(0) if doi else None,
        })
    return out


def ocr_page(page, outdir, pno, langs):
    """可选 OCR：渲染页面后调用 Tesseract。没有工具则返回 None，不编造。"""
    exe = shutil.which("tesseract")
    if not exe:
        return None
    try:
        pix = page.get_pixmap(dpi=300)
        png = Path(outdir) / ("page-%04d.png" % (pno + 1))
        pix.save(str(png))
    except Exception:
        return None
    cmd = [exe, str(png), "stdout", "-l", langs, "--psm", "3"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except Exception:
        return None
    if proc.returncode != 0:
        cmd = [exe, str(png), "stdout", "-l", "eng", "--psm", "3"]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except Exception:
            return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return {"text": proc.stdout.strip(), "image": str(png), "langs": langs}


def choose_ocr_langs():
    exe = shutil.which("tesseract")
    if not exe:
        return "eng"
    try:
        proc = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=20)
        langs = [l.strip() for l in proc.stdout.splitlines() if l.strip() and ":" not in l]
    except Exception:
        langs = []
    if "chi_sim" in langs and "eng" in langs:
        return "eng+chi_sim"
    if "eng" in langs:
        return "eng"
    return "eng"


def extract_authors_affiliations(blocks, body_size):
    """从首页/次页摘要之前的块中启发式提取作者与单位；不确定时返回空列表。"""
    region = []
    for b in blocks:
        if b.get("page", 0) > 2:
            continue
        text = norm_ws(b.get("text"))
        if re.match(r"^(abstract|summary|摘\s*要)\b", text, re.IGNORECASE):
            break
        if b.get("type") in ("body", "heading"):
            region.append(b)

    def looks_like_person_line(text):
        """粗略判断一行是否主要是人名列表，避免把机构/地名碎片当作者。"""
        parts = [p.strip() for p in re.split(r"[,;]|\band\b", text) if p.strip()]
        if not parts:
            return False
        location_re = re.compile(
            r"(China|USA|United States|Singapore|Australia|Japan|Germany|France|UK|"
            r"Jiangsu|Nanjing|Beijing|Shanghai|Clayton|Victoria)", re.IGNORECASE)
        good = 0
        for part in parts:
            if len(part) > 60 or INSTITUTION_RE.search(part) or location_re.search(part):
                continue
            words = part.split()
            if 1 <= len(words) <= 4 and words[0][:1].isupper():
                good += 1
        return good >= max(1, int(len(parts) * 0.5))

    authors = []
    affiliations = []
    for b in region:
        text = norm_ws(b.get("text"))
        if not text or len(text) < 6:
            continue
        if CAPTION_RE.match(text):
            continue
        if INSTITUTION_RE.search(text) or "@" in text:
            if len(text) > 800 and b.get("lines"):
                # 长块（作者+单位混排）按行拆，只保留机构/邮箱行
                for ln in b["lines"]:
                    lt = norm_ws(ln.get("text"))
                    if lt and (INSTITUTION_RE.search(lt) or "@" in lt):
                        affiliations.append(lt)
            else:
                affiliations.append(text)
            continue
        if re.match(r"^(keywords?|关\s*键\s*词|introduction|引\s*言)", text, re.IGNORECASE):
            continue
        if ((text.count(",") >= 1 or re.search(r"\band\b", text, re.IGNORECASE))
                and not text.endswith((".", "。"))
                and looks_like_person_line(text)):
            # 去掉姓名后的上标数字/符号，保留原始顺序
            cleaned = re.sub(r"(?<=\w)[\d\*†‡§¶]+", "", text)
            cleaned = re.sub(r"\s+", " ", cleaned).strip()
            if len(cleaned) >= 4:
                authors.append(cleaned)

    def uniq(items):
        out = []
        seen = set()
        for item in items:
            key = re.sub(r"\s+", " ", item).strip().lower()
            if key and key not in seen:
                seen.add(key)
                out.append(item)
        return out

    return uniq(authors), uniq(affiliations)


def build_document(pdf_path, outdir, ocr_mode="auto", max_pages=None):
    """解析单个 PDF，返回结构化文档 dict。"""
    if fitz is None:
        raise RuntimeError("缺少 PyMuPDF。请安装 pymupdf，或使用平台提供的 pdf-text-tool。")
    pdf_path = str(Path(pdf_path).resolve())
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(pdf_path)
    warnings = []
    if doc.needs_pass:
        if not doc.authenticate(""):
            raise RuntimeError("PDF 已加密，无法在无密码情况下解析")
        warnings.append("PDF 使用空密码解密后读取")
    effective_pages = doc.page_count if not max_pages else min(doc.page_count, int(max_pages))
    if max_pages and doc.page_count > int(max_pages):
        warnings.append("仅解析前 %d 页（共 %d 页）" % (int(max_pages), doc.page_count))
    metadata = {k: v for k, v in (doc.metadata or {}).items() if v}

    raw_pages = extract_raw_pages(doc, max_pages)
    body_size = estimate_body_size(raw_pages)
    running, margin_map = detect_running_margins(raw_pages, body_size)
    ocr_langs = choose_ocr_langs() if ocr_mode != "off" else "eng"

    pages_out = []
    all_blocks_ordered = []
    all_tables = []
    all_figures = []
    all_formulas = []
    total_chars = 0
    ocr_pages = []

    for pg in raw_pages:
        pno = pg["page"]
        page = doc[pno - 1]
        page_h = pg["height"]
        margins = []
        body_blocks = []
        for b in pg["blocks"]:
            entry = next((m for m in margin_map.get(pno, [])
                          if m["raw_index"] == b["raw_index"]), None)
            if is_margin_block(b, body_size, pg["width"], page_h, running, entry):
                margins.append({
                    "text": b["text"],
                    "bbox": b["bbox"],
                    "zone": entry["zone"] if entry else "margin",
                })
                continue
            body_blocks.append(b)

        # OCR 兜底：无文字层 + 有图片
        if ocr_mode != "off" and pg["chars"] < 30 and ocr_mode != "never":
            has_img = False
            try:
                has_img = len(page.get_images(full=True)) > 0
            except Exception:
                pass
            if has_img:
                ocr = ocr_page(page, outdir, pno - 1, ocr_langs)
                if ocr:
                    body_blocks = [{
                        "raw_index": 0,
                        "bbox": [0.0, 0.0, pg["width"], pg["height"]],
                        "lines": [{"text": ocr["text"], "bbox": [0.0, 0.0, pg["width"], pg["height"]]}],
                        "text": ocr["text"],
                        "chars": len(ocr["text"]),
                        "max_size": body_size,
                        "bold_ratio": 0.0,
                    }]
                    pg["text_layer"] = True
                    pg["ocr"] = True
                    ocr_pages.append(pno)
                else:
                    warnings.append("第 %d 页疑似扫描页，但未找到可用的 OCR 工具；该页文本留空并标记" % pno)

        tables = extract_tables(page, pno, body_size)
        all_tables.extend(tables)

        # 表格区域内的文本块不重复进入正文阅读顺序
        table_boxes = [t["bbox"] for t in tables]

        def in_table(b):
            bx = b["bbox"]
            for tb in table_boxes:
                ox = max(0.0, min(bx[2], tb[2]) - max(bx[0], tb[0]))
                oy = max(0.0, min(bx[3], tb[3]) - max(bx[1], tb[1]))
                if ox * oy > 0.6 * max((bx[2] - bx[0]) * (bx[3] - bx[1]), 1):
                    return True
            return False

        body_blocks = [b for b in body_blocks if not in_table(b)]
        ordered = xy_cut_order(body_blocks)

        # 分类段落、合并被块边界切断的正文，然后编号
        for b in ordered:
            b["page"] = pno
            text = norm_ws(b["text"])
            if CAPTION_RE.match(text):
                b["type"] = "caption"
            elif is_heading(b, body_size):
                b["type"] = "heading"
            elif is_formula_line(text):
                b["type"] = "formula"
            else:
                b["type"] = "body"
            if b["max_size"] < body_size * 0.85 and b["bbox"][3] > page_h * 0.8:
                b["type"] = "footnote"
        ordered = merge_adjacent_body(ordered)
        for i, b in enumerate(ordered):
            b["order"] = i
            b["block_id"] = "p%d-b%d" % (pno, i)
        all_blocks_ordered.extend(ordered)

        figures = extract_figures(page, pno, ordered, page_h)
        # 把题注 block_id 修正为已排序后的编号
        cap_map = {}
        for b in ordered:
            if b["type"] == "caption":
                cap_map[norm_ws(b["text"])] = b["block_id"]
        for f in figures:
            if f["caption"] and f["caption"] in cap_map:
                f["caption_block"] = cap_map[f["caption"]]
        # 图片区域内的文字（子图标签等）不应当作章节标题
        fig_boxes = [f["bbox"] for f in figures]
        for b in ordered:
            if b["type"] != "heading":
                continue
            cx = (b["bbox"][0] + b["bbox"][2]) / 2.0
            cy = (b["bbox"][1] + b["bbox"][3]) / 2.0
            for fb in fig_boxes:
                if (fb[0] - 2 <= cx <= fb[2] + 2
                        and fb[1] - 2 <= cy <= fb[3] + 2):
                    b["type"] = "figure_label"
                    break
        all_figures.extend(figures)
        all_formulas.extend(extract_formulas(ordered, pno))

        total_chars += sum(b["chars"] for b in ordered)
        pages_out.append({
            "page": pno,
            "width": pg["width"],
            "height": pg["height"],
            "rotation": pg["rotation"],
            "text_layer": pg["text_layer"],
            "ocr": pg.get("ocr", False),
            "chars": sum(b["chars"] for b in ordered),
            "margins": margins,
            "blocks": [{
                "id": b["block_id"],
                "order": b["order"],
                "type": b["type"],
                "text": b["text"],
                "bbox": b["bbox"],
                "font_size": b["max_size"],
                "bold_ratio": b["bold_ratio"],
                "lines": b["lines"],
                "evidence": {
                    "page": pno,
                    "bbox": b["bbox"],
                    "block_id": b["block_id"],
                    "method": "pymupdf-text" if not b.get("ocr") else "tesseract-ocr",
                },
            } for b in ordered],
            "tables": [t["id"] for t in tables],
            "figures": [f["id"] for f in figures],
        })

    # 表格题注与跨页续表关联
    attach_table_metadata(all_tables, all_blocks_ordered)

    # 章节层级
    heading_blocks = [b for b in all_blocks_ordered if b["type"] == "heading"]
    size_counts = {}
    for b in heading_blocks:
        key = round(b["max_size"] * 2) / 2.0
        size_counts[key] = size_counts.get(key, 0) + 1
    size_ranks = {size: i + 1 for i, size in enumerate(
        sorted(size_counts, reverse=True))}
    sections = []
    current_path = []
    in_references = False
    front_matter_done = False
    for b in all_blocks_ordered:
        if not front_matter_done and b["page"] > 1:
            front_matter_done = True
        if b["type"] == "heading":
            title = norm_ws(b["text"])
            if not front_matter_done:
                if re.match(r"^(abstract|summary|摘\s*要|introduction|1\s+introduction|引\s*言)",
                            title, re.I):
                    front_matter_done = True
                else:
                    b["section_path"] = list(current_path)
                    continue  # 首页摘要之前的标题/作者/单位属于前置信息
            if in_references:
                if re.match(r"^(acknowledg|appendix|supplement|致\s*谢|附\s*录)",
                            title, re.I):
                    in_references = False  # 参考文献区结束
                else:
                    b["section_path"] = list(current_path)
                    continue  # 参考文献条目不是章节
            level = heading_level(b, body_size, size_ranks)
            current_path = current_path[: level - 1] + [title]
            b["section_path"] = list(current_path)
            entries = [(title, level)]
            cm = re.match(r"^(\d+(?:\.\d+)*)\s+(.+?)\s+(\d+(?:\.\d+)*)\s+(.+)$",
                          title)
            if cm and cm.group(3).startswith(cm.group(1) + "."):
                entries = [
                    ("%s %s" % (cm.group(1), cm.group(2)),
                     min(4, cm.group(1).count(".") + 1)),
                    ("%s %s" % (cm.group(3), cm.group(4)),
                     min(4, cm.group(3).count(".") + 1)),
                ]
            for entry_title, entry_level in entries:
                sections.append({
                    "title": entry_title,
                    "level": entry_level,
                    "page": b["page"],
                    "block_id": b["block_id"],
                    "bbox": b["bbox"],
                    "number": (re.match(r"^(\d+(?:\.\d+)*)", entry_title).group(1)
                               if re.match(r"^(\d+(?:\.\d+)*)", entry_title) else None),
                })
            if re.match(r"^(references?|bibliography|参\s*考\s*文\s*献)\s*$", title, re.I):
                in_references = True
        else:
            b["section_path"] = list(current_path)

    # 标题与前置信息（尽力而为，标注置信度）
    title = metadata.get("title") or ""
    title_block = None
    page1_heads = [b for b in all_blocks_ordered
                   if b["page"] == 1 and b["type"] == "heading"]
    if page1_heads:
        largest = max(page1_heads, key=lambda b: b["max_size"])
        if not title or len(norm_ws(largest["text"])) > len(title):
            title = norm_ws(largest["text"])
            title_block = largest["block_id"]
    # 章节列表里不重复收录论文标题
    if title:
        sections = [s for s in sections
                    if not (s["page"] == 1 and norm_ws(s["title"]) == norm_ws(title))]
    abstract = ""
    abstract_block = None
    for i, b in enumerate(all_blocks_ordered):
        if re.match(r"^(abstract|summary|摘\s*要)\b", norm_ws(b["text"]), re.I):
            parts = [re.sub(r"^(abstract|summary|摘\s*要)\b[:：\s]*", "",
                            norm_ws(b["text"]), flags=re.I)]
            abstract_block = b["block_id"]
            for nb in all_blocks_ordered[i + 1:i + 8]:
                if nb["type"] in ("footnote", "caption", "figure_label"):
                    continue  # 脚注/图注不属于摘要正文
                nb_text = norm_ws(nb["text"])
                if nb_text[:1] in "∗*†‡§" or re.match(
                        r"^(these\s+authors\s+contributed|corresponding\s+author)",
                        nb_text, re.I):
                    continue  # 作者脚注/通信作者行不属于摘要正文
                if nb["type"] == "heading" or re.match(
                        r"^(keywords?|关键词|introduction|引言|ccs concepts|acm reference format)\b",
                        nb_text, re.I):
                    break
                parts.append(nb_text)
            abstract = " ".join(p for p in parts if p).strip()
            break
    keywords = []
    for b in all_blocks_ordered[:40]:
        m = re.match(r"^(?:keywords?|关\s*键\s*词)\s*[:：]?\s*(.+)$", norm_ws(b["text"]), re.I)
        if m:
            keywords = [k.strip() for k in re.split(r"[;；,，]\s*", m.group(1)) if k.strip()]
            break

    authors, affiliations = extract_authors_affiliations(all_blocks_ordered, body_size)

    references = []
    ref_heading_idx = None
    for i, b in enumerate(all_blocks_ordered):
        if re.match(r"^(references?|bibliography|参\s*考\s*文\s*献)\s*$",
                    norm_ws(b["text"]), re.I):
            ref_heading_idx = i
            break
    if ref_heading_idx is not None:
        # 只取到下一个一级标题（常见为 Acknowledgments / Appendix）
        tail = []
        for b in all_blocks_ordered[ref_heading_idx + 1:]:
            if (b["type"] == "heading"
                    and re.match(r"^(acknowledg|appendix|supplementary|致\s*谢|附\s*录)",
                                 norm_ws(b["text"]), re.I)):
                break
            tail.append(b)
        references = split_references(tail, -1)

    # 文本覆盖检查
    low_text_pages = [p["page"] for p in pages_out if p["chars"] < 30]
    if low_text_pages:
        warnings.append("以下页面文本量极少，可能为扫描页或图片页：%s" % low_text_pages)

    result = {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "pdf_structure", "version": TOOL_VERSION},
        "source": {
            "path": pdf_path,
            "sha256": sha256_file(pdf_path),
            "bytes": Path(pdf_path).stat().st_size,
            "pages": doc.page_count,
            "pages_parsed": effective_pages,
            "metadata": metadata,
        },
        "document": {
            "title": title,
            "title_block": title_block,
            "abstract": abstract,
            "abstract_block": abstract_block,
            "keywords": keywords,
            "authors": authors,
            "affiliations": affiliations,
            "authors_method": "heuristic-first-pages" if authors else None,
            "affiliations_method": "heuristic-first-pages" if affiliations else None,
            "authors_confidence": 0.6 if authors else 0.0,
            "affiliations_confidence": 0.5 if affiliations else 0.0,
            "body_font_size": body_size,
            "sections": sections,
            "references": references,
            "reference_count": len(references),
        },
        "pages": pages_out,
        "tables": all_tables,
        "figures": all_figures,
        "formulas": all_formulas,
        "coverage": {
            "pages": len(pages_out),
            "pages_with_text": len([p for p in pages_out if p["chars"] >= 30]),
            "ocr_pages": ocr_pages,
            "low_text_pages": low_text_pages,
            "total_chars": total_chars,
            "tables": len(all_tables),
            "figures": len(all_figures),
            "formulas": len(all_formulas),
            "sections": len(sections),
            "references": len(references),
        },
        "warnings": warnings,
    }
    return result


def render_markdown(doc):
    """把结构化结果渲染成便于 Agent 阅读的 Markdown（含页码与 block_id）。"""
    lines = []
    src = doc["source"]
    meta = src.get("metadata", {})
    lines.append("# %s" % (doc["document"].get("title") or Path(src["path"]).stem))
    lines.append("")
    lines.append("> 来源：`%s`  " % src["path"])
    lines.append("> 页数：%d（已解析 %d） | 字号基准：%.1fpt | SHA-256：`%s`  "
                 % (src["pages"], src["pages_parsed"],
                    doc["document"].get("body_font_size", 0), src["sha256"]))
    if meta.get("author"):
        lines.append("> 元数据作者：%s  " % meta["author"])
    lines.append("")
    sections = doc["document"].get("sections", [])
    if sections:
        lines.append("## 章节结构")
        for s in sections:
            indent = "  " * max(0, s["level"] - 1)
            lines.append("%s- [%s] %s（第 %d 页，`%s`）"
                         % (indent, "L%d" % s["level"], s["title"], s["page"], s["block_id"]))
        lines.append("")
    if doc["document"].get("abstract"):
        lines.append("## 摘要（原文）")
        lines.append(doc["document"]["abstract"])
        lines.append("")
    for pg in doc["pages"]:
        lines.append("## 第 %d 页" % pg["page"])
        lines.append("")
        if pg.get("margins"):
            margin_txt = "；".join("%s: %s" % (m["zone"], norm_ws(m["text"]))
                                   for m in pg["margins"] if m["text"])[:500]
            if margin_txt:
                lines.append("<!-- 页眉/页脚（已从正文剔除）：%s -->" % margin_txt)
        if not pg["blocks"]:
            lines.append("（本页未提取到可排序的正文块）")
            lines.append("")
            continue
        for b in pg["blocks"]:
            tag = b["type"]
            lines.append("<!-- block:%s type:%s bbox:%s -->" % (b["id"], tag, b["bbox"]))
            if tag == "heading":
                lines.append("### %s" % norm_ws(b["text"]))
            elif tag == "caption":
                lines.append("**%s**" % norm_ws(b["text"]))
            elif tag == "footnote":
                lines.append("> %s" % norm_ws(b["text"]))
            else:
                lines.append(norm_ws(b["text"]))
            lines.append("")
    if doc["tables"]:
        lines.append("## 表格")
        for t in doc["tables"]:
            lines.append("")
            lines.append("### `%s`（第 %d 页）" % (t["id"], t["page"]))
            if t.get("caption"):
                lines.append("题注：%s" % t["caption"])
            if t.get("continued_from"):
                lines.append("（续表：接 `%s`）" % t["continued_from"])
            lines.append("")
            lines.append(t["markdown"])
            lines.append("")
    if doc["figures"]:
        lines.append("## 图与题注")
        for f in doc["figures"]:
            lines.append("- `%s`（第 %d 页，bbox=%s）：%s"
                         % (f["id"], f["page"], f["bbox"], f.get("caption") or "（无题注）"))
        lines.append("")
    if doc["formulas"]:
        lines.append("## 公式（按编号）")
        for f in doc["formulas"]:
            lines.append("- `%s` 公式 (%s)：%s  （第 %d 页，bbox=%s）"
                         % (f["id"], f["number"], f["text"], f["page"], f["bbox"]))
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


def parse_one(pdf_path, outdir, ocr_mode="auto", max_pages=None):
    """解析一个 PDF 并写盘，返回 (doc, 路径字典)。"""
    doc = build_document(pdf_path, outdir, ocr_mode=ocr_mode, max_pages=max_pages)
    stem = Path(pdf_path).stem
    outdir = Path(outdir)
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
        "coverage": doc["coverage"],
        "warnings": doc["warnings"],
        "title": doc["document"]["title"],
    }
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    return doc, {"parse_json": str(json_path), "parse_md": str(md_path),
                 "report": str(report_path)}


def main():
    parser = argparse.ArgumentParser(
        description="科研 PDF 结构化解析：正文、章节、表格、图注、公式、参考文献 + 页码证据")
    parser.add_argument("inputs", nargs="+", help="PDF 路径（可多个）")
    parser.add_argument("--out", required=True, help="输出目录")
    parser.add_argument("--ocr", choices=["auto", "off"], default="auto",
                        help="auto=扫描页尝试 Tesseract；off=不 OCR")
    parser.add_argument("--max-pages", type=int, default=0,
                        help="最多解析页数（0=全部）")
    parser.add_argument("--quiet", action="store_true", help="只输出 JSON 汇总")
    args = parser.parse_args()
    if fitz is None:
        print(json.dumps({"ok": False, "error": "缺少 PyMuPDF（pymupdf/fitz）"},
                         ensure_ascii=False, indent=1))
        return 2
    results = []
    for pdf in args.inputs:
        try:
            doc, paths = parse_one(pdf, args.out, ocr_mode=args.ocr,
                                   max_pages=args.max_pages or None)
            results.append({
                "ok": True,
                "input": pdf,
                "outputs": paths,
                "coverage": doc["coverage"],
                "title": doc["document"]["title"],
                "warnings": doc["warnings"],
            })
        except Exception as exc:
            results.append({"ok": False, "input": pdf, "error": str(exc)})
    print(json.dumps({"ok": all(r["ok"] for r in results), "results": results},
                     ensure_ascii=False, indent=1))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
