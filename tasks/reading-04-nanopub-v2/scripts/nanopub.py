#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Nanopublication 断言构建器（确定性部分）。

设计原则：断言内容由 Agent 生成（需要语义判断），
其余一切可确定的部分都由本脚本完成，保证可复现、可回查：

- sentences  句子级切分：把正文 block 切成可定位的句子（id = <block_id>-s<n>），
             并标记并列/因果连接词（split_hint），给出"该句可能含多条断言"的可复现提示
- scaffold   从 parse.json 构建 nanopub 骨架：publication / pubinfo / provenance /
             候选句子（供 Agent 挑选用），断言正文留给 Agent
- finalize   后处理 result.json：编号、补全来源元数据、质量检查（粒度/主体/谓词/
             引文落地/去重/方向/最小性）、置信度、聚合 assertions/evidence
- check      对 result.json 独立跑一遍质量检查并打印报告
- export     导出为 JSONL / JSON（下游可直接解析，无需人工清洗）

用法示例：
  python nanopub.py sentences --parse paper.parse.json --limit 40
  python nanopub.py scaffold --parse paper.parse.json --out nanopub_template.json
  python nanopub.py finalize --result result.json --parses /app/work/parses
  python nanopub.py check --result result.json --parses /app/work/parses
  python nanopub.py export --result result.json --out out.jsonl --format jsonl
