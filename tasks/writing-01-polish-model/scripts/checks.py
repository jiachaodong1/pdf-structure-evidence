#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
语义守恒与术语一致性检查（确定性，model-first v4 审校用）。

用途：执行模型完成润色后，把「未在修改记录中说明的语义变化」找出来——
数字、单位、引用编号、图表指向、限定词、因果/相关、否定、条件、量词
在原文与改文之间必须守恒；凡是发生变化且没有对应修改记录的一律报告，
由模型补记录或撤销改动。

用法：
  python3 checks.py conservation --work /app/work --answers /app/work/answers.json
  python3 checks.py terminology  --work /app/work --answers /app/work/answers.json
  python3 checks.py all          --work /app/work --answers /app/output/result.json

检查项（9 项）：
  - conservation：受保护 token 在原文/改文间消失或新增且未记录
  - terminology：术语 standard_form 未出现 / 旧变体残留
  - strength：三层限定强度计数变化，或某条 changes 自身跨层
  - audit：preservation_audit 与当前文本不一致
  - diffstat：difflib 相似度 < 0.7（疑似整段重写）
  - structure：段落数变化 / 表格公式参考文献块未逐字保留
  - position：changes.original 与对应段落/句子不一致
  - record：记录字段缺失、类型不在词汇表、有改动但 changes 为空
  - evidence：evidence.quote 无法在原文回查
