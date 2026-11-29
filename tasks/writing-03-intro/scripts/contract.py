#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约：发现字段、生成草稿、合并 Agent 补答、校验。

原则：
- 字段名以 case.json 的 output_contract 为准，不改名；
- 可确定生成的结构字段自动填；需要写作/判断的字段留空并列入 pending_fields；
- 每个 pending 都生成 answers.template.json 条目；
- validate 检查引用可解析、证据 quote 可回查、贡献可对照、分组可复核。
"""

import argparse
import json
import re
import sys
from pathlib import Path

import citation_analyzer
import ingest as ingest_mod
import pack_builder as pb
import styles as styles_mod

CONTRACT_KEYS = [
    "output_contract", "outputContract", "output_schema", "outputSchema",
    "required_outputs", "requiredOutputs", "outputs", "deliverables",
    "expected_output", "expectedOutput",
]

STANDARD_FIELDS = {
    "introduction": ["introduction", "intro", "introduction_section",
                     "introduction_text", "intro_text", "intro_draft", "introduction_draft",
                     "revised_introduction", "final_introduction",
                     "intro_section", "引言", "绪论",
                     "introduction_and_background"],
    "related_work": ["related_work", "related_works", "relatedwork",
                     "related_work_section", "related_work_draft", "revised_related_work",
                     "final_related_work", "literature_review",
                     "related_literature", "lit_review",
                     "相关工作", "文献综述", "相关工作综述"],
    "background": ["research_background", "background", "background_section",
                   "研究背景", "背景"],
    "research_gap": ["research_gap", "gap", "gap_analysis", "gap_statement", "identified_gap",
                     "problem_statement", "研究空白", "研究缺口", "问题陈述"],
    "contributions": ["contributions", "contribution", "contribution_statement", "contribution_bullets",
                      "contributions_list", "key_contributions", "主要贡献", "贡献"],
    "claim_ledger": ["claim_ledger", "claims", "claim_evidence", "claim_source_map", "evidence_ledger",
                     "claim_map", "论断证据表", "论断表"],
    "citations": ["citations", "citation_list", "citations_used", "cited_references",
                  "references_used", "citation_entries", "citation_coverage", "引用列表", "引用"],
    "evidence": ["evidence", "source_map", "evidence_list", "source_evidence",
                 "supporting_evidence", "证据"],
    "related_work_groups": ["related_work_groups", "related_work_taxonomy", "related_work_grouping", "groups",
                            "taxonomy", "grouping", "相关工作分组", "分组"],
    "contribution_map": ["contribution_map", "contribution_evidence",
                         "contribution_alignment", "contribution_to_evidence",
                         "贡献对照", "贡献映射"],
    "bibliography": ["bibliography", "references", "reference_list", "works_cited",
                     "bibliography_list", "参考文献", "文献表"],
    "paper_metadata": ["paper_metadata", "metadata", "paper_info", "paper_profile",
                       "论文信息", "论文元数据"],
    "abstract": ["abstract", "summary", "摘要"],
    "outline": ["outline", "section_outline", "structure", "大纲", "提纲"],
    "input_stats": ["input_stats", "statistics", "stats", "输入统计"],
    "sources": ["sources", "source_files", "inputs", "来源"],
    "uncertainty": ["uncertainty", "uncertainties", "limitations", "不确定", "不确定性"],
    "status": ["status", "运行状态"],
    "change_log": ["change_log", "changelog", "修改记录"],
    "language": ["language", "语言"],
    "citation_style": ["citation_style", "style", "引用格式"],
    "gap_derivation": ["gap_derivation", "gap_reasoning", "空白推导"],
    "comparison_matrix": ["comparison_matrix", "comparison_table", "比较矩阵"],
    "writing_report": ["writing_report", "self_check", "核对报告"],
}

PLACEHOLDER_RE = re.compile(
    r"(__FILL__|__TODO__|\bTODO\b|\bTBD\b|\bXXX\b|待补答|待填写|PLACEHOLDER)", re.I)


def norm_key(name):
    return re.sub(r"[^a-z0-9一-鿿]+", "", str(name).lower())


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def find_contract(obj, path=""):
    """递归找契约；跳过 task 文本里的假契约。"""
    if isinstance(obj, dict):
        for key in CONTRACT_KEYS:
            if key in obj and obj[key]:
                spec = obj[key]
                if isinstance(spec, str):
                    try:
                        spec = json.loads(spec)
                    except Exception:
                        spec = [{"name": spec, "description": ""}]
                return spec, (path + "/" + key if path else key)
        for k, v in obj.items():
            if isinstance(v, (dict, list)) and k not in ("task", "task_md", "content"):
                found = find_contract(v, (path + "/" + str(k)) if path else str(k))
                if found[0]:
                    return found
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            found = find_contract(v, "%s[%d]" % (path, i))
            if found[0]:
                return found
    return None, ""


def contract_fields(spec):
    """支持 dict / list[str] / list[dict] / JSON 字符串。"""
    out = []
    if isinstance(spec, str):
        try:
            spec = json.loads(spec)
        except Exception:
            spec = [spec]
    if isinstance(spec, dict):
        for k, v in spec.items():
            desc = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            out.append({"name": str(k), "description": desc})
    elif isinstance(spec, list):
        for item in spec:
            if isinstance(item, str):
                out.append({"name": item, "description": ""})
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key") \
                    or item.get("id") or item.get("title")
                if not name:
                    continue
                desc = item.get("description") or item.get("desc") \
                    or item.get("instruction") or item.get("requirement") or ""
                out.append({"name": str(name), "description": str(desc)})
    return out


def resolve_standard(name):
    nk = norm_key(name)
    for std, aliases in STANDARD_FIELDS.items():
        for a in aliases:
            if norm_key(a) == nk:
                return std
    return None


def case_id_of(case, case_path=None):
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "id"):
            if case.get(k):
                return str(case[k])
    return case_path.stem if case_path else "unknown"


def _paper_metadata(pack):
    p = pack.get("paper") or {}
    return {
        "title": p.get("title") or "",
        "authors": p.get("authors") or [],
        "year": p.get("year"),
        "venue": p.get("venue") or "",
        "doi": p.get("doi") or "",
        "keywords": p.get("keywords") or [],
        "abstract_chars": len(p.get("abstract") or ""),
        "source": p.get("source_doc") or "",
    }


def _input_stats(pack):
    docs = pack.get("docs") or {}
    return {
        "documents": len(docs),
        "blocks": len(pack.get("blocks") or []),
        "pdf_pages": sum(((d.get("coverage") or {}).get("pages") or 0)
                         for d in docs.values() if d.get("format") == "pdf"),
        "bibliography_entries": len(pack.get("bibliography") or []),
        "source_facts": len(pack.get("source_facts") or []),
        "groups": len(pack.get("related_work_groups") or []),
        "language": pack.get("language"),
        "style": pack.get("style"),
    }


def _sources(pack):
    return [{"path": m.get("path"), "kind": m.get("kind"),
             "bytes": m.get("bytes"), "sha256": m.get("sha256")}
            for m in pack.get("materials") or [] if m.get("path")]


def _auto_value(std, pack):
    """返回 (value, needs_agent, note)。"""
    if std == "paper_metadata":
        return _paper_metadata(pack), False, "自动：来自材料元数据/正文"
    if std == "abstract":
        return (pack.get("paper") or {}).get("abstract") or "", False, "自动：摘要原文"
    if std == "outline":
        return (pack.get("outline") or {}).get("items") or [], False, "自动：大纲条目"
    if std == "input_stats":
        return _input_stats(pack), False, "自动：输入统计"
    if std == "sources":
        return _sources(pack), False, "自动：输入来源与 SHA-256"
    if std == "bibliography":
        entries = []
        for e in pack.get("bibliography") or []:
            entries.append({k: e.get(k) for k in (
                "bibkey", "index", "authors", "year", "title", "journal",
                "volume", "issue", "pages", "doi", "type", "raw", "source",
                "ref_page", "ref_block_id")})
        return entries, False, "自动：文献库规范化条目"
    if std == "contributions":
        return pack.get("contributions") or [], True, "候选：从原文贡献句提取，需改写为贡献条目"
    if std == "research_gap":
        gaps = [g.get("gap") for g in (pack.get("gaps") or []) if g.get("gap")]
        return " ".join(gaps[:3]), True, "候选：从原文缺口句提取，需由已引文献推出"
    if std == "gap_derivation":
        return [{"gap": g.get("gap"), "supporting_works": g.get("supporting_works"),
                 "how_addressed": g.get("how_addressed"), "status": g.get("status")}
                for g in (pack.get("gaps") or [])], True, "候选：需补共同局限与本文对应关系"
    if std == "related_work_groups":
        return pack.get("related_work_groups") or [], True, "脚手架：分组与成员已给，需填写比较与局限"
    if std == "contribution_map":
        return pack.get("contribution_map") or [], True, "候选：需确认方法/结果/图表锚点"
    if std == "claim_ledger":
        return pack.get("claim_candidates") or [], True, "候选：需补写作用途与作者判断标注"
    if std == "comparison_matrix":
        return pack.get("comparison_matrix") or [], True, "候选：需填写同一维度上的取舍"
    if std == "citations":
        return [], True, "待 compose 从正文引用生成；也可由 Agent 填写"
    if std == "evidence":
        return pack.get("evidence_seed") or [], False, "自动：元数据/贡献/空白证据种子"
    if std == "uncertainty":
        return list(pack.get("warnings") or []), False, "自动：材料缺口与解析警告"
    if std == "language":
        return pack.get("language") or "en", False, "自动：语言检测"
    if std == "citation_style":
        return pack.get("style") or "ieee", False, "自动：样式检测"
    return "", True, "需 Agent 依据材料补答"


def _has_scaffold(value):
    if isinstance(value, dict):
        if value.get("_needs_agent") or value.get("status") == "scaffold":
            return True
        return any(isinstance(v, (dict, list)) and _has_scaffold(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_scaffold(v) for v in value)
    return False


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def build_result(case, pack, case_path=None):
    spec, cpath = find_contract(case or {})
    fields = contract_fields(spec) if spec else []
    if not fields:
        fields = [{"name": n, "description": ""} for n in (
            "introduction", "related_work", "contributions", "research_gap",
            "citations", "evidence")]
    result = {"case_id": case_id_of(case, case_path)}
    pending = []
    for f in fields:
        name = f["name"]
        std = resolve_standard(name)
        if std:
            val, needs, note = _auto_value(std, pack)
            if needs:
                pending.append({"field": name, "standard": std,
                                "reason": note, "scaffold": True})
            result[name] = val
        else:
            result[name] = ""
            pending.append({"field": name, "standard": "",
                            "reason": "契约自定义字段：需 Agent 按字段说明写作/整理",
                            "scaffold": False})

    # 证据与论断表是本题的通用交付，即使契约没写也保留
    if not any(resolve_standard(f["name"]) == "claim_ledger" for f in fields):
        result["claim_ledger"] = pack.get("claim_candidates") or []
    if not any(resolve_standard(f["name"]) == "evidence" for f in fields):
        result["evidence"] = pack.get("evidence_seed") or []
    result["status"] = "partial"
    result["pending_fields"] = [p["field"] for p in pending]
    result["pending_details"] = pending
    result["uncertainty"] = list(pack.get("warnings") or [])
    result["sources"] = _sources(pack)
    result["change_log"] = [{"action": "draft", "tool": "run_case.py",
                             "note": "确定性摄取 + 契约草稿；文本字段待 Agent 补答"}]
    return result, fields, cpath, pending


def build_answer_template(result, fields, pack, pending):
    tpl = {"_instructions": {
        "purpose": "补答 output_contract 字段；键名与 result.json 完全一致",
        "rules": [
            "所有字符串字段用目标语言写作，不写 TODO；确实无法判断时写 null 并在 uncertainty 说明",
            "正文引用用 [@bibkey]（文献库键）或 [n]（文献表序号）；compose.py 会统一为目标样式",
            "每条关键论断在 claim_ledger 中给 citation_keys 或 evidence(quote 必须能在原文/文献条目中找到)",
            "作者判断（非材料事实）在 claim 中写明“我们判断/we argue”，status=author_judgment",
            "不得新增文献库之外的引用；不得写材料中没有的数字或结果",
        ],
        "pending": pending,
    }}
    for f in fields:
        name = f["name"]
        tpl[name] = result.get(name, "")
    if "claim_ledger" not in tpl:
        tpl["claim_ledger"] = result.get("claim_ledger") or []
    if "evidence" not in tpl:
        tpl["evidence"] = result.get("evidence") or []
    return tpl


def _field_map(fields):
    return {f["name"]: resolve_standard(f["name"]) for f in fields}


def apply_patch(result, patch, case=None, pack=None):
    spec, _ = find_contract(case or {})
    fields = contract_fields(spec) if spec else []
    fmap = _field_map(fields)
    by_std = {}
    for name, std in fmap.items():
        if std and std not in by_std:
            by_std[std] = name
    changed = []
    for key, val in (patch or {}).items():
        if key.startswith("_"):
            continue
        target = key if key in fmap else by_std.get(resolve_standard(key), key)
        if target == "evidence" and isinstance(val, list):
            old = result.get("evidence") or []
            seen = {(x.get("field"), x.get("quote"), x.get("block_id"))
                    for x in old if isinstance(x, dict)}
            merged = list(old)
            for x in val:
                sig = (x.get("field"), x.get("quote"), x.get("block_id")) if isinstance(x, dict) else None
                if sig and sig not in seen:
                    merged.append(x)
                    seen.add(sig)
            result["evidence"] = merged
        else:
            result[target] = val
        changed.append(target)
    # 重新计算 pending
    pending = []
    for f in fields:
        name = f["name"]
        val = result.get(name)
        std = resolve_standard(name)
        if _is_empty(val) or _has_scaffold(val):
            pending.append({"field": name, "standard": std or "",
                            "reason": "仍为空或仍是脚手架，需补答"})
        elif isinstance(val, str) and PLACEHOLDER_RE.search(val):
            pending.append({"field": name, "standard": std or "",
                            "reason": "含占位符"})
    contract_has_ledger = any(resolve_standard(f["name"]) == "claim_ledger"
                              for f in fields)
    if contract_has_ledger and "claim_ledger" in result and \
            _has_scaffold(result.get("claim_ledger")):
        if "claim_ledger" not in [p["field"] for p in pending]:
            pending.append({"field": "claim_ledger", "standard": "claim_ledger",
                            "reason": "仍是候选脚手架，需确认/改写"})
    result["pending_fields"] = [p["field"] for p in pending]
    result["pending_details"] = pending
    explicit = str((patch or {}).get("status") or "").strip().lower()
    if explicit in ("undetermined", "refused", "failed"):
        result["status"] = explicit
    elif pending:
        # 有未补答字段时不接受 success，避免“看起来完成”
        result["status"] = "partial"
    elif explicit == "partial":
        result["status"] = "partial"
    else:
        result["status"] = "success"
    result.setdefault("change_log", []).append(
        {"action": "apply_patch", "keys": changed,
         "note": "合并 Agent 补答；pending=%d" % len(pending)})
    return result, pending


# ---------------------------------------------------------------- 校验

def _as_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(_as_text(x) for x in value)
    if isinstance(value, dict):
        for k in ("text", "content", "contribution", "paragraph", "value"):
            if isinstance(value.get(k), str):
                return value[k]
        return " ".join(_as_text(v) for v in value.values())
    return ""


def _get_std(result, fields, std, default=None):
    """按契约别名取标准字段值；契约没写时回退到标准键。"""
    for f in fields:
        if resolve_standard(f["name"]) == std:
            val = result.get(f["name"])
            if not _is_empty(val):
                return val
    return result.get(std, default)


def _iter_text_fields(result, fields):
    """收集需要检查引用的文本字段。"""
    prose_std = {"introduction", "related_work", "background", "research_gap",
                 "contributions", "writing_report"}
    out = []
    for f in fields:
        name = f["name"]
        if resolve_standard(name) in prose_std:
            val = result.get(name)
            if isinstance(val, str):
                out.append((name, val))
            elif isinstance(val, list):
                for i, x in enumerate(val):
                    if isinstance(x, str):
                        out.append(("%s[%d]" % (name, i), x))
                    elif isinstance(x, dict):
                        for k in ("text", "contribution", "content", "gap"):
                            if isinstance(x.get(k), str):
                                out.append(("%s[%d].%s" % (name, i, k), x[k]))
    for name in ("introduction", "related_work"):
        if name in result and isinstance(result[name], str) and \
                name not in [x[0] for x in out]:
            out.append((name, result[name]))
    # 契约里的未知长文本字段也扫描引用/数字，避免自定义字段逃过检查
    known = {x[0] for x in out}
    skip_std = {"bibliography", "paper_metadata", "sources", "evidence",
                "citations", "input_stats", "uncertainty", "status", "outline"}
    for f in fields:
        name = f["name"]
        if name in known or resolve_standard(name) in skip_std:
            continue
        val = result.get(name)
        if isinstance(val, str) and len(val) > 200:
            out.append((name, val))
    return out


def _norm_quote(t):
    t = re.sub(r"-\s*\n\s*", "", t or "")
    t = re.sub(r"[“”‘’]", "\"", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def _quote_in(text, quote):
    q = _norm_quote(quote)
    if not q or len(q) < 8:
        return False
    return q in _norm_quote(text)


def validate(result, case=None, pack=None, workdir=None):
    spec, _ = find_contract(case or {})
    fields = contract_fields(spec) if spec else []
    if not fields and workdir:
        cf = Path(workdir) / "contract_fields.json"
        if cf.exists():
            fields = load_json(str(cf))
    errors, warnings = [], []
    metrics = {}
    contract_names = [f["name"] for f in fields]

    # 1. 契约字段
    for f in fields:
        name = f["name"]
        if name not in result:
            errors.append({"code": "missing_field", "field": name,
                           "detail": "result.json 缺少契约字段"})
        elif _is_empty(result.get(name)):
            errors.append({"code": "empty_field", "field": name,
                           "detail": "契约字段为空；若确实无法判断应写 null 并在 uncertainty 说明"})
    pending = result.get("pending_fields") or []
    if pending and str(result.get("status")) == "success":
        errors.append({"code": "status_mismatch",
                       "detail": "仍有 pending_fields 但 status=success"})
    if not pending and str(result.get("status")) == "partial":
        warnings.append({"code": "status_partial", "detail": "字段已齐但 status 仍为 partial"})
    for name, val in result.items():
        if isinstance(val, str) and PLACEHOLDER_RE.search(val):
            errors.append({"code": "placeholder", "field": name,
                           "detail": "含 TODO/__FILL__ 等占位符"})

    # 2. 文献库与引用
    entries = (pack or {}).get("bibliography") or []
    lookup = pb.make_lookup(entries)
    citations = _get_std(result, fields, "citations")
    cite_keys = set()
    num_map = {}
    if isinstance(citations, list):
        for c in citations:
            if isinstance(c, dict):
                key = c.get("key") or c.get("bibkey") or c.get("id")
                if key:
                    cite_keys.add(str(key))
                    if str(key).lower() not in lookup["by_key"]:
                        errors.append({"code": "citation_not_in_library",
                                       "detail": "citations 含文献库外条目：%s" % key})
                    else:
                        idx = c.get("index")
                        if idx is not None:
                            num_map[str(idx)] = lookup["by_key"][str(key).lower()]
                else:
                    warnings.append({"code": "citation_missing_key",
                                     "detail": "citations 条目缺 key/bibkey"})
                for req in ("authors", "year", "title"):
                    if not c.get(req):
                        warnings.append({"code": "citation_metadata_incomplete",
                                         "detail": "引用 %s 缺 %s" % (key or "?", req)})
    used_keys, unresolved_all = set(), []
    for fname, text in _iter_text_fields(result, fields):
        res, unres = pb.resolve_markers(text, lookup, num_map=num_map)
        for r in res:
            for e in r["entries"]:
                used_keys.add(e["bibkey"])
        for u in unres:
            # 文献库为空时，作者-年份标记也视为未解析；给出明确错误
            unresolved_all.append({"field": fname, "marker": u["marker"],
                                   "reason": u["reason"]})
    if unresolved_all:
        for u in unresolved_all[:30]:
            errors.append({"code": "unresolved_citation", "field": u["field"],
                           "detail": "%s：%s" % (u["marker"], u["reason"])})
    for k in sorted(used_keys - cite_keys):
        warnings.append({"code": "citation_not_listed",
                         "detail": "正文使用但 citations 未列：%s（compose.py 可补齐）" % k})
    metrics["citations_used"] = len(used_keys)
    metrics["citations_listed"] = len(cite_keys)
    metrics["library_entries"] = len(entries)

    # 3. 证据回查
    blocks = (pack or {}).get("blocks") or []
    block_by_id = {b.get("id"): b for b in blocks}
    doc_text = {}
    for b in blocks:
        doc_text.setdefault(b.get("doc_id"), []).append(b.get("text") or "")
    evidence = _get_std(result, fields, "evidence") or []
    ev_ok, ev_bad, ev_warn = 0, 0, 0
    for i, ev in enumerate(evidence):
        if not isinstance(ev, dict):
            continue
        quote = ev.get("quote") or ""
        if not quote:
            ev_bad += 1
            errors.append({"code": "evidence_no_quote", "detail": "evidence[%d] 缺 quote" % i})
            continue
        bid = ev.get("block_id")
        found = False
        if bid and bid in block_by_id:
            found = _quote_in(block_by_id[bid].get("text") or "", quote)
            if not found:
                warnings.append({"code": "quote_not_in_block", "evidence": i,
                                 "detail": "quote 不在 block %s 中，改为全文回退检索" % bid})
        if not found:
            hay = " ".join(doc_text.get(ev.get("doc_id"), [])) if ev.get("doc_id") else \
                " ".join(" ".join(v) for v in doc_text.values())
            if _quote_in(hay, quote):
                found = True
                ev_warn += 1
                if bid:
                    warnings.append({"code": "block_locator_incorrect", "evidence": i,
                                     "detail": "quote 可回查，但定位 block %s 不匹配" % bid})
            else:
                # 文献条目：允许 quote 为条目 raw
                for e in entries:
                    if _quote_in(e.get("raw") or "", quote) or _quote_in(e.get("ref_quote") or "", quote):
                        found = True
                        break
        if found:
            ev_ok += 1
        else:
            ev_bad += 1
            errors.append({"code": "quote_not_found", "evidence": i,
                           "detail": "quote 在输入材料与文献库中均未找到：%s" % quote[:80]})
    metrics["evidence_checked"] = len(evidence)
    metrics["evidence_verified"] = ev_ok
    metrics["evidence_failed"] = ev_bad

    # 4. claim ledger
    ledger = _get_std(result, fields, "claim_ledger") or []
    if isinstance(ledger, list) and ledger:
        supported, judgments = 0, 0
        cont_ids = set()
        for item in _get_std(result, fields, "contribution_map") or []:
            if isinstance(item, dict):
                cont_ids.add(item.get("contribution_id") or item.get("id"))
        for i, cl in enumerate(ledger):
            if not isinstance(cl, dict):
                warnings.append({"code": "claim_not_object", "detail": "claim_ledger[%d]" % i})
                continue
            claim = cl.get("claim") or cl.get("text") or ""
            if not claim:
                errors.append({"code": "claim_empty", "detail": "claim_ledger[%d] 缺 claim" % i})
                continue
            status = cl.get("status") or "supported"
            keys = [str(k) for k in (cl.get("citation_keys") or [])]
            has_quote = bool(cl.get("evidence"))
            bad_keys = [k for k in keys if k.lower() not in lookup["by_key"]]
            if bad_keys:
                errors.append({"code": "claim_citation_unknown",
                               "detail": "claim_ledger[%d] 引用文献库外条目：%s" % (i, bad_keys)})
            if status == "author_judgment":
                judgments += 1
                if not re.search(r"(we (argue|believe|hypothesi|conjecture|posit)|"
                                 r"我们(认为|判断|推测|主张)|作者判断|our (view|judgment))",
                                 claim, re.I):
                    warnings.append({"code": "judgment_not_marked",
                                     "detail": "claim_ledger[%d] 标为作者判断但正文无判断措辞" % i})
            elif not keys and not has_quote:
                errors.append({"code": "claim_unsupported",
                               "detail": "claim_ledger[%d] 无引用且无证据" % i})
            else:
                supported += 1
        metrics["claims"] = len(ledger)
        metrics["claims_supported"] = supported
        metrics["author_judgments"] = judgments
    else:
        warnings.append({"code": "no_claim_ledger",
                         "detail": "未提供 claim_ledger：无法逐条复核关键论断"})

    # 5. 贡献对照
    cms = _get_std(result, fields, "contribution_map") or []
    if isinstance(cms, list):
        for i, cm in enumerate(cms):
            if not isinstance(cm, dict):
                continue
            if not (cm.get("contribution") or cm.get("text")):
                errors.append({"code": "contribution_empty",
                               "detail": "contribution_map[%d] 缺 contribution" % i})
            anchors = [cm.get("method_or_result_anchor"), cm.get("figure_or_table"),
                       cm.get("result_anchor"), cm.get("evidence")]
            if not any(anchors):
                warnings.append({"code": "contribution_no_anchor",
                                 "detail": "contribution_map[%d] 未给方法/结果/图表锚点" % i})
            if cm.get("status") in ("candidate", "scaffold"):
                warnings.append({"code": "contribution_still_candidate",
                                 "detail": "contribution_map[%d] 仍是候选，需作者确认" % i})
    metrics["contributions_mapped"] = len(cms) if isinstance(cms, list) else 0

    # 6. 相关工作分组
    groups = _get_std(result, fields, "related_work_groups") or []
    if isinstance(groups, list):
        for i, g in enumerate(groups):
            if not isinstance(g, dict):
                continue
            name = g.get("group") or g.get("name") or "group%d" % i
            members = g.get("members") or []
            if not members:
                warnings.append({"code": "group_members_empty", "detail": "%s 无成员" % name})
            for m in members:
                if str(m).lower() not in lookup["by_key"]:
                    errors.append({"code": "group_member_unknown",
                                   "detail": "%s 含文献库外成员：%s" % (name, m)})
            if not g.get("dimension"):
                warnings.append({"code": "group_no_dimension",
                                 "detail": "%s 未写比较维度" % name})
            if not (g.get("what_they_do") or g.get("limitations")
                    or g.get("relation_to_this_work")):
                warnings.append({"code": "group_not_written",
                                 "detail": "%s 仍是脚手架，未写比较/局限/与本文关系" % name})
        metrics["groups"] = len(groups)
    else:
        warnings.append({"code": "no_groups", "detail": "未提供 related_work_groups"})

    # 7. 结构与关键要素
    intro = _as_text(_get_std(result, fields, "introduction"))
    rw = _as_text(_get_std(result, fields, "related_work"))
    # 契约字段名可能不是 introduction/related_work，按标准别名取
    for f in fields:
        std = resolve_standard(f["name"])
        if std == "introduction" and isinstance(result.get(f["name"]), str):
            intro = intro or result[f["name"]]
        if std == "related_work" and isinstance(result.get(f["name"]), str):
            rw = rw or result[f["name"]]
    lang = (pack or {}).get("language") or "en"
    if intro:
        if len(intro) < (400 if lang == "zh" else 1200):
            warnings.append({"code": "intro_short",
                             "detail": "引言过短（%d 字符），难覆盖背景/空白/方法/贡献" % len(intro)})
        checks = {
            "background": r"(recent|increasing|emerged|important|challenge|近年来|日益|挑战)",
            "gap": r"(however|remains|limited|lack|fail|gap|尚未|缺乏|空白|然而)",
            "approach": r"(we (propose|introduce|present|develop)|本文|我们(提出|构建|设计))",
            "contribution": r"(contribution|we (show|demonstrate|release)|贡献|本文(表明|发布))",
        }
        for key, pat in checks.items():
            if not re.search(pat, intro, re.I):
                warnings.append({"code": "intro_missing_" + key,
                                 "detail": "引言缺少 %s 信号" % key})
        if intro.count("[") < 2 and not re.search(r"\(\w+.*\d{4}\)", intro):
            errors.append({"code": "intro_no_citations",
                           "detail": "引言没有可解析的引用标记"})
    if rw:
        if len(rw) < (300 if lang == "zh" else 800):
            warnings.append({"code": "related_work_short",
                             "detail": "相关工作过短（%d 字符）" % len(rw)})
        comp = len(re.findall(r"(however|in contrast|unlike|whereas|while|limited|"
                              r"然而|相比|不同于|局限|但)", rw, re.I))
        if comp < 2:
            warnings.append({"code": "related_work_no_comparison",
                             "detail": "相关工作缺少比较性表述，可能仍是逐篇罗列"})
        rw_keys = set()
        for r in pb.resolve_markers(rw, lookup, num_map=num_map)[0]:
            for e in r["entries"]:
                rw_keys.add(e["bibkey"])
        for g in groups if isinstance(groups, list) else []:
            if not set(g.get("members") or []) & rw_keys:
                warnings.append({"code": "group_not_cited_in_related_work",
                                 "detail": "分组“%s”的成员未在 related_work 正文出现"
                                           % (g.get("group") or g.get("name"))})
        metrics["related_work_citations"] = len(rw_keys)

    # 8. 数字一致性（只查百分比/小数/3 位以上数字，年份与引用编号除外）
    hay = " ".join([b.get("text") or "" for b in blocks])
    hay += " " + " ".join(str(e.get("raw") or "") for e in entries)
    years = {str(e.get("year")) for e in entries if e.get("year")}
    nums_bad = []
    for fname, text in _iter_text_fields(result, fields):
        for tok in re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|％|×|x\b|倍)\b|\b\d{3,}\b", text or ""):
            base = re.sub(r"[^\d.]", "", tok)
            if not base or base in years or (len(base) == 4 and base.startswith(("19", "20"))):
                continue
            if base not in hay:
                nums_bad.append({"field": fname, "number": tok})
    if nums_bad:
        for n in nums_bad[:10]:
            warnings.append({"code": "number_not_in_source",
                             "detail": "%s 中的数字 %s 未在材料中找到，需核对" % (n["field"], n["number"])})
    metrics["numbers_unverified"] = len(nums_bad)

    ok = not errors
    return {
        "ok": ok,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": pending,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "metrics": metrics,
    }


# ---------------------------------------------------------------- CLI

def _load_pack(workdir, explicit=None):
    if explicit:
        return load_json(explicit)
    if workdir:
        p = Path(workdir) / "writing_pack.json"
        if p.exists():
            return load_json(p)
    return {}


def cmd_apply(args):
    result = load_json(args.result)
    patch = load_json(args.patch)
    case = load_json(args.case) if args.case else {}
    pack = _load_pack(args.work, args.pack)
    result, pending = apply_patch(result, patch, case, pack)
    save_json(args.result, result)
    print(json.dumps({"ok": True, "status": result["status"],
                      "pending_fields": result["pending_fields"],
                      "keys": sorted(patch.keys())}, ensure_ascii=False, indent=1))
    return 0


def cmd_validate(args):
    result = load_json(args.result)
    case = load_json(args.case) if args.case else {}
    pack = _load_pack(args.work, args.pack)
    if not pack:
        # 尝试从输入目录重新摄取（只读材料，不写解析）
        inp = args.input or (str(Path(args.case).parent) if args.case else None)
        if inp and Path(inp).exists():
            pack = ingest_mod.ingest(inp, Path(args.work or "/tmp/w3-validate"),
                                     ocr_mode="off")
            pack = pb.build(pack)
    report = validate(result, case, pack)
    out = args.out or (str(Path(args.work) / "validation.json") if args.work else None)
    if out:
        save_json(out, report)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


def cmd_template(args):
    result = load_json(args.result)
    case = load_json(args.case) if args.case else {}
    pack = _load_pack(args.work, args.pack)
    spec, _ = find_contract(case)
    fields = contract_fields(spec) if spec else []
    pending = result.get("pending_details") or []
    tpl = build_answer_template(result, fields, pack, pending)
    save_json(args.out, tpl)
    print(json.dumps({"ok": True, "out": args.out, "keys": list(tpl.keys())},
                     ensure_ascii=False, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser(description="输出契约：apply / validate / template")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("apply")
    a.add_argument("--result", required=True)
    a.add_argument("--patch", required=True)
    a.add_argument("--case")
    a.add_argument("--work")
    a.add_argument("--pack")
    a.set_defaults(func=cmd_apply)
    v = sub.add_parser("validate")
    v.add_argument("--result", required=True)
    v.add_argument("--case")
    v.add_argument("--work")
    v.add_argument("--pack")
    v.add_argument("--input")
    v.add_argument("--out")
    v.set_defaults(func=cmd_validate)
    t = sub.add_parser("template")
    t.add_argument("--result", required=True)
    t.add_argument("--case")
    t.add_argument("--work")
    t.add_argument("--pack")
    t.add_argument("--out", required=True)
    t.set_defaults(func=cmd_template)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
