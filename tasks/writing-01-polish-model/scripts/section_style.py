#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""章节识别与分节语气统计（model-first v4）。

设计意图
--------
学术润色最常见的“改坏”不是语法改错，而是把结果句改得像讨论句、把讨论句
的限定词升级成结论，或者把方法节写成结果节。v4 在 model-first 流程中提供
“章节坐标”：识别 Abstract / Introduction / Methods / Results / Discussion /
Conclusion，统计每节的限定词层级、数字密度、第一人称密度，并在
`section_map` 中给出原文与模型改文的对照（由 apply 按最终文本重算）。

本模块只做可解释的规则统计，不做语义判断，也不联网。章节识别是启发式的：
没有标题的材料归入 `unspecified`，不猜测章节。
"""

import re

# 章节别名（英中双语）。用整标题匹配，避免“Background subtraction”之类
# 的小标题被误判为 Introduction。
SECTION_ALIASES = [
    ("abstract", [r"abstract", r"summary", r"摘要"]),
    ("introduction", [r"introduction", r"background", r"引言", r"前言", r"背景"]),
    ("related_work", [r"related\s+work", r"literature\s+review",
                      r"相关工作", r"文献综述"]),
    ("methods", [r"materials?\s+and\s+methods?", r"data\s+and\s+methods?",
                 r"methods?", r"methodology", r"approach",
                 r"experimental\s+(?:setup|design|procedures?)",
                 r"方法", r"材料与方法", r"实验方法"]),
    ("results", [r"results?", r"main\s+results?", r"findings",
                 r"experiments?", r"evaluation",
                 r"experimental\s+evaluations?(?:\s+for\s+.+)?",
                 r"benchmarks?", r"结果", r"实验", r"评估"]),
    ("discussion", [r"discussions?", r"讨论"]),
    ("conclusion", [r"conclusions?", r"结论"]),
    ("references", [r"references?", r"bibliography", r"works\s+cited",
                    r"参考文献"]),
    ("acknowledg", [r"acknowledg(?:e)?ments?", r"致谢"]),
]
# 后置内容：识别到即停止章节统计
BACK_MATTER = [r"appendix", r"appendices", r"supplementary(?:\s+.*)?",
               r"supporting\s+information"]

# 限定词强度层级（与 references/hedging-strength.md 一致）
STRENGTH_TIERS = {
    "weak": (r"\b(?:may|might|could|possibly|perhaps|potentially)\b",
             r"(?:(?<!很)可能(?!表明|性)|或许|也许|大概|恐怕)"),
    "moderate": (r"\b(?:suggest(?:s|ed|ing)?|indicat(?:e|es|ed|ing)|"
                 r"appear(?:s|ed|ing)?|seem(?:s|ed|ing)?|impl(?:y|ies|ied)|"
                 r"likely|probably|tend(?:s|ed)?)\b",
                 r"(?:提示|表明|暗示|似乎|倾向于|很可能|可能表明)"),
    "strong": (r"\b(?:show(?:s|ed|n)?|demonstrat(?:e|es|ed|ing)|"
               r"prov(?:e|es|ed|en|ing)|establish(?:es|ed|ing)?|"
               r"confirm(?:s|ed|ing)?)\b",
               r"(?:证明|证实|确证|显示|表明)"),
}

_SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s*")


def _norm_heading(text):
    s = re.sub(r"^#+\s*", "", str(text or "")).strip()
    s = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", s).strip()
    return s


def _classify_single(low):
    for key, aliases in SECTION_ALIASES:
        for pat in aliases:
            if re.fullmatch(pat, low):
                return key
    for pat in BACK_MATTER:
        if re.match(pat, low):
            return "back_matter"
    return None


def classify_heading(text):
    """把标题文本映射到章节键；不是章节主标题返回 None。

    支持“Results and Discussion”“Discussions and Conclusions”这类组合标题
    （取第一个可识别节），也支持中文“结果与讨论”。
    """
    s = _norm_heading(text)
    if not s or len(s) > 90:
        return None
    low = re.sub(r"\s+", " ", s.lower()).strip()
    key = _classify_single(low)
    if key:
        return key
    parts = [p.strip() for p in re.split(r"\s*(?:and|&|与|和|及)\s*", low)
             if p.strip()]
    if len(parts) >= 2:
        keys = [_classify_single(p) for p in parts]
        if all(keys):
            return keys[0]
    return None


def _heading_like(para):
    """标题判定：显式 heading，或“短且无句末标点”的章节名独立段落。"""
    if para.get("kind") == "heading":
        return True
    if para.get("kind") != "body":
        return False
    text = (para.get("text") or "").strip()
    if not text or len(text) > 60 or len(text.split()) > 9:
        return False
    if text.endswith((".", "。", ":", "：")):
        return False
    return classify_heading(text) is not None


def classify_paragraphs(docs):
    """返回 (sections, para_section)。

    sections: 每份文档的标题序列 [{file, heading, section, paragraph}]
    para_section: {(doc_index, paragraph): section}
    """
    sections, para_section = [], {}
    for di, d in enumerate(docs):
        fname = _doc_name(d)
        current = "front_matter"
        for p in d.get("paragraphs") or []:
            idx = p.get("index")
            if _heading_like(p):
                key = classify_heading(p.get("text"))
                if key in ("references", "acknowledg", "back_matter"):
                    current = "back_matter"
                elif key:
                    current = key
                sections.append({"file": fname, "section": current,
                                 "heading": (p.get("text") or "")[:120],
                                 "paragraph": idx})
                continue
            para_section[(di, idx)] = current
    return sections, para_section


def _doc_name(doc):
    from pathlib import Path
    return Path(doc["source"]["path"]).name


def strength_counts(text):
    """统计三个强度层级的出现次数。词形变化（suggest/suggests）同层计数。"""
    text = str(text or "")
    out = {}
    for tier, pats in STRENGTH_TIERS.items():
        n = 0
        for pat in pats:
            n += len(re.findall(pat, text, re.I))
        out[tier] = n
    return out


def _words(text):
    return len(re.findall(r"[A-Za-z0-9]+", text or "")) + \
        len(re.findall(r"[一-鿿]", text or ""))


def _per_1k(n, words):
    return round(n * 1000.0 / words, 1) if words else 0.0


def _profile(text):
    text = text or ""
    words = _words(text)
    tiers = strength_counts(text)
    nums = len(re.findall(r"(?<![A-Za-z0-9])\d[\d,]*(?:\.\d+)?\s*%?", text))
    cites = len(re.findall(r"\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]", text))
    figs = len(re.findall(
        r"(?i)\b(?:fig(?:ure)?s?|table|scheme|eq(?:uation)?s?)\s*\.?\s*"
        r"\d+[A-Za-z]?", text))
    we = len(re.findall(r"\b(?:we|our)\b", text, re.I))
    passive = len(re.findall(
        r"\b(?:was|were|is|are|be|been|being)\s+[A-Za-z]+(?:ed|en)\b", text,
        re.I))
    sents = [s for s in _SENT_SPLIT.split(text) if s.strip()]
    long_sents = sum(1 for s in sents if len(re.findall(r"[A-Za-z0-9]+", s)) > 40)
    return {
        "words": words,
        "sentences": len(sents),
        "hedge_density_per_1k": {
            "weak": _per_1k(tiers["weak"], words),
            "moderate": _per_1k(tiers["moderate"], words),
            "strong": _per_1k(tiers["strong"], words),
        },
        "numbers_per_1k": _per_1k(nums, words),
        "citations_per_1k": _per_1k(cites, words),
        "figure_refs_per_1k": _per_1k(figs, words),
        "first_person_per_1k": _per_1k(we, words),
        "passive_per_1k": _per_1k(passive, words),
        "long_sentences": long_sents,
        "strength_counts": tiers,
    }


SECTION_HINTS = {
    "abstract": "摘要：信息密度优先；背景→方法→定量结果→结论，不新增材料外主张。",
    "introduction": "引言：问题—空白—贡献；文献主张用过去时/现在时按学科惯例，不做强度升级。",
    "related_work": "相关工作：归因给原文作者；不把他人主张写成本文结论。",
    "methods": "方法：过程与参数可复现；数字/单位/试剂/软件版本原样保留，不改成结果口吻。",
    "results": "结果：报告观测与定量比较；不加入解释性因果，不新增或删除限定词。",
    "discussion": "讨论：解释与边界；允许 may/suggest，禁止升级为 prove/show。",
    "conclusion": "结论：只收束本文证据；不扩大范围，不引入新数据。",
    "unspecified": "未识别章节：按中性学术语体处理，不做章节特定改写。",
    "front_matter": "前置内容：标题/作者/摘要前的材料，默认最小编辑。",
    "back_matter": "后置内容：参考文献/致谢原样保留。",
}


def build_section_map(docs, revised_texts=None):
    """生成分节坐标与语气统计。

    revised_texts: {(doc_index, paragraph): 改文}；缺省时只统计原文。
    每个条目含原文/改文的强度计数与 `strength_preserved`，但该布尔值只是
    节内计数相等，不等于语义等价。
    """
    revised_texts = revised_texts or {}
    out = []
    for di, d in enumerate(docs):
        fname = _doc_name(d)
        current = "front_matter"
        buckets = []

        def bucket(key, para_idx=None):
            for b in buckets:
                if b["section"] == key:
                    return b
            b = {"section": key, "paragraphs": [], "texts": [],
                 "revised": [], "first_paragraph": para_idx}
            buckets.append(b)
            return b

        for p in d.get("paragraphs") or []:
            idx = p.get("index")
            if _heading_like(p):
                key = classify_heading(p.get("text"))
                if key in ("references", "acknowledg", "back_matter"):
                    current = "back_matter"
                elif key:
                    current = key
                continue
            if p.get("kind") not in ("body", "caption"):
                continue
            b = bucket(current, idx)
            b["paragraphs"].append(idx)
            b["texts"].append(p.get("text") or "")
            b["revised"].append(revised_texts.get((di, idx),
                                                  p.get("text") or ""))

        for b in buckets:
            if not b["texts"]:
                continue
            orig = " ".join(b["texts"])
            rev = " ".join(b["revised"])
            prof = _profile(orig)
            rprof = _profile(rev)
            out.append({
                "file": fname,
                "section": b["section"],
                "paragraph_start": (b["paragraphs"][0]
                                    if b["paragraphs"] else None),
                "paragraph_end": (b["paragraphs"][-1]
                                  if b["paragraphs"] else None),
                "paragraphs": len(b["paragraphs"]),
                "words": prof["words"],
                "sentences": prof["sentences"],
                "hedge_density_per_1k": prof["hedge_density_per_1k"],
                "numbers_per_1k": prof["numbers_per_1k"],
                "first_person_per_1k": prof["first_person_per_1k"],
                "passive_per_1k": prof["passive_per_1k"],
                "long_sentences": prof["long_sentences"],
                "strength_original": prof["strength_counts"],
                "strength_revised": rprof["strength_counts"],
                "strength_preserved": (prof["strength_counts"]
                                       == rprof["strength_counts"]),
                "style_hint": SECTION_HINTS.get(b["section"], ""),
            })
    return out


def section_style_notes(section_map):
    """把分节统计转成可读的 style_notes（中文，确定性）。"""
    if not section_map:
        return ["未识别到章节标题；按中性学术语体处理，未做章节特定改写。"]
    by_file = {}
    for s in section_map:
        by_file.setdefault(s["file"], []).append(s)
    notes = []
    for fname, items in by_file.items():
        order = [s["section"] for s in items]
        notes.append("%s：识别章节 %s；各节按用途分别检查语气，未按章节改写"
                     "结论强度。" % (fname, " / ".join(order)))
        for s in items:
            if s["section"] in ("results", "discussion", "conclusion"):
                h = s["hedge_density_per_1k"]
                notes.append(
                    "%s §%s：弱/中/强限定词密度 %.1f/%.1f/%.1f（每千词），"
                    "数字密度 %.1f；改文强度计数%s。"
                    % (fname, s["section"], h["weak"], h["moderate"],
                       h["strong"], s["numbers_per_1k"],
                       "保持不变" if s["strength_preserved"]
                       else "发生变化，需复核"))
    return notes[:12]


def paragraph_section_map(docs):
    """便捷入口：返回 {(doc_index, paragraph): section}。"""
    return classify_paragraphs(docs)[1]
