#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
论文结构化笔记生成器：把 pdf_structure 的 *.parse.json 转成可检索、可比较、可回查的笔记。

对得上：section_notes 与论文原章节一一对齐（含承接关系 next_section），不套通用模板。
留得住：paper_card 覆盖研究问题/背景/方法/数据/关键结果/局限/结论，全部逐字引用原文句。
找得回：每条笔记带 page + block_id（表格/图带 artifact_id），quote 可从原 block 复核。
用得上：notes.json 可检索（search）、多篇并排比较（compare）、渲染成 notes.md 供人阅读。

确定性优先：自动填充的值都是原文逐字句 + 锚点；无法判定时留 null（= pending），
由 Agent 依据候选项（paper_card_candidates）补答。不编造原文没有的内容。

用法：
  python3 notes.py build --parse paper.parse.json --out paper.notes.json [--md paper.notes.md]
  python3 notes.py search --notes paper.notes.json [--kind result] [--grep "关键字"]
  python3 notes.py compare --notes a.notes.json b.notes.json
"""

import argparse
import json
import re
import sys
from pathlib import Path

TOOL_VERSION = "1.0.0"

# 论文卡片的语义槽：结构信息自动填，语义槽优先用信号句（逐字引用）自动填
SEMANTIC_SLOTS = ["research_question", "background", "methods", "data",
                  "key_results", "limitations", "conclusion"]

# 各语义槽的信号句模式（按特异性从高到低排序）
SIGNALS = {
    "research_question": [
        r"\b(?:RQ\s*[1-9]\b|research\s+question)",
        r"\bwe\s+(?:aim|seek)\s+to\b",
        r"\bthis\s+paper\s+(?:aims|seeks|addresses|investigates|studies|explores)\b",
        r"\bwe\s+(?:address|investigate|study|explore|examine)\b",
        r"\b(?:the\s+)?(?:goal|objective)\s+of\s+this\b",
        r"\bwe\s+ask\b",
    ],
    "background": [
        r"\b(?:in\s+)?recent\s+years\b",
        r"\bexisting\s+(?:methods|approaches|works?|studies|systems|benchmarks)\b",
        r"\bprior\s+work\b",
        r"\bhowever\s*[,;]\s*(?:they|these|existing|current|most)\b",
        r"\bsuffer(?:s|ing)?\s+from\b",
        r"\bremains?\s+(?:a\s+)?(?:challenge|open|limited)\b",
        r"\b(?:limitations?|shortcomings?)\s+of\b",
    ],
    "methods": [
        r"\bwe\s+(?:propose|introduce|present)\b",
        r"\b(?:this\s+paper|we)\s+(?:design|develop)\w*\b",
        r"\bour\s+(?:method|approach|framework|model|pipeline|paradigm)\b",
        r"\bproposed\s+(?:method|framework|approach|model|paradigm)\b",
        r"\bwe\s+(?:employ|adopt|apply|train|build|use|leverage)\b",
    ],
    "data": [
        r"\bwe\s+(?:collect|curate|gather|annotate|construct|filter)\b",
        r"\b(?:dataset|corpus|corpora|benchmark)\b.{0,60}\b(?:consists?|contains?|comprises?|includes?|with)\b",
        r"\bconsists?\s+of\s+\d",
        r"\b\d[\d,]*\s+(?:papers|articles|documents|samples|images|videos|participants|patients)\b",
        r"\b(?:dataset|corpus|corpora|benchmark)\s+(?:of|is|contains?)\b",
    ],
    "key_result": [
        r"\bwe\s+(?:show|find|observe|demonstrate|report)\b",
        r"\bresults?\s+(?:show|demonstrate|indicate|suggest|reveal|highlight)\b",
        r"\b(?:outperform|surpass|exceed)s?\b",
        r"\bachiev\w+\s+(?:state-of-the-art|sota|the\s+best|an?\s+[\d.]+\s*%)\b",
        r"\bimproves?\s+(?:by|over|upon)\b",
        r"\b(?:performance|accuracy|quality)\s+(?:of|is|gains?|drops?)\b",
    ],
    "limitation": [
        r"\b(?:limitations?|shortcomings?)\b",
        r"\bfuture\s+work\b",
        r"\bwe\s+(?:do|did)\s+not\b",
        r"\b(?:does|do|did)\s+not\s+(?:address|consider|explore|cover)\b",
        r"\bremains?\s+(?:open|unclear|unexplored|for\s+future)\b",
        r"\b(?:beyond|outside)\s+the\s+scope\b",
    ],
    "conclusion": [
        r"\bwe\s+conclude\b",
        r"\bin\s+summary\b",
        r"\bto\s+summarize\b",
        r"\boverall\s*[,;]\b",
        r"\b(?:this\s+paper|our\s+work)\s+(?:demonstrates?|shows?|presents?)\b",
    ],
}

# 句子切分：句末标点 + 大写/数字/引号/中文开头；排除常见缩写
_SENT_RE = re.compile(
    r"(?<=[.!?。！？])"
    r"(?<!Fig)(?<!fig)(?<!Eq)(?<!vs)(?<!cf)(?<!al)(?<!No)(?<!no)"
    r"(?<!etc)(?<!e\.g)(?<!i\.e)"
    r"\s+(?=[A-Z0-9“‘\"'(\\[]|[一-鿿])"
)

# 术语：长全称 (缩写) / 缩写 (全称) / 中文（缩写）/ 高频独立缩写
ABBR_LONG_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9&+\-/]*(?:\s+[A-Za-z0-9&+\-/]+){0,6}?)\s+\(([A-Z][A-Z0-9+\-/]{2,12})\)")
ABBR_REV_RE = re.compile(r"\b([A-Z][A-Z0-9+\-/]{2,12})\s*\(([^()]{3,80})\)")
CH_TERM_RE = re.compile(r"([一-鿿A-Za-z0-9·]{2,30})（([A-Z0-9]{2,12})）")
STANDALONE_RE = re.compile(r"\b[A-Z]{2,8}\b")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
ARXIV_RE = re.compile(r"arXiv:(\d{4}\.\d{4,5})")
VENUE_RE = re.compile(r"\bIn\s+(Proceedings\s+of\s+[^,]{0,140})")

# 不作为术语收录的常见词
TERM_STOP = {"THE", "AND", "FOR", "VIA", "ARE", "WAS", "HAS", "OUR", "NEW",
             "ALL", "ONE", "TWO", "HIS", "HER", "ITS", "FROM", "WITH", "INTO",
             "OVER", "EACH", "MORE", "THAN", "THIS", "THAT", "THESE", "THOSE",
             "NOT", "NOR", "BUT", "MAY", "CAN", "WILL", "WWW", "HTTP", "HTTPS",
             "URL", "EACH"}

SECTION_KINDS = [
    ("abstract", ("abstract", "summary", "摘要")),
    ("intro", ("intro", "background", "引言", "背景")),
    ("methods", ("method", "approach", "framework", "model", "paradigm", "方法", "construction")),
    ("data", ("data", "dataset", "benchmark", "collection", "数据", "构造")),
    ("results", ("result", "experiment", "evaluation", "analysis", "结果", "实验")),
    ("discussion", ("discussion", "讨论")),
    ("conclusion", ("conclusion", "结论", "总结")),
    ("related", ("related", "相关")),
]

# 语义槽 → 章节类别优先级（越小越优先；99 = 不取该章节）
SLOT_SCOPE = {
    "research_question": {"abstract": 0, "intro": 1},
    "background": {"abstract": 0, "intro": 0, "related": 1},
    "methods": {"methods": 0, "abstract": 1, "intro": 1},
    "data": {"data": 0, "methods": 1, "abstract": 2, "intro": 2},
    "key_result": {"results": 0, "abstract": 1, "discussion": 1, "conclusion": 2},
    "limitation": {"discussion": 0, "conclusion": 0, "results": 1},
    "conclusion": {"conclusion": 0, "discussion": 1},
}


def norm(t):
    return re.sub(r"\s+", " ", t or "").strip()


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def split_sentences(text):
    """按句末标点切句；过滤过短碎片（保留原文子串，可回查）。"""
    parts = _SENT_RE.split(text)
    out = []
    for p in parts:
        p = norm(p)
        if len(p) >= 40:
            out.append(p)
    return out


def section_kind(title):
    t = norm(title).lower()
    for kind, kws in SECTION_KINDS:
        if any(k in t for k in kws):
            return kind
    return "other"


def kind_of_sentence(text):
    """返回句子命中的第一个信号 kind（按 SIGNALS 顺序）。"""
    for kind in SEMANTIC_SLOTS:
        # 输出槽名用复数（key_results/limitations），信号表用单数；兼容两者
        patterns = SIGNALS.get(kind) or SIGNALS.get(kind.rstrip("s")) or []
        for i, rx in enumerate(patterns):
            if re.search(rx, text, re.I):
                return kind, i
    return None, None


def blocks_in_section(doc, section):
    """收集属于某章节的正文块（按章节路径前缀匹配）。

    返回 [(page, block), ...]：block 字典本身不带页码，页码随块一起返回，
    避免下游证据锚点的 page 字段为 null。
    """
    sid = section.get("block_id")
    out = []
    started = False
    levels = {s.get("block_id"): s.get("level", 1)
              for s in doc["document"].get("sections", [])}
    for pg in doc.get("pages", []):
        if pg.get("page", 0) < section.get("page", 0):
            continue
        for b in pg.get("blocks", []):
            if b.get("id") == sid:
                started = True
                continue
            if not started:
                continue
            if b.get("type") == "heading":
                lv = levels.get(b.get("id"))
                if lv is None or lv <= section.get("level", 1):
                    break
                continue
            out.append((pg.get("page"), b))
    return out


def iter_body_blocks(doc):
    """按阅读顺序输出正文类块（排除图注/脚注/图内标签/标题）。"""
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("type") in ("body", "footnote"):
                yield pg.get("page"), b


def first_sentence_of(doc, section):
    """章节内第一个正文句（作为章节目的句候选）。"""
    blocks = blocks_in_section(doc, section)
    for pg_page, b in blocks:
        sents = split_sentences(b.get("text", ""))
        if sents:
            return sents[0], pg_page, b.get("id"), b.get("bbox")
    return None, None, None, None


def mine_terms(doc):
    """术语/缩写索引：定义句 = 首次出现的句子。"""
    pages = doc.get("pages", [])
    block_seq = []
    for pg in pages:
        for b in pg.get("blocks", []):
            if b.get("type") in ("body", "heading", "caption"):
                block_seq.append((pg.get("page"), b))
    full = {}
    for pno, b in block_seq:
        text = b.get("text", "")
        for m in ABBR_LONG_RE.finditer(text):
            long_form = norm(m.group(1))
            abbr = m.group(2)
            if len(long_form.split()) > 8:
                continue
            full.setdefault(abbr, {"expansion": long_form,
                                   "page": pno, "block_id": b.get("id"),
                                   "bbox": b.get("bbox"), "text": text})
        for m in ABBR_REV_RE.finditer(text):
            abbr, expansion = m.group(1), norm(m.group(2))
            if not expansion or expansion[0].islower() or len(expansion) < 3:
                continue
            full.setdefault(abbr, {"expansion": expansion,
                                   "page": pno, "block_id": b.get("id"),
                                   "bbox": b.get("bbox"), "text": text})
        for m in CH_TERM_RE.finditer(text):
            abbr = m.group(2)
            full.setdefault(abbr, {"expansion": norm(m.group(1)),
                                   "page": pno, "block_id": b.get("id"),
                                   "bbox": b.get("bbox"), "text": text})
    # 独立缩写出现次数（≥3 次且不在停用表）
    counts = {}
    for pno, b in block_seq:
        for m in STANDALONE_RE.finditer(b.get("text", "")):
            w = m.group(0)
            if w in TERM_STOP or len(w) < 3:
                continue
            counts[w] = counts.get(w, 0) + 1
    for w, c in counts.items():
        if c < 3:
            continue
        full.setdefault(w, {"expansion": None, "page": None, "block_id": None,
                            "bbox": None, "text": None})
    terms = []
    for abbr, info in sorted(full.items()):
        if info["text"] is None:
            # 找首次出现块
            for pno, b in block_seq:
                if re.search(r"\b%s\b" % re.escape(abbr), b.get("text", "")):
                    info["page"], info["block_id"], info["bbox"], info["text"] = \
                        pno, b.get("id"), b.get("bbox"), b.get("text")
                    break
        definition = None
        if info["text"]:
            for sent in split_sentences(info["text"]):
                if re.search(r"\b%s\b" % re.escape(abbr), sent):
                    definition = sent
                    break
        terms.append({
            "term": abbr,
            "expansion": info["expansion"] or "",
            "kind": "abbreviation",
            "first_page": info["page"] or "",
            "first_block": info["block_id"] or "",
            "bbox": info["bbox"],
            "definition_quote": definition or "",
            "occurrences": counts.get(abbr, 0),
            "confidence": 0.9 if info["expansion"] else 0.5,
        })
    return terms


def build_notes(doc):
    """parse.json 文档 → 笔记 dict。"""
    d = doc.get("document", {})
    src = doc.get("source", {})
    warnings = []
    sections = d.get("sections", []) or []

    # ---- 章节对齐的段落序列与关键句 ----
    sec_blocks = {}
    for s in sections:
        if s.get("block_id") is None:
            continue
        sec_blocks[s["block_id"]] = blocks_in_section(doc, s)

    all_sentences = []  # {kind, sig_idx, quote, page, block_id, bbox, section, section_kind}
    for s in sections:
        sk = section_kind(s.get("title", ""))
        for pg_page, b in sec_blocks.get(s["block_id"], []):
            for sent in split_sentences(b.get("text", "")):
                kind, idx = kind_of_sentence(sent)
                if kind:
                    all_sentences.append({
                        "kind": kind, "sig_idx": idx, "quote": sent,
                        "page": pg_page, "block_id": b.get("id"),
                        "bbox": b.get("bbox"),
                        "section": s.get("title", ""), "section_kind": sk,
                    })

    def _scope(slot):
        return SLOT_SCOPE.get(slot) or SLOT_SCOPE.get(slot.rstrip("s")) or {}

    def pick(slot, top_n=1):
        """按章节范围优先级 + 信号优先级选句。"""
        scope = _scope(slot)
        cands = []
        for it in all_sentences:
            if it["kind"] != slot:
                continue
            rank = scope.get(it["section_kind"], 99)
            if rank >= 99:
                continue
            cands.append((rank, it["sig_idx"], it["page"],
                          it["block_id"], it))
        cands.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
        return [c[4] for c in cands[:top_n]]

    def fallback_for(slot):
        """无信号句时的确定性兜底：取最相关章节的首句（仍为原文逐字句）。"""
        scope = _scope(slot)
        best, best_rank = None, 99
        for s in sections:
            rank = scope.get(section_kind(s.get("title", "")), 99)
            if rank < best_rank:
                best_rank, best = rank, s
        if best is None:
            return None
        quote, pno, bid, bbox = first_sentence_of(doc, best)
        if not quote:
            return None
        return {"quote": quote, "page": pno, "block_id": bid, "bbox": bbox,
                "section": best.get("title", ""), "signal": "fallback"}

    # ---- 论文卡片 ----
    card = {
        "title": d.get("title") or "",
        "title_block": d.get("title_block") or "",
        "authors": d.get("authors") or [],
        "affiliations": d.get("affiliations") or [],
        "venue": "",
        "year": "",
        "doi": "",
        "arxiv_id": "",
    }
    slot_sources = {}
    card_candidates = {}
    for slot in SEMANTIC_SLOTS:
        cands = pick(slot, top_n=3)
        card_candidates[slot] = [{
            "quote": c["quote"], "page": c["page"], "block_id": c["block_id"],
            "section": c["section"], "signal": c["kind"],
        } for c in cands]
        chosen = cands[0] if cands else None
        src_kind = "signal" if cands else None
        if not cands:
            fb = fallback_for(slot)
            if fb:
                chosen, src_kind = fb, "fallback"
        if not chosen:
            # 材料确实没有可抽取内容：写明“原文未报告”，不留 null、不编造
            card[slot] = "原文未报告"
            slot_sources[slot] = None
            warnings.append("论文卡片槽 `%s` 无原文信号句，已标注“原文未报告”，需人工确认" % slot)
            continue
        if slot in ("key_results", "conclusion"):
            if cands:
                card[slot] = [c["quote"] for c in cands]
                slot_sources[slot] = [{"page": c["page"], "block_id": c["block_id"],
                                       "bbox": c["bbox"], "quote": c["quote"]}
                                      for c in cands]
            else:
                card[slot] = [chosen["quote"]]
                slot_sources[slot] = [{"page": chosen["page"], "block_id": chosen["block_id"],
                                       "bbox": chosen["bbox"], "quote": chosen["quote"]}]
        else:
            card[slot] = chosen["quote"]
            slot_sources[slot] = {"page": chosen["page"],
                                  "block_id": chosen["block_id"],
                                  "bbox": chosen["bbox"],
                                  "quote": chosen["quote"]}
        if src_kind == "fallback":
            warnings.append("论文卡片槽 `%s` 无信号句，已用相关章节首句兜底（`%s`），需人工复核"
                            % (slot, chosen.get("section")))

    # 会议/年份/DOI/arXiv 编号（尽力而为，找不到留 null）
    meta = src.get("metadata") or {}
    page1_blocks = [b for pg in doc.get("pages", []) if pg.get("page") == 1
                    for b in pg.get("blocks", [])]
    page1_margins = [m for pg in doc.get("pages", []) if pg.get("page") == 1
                     for m in pg.get("margins", [])]
    page1_texts = [b.get("text", "") for b in page1_blocks]
    for t in page1_texts:
        m = VENUE_RE.search(t)
        if m:
            card["venue"] = m.group(1).strip().rstrip(",")
            break
    for t in page1_texts:
        m = DOI_RE.search(t)
        if m:
            card["doi"] = m.group(0)
            break
    for mtext in page1_margins:
        m = ARXIV_RE.search(mtext.get("text", ""))
        if m:
            card["arxiv_id"] = m.group(1)
            break
    if not card["arxiv_id"]:
        for t in page1_texts:
            m = ARXIV_RE.search(t)
            if m:
                card["arxiv_id"] = m.group(1)
                break
    m = re.search(r"\(c\)?\s*(\d{4})\b", "\n".join(page1_texts), re.I)
    if m:
        card["year"] = m.group(1)
    elif meta.get("creationDate"):
        ym = re.search(r"D:(\d{4})", str(meta["creationDate"]))
        if ym:
            card["year"] = ym.group(1)

    # ---- 章节笔记（与原章节一一对齐，保留承接关系）----
    section_notes = []
    for i, s in enumerate(sections):
        sk = section_kind(s.get("title", ""))
        key_sents = [x for x in all_sentences
                     if x["section"] == s.get("title", "")]
        nxt = None
        for s2 in sections[i + 1:]:
            if s2.get("level") == s.get("level"):
                nxt = s2.get("title")
                break
            if (s2.get("level", 1) < s.get("level", 1)):
                break
        purpose, pp, bid, bbox = first_sentence_of(doc, s)
        section_notes.append({
            "order": i + 1,
            "section_title": s.get("title", ""),
            "level": s.get("level"),
            "page": s.get("page"),
            "block_id": s.get("block_id") or "",
            "next_section": nxt or "",
            "section_kind": sk,
            "purpose": purpose or "",
            "purpose_block": bid or "",
            "key_sentences": [{
                "kind": x["kind"], "quote": x["quote"], "page": x["page"],
                "block_id": x["block_id"],
            } for x in key_sents][:8],
            "note": purpose or "",
        })

    terms = mine_terms(doc)

    filled = [s for s in SEMANTIC_SLOTS if card.get(s)]
    result = {
        "schema_version": "1.0",
        "tool": {"name": "paper_notes", "version": TOOL_VERSION},
        "source": src,
        "paper_card": card,
        "paper_card_candidates": card_candidates,
        "card_slot_sources": slot_sources,
        "section_notes": section_notes,
        "terms": terms,
        "key_sentences": [{
            "kind": x["kind"], "quote": x["quote"], "page": x["page"],
            "block_id": x["block_id"], "section": x["section"],
        } for x in all_sentences][:60],
        "coverage": {
            "sections": len(sections),
            "section_notes": len(section_notes),
            "terms": len(terms),
            "key_sentences": len(all_sentences),
            "card_slots_filled": filled,
            "card_slots_pending": [s for s in SEMANTIC_SLOTS if not card.get(s)],
        },
        "warnings": warnings,
    }
    return result


def render_notes_md(notes):
    """渲染人类可读的 notes.md。"""
    L = []
    card = notes.get("paper_card", {})
    src = notes.get("source", {})
    L.append("# %s" % (card.get("title") or Path(src.get("path", "paper.pdf")).stem))
    L.append("")
    L.append("> 来源：`%s` | 页数：%s | 工具：paper_notes %s"
             % (src.get("path"), src.get("pages"), notes["tool"]["version"]))
    L.append("")
    L.append("## 论文卡片")
    L.append("")
    meta_rows = [("作者", ", ".join(card.get("authors") or []) or "（未提取到）"),
                 ("单位", "；".join(card.get("affiliations") or []) or "（未提取到）"),
                 ("会议/期刊", card.get("venue") or "（未提取到）"),
                 ("年份", card.get("year") or "（未提取到）"),
                 ("DOI", card.get("doi") or "（未提取到）"),
                 ("arXiv", card.get("arxiv_id") or "（未提取到）")]
    for k, v in meta_rows:
        L.append("- **%s**：%s" % (k, v))
    L.append("")
    for slot in SEMANTIC_SLOTS:
        val = card.get(slot)
        label = {"research_question": "研究问题", "background": "背景",
                 "methods": "方法", "data": "数据", "key_results": "关键结果",
                 "limitations": "局限", "conclusion": "结论"}[slot]
        srcs = notes.get("card_slot_sources", {}).get(slot)
        L.append("### %s" % label)
        if not val:
            L.append("（留空，待人工确认；候选见下）")
        elif isinstance(val, list):
            for j, v in enumerate(val):
                where = ""
                if isinstance(srcs, list) and j < len(srcs):
                    where = "（p.%s, `%s`）" % (srcs[j].get("page"),
                                                srcs[j].get("block_id"))
                L.append("- %s %s" % (v, where))
        else:
            where = ""
            if isinstance(srcs, dict):
                where = "（p.%s, `%s`）" % (srcs.get("page"), srcs.get("block_id"))
            L.append("- %s %s" % (val, where))
        cands = notes.get("paper_card_candidates", {}).get(slot) or []
        if cands:
            L.append("  候选（如需替换，从中选择并保留锚点）：")
            for c in cands:
                L.append("  - `%s`（p.%s, `%s`）" % (c["quote"][:100],
                                                     c["page"], c["block_id"]))
        L.append("")
    L.append("## 章节笔记（与原文章节对齐）")
    L.append("")
    for sn in notes.get("section_notes", []):
        L.append("### [L%d] %s（第 %d 页，`%s`）"
                 % (sn.get("level", 1), sn.get("section_title"),
                    sn.get("page"), sn.get("block_id")))
        if sn.get("next_section"):
            L.append("- 承接：下一同级章节「%s」" % sn["next_section"])
        if sn.get("purpose"):
            L.append("- 目的句：%s（`%s`）" % (sn["purpose"], sn.get("purpose_block")))
        for ks in sn.get("key_sentences", []):
            L.append("- [%s] %s（p.%s, `%s`）"
                     % (ks["kind"], ks["quote"][:120], ks["page"], ks["block_id"]))
        L.append("")
    if notes.get("terms"):
        L.append("## 术语与缩写")
        L.append("")
        L.append("| 术语 | 全称 | 首次出现 | 定义句 |")
        L.append("| --- | --- | --- | --- |")
        for t in notes["terms"][:40]:
            L.append("| %s | %s | p.%s `%s` | %s |"
                     % (t["term"], t.get("expansion") or "—",
                        t.get("first_page"), t.get("first_block"),
                        (t.get("definition_quote") or "")[:80]))
        L.append("")
    if notes.get("warnings"):
        L.append("## 生成警告")
        for w in notes["warnings"]:
            L.append("- %s" % w)
        L.append("")
    return "\n".join(L)


def build(parse_path, out_path, md_path=None):
    doc = load_json(parse_path)
    notes = build_notes(doc)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(notes, f, ensure_ascii=False, indent=1)
    if md_path:
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(render_notes_md(notes))
    return notes


def cmd_build(args):
    notes = build(args.parse, args.out, args.md)
    cov = notes["coverage"]
    print(json.dumps({
        "ok": True, "out": args.out, "md": args.md,
        "title": notes["paper_card"].get("title"),
        "coverage": cov,
        "warnings": notes["warnings"],
    }, ensure_ascii=False, indent=1))
    return 0


def cmd_search(args):
    notes = load_json(args.notes)
    kind = args.kind
    out = []
    if args.grep or kind:
        rx = None
        if args.grep:
            try:
                rx = re.compile(args.grep, re.I)
            except re.error:
                rx = re.compile(re.escape(args.grep), re.I)
        if kind in SEMANTIC_SLOTS:
            card = notes.get("paper_card", {})
            val = card.get(kind)
            srcs = notes.get("card_slot_sources", {}).get(kind)
            if not val:
                out.append("论文卡片槽 `%s`：留空（pending）" % kind)
            elif isinstance(val, list):
                for j, v in enumerate(val):
                    where = ""
                    if isinstance(srcs, list) and j < len(srcs):
                        where = "（p.%s, %s）" % (srcs[j].get("page"),
                                                 srcs[j].get("block_id"))
                    out.append("%s %s" % (v, where))
            else:
                where = ""
                if isinstance(srcs, dict):
                    where = "（p.%s, %s）" % (srcs.get("page"),
                                             srcs.get("block_id"))
                out.append("%s %s" % (val, where))
            for c in notes.get("paper_card_candidates", {}).get(kind, [])[:5]:
                out.append("候选：%s（p.%s, %s）"
                           % (c["quote"][:120], c["page"], c["block_id"]))
        elif kind == "section":
            for sn in notes.get("section_notes", []):
                t = "%s %s" % (sn["section_title"], sn.get("purpose") or "")
                if rx and not rx.search(t):
                    continue
                out.append("[L%d] %s（p.%s, %s）目的句：%s"
                           % (sn["level"], sn["section_title"], sn["page"],
                              sn["block_id"], (sn.get("purpose") or "")[:150]))
        elif kind == "term":
            for t in notes.get("terms", []):
                ttxt = "%s %s %s" % (t["term"], t.get("expansion") or "",
                                     t.get("definition_quote") or "")
                if rx and not rx.search(ttxt):
                    continue
                out.append("%s = %s（p.%s, %s）"
                           % (t["term"], t.get("expansion") or "—",
                              t.get("first_page"), t.get("first_block")))
        else:
            for ks in notes.get("key_sentences", []):
                if rx and not rx.search(ks["quote"]):
                    continue
                out.append("[%s] %s（p.%s, %s）"
                           % (ks["kind"], ks["quote"][:150], ks["page"],
                              ks["block_id"]))
    if not out:
        out.append("（无匹配；可用 --kind research_question/background/methods/data/"
                   "key_result/limitation/conclusion/section/term 加 --grep 检索）")
    print("\n".join(out))
    return 0


def cmd_compare(args):
    rows = []
    headers = ["字段"]
    cards = []
    for path in args.notes:
        n = load_json(path)
        card = n.get("paper_card", {})
        cards.append(card)
        headers.append((card.get("title") or Path(n["source"].get("path", "?")).stem)[:40])
    labels = [("研究问题", "research_question"), ("背景", "background"),
              ("方法", "methods"), ("数据", "data"), ("关键结果", "key_results"),
              ("局限", "limitations"), ("结论", "conclusion"),
              ("会议/期刊", "venue"), ("年份", "year"), ("DOI", "doi")]
    for label, key in labels:
        vals = []
        for c in cards:
            v = c.get(key)
            if isinstance(v, list):
                v = "；".join(v)
            vals.append((v or "—")[:120].replace("|", "\\|"))
        rows.append("| %s | %s |" % (label, " | ".join(vals)))
    print("| %s |" % " | ".join(headers))
    print("| " + " | ".join(["---"] * len(headers)) + " |")
    print("\n".join(rows))
    return 0


def main():
    ap = argparse.ArgumentParser(description="论文结构化笔记：卡片/章节对齐/术语/证据")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build", help="parse.json → notes.json")
    p.add_argument("--parse", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--md", default=None)
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("search", help="检索笔记（按槽/章节/术语/关键词）")
    p.add_argument("--notes", required=True)
    p.add_argument("--kind", default=None)
    p.add_argument("--grep", default=None)
    p.set_defaults(func=cmd_search)
    p = sub.add_parser("compare", help="多篇论文卡片并排比较")
    p.add_argument("--notes", required=True, nargs="+")
    p.set_defaults(func=cmd_compare)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
