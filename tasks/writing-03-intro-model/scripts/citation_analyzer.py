#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
引用与参考文献分析器（核心脚本）。

目标：围绕“参考文献与引用管理”的四类问题给出可复核的确定性分析——
  挂得对：定位每条正文引用的句子与位置（含段落末尾提示）；
  编得顺：编号缺口 / 首次出现乱序 / 样式混用检测 + 重编号提案；
  收得净：DOI/标题/作者+年+相似度三级判据去重，给出合并依据；
  对得上：正文引用 ↔ 文献表双向映射，缺失 / 未引用 / 年代后缀歧义检测。

输入：pdf_structure.py 生成的 parse.json（doc 字典），或纯文本稿件块。
输出：citation report dict（见 references/output-schema.md），其中每条结论
都带 page + block_id + quote 证据。

依赖：无第三方包（纯标准库）；解析 PDF 需要 pdf_structure.py + PyMuPDF。

用法：
  python3 citation_analyzer.py --parse paper.parse.json --style apa --out report.json
  python3 citation_analyzer.py --parse paper.parse.json --auto-style --out report.json
  python3 citation_analyzer.py --bib refs.bib --manuscript paper.txt --out report.json
"""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

import styles as styles_mod

TOOL_VERSION = "1.0.0"
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
YEAR_RE = re.compile(r"(?:19|20)\d{2}[a-z]?")
REF_HEADING_RE = re.compile(
    r"^(references?|bibliography|参\s*考\s*文\s*献|文献列表)\s*$", re.IGNORECASE)
# 方括号数字引用：[1] [1,2] [3-5] [1, 3-5]；排除图/表/式/节等编号引用
NUM_CITE_RE = re.compile(r"\[([\d]{1,3}(?:\s*[,，;；]\s*[\d]{1,3})*"
                         r"(?:\s*[–—\-]\s*[\d]{1,3}(?:\s*[,，;；]\s*[\d]{1,3})*)*)\]")
NUM_PREFIX_EXCLUDE_RE = re.compile(
    r"(fig(?:ure)?s?\.?|table|eq(?:uation)?s?\.?|algorithm|section|chapter|"
    r"appendix|ref(?:erences)?\.?|equation|formula|式|图|表|节|章|公式|文献|附录|"
    r"algorithm|algorithms)\s*$", re.IGNORECASE)

# 括号内著者-出版年：(Smith, 2020) / (Smith and Jones, 2020) / (Smith et al., 2020a)
PAREN_GROUP_RE = re.compile(r"[\(\（]([^\(\)（）]{3,160})[\)）]")
AY_ITEM_RE = re.compile(
    r"([A-Z一-鿿][A-Za-z'’\-·一-鿿]{1,40}"
    r"(?:\s+(?:and|&)\s+[A-Z一-鿿][A-Za-z'’\-·一-鿿]{1,40})?"
    r"(?:\s+et\s+al\.?)?(?:\s+等)?)\s*[,，]\s*((?:19|20)\d{2}[a-z]?)")
# 叙述式引用：Smith et al. (2020)
NARR_CITE_RE = re.compile(
    r"([A-Z][A-Za-z'’\-]{1,30}(?:\s+(?:and|&)\s+[A-Z][A-Za-z'’\-]{1,30})?"
    r"(?:\s+et\s+al\.?)?)\s*[\(\（]\s*((?:19|20)\d{2}[a-z]?)\s*[\)）]")
NARR_PREFIX_EXCLUDE_RE = re.compile(
    r"(fig(?:ure)?s?\.?|table|eq(?:uation)?s?\.?|section|chapter|appendix|"
    r"algorithm|图|表|式|节|章|附录|"
    r"according\s+to|see|cf\.?|e\.g\.?|i\.e\.?)\s*$", re.IGNORECASE)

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
# ACM 风格：卷, 期 (年), 页 或 卷 (年), 页
ACM_VOL_RE = re.compile(
    r"\b(\d{1,3})\s*,\s*(\d{1,3})\s*\((\d{4})\)\s*,\s*([\d]+(?:[\-–—][\d]+)?)")
ACM_VOL2_RE = re.compile(
    r"\b(\d{1,3})\s*\((\d{4})\)\s*,\s*([\d]+(?:[\-–—][\d]+)?)")
VOL_PP_RE = re.compile(
    r"\bvol\.?\s*(\d{1,3})\b(?:[,\s]*(?:no\.?\s*(\d{1,3})\b)?[,\s]*"
    r"(?:pp?\.?\s*)?([\d]+(?:[\-–—][\d]+)?))?", re.IGNORECASE)
ARXIV_RE = re.compile(r"\barxiv[:\s]*([\d]{4}\.[\d]{4,6}(?:v\d+)?)", re.IGNORECASE)

CJK_RE = re.compile(r"[一-鿿]")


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
                    in_refs = False  # 任何后续标题都表示参考文献区结束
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
        prefix_len = 16
        block_cites = []

        # 1) 方括号数字引用
        for m in NUM_CITE_RE.finditer(text):
            inner = m.group(1)
            before = text[max(0, m.start() - prefix_len):m.start()]
            if NUM_PREFIX_EXCLUDE_RE.search(before):
                continue
            # 排除 [0,100] 这类取值区间（内层含独立 0）
            if re.search(r"(^|[,，;；\s])0([,，;；\s]|$)", inner):
                continue
            nums = parse_marker_numbers(inner)
            if not nums:
                continue
            block_cites.append({
                "kind": "numeric", "marker": m.group(0), "numbers": nums,
                "page": page, "block_id": bid, "source": src,
                "position": m.start(), "block_order": b.get(
                    "order", b.get("paragraph", 0)), "at_paragraph_end": False,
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
                    "position": gm.start(), "block_order": b.get(
                        "order", b.get("paragraph", 0)), "at_paragraph_end": False,
                    "sentence": sentence_window(text, gm.start(), gm.end()),
                    "confidence": 0.8,
                })

        # 3) 叙述式引用 Smith (2020)
        for m in NARR_CITE_RE.finditer(text):
            before = text[max(0, m.start() - prefix_len):m.start()]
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
                "position": m.start(), "block_order": b.get(
                    "order", b.get("paragraph", 0)), "at_paragraph_end": False,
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
                            "position": pos, "block_order": b.get(
                                "order", b.get("paragraph", 0)),
                            "at_paragraph_end": False,
                            "sentence": sentence_window(text, pos,
                                                       pos + len(chunk)),
                            "confidence": 0.5,
                        })

        # 段落末尾提示（挂得对：整段末尾/图表注附近集中引用需要复核）
        for c in block_cites:
            c["at_paragraph_end"] = c["position"] >= max(0, len(text) - 60)
        out.extend(block_cites)
    return out


# ---------------------------------------------------------------- 条目解析

def _clean_author_token(x):
    return re.sub(r"[{}~\"]", " ", x).strip()


def parse_bibtex(text):
    """极简 BibTeX 解析（标准库；支持 @article/@inproceedings/@book 等常用类型）。"""
    entries = []
    for m in re.finditer(
            r"@(\w+)\s*\{\s*([^,\s]+)\s*,\s*(.*?)\n\}", text or "", re.S):
        typ = m.group(1).lower()
        key = m.group(2).strip()
        body = m.group(3)
        fields = {}
        for fm in re.finditer(r"([A-Za-z]+)\s*=\s*[{\"](.*?)[}\"]", body, re.S):
            fields[fm.group(1).lower()] = fm.group(2).strip()
        authors = [a.strip() for a in re.split(
            r"\s+and\s+", fields.get("author", "")) if a.strip()]
        authors = [_clean_author_token(a) for a in authors]
        journal = (fields.get("journal") or fields.get("booktitle")
                   or fields.get("publisher") or "")
        entry = {
            "bibkey": key, "source": "bibtex", "authors": authors,
            "year": fields.get("year"), "title": _clean_author_token(
                fields.get("title", "")),
            "journal": _clean_author_token(journal),
            "volume": fields.get("volume"), "issue": fields.get("number"),
            "pages": (fields.get("pages") or "").replace("--", "–")
                     .replace("-", "–") or None,
            "doi": (fields.get("doi") or "").strip(),
            "type": {"inproceedings": "conference", "proceedings": "conference",
                     "book": "book", "phdthesis": "thesis",
                     "mastersthesis": "thesis",
                     "misc": "other", "article": "journal",
                     "incollection": "book"}.get(typ, "other"),
            "raw": "@%s{%s, ...}" % (typ, key),
        }
        entries.append(entry)
    return entries


def parse_ris(text):
    """极简 RIS 解析：按 'ER  -' 分记录，'TAG  - value' 分行。"""
    entries = []
    for chunk in re.split(r"^ER\s*-\s*$", text or "", flags=re.M):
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
        pages = (one("SP") + ("-" + one("EP") if one("EP") else "")).strip("-")
        authors = [a.strip() for a in (fields.get("AU") or [])]
        typ_map = {"JOUR": "journal", "CONF": "conference", "CPAPER": "conference",
                   "BOOK": "book", "THES": "thesis", "ELEC": "web", "RPRT": "other"}
        entries.append({
            "bibkey": one("ID") or one("AN"), "source": "ris", "authors": authors,
            "year": one("PY"), "title": one("TI"),
            "journal": one("T2") or one("JO") or one("JF"),
            "volume": one("VL"), "issue": one("IS"), "pages": pages or None,
            "doi": one("DO"), "type": typ_map.get(one("TY"), "other"),
            "raw": "TY  - %s / TI  - %s" % (one("TY"), one("TI")),
        })
    return entries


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
    if re.search(r"http", raw_low) and not re.search(r"doi", raw_low):
        return "web"
    if re.search(r"book|press|publisher|edition|editor", journal or "", re.I):
        return "book"
    return "journal"



VENUE_PREFIX_RE = re.compile(
    r"^(In\b|Proceedings\b|Proc\.|arXiv\b|CoRR\b|Advances in\b)", re.I)
AUTHOR_NAME_RE = re.compile(
    r"\b[A-Z][A-Za-z'’\-]{1,30},\s+(?:[A-Z]\.|[A-Z][a-z]+)")


def _looks_like_authors(text):
    """保守判断一段文本是否像作者列表，避免把标题当作者。"""
    if not text or len(text) > 400:
        return False
    words = re.findall(r"[A-Za-zÀ-ɏ'’\-]+", text)
    if len(words) > 40:
        return False
    if re.search(r"\bet al\b", text, re.I):
        return True
    if text.count(",") >= 2:
        return True
    if re.search(r"\band\b", text, re.I) and text.count(",") >= 1:
        return True
    # 两作者：A B and C D（无逗号）
    if re.match(r"^[A-ZÀ-ɏ][^,]{2,40}\band\s+[A-ZÀ-ɏ]",
                text, re.I):
        return True
    return 1 <= len(words) <= 4 and bool(re.match(r"^[A-ZÀ-ɏ]", text))


def _looks_like_title(text):
    if not text or len(text) < 6:
        return False
    if VENUE_PREFIX_RE.match(text.strip()):
        return False
    if AUTHOR_NAME_RE.search(text):
        return False
    words = re.findall(r"[A-Za-zÀ-ɏ'’\-]+", text)
    if len(words) < 2:
        return False
    if len(words) <= 5 and re.search(r"\band\b", text, re.I) \
            and not re.search(r"[,:?]", text):
        return False
    return True


def _split_ref_prefix(t):
    """从 'Authors. Title. Venue, Year' 中切出 (authors, title, venue)。

    处理两种常见形态：
    - 句点分隔：Authors. Title. Venue.
    - 引号标题：Authors, "Title," Venue.
    返回的任一项可能为 None；只在解析器缺字段时作为兜底。
    """
    t = re.sub(r"^\[\d{1,3}\]\s*", "", norm_ws(t) or "")
    # 1) 引号标题
    qm = re.search(r"[\"“]([^\"”]{8,300})[\"”]", t)
    if qm:
        title = qm.group(1).strip(" .,")
        before = t[:qm.start()].strip(" .,;: ")
        after = t[qm.end():].strip(" .,;: ")
        if _looks_like_authors(before) and _looks_like_title(title):
            return before, title, after or None
    # 2) 年份之前的文本按句点切分，找作者/标题边界
    years = list(YEAR_RE.finditer(t))
    prefix = t[:years[-1].start()] if years else t
    prefix = prefix.strip(" .,;: ")
    parts = re.split(r"\.\s+", prefix)
    for i in range(1, len(parts)):
        left = ". ".join(parts[:i]).strip(" .,;: ")
        right = parts[i].strip(" .,;: ")
        venue = ". ".join(parts[i + 1:]).strip(" .,;: ") or None
        if not _looks_like_authors(left):
            continue
        if not _looks_like_title(right):
            continue
        return left, right, venue
    # 3) 单作者兜底：第一段像作者，第二段像标题
    if len(parts) >= 2 and _looks_like_authors(parts[0]) \
            and _looks_like_title(parts[1]):
        return (parts[0].strip(" .,;: "), parts[1].strip(" .,;: "),
                ". ".join(parts[2:]).strip(" .,;: ") or None)
    return None, None, None


def _authors_from_text(text):
    text = re.sub(r"^(?:and|&)\s+", "", text or "")
    parts = re.split(r",\s*|\s+and\s+|\s*&\s*", text)
    out = []
    for part in parts:
        part = part.strip(" .,;:")
        if len(part) >= 2 and part.lower() not in ("et al", "others"):
            out.append(part)
    return out[:12]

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
    if author_part:
        # Surname, F. M. 风格
        segs = re.findall(r"[A-Z][A-Za-z'’\-]{1,40},\s+(?:[A-Z]\.\s*){1,3}",
                          author_part)
        joined = "".join(segs)
        if segs and len(joined) >= 0.5 * len(author_part):
            authors = [s.strip() for s in segs]
        else:
            # GB/T 全大写姓 + 缩写名（SMITH J A, JONES B）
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
    entry["author_confidence"] = 0.9 if authors else 0.0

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
            # 优先用卷期页锚点：卷期页之前最后一句为期刊名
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
    # 兜底：常见 "Authors. Title. Venue, Year" 形态下上面的启发式可能把
    # 整段当作者，导致 title/journal 为空或标题被截成期刊名。
    # 只在 title/journal 缺失或标题可疑时启用，避免破坏已正确解析的条目。
    suspect_title = bool(re.match(
        r"^(Conference on|Proceedings|Proc\.|In\b|Advances in|arXiv|CoRR)",
        entry["title"] or "", re.I))
    if (not entry["title"]) or (not entry["journal"]) or \
            len(entry["title"]) < 8 or suspect_title:
        a2, t2, v2 = _split_ref_prefix(t)
        if t2 and (not entry["title"] or len(entry["title"]) < 8
                   or suspect_title):
            entry["title"] = t2[:400]
        if v2 and not entry["journal"]:
            entry["journal"] = v2[:300]
        if a2:
            a2_list = _authors_from_text(a2)
            if not entry.get("authors") or len(a2_list) > len(entry["authors"]):
                entry["authors"] = a2_list
    # 没有单独期刊串时再从全文尾部补卷期页
    if not entry.get("volume"):
        _, vol, issue, pages = _strip_vol_pages(t)
        entry["volume"] = vol
        entry["issue"] = issue
        entry["pages"] = pages
    cleaned = []
    for a in entry.get("authors") or []:
        a = str(a).strip(" .,;:")
        if len(a) > 40 and ". " in a:
            a = a.split(". ", 1)[0].strip(" .,;:")
        if a and a.lower() not in ("et al", "others"):
            cleaned.append(a)
    entry["authors"] = cleaned[:12]
    entry["type"] = entry.get("type") or _infer_type(entry["journal"] or "",
                                                     t.lower())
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
    else:
        entry["title"] = (entry.get("title") or rest.strip(" .,:：")[:400])
        after = ""
    gb = re.search(r"《(.+?)》", after)
    if gb:
        entry["journal"] = entry.get("journal") or gb.group(1)
    elif after:
        # 刊名 = 标签后到 年,卷(期):页 之前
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
    entry = {
        "index": index, "page": page, "block_id": block_id, "source": source,
        "printed_number": printed_number,
        "doi": dm.group(0).rstrip(".,;)]") if dm else None,
        "authors": [], "year": None, "title": "", "journal": "",
        "volume": None, "issue": None, "pages": None, "type": "journal",
        "raw": t, "confidence": {},
    }
    cjk_chars = len(CJK_RE.findall(t))
    if cjk_chars > 0 and cjk_chars / max(len(t), 1) > 0.25:
        entry = parse_cjk_entry(t, entry)
    else:
        entry = parse_english_entry(t, entry)
    entry["confidence"] = {
        "authors": entry.get("author_confidence", 0.0),
        "title": 0.7 if entry.get("title") else 0.0,
        "journal": 0.7 if entry.get("journal") else 0.0,
        "doi": 1.0 if entry.get("doi") else 0.0,
    }
    entry.pop("author_confidence", None)
    return entry


# ---------------------------------------------------------------- 去重

def _norm_doi(doi):
    return re.sub(r"[\s]+", "", (doi or "").lower()).rstrip(".,;)]")


def _norm_title(t):
    s = unicodedata.normalize("NFC", (t or "").lower())
    s = re.sub(r"[\W_]+", "", s, flags=re.UNICODE)
    return s


def _title_tokens(t):
    return set(re.findall(r"[\w一-鿿]+", (t or "").lower()))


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


def same_work(a, b):
    """判断两条目是否为同一文献；返回 (reason, confidence) 或 (None, 0)。"""
    da, db = _norm_doi(a.get("doi")), _norm_doi(b.get("doi"))
    if da and db and da == db:
        return "doi_equal", 1.0
    ta, tb = _norm_title(a.get("title")), _norm_title(b.get("title"))
    if ta and tb and len(ta) >= 12 and ta == tb:
        return "title_equal", 0.95
    sa, sb = _first_surname(a), _first_surname(b)
    if (a.get("year") and a.get("year") == b.get("year") and sa and sa == sb
            and ta and tb):
        toks_a, toks_b = _title_tokens(ta), _title_tokens(tb)
        if toks_a and toks_b:
            jac = len(toks_a & toks_b) / len(toks_a | toks_b)
            if jac >= 0.8:
                return "author_year_title_similar(Jaccard=%.2f)" % jac, 0.7
    return None, 0


def dedup_entries(entries):
    """三级判据去重；返回 (final_entries, dedup_report)。保留信息最全的一条。"""
    n = len(entries)
    used = set()
    final = []
    merge_groups = []
    for i in range(n):
        if i in used:
            continue
        group = [i]
        used.add(i)
        for j in range(i + 1, n):
            if j in used:
                continue
            reason, conf = same_work(entries[i], entries[j])
            if reason:
                group.append(j)
                used.add(j)
                merge_groups.append({
                    "keep_index": i, "merged_index": j, "reason": reason,
                    "confidence": conf,
                    "evidence": {
                        "keep_raw": (entries[i].get("raw") or "")[:160],
                        "merged_raw": (entries[j].get("raw") or "")[:160],
                        "keep_doi": entries[i].get("doi"),
                        "merged_doi": entries[j].get("doi"),
                    },
                })
        final.append(entries[i])
    for idx, e in enumerate(final):
        e["index"] = idx + 1
        e["status"] = "ok"
    # 重新挂合并信息（以保留条目为键）
    for g in merge_groups:
        for e in final:
            if e.get("_orig_index") == g["keep_index"]:
                e.setdefault("merged_from", []).append(g["merged_index"])
                e.setdefault("merge_reasons", []).append(g["reason"])
                e["status"] = "merged"
    report = {
        "input_count": n, "output_count": len(final),
        "merge_groups": merge_groups,
        "rules": [
            "doi_equal：DOI 归一化后相同（置信 1.0）",
            "title_equal：标题归一化后相同且长度≥12（置信 0.95）",
            "author_year_title_similar：第一作者姓+年份相同且标题词元 Jaccard≥0.8（置信 0.7）",
        ],
        "note": "判据可解释可复核；Jaccard 0.6–0.8 的疑似重复单独列在 review_candidates，避免误合并同名作者的不同文献。",
    }
    review = []
    for i in range(n):
        for j in range(i + 1, n):
            if i in used and j in used:
                continue
            if _first_surname(entries[i]) == _first_surname(entries[j]) \
                    and entries[i].get("year") == entries[j].get("year") \
                    and entries[i].get("year"):
                ta, tb = _norm_title(entries[i].get("title")), _norm_title(
                    entries[j].get("title"))
                if ta and tb:
                    toks_a, toks_b = _title_tokens(ta), _title_tokens(tb)
                    if toks_a and toks_b:
                        jac = len(toks_a & toks_b) / len(toks_a | toks_b)
                        if 0.6 <= jac < 0.8:
                            review.append({"index_a": i, "index_b": j,
                                           "jaccard": round(jac, 2)})
    report["review_candidates"] = review
    return final, report


# ---------------------------------------------------------------- 一致性检查

def _list_is_alphabetical(entries):
    """文献表是否按第一作者姓字母序排列（ACM/APA 常见；此时正文编号按列表顺序，
    首次出现乱序与重编号提案不适用）。"""
    # 只保留单词语姓氏；跳过机构作者等非人名残片（"IDP Authors" 等）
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


def _entry_keys(entries):
    """(第一作者姓小写, 年份) → [条目索引...]"""
    keys = {}
    for e in entries:
        s = _first_surname(e)
        y = str(e.get("year") or "")
        if s and y:
            keys.setdefault((s, y), []).append(e.get("index"))
    return keys


def check_consistency(intext, entries, dedup_report, style, num_map=None,
                      alphabetical=False):
    """正文引用 ↔ 文献表一致性检查，返回 issues 列表。

    num_map：印刷编号 → 重排后条目索引（文献表印刷编号不连续时用于解析正文编号）。
    alphabetical：文献表为字母序时跳过“首次出现乱序”（该检查不适用于字母序列表）。
    """
    issues = []
    seq = 0

    def add(typ, severity, page, block_id, quote, detail, suggestion,
            marker=None):
        nonlocal seq
        seq += 1
        issues.append({
            "id": "iss-%02d" % seq, "type": typ, "severity": severity,
            "page": page, "block_id": block_id,
            "quote": (quote or "")[:200], "detail": detail,
            "suggestion": suggestion, "marker": marker,
        })

    def resolve(n):
        if not num_map:
            return n
        if n in num_map:
            return num_map[n]
        # 印刷编号缺失的条目按列表序号兜底
        return n if 1 <= n <= n_entries else None

    numeric = [c for c in intext if c["kind"] in ("numeric", "superscript")]
    ay = [c for c in intext if c["kind"] in ("author_year", "narrative")]
    n_entries = len(entries)

    # 样式混用
    if numeric and ay:
        add("mixed_citation_styles", "warning",
            ay[0]["page"], ay[0]["block_id"], ay[0]["sentence"],
            "正文同时出现顺序编码（%d 处）与著者-出版年（%d 处）引用，目标样式为 %s"
            % (len(numeric), len(ay), style),
            "统一为一种引用制式；切换时同步更新正文标记与文献表排序。",
            marker=ay[0]["marker"])

    # 数字制检查
    cited = set()
    first_use = {}
    for c in numeric:
        for num in c["numbers"]:
            cited.add(num)
            if num not in first_use:
                first_use[num] = (c["page"] or 0,
                                  c.get("block_order", 0), c["position"])
    if numeric:
        # 缺失：正文引用了列表没有的编号
        for c in numeric:
            for num in c["numbers"]:
                target = resolve(num)
                if target is None or target < 1 or target > n_entries:
                    add("missing_reference", "error", c["page"], c["block_id"],
                        c["sentence"],
                        "正文引用 [%d]，但文献表只有 %d 条，找不到对应条目" % (
                            num, n_entries),
                        "补入对应文献并重排编号，或修正正文编号。", marker=c["marker"])
        # 未引用（有印刷编号时按印刷编号判，否则按列表序号）
        if num_map:
            uncited = []
            for e in entries:
                p = e.get("printed_number")
                if p is not None:
                    if p not in cited:
                        uncited.append(p)
                elif e.get("index") not in cited:
                    uncited.append(e["index"])
        else:
            uncited = [i for i in range(1, n_entries + 1) if i not in cited]
        if uncited:
            first_e = entries[0] if entries else {}
            add("uncited_reference", "warning", first_e.get("page"),
                first_e.get("block_id"), (first_e.get("raw") or "")[:200],
                "文献表条目 %s 未在正文中被引用" % uncited[:20],
                "补上正文引用，或从文献表中删除该条目。", marker="[%s]" % uncited[0])
        # 编号缺口（依据印刷编号；无印刷编号或已去重合并时跳过——
        # 合并后缺口属预期，由 renumbering_proposal/duplicate_reference 处理）
        dedup_merged = bool((dedup_report or {}).get("merge_groups"))
        if num_map and not dedup_merged:
            present = sorted(num_map)
            expect = list(range(min(present), max(present) + 1))
            if present != expect:
                first_e = entries[0] if entries else {}
                add("numbering_gap", "error", first_e.get("page"),
                    first_e.get("block_id"), (first_e.get("raw") or "")[:200],
                    "文献表印刷编号不连续：实际 %s" % present[:20],
                    "重排文献表编号，并同步正文全部引用标记。")
        # 首次出现乱序（按解析后的条目编号比较；字母序文献表跳过）
        if not alphabetical:
            order = sorted(first_use.items(),
                           key=lambda kv: (kv[1][0], kv[1][1], kv[1][2]))
            seen = []
            bad = []
            for num, _ in order:
                target = resolve(num)
                if target is None:
                    continue
                for s in seen:
                    if s > target:
                        bad.append((s, target))
                seen.append(target)
            if bad:
                c0 = numeric[0]
                add("first_use_out_of_order", "warning", c0["page"],
                    c0["block_id"], c0["sentence"],
                    "引用首次出现顺序与编号顺序不一致（后引用编号先出现）：%s"
                    % bad[:5],
                    "按首次出现顺序重排编号（renumbering_proposal 已给出新旧映射）。")
        # 上标引用提示
        sup = [c for c in numeric if c["kind"] == "superscript"]
        if sup:
            add("superscript_uncertain", "info", sup[0]["page"],
                sup[0]["block_id"], sup[0]["sentence"],
                "%d 处引用由上标排版位推断（置信 0.5），可能混入单位幂次等噪声"
                % len(sup),
                "以上标编号制提交前，人工复核这些标记是否为引用。",
                marker=sup[0]["marker"])
        # 段落末尾集中引用提示
        end_cites = [c for c in numeric if c["at_paragraph_end"]]
        if end_cites:
            add("citation_at_paragraph_end", "info", end_cites[0]["page"],
                end_cites[0]["block_id"], end_cites[0]["sentence"],
                "%d 处引用位于段落末尾（或图表注附近），可能整段共用同一来源"
                % len(end_cites),
                "逐句核对：只有真正需要来源支撑的句子才保留引用，避免整段末尾挂一堆引用。",
                marker=end_cites[0]["marker"])

    # 著者-出版年检查
    if ay and entries:
        keys = _entry_keys(entries)
        for c in ay:
            for it in c["items"]:
                surname = it["author"].split()[0].lower() if it["author"] else ""
                key = (surname, it["year"])
                if key not in keys:
                    add("missing_reference", "error", c["page"], c["block_id"],
                        c["sentence"],
                        "正文引用 (%s, %s) 在文献表中找不到对应条目" % (
                            it["author"], it["year"]),
                        "核对姓名拼写与年份；若为同作者多年份文献，需加 a/b 后缀。",
                        marker=c["marker"])
                else:
                    matches = keys[key]
                    if len(matches) > 1:
                        add("year_suffix_ambiguity", "warning", c["page"],
                            c["block_id"], c["sentence"],
                            "(%s, %s) 对应文献表多条（%s），正文未用 %sa/%sb 区分"
                            % (it["author"], it["year"], matches, it["year"]),
                            "正文与文献表统一加年份后缀（如 2020a/2020b）。",
                            marker=c["marker"])
        cited_keys = set()
        for c in ay:
            for it in c["items"]:
                cited_keys.add((it["author"].split()[0].lower(), it["year"]))
        uncited_ay = [e.get("index") for e in entries
                      if (_first_surname(e), str(e.get("year") or ""))
                      not in cited_keys and _first_surname(e)]
        if uncited_ay:
            first_e = entries[0]
            add("uncited_reference", "warning", first_e.get("page"),
                first_e.get("block_id"), (first_e.get("raw") or "")[:200],
                "文献表条目 %s 未在正文中被引用" % uncited_ay[:20],
                "补上正文引用，或从文献表中删除。")

    # 去重结论
    for g in dedup_report.get("merge_groups") or []:
        add("duplicate_reference", "warning", None, None,
            "条目 %d 与 %d：%s（置信 %.2f）" % (g["keep_index"],
                                                g["merged_index"], g["reason"],
                                                g["confidence"]),
            "同一文献出现多条记录，已按判据归并：%s" % g["reason"],
            "确认合并依据后删除重复条目，并同步正文引用编号。",
            marker="[%d]/[%d]" % (g["keep_index"], g["merged_index"]))
    for rc in dedup_report.get("review_candidates") or []:
        add("duplicate_reference_candidate", "info", None, None,
            "条目 %d 与 %d 标题相似（Jaccard=%.2f），未自动合并"
            % (rc["index_a"], rc["index_b"], rc["jaccard"]),
            "疑似重复但未达自动合并阈值，避免误合并同名作者的不同文献。",
            "人工确认是否同一文献后再决定合并。")

    # 条目格式一致性（≥3 条才评估）
    if len(entries) >= 3:
        has_doi = [i + 1 for i, e in enumerate(entries) if e.get("doi")]
        no_doi = [i + 1 for i, e in enumerate(entries) if not e.get("doi")]
        if has_doi and no_doi and len(no_doi) <= len(has_doi):
            first_e = entries[no_doi[0] - 1]
            add("format_inconsistent", "warning", first_e.get("page"),
                first_e.get("block_id"), (first_e.get("raw") or "")[:200],
                "条目 %s 缺少 DOI，而多数条目（%d/%d）含 DOI" % (
                    no_doi[:8], len(has_doi), len(entries)),
                "补齐 DOI（可经 Crossref 查询），或说明来源为无 DOI 的文献类型。")
        ends = [bool(re.search(r"[.．]$", (e.get("raw") or "").strip()))
                for e in entries]
        if ends and not all(ends):
            idx = [i + 1 for i, v in enumerate(ends) if not v][0]
            e0 = entries[idx - 1]
            add("format_inconsistent", "info", e0.get("page"),
                e0.get("block_id"), (e0.get("raw") or "")[:200],
                "条目 %d 结尾标点与其他条目不一致" % idx,
                "统一条目结尾标点（APA/IEEE/GB-T 均以句点结尾）。")
    return issues


# ---------------------------------------------------------------- 映射与报告

def build_citation_map(intext, entries, style, num_map=None):
    """正文引用 ↔ 文献表映射 + 重编号提案。"""
    mapping = []
    entry_keys = _entry_keys(entries)

    def resolve(n):
        if not num_map:
            return n
        if n in num_map:
            return num_map[n]
        return n if 1 <= n <= len(entries) else None

    for c in intext:
        maps_to = []
        status = "ok"
        matched_by = None
        if c["kind"] in ("numeric", "superscript"):
            matched_by = "number"
            for num in c["numbers"]:
                target = resolve(num)
                if target is not None and 1 <= target <= len(entries):
                    e = entries[target - 1]
                    maps_to.append({"entry_index": target, "authors": e.get("authors"),
                                    "year": e.get("year"),
                                    "title": (e.get("title") or "")[:80]})
                else:
                    status = "missing"
                    maps_to.append({"entry_index": num, "note": "文献表无此条目"})
        else:
            matched_by = "author_year"
            for it in c["items"]:
                surname = it["author"].split()[0].lower() if it["author"] else ""
                hits = entry_keys.get((surname, it["year"]), [])
                if not hits:
                    status = "missing"
                    maps_to.append({"author": it["author"], "year": it["year"],
                                    "note": "文献表无此条目"})
                elif len(hits) == 1:
                    e = entries[hits[0] - 1]
                    maps_to.append({"entry_index": hits[0],
                                    "authors": e.get("authors"),
                                    "year": e.get("year"),
                                    "title": (e.get("title") or "")[:80]})
                else:
                    status = "ambiguous"
                    maps_to.append({"author": it["author"], "year": it["year"],
                                    "entry_indexes": hits,
                                    "note": "同名同年多条，需 a/b 后缀"})
        mapping.append({
            "marker": c["marker"], "kind": c["kind"], "page": c["page"],
            "block_id": c["block_id"], "source": c["source"],
            "sentence": c["sentence"], "maps_to": maps_to,
            "status": status, "matched_by": matched_by,
            "confidence": c["confidence"],
        })

    # 重编号提案：按首次出现顺序给数字制编号重排
    renumber = {}
    first_use = {}
    for c in mapping:
        if c["kind"] not in ("numeric", "superscript"):
            continue
        for num in [x["entry_index"] for x in c["maps_to"]
                    if isinstance(x.get("entry_index"), int)
                    and not x.get("note")]:
            if num not in first_use:
                first_use[num] = c
    ordered = sorted(first_use, key=lambda n: (first_use[n]["page"] or 0,
                                               mapping.index(first_use[n])))
    for new, old in enumerate(ordered, start=1):
        if new != old:
            renumber[old] = new
    proposal = renumber or None
    if proposal:
        mapping.append({
            "marker": "renumbering_proposal", "kind": "meta",
            "page": None, "block_id": None, "source": "analyzer",
            "sentence": "", "maps_to": [],
            "status": "ok", "matched_by": "first_use_order",
            "confidence": 0.8,
            "renumbering": {"old_to_new": proposal,
                            "note": "按首次出现顺序重排编号；应用后需同步文献表顺序。"},
        })
    return mapping, proposal


def infer_style_from_intext(intext):
    n_num = len([c for c in intext if c["kind"] in ("numeric", "superscript")])
    n_ay = len([c for c in intext if c["kind"] in ("author_year", "narrative")])
    if n_ay > n_num:
        return "apa"
    return "ieee"


def detect_style(case=None, task_text=None):
    """从 case.json / task.md 文本检测目标样式；返回 (style_key, reasons)。"""
    texts = [task_text or "", json.dumps(case, ensure_ascii=False) if case else ""]
    for key in ("gbt7714", "apa", "ieee"):
        for hint in styles_mod.STYLE_HINTS[key]:
            for text in texts:
                if re.search(hint, text, re.IGNORECASE):
                    return key, ["命中样式关键词 %r" % hint]
    return None, []


def analyze_doc(doc, style_hint=None, extra_entries=None,
                manuscript_blocks=None, case=None, task_text=None):
    """对一个 parse.json 文档做完整引用分析，返回 citation report。"""
    entries = list(extra_entries or [])
    entry_page = None
    entry_block = None
    if not entries:
        for i, r in enumerate(doc.get("document", {}).get("references") or []):
            printed = r.get("printed_number")
            try:
                printed = int(printed) if printed is not None else None
            except (TypeError, ValueError):
                printed = None
            entries.append(parse_reference_entry(
                r.get("text") or "", index=i + 1, page=r.get("page"),
                block_id=r.get("block_id"), source="pdf", printed_number=printed))
        if entries:
            entry_page = entries[0].get("page")
            entry_block = entries[0].get("block_id")
    for i, e in enumerate(entries):
        if e.get("index") is None:
            e["index"] = i + 1
        e["_orig_index"] = i
    style, style_reasons = detect_style(case, task_text) if (
        case is not None or task_text is not None) else (None, [])
    if style_hint:
        s = styles_mod.normalize_style(style_hint)
        if s:
            style, style_reasons = s, style_reasons + ["外部指定样式 %s" % style_hint]

    blocks = collect_citable_blocks(doc)
    intext = extract_intext_citations(blocks)
    if manuscript_blocks:
        intext += extract_intext_citations(manuscript_blocks)
    if not style:
        style = infer_style_from_intext(intext)
        style_reasons.append("未指定样式：按正文引用形态推断（数字制→ieee/著者年→apa）")

    final_entries, dedup = dedup_entries(entries)
    for e in final_entries:
        e["formatted"] = styles_mod.format_reference(e, style)
        e.pop("_orig_index", None)

    # 印刷编号 → 重排后索引（存在印刷编号即建立映射；缺失者按列表序号兜底）
    num_map = None
    printed_nums = [e.get("printed_number") for e in final_entries]
    if any(p is not None for p in printed_nums):
        num_map = {p: e["index"] for p, e in zip(printed_nums, final_entries)
                   if p is not None}

    alphabetical = _list_is_alphabetical(final_entries)
    issues = check_consistency(intext, final_entries, dedup, style, num_map,
                               alphabetical=alphabetical)
    mapping, renumber = build_citation_map(intext, final_entries, style,
                                           num_map)
    if alphabetical and renumber:
        renumber = None  # 字母序文献表的编号本就按列表顺序，不做重编号提案

    n_error = len([i for i in issues if i["severity"] == "error"])
    n_warn = len([i for i in issues if i["severity"] == "warning"])
    report = {
        "tool": {"name": "citation_analyzer", "version": TOOL_VERSION},
        "style": style,
        "style_name": styles_mod.STYLES.get(style, {}).get("name", style),
        "style_reasons": style_reasons,
        "in_text_citations": intext,
        "entries": final_entries,
        "dedup_report": dedup,
        "formatted_references": [{
            "index": e["index"], "formatted": e["formatted"],
            "style": style, "doi": e.get("doi"), "type": e.get("type"),
            "authors": e.get("authors"), "year": e.get("year"),
            "title": e.get("title"), "journal": e.get("journal"),
            "volume": e.get("volume"), "issue": e.get("issue"),
            "pages": e.get("pages"), "page": e.get("page"),
            "block_id": e.get("block_id"), "source": e.get("source"),
            "printed_number": e.get("printed_number"),
            "status": e.get("status", "ok"),
            "merged_from": e.get("merged_from", []),
            "merge_reasons": e.get("merge_reasons", []),
            "raw": e.get("raw", ""),
            "confidence": e.get("confidence", {}),
        } for e in final_entries],
        "citation_map": mapping,
        "citation_issues": issues,
        "renumbering_proposal": renumber,
        "reference_list_order": ("alphabetical" if alphabetical else
                                 "first_use_or_unknown"),
        "entry_page_hint": {"page": entry_page, "block_id": entry_block},
        "summary": {
            "in_text_citation_count": len(intext),
            "numeric_markers": len([c for c in intext
                                    if c["kind"] in ("numeric", "superscript")]),
            "author_year_markers": len([c for c in intext
                                        if c["kind"] in ("author_year",
                                                         "narrative")]),
            "entry_count": len(final_entries),
            "dedup_merged": dedup["output_count"] != dedup["input_count"],
            "dedup_input_count": dedup["input_count"],
            "issue_count": len(issues),
            "error_count": n_error,
            "warning_count": n_warn,
            "renumbering_needed": bool(renumber),
        },
    }
    return report


# ---------------------------------------------------------------- 稿件注释

def annotate_text(text, mappings, source="manuscript"):
    """在每条引用标记后插入注释（可编辑稿件：注释不影响正文可读性）。"""
    spans = []
    for m in mappings:
        for pos in re.finditer(re.escape(m["marker"]), text):
            spans.append((pos.start(), pos.end(), m))
    spans.sort(key=lambda x: -x[0])
    for s, e, m in spans:
        if m["kind"] == "meta":
            continue
        target = m.get("maps_to") or []
        desc = "; ".join(
            ("文献[%s] %s (%s)" % (t.get("entry_index"),
                                   (t.get("authors") or [""])[0]
                                   if t.get("authors") else "?",
                                   t.get("year") or "?"))
            if isinstance(t, dict) and t.get("entry_index") else str(t)
            for t in target[:3])
        note = " <!--引用 %s → %s | %s-->" % (m["marker"], desc or "?",
                                              m["status"])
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


def render_citation_report(report):
    """人类可读的引用分析报告（Markdown）。"""
    lines = ["# 引用与参考文献分析报告", ""]
    lines.append("- 目标样式：%s（%s）" % (report["style_name"], report["style"]))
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
            lines.append("- **%s**（%s）`%s` p.%s：%s" % (
                i["type"], i["severity"], i["id"], i.get("page"), i["detail"]))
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
        for old, new in sorted(report["renumbering_proposal"].items()):
            lines.append("- 旧编号 %d → 新编号 %d" % (old, new))
    return "\n".join(lines) + "\n"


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
                                                errors="replace"))
    for p in args.ris:
        extra += parse_ris(Path(p).read_text(encoding="utf-8",
                                             errors="replace"))
    ms_blocks = None
    if args.manuscript:
        text = Path(args.manuscript).read_text(encoding="utf-8",
                                               errors="replace")
        ms_blocks = text_to_blocks(text, source=Path(args.manuscript).name)
    report = analyze_doc(doc, style_hint=args.style, extra_entries=extra or None,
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