"""

import argparse
import datetime
import difflib
import json
import re
import sys
from pathlib import Path

TOOL_VERSION = "2.0.0"
CREATOR = "pdf-nanopub-evidence skill (nanopub.py) v%s" % TOOL_VERSION

# 断言证据类型受控词表
EVIDENCE_TYPES = {
    "direct_quote": "正文原句引用（最小充分证据的默认形态）",
    "table_data": "表格数据（artifact_id + 单元格/行列）",
    "figure_caption": "图或题注（artifact_id）",
    "formula_text": "公式文本（artifact_id 或 block_id）",
    "inferred_from": "非直接引用的推论（必须写明推断依据与原文位置）",
    "multiple_sources": "多个位置共同支撑（各条 evidence 分别列出）",
}

# 关系类型受控词表（与 references/relation-vocabulary.md 保持一致）。
# 值：direction = asymmetric（主体/对象不可互换）| symmetric（可互换）
RELATION_VOCAB = {
    # 报告/主张类
    "reports": "asymmetric", "claims": "asymmetric", "proposes": "asymmetric",
    "introduces": "asymmetric", "demonstrates": "asymmetric",
    "shows": "asymmetric", "finds": "asymmetric", "observes": "asymmetric",
    "states": "asymmetric", "suggests": "asymmetric",
    "indicates": "asymmetric", "presents": "asymmetric",
    "formalizes": "asymmetric", "releases": "asymmetric",
    "constructs": "asymmetric", "designs": "asymmetric",
    "develops": "asymmetric", "maintains": "asymmetric",
    "studies": "asymmetric", "benchmarks": "asymmetric",
    "filters": "asymmetric", "selects": "asymmetric",
    "extends": "asymmetric", "offers": "asymmetric",
    "provides": "asymmetric", "supports": "asymmetric",
    # 比较类
    "outperforms": "asymmetric", "underperforms": "asymmetric",
    "achieves": "asymmetric", "exceeds": "asymmetric",
    "compared_to": "asymmetric", "is_better_than": "asymmetric",
    # 因果/影响类
    "causes": "asymmetric", "increases": "asymmetric",
    "decreases": "asymmetric", "improves": "asymmetric",
    "reduces": "asymmetric", "leads_to": "asymmetric",
    "results_in": "asymmetric", "affects": "asymmetric",
    "enables": "asymmetric", "contributes_to": "asymmetric",
    "reconstructs": "asymmetric", "reveals": "asymmetric",
    "requires": "asymmetric", "remains": "asymmetric",
    "correlates_with": "symmetric", "associated_with": "symmetric",
    # 结构/属性类
    "is_a": "asymmetric", "has_property": "asymmetric",
    "contains": "asymmetric", "includes": "asymmetric",
    "consists_of": "asymmetric", "uses": "asymmetric",
    "evaluated_on": "asymmetric", "measured_by": "asymmetric",
    "located_in": "asymmetric", "part_of": "asymmetric",
    "published_as": "asymmetric", "released_in": "asymmetric",
    # 被动态（X is proposed/evaluated/released ...）
    "is_proposed": "asymmetric", "is_introduced": "asymmetric",
    "is_presented": "asymmetric", "is_released": "asymmetric",
    "is_evaluated": "asymmetric", "is_designed": "asymmetric",
    "is_optimized": "asymmetric", "is_used": "asymmetric",
    "is_adopted": "asymmetric", "is_employed": "asymmetric",
    "is_constructed": "asymmetric", "is_developed": "asymmetric",
    "is_reported": "asymmetric", "is_shown": "asymmetric",
    "is_reconstructed": "asymmetric", "is_obtained": "asymmetric",
    "is_generated": "asymmetric", "is_computed": "asymmetric",
    "is_calculated": "asymmetric", "is_defined": "asymmetric",
    "is_measured": "asymmetric", "is_verified": "asymmetric",
    "is_compared": "asymmetric", "is_trained": "asymmetric",
}

# 句内连接词：并列/转折类 → 可能含多条独立断言；因果类 → 至少是"主张+理由"两条
COORD_CONNECTORS = [
    " and ", " as well as ", " in addition", " moreover", " furthermore",
    " but ", " however", " whereas ", " while ", " although ", " though ",
    " despite ", " in contrast", " on the other hand", "; ",
]
CAUSAL_CONNECTORS = [
    " because ", " due to ", " thus", " therefore", " hence",
    " consequently", " leading to", " resulting in", " causing ",
    " driven by", " indicating ", " suggesting ", " which leads to",
]

# 缩写保护：句点切分时避免在缩写/编号处断句
ABBREV_RE = re.compile(
    r"(?:e\.g|i\.e|et al|vs|cf|etc|fig|eq|ref|sec|no|vol|pp|approx|"
    r"dr|prof|mr|ms|al)\.(?=\s+(?:[0-9(]|[a-z]))", re.IGNORECASE)
DECIMAL_RE = re.compile(r"(?<!\d)\.\d+")

ARXIV_RE = re.compile(r"arxiv:\s*(\d{4})\.(\d{4,5})\s*v(\d+)", re.IGNORECASE)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
YEAR_RE = re.compile(r"\b(19|20)(\d{2})\b")

# 正文段落里出现的年份取中位数附近（论文发表年通常出现次数最多且 ≥2000）
def guess_year(blocks):
    years = []
    for b in blocks:
        for m in YEAR_RE.finditer(b.get("text") or ""):
            y = int(m.group(0))
            if 1990 <= y <= 2035:
                years.append(y)
    if not years:
        return None
    # 出现最多的年份；同频取最小（正文年份通常更晚，但引用列表年份偏早，这里取众数）
    from collections import Counter
    return Counter(years).most_common(1)[0][0]


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def norm_text(text):
    """归一化（用于比对，不用于输出）：去空白/常见标点，小写。"""
    if not text:
        return ""
    text = re.sub(r"[\s\"'“”‘’`’\-–—]+", "", str(text))
    text = re.sub(r"[.,;:()\[\]{}!?。，；：！？（）\[\]…]+", "", text)
    return text.lower()


def ground_text(text):
    """证据回查用：只归一空白，保留标点，要求 quote 是原文的连续子串。"""
    if not text:
        return ""
    return re.sub(r"\s+", " ", str(text)).strip()


def detect_connectors(sentence):
    """返回句子中命中的连接词列表（split_hint 的可复现依据）。"""
    s = sentence.lower()
    return [c.strip() for c in COORD_CONNECTORS + CAUSAL_CONNECTORS if c in s]


def split_sentences(text):
    """确定性句子切分（英文为主，兼容中文句号）。

    保护常见缩写与小数，避免误断句。返回 [(句子文本, 连接词列表)]。
    """
    if not text:
        return []
    protected = []

    def prot(m):
        protected.append(m.group(0))
        return "\x00%d\x00" % (len(protected) - 1)

    t = ABBREV_RE.sub(prot, text)
    t = DECIMAL_RE.sub(prot, t)
    # 中文句末标点后通常没有空格：先按中文标点断句（不影响英文缩写保护）
    t = re.sub(r"(?<=[。！？；])\s*", "\x01", t)
    # 句末标点 + 空白 + 大写/数字/引号/括号开头 → 断句
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'“‘])|\x01", t)
    out = []
    for p in parts:
        p = re.sub(r"\x00(\d+)\x00",
                   lambda m: protected[int(m.group(1))] if int(m.group(1)) < len(protected) else m.group(0), p)
        p = p.strip()
        if p:
            out.append((p, detect_connectors(p)))
    return out


def collect_docs(parses_dir):
    """读取目录（含子目录）下所有 *.parse.json。"""
    docs = []
    for p in sorted(str(x) for x in Path(parses_dir).rglob("*.parse.json")):
        try:
            docs.append(load_json(p))
        except Exception:
            continue
    return docs


def find_block(doc, block_id):
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("id") == block_id:
                return pg.get("page"), b
    return None, None


AUTHOR_AFFIL_STOP = {
    "google", "brain", "research", "university", "institute", "department",
    "school", "college", "laboratory", "lab", "inc", "ltd", "corp",
    "microsoft", "meta", "openai", "deepmind", "facebook", "amazon", "nvidia",
    "ibm", "apple", "tencent", "alibaba", "baidu", "huawei", "bytedance",
    "abstract", "introduction", "keywords", "attention", "proceedings",
    "conference", "neural", "information", "processing", "systems",
    "provided", "copyright", "license", "arxiv", "preprint",
}
AUTHOR_TOKEN_RE = re.compile(
    r"((?:[A-ZÀ-Ž][\w'’\-\.]*\s*){2,4})")


def authors_from_front_page(doc):
    """首页作者启发式：仅当元数据/结构化作者为空时使用。

    只扫描 Abstract 之前的块；按邮箱、单位关键词、符号截断，
    要求 2–4 个首字母大写词，且首词不在单位/通用词停用表中。
    """
    blocks = []
    for pg in doc.get("pages", []) or []:
        if pg.get("page") != 1:
            continue
        for b in pg.get("blocks", []) or []:
            text = (b.get("text") or "").strip()
            if b.get("type") == "heading" and re.match(
                    r"^(?:abstract|keywords|ccs concepts)\b", text, re.I):
                blocks.append(None)
                break
            blocks.append(text)
        break
    title = ((doc.get("document") or {}).get("title") or "").strip().lower()
    authors, seen = [], set()
    for text in blocks:
        if text is None:
            break
        if not text or "arxiv:" in text.lower():
            continue
        if title and title[:40] and text.lower().startswith(title[:40]):
            continue
        # 去掉邮箱、符号、学位标记
        t = re.sub(r"\b[\w\.\-+]+@[\w\.\-]+\.\w+\b", " ", text)
        t = re.sub(r"[∗†‡*§¶]", " ", t)
        # 在单位/地名关键词处截断
        cut = len(t)
        for kw in ("Google", "University", "Institute", "Department", "School",
                   "College", "Laboratory", "Research", "Microsoft", "Meta",
                   "OpenAI", "DeepMind", "Amazon", "NVIDIA", "IBM", "Inc."):
            idx = t.find(kw)
            if idx > 0:
                cut = min(cut, idx)
        t = t[:cut]
        # 去掉括号与数字编号
        t = re.sub(r"\([^)]*\)|\d+", " ", t).strip(" ,;:-–—")
        if not t:
            continue
        m = AUTHOR_TOKEN_RE.match(t)
        if not m:
            continue
        name = re.sub(r"\s+", " ", m.group(1)).strip().rstrip(".")
        tokens = name.split()
        if not (2 <= len(tokens) <= 4):
            continue
        if tokens[0].lower() in AUTHOR_AFFIL_STOP:
            continue
        if any(tok.lower() in AUTHOR_AFFIL_STOP for tok in tokens):
            continue
        key = norm_text(name)
        if key and key not in seen:
            seen.add(key)
            authors.append(name)
    return authors[:30]


def publication_from_doc(doc):
    """从 parse.json 提取来源文献元数据（标题/作者/年份/arXiv/DOI，尽力而为）。"""
    docinfo = doc.get("document", {}) or {}
    src = doc.get("source", {}) or {}
    meta = src.get("metadata", {}) or {}
    title = docinfo.get("title") or meta.get("title") or None
    authors = docinfo.get("authors") or []
    authors_source = "document" if authors else None
    if not authors and meta.get("author"):
        authors = [a.strip() for a in re.split(r"[;,]|\band\b", meta["author"]) if a.strip()]
        authors_source = "pdf_metadata"
    if not authors:
        authors = authors_from_front_page(doc)
        authors_source = "front_page_heuristic" if authors else None
    year = None
    year_source = None
    version = None
    arxiv_id = None
    blocks = [b for pg in doc.get("pages", []) for b in pg.get("blocks", [])]
    for b in blocks[:40]:  # arXiv 编号通常在前几页
        m = ARXIV_RE.search(b.get("text") or "")
        if m:
            arxiv_id = "%s.%s" % (m.group(1), m.group(2))
            version = "v%s" % m.group(3)
            yy = int(m.group(1)[:2])  # arXiv 编号是 YYMM 格式
            year = (2000 + yy) if yy <= 30 else (1900 + yy)
            year_source = "arxiv_id"
            break
    if year is None:
        year = guess_year(blocks)
        year_source = "body_year_mode" if year else None
    doi = None
    for b in blocks:
        m = DOI_RE.search(b.get("text") or "")
        if m and "10." in m.group(0) and not b.get("text", "").startswith("arXiv"):
            doi = m.group(0)
            break
    pub = {}
    if title:
        pub["title"] = title
    if authors:
        pub["authors"] = authors
        pub["authors_source"] = authors_source
    if year:
        pub["year"] = year
        pub["year_source"] = year_source
    if arxiv_id:
        pub["arxiv_id"] = arxiv_id
    if version:
        pub["version"] = version
    if doi:
        pub["doi"] = doi
    pub["extraction_method"] = "pdf_structure 确定性解析 + 元数据"
    return pub


def scaffold(doc):
    """从一篇 parse.json 构建 nanopub 骨架模板（断言正文留给 Agent）。"""
    pub = publication_from_doc(doc)
    src = doc.get("source", {}) or {}
    # 候选句子：摘要/引言/结果/讨论/结论章节，标注 split_hint
    candidates = []
    wanted = ("abstract", "introduction", "results", "discussion", "conclusion")
    section_title = ""
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("type") == "heading":
                section_title = b.get("text", "")
            if b.get("type") not in ("body",):
                continue
            if not any(w in section_title.lower() for w in wanted):
                continue
            for text, conns in split_sentences(b.get("text")):
                if len(text) < 12 or re.fullmatch(r"[\d\s\.\-–—,;:()\[\]\+]+", text):
                    continue  # 数字/碎片噪声句不作为候选
                candidates.append({
                    "page": pg.get("page"),
                    "block_id": b.get("id"),
                    "section": section_title,
                    "text": text,
                    "split_hint": bool(conns),
                    "connectors": conns,
                })
    return {
        "publication": pub,
        "pubinfo": {
            "creator": CREATOR,
            "created": None,  # finalize 时填实际时间
            "license": "CC0（仅断言文本；quote 版权属原文，仅供定位引用）",
            "source_file": {
                "path": src.get("path"),
                "sha256": src.get("sha256"),
                "pages": src.get("pages"),
            },
        },
        "candidate_hints": candidates[:120],
        "note": "候选句子仅作挑选依据；正式断言必须由 Agent 依据原文填写 quote，"
                "并在 evidence 中给出 page + block_id。split_hint=true 的句子"
                "通常需要拆成多条原子断言。",
    }


def _np_assertion(np_):
    return (np_.get("assertion") or {}) if isinstance(np_.get("assertion"), dict) else {}


def _np_location(np_):
    prov = np_.get("provenance") or {}
    if isinstance(prov, dict):
        return prov.get("location") or {}
    return {}


def norm_predicate(pred):
    if not pred:
        return ""
    return re.sub(r"[\s\-]+", "_", str(pred).strip().lower())


def check_one_np(np_, docs, index, used_ids):
    """对单条 nanopublication 跑质量检查。返回 (checks, errors, warnings)。"""
    checks = []
    errors = []
    warnings = []
    assertion = _np_assertion(np_)
    text = (assertion.get("text") or "").strip()
    triple = assertion.get("triple")
    if isinstance(triple, dict):
        subj = (triple.get("subject") or "").strip()
        pred = (triple.get("predicate") or "").strip()
        obj = (triple.get("object") or "").strip()
    else:
        subj = pred = obj = ""

    # C1 断言粒度：过宽/复合句检测（可复现判据：连接词数量 + 长度）
    conns = detect_connectors(text)
    if len(conns) >= 2 or len(text) > 600:
        checks.append({"check": "C1_granularity", "status": "warn",
                       "detail": "断言含 %d 个连接词（%s），可能含多条独立断言，建议拆分"
                                 % (len(conns), ", ".join(conns[:4]))})
        warnings.append("C1: np#%d 断言可能过宽，建议拆分" % (index + 1))
    else:
        checks.append({"check": "C1_granularity", "status": "pass",
                       "detail": "单条断言（连接词 %d 个）" % len(conns)})

    # C2 三元组完整性：subject/predicate/object 三者缺一不可（或显式 text_only）
    if subj and pred and obj:
        checks.append({"check": "C2_triple", "status": "pass", "detail": "三元组完整"})
    elif not subj and not pred and not obj and text:
        checks.append({"check": "C2_triple", "status": "warn",
                       "detail": "未提供三元组（text_only 断言），下游检索能力受限"})
        warnings.append("C2: np#%d 缺少三元组" % (index + 1))
    else:
        checks.append({"check": "C2_triple", "status": "fail",
                       "detail": "三元组不完整：subject=%r predicate=%r object=%r"
                                 % (subj, pred, obj)})
        errors.append("C2: np#%d 三元组不完整" % (index + 1))

    # C3 谓词受控词表
    npred = norm_predicate(pred)
    if npred:
        if npred in RELATION_VOCAB:
            checks.append({"check": "C3_predicate_vocab", "status": "pass",
                           "detail": "谓词 %s 在受控词表内（%s）"
                                     % (pred, RELATION_VOCAB[npred])})
        else:
            checks.append({"check": "C3_predicate_vocab", "status": "warn",
                           "detail": "谓词 %s 不在受控词表内（自由谓词），"
                                     "下游合并/检索可能失效" % pred})
            warnings.append("C3: np#%d 谓词不在受控词表" % (index + 1))
    else:
        checks.append({"check": "C3_predicate_vocab", "status": "warn",
                       "detail": "无谓词"})
        warnings.append("C3: np#%d 无谓词" % (index + 1))

    # C9 方向检查：非对称谓词不允许主体=对象
    if npred in RELATION_VOCAB and RELATION_VOCAB[npred] == "asymmetric" and subj and obj:
        if norm_text(subj) == norm_text(obj):
            checks.append({"check": "C9_direction", "status": "fail",
                           "detail": "非对称谓词 %s 的主体与对象相同" % pred})
            errors.append("C9: np#%d 方向错误（主体=对象）" % (index + 1))
        else:
            checks.append({"check": "C9_direction", "status": "pass",
                           "detail": "方向正确（非对称谓词，主体≠对象）"})
    else:
        checks.append({"check": "C9_direction", "status": "pass",
                       "detail": "无需方向检查"})

    # C6 来源完整性
    prov = np_.get("provenance") or {}
    loc = _np_location(np_)
    pub = (prov.get("publication") or {}) if isinstance(prov, dict) else {}
    has_loc = bool(loc.get("page") and (loc.get("block_id") or loc.get("artifact_id")))
    has_pub = bool(isinstance(pub, dict) and pub.get("title") and pub.get("year"))
    if has_loc and has_pub:
        checks.append({"check": "C6_provenance", "status": "pass",
                       "detail": "来源元数据完整（文献 + 位置）"})
    else:
        checks.append({"check": "C6_provenance", "status": "warn",
                       "detail": "provenance 不完整：location=%s publication=%s"
                                 % (has_loc, has_pub)})
        warnings.append("C6: np#%d provenance 不完整" % (index + 1))

    # C7 + C4：证据类型合法 + quote 落地校验
    evidence = np_.get("evidence") or []
    if not evidence:
        checks.append({"check": "C4_evidence", "status": "fail",
                       "detail": "没有任何 evidence，断言无法回查"})
        errors.append("C4: np#%d 缺少证据" % (index + 1))
    all_quotes = []
    for e in evidence:
        etype = e.get("type")
        if etype not in EVIDENCE_TYPES:
            checks.append({"check": "C7_evidence_type", "status": "warn",
                           "detail": "证据类型 %r 不在受控词表（%s）"
                                     % (etype, sorted(EVIDENCE_TYPES))})
            warnings.append("C7: np#%d 证据类型非法" % (index + 1))
        quote = (e.get("quote") or "").strip()
        if not quote:
            checks.append({"check": "C4_evidence", "status": "warn",
                           "detail": "证据缺少 quote（无法定位原文片段）"})
            warnings.append("C4: np#%d 证据缺少 quote" % (index + 1))
            continue
        all_quotes.append(quote)
        if len(quote) > 500:
            checks.append({"check": "C8_evidence_minimal", "status": "warn",
                           "detail": "quote 长度 %d > 500，可能不是最小充分证据" % len(quote)})
            warnings.append("C8: np#%d quote 过长" % (index + 1))
        grounded, where = quote_grounded(e, docs)
        if grounded:
            checks.append({"check": "C4_evidence", "status": "pass",
                           "detail": "quote 在原文 %s 中找到" % where})
        else:
            checks.append({"check": "C4_evidence", "status": "fail",
                           "detail": "quote 未能在对应 block/artifact 原文中找到：%s"
                                     % str(quote)[:80]})
            errors.append("C4: np#%d quote 未落地" % (index + 1))
    # C5' 主体落地：主语应出现在证据片段中（代词/泛指主语跳过）；
    # 多条证据时按全体证据的并集判断（multiple_sources 场景）
    if subj and evidence:
        _words = subj.split()
        _pronouns = {"it", "they", "we", "he", "she", "this", "that", "these", "those"}
        _generic = _words[0].lower() in _pronouns and len(_words) <= 2
        if _generic:
            checks.append({"check": "C5_subject_in_evidence", "status": "pass",
                           "detail": "主语为代词/泛指（%r），跳过主体落地检查" % subj})
        else:
            combined = norm_text(" ".join(all_quotes))
            if norm_text(subj) and norm_text(subj) in combined:
                checks.append({"check": "C5_subject_in_evidence", "status": "pass",
                               "detail": "主体 %r 出现在证据片段中" % subj})
            else:
                checks.append({"check": "C5_subject_in_evidence", "status": "warn",
                               "detail": "主体 %r 未出现在任何证据片段中（可能主体混淆或证据不匹配）"
                                         % subj})
                warnings.append("C5: np#%d 主体不在证据中" % (index + 1))

    # id 唯一性
    np_id = np_.get("id")
    if np_id in used_ids:
        checks.append({"check": "C10_id", "status": "fail", "detail": "id %s 重复" % np_id})
        errors.append("C10: np id 重复：%s" % np_id)
    else:
        used_ids.add(np_id)
        checks.append({"check": "C10_id", "status": "pass", "detail": "id 唯一"})
    return checks, errors, warnings


def quote_grounded(evidence, docs):
    """校验 quote 是否出现在对应 block / artifact 的原文中。返回 (bool, 位置说明)。"""
    quote = ground_text(evidence.get("quote"))
    if not quote or not docs:
        return False, "无 quote 或无解析文档"
    bid = evidence.get("block_id")
    aid = evidence.get("artifact_id")
    # 多文档时按 evidence.document 限定来源，避免不同 PDF 的 block_id 串号
    doc_path = evidence.get("document")
    if doc_path:
        scoped = [d for d in docs
                  if (d.get("source") or {}).get("path") == doc_path]
        if scoped:
            docs = scoped
    for d in docs:
        if bid:
            _, b = find_block(d, bid)
            if b and quote in ground_text(b.get("text")):
                return True, "block %s（p.%s）" % (bid, find_block(d, bid)[0])
        if aid:
            for t in d.get("tables", []) or []:
                if t.get("id") == aid:
                    hay = ground_text(t.get("markdown") or "") + " " + ground_text(t.get("caption") or "")
                    if quote in hay:
                        return True, "表格 %s（p.%s）" % (aid, t.get("page"))
            for f in d.get("figures", []) or []:
                if f.get("id") == aid:
                    if quote in ground_text(f.get("caption") or ""):
                        return True, "图 %s（p.%s）" % (aid, f.get("page"))
            for f in d.get("formulas", []) or []:
                if f.get("id") == aid:
                    if quote in ground_text(f.get("text") or ""):
                        return True, "公式 %s（p.%s）" % (aid, f.get("page"))
    return False, "未匹配"


def coerce_nps(result, docs):
    """把 result 里的 nanopublications / assertions 统一成 np 列表（含草稿修复）。"""
    nps = result.get("nanopublications")
    if isinstance(nps, list) and nps:
        return nps
    if isinstance(result.get("assertions"), list) and result["assertions"]:
        wrapped = []
        for i, a in enumerate(result["assertions"]):
            if isinstance(a, dict) and a.get("assertion"):
                wrapped.append(a)  # 已经是 np 形态
            else:
                wrapped.append({
                    "id": "np-%d" % (i + 1),
                    "assertion": a if isinstance(a, dict) else {"text": str(a)},
                    "provenance": {},
                    "pubinfo": {},
                    "evidence": a.get("evidence") if isinstance(a, dict) else [],
                })
        return wrapped
    return []


def dedup_nps(nps):
    """近似去重：相似度 ≥ 0.9 视为重复；保留第一条，丢弃后续。返回 (kept, removed)。"""
    kept = []
    removed = []
    used_texts = []
    for np_ in nps:
        a = _np_assertion(np_)
        t = norm_text(a.get("text"))
        dup_of = None
        if t:
            for prev_id, prev_t in used_texts:
                ratio = difflib.SequenceMatcher(None, t, prev_t).ratio()
                if ratio >= 0.9 or (min(len(t), len(prev_t)) > 20
                                    and (t in prev_t or prev_t in t)):
                    dup_of = prev_id
                    break
        if dup_of:
            # 去重命中：从交付列表中移除，只留第一条；在 quality_report 记录
            np_["duplicate_of"] = dup_of
            removed.append(np_)
            continue
        used_texts.append((np_.get("id"), t))
        kept.append(np_)
    return kept, removed


def finalize(result, docs):
    """后处理 result.json：编号/元数据/质量检查/去重/聚合。返回更新后的 result。"""
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    nps = coerce_nps(result, docs)
    nps, duplicates_removed = dedup_nps(nps)
    pub_source = None
    if docs:
        pub_source = publication_from_doc(docs[0])
    all_errors = []
    all_warnings = []
    if duplicates_removed:
        qr = result.get("quality_report")
        if not isinstance(qr, dict):
            qr = {}
            result["quality_report"] = qr
        qr["duplicates_removed"] = [
            {"id": np_.get("id"), "duplicate_of": np_.get("duplicate_of")}
            for np_ in duplicates_removed]
        all_warnings.append("C11: 已移除 %d 条重复断言（见 quality_report.duplicates_removed）"
                            % len(duplicates_removed))
    used_ids = set()
    for i, np_ in enumerate(nps):
        if not np_.get("id"):
            np_["id"] = "np-%d" % (i + 1)
        assertion = np_.get("assertion")
        if not isinstance(assertion, dict):
            np_["assertion"] = {"text": str(assertion or "")}
            assertion = np_["assertion"]
        assertion.setdefault("text", "")
        assertion.setdefault("triple", None)
        assertion.setdefault("scope", None)
        assertion.setdefault("modality", "reported")
        prov = np_.get("provenance")
        if not isinstance(prov, dict):
            prov = {}
            np_["provenance"] = prov
        if not prov.get("publication") and pub_source:
            prov["publication"] = pub_source
        if not prov.get("method"):
            prov["method"] = ("agent 断言抽取（nanopub 规则 v%s）+ "
                              "pdf_structure 确定性句子切分" % TOOL_VERSION)
        loc = prov.get("location")
        if not isinstance(loc, dict):
            loc = {}
            prov["location"] = loc
        if not loc.get("page"):
            ev = np_.get("evidence") or []
            if ev and ev[0].get("page"):
                loc["page"] = ev[0]["page"]
                if ev[0].get("block_id"):
                    loc["block_id"] = ev[0]["block_id"]
                elif ev[0].get("artifact_id"):
                    loc["artifact_id"] = ev[0]["artifact_id"]
        pubinfo = np_.get("pubinfo")
        if not isinstance(pubinfo, dict):
            pubinfo = {}
            np_["pubinfo"] = pubinfo
        if not pubinfo.get("creator"):
            pubinfo["creator"] = CREATOR
        if not pubinfo.get("created"):
            pubinfo["created"] = now
        checks, errors, warnings = check_one_np(np_, docs, i, used_ids)
        np_["checks"] = checks
        nerr = sum(1 for c in checks if c["status"] == "fail")
        nwarn = sum(1 for c in checks if c["status"] == "warn")
        level = "high" if nerr == 0 and nwarn <= 1 else ("medium" if nerr == 0 else "low")
        # 保留 extract.py 写入的确定性置信度信号（score/signals/review_required）
        prev_conf = np_.get("confidence")
        conf = {
            "level": level,
            "basis": "质量检查：%d 失败 / %d 警告（见 checks 字段，判定依据见 references/assertion-rules.md）"
                     % (nerr, nwarn),
        }
        if isinstance(prev_conf, dict):
            for key in ("score", "signals", "review_required"):
                if key in prev_conf:
                    conf[key] = prev_conf[key]
        np_["confidence"] = conf
        all_errors.extend(errors)
        all_warnings.extend(warnings)

    # C5/C8 在 v2 中按硬失败处理，status 必须与 validate 口径一致
    for w in all_warnings:
        if w.startswith(("C5:", "C8:")):
            all_errors.append(w)
    if nps:
        result["nanopublications"] = nps
    # 聚合顶层 assertions：与 nanopublications 一一对应
    if "assertions" in result and not result.get("assertions"):
        result["assertions"] = [{
            "np_id": np_.get("id"),
            "text": _np_assertion(np_).get("text"),
            "triple": _np_assertion(np_).get("triple"),
            "scope": _np_assertion(np_).get("scope"),
            "modality": _np_assertion(np_).get("modality"),
        } for np_ in nps]
    # 聚合顶层 evidence：全部 np 证据（含 np 归属），保持可回查
    if "evidence" in result and not result.get("evidence"):
        agg = []
        for np_ in nps:
            for e in (np_.get("evidence") or []):
                entry = dict(e)
                entry["np_id"] = np_.get("id")
                agg.append(entry)
        result["evidence"] = agg
    # 顶层 provenance / pubinfo / publication 自动补
    if "provenance" in result and not result.get("provenance") and docs:
        result["provenance"] = [{
            "publication": pub_source,
            "source_file": {"path": d.get("source", {}).get("path"),
                            "sha256": d.get("source", {}).get("sha256")},
            "method": "pdf_structure 确定性解析 + nanopub 断言管线",
        } for d in docs]
    if "pubinfo" in result and not result.get("pubinfo"):
        result["pubinfo"] = {"creator": CREATOR, "created": now,
                             "license": "CC0（断言文本）；quote 版权属原文"}
    if "publication" in result and not result.get("publication") and pub_source:
        result["publication"] = pub_source

    if not nps and result.get("status") != "failed":
        result["status"] = "partial"
        result.setdefault("uncertainty", []).append({
            "note": "未产出任何 nanopublication 断言（nanopublications 为空）"})
    # 聚合后重算 pending_fields 与 status（assertions/evidence 可能已由本脚本补上）
    pending = []
    for name in (result.get("pending_fields") or []):
        val = result.get(name)
        is_empty = (val is None
                    or (isinstance(val, str) and not val.strip())
                    or (isinstance(val, (list, dict)) and len(val) == 0))
        if is_empty:
            pending.append(name)
    result["pending_fields"] = pending
    if result.get("status") not in ("failed", "refused", "undetermined"):
        result["status"] = "success" if (not pending and not all_errors) else "partial"
    log = result.get("change_log")
    if not isinstance(log, list):
        log = []
    log.append({"action": "nanopub_finalize", "tool": "nanopub.py",
                "at": now, "nps": len(nps),
                "errors": all_errors[:20], "warnings": all_warnings[:20]})
    result["change_log"] = log
    return result, all_errors, all_warnings


def check_report(result, docs):
    """独立质量检查：对 result 中每条 np 重跑检查，返回报告。"""
    nps = coerce_nps(result, docs)
    report = {"nanopublications": len(nps), "errors": [], "warnings": [], "per_np": []}
    used_ids = set()
    for i, np_ in enumerate(nps):
        checks, errors, warnings = check_one_np(np_, docs, i, used_ids)
        report["errors"].extend(errors)
        report["warnings"].extend(warnings)
        report["per_np"].append({"id": np_.get("id"),
                                 "assertion": _np_assertion(np_).get("text", "")[:120],
                                 "fails": [c for c in checks if c["status"] == "fail"],
                                 "warns": [c for c in checks if c["status"] == "warn"]})
    return report


def cmd_sentences(args):
    doc = load_json(args.parse)
    count = 0
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("type") != "body":
                continue
            for si, (text, conns) in enumerate(split_sentences(b.get("text"))):
                sid = "%s-s%d" % (b.get("id"), si)
                hint = " [拆分提示: %s]" % ", ".join(conns) if conns else ""
                print("[%s] p.%s %s" % (sid, pg.get("page"), b.get("id")))
                print(text + hint)
                print()
                count += 1
                if args.limit and count >= args.limit:
                    return 0
    return 0


def cmd_scaffold(args):
    doc = load_json(args.parse)
    sk = scaffold(doc)
    if args.out:
        save_json(args.out, sk)
        print(json.dumps({"ok": True, "out": args.out,
                          "candidates": len(sk["candidate_hints"])},
                         ensure_ascii=False, indent=1))
    else:
        print(json.dumps(sk, ensure_ascii=False, indent=1))
    return 0


def cmd_finalize(args):
    result = load_json(args.result)
    docs = collect_docs(args.parses) if args.parses else []
    result, errors, warnings = finalize(result, docs)
    save_json(args.result, result)
    print(json.dumps({"ok": not errors, "errors": errors, "warnings": warnings,
                      "nanopublications": len(result.get("nanopublications") or []),
                      "status": result.get("status")}, ensure_ascii=False, indent=1))
    return 0


def cmd_check(args):
    result = load_json(args.result)
    docs = collect_docs(args.parses) if args.parses else []
    print(json.dumps(check_report(result, docs), ensure_ascii=False, indent=1))
    return 0


def cmd_export(args):
    result = load_json(args.result)
    docs = collect_docs(args.parses) if args.parses else []
    nps = coerce_nps(result, docs)
    out = Path(args.out)
    if args.format == "jsonl":
        with open(out, "w", encoding="utf-8") as f:
            for np_ in nps:
                f.write(json.dumps(np_, ensure_ascii=False) + "\n")
    else:  # json
        save_json(out, {
            "case_id": result.get("case_id"),
            "publication": result.get("publication"),
            "pubinfo": result.get("pubinfo"),
            "nanopublications": nps,
        })
    print(json.dumps({"ok": True, "format": args.format, "out": str(out),
                      "count": len(nps)}, ensure_ascii=False, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Nanopublication 断言构建器（确定性部分）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("sentences", help="句子级切分（block → sentence id + 拆分提示）")
    p.add_argument("--parse", required=True)
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(func=cmd_sentences)

    p = sub.add_parser("scaffold", help="从 parse.json 构建 nanopub 骨架模板")
    p.add_argument("--parse", required=True)
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_scaffold)

    p = sub.add_parser("finalize", help="后处理 result.json（编号/检查/去重/聚合）")
    p.add_argument("--result", required=True)
    p.add_argument("--parses", default=None)
    p.set_defaults(func=cmd_finalize)

    p = sub.add_parser("check", help="独立质量检查报告")
    p.add_argument("--result", required=True)
    p.add_argument("--parses", default=None)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("export", help="导出 JSONL/JSON")
    p.add_argument("--result", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--parses", default=None)
    p.add_argument("--format", choices=["jsonl", "json"], default="jsonl")
    p.set_defaults(func=cmd_export)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
