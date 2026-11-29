#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
确定性候选断言抽取器（v2 核心）。

目标：不依赖 Agent 补答，也能从 parse.json 的摘要/结论/结果句里
确定性生成「可核验」的原子断言，并直接填满契约字段：
nanopublications / assertions / evidence / provenance / pubinfo / publication。

四条硬约束：
1. 不虚构：assertion.text 与 evidence.quote 都是原文句子/分句的逐字内容，
   quote 必须能在对应 block / 表格 / 图题注的原文中找到（C4）。
2. 原子性：先按句切分，再按分号、转折/对照连接词、编号列表、项目符号
   拆成单条主张；过宽（C1）直接拒绝。
3. 主体可落地：subject 从谓词前的原文片段抽取；代词/泛指主语归一为
   "this paper"（检查器 C5 按代词跳过）；抽不到主体则拒绝，不硬凑。
4. 质量过滤：调用 nanopub.py 的 C1–C11 检查做输出前门禁；低置信度保留并
   标注（review_required），硬失败（quote 不落地/主体缺失/方向错误/重复）
   拒绝并写入 quality_report，供复核。

用法：
  python extract.py --parse paper.parse.json --out claims.json
  python extract.py --parses work/parses --out claims.json --max-claims 16
  python extract.py --selftest
"""

import argparse
import datetime
import difflib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import nanopub  # noqa: E402

TOOL_VERSION = "2.0.0"
CREATOR = "pdf-nanopub-evidence-v2 (extract.py) v%s" % TOOL_VERSION

# ---------------------------------------------------------------------------
# 章节识别：只从「结论性」章节抽断言；相关工作/背景/参考文献/附录排除
# ---------------------------------------------------------------------------
SECTION_RULES = [
    (r"abstract|摘要", "abstract", 1.00),
    (r"conclusion|concluding remarks|conclusions|结论|总结", "conclusion", 0.96),
    (r"contribution|贡献", "contributions", 0.93),
    (r"result|experiment|evaluation|finding|结果|实验|评估", "results", 0.90),
    (r"discussion|讨论", "discussion", 0.86),
    (r"summary|小结", "summary", 0.84),
    (r"introduction|引言|前言", "introduction", 0.72),
]

EXCLUDED_SECTIONS = re.compile(
    r"related work|background|references|bibliography|acknowledg|appendix|"
    r"supplementary|ethic|broader impact|output requirement|prompt|"
    r"instruction|checklist|review criteria|template|"
    r"相关工作|参考文献|致谢|附录|背景",
    re.IGNORECASE,
)

# 每类章节的最多入选条数（保证跨章节覆盖，不把摘要抽干）
SECTION_QUOTA = {
    "abstract": 4,
    "conclusion": 5,
    "contributions": 3,
    "results": 6,
    "discussion": 4,
    "summary": 3,
    "introduction": 3,
    "other": 2,
}

# ---------------------------------------------------------------------------
# 谓词词表：按「具体 → 泛化」排序；先匹配被动态，再匹配主动态，最后系动词
# ---------------------------------------------------------------------------
PASSIVE_RE = re.compile(
    r"\b(?:is|are|was|were|has been|have been|can be|could be)\s+"
    r"(proposed|introduced|presented|released|evaluated|designed|optimized|"
    r"used|adopted|employed|constructed|developed|reported|shown|"
    r"reconstructed|obtained|generated|computed|calculated|defined|"
    r"measured|verified|compared|trained)\b",
    re.IGNORECASE,
)

ACTIVE_PATTERNS = [
    (r"\boutperform(?:s|ed|ing)?\b", "outperforms"),
    (r"\bsurpass(?:es|ed|ing)?\b", "outperforms"),
    (r"\bexceed(?:s|ed|ing)?\b", "exceeds"),
    (r"\bachiev(?:e|es|ed|ing)\b", "achieves"),
    (r"\bobtain(?:s|ed|ing)?\b", "achieves"),
    (r"\breach(?:es|ed|ing)?\b", "achieves"),
    (r"\bimprov(?:e|es|ed|ing)\b", "improves"),
    (r"\benhanc(?:e|es|ed|ing)\b", "improves"),
    (r"\bboost(?:s|ed|ing)?\b", "improves"),
    (r"\breduc(?:e|es|ed|ing)\b", "reduces"),
    (r"\bdecreas(?:e|es|ed|ing)\b", "reduces"),
    (r"\blower(?:s|ed|ing)?\b", "reduces"),
    (r"\bincreas(?:e|es|ed|ing)\b", "increases"),
    (r"\benabl(?:e|es|ed|ing)\b", "enables"),
    (r"\ballow(?:s|ed|ing)?\b", "enables"),
    (r"\bfacilitat(?:e|es|ed|ing)\b", "enables"),
    (r"\bdemonstrat(?:e|es|ed|ing)\b", "demonstrates"),
    (r"\bshow(?:s|ed|n|ing)?\b", "shows"),
    (r"\bfind(?:s|ing)?\b|\bfound\b", "finds"),
    (r"\bobserv(?:e|es|ed|ing)\b", "observes"),
    (r"\breport(?:s|ed|ing)?\b", "reports"),
    (r"\bsuggest(?:s|ed|ing)?\b", "suggests"),
    (r"\bindicat(?:e|es|ed|ing)\b", "indicates"),
    (r"\breveal(?:s|ed|ing)?\b", "reveals"),
    (r"\bpropos(?:e|es|ed|ing)\b", "proposes"),
    (r"\bintroduc(?:e|es|ed|ing)\b", "introduces"),
    (r"\bpresent(?:s|ed|ing)?\b", "presents"),
    (r"\bformaliz(?:e|es|ed|ing)\b", "formalizes"),
    (r"\breleas(?:e|es|ed|ing)\b", "releases"),
    (r"\bconstruct(?:s|ed|ing)?\b", "constructs"),
    (r"\bdesign(?:s|ed|ing)?\b", "designs"),
    (r"\bdevelop(?:s|ed|ing)?\b", "develops"),
    (r"\bmaintain(?:s|ed|ing)?\b", "maintains"),
    (r"\brequire(?:s|d|ing)?\b", "requires"),
    (r"\bremain(?:s|ed|ing)?\b", "remains"),
    (r"\bcontain(?:s|ed|ing)?\b", "contains"),
    (r"\binclud(?:e|es|ed|ing)\b", "includes"),
    (r"\bconsist(?:s|ed|ing)?\s+of\b", "consists_of"),
    (r"\bcorrelat(?:e|es|ed|ing)\b", "correlates_with"),
    (r"\bassociat(?:e|es|ed|ing)\b", "associated_with"),
    (r"\blead(?:s|ing)?\s+to\b|\bled\s+to\b", "leads_to"),
    (r"\bcaus(?:e|es|ed|ing)\b", "causes"),
    (r"\bresult(?:s|ed|ing)?\s+in\b", "results_in"),
    (r"\bcontribut(?:e|es|ed|ing)\s+to\b", "contributes_to"),
    (r"\bstud(?:y|ies|ied|ying)\b", "studies"),
    (r"\bfilter(?:s|ed|ing)?\b", "filters"),
    (r"\bselect(?:s|ed|ing)?\b", "selects"),
    (r"\bextend(?:s|ed|ing)?\b", "extends"),
    (r"\boffer(?:s|ed|ing)?\b", "offers"),
    (r"\bprovid(?:e|es|ed|ing)\b", "provides"),
    (r"\bsupport(?:s|ed|ing)?\b", "supports"),
    (r"\buse\b|\buses\b|\bused\b|\busing\b|\bemploy(?:s|ed|ing)?\b|"
     r"\badopt(?:s|ed|ing)?\b", "uses"),
]

COPULA_RE = re.compile(r"\b(?:is|are|was|were)\b", re.IGNORECASE)

# 中文谓词（无空格语言，单独处理）
ZH_PATTERNS = [
    (r"优于|超过|超越", "outperforms"),
    (r"达到|取得", "achieves"),
    (r"提高|提升|增强", "improves"),
    (r"降低|减少|下降", "reduces"),
    (r"增加|上升", "increases"),
    (r"表明|显示|说明", "shows"),
    (r"证明|验证", "demonstrates"),
    (r"发现", "finds"),
    (r"提出|引入", "proposes"),
    (r"实现", "achieves"),
    (r"采用|使用", "uses"),
    (r"包括|包含", "includes"),
    (r"需要|依赖", "requires"),
]

OBJ_CUT_MARKERS = [
    ", which ", ", who ", ", and ", ", so ",
    ", thereby ", ", enabling ", ", allowing ", ", providing ",
    ", demonstrating ", ", suggesting ", ", indicating ", ", underscoring ",
    ", highlighting ", ", confirming ", ", yet ", " so that ", " such that ",
    " thereby ", " which ", " while ", " whereas ", " because ", " due to ",
    " leading to ", " resulting in ", "; ", ", based ", ", containing ",
    ", improving ", ", achieving ", ", reaching ", ", trained ",
    ", evaluated ", ", measured ", ", yielding ", " that ",
]

SELF_REF_RE = re.compile(
    r"^(?:we|our\s+(?:paper|work|study|method|approach|model|system|framework)|"
    r"this\s+(?:paper|work|study)|the\s+authors?)\b",
    re.IGNORECASE,
)
PRONOUN_SUBJECTS = {"it", "they", "this", "that", "these", "those", "he", "she"}

STOPWORDS = {
    "a", "an", "the", "this", "that", "these", "those", "it", "its", "they",
    "their", "we", "our", "is", "are", "was", "were", "be", "been", "being",
    "of", "to", "in", "on", "for", "with", "by", "from", "as", "at", "and",
    "or", "but", "however", "thus", "therefore", "here", "there", "also",
    "moreover", "furthermore", "hence", "overall", "meanwhile", "finally",
    "first", "second", "third", "notably", "specifically",
}

RESULT_CUES = [
    "result", "show", "demonstrat", "find", "observ", "reveal", "indicat",
    "achiev", "improv", "outperform", "reduc", "increase", "accuracy",
    "score", "benchmark", "%", "f1", "bleu", "rouge", "error",
]
PROPOSAL_CUES = [
    "we propose", "we introduce", "we present", "we formalize", "we design",
    "we develop", "this paper", "contribution",
]
MODAL_HEDGE_RE = re.compile(r"\b(?:may|might|could)\b", re.IGNORECASE)
MODAL_CAN_RE = re.compile(r"\b(?:can|cannot|can't)\b", re.IGNORECASE)
NUMERIC_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|percent|points?|x)\b", re.IGNORECASE)

# 章节内的噪声句
NOISE_RE = re.compile(
    r"^(?:table|figure|fig\.|eq\.|equation)\s*\d+|"
    r"^(?:in this section|in this paper, we|in the following|below, we|"
    r"the rest of this paper|the remainder of this paper|we organize|"
    r"we structure|we first|this section (?:describes|presents|introduces))",
    re.IGNORECASE,
)

# 非科研主张：致谢/脚注/未来工作/主观感受/代码链接
SKIP_SENTENCE_RE = re.compile(
    r"future work|in the future|we plan\b|we hope\b|we believe\b|"
    r"we are excited|grateful to|acknowledg|we thank|equal contribution|"
    r"corresponding author|work performed while|https?://|github\.com|"
    r"these authors contributed|research goal|goal of ours|"
    r"copyright|license|permission|hereby grants|all rights reserved|"
    r"reproduce the tables|provided proper attribution",
    re.IGNORECASE,
)

# 句末悬垂分词（PDF 截断/跨行常见）：从断言与 quote 中裁掉，仍为原文字串
DANGLING_TAIL_RE = re.compile(
    r"[,\s]+(?:highlighting|suggesting|indicating|underscoring|confirming|"
    r"leaving|demonstrating|showing|enabling|allowing|providing|revealing|"
    r"implying|emphasizing|reflecting)$",
    re.IGNORECASE,
)


def classify_section(title):
    """返回 (章节类型, 优先级)；排除章节返回 (None, 0)。"""
    t = (title or "").strip().lower()
    if not t:
        return "other", 0.50
    if EXCLUDED_SECTIONS.search(t):
        return None, 0.0
    for pattern, kind, priority in SECTION_RULES:
        if re.search(pattern, t):
            return kind, priority
    return "other", 0.50


def split_clauses(text):
    """把句子拆成更小的原子分句；返回原文子串列表（保证 quote 可落地）。

    规则：
    - 项目符号 • / · 切分；
    - 分号切分；
    - 编号列表（: 1) ... 2) ...）切分；
    - while / whereas 对照从句切分（两侧都足够长才切）；
    - 中文句号/分号切分。
    切出的片段都是原句的连续子串，因此 quote 校验仍然成立。
    """
    parts = []
    for chunk in re.split(r"(?<=[。！？；;])\s*|\s*[•·]\s*", text):
        chunk = (chunk or "").strip()
        if chunk:
            parts.append(chunk)
    out = []
    for chunk in parts:
        # 编号列表："... : 1) ... 2) ..." 或 "1. ... 2. ..."
        sub = re.split(r"(?<=[:：])\s*(?=\d[)）.、]\s*)", chunk)
        for s in sub:
            s = (s or "").strip()
            if not s:
                continue
            # 对照/让步从句、目的从句：拆成两条独立主张（两侧都足够长）
            for piece in re.split(r",?\s+(?:while|whereas|so that|thereby)\s+", s):
                piece = (piece or "").strip(" ,;")
                if piece and len(piece) >= 12:
                    out.append(piece)
    # 去重保序
    seen = set()
    uniq = []
    for p in out:
        key = nanopub.norm_text(p)
        if key and key not in seen:
            seen.add(key)
            uniq.append(p)
    return uniq


def clean_subject(text):
    """清理谓词前的原文片段，得到可落地的主体短语。"""
    s = text.strip()
    s = re.sub(r"^\s*(?:[•·\-–—]|\d+[.)、])\s*", "", s)
    s = re.sub(
        r"^(?:in summary|in addition|moreover|furthermore|however|thus|"
        r"therefore|hence|overall|notably|in particular|specifically|"
        r"meanwhile|finally|first|second|third|to this end|below|here|next|"
        r"in this work|in this paper|in the former task|in the latter task|"
        r"in future work|in our experiments|in our evaluation|"
        r"using [^,]{1,40}|from (?:table|figure|fig\.?)\s*\d+[^,]*),?\s+",
        "", s, flags=re.IGNORECASE)
    # 状语从句前导："To bridge this gap, we ..." / "Given ..., this setting ..."
    s = re.sub(
        r"^(?:to\s+[^,]{1,160}|given\s+[^,]{1,140}|"
        r"compared\s+(?:with|to)\s+[^,]{1,120}|"
        r"(?:for|on|in contrast to|in comparison to|unlike)\s+[^,]{1,120}|"
        r"for (?:instance|example))\s*,\s*",
        "", s, flags=re.IGNORECASE)
    # 去掉章节编号前缀："4.3.3 Case Study. Fig. 5 ..."
    s = re.sub(r"^\d+(?:\.\d+)+\s+[A-Z][^.?!]{0,80}\.\s*", "", s)
    s = re.sub(r"^(?:that|which|whether)\s+", "", s, flags=re.IGNORECASE)
    # 中文篇章连接语
    s = re.sub(
        r"^(?:综上所述|总之|总的来说|总体而言|实验结果表明|结果表明|"
        r"研究结果表明|数据显示|值得注意的是|此外|同时|因此|然而|"
        r"但是|而且|并且)[，,]\s*", "", s)
    s = s.strip(" ,;:.\"'，；：。")
    s = re.sub(
        r"\s+(?:therefore|thus|also|further|then|still|now|only|even|"
        r"actually|significantly|substantially|dramatically|markedly)$",
        "", s, flags=re.IGNORECASE)
    s = re.sub(r"(?:均|都|也|显著|明显|进一步|大幅|有效地)$", "", s.strip())
    return s.strip(" ，；：。")


def clean_object(text):
    """清理谓词后的原文片段，截到第一个修饰/并列边界。"""
    s = text.strip()
    s = re.sub(r"^(?:that|which|whether)\s+", "", s, flags=re.IGNORECASE)
    low = s.lower()
    cut = len(s)
    for marker in OBJ_CUT_MARKERS:
        idx = low.find(marker)
        if idx != -1 and idx < cut:
            cut = idx
    # 中文并列/因果/比较边界
    s = re.split(r"[，,]\s*(?:同时|并且|并|从而|因此|其中|进而|优于|超过|"
                 r"高于|低于|不如|相比)", s, maxsplit=1)[0]
    s = s[:cut]
    # 同位语：", a/an + 小写普通名词" 截断；", the + 大写专名"（如 the Transformer）保留
    m = re.match(r"^(.{2,120}?),\s+(?:a|an|the)\s+([a-z]\w*)", s)
    if m:
        s = m.group(1)
    # " and offers/provides/..." 后面是第二条主张，不属于宾语
    s = re.split(
        r"\s+and\s+(?=(?:offers?|provides?|supports?|extends?|achieves?|"
        r"shows?|demonstrates?|enables?|improves?|reduces?|increases?)\b)",
        s, maxsplit=1)[0]
    # 图表引用式宾语不是主张（"these results in Table 3" / "Table 3"）
    if re.match(r"^(?:these|the|our) results?\s+in\s+(?:table|fig)",
                s, re.IGNORECASE):
        return ""
    if re.fullmatch(r"(?:table|fig(?:ure)?|eq(?:uation)?)\.?\s*\d+[a-z]?\.?",
                    s.strip(), re.IGNORECASE):
        return ""
    # "allows/enables for X" → 去掉介词 for
    s = re.sub(r"^for\s+(?=\w)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*\[[\d,\s\-–]+\]\s*$", "", s)  # 去掉尾部引用编号
    s = re.sub(r"^[了着过]\s*", "", s)  # 中文动词后缀
    s = s.strip(" ,;.\"'，；：。")
    # 只去掉不配对的括号，保留 "(CADP)" 这类完整缩写
    if s.count("(") < s.count(")"):
        s = s.replace(")", "", s.count(")") - s.count("("))
    if s.count("[") < s.count("]"):
        s = s.replace("]", "", s.count("]") - s.count("["))
    return s.strip()


def _has_letter(text):
    return bool(re.search(r"[A-Za-z一-鿿]", text or ""))


def _min_len(text):
    """中文句子更紧凑：最低长度阈值从 25 降到 12（按字符计）。"""
    return 12 if re.search(r"[一-鿿]", text or "") else 25


def subject_ok(subject):
    """主体硬门禁：非空、非纯停用词、非裸代词、非子句碎片、长度受限。"""
    if not subject or not _has_letter(subject):
        return False, "empty_subject"
    if subject.lower() in PRONOUN_SUBJECTS:
        return False, "pronoun_subject"
    tokens = [t for t in re.split(r"\s+", subject.lower()) if t]
    if tokens and all(t.strip(".,;:()[]") in STOPWORDS for t in tokens):
        return False, "stopword_subject"
    if len(subject) > 120 or len(tokens) > 14:
        return False, "subject_too_long"
    if subject.lower().endswith((" that", " which", " because", " while",
                                 " is", " are", " was", " were", " has",
                                 " have", " having", " being")):
        return False, "subject_fragment"
    # 目的状语从句碎片："To ensure that X ..." 中把 presents 误当主谓词
    if re.match(r"^(?:to|in order to|given|compared)\s+", subject, re.IGNORECASE):
        return False, "subject_fragment"
    # 含逗号/分号的主体通常是未拆干净的从句（如 "X serves as Y, having"）
    if any(p in subject for p in (",", ";", "，", "；")):
        return False, "subject_fragment"
    # 图表引用不是科研断言主体（"Fig. 5 shows ..." / "Our results in Table 4"）
    if re.match(r"^(?:fig\.?|figure|table|eq\.?|equation)\s*\d+",
                subject, re.IGNORECASE):
        return False, "artifact_reference_subject"
    if re.search(r"\b(?:table|fig(?:ure)?|eq(?:uation)?)\.?\s*\d+",
                 subject, re.IGNORECASE):
        return False, "artifact_reference_subject"
    # 主体内部出现 "we" → 未拆干净的子句（"The code we ..."）
    if re.search(r"\bwe\b", subject, re.IGNORECASE):
        return False, "subject_fragment"
    # 主体里含第二个谓语 → 未拆干净的子句（"X extends beyond Y and"）
    if re.search(
            r"\b(?:extends?|offers?|provides?|supports?|achieves?|improves?|"
            r"reduces?|increases?|outperforms?|shows?|demonstrates?|enables?|"
            r"uses?|requires?|remains?|includes?|contains?|preserves?|"
            r"maintains?|reconstructs?|reveals?|indicates?|suggests?|"
            r"follows?|employs?|adopts?)\b",
            subject, re.IGNORECASE):
        return False, "subject_fragment"
    return True, None


def trim_clause(clause):
    """裁掉句末悬垂分词与不闭合括号，返回原文连续子串。"""
    s = clause.strip()
    prev = None
    while prev != s:
        prev = s
        s = DANGLING_TAIL_RE.sub("", s).strip(" ,;:")
    if s.count("(") > s.count(")"):
        idx = s.rfind("(")
        if idx > 20:
            s = s[:idx].strip(" ,;:")
    return s


def extract_triple(clause):
    """从句子里抽取 (subject, predicate, object, rule, match_span)。

    顺序：被动态 → 主动态（最早匹配）→ 系动词 has_property → 中文谓词。
    任何一步抽出的主体/客体不合法都继续尝试下一条规则；全部失败返回 None。
    """
    low = clause.lower()
    candidates = []

    # 1) 被动态：X is proposed/evaluated/released ...
    m = PASSIVE_RE.search(clause)
    if m:
        subj = clean_subject(clause[:m.start()])
        obj = clean_object(clause[m.end():])
        pred = "is_" + m.group(1).lower()
        candidates.append((subj, pred, obj, "passive", (m.start(), m.end())))

    # 2) 主动态：按出现位置依次尝试（前一个主语不合法时允许退到主句谓词）
    active = []
    for pattern, pred in ACTIVE_PATTERNS:
        for mm in re.finditer(pattern, clause, re.IGNORECASE):
            active.append((mm.start(), mm.end(), pred))
    active.sort()
    for start, end, pred in active[:6]:
        subj = clean_subject(clause[:start])
        obj = clean_object(clause[end:])
        candidates.append((subj, pred, obj, "active", (start, end)))

    # 3) 系动词 → has_property
    m = COPULA_RE.search(clause)
    if m:
        subj = clean_subject(clause[:m.start()])
        obj = clean_object(clause[m.end():])
        if obj.lower().startswith(("shown", "listed", "reported", "summarized",
                                   "presented in", "depicted", "illustrated",
                                   "excited", "grateful", "confident", "happy",
                                   "proud", "surprised", "sorry")):
            obj = ""
        candidates.append((subj, "has_property", obj, "copula", (m.start(), m.end())))

    # 4) 中文谓词：同样按出现位置依次尝试（取最早，主语不合法再看下一个）
    zh_matches = []
    for pattern, pred in ZH_PATTERNS:
        for mm in re.finditer(pattern, clause):
            zh_matches.append((mm.start(), mm.end(), pred))
    zh_matches.sort()
    for start, end, pred in zh_matches[:6]:
        subj = clean_subject(clause[:start])
        obj = clean_object(clause[end:])
        candidates.append((subj, pred, obj, "zh_active", (start, end)))

    for subj, pred, obj, rule, span in candidates:
        # 自指主语归一：we/our work → this paper（C5 按代词跳过，避免编造主体）
        if SELF_REF_RE.search(subj):
            subj = "this paper"
        ok_s, reason = subject_ok(subj)
        if not ok_s:
            continue
        if not obj or not _has_letter(obj):
            continue
        # 中文"的"开头 = 定语从句残留（"本文提出的方法..." 中误取"提出"）
        if obj.startswith("的"):
            continue
        if len(obj) > 180:
            obj = obj[:180].rsplit(" ", 1)[0].strip(" ,;:.") or obj[:180]
        if nanopub.norm_text(subj) == nanopub.norm_text(obj):
            continue
        return {
            "subject": subj,
            "predicate": pred,
            "object": obj,
            "rule": rule,
            "match_span": list(span),
        }
    return None


def extract_scope(clause):
    """抽取限定范围（数据集/任务/条件）；抽不到返回 None，不猜测。"""
    m = re.search(
        r"\b(?:on|over|across|in)\s+(?:the\s+)?"
        r"([A-Z][\w\-]*(?:[\s\-][\w\-]+){0,4})\s+"
        r"(?:benchmark|dataset|task|suite|setting)s?\b",
        clause)
    if m:
        return m.group(0).strip()
    m = re.search(r"\bunder\s+([^,.;]{3,60})", clause)
    if m:
        return m.group(0).strip()
    return None


def extract_modality(clause):
    if MODAL_HEDGE_RE.search(clause):
        return "hypothesized"
    if MODAL_CAN_RE.search(clause):
        return "possible"
    return "reported"


def claim_strength(clause, section_kind, section_priority):
    """候选句价值评分：结果/贡献句优先，背景定义句靠后。"""
    low = clause.lower()
    score = section_priority * 2.0
    cues = sum(1 for c in RESULT_CUES if c in low)
    score += min(cues, 3) * 0.6
    if NUMERIC_RE.search(clause):
        score += 0.8
    if any(c in low for c in PROPOSAL_CUES):
        score += 0.6
    if re.search(r"\b(?:we|our)\b", low):
        score += 0.2
    return round(score, 3)


def iter_section_blocks(doc):
    """按阅读顺序产出 (page, block, section_title, section_kind, priority)。"""
    current_title = ""
    current_kind, current_priority = "other", 0.50
    for pg in doc.get("pages", []) or []:
        for b in pg.get("blocks", []) or []:
            btype = b.get("type")
            text = (b.get("text") or "").strip()
            if btype == "heading":
                candidate = text
                kind, priority = classify_section(candidate)
                if kind is not None:
                    current_title = candidate
                    current_kind, current_priority = kind, priority
                else:
                    current_title = candidate
                    current_kind, current_priority = None, 0.0
                continue
            if btype != "body" or not text:
                continue
            yield pg.get("page"), b, current_title, current_kind, current_priority


def iter_caption_claims(doc):
    """表格/图题注里的主张句（最多 2 条，作为 artifact 证据）。"""
    out = []
    for kind, items in (("table_data", doc.get("tables") or []),
                        ("figure_caption", doc.get("figures") or [])):
        for art in items:
            caption = (art.get("caption") or "").strip()
            if not caption:
                continue
            for clause in split_clauses(caption):
                clause = trim_clause(clause)
                if len(clause) < _min_len(clause) or len(clause) > 450:
                    continue
                if not any(c in clause.lower() for c in RESULT_CUES):
                    continue
                triple = extract_triple(clause)
                if not triple:
                    continue
                out.append({
                    "page": art.get("page"),
                    "block_id": None,
                    "artifact_id": art.get("id"),
                    "section": "caption",
                    "section_kind": "captions",
                    "priority": 0.60,
                    "clause": clause,
                    "triple": triple,
                    "strength": 1.5,
                    "evidence_type": kind,
                })
    return out[:2]


def collect_candidates(doc):
    """扫描目标章节，返回候选断言（未门禁）。"""
    candidates = []
    scanned = 0
    for page, block, section_title, section_kind, priority in iter_section_blocks(doc):
        if section_kind is None or priority <= 0:
            continue
        block_text = (block.get("text") or "").strip()
        # 脚注/致谢块不是科研主张来源
        if block_text.startswith(("∗", "†", "‡")):
            continue
        for si, sent in enumerate(nanopub.split_sentences(block_text)):
            sentence = sent[0] if isinstance(sent, tuple) else sent
            if not sentence or len(sentence) < _min_len(sentence):
                continue
            if SKIP_SENTENCE_RE.search(sentence):
                continue
            scanned += 1
            for clause in split_clauses(sentence):
                clause = trim_clause(clause)
                if len(clause) < _min_len(clause) or len(clause) > 450:
                    continue
                if NOISE_RE.search(clause):
                    continue
                if clause.strip().endswith("?") or clause.strip().endswith("？"):
                    continue
                triple = extract_triple(clause)
                if not triple:
                    continue
                candidates.append({
                    "page": page,
                    "block_id": block.get("id"),
                    "artifact_id": None,
                    "section": section_title,
                    "section_kind": section_kind,
                    "priority": priority,
                    "clause": clause,
                    "sentence_id": "%s-s%d" % (block.get("id"), si),
                    "triple": triple,
                    "strength": claim_strength(clause, section_kind, priority),
                    "evidence_type": "direct_quote",
                })
    candidates.extend(iter_caption_claims(doc))
    return candidates, scanned


def _triple_key(triple):
    return (nanopub.norm_text(triple.get("subject")),
            nanopub.norm_text(triple.get("predicate")),
            nanopub.norm_text(triple.get("object")))


def dedup_candidates(candidates):
    """候选级去重：文本相似度 ≥ 0.82 或三元组相同 → 丢弃后者。

    保留优先级：章节优先级高 → 价值分高 → 原文顺序。
    """
    ordered = sorted(
        candidates,
        key=lambda c: (-c["priority"], -c["strength"],
                       c.get("page") or 0, c.get("block_id") or ""))
    kept, seen_text, seen_triple, dropped = [], [], set(), []
    seen_sp = {}  # (subject, predicate) -> [object 归一化文本]
    for c in ordered:
        t = nanopub.norm_text(c["clause"])
        tk = _triple_key(c["triple"])
        subj, pred = tk[0], tk[1]
        obj = tk[2]
        dup_of = None
        if tk in seen_triple:
            dup_of = "same_triple"
        else:
            for prev in seen_text:
                if difflib.SequenceMatcher(None, t, prev).ratio() >= 0.82:
                    dup_of = "near_duplicate"
                    break
            if not dup_of and (subj, pred) in seen_sp:
                for prev_obj in seen_sp[(subj, pred)]:
                    if (obj in prev_obj or prev_obj in obj) and len(obj) > 5:
                        dup_of = "same_subject_predicate_object_nested"
                        break
                    if difflib.SequenceMatcher(None, obj, prev_obj).ratio() >= 0.60:
                        dup_of = "same_subject_predicate_object_similar"
                        break
        if dup_of:
            dropped.append({"reason": "duplicate", "detail": dup_of,
                            "page": c.get("page"), "block_id": c.get("block_id"),
                            "sentence": c["clause"][:160]})
            continue
        kept.append(c)
        seen_text.append(t)
        seen_triple.add(tk)
        seen_sp.setdefault((subj, pred), []).append(obj)
    return kept, dropped


def select_candidates(candidates, max_claims=16):
    """按章节配额轮转选择，保证摘要/结论/结果都有覆盖。"""
    buckets = {}
    for c in sorted(candidates, key=lambda c: (-c["priority"], -c["strength"],
                                               c.get("page") or 0,
                                               c.get("block_id") or "")):
        buckets.setdefault(c["section_kind"], []).append(c)
    order = ["abstract", "conclusion", "contributions", "results",
             "discussion", "summary", "introduction", "captions", "other"]
    caps = dict(SECTION_QUOTA)
    # 章节标题识别失败时（只有 other 候选），放宽 other 配额，保证覆盖率
    recognized = sum(min(len(buckets.get(k) or []), caps.get(k, 2))
                     for k in order if k != "other")
    if recognized < 8:
        caps["other"] = max(caps.get("other", 2), 8)
    used = {k: 0 for k in order}
    selected = []
    while len(selected) < max_claims:
        progressed = False
        for kind in order:
            if len(selected) >= max_claims:
                break
            bucket = buckets.get(kind) or []
            cap = caps.get(kind, 2)
            if used[kind] >= cap or used[kind] >= len(bucket):
                continue
            selected.append(bucket[used[kind]])
            used[kind] += 1
            progressed = True
        if not progressed:
            break
    # 输出按章节优先级 + 原文顺序，便于人工复核
    selected.sort(key=lambda c: (-c["priority"], c.get("page") or 0,
                                 c.get("block_id") or ""))
    return selected


def minimal_quote(clause, triple):
    """把证据/断言收缩到「主体 → 客体」的最短连续子串（仍为原文子串）。

    subject 是 "this paper" 时从最近的 we/our 开始；找不到主体/客体则回退整句。
    """
    subj = (triple.get("subject") or "").strip()
    obj = (triple.get("object") or "").strip()
    if not subj or not obj:
        return clause
    low = clause.lower()
    start = None
    if subj.lower() == "this paper":
        for pron in ("we ", "our "):
            idx = low.find(pron)
            if idx != -1:
                start = idx
                break
    else:
        idx = low.find(subj.lower())
        if idx != -1:
            start = idx
    if start is None:
        return clause
    obj_idx = low.find(obj.lower(), start)
    if obj_idx == -1:
        return clause
    end = obj_idx + len(obj)
    while end < len(clause) and clause[end] in ".,;:!?。，；：！？)":
        end += 1
    candidate = clause[start:end].strip(" ,;:.")
    if len(candidate) >= 15:
        return candidate
    return clause


def build_np(cand, doc, index):
    """把候选断言变成完整 nanopublication 结构。"""
    triple = cand["triple"]
    text = minimal_quote(cand["clause"], triple)
    pub = nanopub.publication_from_doc(doc)
    doc_path = (doc.get("source") or {}).get("path")
    loc = {"page": cand.get("page")}
    if doc_path:
        loc["document"] = doc_path
    if cand.get("block_id"):
        loc["block_id"] = cand["block_id"]
    if cand.get("artifact_id"):
        loc["artifact_id"] = cand["artifact_id"]
    if cand.get("section"):
        loc["section"] = cand["section"]
    evidence = {
        "type": cand.get("evidence_type") or "direct_quote",
        "page": cand.get("page"),
        "quote": text,
    }
    if doc_path:
        evidence["document"] = doc_path
    if cand.get("block_id"):
        evidence["block_id"] = cand["block_id"]
    if cand.get("artifact_id"):
        evidence["artifact_id"] = cand["artifact_id"]
    if cand.get("section"):
        evidence["section"] = cand["section"]
    np_ = {
        "id": "np-%d" % (index + 1),
        "assertion": {
            "text": text,
            "triple": {
                "subject": triple["subject"],
                "predicate": triple["predicate"],
                "object": triple["object"],
            },
            "scope": extract_scope(cand["clause"]),
            "modality": extract_modality(cand["clause"]),
        },
        "provenance": {
            "publication": pub,
            "location": loc,
            "method": ("deterministic claim extraction v%s：句子切分 + 谓词词表 + "
                       "原文 quote 绑定" % TOOL_VERSION),
        },
        "pubinfo": {
            "creator": CREATOR,
            "license": "CC0（仅断言文本）；quote 版权属原文，仅供定位引用",
        },
        "evidence": [evidence],
        "extraction": {
            "rule": triple["rule"],
            "matched_span": triple["match_span"],
            "sentence_id": cand.get("sentence_id"),
            "strength": cand.get("strength"),
            "extractor_version": TOOL_VERSION,
        },
    }
    return np_


def gate_np(np_, docs):
    """输出前质量门禁：跑 nanopub 的 C1–C11，返回 (keep, reasons, checks)。"""
    checks, errors, warnings = nanopub.check_one_np(np_, docs, 0, set())
    reasons = []
    if errors:
        for e in errors:
            if e.startswith("C1"):
                reasons.append("too_broad")
            elif e.startswith("C2"):
                reasons.append("incomplete_triple")
            elif e.startswith("C4"):
                reasons.append("quote_not_grounded")
            elif e.startswith("C9"):
                reasons.append("predicate_direction")
            elif e.startswith("C10"):
                reasons.append("duplicate_id")
            else:
                reasons.append(e.split(":")[0].lower())
    for c in checks:
        if c["status"] == "warn":
            name = c["check"]
            if name == "C1_granularity":
                reasons.append("too_broad")
            elif name == "C5_subject_in_evidence":
                reasons.append("subject_missing_from_evidence")
            elif name == "C8_evidence_minimal":
                reasons.append("quote_not_minimal")
    # 去重理由
    reasons = list(dict.fromkeys(reasons))
    return (not reasons), reasons, checks


def confidence_from_checks(checks, cand):
    """确定性置信度：检查通过项 + 抽取信号；低分保留但要求复核。"""
    signals = []
    score = 0.45
    by_name = {c["check"]: c for c in checks}
    if by_name.get("C2_triple", {}).get("status") == "pass":
        score += 0.15
        signals.append("triple_complete")
    if by_name.get("C3_predicate_vocab", {}).get("status") == "pass":
        score += 0.12
        signals.append("controlled_predicate")
    if by_name.get("C5_subject_in_evidence", {}).get("status") == "pass":
        score += 0.12
        signals.append("subject_grounded")
    if by_name.get("C4_evidence", {}).get("status") == "pass":
        score += 0.10
        signals.append("quote_grounded")
    if cand.get("priority", 0) >= 0.9:
        score += 0.05
        signals.append("section:%s" % cand.get("section_kind"))
    if NUMERIC_RE.search(cand.get("clause") or ""):
        score += 0.05
        signals.append("numeric_result")
    warns = sum(1 for c in checks if c.get("status") == "warn")
    fails = sum(1 for c in checks if c.get("status") == "fail")
    score -= 0.08 * warns + 0.2 * fails
    score = round(max(0.05, min(0.95, score)), 3)
    level = "high" if score >= 0.80 else ("medium" if score >= 0.60 else "low")
    return {
        "level": level,
        "score": score,
        "signals": signals,
        "review_required": level == "low",
        "basis": ("确定性评分：%s；%d 警告 / %d 失败（检查项见 checks）"
                  % ("、".join(signals) if signals else "无额外信号", warns, fails)),
    }


def extract_from_doc(doc, max_claims=16):
    """单篇文档的完整抽取：候选 → 去重 → 选择 → 门禁 → 置信度。"""
    candidates, scanned = collect_candidates(doc)
    candidates, dup_dropped = dedup_candidates(candidates)
    selected = select_candidates(candidates, max_claims=max_claims)
    nps, rejected, accepted_cands = [], [], []
    for i, cand in enumerate(selected):
        np_ = build_np(cand, doc, i)
        keep, reasons, checks = gate_np(np_, [doc])
        if not keep:
            rejected.append({
                "reason": reasons[0],
                "reasons": reasons,
                "page": cand.get("page"),
                "block_id": cand.get("block_id"),
                "sentence": cand["clause"][:200],
            })
            continue
        np_["checks"] = checks
        np_["confidence"] = confidence_from_checks(checks, cand)
        accepted_cands.append(cand)
        nps.append(np_)
    # 重新编号，保证 id 连续
    for i, np_ in enumerate(nps):
        np_["id"] = "np-%d" % (i + 1)
    report = {
        "extractor_version": TOOL_VERSION,
        "source_document": doc.get("source", {}).get("path"),
        "sentences_scanned": scanned,
        "candidates_after_dedup": len(candidates),
        "selected": len(selected),
        "accepted": len(nps),
        "rejected": (dup_dropped + rejected)[:40],
        "rejected_count": len(dup_dropped) + len(rejected),
        "gaps": [],
    }
    if not candidates:
        report["gaps"].append(
            "目标章节中未匹配到可抽取的谓词断言；可能是扫描件、非英文/中文论文、"
            "或章节标题未被识别。未编造断言。")
    if not any(c.get("section_kind") == "abstract" for c in accepted_cands):
        report["gaps"].append("未从摘要章节抽到断言（可能无 Abstract 标题或摘要无可匹配谓词）。")
    if not any(c.get("section_kind") == "conclusion" for c in accepted_cands):
        report["gaps"].append("未从结论章节抽到断言（可能论文无 Conclusion 标题）。")
    return nps, report


def aggregate_fields(result):
    """从 nanopublications 重建顶层 assertions / evidence 聚合视图。"""
    nps = result.get("nanopublications") or []
    assertions, evidence = [], []
    for np_ in nps:
        a = np_.get("assertion") or {}
        assertions.append({
            "np_id": np_.get("id"),
            "text": a.get("text"),
            "triple": a.get("triple"),
            "scope": a.get("scope"),
            "modality": a.get("modality"),
            "confidence": np_.get("confidence"),
        })
        for e in np_.get("evidence") or []:
            item = dict(e)
            item["np_id"] = np_.get("id")
            evidence.append(item)
    result["assertions"] = assertions
    result["evidence"] = evidence
    return result


def build_nanopub_payload(docs, max_claims=16):
    """多文档 → 契约字段的完整负载（未跑 finalize 也可直接填契约）。"""
    all_nps, reports = [], []
    for doc in docs:
        try:
            nps, report = extract_from_doc(doc, max_claims=max_claims)
        except Exception as exc:  # 单篇失败不影响其他文档
            nps, report = [], {
                "extractor_version": TOOL_VERSION,
                "source_document": doc.get("source", {}).get("path"),
                "gaps": ["抽取异常：%s" % exc],
                "rejected": [], "rejected_count": 0,
            }
        for np_ in nps:
            all_nps.append(np_)
        reports.append(report)

    # 跨文档去重（多 PDF 时避免同一断言重复计数）
    deduped, cross_dups, seen_text, seen_triple = [], [], [], set()
    for np_ in all_nps:
        a = np_.get("assertion") or {}
        t = nanopub.norm_text(a.get("text"))
        tr = a.get("triple") or {}
        tk = _triple_key(tr)
        dup = tk in seen_triple or any(
            difflib.SequenceMatcher(None, t, prev).ratio() >= 0.90
            for prev in seen_text)
        if dup:
            cross_dups.append({"np_id": np_.get("id"),
                               "sentence": (a.get("text") or "")[:160]})
            continue
        deduped.append(np_)
        seen_text.append(t)
        seen_triple.add(tk)
    all_nps = deduped
    for i, np_ in enumerate(all_nps):
        np_["id"] = "np-%d" % (i + 1)
    # 聚合证据/断言
    assertions, evidence = [], []
    for np_ in all_nps:
        a = np_.get("assertion") or {}
        assertions.append({
            "np_id": np_.get("id"),
            "text": a.get("text"),
            "triple": a.get("triple"),
            "scope": a.get("scope"),
            "modality": a.get("modality"),
            "confidence": np_.get("confidence"),
        })
        for e in np_.get("evidence") or []:
            item = dict(e)
            item["np_id"] = np_.get("id")
            evidence.append(item)
    publication = nanopub.publication_from_doc(docs[0]) if docs else None
    provenance = []
    for doc in docs:
        src = doc.get("source", {}) or {}
        provenance.append({
            "publication": nanopub.publication_from_doc(doc),
            "source_file": {"path": src.get("path"), "sha256": src.get("sha256"),
                            "pages": src.get("pages")},
            "method": "pdf_structure 确定性解析 + extract.py v%s 断言抽取" % TOOL_VERSION,
        })
    quality = {
        "extractor_version": TOOL_VERSION,
        "documents": reports,
        "totals": {
            "accepted": len(all_nps),
            "rejected": sum(r.get("rejected_count", 0) for r in reports),
            "cross_document_duplicates": len(cross_dups),
            "gaps": sum(len(r.get("gaps") or []) for r in reports),
        },
        "cross_document_duplicates": cross_dups,
        "rules": {
            "granularity": "按句/分号/对照从句/编号列表拆分；C1 连接词或长度超限即拒绝",
            "subject": "subject 取自谓词前原文；裸代词/停用词/超长主体拒绝",
            "direction": "subject 在谓词前、object 在谓词后；C9 主体=对象拒绝",
            "grounding": "quote 为原文连续子串；C4 未落地拒绝",
            "duplicate": "文本相似度≥0.82 或三元组相同即去重",
            "confidence": "检查通过项累加；低分保留并标记 review_required",
        },
    }
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    return {
        "nanopublications": all_nps,
        "assertions": assertions,
        "evidence": evidence,
        "provenance": provenance,
        "pubinfo": {
            "creator": CREATOR,
            "created": now,
            "license": "CC0（仅断言文本）；quote 版权属原文，仅供定位引用",
        },
        "publication": publication,
        "quality_report": quality,
    }


# ---------------------------------------------------------------------------
# 自检：负例必须被拦截，正例必须通过（不依赖 PDF）
# ---------------------------------------------------------------------------
def _fake_doc(text):
    return {
        "source": {"path": "selftest.pdf", "sha256": "selftest", "pages": 1},
        "document": {"title": "Self Test Paper", "authors": ["A. Author"],
                     "abstract": text},
        "pages": [{"page": 1, "blocks": [
            {"id": "p1-b0", "type": "body", "text": text}]}],
        "tables": [], "figures": [], "formulas": [],
        "coverage": {"pages": 1, "pages_with_text": 1},
    }


def run_selftest():
    text = ("Our method achieves 95% accuracy on the benchmark. "
            "We propose a new parser that reduces errors.")
    doc = _fake_doc(text)
    quote = "Our method achieves 95% accuracy on the benchmark."

    def check(name, np_, expect_keep, expect_reason=None):
        keep, reasons, checks = gate_np(np_, [doc])
        ok = (keep == expect_keep) and (not expect_reason or expect_reason in reasons)
        return {"name": name, "ok": ok, "keep": keep, "reasons": reasons,
                "checks": [c["check"] + ":" + c["status"] for c in checks]}

    base = {
        "id": "np-t1",
        "assertion": {"text": quote,
                      "triple": {"subject": "Our method",
                                 "predicate": "achieves",
                                 "object": "95% accuracy"}},
        "provenance": {"publication": {"title": "Self Test Paper", "year": 2026},
                       "location": {"page": 1, "block_id": "p1-b0"}},
        "pubinfo": {"creator": "selftest"},
        "evidence": [{"type": "direct_quote", "page": 1, "block_id": "p1-b0",
                      "quote": quote}],
    }
    import copy

    results = []
    # 正例：quote 落地、主体在证据中、谓词受控、方向正确
    results.append(check("valid_assertion", copy.deepcopy(base), True))

    # 负例 1：编造 quote
    bad = copy.deepcopy(base)
    bad["evidence"][0]["quote"] = "This sentence is fabricated and absent from the paper."
    results.append(check("fabricated_quote", bad, False, "quote_not_grounded"))

    # 负例 2：主体缺失（主体不在证据中）
    bad = copy.deepcopy(base)
    bad["assertion"]["triple"]["subject"] = "Quantum gravity"
    results.append(check("missing_subject", bad, False,
                         "subject_missing_from_evidence"))

    # 负例 3：谓词方向错误（主体=对象）
    bad = copy.deepcopy(base)
    bad["assertion"]["triple"]["subject"] = "95% accuracy"
    bad["assertion"]["triple"]["object"] = "95% accuracy"
    results.append(check("predicate_direction", bad, False, "predicate_direction"))

    # 负例 4：过宽断言
    bad = copy.deepcopy(base)
    wide = ("Our method achieves 95% accuracy and reduces errors, while it improves "
            "robustness and demonstrates generalization, and therefore it enables "
            "broader use. " * 6)
    bad["assertion"]["text"] = wide
    bad["evidence"][0]["quote"] = text  # quote 仍在原文
    results.append(check("too_broad", bad, False, "too_broad"))

    # 负例 5：三元组不完整
    bad = copy.deepcopy(base)
    bad["assertion"]["triple"]["predicate"] = ""
    results.append(check("incomplete_triple", bad, False, "incomplete_triple"))

    # 抽取器正例：能从同一段文字抽出至少 2 条断言
    nps, report = extract_from_doc(doc, max_claims=4)
    extract_ok = len(nps) >= 2 and all(
        n["assertion"]["triple"] and n["evidence"] for n in nps)
    results.append({"name": "extract_from_text", "ok": extract_ok,
                    "accepted": len(nps),
                    "triples": [n["assertion"]["triple"] for n in nps]})

    # 负例 6：重复候选必须去重
    cand = {"page": 1, "block_id": "p1-b0", "section": "Abstract",
            "section_kind": "abstract", "priority": 1.0, "strength": 5.0,
            "clause": quote,
            "triple": {"subject": "Our method", "predicate": "achieves",
                       "object": "95% accuracy"}}
    kept, dropped = dedup_candidates([dict(cand), dict(cand)])
    results.append({"name": "duplicate_candidate", "ok":
                    len(kept) == 1 and bool(dropped)
                    and dropped[0].get("reason") == "duplicate",
                    "kept": len(kept), "dropped": len(dropped)})

    ok = all(r["ok"] for r in results)
    print(json.dumps({"ok": ok, "tests": results}, ensure_ascii=False, indent=1))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description="确定性候选断言抽取器")
    ap.add_argument("--parse", default=None, help="单个 *.parse.json")
    ap.add_argument("--parses", default=None, help="parse.json 目录")
    ap.add_argument("--out", default=None, help="输出 payload JSON")
    ap.add_argument("--max-claims", type=int, default=16)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return run_selftest()
    docs = []
    if args.parse:
        docs.append(nanopub.load_json(args.parse))
    if args.parses:
        docs.extend(nanopub.collect_docs(args.parses))
    if not docs:
        ap.error("需要 --parse / --parses / --selftest")
    payload = build_nanopub_payload(docs, max_claims=args.max_claims)
    if args.out:
        nanopub.save_json(args.out, payload)
        print(json.dumps({"ok": True, "out": args.out,
                          "accepted": len(payload["nanopublications"]),
                          "quality": payload["quality_report"]["totals"]},
                         ensure_ascii=False, indent=1))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