"""

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import document  # noqa: E402
import section_style  # noqa: E402

# ------------------------------------------------------------------ 受保护 token

UNITS = (r"(?:%|‰|°C|°F|K\b|ms\b|s\b|min\b|h\b|hr\b|day|days|week|wk|month|mo\b|"
         r"year|yr|g\b|kg\b|mg\b|μg|ug\b|ng\b|mol\b|mmol\b|μmol|umol\b|nmol\b|"
         r"M\b|mM\b|μM|uM\b|nM\b|L\b|mL\b|μL|uL\b|nL\b|m\b|cm\b|mm\b|μm|um\b|nm\b|"
         r"bp\b|kb\b|Mb\b|GB\b|Hz\b|kHz\b|MHz\b|rpm\b|g\b|×|fold|times|IU\b|"
         r"U/mL|pg/mL|ng/mL|mg/kg|μm\b|px\b|dpi\b)")

NUMBER = r"(?<![A-Za-z0-9])(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?:\s*(?:±|~|±~)\s*\d[\d,]*\.?\d*)?%?"

# 单位只在“数字后”提取，避免把普通英文单词（m/s/h 等）当单位。
# %/‰ 已包含在 NUMBER 中，不重复计数。
UNIT = (r"(?<=\d)[\s\-]*(?:hours?|days?|weeks?|months?|years?|minutes?|"
        r"seconds?|ms|min|hr|h|yr|wk|mg|kg|μg|ug|ng|pg|mL|μL|uL|nL|"
        r"mM|μM|uM|nM|mol|mmol|μmol|umol|nmol|cm|mm|μm|um|nm|km|m|"
        r"bp|kb|Mb|GB|MB|Hz|kHz|MHz|rpm|fold|times|"
        r"天|小时|分钟|秒|毫秒|毫克|克|千克|公斤|毫升|升|微米|纳米|毫米|厘米|米|倍)"
        r"(?=[\s,.;:!?/，。；：！？、）)]|$)")

CITE_BRACKET = r"\[\s*\d+(?:\s*[-,–]\s*\d+)*(?:\s*,\s*\d+(?:\s*[-,–]\s*\d+)*)*\s*\]"
CITE_AUTHYEAR = r"\(\s*(?:[A-Z][A-Za-z\-']+\s*(?:et\s+al\.?|and|&|、|,)\s*)*[A-Z][A-Za-z\-']*\s*,?\s*(?:19|20)\d{2}[a-z]?(?:\s*;\s*[^()]*\d{4}[a-z]?)*\s*\)"
# 中文引用：作者-年份全角括号、全角方括号编号
CITE_ZH = (r"（[^（）\n]{1,60}?(?:19|20)\d{2}[a-z]?）"
           r"|［\s*\d+(?:\s*[-,–]\s*\d+)*\s*］")
# LaTeX 引用/标签：\cite{...}、\citep{...}、\ref{...}、\label{...}
LATEX_CITE = (r"\\cite[a-zA-Z]*\*?(?:\[[^\]\n]*\])*\{[^{}\n]{1,200}\}"
              r"|\\bibitem\{[^{}\n]{1,200}\}")
LATEX_REF = (r"\\(?:ref|autoref|eqref|pageref|label|cref|Cref)"
             r"\{[^{}\n]{1,200}\}")
# 行内数学：$...$、\(...\)、\[...\]；润色不得改公式内容
MATH_INLINE = r"\$[^$\n]{1,120}\$|\\\([^)\n]{1,120}\\\)|\\\[[^\]]{1,200}\\\]"
FIGREF = (r"(?i)\b(?:fig(?:ure)?s?|table|scheme|chart|eq(?:uation)?s?|"
          r"section|supplementary\s+(?:fig(?:ure)?s?|table)s?)\s*\.?\s*\(?\d+(?:\.\d+)*[a-z]?")
FIGREF_ZH = r"(?:图|表|公式|式|节)\s*\d+(?:\.\d+)*[a-zA-Z]?"

HEDGES_EN = ("may", "might", "could", "can", "would", "should", "suggest",
             "suggests", "suggested", "indicate", "indicates", "indicated",
             "appear", "appears", "seem", "seems", "tend", "tends", "likely",
             "unlikely", "possibly", "potentially", "probably", "presumably",
             "apparently", "approximately", "about", "around", "nearly",
             "roughly", "almost", "partial", "partially", "in part",
             "to some extent", "at least", "up to", "often", "sometimes",
             "frequently", "typically", "generally",
             # 强确定性动词（与弱/中限定词同属“强度守恒”范围）
             "show", "shows", "showed", "shown", "demonstrate", "demonstrates",
             "demonstrated", "confirm", "confirms", "confirmed", "prove",
             "proves", "proved", "proven", "establish", "establishes",
             "established", "verify", "verified", "validated", "validate")
HEDGES_ZH = ("可能", "或许", "似乎", "大概", "约", "接近", "部分", "一定程度上",
             "某些", "一些", "通常", "往往", "倾向于", "提示", "表明", "暗示",
             "初步", "显示", "证明", "证实", "确证", "确认", "验证")

CAUSAL_EN = ("because", "since", "due to", "owing to", "caused by", "results in",
             "resulting in", "leads to", "leading to", "thereby", "consequently",
             "therefore", "thus", "hence", "associated with", "correlated with",
             "linked to", "related to", "attributed to", "accounted for by",
             "driven by", "mediated by")
CAUSAL_ZH = ("由于", "因为", "导致", "引起", "从而", "因此", "所以", "相关",
             "关联", "归因于", "与……有关")

NEG_EN = ("not", "no", "never", "neither", "nor", "cannot", "can not", "does not",
          "do not", "did not", "without", "unlikely", "absent", "fails to",
          "failed to", "none", "lack of", "lacks")
NEG_ZH = ("不", "未", "无", "非", "没有", "缺乏", "无法", "尚未")

COND_EN = ("if", "unless", "when", "whenever", "provided that", "given that",
           "only if", "in the absence of", "whether")
COND_ZH = ("若", "如果", "一旦", "当", "倘若", "除非")

QUANT_EN = ("all", "every", "each", "most", "many", "few", "several", "some",
            "none", "majority", "minority", "a subset of", "part of", "one of",
            "both", "either")
QUANT_ZH = ("所有", "全部", "每个", "大多数", "多数", "少数", "一些", "部分",
            "若干", "之一", "两者", "其中")

PROTECTED_PATTERNS = {
    "number": NUMBER,
    "unit": UNIT,
    "citation": "%s|%s|%s|%s" % (CITE_BRACKET, CITE_AUTHYEAR, CITE_ZH,
                                 LATEX_CITE),
    "fig_ref": "%s|%s|%s" % (FIGREF, FIGREF_ZH, LATEX_REF),
    "formula": MATH_INLINE,
    "hedge": r"\b(?:%s)\b|(?:%s)" % ("|".join(sorted(HEDGES_EN, key=len, reverse=True)),
                                     "|".join(sorted(HEDGES_ZH, key=len, reverse=True))),
    "causal": r"\b(?:%s)\b|(?:%s)" % ("|".join(sorted(CAUSAL_EN, key=len, reverse=True)),
                                     "|".join(sorted(CAUSAL_ZH, key=len, reverse=True))),
    "negation": r"\b(?:%s)\b|(?:%s)" % ("|".join(sorted(NEG_EN, key=len, reverse=True)),
                                       "|".join(sorted(NEG_ZH, key=len, reverse=True))),
    "conditional": r"\b(?:%s)\b|(?:%s)" % ("|".join(sorted(COND_EN, key=len, reverse=True)),
                                          "|".join(sorted(COND_ZH, key=len, reverse=True))),
    "quantifier": r"\b(?:%s)\b|(?:%s)" % ("|".join(sorted(QUANT_EN, key=len, reverse=True)),
                                         "|".join(sorted(QUANT_ZH, key=len, reverse=True))),
}

CHANGE_TYPES = {
    "grammar", "agreement", "tense", "voice", "article", "preposition",
    "singular_plural", "punctuation", "hyphenation", "capitalization",
    "spelling", "collocation", "word_choice", "redundancy", "wordiness",
    "tone", "register", "terminology", "abbreviation", "sentence_split",
    "sentence_merge", "word_order", "chinglish", "noun_phrase", "logic_link",
    "parallelism", "dangling_modifier", "format", "typography", "other",
}


def norm(t):
    return re.sub(r"[\s\"'“”‘’`\-—_–]+", "", str(t or "")).lower()


def extract_protected(text):
    """从文本中抽取受保护 token（去重，保持首次出现顺序）。"""
    found = {}
    for cls, pat in PROTECTED_PATTERNS.items():
        for m in re.finditer(pat, text):
            tok = m.group(0).strip()
            if not tok:
                continue
            key = norm(tok)
            if key and key not in found:
                found[key] = {"class": cls, "token": tok, "count": 0}
    return found


def _change_covers(changes, tok_key, original_text, revised_text):
    """该 token 的变化是否已被某条修改记录覆盖（original 含且 revised 不含，或反之）。"""
    in_orig = norm(tok_key) in norm(original_text)
    in_rev = norm(tok_key) in norm(revised_text)
    if in_orig == in_rev:
        return False  # 两侧一致，不需要覆盖
    for c in changes or []:
        o, r = norm(c.get("original")), norm(c.get("revised"))
        if not o or not r:
            continue
        if (tok_key in o) != (tok_key in r):
            return True
    return False


def conservation_report(docs, answers, changes):
    original_text = document.full_text(docs)
    revised_text = _revised_full(answers)
    if not revised_text:
        return {"ok": False, "error": "answers.json 中没有 revised_text"}
    orig_toks = extract_protected(original_text)
    rev_toks = extract_protected(revised_text)
    missing, added = [], []

    def _morph(key, cls):
        """key 是否是另一个 token 的词形变体（如 indicate⊂indicates）。

        仅对词形类别生效；数字/单位/引用/图表/公式不做“词形”豁免。
        仅当两个 token 长度都 ≥3 且长度差 ≤2 时视为词形变化，
        避免把图/表编号里的裸数字当成变体。"""
        if cls in ("number", "unit", "citation", "fig_ref", "formula"):
            return False
        for other in rev_toks if key in orig_toks else orig_toks:
            if (key != other and len(other) >= 3
                    and abs(len(key) - len(other)) <= 2
                    and (key in other or other in key)):
                return True
        return False

    for key, info in orig_toks.items():
        if key not in rev_toks:
            if _change_covers(changes, key, original_text, revised_text):
                continue
            if _morph(key, info["class"]):
                continue  # 词形变化（时态/数），不算删除
            missing.append({"class": info["class"], "token": info["token"]})
    for key, info in rev_toks.items():
        if key not in orig_toks:
            if _change_covers(changes, key, original_text, revised_text):
                continue
            if _morph(key, info["class"]):
                continue
            added.append({"class": info["class"], "token": info["token"]})
    report = {
        "check": "conservation",
        "ok": not (missing or added),
        "missing_from_revised": missing[:40],
        "added_in_revised": added[:40],
        "notes": [
            "missing_from_revised：原文受保护 token 在改文中消失且无修改记录（可能被误删/削弱）",
            "added_in_revised：改文中新增受保护 token 且无修改记录（可能被加强/新增事实）",
            "有记录的变化不会报出；请为每条新增/消失的受保护 token 补一条 changes 记录",
        ],
    }
    if missing:
        report["notes"].append("警告：请检查以下 token 是否被有意删除，并补修改记录")
    return report


def _strict_text(t):
    """术语标准形式比对：折叠空白、忽略大小写，但保留连字符/括号等写法。"""
    return re.sub(r"\s+", " ", str(t or "")).strip().lower()


def _strict_raw(t):
    """保留大小写的写法级文本（用于变体残留检测，避免 norm 吞掉空格/连字符）。"""
    return re.sub(r"\s+", " ", str(t or "")).strip()


def terminology_report(docs, answers, changes):
    terms = answers.get("terminology_table") or []
    if not terms:
        return {"check": "terminology", "ok": True,
                "notes": ["answers.json 未提供 terminology_table，跳过术语一致性检查"]}
    original_text = document.full_text(docs)
    revised_text = _revised_full(answers)
    problems = []
    for t in terms:
        if not isinstance(t, dict):
            continue
        standard = (t.get("standard_form") or t.get("standard") or t.get("term"))
        variants = t.get("variants") or []
        if not standard:
            continue
        # 标准形式要求“写法级”一致：scRNA-seq 与 scRNA seq 不能互相替代。
        # 不能用 norm（会去掉空格/连字符），否则会把变体误判为标准形式。
        std_strict = _strict_text(standard)
        in_rev = bool(std_strict) and std_strict in _strict_text(revised_text)
        # 先按“写法级”去掉所有标准形式出现，再检查变体残留。
        # 不能用 norm：它会把 scRNA-seq 与 scRNA seq 视为同一写法。
        masked = _strict_raw(revised_text)
        if _strict_raw(standard):
            masked = re.sub(re.escape(_strict_raw(standard)), " ", masked,
                            flags=re.I)
        # 变体只排除与标准形式完全相同的项；即使变体是标准的子串
        # （如缩写包含在全称中），也要在“标准形式之外”的文本里查残留。
        variants = [v for v in variants
                    if v and _strict_text(v) != std_strict]
        residue = []
        for v in variants:
            v_raw = _strict_raw(v)
            if not v_raw:
                continue
            rx = re.compile(r"(?<![A-Za-z0-9])" + re.escape(v_raw)
                            + r"(?![A-Za-z0-9])")
            if rx.search(masked):
                residue.append(v)
        # 只有当该术语（或其变体）在原文中出现过时，才要求 standard_form 在改文中出现
        appeared_in_orig = any(norm(v) in norm(original_text)
                               for v in variants + [standard, t.get("term") or ""])
        if not in_rev and appeared_in_orig:
            problems.append({"term": standard, "issue": "standard_form 未在改文中出现"})
        if residue:
            problems.append({"term": standard, "issue": "改文中仍残留旧变体写法",
                             "variants": residue})
    return {"check": "terminology", "ok": not problems, "problems": problems}


def _split_revised_sections(revised_text):
    """把 revised_text 按 '## <文件名.扩展名>' 标题拆成 {文件名: 文本}。

    只认带已知扩展名的二级标题（避免把正文里的 # 标题误当分节符）；
    兼容 '[文件名]' 行首写法。"""
    sections = {}
    if not revised_text:
        return sections
    header = re.compile(
        r"(?m)^##\s+([^\n#]+?\.(?:md|txt|docx|pdf|tex|markdown|rst))\s*$",
        re.I)
    parts = header.split(revised_text)
    if len(parts) >= 3:
        for i in range(1, len(parts) - 1, 2):
            name = parts[i].strip()
            body = parts[i + 1].strip()
            if name and body:
                sections[name] = body
    if sections:
        return sections
    # 回退：'[文件名]' 行首写法
    parts = re.split(r"(?m)^\[([^\]\n]+?\.(?:md|txt|docx|pdf|tex|markdown|rst))\]\s*\n",
                     revised_text, flags=re.I)
    for i in range(1, len(parts) - 1, 2):
        name = parts[i].strip()
        body = parts[i + 1].strip()
        if name and body:
            sections[name] = body
    return sections


def diffstat_report(docs, answers):
    import difflib
    revised_text = _revised_full(answers)
    if not revised_text:
        return {"check": "diffstat", "ok": False, "error": "revised_text 为空"}
    sections = _split_revised_sections(revised_text)
    per_doc, missing = [], []
    for d in docs:
        fname = Path(d["source"]["path"]).name
        orig_text = "\n\n".join(p["text"] for p in d.get("paragraphs", []))
        sec = sections.get(fname)
        if sec is None:
            missing.append(fname)
            continue
        # autojunk=False：默认 autojunk 会把高频字符当垃圾，掐断长匹配块
        sm = difflib.SequenceMatcher(None, orig_text, sec, autojunk=False)
        per_doc.append({"file": fname, "similarity": round(sm.ratio(), 4)})
    if not per_doc and missing:
        return {"check": "diffstat", "ok": False, "missing_sections": missing,
                "notes": ["revised_text 未按 '## <文件名>' 标题组织，无法逐文档比对；"
                          "请按 SKILL.md 约定补上文档标题"]}
    ratio = round(sum(p["similarity"] for p in per_doc) / len(per_doc), 4)
    low = [p for p in per_doc if p["similarity"] < 0.7]
    untouched = [p for p in per_doc if p["similarity"] >= 0.999]
    all_untouched = bool(untouched) and len(untouched) == len(per_doc)
    report = {
        "check": "diffstat",
        # 全部未改动不直接判错：baseline 可能在已合规文本上正确地“不改”。
        # 是否真的完成任务由 uncertainty/style_notes 与人工复核判断。
        "ok": not low and not missing,
        "no_changes": all_untouched,
        "mean_similarity": ratio,
        "per_doc": per_doc,
        "missing_sections": missing,
        "notes": [
            "按文档分别比对原文与 revised_text 对应章节（difflib, autojunk=False）。",
            "相似度 <0.7 说明该文档改动量接近整段重写，违反最小编辑原则；"
            "若确需大改，请在 changes 与 style_notes 中说明理由。",
            "相似度 =1.0 说明该文档没有任何修改；如为已合规文本可接受，"
            "待润色草稿需人工复核。",
        ],
    }
    if missing:
        report["notes"].append("revised_text 缺少以下材料的章节：%s" % missing)
    if low:
        report["notes"].append("以下文档相似度过低：%s" % low)
    if untouched and len(untouched) < len(per_doc):
        report["notes"].append("以下文档未做任何修改（如为已合规文本请在 style_notes 说明）：%s"
                               % [p["file"] for p in untouched])
    if all_untouched:
        report["notes"].append("全部文档均未做任何修改：如为已合规文本可接受；"
                               "如为待润色草稿请人工复核 baseline 规则覆盖")
    return report


def structure_report(docs, answers):
    """段落结构与不可编辑块守恒：逐文件核对段落数与非正文块。

    模型优先模式下 revised_text 由模型写入；本检查确保：
    - 每份材料有 `## <文件名>` 分节；
    - 修改后段落数与原文一致（逐句最小编辑，不重排段落）；
    - 表格/公式/参考文献块原样保留。
    """
    revised = _revised_full(answers)
    sections = _split_revised_sections(revised)
    problems, per_doc = [], []
    for d in docs:
        fname = Path(d["source"]["path"]).name
        sec = sections.get(fname)
        if sec is None:
            problems.append({"file": fname,
                             "issue": "revised_text 缺少该文件的 `## 文件名` 分节"})
            continue
        orig_paras = [p.get("text") or "" for p in d.get("paragraphs") or []]
        rev_paras = [p.strip() for p in re.split(r"\n\s*\n", sec) if p.strip()]
        mismatched = []
        for p in d.get("paragraphs") or []:
            if p.get("kind") not in ("table", "reference", "equation", "other"):
                continue
            if norm(p.get("text")) not in norm(sec):
                mismatched.append(p.get("index"))
        if mismatched:
            problems.append({"file": fname,
                             "issue": "表格/公式/参考文献块未原样保留",
                             "paragraphs": mismatched[:10]})
        if len(orig_paras) != len(rev_paras):
            problems.append({"file": fname,
                             "issue": "段落数变化：原文 %d，改文 %d"
                                      % (len(orig_paras), len(rev_paras))})
        per_doc.append({"file": fname, "original_paragraphs": len(orig_paras),
                        "revised_paragraphs": len(rev_paras),
                        "protected_blocks_missing": mismatched})
    return {"check": "structure", "ok": not problems,
            "problems": problems[:40], "per_doc": per_doc,
            "notes": ["段落数一致是最小编辑的结构约束；确需拆分/合并段落时，"
                      "应在 style_notes 说明理由并人工复核。"]}


def position_report(docs, changes):
    """检查修改记录的 position 是否指向真实存在的段落/句子，且 original 与原文一致。

    多文档时按 position.file（文件名）定位；未给 file 时在所有文档中查找
    「段落存在且 original 匹配」的那份。"""
    problems = []
    for c in changes or []:
        pos = c.get("position") or {}
        para = pos.get("paragraph")
        if para is None:
            problems.append({"change_id": c.get("id"), "issue": "缺少 position.paragraph"})
            continue
        fname = pos.get("file")
        sent = pos.get("sentence")
        on = norm(c.get("original") or "")
        para_exists = False
        matched = False
        for d in docs:
            if fname and Path(d["source"]["path"]).name != fname:
                continue
            p = document.find_paragraph(d, para)
            if not p:
                continue
            para_exists = True
            if sent is not None:
                stext = next((s["text"] for s in p["sentences"]
                              if s["index"] == sent), None)
                if stext is None:
                    continue
                if on and on in norm(stext):
                    matched = True
                    break
            else:
                if on and on in norm(p["text"]):
                    matched = True
                    break
        if not para_exists:
            problems.append({"change_id": c.get("id"), "issue": "段落不存在",
                             "para": para, "file": fname})
        elif not matched:
            problems.append({"change_id": c.get("id"),
                             "issue": "original 与对应位置原文不一致",
                             "para": para, "sentence": sent, "file": fname})
    return {"check": "position", "ok": not problems, "problems": problems[:40]}


def evidence_report(docs, evidence):
    """证据 quote 落地检查：每条 evidence.quote 必须能在对应段落/块原文中找到。"""
    problems = []
    if evidence is None:
        return {"check": "evidence", "ok": True,
                "notes": ["未提供 evidence，跳过"]}
    if not isinstance(evidence, list):
        return {"check": "evidence", "ok": False,
                "problems": [{"issue": "evidence 必须是列表"}]}
    for e in evidence:
        if not isinstance(e, dict):
            problems.append({"issue": "evidence 条目必须是对象"})
            continue
        quote = e.get("quote")
        if not quote:
            problems.append({"change_id": e.get("change_id"),
                             "issue": "缺少 quote"})
            continue
        fname = e.get("file")
        para = e.get("paragraph")
        block_id = e.get("block_id")
        matched = False
        for d in docs:
            if fname and Path(d["source"]["path"]).name != fname:
                continue
            p = document.find_paragraph(d, para) if para is not None else None
            if p is None and block_id:
                p = next((x for x in d.get("paragraphs", [])
                          if x.get("block_id") == block_id), None)
            if p is not None and norm(quote) in norm(p.get("text") or ""):
                matched = True
                break
        if not matched:
            problems.append({
                "change_id": e.get("change_id"),
                "issue": "quote 无法在对应段落/块原文中回查到",
                "file": fname, "paragraph": para,
                "quote": str(quote)[:80],
            })
    return {"check": "evidence", "ok": not problems,
            "problems": problems[:40]}


def _strip_heading_marks(text):
    return re.sub(r"(?m)^#+\s*", "", text or "")


def _revised_matches_original(docs, revised_text):
    """按文件比较改文与原文（忽略 Markdown 标题标记）。

    用于区分“文本干净、无需修改”与“改了文本但 changes 为空”。
    """
    sections = _split_revised_sections(revised_text)
    for d in docs:
        paras = d.get("paragraphs") or []
        if not paras:
            continue
        fname = Path(d["source"]["path"]).name
        orig = "\n\n".join(p.get("text") or "" for p in paras)
        sec = sections.get(fname)
        if sec is None:
            return False
        if norm(_strip_heading_marks(orig)) != norm(_strip_heading_marks(sec)):
            return False
    return True


def record_report(changes, original_text=None, revised_text=None, docs=None):
    """修改记录结构完整性：字段齐全 + 类型在词汇表内 + 有改动必有记录。"""
    problems = []
    for i, c in enumerate(changes or []):
        cid = c.get("id") or ("#%d" % (i + 1))
        for field in ("original", "revised", "type", "reason", "position"):
            if not c.get(field):
                problems.append({"change_id": cid, "issue": "缺少字段 %s" % field})
        if c.get("severity") and c["severity"] not in ("error", "style",
                                                       "suggestion"):
            problems.append({"change_id": cid, "issue": "severity 不在词汇表",
                             "severity": c["severity"]})
        if c.get("type") and c["type"] not in CHANGE_TYPES:
            problems.append({"change_id": cid, "issue": "类型不在词汇表", "type": c["type"]})
        if c.get("original") and c.get("revised") and \
                c.get("original") == c.get("revised"):
            problems.append({"change_id": cid,
                             "issue": "original 与 revised 完全相同（空修改）"})
        if c.get("position"):
            pos = c["position"]
            if not isinstance(pos, dict) or "paragraph" not in pos:
                problems.append({"change_id": cid, "issue": "position 需为 {paragraph, sentence?}"})
    if not changes and revised_text:
        changed = False
        if docs:
            changed = not _revised_matches_original(docs, revised_text)
        elif original_text:
            changed = norm(original_text) != norm(revised_text)
        if changed:
            problems.append({"change_id": None,
                             "issue": "文本有改动但 changes 为空：修改必须逐条记录"})
    return {"check": "record", "ok": not problems, "problems": problems[:40]}


def _revised_full(answers):
    rt = answers.get("revised_text")
    if isinstance(rt, str):
        return rt
    if isinstance(rt, dict):
        # 契约允许 revised_text 用 {文件名: 文本}；补上分节标题，保持可核对
        return "\n\n".join("## %s\n\n%s" % (k, v) for k, v in rt.items())
    return ""


def load_answers(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def strength_report(docs, answers):
    """限定强度守恒（v3 新增，比 conservation 更严格）。

    - 全文 weak/moderate/strong 三层计数必须一致；
    - 任何一条 change 自身跨层（如 may→prove）也直接报错，即使有记录。
    词形变化（suggest→suggests、show→shown）仍属同一层，不报错。
    """
    original = document.full_text(docs)
    revised = _revised_full(answers)
    if not revised:
        return {"check": "strength", "ok": False,
                "error": "answers.json 中没有 revised_text"}
    so = section_style.strength_counts(original)
    sr = section_style.strength_counts(revised)
    problems = []
    for tier in ("weak", "moderate", "strong"):
        if so[tier] != sr[tier]:
            problems.append({
                "tier": tier,
                "original": so[tier],
                "revised": sr[tier],
                "issue": "该强度层级的出现次数变化；限定强度不得升降级",
            })
    for c in answers.get("changes") or []:
        a = section_style.strength_counts(c.get("original"))
        b = section_style.strength_counts(c.get("revised"))
        if a != b:
            problems.append({
                "change_id": c.get("id"),
                "original": c.get("original"),
                "revised": c.get("revised"),
                "issue": "该修改记录本身改变了限定强度层级",
            })
    return {
        "check": "strength",
        "ok": not problems,
        "original": so,
        "revised": sr,
        "problems": problems[:20],
        "notes": [
            "weak=may/might/could/possibly 等；moderate=suggest/indicate/"
            "appear/likely 等；strong=show/demonstrate/prove/confirm 等。",
            "只允许同层级内换词或词形变化；跨层级即改坏，不接受“有记录”作为理由。",
        ],
    }


def audit_report(answers, docs=None):
    """复核 preservation_audit 是否自洽且与当前文本一致（v3 新增）。"""
    import preservation  # 延迟导入，避免与 baseline 的导入顺序耦合
    return preservation.audit_report(answers, docs=docs)


def run_all(docs, answers):
    """对 result.json / answers.json 运行全部确定性检查（供 run_case 内嵌调用）。"""
    changes = answers.get("changes") or []
    checks_map = {
        "conservation": lambda: conservation_report(docs, answers, changes),
        "terminology": lambda: terminology_report(docs, answers, changes),
        "strength": lambda: strength_report(docs, answers),
        "audit": lambda: audit_report(answers, docs=docs),
        "diffstat": lambda: diffstat_report(docs, answers),
        "structure": lambda: structure_report(docs, answers),
        "position": lambda: position_report(docs, changes),
        "record": lambda: record_report(changes, document.full_text(docs),
                                        _revised_full(answers), docs=docs),
        "evidence": lambda: evidence_report(docs, answers.get("evidence")),
    }
    reports = []
    for name, fn in checks_map.items():
        try:
            reports.append(fn())
        except Exception as exc:
            reports.append({"check": name, "ok": False, "error": str(exc)})
    return {"ok": all(r.get("ok") for r in reports), "reports": reports}


def main():
    ap = argparse.ArgumentParser(description="润色结果的双通道确定性检查")
    ap.add_argument("check", choices=["conservation", "terminology", "strength",
                                      "audit", "diffstat", "structure", "position",
                                      "record", "evidence", "all"])
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--answers", default="/app/work/answers.json")
    args = ap.parse_args()

    docs = document.load_docs(args.work)
    if not docs:
        print(json.dumps({"ok": False, "error": "work 目录中没有 *.doc.json，先运行 run_case.py"},
                         ensure_ascii=False, indent=1))
        return 1
    answers_path = Path(args.answers)
    if not answers_path.exists():
        print(json.dumps({"ok": False, "error": "找不到 %s" % answers_path},
                         ensure_ascii=False, indent=1))
        return 1
    answers = load_answers(answers_path)
    changes = answers.get("changes") or []

    checks = {
        "conservation": lambda: conservation_report(docs, answers, changes),
        "terminology": lambda: terminology_report(docs, answers, changes),
        "strength": lambda: strength_report(docs, answers),
        "audit": lambda: audit_report(answers, docs=docs),
        "diffstat": lambda: diffstat_report(docs, answers),
        "structure": lambda: structure_report(docs, answers),
        "position": lambda: position_report(docs, changes),
        "record": lambda: record_report(changes, document.full_text(docs),
                                        _revised_full(answers), docs=docs),
        "evidence": lambda: evidence_report(docs, answers.get("evidence")),
    }
    names = list(checks) if args.check == "all" else [args.check]
    reports = []
    for n in names:
        try:
            reports.append(checks[n]())
        except Exception as exc:
            reports.append({"check": n, "ok": False, "error": str(exc)})
    ok = all(r.get("ok") for r in reports)
    print(json.dumps({"ok": ok, "reports": reports}, ensure_ascii=False, indent=1))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
