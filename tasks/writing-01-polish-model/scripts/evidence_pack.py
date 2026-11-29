#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
证据包构建（model-first v4）。

脚本只做三件事：
1. 把材料切成段落/句子坐标，标出数字、单位、引用、图表、限定词等受保护 token；
2. 识别章节并给出分节语域提示；
3. 生成 evidence pack（JSON + Markdown）与 answers.template.json 所需的证据。

**不生成 revised_text**：润色正文与逐条修改记录由执行模型撰写。
"""

import json
import re
from pathlib import Path

import checks
import document
import section_style

# 分节语域提示（来自 references/section-register.md 的公开论文观察）
SECTION_GUIDE = [
    {"section": "abstract",
     "function": "背景→方法→定量结果→有边界的结论",
     "hedge": "中（强动词通常与范围/条件同句）",
     "numbers": "高（定量摘要）",
     "forbidden": ["新增摘要没有的数值或结论", "升级 may/suggest",
                   "补“首次/领先”等材料外主张"]},
    {"section": "introduction",
     "function": "领域背景→已有工作与局限→本文问题/贡献",
     "hedge": "低-中",
     "numbers": "低-中",
     "forbidden": ["把他人工作的 suggest 升级为 prove", "增删文献",
                   "把“提出/研究”改成“证明”"]},
    {"section": "methods",
     "function": "数据、材料、算法、参数、评价指标；可复现",
     "hedge": "低",
     "numbers": "高（参数/版本/样本量）",
     "forbidden": ["改数字、单位、软件版本、参数", "加评价性语言",
                   "补材料未写的步骤"]},
    {"section": "results",
     "function": "报告观测、比较、统计量；解释留给 Discussion",
     "hedge": "低（例外：人类评估类结果可能谨慎）",
     "numbers": "最高",
     "forbidden": ["改数字/统计量/图表编号/比较对象", "把相关写成因果",
                   "新增或删除限定词"]},
    {"section": "discussion",
     "function": "解释结果、与文献比较、局限、启示",
     "hedge": "最高",
     "numbers": "低-中",
     "forbidden": ["升降限定强度", "删除 however/limitation/only 等边界标记",
                   "新增材料外机制解释"]},
    {"section": "conclusion",
     "function": "只收束本文证据；常给未来工作",
     "hedge": "中",
     "numbers": "低",
     "forbidden": ["扩大范围", "绝对化", "把 should 改成 will"]},
]

PROTECTED_CLASS_LABELS = {
    "number": "数字与量值",
    "unit": "单位",
    "citation": "引用编号/作者-年份",
    "fig_ref": "图表/公式指向",
    "formula": "公式/行内数学",
    "hedge": "限定/模糊表达",
    "causal": "因果与相关连接",
    "negation": "否定",
    "conditional": "条件",
    "quantifier": "量词与范围",
}

# 常见的英美拼写漂移（只提示，不自动替换）
SPELLING_PAIRS = [
    ("tumour", "tumor"), ("colour", "color"), ("behaviour", "behavior"),
    ("analyse", "analyze"), ("modelling", "modeling"), ("labelled", "labeled"),
    ("fibre", "fiber"), ("centre", "center"), ("organisation", "organization"),
    ("characterise", "characterize"), ("normalisation", "normalization"),
]

CHECKLIST = [
    "revised_text 是完整润色文本，不是建议或摘要；每个文件以 `## 文件名` 分节",
    "每处实际修改都有 changes 记录：position / original / revised / type / reason / severity",
    "original 从原文对应位置逐字复制，能在 evidence pack 或 query.py 输出中回查",
    "数字、单位、引用编号、图表/公式指向原样保留（格式微调需记录）",
    "限定强度不跨层：may/might/could 不升级为 show/demonstrate/prove，也不反向降级",
    "因果/相关、否定范围、条件句、量词不做语义改变",
    "表格、公式、参考文献块原样保留",
    "术语按 terminology_table 统一；首次出现写全称（缩写）",
    "未新增材料外的数据、文献、结论；不确定项写入 confirm_items",
    "没有整段重写；段落数与原文一致（逐句最小编辑）",
]


def _safe_name(fname):
    s = re.sub(r"[^A-Za-z0-9._\-一-鿿]+", "_", str(fname))
    return s[:120] or "material"


def _token_counts(text):
    """按受保护类别统计 token 与出现次数（保留顺序）。"""
    out = {}
    for cls, pat in checks.PROTECTED_PATTERNS.items():
        try:
            rx = re.compile(pat)
        except Exception:
            continue
        for m in rx.finditer(text or ""):
            tok = (m.group(0) or "").strip()
            if not tok:
                continue
            key = checks.norm(tok)
            if not key:
                continue
            item = out.setdefault(key, {"class": cls, "token": tok, "count": 0})
            item["count"] += 1
    return list(out.values())


def _flags(text):
    """客观排版/形态提示（不是改法；是否修改由模型判断）。"""
    flags = []
    t = text or ""
    if re.search(r"\s+[,.;:!?]", t):
        flags.append("space_before_punct")
    if re.search(r",[^\s\d]", t):
        flags.append("missing_space_after_comma")
    if re.search(r"\S  +\S", t):
        flags.append("double_space")
    if re.search(r"(?i)\b(?:fig|table|eq)\.?\d", t):
        flags.append("fig_ref_format")
    if re.search(r"\b(\w+)\s+\1\b", t, re.I):
        flags.append("doubled_word")
    if t.count("(") != t.count(")"):
        flags.append("unbalanced_parenthesis")
    if re.search(r"\b\w+'(?:t|s|re|ve|ll|d|m)\b", t, re.I):
        flags.append("contraction")
    return flags


def _abbr_letters(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _initials_match(abbr, expansion):
    """缩写字母是否为扩展名各词首字母的子序列（忽略大小写/标点）。"""
    letters = _abbr_letters(abbr)
    if not letters:
        return False
    words = re.findall(r"[A-Za-z0-9]+", expansion or "")
    if not words:
        return False
    initials = "".join(w[0].lower() for w in words)
    it = iter(initials)
    return all(ch in it for ch in letters)


def _best_expansion(full, abbr):
    """从捕获的长短语中取最短的、首字母与缩写匹配的后缀。"""
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]*", full or "")
    # 从最短后缀开始找，避免把 “RLHF and ... (IRL)” 整段当成 IRL 的全称
    for start in range(len(words) - 1, -1, -1):
        candidate = " ".join(words[start:])
        if _initials_match(abbr, candidate):
            return candidate
    return ""


def _defined_terms(text):
    """检测“全称 (缩写)”显式定义；只保留首字母能对上的扩展名。"""
    out = []
    rx = re.compile(r"([A-Z][A-Za-z0-9][A-Za-z0-9\- ]{1,60}?)\s*"
                    r"\(([A-Z][A-Z0-9\-]{1,12})\)")
    for m in rx.finditer(text or ""):
        full = m.group(1).strip()
        abbr = m.group(2).strip()
        if not full or not abbr:
            continue
        if len(full.split()) > 10:
            continue
        best = _best_expansion(full, abbr)
        if not best:
            continue
        if (best, abbr) not in out:
            out.append((best, abbr))
    return out


def _orthographic_variants(surface):
    """同一英文术语的连字符/空格写法变体。"""
    s = str(surface or "").strip()
    if not s:
        return []
    out = []
    for v in (s.replace("-", " "), s.replace("-", ""),
              re.sub(r"\s+", " ", s)):
        v = re.sub(r"\s+", " ", v).strip()
        if v and v.lower() != s.lower() and v not in out:
            out.append(v)
    return out


def _surface_rx(surface):
    s = str(surface or "").strip()
    if not s:
        return None
    if re.search(r"[一-鿿]", s):
        return re.compile(re.escape(s))
    # 拉丁写法：两侧不能紧贴字母/数字；若后接中文（如 PD-1抑制剂），
    # 裸缩写不算该英文术语的出现。
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(s)
                      + r"(?![A-Za-z0-9一-鿿])")


def _find_occurrences(docs, surfaces):
    out = []
    for d in docs:
        fname = Path(d["source"]["path"]).name
        for p in d.get("paragraphs") or []:
            for s in p.get("sentences") or []:
                text = s.get("text") or ""
                for surface in surfaces:
                    rx = _surface_rx(surface)
                    if rx and rx.search(text):
                        out.append({"file": fname, "paragraph": p.get("index"),
                                    "sentence": s.get("index"),
                                    "quote": surface})
    return out


def _hint_parts(h):
    term = str(h.get("term") or h.get("name") or "").strip()
    standard = str(h.get("standard_form") or h.get("standard")
                   or term).strip()
    full = str(h.get("full") or h.get("expansion") or "").strip()
    abbr = str(h.get("abbr") or h.get("abbreviation") or "").strip()
    m = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", standard)
    if m:
        full = full or m.group(1).strip()
        abbr = abbr or m.group(2).strip()
    if not abbr:
        # term 里带括号时取括号内缩写
        m2 = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", term)
        if m2:
            abbr = m2.group(2).strip()
            term = term
    return term, standard, full, abbr


def build_terminology_candidates(case, docs):
    """确定性术语候选表：case 约束 + 显式定义 + 拼写漂移。

    只记录可观察的写法与出现位置；标准形式由 case 约束给出，
    没有约束时使用原文更常见的写法。语义判断（是否该统一）由模型确认。
    """
    entries, notes = [], []
    hints = []
    for key in ("terminology", "term_table", "glossary", "terms", "术语表",
                "terminology_hints", "term_list"):
        val = case.get(key) if isinstance(case, dict) else None
        if isinstance(val, (list, dict)):
            hints = val
            break
    if isinstance(hints, dict):
        hints = [{"term": k,
                  "standard_form": v if isinstance(v, str) else k}
                 for k, v in hints.items()]
    hints = [h if isinstance(h, dict)
             else {"term": str(h), "standard_form": str(h)}
             for h in hints]
    seen_abbr = set()
    for h in hints:
        if not isinstance(h, dict):
            continue
        term, standard, full, abbr = _hint_parts(h)
        if not (term or standard):
            continue
        surfaces = [x for x in (term, standard, full, abbr) if x]
        for extra_key in ("variants", "avoid", "nonstandard",
                          "nonstandard_forms"):
            extra = h.get(extra_key)
            if isinstance(extra, list):
                surfaces.extend([str(x).strip() for x in extra if str(x).strip()])
        surfaces = list(dict.fromkeys(surfaces))
        variants = []
        for s in surfaces:
            for v in _orthographic_variants(s):
                if v not in surfaces:
                    variants.append(v)
        all_surfaces = list(dict.fromkeys(surfaces + variants))
        occ = _find_occurrences(docs, all_surfaces)
        first = occ[0] if occ else None
        if abbr:
            seen_abbr.add(abbr.lower())
        item = {
            "term": term or standard,
            "standard_form": standard,
            "variants": [],
            "first_occurrence": first,
            "occurrences": len(occ),
            "source": "case_constraint",
        }
        if not occ:
            item["note"] = ("材料中未发现该术语的英文写法；术语表保留约束，"
                            "不做替换。")
            notes.append("术语 %s 未在材料中出现（保留约束，不替换）"
                         % (term or standard))
        # 变体：与标准写法/术语本身/全称/缩写不同、且在原文出现过的写法。
        # 术语本身与缩写是允许单独使用的短形式；全称是标准形式的一部分，
        # 不应被当成“旧写法残留”。中文译名也不参与英文术语的变体检查。
        canonical = {re.sub(r"\s+", " ", x).strip().lower()
                     for x in (term, standard, full, abbr) if x}
        std_key = re.sub(r"\s+", " ", standard).strip().lower()
        for s in all_surfaces:
            key = re.sub(r"\s+", " ", s).strip().lower()
            if key == std_key or key in canonical:
                continue
            if re.search(r"[一-鿿]", s) and \
                    not re.search(r"[一-鿿]", standard):
                continue
            if _find_occurrences(docs, [s]):
                item["variants"].append(s)
        entries.append(item)

    # 显式定义“全称 (缩写)”
    seen_terms = {e["standard_form"].lower() for e in entries}
    for d in docs:
        for p in d.get("paragraphs") or []:
            if p.get("kind") not in ("body", "heading", "caption"):
                continue
            for full, abbr in _defined_terms(p.get("text") or ""):
                if abbr.lower() in seen_abbr:
                    continue
                standard = "%s (%s)" % (full, abbr)
                if standard.lower() in seen_terms:
                    continue
                seen_terms.add(standard.lower())
                seen_abbr.add(abbr.lower())
                surfaces = [standard, full, abbr]
                occ = _find_occurrences(docs, surfaces)
                first = occ[0] if occ else None
                item = {
                    "term": abbr,
                    "standard_form": standard,
                    # 已按“全称 (缩写)”定义的术语，缩写与全称都是合法形式；
                    # 不把缩写本身当旧变体，避免把规范用法误判为残留。
                    "variants": [],
                    "first_occurrence": first,
                    "occurrences": len(occ),
                    "source": "detected_definition",
                }
                entries.append(item)

    # 拼写漂移（tumour/tumor 等）
    for a, b in SPELLING_PAIRS:
        oa = _find_occurrences(docs, [a])
        ob = _find_occurrences(docs, [b])
        if not oa or not ob:
            continue
        standard = a if len(oa) >= len(ob) else b
        variant = b if standard == a else a
        entries.append({
            "term": standard,
            "standard_form": standard,
            "variants": [variant],
            "first_occurrence": (_find_occurrences(docs, [standard]) or [None])[0],
            "occurrences": len(oa) + len(ob),
            "source": "detected_spelling_drift",
            "note": "原文同时出现 %s / %s；统一为哪种写法需按目标期刊/学科惯例，"
                    "本项只提示。" % (a, b),
        })
    return entries, notes


def _doc_payload(d, para_section, doc_index):
    fname = Path(d["source"]["path"]).name
    paragraphs = []
    for p in d.get("paragraphs") or []:
        idx = p.get("index")
        section = para_section.get((doc_index, idx), "unspecified")
        sentences = []
        for s in p.get("sentences") or []:
            text = s.get("text") or ""
            sentences.append({
                "index": s.get("index"),
                "text": text,
                "protected": _token_counts(text),
                "flags": _flags(text),
            })
        paragraphs.append({
            "index": idx,
            "kind": p.get("kind"),
            "page": p.get("page"),
            "block_id": p.get("block_id"),
            "section": section,
            "text": p.get("text") or "",
            "protected": _token_counts(p.get("text") or ""),
            "sentences": sentences,
        })
    return {
        "file": fname,
        "path": d.get("source", {}).get("path"),
        "kind": d.get("source", {}).get("kind"),
        "sha256": d.get("source", {}).get("sha256"),
        "stats": d.get("stats") or {},
        "pdf_info": d.get("pdf_info"),
        "paragraphs": paragraphs,
    }


def _style_digest():
    return {
        "calibration": ("分节提示来自 5 篇公开 arXiv 论文（1706.03762、2005.11401、"
                        "2201.11903、2212.13138、2306.05685）的 Abstract/Intro/"
                        "Methods/Results/Discussion 阅读；样本小，只用于校准，"
                        "不是期刊规范。"),
        "register_note": ("case.json 的 genre/audience 优先；未指定时按期刊论文、"
                          "中性学术语气处理。基金申请书可更强调意义与计划；"
                          "审稿回复要逐条回应、语气克制；学位论文可更详细。"
                          "无论体裁，数字/单位/引用/图表/限定强度守恒规则不变。"),
        "sections": SECTION_GUIDE,
        "hedge_tiers": {
            "weak": ["may", "might", "could", "possibly", "perhaps",
                     "potentially", "可能", "或许", "也许", "大概"],
            "moderate": ["suggest(s)", "indicate(s)", "appear(s)", "seem(s)",
                         "imply/implies", "likely", "probably", "tend(s)",
                         "提示", "表明", "暗示", "似乎", "倾向于", "很可能"],
            "strong": ["show(s/n)", "demonstrate(s)", "prove(s/n)",
                       "establish(es)", "confirm(s)", "证明", "证实",
                       "确证", "显示", "表明"],
            "rule": "只允许同层词形变化；跨层升降级一律禁止，即使写了记录。"
                    "中文“表明”同时计入中/强两层，替换前须确认两层计数不变。",
        },
        "protected_classes": PROTECTED_CLASS_LABELS,
        "change_types": sorted(checks.CHANGE_TYPES),
        "prohibitions": [
            "改数字、数值精度、单位、引用编号、图表/公式指向",
            "限定强度跨层（may→prove / prove→may）",
            "相关改因果（associated with→caused by）",
            "删除否定、条件、量词、局限",
            "新增材料外数据、文献、结论",
            "整段重写或压缩原段",
        ],
        "checklist": CHECKLIST,
    }


def build_evidence_pack(case, case_path, docs, contract_spec, contract_path,
                        task_text, constraints):
    section_map = section_style.build_section_map(docs)
    para_section = section_style.paragraph_section_map(docs)
    documents = [_doc_payload(d, para_section, i) for i, d in enumerate(docs)]
    terms, term_notes = build_terminology_candidates(case, docs)
    inventory = {}
    for d in docs:
        for p in d.get("paragraphs") or []:
            for t in _token_counts(p.get("text") or ""):
                cls = t["class"]
                bucket = inventory.setdefault(cls, {})
                bucket[t["token"]] = bucket.get(t["token"], 0) + t["count"]
    inventory_list = {cls: [{"token": k, "count": v}
                            for k, v in sorted(items.items())]
                      for cls, items in inventory.items()}
    return {
        "schema": "polish-evidence-pack/1.0",
        "design": "model-first",
        "case_id": contract_case_id(case, case_path),
        "case_file": str(case_path) if case_path else None,
        "contract_path": contract_path,
        "task_excerpt": (task_text or "")[:3000],
        "constraints": constraints,
        "documents": documents,
        "section_stats": section_map,
        "terminology_candidates": terms,
        "terminology_notes": term_notes,
        "protected_inventory": inventory_list,
        "style_rules": _style_digest(),
        "checklist": CHECKLIST,
        "answer_schema": {
            "revised_text": "完整文本；多文件用 `## 文件名` 分节",
            "revised_sections": "{文件名: 该文件完整正文}（可选）",
            "revised_paragraphs": "[{file, paragraph, text}]（可选，长文分批）",
            "changes": [{"id": "c1", "position": {"file": "...", "paragraph": 1,
                                                  "sentence": 1},
                         "original": "原文逐字片段", "revised": "改后片段",
                         "type": "agreement", "reason": "具体理由",
                         "severity": "error|style|suggestion"}],
            "terminology_table": "term/standard_form/variants/first_occurrence/"
                                 "occurrences/source",
            "confirm_items": "需要作者确认的条目；不要编造",
        },
        "notes": [
            "本证据包只提供原文坐标、受保护 token、分节提示与规则；"
            "不提供任何润色后的句子。",
            "flags 是客观排版/形态提示，不是改法；是否修改由模型判断。",
            "术语候选来自 case 约束、显式定义与拼写漂移；标准形式需结合"
            " case.json 与目标期刊确认。",
        ],
    }


def contract_case_id(case, case_path):
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "task_id", "taskId"):
            if case.get(k):
                return str(case[k])
    return Path(case_path).stem if case_path else "unknown-case"


def write_evidence_pack(work_dir, pack):
    """写 evidence_pack.json、evidence_pack.md 与逐文件证据。"""
    work_dir = Path(work_dir)
    evidence_dir = work_dir / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    with open(work_dir / "evidence_pack.json", "w", encoding="utf-8") as f:
        json.dump(pack, f, ensure_ascii=False, indent=1)

    lines = ["# 证据包（model-first v4）", ""]
    lines.append("> 本文件只提供原文、坐标、受保护 token、分节提示与规则。"
                 "润色正文与逐条修改记录必须由执行模型写入 answers.json。")
    lines.append("")
    lines.append("## 1. 案例")
    lines.append("- case_id：`%s`" % pack.get("case_id"))
    lines.append("- 材料数：%d" % len(pack.get("documents") or []))
    for d in pack.get("documents") or []:
        st = d.get("stats") or {}
        lines.append("  - `%s`（%s）：%s 段 / %s 句 / %s 词 / 语言=%s"
                     % (d.get("file"), d.get("kind"), st.get("paragraphs"),
                        st.get("sentences"), st.get("words"),
                        st.get("language")))
    constraints = pack.get("constraints") or {}
    if constraints:
        lines.append("- 输入约束：`%s`" % json.dumps(constraints,
                                                   ensure_ascii=False)[:500])
    lines.append("")
    lines.append("## 2. 分节统计（原文）")
    lines.append("")
    lines.append("| 文件 | 章节 | 段落 | 词数 | weak | moderate | strong | 数字/千词 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for s in pack.get("section_stats") or []:
        h = s.get("hedge_density_per_1k") or {}
        lines.append("| %s | %s | %s-%s | %s | %.1f | %.1f | %.1f | %.1f |"
                     % (s.get("file"), s.get("section"),
                        s.get("paragraph_start"), s.get("paragraph_end"),
                        s.get("words"), h.get("weak", 0), h.get("moderate", 0),
                        h.get("strong", 0), s.get("numbers_per_1k", 0)))
    lines.append("")
    lines.append("## 3. 受保护 token 清单（原文）")
    for cls, items in (pack.get("protected_inventory") or {}).items():
        label = PROTECTED_CLASS_LABELS.get(cls, cls)
        tokens = "、".join("`%s`×%s" % (x["token"], x["count"])
                          for x in items[:30])
        lines.append("- **%s**（%s）：%s" % (label, cls, tokens or "无"))
    lines.append("")
    lines.append("## 4. 术语候选")
    terms = pack.get("terminology_candidates") or []
    if not terms:
        lines.append("材料/case.json 未提供术语约束，也没有检测到显式定义或拼写漂移。")
    for t in terms:
        lines.append("- **%s** → `%s`；变体 %s；出现 %s 次；来源 %s"
                     % (t.get("term"), t.get("standard_form"),
                        t.get("variants") or [], t.get("occurrences"),
                        t.get("source")))
        fo = t.get("first_occurrence")
        if fo:
            lines.append("  - 首次：%s par%s s%s `%s`"
                         % (fo.get("file"), fo.get("paragraph"),
                            fo.get("sentence"), fo.get("quote")))
    for n in pack.get("terminology_notes") or []:
        lines.append("- 注：%s" % n)
    lines.append("")
    lines.append("## 5. 写作规则摘要")
    rules = pack.get("style_rules") or {}
    lines.append("- %s" % rules.get("calibration"))
    if rules.get("register_note"):
        lines.append("- %s" % rules["register_note"])
    for s in rules.get("sections") or []:
        lines.append("- **%s**：%s；限定词=%s；数字=%s；禁区=%s"
                     % (s["section"], s["function"], s["hedge"], s["numbers"],
                        "；".join(s["forbidden"])))
    lines.append("- 限定层级：%s" % json.dumps(
        rules.get("hedge_tiers") or {}, ensure_ascii=False))
    lines.append("- 修改类型词汇：%s" % "、".join(
        rules.get("change_types") or []))
    lines.append("")
    lines.append("## 6. 自查清单")
    for item in pack.get("checklist") or []:
        lines.append("- [ ] %s" % item)
    lines.append("")
    lines.append("## 7. 逐文件证据")
    lines.append("逐句原文、位置、受保护 token 与提示见：")
    for d in pack.get("documents") or []:
        safe = _safe_name(d.get("file"))
        lines.append("- `evidence/%s.md`（全文逐句）；"
                     "`evidence/%s.index.md`（段落索引，先看这个）"
                     % (safe, safe))
    lines.append("")
    lines.append("长材料先读 `.index.md`，再用 `query.py` 按段落读取，"
                 "避免一次性塞满上下文：")
    lines.append("```bash")
    lines.append("python3 scripts/query.py --doc /app/work/docs/<name>.doc.json --list")
    lines.append("python3 scripts/query.py --doc /app/work/docs/<name>.doc.json --para 2")
    lines.append("```")
    with open(work_dir / "evidence_pack.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    for d in pack.get("documents") or []:
        safe = _safe_name(d.get("file"))
        index = ["# 段落索引：%s" % d.get("file"), ""]
        index.append("> 先看索引定位段落，再用 query.py 或全文证据读取；"
                     "不要一次性读完长文。")
        index.append("")
        for p in d.get("paragraphs") or []:
            first = (p.get("text") or "").replace("\n", " ")
            if len(first) > 100:
                first = first[:100] + "…"
            prot = p.get("protected") or []
            cls_count = {}
            for t in prot:
                cls_count[t["class"]] = cls_count.get(t["class"], 0) + 1
            prot_s = "、".join("%s×%d" % (k, v)
                              for k, v in sorted(cls_count.items())) or "—"
            index.append("- par%s [%s] §%s：%s（受保护：%s）"
                         % (p.get("index"), p.get("kind"), p.get("section"),
                            first, prot_s))
        with open(evidence_dir / (safe + ".index.md"), "w",
                  encoding="utf-8") as f:
            f.write("\n".join(index) + "\n")

        out = ["# 证据：%s" % d.get("file"), ""]
        out.append("- 类型：%s；语言：%s；段/句/词：%s/%s/%s"
                   % (d.get("kind"), (d.get("stats") or {}).get("language"),
                      (d.get("stats") or {}).get("paragraphs"),
                      (d.get("stats") or {}).get("sentences"),
                      (d.get("stats") or {}).get("words")))
        out.append("")
        for p in d.get("paragraphs") or []:
            loc = "par%s [%s] §%s" % (p.get("index"), p.get("kind"),
                                      p.get("section"))
            out.append("## %s" % loc)
            if p.get("block_id"):
                out.append("（page %s, block %s）"
                           % (p.get("page"), p.get("block_id")))
            out.append("")
            out.append(p.get("text") or "")
            out.append("")
            if p.get("sentences"):
                for s in p.get("sentences") or []:
                    prot = "；".join("%s `%s`×%s" % (x["class"], x["token"],
                                                    x["count"])
                                    for x in (s.get("protected") or []))
                    flags = "、".join(s.get("flags") or [])
                    out.append("- s%s：%s" % (s.get("index"), s.get("text")))
                    if prot:
                        out.append("  - 受保护：%s" % prot)
                    if flags:
                        out.append("  - 提示：%s" % flags)
                out.append("")
        with open(evidence_dir / (safe + ".md"), "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
    return {"pack_json": str(work_dir / "evidence_pack.json"),
            "pack_md": str(work_dir / "evidence_pack.md"),
            "evidence_dir": str(evidence_dir)}
