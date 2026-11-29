#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""语义守恒审计（model-first v4，确定性）。

与 checks.py 的“拦截式检查”不同，本模块把守恒结果整理成可交付字段
`preservation_audit`：逐类列出原文/改文的受保护 token、是否变化、变化是否
有修改记录，以及限定词三个强度层级的计数。它是给第三方复核用的“审计表”，
不是语义等价证明。

v4 由 contract.py apply/finalize 在合并模型答案后现场重算；模型在
answers.json 里自报的 preservation_audit 会被忽略。

覆盖的受保护类别（来自 checks.PROTECTED_PATTERNS）：
number / unit / citation / fig_ref / formula / hedge / causal / negation /
conditional /
quantifier；另外单独统计 weak / moderate / strong 三个限定强度层级。
"""

import re

import checks
import section_style

AUDIT_CLASSES = ["number", "unit", "citation", "fig_ref", "formula", "hedge",
                 "causal", "negation", "conditional", "quantifier"]
# 这些类即使有 changes 记录也不接受改动（Fig.2→Fig. 2 这类格式变化归一化后
# 计数不变，不受影响）。润色不得改数据/单位/引用/图表/公式内容。
STRICT_CLASSES = {"number", "unit", "citation", "fig_ref", "formula"}

# 限定词的词形归一：suggest/suggests/suggested 视为同一 token，避免把
# 主谓一致修正误报成“限定词消失/新增”。强度层级另由 strength 统计把关。
HEDGE_LEMMA = {
    "suggest": "suggest", "suggests": "suggest", "suggested": "suggest",
    "suggesting": "suggest",
    "indicate": "indicate", "indicates": "indicate", "indicated": "indicate",
    "indicating": "indicate",
    "appear": "appear", "appears": "appear", "appeared": "appear",
    "appearing": "appear",
    "seem": "seem", "seems": "seem", "seemed": "seem", "seeming": "seem",
    "imply": "imply", "implies": "imply", "implied": "imply",
    "implying": "imply",
    "tend": "tend", "tends": "tend", "tended": "tend", "tending": "tend",
    "show": "show", "shows": "show", "showed": "show", "shown": "show",
    "showing": "show",
    "demonstrate": "demonstrate", "demonstrates": "demonstrate",
    "demonstrated": "demonstrate", "demonstrating": "demonstrate",
    "prove": "prove", "proves": "prove", "proved": "prove",
    "proven": "prove", "proving": "prove",
    "establish": "establish", "establishes": "establish",
    "established": "establish", "establishing": "establish",
    "confirm": "confirm", "confirms": "confirm", "confirmed": "confirm",
    "confirming": "confirm",
}

CLASS_LABELS = {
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


def token_counts(text):
    """与 checks.extract_protected 同源的计数版（保留出现次数）。"""
    out = {}
    for cls, pat in checks.PROTECTED_PATTERNS.items():
        if cls not in AUDIT_CLASSES:
            continue
        try:
            rx = re.compile(pat)
        except Exception:
            continue
        # 中文“关系/关联”是同一关系标记；规则把“一定的关系”改为“一定关联”
        # 时不应被审计当成新增因果 token。
        scan_text = (text or "").replace("关系", "关联") if cls == "causal" \
            else (text or "")
        for m in rx.finditer(scan_text):
            tok = (m.group(0) or "").strip()
            if not tok:
                continue
            key = checks.norm(tok)
            if cls == "hedge":
                key = HEDGE_LEMMA.get(key.lower(), key.lower())
            if not key:
                continue
            if key not in out:
                out[key] = {"class": cls, "token": tok, "count": 0}
            out[key]["count"] += 1
    return out


def _strip_material_headers(revised_text, docs):
    """去掉 baseline 为多文档拼接加的 `## <文件名>` 分隔标题。

    这些标题不是作者正文；文件名里的数字（如 arxiv_2301.11270.txt）会被
    数字正则误计为新增数值。
    """
    text = revised_text or ""
    for d in docs or []:
        try:
            from pathlib import Path
            fname = Path(d["source"]["path"]).name
        except Exception:
            continue
        for sep in ("## %s\n\n" % fname, "## %s\n" % fname,
                    "## %s" % fname):
            text = text.replace(sep, "")
    return text


def _change_ids_for(changes, key):
    """找出覆盖该 token 变化的修改记录 id。"""
    ids = []
    for c in changes or []:
        o = checks.norm(c.get("original"))
        r = checks.norm(c.get("revised"))
        if not o and not r:
            continue
        if (key in o) != (key in r):
            ids.append(c.get("id"))
    return ids


def _class_summary(entries, cls):
    items = [e for e in entries if e["class"] == cls]
    bad = [e for e in items if e["status"] in
           ("changed_unrecorded", "changed_prohibited")]
    missing = [e["token"] for e in bad
               if e["revised_count"] < e["original_count"]]
    added = [e["token"] for e in bad
             if e["revised_count"] > e["original_count"]]
    return {
        "label": CLASS_LABELS.get(cls, cls),
        "original_count": sum(e["original_count"] for e in items),
        "revised_count": sum(e["revised_count"] for e in items),
        "tokens": len(items),
        "missing_from_revised": missing[:10],
        "added_in_revised": added[:10],
        "status": "pass" if not (missing or added) else "fail",
    }


def _terminology_summary(revised_text, terminology_table):
    table = terminology_table or []
    if not table:
        return {"entries": 0, "status": "not_applicable",
                "note": "材料/契约未提供术语约束，术语表为空"}
    missing = []
    checked = 0
    for item in table:
        std = str(item.get("standard_form") or item.get("term") or "")
        if not std:
            continue
        # 材料中未出现的术语（first_occurrence=null）不参与“改文是否仍含
        # 标准形式”的核对；否则会把“约束保留但正文没有”误报为缺失。
        if not item.get("first_occurrence"):
            continue
        # 只核对核心缩写/术语在改文中是否出现；全称写法可能被期刊缩写，
        # 因此不把“全称未出现”直接判错。
        m = re.search(r"\(([^()]+)\)\s*$", std)
        core = m.group(1).strip() if m else std
        if not core:
            continue
        checked += 1
        if checks.norm(core) not in checks.norm(revised_text):
            missing.append(core)
    return {
        "entries": len(table),
        "checked_core_forms": checked,
        "missing_core_forms": missing[:10],
        "status": "pass" if not missing else "review",
        "note": "只核对术语核心形式是否出现；全称/缩写选择由 terminology_table 记录",
    }


def build_preservation_audit(docs, revised_text, changes,
                             terminology_table=None, section_map=None):
    """生成 preservation_audit 字段（dict）。"""
    original_text = "\n\n".join(
        "\n\n".join(p.get("text") or "" for p in d.get("paragraphs") or [])
        for d in docs)
    audit_revised = _strip_material_headers(revised_text or "", docs)
    orig = token_counts(original_text)
    rev = token_counts(audit_revised)
    entries = []
    for key in sorted(set(orig) | set(rev)):
        o = orig.get(key)
        r = rev.get(key)
        oc = o["count"] if o else 0
        rc = r["count"] if r else 0
        cls = (o or r)["class"]
        token = (o or r)["token"]
        ids = _change_ids_for(changes, key) if oc != rc else []
        if oc == rc:
            status = "preserved"
        elif ids:
            status = ("changed_prohibited" if cls in STRICT_CLASSES
                      else "changed_recorded")
        else:
            status = "changed_unrecorded"
        entries.append({
            "class": cls,
            "token": token,
            "original_count": oc,
            "revised_count": rc,
            "status": status,
            "change_ids": ids[:5],
        })
    classes = {cls: _class_summary(entries, cls) for cls in AUDIT_CLASSES}

    so = section_style.strength_counts(original_text)
    sr = section_style.strength_counts(revised_text or "")
    strength = {}
    strength_ok = True
    for tier in ("weak", "moderate", "strong"):
        same = so[tier] == sr[tier]
        strength_ok = strength_ok and same
        strength[tier] = {
            "original": so[tier],
            "revised": sr[tier],
            "status": "preserved" if same else "changed",
        }
    strength["status"] = "preserved" if strength_ok else "violation"
    strength["note"] = ("限定词只允许同层级内改写法；跨层级升降级（如 may→prove）"
                        "一律视为改坏，即使有修改记录也不接受")

    unrecorded = [e for e in entries
                  if e["status"] == "changed_unrecorded"]
    prohibited = [e for e in entries
                  if e["status"] == "changed_prohibited"]
    status = "pass" if (not unrecorded and not prohibited
                        and strength_ok) else "fail"
    if not docs:
        status = "not_run"  # 没有材料时不得自报 pass
    notes = [
        "逐 token 比对原文与改文；status=preserved 表示出现次数一致。",
        "changed_recorded 表示变化已由 changes 中的记录覆盖，仍需人工判断是否合理。",
        "changed_unrecorded 表示受保护 token 消失/新增但无记录，视为改坏。",
        "changed_prohibited 表示数字/引用/图表指向被改：即使有记录也不接受。",
        "限定强度按 weak/moderate/strong 三层计数；任何跨层变化都判 fail。",
        "本审计是 token 级确定性核对，不证明语义等价；语义判断见 confirm_items。",
    ]
    if not docs:
        notes.append("没有可摄取材料，审计为空。")
    return {
        "method": "checks.extract_protected + section_style.strength_counts",
        "status": status,
        "protected_total": len(entries),
        "classes": classes,
        "strength": strength,
        "terminology": _terminology_summary(revised_text or "",
                                            terminology_table),
        "entries": entries,
        "unrecorded_changes": unrecorded,
        "prohibited_changes": prohibited,
        "sections": section_map or [],
        "notes": notes,
    }


def audit_report(answers, docs=None):
    """checks.py 入口：复核 preservation_audit 是否与当前文本一致。

    只信已写入的字段不够：Agent 可能改了 revised_text 却没更新审计。传入 docs
    时按当前 revised_text/changes 现场重算，存储值与重算值都必须是 pass。
    """
    audit = answers.get("preservation_audit")
    if not isinstance(audit, dict):
        if not docs:
            return {"check": "audit", "ok": True,
                    "note": "未提供 preservation_audit 且无 docs；跳过"}
        # 字段被删掉也不能绕过：按当前文本现场重算
        revised = answers.get("revised_text")
        if isinstance(revised, dict):
            revised = "\n\n".join(str(v) for v in revised.values())
        audit = build_preservation_audit(
            docs, revised or "", answers.get("changes") or [],
            answers.get("terminology_table"), answers.get("section_map"))
    problems = []
    recomputed = None
    if docs:
        revised = answers.get("revised_text")
        if isinstance(revised, dict):
            revised = "\n\n".join(str(v) for v in revised.values())
        recomputed = build_preservation_audit(
            docs, revised or "", answers.get("changes") or [],
            answers.get("terminology_table"),
            answers.get("section_map"))
        if recomputed.get("status") != "pass":
            for e in recomputed.get("unrecorded_changes") or []:
                problems.append({"issue": "按当前文本重算：受保护 token 变化无记录",
                                 "class": e.get("class"),
                                 "token": e.get("token")})
            for e in recomputed.get("prohibited_changes") or []:
                problems.append({"issue": "按当前文本重算：数字/引用/图表指向"
                                          "被改（有记录也不接受）",
                                 "class": e.get("class"),
                                 "token": e.get("token")})
            if (recomputed.get("strength") or {}).get("status") == "violation":
                problems.append({"issue": "按当前文本重算：限定强度层级变化"})
        if audit.get("status") == "pass" and recomputed.get("status") != "pass":
            problems.append({
                "issue": "preservation_audit 显示 pass，但与当前文本不一致"
                         "（可能改文后未更新审计）"})
    if audit.get("status") != "pass":
        problems.append({"issue": "preservation_audit.status 不是 pass",
                         "status": audit.get("status")})
    for e in audit.get("entries") or []:
        if e.get("status") == "changed_unrecorded":
            problems.append({"issue": "受保护 token 变化无记录",
                             "class": e.get("class"), "token": e.get("token")})
        elif e.get("status") == "changed_prohibited":
            problems.append({"issue": "数字/引用/图表指向被改（有记录也不接受）",
                             "class": e.get("class"), "token": e.get("token")})
    strength = audit.get("strength") or {}
    if strength.get("status") == "violation":
        problems.append({"issue": "限定强度层级发生变化",
                         "counts": {t: strength.get(t) for t in
                                    ("weak", "moderate", "strong")}})
    classes = audit.get("classes") or {}
    for cls, info in classes.items():
        if info.get("status") == "fail":
            problems.append({"issue": "类别审计未通过", "class": cls})
    report = {"check": "audit", "ok": not problems,
              "problems": problems[:20]}
    if not isinstance(answers.get("preservation_audit"), dict):
        report["note"] = "未提供 preservation_audit；已按当前文本现场重算"
    return report
