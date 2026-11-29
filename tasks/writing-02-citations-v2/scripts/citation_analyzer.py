#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
引用与参考文献分析器（v2，确定性自动填充的核心）。

相对 v1 的关键变化：
1. 文献库解析扩展：BibTeX（花括号配平）/ RIS / EndNote(.enw) / PubMed(.nbib)
   / 纯文本文献表；每条保留真实 raw 原文与 source_file，证据可回查。
2. 去重 v2：三级判据 + “作者+年+卷期页相同”判据（可发现中英文题名不同的同一文献），
   1-based 输入序号报告；保留字段最完整的条目；0.6–0.8 仅列为人工复核候选。
3. 编号 v2：区分印刷编号（PDF）与文献库顺序编号；按引用首次出现顺序重排；
   给出 old→new 重编号提案；去重后同步提示。
4. 一致性 v2：在 v1 基础上新增 incomplete_entry（字段缺口汇总）、
   doi_format_invalid、target_style_mismatch、numbering_after_dedup。
5. 自动生成 verification（离线核验报告）、verification_notes、deduplication_decision；
   DOI 真实性未联网核验会明确写明，不编造。
6. 引用样式转换：数字制 ↔ 著者-出版年（保守：仅当标记可完全解析时替换，
   未解析标记保留并计数），用于生成 manuscript_converted.md。

输出 report 中每条结论都带 page + block_id + quote（或 source_file + raw）。
依赖：纯标准库；解析 PDF 需要 pdf_structure.py + PyMuPDF。
"""

import argparse
import csv
import io
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import styles as styles_mod

TOOL_VERSION = "2.0.0"
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
DOI_FULL_RE = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Za-z0-9]+$")
DECLARED_DOI_RE = re.compile(
    r"(?:doi\s*[:：]?\s*|https?://(?:dx\.)?doi\.org/)(10\.\S+)", re.I)
YEAR_RE = re.compile(r"(?:19|20)\d{2}[a-z]?")
REF_HEADING_RE = re.compile(
    r"^(references?|bibliography|参\s*考\s*文\s*献|文献列表)\s*[:：]?\s*$",
    re.IGNORECASE)
NUM_CITE_RE = re.compile(r"\[([\d]{1,3}(?:\s*[,，;；]\s*[\d]{1,3})*"
                         r"(?:\s*[–—\-]\s*[\d]{1,3}(?:\s*[,，;；]\s*[\d]{1,3})*)*)\]")
NUM_PREFIX_EXCLUDE_RE = re.compile(
    r"(fig(?:ure)?s?\.?|table|eq(?:uation)?s?\.?|algorithm|section|chapter|"
    r"appendix|ref(?:erences)?\.?|equation|formula|式|图|表|节|章|公式|文献|附录|"
    r"algorithm|algorithms)\s*$", re.IGNORECASE)

PAREN_GROUP_RE = re.compile(r"[\(\（]([^\(\)（）]{3,160})[\)）]")
AY_ITEM_RE = re.compile(
    r"([A-Z一-鿿][A-Za-z'’\-·一-鿿]{1,40}"
    r"(?:\s+(?:and|&)\s+[A-Z一-鿿][A-Za-z'’\-·一-鿿]{1,40})?"
    r"(?:\s+et\s+al\.?)?(?:\s+等)?)\s*[,，]\s*((?:19|20)\d{2}[a-z]?)")
NARR_CITE_RE = re.compile(
    r"([A-Z][A-Za-z'’\-]{1,30}(?:\s+(?:and|&)\s+[A-Z][A-Za-z'’\-]{1,30})?"
    r"(?:\s+et\s+al\.?)?)\s*[\(\（]\s*((?:19|20)\d{2}[a-z]?)\s*[\)）]")
NARR_PREFIX_EXCLUDE_RE = re.compile(
    r"(fig(?:ure)?s?\.?|table|eq(?:uation)?s?\.?|section|chapter|appendix|"
    r"algorithm|图|表|式|节|章|附录|"
    r"according\s+to|see|cf\.?|e\.?g\.?|i\.?e\.?)\s*$", re.IGNORECASE)

JOURNAL_HINTS = [
    "journal", "j.", "proceedings", "proc.", "transactions", "trans.",
    "conference", "conf.", "symposium", "workshop", "review", "reviews",
    "letters", "letter", "annals", "acta", "bulletin", "arxiv", "biorxiv",
    "medrxiv", "preprint", "magazine", "quarterly", "nature", "science",
    "cell", "ieee", "acm", "society", "association", "press", "publisher",
    "computing", "computer science", "procedia", "intelligence", "methods",
    "engineering",
]
VOL_ISSUE_PAGES_RE = re.compile(
    r"\b(\d{1,3})\s*\((\d{1,3})\)\s*[:：]\s*([\d]+(?:[\-–—][\d]+)?)")
ACM_VOL_RE = re.compile(
    r"\b(\d{1,3})\s*,\s*(\d{1,3})\s*\((\d{4})\)\s*,\s*([\d]+(?:[\-–—][\d]+)?)")
ACM_VOL2_RE = re.compile(
    r"\b(\d{1,3})\s*\((\d{4})\)\s*,\s*([\d]+(?:[\-–—][\d]+)?)")
VOL_PP_RE = re.compile(
    r"\bvol\.?\s*(\d{1,3})\b(?:[,\s]*(?:no\.?\s*(\d{1,3})\b)?[,\s]*"
    r"(?:pp?\.?\s*)?([\d]+(?:[\-–—][\d]+)?))?", re.IGNORECASE)
ARXIV_RE = re.compile(r"\barxiv[:\s]*([\d]{4}\.[\d]{4,6}(?:v\d+)?)", re.IGNORECASE)
CJK_RE = re.compile(r"[一-鿿]")

# 目标样式表达（用于从题面定位“目标样式”，避免题面泛泛列举三种样式时误判）
TARGET_PATTERNS = [
    r"(?:目标(?:样式|格式|规范)|输出(?:样式|格式)|target\s+(?:style|format)|"
    r"引用(?:样式|格式)|reference\s+style|format(?:ted)?\s+(?:in|as|to)|"
    r"convert(?:ed)?\s+(?:in)?to|转(?:换|成|为)|统一(?:为|成)|按|采用|使用|"
    r"遵循|符合)[^\n。；;]{0,40}",
]


# ---------------------------------------------------------------- 基础工具

def norm_ws(text):
    if not text:
        return ""
    text = unicodedata.normalize("NFC", str(text))
    return re.sub(r"\s+", " ", text).strip()


def sentence_window(text, start, end, radius=180):
    """截取包含 [start,end) 的句子窗口（原文子串，供 quote 使用）。"""
    s = start
    while s > 0 and start - s < radius and text[s - 1] not in ".!?。！？;；\n":
        s -= 1
    e = end
    while e < len(text) and e - end < radius and text[e] not in ".!?。！？\n":
        e += 1
    if e < len(text) and text[e] in ".!?。！？":
        e += 1
    return text[s:e].strip()


def parse_marker_numbers(inner):
    """'1,3-5, 7' -> [1,3,4,5,7]；无法解析返回 []。"""
    nums = []
    for part in re.split(r"[,，;；]", inner):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,3})\s*[–—\-]\s*(\d{1,3})", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 1 <= a <= b <= 999:
                nums.extend(range(a, b + 1))
            continue
        if part.isdigit() and 1 <= int(part) <= 999:
            nums.append(int(part))
    return nums


def clean_doi(value):
    if not value:
        return ""
    v = str(value).strip()
    v = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi\s*[:：]?\s*)", "", v,
               flags=re.I)
    return v.rstrip(".,;)]}").strip()


def is_valid_doi(value):
    return bool(DOI_FULL_RE.match(clean_doi(value)))


def _norm_title_key(t):
    s = unicodedata.normalize("NFC", (t or "").lower())
    s = re.sub(r"[\W_]+", "", s, flags=re.UNICODE)
    return s


def _title_tokens(t):
    return set(re.findall(r"[\w一-鿿]+", (t or "").lower()))


# ---------------------------------------------------------------- 正文引用提取

def collect_citable_blocks(doc):
    """收集正文可引用块（body/caption/footnote），跳过参考文献区（遇任何标题结束）。"""
    ref_block_ids = set()
    for r in doc.get("document", {}).get("references") or []:
        if r.get("block_id"):
            ref_block_ids.add(r["block_id"])
    blocks = []
    in_refs = False
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            text = norm_ws(b.get("text"))
            if not text:
                continue
            if b.get("type") == "heading":
                if REF_HEADING_RE.match(text):
                    in_refs = True
                    continue
                if in_refs:
                    in_refs = False
                continue
            if in_refs or b.get("id") in ref_block_ids:
                continue
            if b.get("type") in ("body", "caption", "footnote"):
                bb = dict(b)
                bb["block_id"] = b.get("block_id") or b.get("id")
                bb["page"] = b.get("page") or pg.get("page")
                blocks.append(bb)
    return blocks


def text_to_blocks(text, source="manuscript", page=1):
    """纯文本稿件 → 伪块列表（段落为块，供同一套提取逻辑使用）。"""
    blocks = []
    for i, para in enumerate(re.split(r"\n\s*\n", text or "")):
        t = norm_ws(para)
        if not t:
            continue
        blocks.append({"text": t, "page": page, "block_id": None,
                       "source": source, "paragraph": i + 1,
                       "superscripts": []})
    return blocks


def extract_intext_citations(blocks):
    """从块列表提取正文引用标记。返回统一结构的列表。"""
    out = []
    for b in blocks:
        text = b.get("text") or ""
        bid = b.get("block_id") or b.get("id")
        page = b.get("page")
        src = b.get("source") or "pdf"
        block_cites = []

        # 1) 方括号数字引用
        for m in NUM_CITE_RE.finditer(text):
            inner = m.group(1)
            before = text[max(0, m.start() - 16):m.start()]
            if NUM_PREFIX_EXCLUDE_RE.search(before):
                continue
            if re.search(r"(^|[,，;；\s])0([,，;；\s]|$)", inner):
                continue
            nums = parse_marker_numbers(inner)
            if not nums:
                continue
            block_cites.append({
                "kind": "numeric", "marker": m.group(0), "numbers": nums,
                "page": page, "block_id": bid, "source": src,
                "position": m.start(),
                "block_order": b.get("order", b.get("paragraph", 0)),
                "at_paragraph_end": False,
                "sentence": sentence_window(text, m.start(), m.end()),
                "confidence": 0.9,
            })

        # 2) 括号著者-出版年
        for gm in PAREN_GROUP_RE.finditer(text):
            content = gm.group(1)
            items = []
            ok = True
            for piece in re.split(r"[;；]", content):
                piece = piece.strip().lstrip("（(").rstrip(")）")
                if not piece:
                    continue
                if piece.lower().startswith(("see ", "cf.", "e.g.", "i.e.")):
                    piece = re.sub(r"^(see\s+|cf\.?\s*|e\.g\.?\s*|i\.e\.?\s*)",
                                   "", piece, flags=re.I)
                m = AY_ITEM_RE.search(piece)
                if m and norm_ws(m.group(0)) == norm_ws(piece.strip(",.")):
                    items.append({"author": m.group(1).strip(),
                                  "year": m.group(2)})
                else:
                    ok = False
                    break
            if ok and items:
                block_cites.append({
                    "kind": "author_year", "marker": gm.group(0),
                    "numbers": [], "items": items,
                    "page": page, "block_id": bid, "source": src,
                    "position": gm.start(),
                    "block_order": b.get("order", b.get("paragraph", 0)),
                    "at_paragraph_end": False,
                    "sentence": sentence_window(text, gm.start(), gm.end()),
                    "confidence": 0.8,
                })

        # 3) 叙述式引用 Smith (2020)
        for m in NARR_CITE_RE.finditer(text):
            before = text[max(0, m.start() - 16):m.start()]
            if NARR_PREFIX_EXCLUDE_RE.search(before):
                continue
            name = m.group(1).strip()
            if name.lower() in ("this", "these", "that", "those", "there",
                                "then", "first", "second", "third", "next"):
                continue
            block_cites.append({
                "kind": "narrative", "marker": m.group(0), "numbers": [],
                "items": [{"author": name, "year": m.group(2)}],
                "page": page, "block_id": bid, "source": src,
                "position": m.start(),
                "block_order": b.get("order", b.get("paragraph", 0)),
                "at_paragraph_end": False,
                "sentence": sentence_window(text, m.start(), m.end()),
                "confidence": 0.6,
            })

        # 4) 上标数字（PDF 排版标记位，去重后作为候选）
        sups = b.get("superscripts") or []
        if sups:
            joined = re.sub(r"[\[\]（）()\s]+", "", "".join(sups))
            if joined and re.fullmatch(r"[\d,，;；\-–—]+", joined):
                nums = parse_marker_numbers(joined)
                if nums:
                    for chunk in re.findall(r"\d{1,3}", joined):
                        pos = text.find(chunk)
                        if pos < 0:
                            continue
                        block_cites.append({
                            "kind": "superscript", "marker": "^%s" % chunk,
                            "numbers": [int(chunk)],
                            "page": page, "block_id": bid, "source": src,
                            "position": pos,
                            "block_order": b.get("order", b.get("paragraph", 0)),
                            "at_paragraph_end": False,
                            "sentence": sentence_window(text, pos,
                                                       pos + len(chunk)),
                            "confidence": 0.5,
                        })

        for c in block_cites:
            c["at_paragraph_end"] = c["position"] >= max(0, len(text) - 60)
        # 同一块内按字符位置排序，保证“首次出现顺序”与阅读顺序一致
        block_cites.sort(key=lambda c: c.get("position", 0))
        out.extend(block_cites)
    return out


# ---------------------------------------------------------------- 文献库解析

def _clean_author_token(x):
    x = re.sub(r"[{}~\"]", " ", x)
    return re.sub(r"\s+", " ", x).strip()


def _find_matching_brace(text, start):
    """从 text[start]=='{' 开始，返回配对的 '}' 下标；失败返回 -1。"""
    depth = 0
    i = start
    while i < len(text):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _parse_bib_fields(body):
    """解析 BibTeX 字段体：支持 {..}、".."、裸值；返回 dict。"""
    fields = {}
    i = 0
    n = len(body)
    while i < n:
        m = re.compile(r"([A-Za-z][\w\-]*)\s*=\s*").search(body, i)
        if not m:
            break
        key = m.group(1).lower()
        i = m.end()
        if i >= n:
            break
        if body[i] == "{":
            end = _find_matching_brace(body, i)
            if end < 0:
                break
            value = body[i + 1:end]
            i = end + 1
        elif body[i] == '"':
            j = i + 1
            buf = []
            while j < n:
                if body[j] == '"' and body[j - 1] != "\\":
                    break
                buf.append(body[j])
                j += 1
            value = "".join(buf)
            i = j + 1
        else:
            j = body.find(",", i)
            if j < 0:
                j = n
            value = body[i:j]
            i = j
        fields[key] = " ".join(str(value).split())
    return fields


def _bib_type(typ, fields):
    typ = (typ or "").lower()
    mapping = {"inproceedings": "conference", "proceedings": "conference",
               "conference": "conference", "book": "book",
               "incollection": "book", "phdthesis": "thesis",
               "mastersthesis": "thesis", "techreport": "report",
               "report": "report", "misc": "other", "article": "journal",
               "online": "web", "www": "web", "unpublished": "preprint"}
    if typ == "misc":
        if fields.get("eprint") or fields.get("archiveprefix") \
                or "arxiv" in (fields.get("journal") or "").lower():
            return "preprint"
    return mapping.get(typ, "other")


def parse_bibtex(text, source_file=None):
    """BibTeX 解析 v2：花括号配平，保留真实 raw 原文与来源文件。"""
    entries = []
    rx = re.compile(r"@(\w+)\s*\{")
    pos = 0
    while True:
        m = rx.search(text or "", pos)
        if not m:
            break
        if m.group(1).lower() in ("string", "comment", "preamble"):
            open_idx = m.end() - 1
            close_idx = _find_matching_brace(text, open_idx)
            if close_idx < 0:
                break
            pos = close_idx + 1
            continue
        open_idx = m.end() - 1
        close_idx = _find_matching_brace(text, open_idx)
        if close_idx < 0:
            break
        raw = text[m.start():close_idx + 1]
        body = text[open_idx + 1:close_idx]
        key = ""
        km = re.match(r"\s*([^,\s]+)\s*,", body)
        if km:
            key = km.group(1).strip()
            body = body[km.end():]
        fields = _parse_bib_fields(body)
        authors = [_clean_author_token(a) for a in
                   re.split(r"\s+and\s+", fields.get("author", ""))
                   if a.strip()]
        journal = (fields.get("journal") or fields.get("booktitle")
                   or fields.get("publisher") or "")
        if fields.get("eprint") and not journal:
            journal = "arXiv preprint arXiv:%s" % fields["eprint"].strip()
        pages = fields.get("pages") or ""
        pages = pages.replace("--", "–")
        pages = re.sub(r"(?<=\d)-(?=\d)", "–", pages) or None
        entry = {
            "bibkey": key, "source": "bibtex", "source_file": source_file,
            "authors": authors, "year": fields.get("year"),
            "title": _clean_author_token(fields.get("title", "")),
            "journal": _clean_author_token(journal),
            "volume": fields.get("volume"), "issue": fields.get("number"),
            "pages": pages,
            "doi": (clean_doi(fields.get("doi"))
                    if is_valid_doi(fields.get("doi")) else ""),
            "doi_declared": fields.get("doi"),
            "type": _bib_type(m.group(1), fields),
            "raw": raw,
        }
        if fields.get("eprint") and "arxiv" in str(fields.get("eprint")).lower():
            entry["arxiv_id"] = fields.get("eprint")
        entries.append(entry)
        pos = close_idx + 1
    return entries


def parse_ris(text, source_file=None):
    """RIS 解析 v2：按 'ER  -' 分记录，保留 raw 与来源文件。"""
    entries = []
    chunks = re.split(r"(?m)^ER\s*-\s*$", text or "")
    for chunk in chunks:
        fields = {}
        for line in chunk.splitlines():
            m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line)
            if m:
                fields.setdefault(m.group(1), []).append(m.group(2).strip())
        if not fields:
            continue

        def one(tag):
            vals = fields.get(tag) or []
            return vals[0] if vals else ""

        pages = ("%s-%s" % (one("SP"), one("EP"))).strip("-")
        pages = re.sub(r"(?<=\d)-(?=\d)", "–", pages) or None
        typ_map = {"JOUR": "journal", "JFULL": "journal", "CONF": "conference",
                   "CPAPER": "conference", "BOOK": "book", "THES": "thesis",
                   "ELEC": "web", "WEB": "web", "RPRT": "report",
                   "UNPB": "preprint"}
        raw = chunk.strip()
        entries.append({
            "bibkey": one("ID") or one("AN"), "source": "ris",
            "source_file": source_file,
            "authors": [a.strip() for a in (fields.get("AU") or fields.get("A1")
                                            or [])],
            "year": one("PY") or one("Y1"), "title": one("TI") or one("T1"),
            "journal": one("T2") or one("JO") or one("JF") or one("J2"),
            "volume": one("VL"), "issue": one("IS"), "pages": pages,
            "doi": (clean_doi(one("DO")) if is_valid_doi(one("DO")) else ""),
            "doi_declared": one("DO"),
            "type": typ_map.get(one("TY"), "other"),
            "raw": raw if raw.startswith("TY") else "TY  - %s\n%s"
                   % (one("TY"), raw),
        })
    return entries


def parse_enw(text, source_file=None):
    """EndNote 导出（.enw）：%0 记录，%A/%T/%J/%D/%V/%N/%P/%R 等标签。"""
    entries = []
    chunks = re.split(r"(?m)^(?=%0\s)", text or "")
    type_map = {"journal article": "journal", "conference proceedings": "conference",
                "conference paper": "conference", "book": "book",
                "book section": "book", "thesis": "thesis",
                "web page": "web", "report": "report",
                "preprint": "preprint", "generic": "other"}
    for chunk in chunks:
        if not chunk.strip():
            continue
        tags = {}
        for line in chunk.splitlines():
            m = re.match(r"^%(\w)\s+(.*)$", line)
            if m:
                tags.setdefault(m.group(1).upper(), []).append(m.group(2).strip())
        if not tags:
            continue

        def one(tag):
            vals = tags.get(tag) or []
            return vals[0] if vals else ""

        pages = re.sub(r"(?<=\d)-(?=\d)", "–", one("P")) or None
        typ = type_map.get(one("0").lower(), "other")
        if "preprint" in one("0").lower() or "arxiv" in one("J").lower():
            typ = "preprint"
        entries.append({
            "bibkey": one("F") or one("K"), "source": "enw",
            "source_file": source_file,
            "authors": [a for a in (tags.get("A") or []) if a],
            "year": one("D"), "title": one("T"),
            "journal": one("J") or one("B") or one("I"),
            "volume": one("V"),
            "issue": one("N"), "pages": pages,
            "doi": (clean_doi(one("R")) if is_valid_doi(one("R")) else ""),
            "doi_declared": one("R"),
            "type": typ, "raw": chunk.strip(),
        })
    return entries


def parse_nbib(text, source_file=None):
    """PubMed .nbib：PMID- 记录，AU/TI/JT/DP/VI/IP/PG/LID 等标签。"""
    entries = []
    chunks = re.split(r"\n\s*\n(?=PMID-)", text or "")
    type_map = {"journal article": "journal", "review": "journal",
                "conference paper": "conference", "book": "book",
                "thesis": "thesis", "preprint": "preprint"}
    for chunk in chunks:
        if not chunk.strip():
            continue
        tags = {}
        for line in chunk.splitlines():
            m = re.match(r"^([A-Z]{2,4})\s*-\s?(.*)$", line)
            if m:
                tags.setdefault(m.group(1), []).append(m.group(2).strip())
        if not tags:
            continue

        def one(tag):
            vals = tags.get(tag) or []
            return vals[0] if vals else ""

        doi = ""
        for lid in (tags.get("LID") or []) + (tags.get("AID") or []):
            dm = re.search(r"(10\.\S+)\s*\[doi\]", lid, re.I)
            if dm:
                doi = clean_doi(dm.group(1))
                break
        if not doi:
            dm = DOI_RE.search(" ".join(tags.get("AID") or []))
            doi = clean_doi(dm.group(0)) if dm else ""
        pages = re.sub(r"(?<=\d)-(?=\d)", "–", one("PG")) or None
        entries.append({
            "bibkey": one("PMID"), "source": "nbib",
            "source_file": source_file,
            "authors": [a for a in (tags.get("AU") or []) if a],
            "year": (re.search(r"(?:19|20)\d{2}", one("DP")) or
                     re.match(r"", "")).group(0) if one("DP") else None,
            "title": one("TI"), "journal": one("JT") or one("TA"),
            "volume": one("VI"), "issue": one("IP"), "pages": pages,
            "doi": doi if is_valid_doi(doi) else "",
            "doi_declared": doi or None,
            "type": type_map.get(one("PT").lower(), "journal"),
            "raw": chunk.strip(),
        })
    return entries


def looks_like_refworks(text):
    """RefWorks/CNKI 标签式导出：RT/A1/T1/JF/YR 等行。"""
    head = (text or "")[:6000]
    return (len(re.findall(r"(?m)^RT\s+\S", head)) >= 1
            and len(re.findall(r"(?m)^(?:T1|TI)\s+\S", head)) >= 1)


def parse_refworks(text, source_file=None):
    """RefWorks / CNKI 标签式文献表（RT/A1/T1/JF/YR/VO/IS/SP/EP/DO）。"""
    entries = []
    chunks = re.split(r"\n\s*\n", text or "")
    type_map = {"journal article": "journal", "journal": "journal",
                "conference proceedings": "conference",
                "conference paper": "conference", "book": "book",
                "thesis": "thesis", "report": "report",
                "web page": "web", "preprint": "preprint"}
    for chunk in chunks:
        tags = {}
        for line in chunk.splitlines():
            m = re.match(r"^([A-Z][A-Z0-9])\s+(.*)$", line)
            if m:
                tags.setdefault(m.group(1), []).append(m.group(2).strip())
        if not tags:
            continue

        def one(tag):
            vals = tags.get(tag) or []
            return vals[0] if vals else ""

        title = one("T1") or one("TI")
        doi_raw = one("DO") or one("DOI")
        if not title and not doi_raw:
            continue
        pages = ("%s-%s" % (one("SP"), one("EP"))).strip("-")
        pages = re.sub(r"(?<=\d)-(?=\d)", "–", pages) or None
        authors = []
        for tag in ("A1", "A2", "A3", "A4", "AU"):
            for a in tags.get(tag) or []:
                authors.extend(x.strip() for x in re.split(r"[;；]", a)
                               if x.strip())
        entries.append({
            "bibkey": one("ID") or one("SR"),
            "source": "refworks", "source_file": source_file,
            "authors": authors,
            "year": (re.search(r"(?:19|20)\d{2}", one("YR") or one("PY")) or
                     re.match(r"", "")).group(0)
                    if (one("YR") or one("PY")) else None,
            "title": title, "journal": one("JF") or one("JO") or one("T2"),
            "volume": one("VO") or None, "issue": one("IS") or None,
            "pages": pages,
            "doi": (clean_doi(doi_raw) if is_valid_doi(doi_raw) else ""),
            "doi_declared": doi_raw or None,
            "type": type_map.get(one("RT").lower(), "journal"),
            "raw": chunk.strip(),
        })
    return entries


def parse_endnote_xml(text, source_file=None):
    """EndNote XML 导出：<record> 下的 author/title/secondary-title/year/..."""
    if "<record" not in (text or ""):
        return []
    try:
        root = ET.fromstring(text)
    except Exception:
        return []

    def local(tag):
        return tag.split("}")[-1].lower() if isinstance(tag, str) else ""

    def find_text(node, names):
        for child in node.iter():
            if local(child.tag) in names and (child.text or "").strip():
                return child.text.strip()
        return ""

    type_map = {"journal article": "journal", "conference paper": "conference",
                "conference proceedings": "conference", "book": "book",
                "book section": "book", "thesis": "thesis",
                "report": "report", "web page": "web",
                "preprint": "preprint", "generic": "other"}
    raw_records = re.findall(r"<(?:\w+:)?record\b.*?</(?:\w+:)?record>",
                             text or "", re.S)
    out = []
    for rec in root.iter():
        if local(rec.tag) != "record":
            continue
        authors = []
        for child in rec.iter():
            if local(child.tag) == "author" and (child.text or "").strip():
                authors.append(child.text.strip())
        title = find_text(rec, {"title"})
        journal = find_text(rec, {"secondary-title", "full-title",
                                  "periodical"})
        year = find_text(rec, {"year"})
        pages = find_text(rec, {"pages"})
        doi_raw = find_text(rec, {"doi", "electronic-resource-num"})
        ref_type = ""
        for child in rec.iter():
            if local(child.tag) == "ref-type":
                ref_type = child.attrib.get("name", "")
                break
        if not title and not doi_raw:
            continue
        out.append({
            "bibkey": find_text(rec, {"rec-number", "accession-num"}),
            "source": "endnote_xml", "source_file": source_file,
            "authors": authors, "year": year or None, "title": title,
            "journal": journal,
            "volume": find_text(rec, {"volume"}) or None,
            "issue": find_text(rec, {"number"}) or None,
            "pages": (re.sub(r"(?<=\d)-(?=\d)", "–", pages)
                      if pages else None),
            "doi": (clean_doi(doi_raw) if is_valid_doi(doi_raw) else ""),
            "doi_declared": doi_raw or None,
            "type": type_map.get(ref_type.lower(), "journal"),
            "raw": (raw_records[len(out)].strip()
                    if len(out) < len(raw_records)
                    else ET.tostring(rec, encoding="unicode"))[:4000],
        })
    return out


def parse_csv(text, source_file=None):
    """CSV/TSV 文献表：按常见表头映射到内部字段（Crossref/EndNote/CNKI 导出）。"""
    sample = (text or "")[:8192]
    if not sample.strip():
        return []
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except Exception:
        dialect = csv.excel
    try:
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    except Exception:
        return []
    if not reader.fieldnames:
        return []

    def norm(k):
        return re.sub(r"[\s_\-]+", "", str(k).strip().lower().lstrip("\ufeff"))

    aliases = {
        "authors": ("author", "authors", "authorlist", "作者"),
        "title": ("title", "ti", "题名", "标题", "篇名"),
        "journal": ("journal", "source", "publication", "publicationtitle",
                    "venue", "刊名", "期刊", "来源", "期刊名称"),
        "year": ("year", "date", "publicationyear", "py", "年", "年份",
                 "出版年"),
        "volume": ("volume", "vol", "卷"),
        "issue": ("issue", "number", "no", "期"),
        "pages": ("pages", "page", "sp", "页码", "页", "起止页"),
        "doi": ("doi", "数字对象标识符"),
        "type": ("type", "documenttype", "类型", "文献类型"),
    }
    col = {}
    for field, names in aliases.items():
        for original in reader.fieldnames:
            if norm(original) in names or any(norm(original).startswith(n)
                                              for n in names):
                col[field] = original
                break
    if "title" not in col and "doi" not in col:
        return []
    type_map = {"journal article": "journal", "journal": "journal",
                "conference": "conference", "book": "book",
                "thesis": "thesis", "preprint": "preprint", "web": "web",
                "期刊": "journal", "会议": "conference", "图书": "book",
                "学位论文": "thesis"}
    out = []
    lines = (text or "").splitlines()
    for i, row in enumerate(reader):
        def cell(field):
            key = col.get(field)
            return (row.get(key) or "").strip() if key else ""

        authors_raw = cell("authors")
        authors = [a.strip() for a in re.split(r";|\s+and\s+|，", authors_raw)
                   if a.strip()]
        title = cell("title")
        doi_raw = cell("doi")
        if not title and not doi_raw:
            continue
        # 证据用原始 CSV 行（可通过 source_file 回查），而不是重排后的 JSON
        line_no = getattr(reader, "line_num", 0)
        raw = (lines[line_no - 1].strip()
               if 0 < line_no <= len(lines) else
               json.dumps({k: v for k, v in row.items() if v},
                          ensure_ascii=False))
        out.append({
            "bibkey": "csv-%d" % (len(out) + 1), "source": "csv",
            "source_file": source_file, "authors": authors,
            "year": (re.search(r"(?:19|20)\d{2}", cell("year")) or
                     re.match(r"", "")).group(0) if cell("year") else None,
            "title": title, "journal": cell("journal"),
            "volume": cell("volume") or None, "issue": cell("issue") or None,
            "pages": re.sub(r"(?<=\d)-(?=\d)", "–", cell("pages")) or None,
            "doi": (clean_doi(doi_raw) if is_valid_doi(doi_raw) else ""),
            "doi_declared": doi_raw or None,
            "type": type_map.get(cell("type").lower(), "journal"),
            "raw": raw,
        })
    return out


def split_plain_reference_text(text):
    """把纯文本文献表拆成 [{text, printed_number}]（编号制或空行分段）。"""
    lines = (text or "").splitlines()
    entries = []
    current = None

    def flush():
        nonlocal current
        if current and current.get("text", "").strip():
            entries.append(current)
        current = None

    for line in lines:
        s = line.strip()
        if not s:
            flush()
            continue
        m = (re.match(r"^\[(\d{1,3})\]\s+(.+)", s)
             or re.match(r"^(\d{1,3})[\.\)、]\s+(.+)", s))
        if m:
            flush()
            current = {"text": m.group(2).strip(),
                       "printed_number": int(m.group(1))}
        elif current is not None:
            current["text"] = (current["text"] + " " + s).strip()
        else:
            current = {"text": s, "printed_number": None}
    flush()
    if len(entries) <= 1:
        paras = [p.strip() for p in re.split(r"\n\s*\n", text or "")
                 if p.strip()]
        if len(paras) > 1:
            entries = [{"text": p, "printed_number": None} for p in paras]
    return entries


def parse_plain_reference_file(text, source_file=None):
    """纯文本文献表 → 结构化条目（调用 parse_reference_entry 做字段解析）。"""
    out = []
    for i, item in enumerate(split_plain_reference_text(text)):
        e = parse_reference_entry(item.get("text", ""), index=i + 1,
                                  source="text",
                                  printed_number=item.get("printed_number"))
        e["source_file"] = source_file
        out.append(e)
    return out


# ---------------------------------------------------------------- 条目字段解析

def _strip_vol_pages(tail):
    """从期刊串末尾剥离卷(期):页 与 vol/no/pp，返回 (journal, vol, issue, pages)。"""
    vol = issue = pages = None
    m = ACM_VOL_RE.search(tail) or ACM_VOL2_RE.search(tail) \
        or VOL_ISSUE_PAGES_RE.search(tail)
    if m:
        if m.re is ACM_VOL_RE:
            vol, issue, pages = m.group(1), m.group(2), m.group(4)
        elif m.re is ACM_VOL2_RE:
            vol, pages = m.group(1), m.group(3)
        else:
            vol, issue, pages = m.group(1), m.group(2), m.group(3)
        tail = tail[:m.start()] + tail[m.end():]
    m = VOL_PP_RE.search(tail)
    if m:
        vol = vol or m.group(1)
        issue = issue or m.group(2)
        pages = pages or m.group(3)
        tail = tail[:m.start()] + tail[m.end():]
    return tail.strip(" .,;:"), vol, issue, pages


def _infer_type(journal, raw_low):
    if re.search(r"arxiv|biorxiv|medrxiv|preprint", journal or "", re.I):
        return "preprint"
    if re.search(r"proceedings|conference|symposium|workshop", journal or "",
                 re.I):
        return "conference"
    if re.search(r"thesis|dissertation", raw_low):
        return "thesis"
    if re.search(r"tech(?:nical)?\s*report|report\s*no", raw_low):
        return "report"
    if re.search(r"http", raw_low) and not re.search(r"doi", raw_low):
        return "web"
    if re.search(r"book|press|publisher|edition|editor", journal or "", re.I):
        return "book"
    return "journal"


def parse_english_entry(t, entry):
    """英文条目启发式解析：作者/年/标题/期刊/卷期页/DOI。"""
    ym = YEAR_RE.search(t)
    if ym:
        entry["year"] = ym.group(0)
        author_part = t[:ym.start()].strip(" .,;:\"“”")
        rest = t[ym.end():].strip(" .,;:")
    else:
        author_part = t.strip(" .,;:\"“”")
        rest = ""
    authors = []
    org_done = False
    if author_part:
        # 机构作者（“IDP Authors”“SciMDR Authors”等）：保留完整机构名，不拆成缩写
        org = re.match(r"^(.{2,80}?\b(?:Authors?|Consortium|Group|Team|"
                       r"Collaboration))\s*(?:[,，]\s*(.*))?$", author_part,
                       re.I)
        if org and len(org.group(1).split()) <= 8:
            authors = [org.group(1).strip()]
            rest_authors = org.group(2) or ""
            if rest_authors:
                authors += [x.strip() for x in re.split(r"[,，]",
                                                          rest_authors)
                            if x.strip()]
            org_done = True
            if not rest:
                entry["authors"] = [a.rstrip(",") for a in authors]
                entry["author_confidence"] = 0.8
                entry["title"] = ""
                entry["journal"] = ""
                entry["type"] = entry.get("type") or "journal"
                return entry
        if not org_done:
            segs = re.findall(
                r"[A-Z][A-Za-z'’\-]{1,40},\s+(?:[A-Z]\.\s*){1,3}",
                author_part)
            joined = "".join(segs)
            if segs and len(joined) >= 0.5 * len(author_part):
                authors = [s.strip() for s in segs]
            else:
                m = re.match(r"^([A-Z]{2,}(?:\s+[A-Z]){0,3}"
                             r"(?:\s*[,，]\s*[A-Z]{2,}(?:\s+[A-Z]){0,3}){0,9})",
                             author_part)
                if m:
                    authors = [x.strip() for x in re.split(r"[,，]", m.group(1))
                               if x.strip()]
                else:
                    parts = [x.strip() for x in re.split(r"[,，]", author_part)]
                    authors = [re.sub(r"^(?:and|&)\s+", "", p).strip()
                               for p in parts if p.strip()][:12]
    entry["authors"] = [a.rstrip(",") for a in authors]
    entry["author_confidence"] = (0.8 if org_done else
                                 0.9 if authors else 0.0)

    title = None
    journal = None
    if rest:
        arx = ARXIV_RE.search(rest)
        if arx:
            jstart = rest.lower().find("arxiv")
            title = rest[:jstart].strip(" .,\"“”") or None
            journal = "arXiv preprint arXiv:%s" % arx.group(1)
            entry["arxiv_id"] = arx.group(1)
        else:
            rest2 = re.sub(r"^in\s*[:：]?\s*", "", rest, flags=re.I)
            vm = ACM_VOL_RE.search(rest2) or ACM_VOL2_RE.search(rest2) \
                or VOL_ISSUE_PAGES_RE.search(rest2)
            if vm:
                before = rest2[:vm.start()].rstrip(" .,")
                if vm.re is ACM_VOL_RE:
                    entry["volume"], entry["issue"], entry["pages"] = (
                        vm.group(1), vm.group(2), vm.group(4))
                elif vm.re is ACM_VOL2_RE:
                    entry["volume"], entry["pages"] = vm.group(1), vm.group(3)
                else:
                    entry["volume"], entry["issue"], entry["pages"] = (
                        vm.group(1), vm.group(2), vm.group(3))
                m2 = re.search(r"[.．]\s+([^.．]+)$", before)
                if m2:
                    journal = m2.group(1).strip(" .,")
                    title = before[:m2.start()].strip(" .,\"'“”") or None
                else:
                    journal = before.strip(" .,") or None
            else:
                best = None
                for hint in JOURNAL_HINTS:
                    for hm in re.finditer(r"\b%s\b" % re.escape(hint), rest2,
                                          re.I):
                        if hm.start() < 12:
                            continue
                        if best is None or hm.start() < best.start():
                            best = hm
                if best:
                    title = rest2[:best.start()].strip(" .,\"'“”") or None
                    title = re.sub(r"\bIn\s*$", "", title).strip(" .,") or None
                    journal_tail = rest2[best.start():].strip()
                    journal_tail = re.sub(
                        r"(?:doi\s*[:：]?\s*10\.|https?\s*[:：]?\s*//)\S+$",
                        "", journal_tail, flags=re.I)
                    journal, vol, issue, pages = _strip_vol_pages(journal_tail)
                    entry["volume"] = entry.get("volume") or vol
                    entry["issue"] = entry.get("issue") or issue
                    entry["pages"] = entry.get("pages") or pages
                else:
                    title = rest.strip(" .,\"'“”")[:400] or None
    entry["title"] = (entry.get("title") or title or "").strip(" .,\"'“”")
    entry["journal"] = (entry.get("journal") or journal or "").strip(" .,")
    if not entry.get("volume"):
        _, vol, issue, pages = _strip_vol_pages(t)
        entry["volume"] = vol
        entry["issue"] = issue
        entry["pages"] = pages
    entry["type"] = entry.get("type") or _infer_type(entry["journal"] or "",
                                                     t.lower())
    return entry


def parse_gbt_english_entry(t, entry):
    """GB/T 7714 英文条目：Author A, Author B. Title[J]. Journal, Year, Vol(Issue): pages.

    与 APA/ACM 不同，GB/T 的年份位于题名与刊名之后，不能沿用“年份前是作者”的假设。
    """
    tag = re.search(r"\[(J|C|M|D|R|EB/OL|J/OL|Z)\]", t)
    if not tag:
        return None
    head = t[:tag.start()].strip()
    m = re.match(r"^(.*?)[.．]\s+(.+)$", head)
    if m:
        author_part, title = m.group(1).strip(), m.group(2).strip()
    else:
        author_part, title = "", head
    authors = []
    for piece in re.split(r"[,，]", author_part):
        piece = piece.strip().strip(".")
        if not piece:
            continue
        if re.fullmatch(r"(?:et\s*al|等)", piece, re.I):
            continue
        if re.search(r"[A-Za-z一-鿿]", piece):
            authors.append(piece)
    entry["authors"] = authors[:20]
    entry["author_confidence"] = 0.85 if authors else 0.0
    entry["title"] = title.strip(" .")
    entry["type"] = {"J": "journal", "C": "conference", "M": "book",
                     "D": "thesis", "R": "report", "EB/OL": "web",
                     "J/OL": "journal", "Z": "other"}.get(tag.group(1),
                                                          "journal")
    after = t[tag.end():].lstrip(" .:：")
    ym = re.search(r"(?:19|20)\d{2}", after)
    if ym:
        entry["year"] = ym.group(0)
        journal = after[:ym.start()].strip(" .,:：")
        journal = re.sub(r"^//\s*", "", journal).strip()
        entry["journal"] = journal
    vm = re.search(r"(\d{1,3})\s*(?:\((\d{1,3})\))?\s*[:：]\s*"
                   r"(\d+(?:[\-–—]\d+)?)", after)
    if vm:
        entry["volume"], entry["issue"], entry["pages"] = (
            vm.group(1), vm.group(2), vm.group(3))
    else:
        _, vol, issue, pages = _strip_vol_pages(after)
        entry["volume"] = entry.get("volume") or vol
        entry["issue"] = entry.get("issue") or issue
        entry["pages"] = entry.get("pages") or pages
    if entry.get("pages"):
        entry["pages"] = re.sub(r"(?<=\d)-(?=\d)", "–", entry["pages"])
    return entry


def parse_cjk_entry(t, entry):
    """中文条目（GB/T 7714 常见形态）：作者. 题名[J]. 刊名, 年, 卷(期): 页."""
    m = re.match(r"^([一-鿿·]{2,}(?:[，,]\s*[一-鿿·]{2,}){0,9})[.．]",
                 t)
    if m:
        entry["authors"] = [x.strip() for x in re.split(r"[，,]", m.group(1))
                            if x.strip()]
        rest = t[m.end():]
    else:
        rest = t
    ym = YEAR_RE.search(rest)
    if ym and not entry.get("year"):
        entry["year"] = ym.group(0)
    tag = re.search(r"\[(J|C|M|D|R|EB/OL|J/OL|Z)\]", rest)
    if tag:
        entry["title"] = (entry.get("title")
                          or rest[:tag.start()].strip(" .,:：")[:400])
        after = rest[tag.end():].strip(" .,:：")
        entry["type"] = {"J": "journal", "C": "conference", "M": "book",
                         "D": "thesis", "R": "report", "EB/OL": "web",
                         "J/OL": "journal", "Z": "other"}.get(
                             tag.group(1), "other")
    else:
        entry["title"] = (entry.get("title") or rest.strip(" .,:：")[:400])
        after = ""
    gb = re.search(r"《(.+?)》", after)
    if gb:
        entry["journal"] = entry.get("journal") or gb.group(1)
    elif after:
        m2 = re.search(r"(?:19|20)\d{2}", after)
        if m2:
            entry["journal"] = (entry.get("journal")
                                or after[:m2.start()].strip(" .,:：")[:200])
    if not entry.get("volume"):
        _, vol, issue, pages = _strip_vol_pages(t)
        entry["volume"] = vol
        entry["issue"] = issue
        entry["pages"] = pages
    entry["type"] = entry.get("type") or "journal"
    entry["author_confidence"] = 0.7 if entry.get("authors") else 0.0
    return entry


def parse_reference_entry(raw, index=None, page=None, block_id=None,
                          source="pdf", printed_number=None):
    """把一条参考文献原始文本解析成结构化条目（尽力而为，带置信度）。"""
    t = norm_ws(raw) or ""
    t = re.sub(r"^\[\d{1,3}\]\s*", "", t)
    t = re.sub(r"^\d{1,3}[\.\)]\s+", "", t)
    dm = DOI_RE.search(t)
    declared = DECLARED_DOI_RE.search(t)
    entry = {
        "index": index, "page": page, "block_id": block_id, "source": source,
        "printed_number": printed_number,
        "doi": clean_doi(dm.group(0)) if dm else "",
        "doi_declared": clean_doi(declared.group(1)) if declared else "",
        "authors": [], "year": None, "title": "", "journal": "",
        "volume": None, "issue": None, "pages": None, "type": "journal",
        "raw": t, "confidence": {},
    }
    cjk_chars = len(CJK_RE.findall(t))
    if cjk_chars > 0 and cjk_chars / max(len(t), 1) > 0.25:
        entry = parse_cjk_entry(t, entry)
    else:
        gbt = parse_gbt_english_entry(t, entry) if re.search(
            r"\[(?:J|C|M|D|R|EB/OL|J/OL|Z)\]", t) else None
        entry = gbt if gbt is not None else parse_english_entry(t, entry)
    if not entry.get("doi") and entry.get("doi_declared") \
            and is_valid_doi(entry["doi_declared"]):
        entry["doi"] = clean_doi(entry["doi_declared"])
    if entry.get("pages"):
        entry["pages"] = re.sub(r"(?<=\d)-(?=\d)", "–", str(entry["pages"]))
    entry["confidence"] = {
        "authors": entry.get("author_confidence", 0.0),
        "title": 0.7 if entry.get("title") else 0.0,
        "journal": 0.7 if entry.get("journal") else 0.0,
        "doi": 1.0 if entry.get("doi") else 0.0,
    }
    entry.pop("author_confidence", None)
    return entry


# ---------------------------------------------------------------- 去重

def _first_surname(e):
    """取第一作者的姓：'Surname, F. M.' 取逗号前；'F. M. Surname' 取末词。"""
    if not e.get("authors"):
        return None
    a = e["authors"][0].strip()
    if not a:
        return None
    if "," in a:
        m = re.match(r"^([A-Za-z'’\-]+)", a)
    else:
        toks = [t for t in a.split() if t]
        m = re.match(r"^([A-Za-z'’\-]+)$", toks[-1]) if toks else None
    return m.group(1).lower() if m else a.lower()


def _entry_completeness(e):
    score = 0
    if e.get("title"):
        score += 2
    if e.get("authors"):
        score += 2
    if e.get("year"):
        score += 1
    if e.get("journal"):
        score += 1
    for k in ("volume", "issue", "pages"):
        if e.get(k):
            score += 1
    if e.get("doi"):
        score += 1
    return score


def _norm_doi(doi):
    return re.sub(r"\s+", "", (doi or "").lower()).rstrip(".,;)]")


def same_work(a, b):
    """判断两条目是否为同一文献；返回 (reason, confidence) 或 (None, 0)。"""
    da, db = _norm_doi(a.get("doi")), _norm_doi(b.get("doi"))
    if da and db and da == db:
        return "doi_equal", 1.0
    ta, tb = _norm_title_key(a.get("title")), _norm_title_key(b.get("title"))
    if ta and tb and len(ta) >= 12 and ta == tb:
        return "title_equal", 0.95
    # 中英文题名不同，但作者+年+卷期页完全一致：同一文献的不同语种记录
    sa, sb = _first_surname(a), _first_surname(b)
    if (a.get("year") and a.get("year") == b.get("year")
            and a.get("volume") and a.get("volume") == b.get("volume")
            and a.get("pages") and a.get("pages") == b.get("pages")):
        if sa and sb and sa == sb:
            return "author_year_volume_pages", 0.9
        cjk_a = bool(CJK_RE.search(a.get("title") or ""))
        cjk_b = bool(CJK_RE.search(b.get("title") or ""))
        if cjk_a != cjk_b:
            return "cross_language_volume_pages", 0.85
    if (a.get("year") and a.get("year") == b.get("year") and sa and sa == sb
            and ta and tb):
        toks_a, toks_b = _title_tokens(ta), _title_tokens(tb)
        if toks_a and toks_b:
            jac = len(toks_a & toks_b) / len(toks_a | toks_b)
            if jac >= 0.8:
                return "author_year_title_similar(Jaccard=%.2f)" % jac, 0.7
    return None, 0


def dedup_entries(entries):
    """三级+判据去重；返回 (final_entries, dedup_report)。

    v2：每个输入条目带 1-based 输入序号（input_index）；合并组保留信息最完整的条目；
    merge_groups 同时记录 keep_input / merged_inputs。
    """
    n = len(entries)
    for i, e in enumerate(entries):
        e["input_index"] = i + 1
    used = set()
    groups = []      # [{"members": [input_index...], "reasons": {...}}]
    for i in range(n):
        if i in used:
            continue
        group = [i]
        used.add(i)
        reasons = {}
        for j in range(i + 1, n):
            if j in used:
                continue
            reason, conf = same_work(entries[i], entries[j])
            if reason:
                group.append(j)
                used.add(j)
                reasons[j] = (reason, conf)
        if len(group) > 1:
            groups.append({"members": group, "reasons": reasons})

    # 选择保留条目：组内字段最完整者；同分取输入序最前
    keeper_of = {}       # input index -> keeper input index
    final_entries = []
    merge_groups = []
    for g in groups:
        members = g["members"]
        keeper_idx = max(members, key=lambda idx: (
            _entry_completeness(entries[idx]), -idx))
        keeper = entries[keeper_idx]
        merged_inputs = [entries[idx]["input_index"] for idx in members
                         if idx != keeper_idx]
        for idx in members:
            keeper_of[idx] = keeper_idx
        reason_items = []
        merged_raws = []
        for idx in members:
            if idx == keeper_idx:
                continue
            reason, conf = g["reasons"][idx]
            reason_items.append({
                "merged_input": entries[idx]["input_index"],
                "reason": reason,
                "confidence": conf,
                "merged_raw": (entries[idx].get("raw") or "")[:200],
                "merged_doi": entries[idx].get("doi"),
                "merged_source_file": entries[idx].get("source_file"),
            })
            merged_raws.append((entries[idx].get("raw") or "")[:200])
        merge_groups.append({
            "keep_input": keeper.get("input_index"),
            "merged_inputs": merged_inputs,
            "reason": reason_items[0]["reason"],
            "reasons": reason_items,
            "confidence": min(r["confidence"] for r in reason_items),
            "evidence": {
                "keep_raw": (keeper.get("raw") or "")[:200],
                "keep_doi": keeper.get("doi"),
                "keep_source_file": keeper.get("source_file"),
                "merged_raws": merged_raws,
            },
        })
        keeper["merged_from"] = merged_inputs
        keeper["merge_reasons"] = sorted(set(
            r["reason"] for r in reason_items))
        # 被合并条目的印刷编号仍可能出现在正文中，映射到保留条目
        aliases = []
        for idx in members:
            if idx == keeper_idx:
                continue
            pn = entries[idx].get("printed_number")
            if pn is not None:
                aliases.append(pn)
        if aliases:
            keeper["number_aliases"] = sorted(set(aliases))
        keeper["status"] = "merged"
        final_entries.append(keeper)
    for i, e in enumerate(entries):
        if i not in keeper_of:
            final_entries.append(e)
    # 保持稳定的输入序（按保留条目的最小输入序号）
    final_entries.sort(key=lambda e: min(
        [e.get("input_index", 0)] + list(e.get("merged_from") or [])))

    # 人工复核候选：相似度 0.6–0.8 的未合并对
    review = []
    for i in range(n):
        for j in range(i + 1, n):
            if keeper_of.get(i, i) == keeper_of.get(j, j):
                continue
            if (_first_surname(entries[i]) == _first_surname(entries[j])
                    and entries[i].get("year")
                    and entries[i].get("year") == entries[j].get("year")):
                ta = _norm_title_key(entries[i].get("title"))
                tb = _norm_title_key(entries[j].get("title"))
                if ta and tb:
                    toks_a, toks_b = _title_tokens(ta), _title_tokens(tb)
                    if toks_a and toks_b:
                        jac = len(toks_a & toks_b) / len(toks_a | toks_b)
                        if 0.6 <= jac < 0.8:
                            review.append({
                                "entry_a_input": entries[i].get("input_index"),
                                "entry_b_input": entries[j].get("input_index"),
                                "jaccard": round(jac, 2),
                                "title_a": (entries[i].get("title") or "")[:80],
                                "title_b": (entries[j].get("title") or "")[:80],
                            })
    report = {
        "input_count": n,
        "output_count": len(final_entries),
        "merge_groups": merge_groups,
        "review_candidates": review,
        "rules": [
            "doi_equal：DOI 归一化后相同（置信 1.0）",
            "title_equal：标题归一化后相同且长度≥12（置信 0.95）",
            "author_year_volume_pages：第一作者姓+年份+卷+页相同（置信 0.9，"
            "用于中英文题名不同的同一文献）",
            "author_year_title_similar：第一作者姓+年份相同且标题词元 "
            "Jaccard≥0.8（置信 0.7）",
        ],
        "note": "判据可解释可复核；Jaccard 0.6–0.8 的疑似重复只列入 "
                "review_candidates，不自动合并，避免误合并同名作者的不同文献。",
    }
    return final_entries, report


# ---------------------------------------------------------------- 编号与排序

def _assign_source_numbers(entries):
    """给条目分配“稿件引用编号”：
    - PDF 文献表有印刷编号时用印刷编号；
    - 否则用文献库（去重后）列表顺序。
    """
    printed = [e.get("printed_number") for e in entries
               if e.get("printed_number") is not None]
    printed_any = bool(printed)
    used = set(printed)  # 先占住全部印刷编号，避免缺失编号的条目撞号
    for pos, e in enumerate(entries, start=1):
        if printed_any and e.get("printed_number") is not None:
            e["source_number"] = e["printed_number"]
            used.add(e["printed_number"])
        else:
            num = pos
            while num in used:
                num += 1
            e["source_number"] = num
            used.add(num)
    return printed_any


def _entry_keys(entries):
    """(第一作者姓小写, 年份) → [条目对象...]；同时登记 APA 后缀年份。"""
    keys = {}
    for e in entries:
        s = _first_surname(e)
        y = str(e.get("year") or "")
        ys = y + str(e.get("year_suffix") or "")
        if s and y:
            keys.setdefault((s, y), []).append(e)
        if s and ys and ys != y:
            keys.setdefault((s, ys), []).append(e)
    return keys


def _number_map(entries):
    """source_number / 合并别名 → 条目（被合并条目的印刷编号映射到保留条目）。"""
    out = {}
    for e in entries:
        if e.get("source_number") is not None:
            out[e["source_number"]] = e
    for e in entries:
        for alias in e.get("number_aliases") or []:
            out.setdefault(alias, e)
    return out


def first_use_order(intext, entries):
    """按正文出现顺序返回去重后的条目对象列表（数字制与著者-年都支持）。"""
    by_number = _number_map(entries)
    keys = _entry_keys(entries)
    ordered = []
    seen = set()

    def add(e):
        if e is None:
            return
        key = id(e)
        if key not in seen:
            seen.add(key)
            ordered.append(e)

    for c in intext:
        if c["kind"] in ("numeric", "superscript"):
            for n in c.get("numbers") or []:
                add(by_number.get(n))
        else:
            for it in c.get("items") or []:
                surname = (it.get("author") or "").split()[0].lower()
                hits = keys.get((surname, it.get("year"))) or []
                if len(hits) == 1:
                    add(hits[0])
    return ordered


def _first_author_identity(e):
    """第一作者身份键：(姓小写, 名首字母串)，用于 APA 同年消歧。"""
    authors = e.get("authors") or []
    if not authors:
        return ("", "")
    p = styles_mod._split_author(authors[0])
    if not p:
        return (str(authors[0]).lower(), "")
    surname, initials = p
    return ((surname or "").lower(), "".join(initials or []))


def assign_year_suffixes(entries, style):
    """APA 同年消歧：

    - 同一第一作者（姓+名首字母）同年的多条文献：按文献表顺序加 a/b/c 后缀；
    - 同姓同年但第一作者不同的文献：不加后缀，正文引用加名首字母（Z. Li 等），
      避免把不同作者误标成同一文献的 a/b 版本。
    """
    if styles_mod.normalize_style(style) != "apa":
        return
    groups = {}
    for e in entries:
        key = (_first_surname(e), str(e.get("year") or ""))
        groups.setdefault(key, []).append(e)
    for (surname, year), es in groups.items():
        if not surname or not year or len(es) < 2:
            continue
        subgroups = {}
        for e in es:
            subgroups.setdefault(_first_author_identity(e), []).append(e)
        if len(subgroups) == 1:
            for i, e in enumerate(es):
                e["year_suffix"] = (chr(ord("a") + i) if i < 26
                                    else str(i + 1))
        else:
            for ident, sg in subgroups.items():
                if len(sg) > 1:
                    for i, e in enumerate(sg):
                        e["year_suffix"] = (chr(ord("a") + i) if i < 26
                                            else str(i + 1))
                for e in sg:
                    e["needs_initials"] = True


def _list_is_alphabetical(entries):
    """文献表是否按第一作者姓字母序排列（ACM/APA 常见）。"""
    stop = {"authors", "a", "an", "the", "and", "et", "al", "consortium",
            "contribution", "author"}
    surnames = []
    for e in entries:
        s = _first_surname(e)
        if s and " " not in s and s not in stop:
            surnames.append(s)
    if len(surnames) < 3:
        return False
    return all(surnames[i] <= surnames[i + 1] for i in range(len(surnames) - 1))


def order_entries(entries, style, intext, printed_any, alphabetical=False):
    """按目标样式排序并赋最终编号；返回 (ordered, renumbering_proposal)。

    - APA：按第一作者字母序（不编号重排）；
    - 数字制且有印刷编号：保持文献表顺序（印刷编号顺序）；
    - 数字制、印刷编号且文献表为字母序（ACM 常见）：保持字母序，不强制改为
      首次出现顺序（否则会破坏 ACM 的编号约定）；
    - 数字制且无印刷编号：按正文首次出现顺序，未引用条目按原顺序追加。
    """
    style = styles_mod.normalize_style(style) or "ieee"
    if style == "apa":
        ordered = sorted(entries, key=styles_mod.sort_key_apa)
    elif printed_any:
        ordered = sorted(entries, key=lambda e: (
            e.get("printed_number") if e.get("printed_number") is not None
            else 10 ** 6, e.get("input_index") or 0))
    else:
        first = first_use_order(intext, entries)
        first_ids = set(id(e) for e in first)
        ordered = first + [e for e in entries if id(e) not in first_ids]
    proposal = {}
    if printed_any:
        # 印刷编号是稿件的权威编号：保留原编号，只把被合并条目的编号映射到保留条目
        for e in ordered:
            e["index"] = e.get("source_number")
        if style in ("ieee", "gbt7714"):
            for e in ordered:
                for alias in e.get("number_aliases") or []:
                    proposal[alias] = e["index"]
    else:
        for idx, e in enumerate(ordered, start=1):
            e["index"] = idx
        if style in ("ieee", "gbt7714"):
            for e in ordered:
                old = e.get("source_number")
                if old is not None and old != e["index"]:
                    proposal[old] = e["index"]
    # 给合并组补上保留条目的最终编号
    for e in ordered:
        e.pop("_final_index", None)
    return ordered, (proposal or None)


def renumber_report_merge_groups(dedup, entries):
    """把去重报告中的输入序号映射为最终编号，便于人类阅读。"""
    by_input = {e.get("input_index"): e for e in entries}
    for g in dedup.get("merge_groups") or []:
        keep = by_input.get(g.get("keep_input"))
        g["keep_index"] = keep.get("index") if keep else None
        # 被合并条目不再出现在最终文献表中，用输入序号标注更清楚
        g["merged_labels"] = ["输入条目 %s" % inp
                              for inp in (g.get("merged_inputs") or [])]
    for rc in dedup.get("review_candidates") or []:
        a = by_input.get(rc.get("entry_a_input"))
        b = by_input.get(rc.get("entry_b_input"))
        rc["entry_a_index"] = a.get("index") if a else None
        rc["entry_b_index"] = b.get("index") if b else None
    return dedup


# ---------------------------------------------------------------- 样式判定

def _styles_in_text(text):
    hits = {}
    for key, patterns in styles_mod.STYLE_HINTS.items():
        cnt = 0
        for pat in patterns:
            cnt += len(re.findall(pat, text or "", re.IGNORECASE))
        if cnt:
            hits[key] = cnt
    return hits


def _style_from_target_expression(text):
    for pat in TARGET_PATTERNS:
        for m in re.finditer(pat, text or "", re.IGNORECASE):
            seg = (text or "")[m.start():m.end() + 40]
            hits = _styles_in_text(seg)
            if hits:
                return max(hits, key=hits.get)
    return None


def _iter_case_values(obj, keys, depth=0, path=""):
    """递归查找 case.json 中指定键的值（跳过 output_contract 子树）。"""
    if depth > 4:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("output_contract", "outputContract", "output_schema",
                     "outputSchema", "required_outputs", "requiredOutputs",
                     "fields", "properties"):
                continue
            if k in keys:
                if isinstance(v, str) and v.strip():
                    yield path + "/" + k, v
                elif isinstance(v, dict):
                    found = False
                    for vk in ("name", "value", "style", "format"):
                        if isinstance(v.get(vk), str) and v[vk].strip():
                            yield path + "/" + k + "/" + vk, v[vk]
                            found = True
                            break
                    if not found:
                        yield from _iter_case_values(v, keys, depth + 1,
                                                     path + "/" + str(k))
                elif isinstance(v, list):
                    found = False
                    for item in v:
                        if isinstance(item, str) and item.strip():
                            yield path + "/" + k, item
                            found = True
                            break
                    if not found:
                        yield from _iter_case_values(v, keys, depth + 1,
                                                     path + "/" + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _iter_case_values(v, keys, depth + 1,
                                         path + "/%d" % i)


def detect_style(case=None, task_text=None):
    """从 case.json / task.md 检测目标样式；返回 (style_key, reasons)。

    优先级：case 结构化字段 > 题面“目标样式”表达 > 题面仅出现一种样式 > 无。
    题面泛泛列举多种样式（如系统题面同时提 GB/T 与 APA）时不作判定，
    交给文献表/正文形态推断，避免把目标样式判错。
    """
    reasons = []
    if case:
        keys = ("citation_style", "target_style", "reference_style",
                "citation_format", "target_format", "output_style",
                "reference_format", "style")
        for path, val in _iter_case_values(case, keys):
            s = styles_mod.normalize_style(val)
            if s:
                return s, ["case 字段 %s=%r" % (path, val)]
    texts = [task_text or ""]
    if case:
        for path, val in _iter_case_values(
                case, ("task", "instruction", "instructions", "prompt",
                       "requirement", "requirements")):
            if len(val) >= 20:
                texts.append(val)
    for text in texts:
        s = _style_from_target_expression(text)
        if s:
            return s, ["题面目标样式表达命中 %s" % s]
    for text in texts:
        hits = _styles_in_text(text)
        if len(hits) == 1:
            s = next(iter(hits))
            return s, ["题面仅出现一种样式关键词 %s" % s]
    reasons.append("题面/案例未给出唯一目标样式，按文献表与正文形态推断")
    return None, reasons


def infer_style(entries, intext):
    """无显式目标样式时，按正文引用形态 + 文献表特征推断。"""
    n_num = len([c for c in intext if c["kind"] in ("numeric", "superscript")])
    n_ay = len([c for c in intext if c["kind"] in ("author_year", "narrative")])
    if n_ay > n_num:
        return "apa", ["正文以著者-出版年引用为主"]
    if entries:
        cjk = any(CJK_RE.search((e.get("title") or "") + (e.get("journal") or ""))
                  for e in entries)
        gb_tag = any(re.search(r"\[(?:J|C|M|D|R|EB/OL|Z)\]", e.get("raw") or "")
                     for e in entries)
        gb_author = any(re.match(r"^[A-Z]{2,}(?:\s+[A-Z]){0,3}\s*[,，]",
                                 (e.get("authors") or [""])[0] or "")
                        for e in entries)
        if cjk or gb_tag or gb_author:
            return "gbt7714", ["文献表呈 GB/T 7714 特征（中文/类型标识/大写姓）"]
    if n_num:
        return "ieee", ["正文为顺序编码制且文献表无 GB/T 特征"]
    return "ieee", ["默认按 IEEE 顺序编码制输出"]


def infer_manuscript_kind(intext):
    n_num = len([c for c in intext if c["kind"] in ("numeric", "superscript")])
    n_ay = len([c for c in intext if c["kind"] in ("author_year", "narrative")])
    if n_num and n_ay:
        return "mixed"
    if n_ay:
        return "author_year"
    if n_num:
        return "numeric"
    return "none"


# ---------------------------------------------------------------- 一致性检查

def _entry_quote(e):
    return (e.get("raw") or "")[:200]


def check_consistency(intext, entries, dedup_report, style, printed_any,
                      renumber=None):
    """正文引用 ↔ 文献表一致性检查，返回 issues 列表。"""
    issues = []
    seq = 0
    by_number = _number_map(entries)
    n_entries = len(entries)

    def add(typ, severity, page, block_id, quote, detail, suggestion,
            marker=None, source_file=None, entry_index=None):
        nonlocal seq
        seq += 1
        issues.append({
            "id": "iss-%02d" % seq, "type": typ, "severity": severity,
            "page": page, "block_id": block_id,
            "source_file": source_file,
            "entry_index": entry_index,
            "quote": (quote or "")[:200], "detail": detail,
            "suggestion": suggestion, "marker": marker,
        })

    numeric = [c for c in intext if c["kind"] in ("numeric", "superscript")]
    ay = [c for c in intext if c["kind"] in ("author_year", "narrative")]
    style_key = styles_mod.normalize_style(style) or "ieee"

    # 样式混用
    if numeric and ay:
        add("mixed_citation_styles", "warning",
            ay[0]["page"], ay[0]["block_id"], ay[0]["sentence"],
            "正文同时出现顺序编码（%d 处）与著者-出版年（%d 处）引用，目标样式为 %s"
            % (len(numeric), len(ay), style_key),
            "统一为一种引用制式；切换时同步更新正文标记与文献表排序。",
            marker=ay[0]["marker"], source_file=ay[0].get("source"))
    elif style_key == "apa" and numeric and not ay:
        add("target_style_mismatch", "warning",
            numeric[0]["page"], numeric[0]["block_id"], numeric[0]["sentence"],
            "目标样式为 APA（著者-出版年），但正文使用顺序编码 [n]（%d 处）"
            % len(numeric),
            "按 citation_map 转换为 (Author, Year)，或确认目标样式是否为顺序编码制。",
            marker=numeric[0]["marker"], source_file=numeric[0].get("source"))
    elif style_key in ("ieee", "gbt7714") and ay and not numeric:
        add("target_style_mismatch", "warning",
            ay[0]["page"], ay[0]["block_id"], ay[0]["sentence"],
            "目标样式为顺序编码制（%s），但正文使用著者-出版年引用（%d 处）"
            % (style_key, len(ay)),
            "按 citation_map 转换为 [n] 并同步文献表编号。",
            marker=ay[0]["marker"], source_file=ay[0].get("source"))

    # 数字制检查
    cited = set()
    for c in numeric:
        for num in c["numbers"]:
            cited.add(num)
            target = by_number.get(num)
            if target is not None and target.get("source_number") is not None:
                cited.add(target["source_number"])
    if numeric:
        for c in numeric:
            for num in c["numbers"]:
                if num not in by_number:
                    add("missing_reference", "error", c["page"], c["block_id"],
                        c["sentence"],
                        "正文引用 [%d]，但文献表中找不到对应条目（共 %d 条）"
                        % (num, n_entries),
                        "补入对应文献并重排编号，或修正正文编号。",
                        marker=c["marker"], source_file=c.get("source"))
        uncited = [e for e in entries
                   if e.get("source_number") not in cited]
        if uncited:
            e0 = uncited[0]
            add("uncited_reference", "warning", e0.get("page"),
                e0.get("block_id"), _entry_quote(e0),
                "文献表条目 %s 未在正文中被引用"
                % [e.get("index") for e in uncited][:20],
                "补上正文引用，或从文献表中删除该条目。",
                source_file=e0.get("source_file"),
                entry_index=e0.get("index"))
        # 编号缺口（印刷编号；去重合并导致的缺口另行提示）
        if printed_any and not (dedup_report or {}).get("merge_groups"):
            present = sorted(e.get("printed_number") for e in entries
                             if e.get("printed_number") is not None)
            if present:
                expect = list(range(min(present), max(present) + 1))
                if present != expect:
                    e0 = entries[0]
                    add("numbering_gap", "error", e0.get("page"),
                        e0.get("block_id"), _entry_quote(e0),
                        "文献表印刷编号不连续：实际 %s" % present[:20],
                        "重排文献表编号，并同步正文全部引用标记。",
                        source_file=e0.get("source_file"),
                        entry_index=e0.get("index"))
        # 首次出现乱序（字母序文献表跳过）
        if not _list_is_alphabetical(entries):
            first = first_use_order(numeric, entries)
            idxs = [e.get("index") for e in first if e.get("index")]
            bad = []
            for a, b in zip(idxs, idxs[1:]):
                if b < a:
                    bad.append((a, b))
            if bad:
                c0 = numeric[0]
                add("first_use_out_of_order", "warning", c0["page"],
                    c0["block_id"], c0["sentence"],
                    "引用首次出现顺序与文献表编号不一致：%s" % bad[:5],
                    "按首次出现顺序重排编号（renumbering_proposal 已给出新旧映射）。",
                    source_file=c0.get("source"))
        sup = [c for c in numeric if c["kind"] == "superscript"]
        if sup:
            add("superscript_uncertain", "info", sup[0]["page"],
                sup[0]["block_id"], sup[0]["sentence"],
                "%d 处引用由上标排版位推断（置信 0.5），可能混入单位幂次等噪声"
                % len(sup),
                "以上标编号制提交前，人工复核这些标记是否为引用。",
                marker=sup[0]["marker"], source_file=sup[0].get("source"))
        end_cites = [c for c in numeric if c["at_paragraph_end"]]
        if end_cites:
            add("citation_at_paragraph_end", "info", end_cites[0]["page"],
                end_cites[0]["block_id"], end_cites[0]["sentence"],
                "%d 处引用位于段落末尾（或图表注附近），可能整段共用同一来源"
                % len(end_cites),
                "逐句核对：只有真正需要来源支撑的句子才保留引用，避免整段末尾挂一堆引用。",
                marker=end_cites[0]["marker"],
                source_file=end_cites[0].get("source"))
        # 去重后编号变化提示
        if (dedup_report or {}).get("merge_groups"):
            if renumber:
                add("numbering_after_dedup", "info", numeric[0]["page"],
                    numeric[0]["block_id"], numeric[0]["sentence"],
                    "文献库去重合并 %d 组（%d → %d 条），存在编号变化 %s"
                    % (len(dedup_report.get("merge_groups") or []),
                       dedup_report.get("input_count"),
                       dedup_report.get("output_count"),
                       sorted(renumber.items())[:10]),
                    "按 renumbering_proposal 同步正文标记与文献表编号。",
                    source_file=numeric[0].get("source"))
            else:
                add("numbering_after_dedup", "info", numeric[0]["page"],
                    numeric[0]["block_id"], numeric[0]["sentence"],
                    "文献库去重合并 %d 组（%d → %d 条），但正文引用编号无需变化"
                    % (len(dedup_report.get("merge_groups") or []),
                       dedup_report.get("input_count"),
                       dedup_report.get("output_count")),
                    "删除重复条目即可；正文与保留条目的编号保持一致。",
                    source_file=numeric[0].get("source"))

    # 著者-出版年检查
    if ay and entries:
        keys = _entry_keys(entries)
        for c in ay:
            for it in c["items"]:
                surname = (it.get("author") or "").split()[0].lower()
                key = (surname, it.get("year"))
                if key not in keys:
                    add("missing_reference", "error", c["page"], c["block_id"],
                        c["sentence"],
                        "正文引用 (%s, %s) 在文献表中找不到对应条目"
                        % (it["author"], it["year"]),
                        "核对姓名拼写与年份；若为同作者多年份文献，需加 a/b 后缀。",
                        marker=c["marker"], source_file=c.get("source"))
                elif len(keys[key]) > 1:
                    add("year_suffix_ambiguity", "warning", c["page"],
                        c["block_id"], c["sentence"],
                        "(%s, %s) 对应文献表 %d 条，正文未用年份后缀区分"
                        % (it["author"], it["year"], len(keys[key])),
                        "正文与文献表统一加年份后缀（如 2020a/2020b）。",
                        marker=c["marker"], source_file=c.get("source"))
        cited_keys = set()
        for c in ay:
            for it in c["items"]:
                cited_keys.add(((it.get("author") or "").split()[0].lower(),
                                it.get("year")))
        uncited_ay = [e for e in entries
                      if (_first_surname(e), str(e.get("year") or ""))
                      not in cited_keys and _first_surname(e)]
        if uncited_ay:
            e0 = uncited_ay[0]
            add("uncited_reference", "warning", e0.get("page"),
                e0.get("block_id"), _entry_quote(e0),
                "文献表条目 %s 未在正文中被引用"
                % [e.get("index") for e in uncited_ay][:20],
                "补上正文引用，或从文献表中删除。",
                source_file=e0.get("source_file"),
                entry_index=e0.get("index"))

    # 去重结论（每组一条问题，列出被合并的输入条目）
    for g in (dedup_report or {}).get("merge_groups") or []:
        merged_labels = g.get("merged_labels") or [
            "输入条目 %s" % x for x in (g.get("merged_inputs") or [])]
        add("duplicate_reference", "warning", None, None,
            ((g.get("evidence") or {}).get("keep_raw") or "")[:200],
            "条目 [%s] 与 %s：%s（置信 %.2f）"
            % (g.get("keep_index"), "、".join(merged_labels), g.get("reason"),
               g.get("confidence")),
            "同一文献出现多条记录，已按判据归并：%s。确认合并依据后删除重复条目，"
            "并同步正文引用编号。" % g.get("reason"),
            marker="[%s]/%s" % (g.get("keep_input"), g.get("merged_inputs")),
            source_file=(g.get("evidence") or {}).get("keep_source_file"),
            entry_index=g.get("keep_index"))
    for rc in (dedup_report or {}).get("review_candidates") or []:
        add("duplicate_reference_candidate", "info", None, None,
            "条目 [%s] 与 [%s] 标题相似（Jaccard=%.2f），未自动合并"
            % (rc.get("entry_a_index"), rc.get("entry_b_index"),
               rc.get("jaccard")),
            "疑似重复但未达自动合并阈值，避免误合并同名作者的不同文献。",
            "人工确认是否同一文献后再决定合并。")

    # APA 同年同作者后缀提示
    if style_key == "apa":
        suffixed = [e for e in entries if e.get("year_suffix")]
        if suffixed:
            e0 = suffixed[0]
            add("year_suffix_required", "warning", e0.get("page"),
                e0.get("block_id"), _entry_quote(e0),
                "APA 要求同年同作者文献加 a/b 后缀：%s"
                % [(e.get("index"), styles_mod.citation_author_year(e),
                    str(e.get("year")) + str(e.get("year_suffix")))
                   for e in suffixed[:10]],
                "正文引用与文献表统一使用后缀年份；本 Skill 已按文献表顺序分配。",
                source_file=e0.get("source_file"),
                entry_index=e0.get("index"))

    # 字段缺口（格式转换与字段补齐）
    if entries:
        missing = {"authors": [], "year": [], "title": [], "journal": [],
                   "volume_pages": [], "doi": []}
        for e in entries:
            idx = e.get("index")
            if not e.get("authors"):
                missing["authors"].append(idx)
            if not e.get("year"):
                missing["year"].append(idx)
            if not e.get("title"):
                missing["title"].append(idx)
            if not e.get("journal") and (e.get("type") or "journal") in (
                    "journal", "conference", "preprint"):
                missing["journal"].append(idx)
            if not e.get("volume") and not e.get("pages") and (
                    e.get("type") or "journal") == "journal":
                missing["volume_pages"].append(idx)
            if not e.get("doi"):
                missing["doi"].append(idx)
        parts = []
        labels = {"authors": "作者", "year": "年份", "title": "题名",
                  "journal": "刊名/会议名", "volume_pages": "卷期页",
                  "doi": "DOI"}
        for k, v in missing.items():
            if v:
                parts.append("%s缺 %d 条%s" % (labels[k], len(v), v[:8]))
        if parts:
            e0 = entries[0]
            add("incomplete_entry", "warning", e0.get("page"),
                e0.get("block_id"), _entry_quote(e0),
                "条目字段不完整：" + "；".join(parts),
                "按目标样式补齐字段；无法从材料确认的字段不要编造，"
                "在 uncertainty/data_gaps 标注。",
                source_file=e0.get("source_file"),
                entry_index=e0.get("index"))

    # DOI 字符串格式（声明了 doi 但不符合 10.xxxx/... 形态）
    bad_doi = [e for e in entries
               if e.get("doi_declared") and not is_valid_doi(e.get("doi"))]
    if bad_doi:
        e0 = bad_doi[0]
        add("doi_format_invalid", "warning", e0.get("page"),
            e0.get("block_id"), _entry_quote(e0),
            "以下条目声明的 DOI 不符合 10.xxxx/suffix 形态：%s"
            % [(e.get("index"), e.get("doi_declared")) for e in bad_doi[:8]],
            "核对原始文献的 DOI；不要为了补齐而猜测 DOI。",
            source_file=e0.get("source_file"),
            entry_index=e0.get("index"))

    # 条目结尾标点一致性（仅对逐条著录文本；BibTeX/RIS 等结构化导出不适用）
    prose_entries = [e for e in entries
                     if e.get("source") in ("pdf", "text", "manuscript_refs")]
    if len(prose_entries) >= 3:
        ends = [bool(re.search(r"[.．]$", (e.get("raw") or "").strip()))
                for e in prose_entries]
        if ends and not all(ends):
            idx = [i + 1 for i, v in enumerate(ends) if not v][0]
            e0 = prose_entries[idx - 1]
            add("format_inconsistent", "info", e0.get("page"),
                e0.get("block_id"), _entry_quote(e0),
                "条目 %s 结尾标点与其他条目不一致"
                % (e0.get("index") or idx),
                "统一条目结尾标点（APA/IEEE/GB-T 均以句点结尾）。",
                source_file=e0.get("source_file"), entry_index=e0.get("index"))
    return issues


# ---------------------------------------------------------------- 映射与核验

def build_citation_map(intext, entries):
    """正文引用 ↔ 文献表映射（数字制按 source_number；著者-年按姓+年份）。"""
    mapping = []
    by_number = _number_map(entries)
    keys = _entry_keys(entries)
    for c in intext:
        maps_to = []
        status = "ok"
        matched_by = None
        if c["kind"] in ("numeric", "superscript"):
            matched_by = "number"
            seen_targets = set()
            for num in c["numbers"]:
                e = by_number.get(num)
                if e is not None:
                    if e.get("index") in seen_targets:
                        continue  # 同一文献的多个印刷编号（去重别名）只保留一个目标
                    seen_targets.add(e.get("index"))
                    maps_to.append({
                        "entry_index": e.get("index"),
                        "source_number": num,
                        "authors": e.get("authors"),
                        "year": e.get("year"),
                        "title": (e.get("title") or "")[:80],
                    })
                else:
                    status = "missing"
                    maps_to.append({"entry_index": None,
                                    "source_number": num,
                                    "note": "文献表无此条目"})
        else:
            matched_by = "author_year"
            for it in c["items"]:
                surname = (it.get("author") or "").split()[0].lower()
                hits = keys.get((surname, it.get("year"))) or []
                if not hits:
                    status = "missing"
                    maps_to.append({"author": it["author"],
                                    "year": it["year"],
                                    "note": "文献表无此条目"})
                elif len(hits) == 1:
                    e = hits[0]
                    maps_to.append({
                        "entry_index": e.get("index"),
                        "authors": e.get("authors"),
                        "year": e.get("year"),
                        "title": (e.get("title") or "")[:80],
                    })
                else:
                    status = "ambiguous"
                    maps_to.append({
                        "author": it["author"], "year": it["year"],
                        "entry_indexes": [e.get("index") for e in hits],
                        "note": "同名同年多条，需 a/b 后缀",
                    })
        mapping.append({
            "marker": c["marker"], "kind": c["kind"], "page": c["page"],
            "block_id": c["block_id"], "source": c["source"],
            "sentence": c["sentence"], "maps_to": maps_to,
            "status": status, "matched_by": matched_by,
            "confidence": c["confidence"],
        })
    return mapping


def build_verification(entries, dedup_report):
    """离线核验报告：只做 DOI 格式与字段完整性检查，不联网、不编造。"""
    doi_present = [e for e in entries if e.get("doi")]
    doi_valid = [e for e in doi_present if is_valid_doi(e.get("doi"))]
    doi_invalid_declared = [e for e in entries
                            if e.get("doi_declared")
                            and not is_valid_doi(e.get("doi"))]
    no_doi = [e.get("index") for e in entries if not e.get("doi")]
    missing = {"authors": [], "year": [], "title": [], "journal": [],
               "volume_pages": []}
    for e in entries:
        idx = e.get("index")
        if not e.get("authors"):
            missing["authors"].append(idx)
        if not e.get("year"):
            missing["year"].append(idx)
        if not e.get("title"):
            missing["title"].append(idx)
        if not e.get("journal") and (e.get("type") or "journal") in (
                "journal", "conference", "preprint"):
            missing["journal"].append(idx)
        if not e.get("volume") and not e.get("pages") and (
                e.get("type") or "journal") == "journal":
            missing["volume_pages"].append(idx)
    duplicate_dois = {}
    for e in doi_present:
        duplicate_dois.setdefault(_norm_doi(e["doi"]), []).append(e.get("index"))
    duplicate_dois = {k: v for k, v in duplicate_dois.items() if len(v) > 1}
    return {
        "offline_only": True,
        "entries_total": len(entries),
        "doi_present": len(doi_present),
        "doi_format_valid": len(doi_valid),
        "doi_invalid_declared": [
            {"entry_index": e.get("index"), "doi_declared": e.get("doi_declared")}
            for e in doi_invalid_declared],
        "entries_without_doi": no_doi[:50],
        "duplicate_doi_groups": duplicate_dois,
        "missing_metadata": {k: v[:50] for k, v in missing.items() if v},
        "dedup_merged_groups": len((dedup_report or {}).get("merge_groups") or []),
        "note": "仅做 DOI 字符串格式与条目内部字段完整性检查；未联网核验 DOI "
                "真实性、数据库元数据或正文论断与文献主题的语义匹配。",
    }


def build_verification_notes(verification, dedup_report, entries):
    """把离线核验结果写成可直接放入契约字段的中文说明。"""
    if not entries:
        return ("未从输入材料中解析出参考文献条目，无法进行离线核验；"
                "已在 data_gaps/uncertainty 中标注缺口，未编造文献。")
    v = verification
    parts = [
        "离线核验（未联网）：文献表共 %d 条；可提取 DOI %d 条（格式有效 %d 条），"
        "无 DOI %d 条。" % (v["entries_total"], v["doi_present"],
                            v["doi_format_valid"], len(v["entries_without_doi"]))
    ]
    if v.get("doi_invalid_declared"):
        labels = ["条目 [%s] 的 %r" % (x.get("entry_index"),
                                      x.get("doi_declared"))
                  for x in v["doi_invalid_declared"][:8]]
        parts.append("声明但格式不合法的 DOI：" + "、".join(labels) + "。")
    if v.get("missing_metadata"):
        label = {"authors": "作者", "year": "年份", "title": "题名",
                 "journal": "刊名/会议名", "volume_pages": "卷期页"}
        seg = "；".join("%s缺 %d 条（%s）" % (label.get(k, k), len(val), val[:8])
                        for k, val in v["missing_metadata"].items())
        parts.append("字段缺口：" + seg + "。")
    if dedup_report.get("merge_groups"):
        reasons = sorted(set(g.get("reason") for g in
                             dedup_report["merge_groups"]))
        parts.append("去重合并 %d 组（判据：%s），合并后 %d 条。"
                     % (len(dedup_report["merge_groups"]), "、".join(reasons),
                        dedup_report.get("output_count")))
    if dedup_report.get("review_candidates"):
        parts.append("另有 %d 组标题相似度 0.6–0.8 的疑似重复未自动合并，"
                     "需人工确认。" % len(dedup_report["review_candidates"]))
    parts.append("DOI 真实性与数据库元数据未联网核验；正文论断与所引文献主题的"
                 "语义匹配需人工复核。")
    return "".join(parts)


def build_dedup_decision(dedup_report, entries):
    """把去重判据与合并结果写成可直接放入契约字段的中文决策说明。"""
    groups = dedup_report.get("merge_groups") or []
    reviews = dedup_report.get("review_candidates") or []
    if not groups and not reviews:
        return ("未发现满足自动合并判据的重复条目（判据：DOI 相同、标题相同、"
                "第一作者+年份+卷期页相同、第一作者+年份+标题相似度≥0.8）。"
                "文献表保持原样，未做删除。")
    parts = []
    if groups:
        parts.append("自动合并 %d 组重复文献：" % len(groups))
        for g in groups:
            labels = g.get("merged_labels") or [
                "输入条目 %s" % x for x in (g.get("merged_inputs") or [])]
            reasons = g.get("reasons") or []
            reason_text = "；".join(
                "输入条目 %s：%s" % (r.get("merged_input"),
                                    r.get("reason")) for r in reasons)
            parts.append(
                "保留条目 [%s]（输入条目 %s），与 %s 属于同一文献（%s，"
                "合并置信 %.2f）；被合并记录不再单独列出。"
                % (g.get("keep_index"), g.get("keep_input"),
                   "、".join(labels), reason_text or g.get("reason"),
                   g.get("confidence")))
    if reviews:
        parts.append("另有 %d 组疑似重复（标题相似度 0.6–0.8）未自动合并："
                     % len(reviews))
        for rc in reviews:
            parts.append("条目 [%s] 与 [%s]（Jaccard=%.2f）；"
                         % (rc.get("entry_a_index"), rc.get("entry_b_index"),
                            rc.get("jaccard")))
        parts.append("建议人工确认是否同一文献后再决定合并，避免误合并同名作者的不同文献。")
    return "".join(parts)


# ---------------------------------------------------------------- 样式转换

def _same_marker(a, b):
    """忽略空白差异判断两个引用标记是否等价（如 [1, 2] 与 [1,2]）。"""
    return re.sub(r"\s+", "", a or "") == re.sub(r"\s+", "", b or "")


def plan_style_conversion(intext, mapping, entries, target_style):
    """生成正文引用标记替换计划（数字制 ↔ 著者-出版年）。

    保守策略：只有标记的全部目标条目都能解析时才替换；无法解析的标记保留原样，
    并在 stats 中计数，供 uncertainty 说明。
    """
    style = styles_mod.normalize_style(target_style) or "ieee"
    by_index = {e.get("index"): e for e in entries}
    replacements = {}
    has_author_year = any(c["kind"] in ("author_year", "narrative")
                          for c in intext)
    has_numeric = any(c["kind"] in ("numeric", "superscript") for c in intext)
    if style == "apa":
        mode = "numeric_to_author_year"
    elif has_author_year:
        mode = "author_year_to_numeric"
    else:
        mode = "renumber"
    stats = {"target_style": style, "mode": mode,
             "markers_total": len(intext), "converted": 0, "skipped": 0,
             "unchanged": 0}
    if style == "apa":
        for c, m in zip(intext, mapping):
            if c["kind"] not in ("numeric", "superscript"):
                continue
            idxs = [t.get("entry_index") for t in m.get("maps_to") or []
                    if t.get("entry_index")]
            if not idxs or len(idxs) != len(m.get("maps_to") or []):
                stats["skipped"] += 1
                continue
            targets = [by_index[i] for i in idxs if i in by_index]
            if len(targets) != len(idxs):
                stats["skipped"] += 1
                continue
            repl = styles_mod.apa_intext_marker(targets)
            if not _same_marker(repl, c["marker"]):
                replacements[c["marker"]] = repl
                stats["converted"] += 1
            else:
                stats["unchanged"] += 1
    else:
        # 数字制：按最终编号渲染；最终编号已按首次出现排序，可直接用 entry.index
        for c, m in zip(intext, mapping):
            idxs = [t.get("entry_index") for t in m.get("maps_to") or []
                    if t.get("entry_index")]
            if not idxs or len(idxs) != len(m.get("maps_to") or []):
                stats["skipped"] += 1
                continue
            nums = sorted(set(idxs))
            bracket = "[%s]" % ",".join(str(n) for n in nums)
            if c["kind"] == "narrative":
                prefix = re.match(r"^(.*?)\s*[\(\（]", c["marker"])
                repl = ((prefix.group(1).strip() + " ") if prefix else "") + bracket
            else:
                repl = bracket
            if not _same_marker(repl, c["marker"]):
                replacements[c["marker"]] = repl
                stats["converted"] += 1
            else:
                stats["unchanged"] += 1
    return replacements, stats


def apply_marker_replacements(text, replacements):
    """按标记原文替换（倒序替换，避免偏移变化）。"""
    if not replacements:
        return text
    spans = []
    for old, new in replacements.items():
        if not old:
            continue
        for m in re.finditer(re.escape(old), text):
            spans.append((m.start(), m.end(), new))
    spans.sort(key=lambda s: -s[0])
    last_start = None
    for s, e, new in spans:
        if last_start is not None and e > last_start:
            continue  # 重叠标记（如同一子串嵌套）只替换最外层一次
        text = text[:s] + new + text[e:]
        last_start = s
    return text


# ---------------------------------------------------------------- 稿件注释

def annotate_text(text, mappings, source="manuscript"):
    """在每条引用标记后插入注释（可编辑稿件：注释不影响正文可读性）。"""
    spans = []
    seen = set()
    for m in mappings:
        for pos in re.finditer(re.escape(m["marker"]), text):
            key = (pos.start(), pos.end())
            if key in seen:
                continue  # 同一标记多处出现时只插入一次注释
            seen.add(key)
            spans.append((pos.start(), pos.end(), m))
    spans.sort(key=lambda x: -x[0])
    for s, e, m in spans:
        target = m.get("maps_to") or []
        desc_parts = []
        for t in target[:3]:
            if isinstance(t, dict) and t.get("entry_index"):
                desc_parts.append(
                    "文献[%s] %s (%s)" % (
                        t.get("entry_index"),
                        (t.get("authors") or [""])[0] if t.get("authors") else "?",
                        t.get("year") or "?"))
            elif isinstance(t, dict) and (t.get("author") or t.get("note")):
                desc_parts.append("未匹配 %s (%s)" % (t.get("author") or "?",
                                                     t.get("year") or "?"))
            else:
                desc_parts.append(str(t))
        note = " <!--引用 %s → %s | %s-->" % (
            m["marker"], "; ".join(desc_parts) or "?", m["status"])
        text = text[:e] + note + text[e:]
    return text


def build_annotated_manuscript(doc, mappings, style):
    """从 PDF 解析结果渲染带引用注释的可编辑稿件（Markdown）。"""
    lines = []
    title = doc.get("document", {}).get("title") or "稿件"
    lines.append("# %s（带引用注释的稿件，样式：%s）" % (title, style))
    lines.append("")
    lines.append("<!-- 注释格式：`<!--引用 [n] → 文献[n] 作者 (年) | ok/missing-->`；"
                 "注释不参与正文排版，可据此逐条核对引用。 -->")
    lines.append("")
    for pg in doc.get("pages", []):
        blocks = [b for b in pg.get("blocks", [])
                  if b.get("type") not in ("figure_label",)]
        if not blocks:
            continue
        lines.append("## 第 %d 页" % pg["page"])
        lines.append("")
        for b in blocks:
            text = b.get("text") or ""
            tagged = annotate_text(text, [m for m in mappings
                                          if m.get("block_id") == b.get("id")])
            lines.append(tagged)
            lines.append("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 报告

def render_citation_report(report):
    """人类可读的引用分析报告（Markdown）。"""
    lines = ["# 引用与参考文献分析报告", ""]
    lines.append("- 目标样式：%s（%s）"
                 % (report["style_name"], report["style"]))
    if report.get("style_reasons"):
        lines.append("- 样式依据：%s" % "；".join(report["style_reasons"]))
    s = report["summary"]
    lines.append("- 正文引用 %d 处（数字制 %d / 著者-出版年 %d）；文献表 %d 条"
                 % (s["in_text_citation_count"], s["numeric_markers"],
                    s["author_year_markers"], s["entry_count"]))
    lines.append("- 问题：错误 %d / 警告 %d / 共 %d；去重合并 %d → %d 条"
                 % (s["error_count"], s["warning_count"], s["issue_count"],
                    s["dedup_input_count"], s["entry_count"]))
    lines.append("")
    if report["citation_issues"]:
        lines.append("## 问题清单")
        for i in report["citation_issues"]:
            lines.append("- **%s**（%s）`%s` p.%s：%s"
                         % (i["type"], i["severity"], i["id"], i.get("page"),
                            i["detail"]))
            lines.append("  - 建议：%s" % i["suggestion"])
            if i.get("quote"):
                lines.append("  - 原文：%s" % i["quote"][:160])
        lines.append("")
    lines.append("## 格式化文献表（%s）" % report["style"])
    for e in report["formatted_references"]:
        lines.append("- [%s] %s" % (e["index"], e["formatted"]))
    lines.append("")
    if report.get("renumbering_proposal"):
        lines.append("## 重编号提案（按首次出现顺序）")
        for old, new in sorted(report["renumbering_proposal"].items(),
                               key=lambda kv: int(kv[0])):
            lines.append("- 旧编号 %s → 新编号 %s" % (old, new))
        lines.append("")
    ver = report.get("verification") or {}
    if ver:
        lines.append("## 离线核验")
        lines.append("- %s" % report.get("verification_notes", ""))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 主分析流程

def analyze_doc(doc, style_hint=None, extra_entries=None,
                manuscript_blocks=None, case=None, task_text=None):
    """对一个文档（或纯文本稿件）做完整引用分析，返回 citation report。"""
    # 1) 文献表：优先使用外部文献库；否则用 PDF 文献表
    entries = list(extra_entries or [])
    if not entries:
        for i, r in enumerate(doc.get("document", {}).get("references") or []):
            printed = r.get("printed_number")
            try:
                printed = int(printed) if printed is not None else None
            except (TypeError, ValueError):
                printed = None
            e = parse_reference_entry(
                r.get("text") or "", index=i + 1, page=r.get("page"),
                block_id=r.get("block_id"), source="pdf",
                printed_number=printed)
            e["source_file"] = doc.get("source", {}).get("path")
            entries.append(e)
    for i, e in enumerate(entries):
        e.setdefault("input_index", i + 1)
        cleaned_authors = []
        for a in (e.get("authors") or []):
            a = re.sub(r"^(?:et\s*al\.?|等)[\s,，]+", "", str(a)).strip()
            if not a or re.fullmatch(r"(?:et\s*al\.?|等|others)", a, re.I):
                continue
            cleaned_authors.append(a)
        e["authors"] = cleaned_authors
        e["source"] = e.get("source") or "library"
        e["doi"] = clean_doi(e.get("doi"))
        if not e.get("doi_declared"):
            e["doi_declared"] = e.get("doi")

    # 2) 正文引用
    blocks = collect_citable_blocks(doc)
    intext = extract_intext_citations(blocks)
    if manuscript_blocks:
        intext += extract_intext_citations(manuscript_blocks)

    # 3) 样式
    style_reasons = []
    if style_hint:
        style = styles_mod.normalize_style(style_hint)
        if style:
            style_reasons.append("外部指定样式 %s" % style_hint)
        else:
            style = None
    else:
        style = None
    if not style:
        detected, reasons = detect_style(case, task_text)
        if detected:
            style, style_reasons = detected, reasons
        else:
            style, inferred_reasons = infer_style(entries, intext)
            style_reasons = reasons + inferred_reasons

    # 4) 去重
    final_entries, dedup = dedup_entries(entries)

    # 5) 编号 + 排序（APA 字母序；数字制按首次出现/印刷编号）
    printed_any = _assign_source_numbers(final_entries)
    alphabetical_before = _list_is_alphabetical(final_entries)
    ordered, renumber = order_entries(final_entries, style, intext,
                                      printed_any,
                                      alphabetical=alphabetical_before)
    assign_year_suffixes(ordered, style)
    # 排序会改变 entry.index；重建映射
    mapping = build_citation_map(intext, ordered)
    if renumber:
        mapping_note = {"old_to_new": renumber,
                        "applied_to": "文献表排序（正文标记需同步）"}
    else:
        mapping_note = None
    dedup = renumber_report_merge_groups(dedup, ordered)

    # 6) 格式化与样式转换计划
    for e in ordered:
        e["formatted"] = styles_mod.format_reference(e, style)
    alphabetical = _list_is_alphabetical(ordered)
    issues = check_consistency(intext, ordered, dedup, style, printed_any,
                               renumber=renumber)
    replacements, conv_stats = plan_style_conversion(intext, mapping, ordered,
                                                     style)
    if replacements:
        for iss in issues:
            if iss.get("type") in ("target_style_mismatch",
                                   "mixed_citation_styles"):
                iss["suggestion"] = (iss.get("suggestion", "") +
                    " 本 Skill 已生成 manuscript_converted.md（%d 处转换，"
                    "%d 处因无法解析保留原文）。"
                    % (conv_stats.get("converted", 0),
                       conv_stats.get("skipped", 0)))

    # 7) 离线核验与决策说明
    verification = build_verification(ordered, dedup)
    verification_notes = build_verification_notes(verification, dedup, ordered)
    dedup_decision = build_dedup_decision(dedup, ordered)

    n_error = len([i for i in issues if i["severity"] == "error"])
    n_warn = len([i for i in issues if i["severity"] == "warning"])
    report = {
        "tool": {"name": "citation_analyzer", "version": TOOL_VERSION},
        "style": style,
        "style_key": style,
        "style_name": styles_mod.STYLES.get(style, {}).get("name", style),
        "style_display": styles_mod.display_name(style),
        "style_reasons": style_reasons,
        "manuscript_citation_kind": infer_manuscript_kind(intext),
        "in_text_citations": intext,
        "entries": ordered,
        "dedup_report": dedup,
        "formatted_references": [{
            "index": e["index"], "formatted": e["formatted"],
            "formatted_plain": re.sub(r"\*([^*]+)\*", r"\1", e["formatted"]),
            "style": style, "doi": e.get("doi"), "doi_declared": e.get("doi_declared"),
            "type": e.get("type"), "authors": e.get("authors"),
            "year": e.get("year"), "year_suffix": e.get("year_suffix"),
            "title": e.get("title"),
            "journal": e.get("journal"), "volume": e.get("volume"),
            "issue": e.get("issue"), "pages": e.get("pages"),
            "page": e.get("page"), "block_id": e.get("block_id"),
            "source": e.get("source"), "source_file": e.get("source_file"),
            "printed_number": e.get("printed_number"),
            "source_number": e.get("source_number"),
            "number_aliases": e.get("number_aliases") or [],
            "bibkey": e.get("bibkey"),
            "status": e.get("status", "ok"),
            "merged_from": e.get("merged_from", []),
            "merge_reasons": e.get("merge_reasons", []),
            "raw": e.get("raw", ""),
            "confidence": e.get("confidence", {}),
        } for e in ordered],
        "citation_map": mapping,
        "citation_issues": issues,
        "renumbering_proposal": renumber,
        "renumbering_detail": mapping_note,
        "conversion": {
            "replacements": replacements,
            "stats": conv_stats,
            "note": "仅替换可完全解析的引用标记；未解析标记保留原文并计入 skipped。",
        },
        "verification": verification,
        "verification_notes": verification_notes,
        "deduplication_decision": dedup_decision,
        "reference_list_order": ("alphabetical" if alphabetical else
                                 "first_use_or_printed"),
        "summary": {
            "in_text_citation_count": len(intext),
            "numeric_markers": len([c for c in intext
                                    if c["kind"] in ("numeric", "superscript")]),
            "author_year_markers": len([c for c in intext
                                        if c["kind"] in ("author_year",
                                                         "narrative")]),
            "entry_count": len(ordered),
            "dedup_merged": dedup["output_count"] != dedup["input_count"],
            "dedup_input_count": dedup["input_count"],
            "issue_count": len(issues),
            "error_count": n_error,
            "warning_count": n_warn,
            "renumbering_needed": bool(renumber),
            "conversion_needed": bool(replacements),
        },
    }
    return report


def _load_doc(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser(
        description="引用与参考文献分析：正文引用提取、条目解析、去重、格式化、一致性检查")
    ap.add_argument("--parse", help="pdf_structure 的 *.parse.json")
    ap.add_argument("--bib", action="append", default=[],
                    help="BibTeX 文件（可多个）")
    ap.add_argument("--ris", action="append", default=[],
                    help="RIS 文件（可多个）")
    ap.add_argument("--enw", action="append", default=[],
                    help="EndNote 导出文件（可多个）")
    ap.add_argument("--nbib", action="append", default=[],
                    help="PubMed nbib 文件（可多个）")
    ap.add_argument("--manuscript", help="纯文本稿件（正文引用来源）")
    ap.add_argument("--style", default=None, help="apa / gbt7714 / ieee")
    ap.add_argument("--auto-style", action="store_true",
                    help="未指定样式时按正文引用形态推断")
    ap.add_argument("--out", required=True, help="输出 report JSON 路径")
    args = ap.parse_args()

    doc = _load_doc(args.parse) if args.parse else {"pages": [],
                                                    "document": {}}
    extra = []
    for p in args.bib:
        extra += parse_bibtex(Path(p).read_text(encoding="utf-8",
                                                errors="replace"),
                              source_file=str(p))
    for p in args.ris:
        extra += parse_ris(Path(p).read_text(encoding="utf-8",
                                             errors="replace"),
                           source_file=str(p))
    for p in args.enw:
        extra += parse_enw(Path(p).read_text(encoding="utf-8",
                                             errors="replace"),
                           source_file=str(p))
    for p in args.nbib:
        extra += parse_nbib(Path(p).read_text(encoding="utf-8",
                                              errors="replace"),
                            source_file=str(p))
    ms_blocks = None
    if args.manuscript:
        text = Path(args.manuscript).read_text(encoding="utf-8",
                                               errors="replace")
        ms_blocks = text_to_blocks(text, source=Path(args.manuscript).name)
    report = analyze_doc(doc, style_hint=args.style,
                         extra_entries=extra or None,
                         manuscript_blocks=ms_blocks)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps({"ok": True, "out": str(out), "style": report["style"],
                      "summary": report["summary"],
                      "issue_types": sorted(set(
                          i["type"] for i in report["citation_issues"]))},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
