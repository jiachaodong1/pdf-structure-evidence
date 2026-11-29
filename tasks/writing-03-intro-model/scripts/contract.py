#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约（model-first v3）：发现字段、生成 pending 草稿、合并模型补答、校验。

原则：
- 字段名以 case.json 的 output_contract 为准，不改名；
- 只有结构字段（元数据/统计/来源/语言/样式）自动填；
- 所有语义字段（引言/相关工作/空白/贡献/账本/证据等）保持 pending，
  由 Harness 模型在 answers.json 中真实写作；
- apply 只合并模型答案，不生成任何正文；
- validate 检查引用可解析、quote 可回查、贡献可对照、分组可复核。
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import evidence_pack as ep
import pack_builder as pb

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
    "contributions": ["contributions", "contribution", "contribution_statement",
                      "contribution_bullets", "contributions_list",
                      "research_contributions", "key_contributions", "主要贡献", "贡献"],
    "claim_ledger": ["claim_ledger", "claims", "claim_evidence", "claim_source_map",
                     "claim_evidence_map", "claim_citation_map", "citation_map",
                     "citation_evidence_map", "evidence_ledger", "claim_map",
                     "论断证据表", "论断表"],
    "citations": ["citations", "citation_list", "citations_used", "cited_references",
                  "references_used", "citation_entries", "citation_coverage",
                  "reference_metadata", "引用列表", "引用"],
    "evidence": ["evidence", "source_map", "evidence_list", "source_evidence",
                 "source_trace", "fact_source_map", "supporting_evidence", "证据"],
    "related_work_groups": ["related_work_groups", "related_work_taxonomy",
                            "related_work_grouping", "literature_groups",
                            "grouped_related_work", "groups", "taxonomy", "grouping",
                            "相关工作分组", "分组"],
    "contribution_map": ["contribution_map", "contribution_evidence",
                         "contribution_evidence_map", "contribution_alignment",
                         "contribution_to_evidence", "贡献对照", "贡献映射"],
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
    "timeline": ["timeline", "chronology", "时间线", "时间轴"],
    "evidence_report": ["evidence_report", "evidence_summary", "证据包报告"],
    "review_flags": ["review_flags", "review_checklist", "人工复核项", "复核清单"],
    "title": ["title", "paper_title", "题目", "标题"],
    "authors": ["authors", "paper_authors", "作者"],
    "keywords": ["keywords", "key_words", "关键词"],
    "year": ["year", "publication_year", "年份"],
    "venue": ["venue", "journal", "publication_venue", "来源", "期刊"],
    "doi": ["doi", "DOI", "数字对象标识"],
}

# 始终要求模型写作的附加字段（即使契约没写）：证据链是交付要求的一部分
MANDATORY_EXTRA = ("claim_ledger", "evidence")

# compose.py 从正文引用派生；模型可留空
DERIVED_FIELDS = ("citations", "bibliography")

PLACEHOLDER_RE = re.compile(
    r"(__FILL__|__TODO__|\{value\}|\bTODO\b|\bTBD\b|\bXXX\b|待补答|待填写|PLACEHOLDER)",
    re.I)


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


def _uncertainty(pack):
    out = list(pack.get("warnings") or [])
    notes = [
        "model-first v3：run_case.py 只抽取证据与字段要求，正文由 Harness 模型在 "
        "answers.json 中写作；未填写语义字段时 status=partial。",
        "引用只来自输入文献库；未联网核验 DOI/文献存在性。",
        "作者判断必须在 claim_ledger 中标注 status=author_judgment。",
    ]
    for n in notes:
        if n not in out:
            out.append(n)
    return out


def _evidence_report(pack, evidence):
    cov = pack.get("coverage") or {}
    return {
        "mode": "model_first_evidence_pack",
        "library_entries": len(pack.get("bibliography") or []),
        "source_facts": len(pack.get("source_facts") or []),
        "groups": len(pack.get("related_work_groups") or []),
        "evidence_items": len(evidence.get("evidence_index") or []),
        "semantic_fields_pending": list(ep.SEMANTIC_FIELDS),
        "coverage": cov,
        "rule": "脚本不生成正文；语义字段必须由模型写作，引用/证据可回查。",
    }


def _review_flags(pack, evidence):
    flags = []
    if not (pack.get("bibliography") or []):
        flags.append({"field": "citations", "severity": "warn",
                      "reason": "输入未发现文献库条目",
                      "action": "正文不得虚构引用；在 uncertainty 说明文献库缺失"})
    if not (pack.get("source_facts") or []):
        flags.append({"field": "introduction", "severity": "warn",
                      "reason": "未抽取到可用事实句（可能为空材料或扫描件）",
                      "action": "先确认材料可读；无法写作时 status=partial 并说明"})
    if not (evidence.get("groups") or []):
        flags.append({"field": "related_work", "severity": "warn",
                      "reason": "未形成相关工作分组候选",
                      "action": "模型按文献主题自行分组，不得逐篇罗列"})
    if (pack.get("coverage") or {}).get("metadata_incomplete"):
        incomplete = []
        for x in (pack["coverage"]["metadata_incomplete"])[:10]:
            if isinstance(x, dict):
                incomplete.append(str(x.get("bibkey") or x.get("key") or x.get("title") or x))
            else:
                incomplete.append(str(x))
        flags.append({"field": "citations", "severity": "warn",
                      "reason": "部分文献元数据不完整：%s" % ", ".join(incomplete),
                      "action": "缺失字段留空并在 uncertainty 说明，不补造"})
    return flags


def _semantic_seed(std):
    if std in ep.LIST_FIELDS:
        return []
    return ""


def _structural_value(std, pack, evidence):
    if std == "paper_metadata":
        return _paper_metadata(pack)
    if std == "abstract":
        return (pack.get("paper") or {}).get("abstract") or ""
    if std == "outline":
        return (pack.get("outline") or {}).get("items") or []
    if std == "input_stats":
        return _input_stats(pack)
    if std == "sources":
        return _sources(pack)
    if std == "language":
        return pack.get("language") or "en"
    if std == "citation_style":
        return pack.get("style") or "ieee"
    if std == "evidence_report":
        return _evidence_report(pack, evidence)
    if std == "uncertainty":
        return _uncertainty(pack)
    if std == "review_flags":
        return _review_flags(pack, evidence)
    if std == "writing_report":
        return ""
    if std == "title":
        return (pack.get("paper") or {}).get("title") or ""
    if std == "authors":
        return (pack.get("paper") or {}).get("authors") or []
    if std == "keywords":
        return (pack.get("paper") or {}).get("keywords") or []
    if std == "year":
        return (pack.get("paper") or {}).get("year")
    if std == "venue":
        return (pack.get("paper") or {}).get("venue") or ""
    if std == "doi":
        return (pack.get("paper") or {}).get("doi") or ""
    return None


def build_result(case, pack, evidence, case_path=None):
    spec, cpath = find_contract(case or {})
    fields = contract_fields(spec) if spec else []
    if not fields:
        fields = [{"name": n, "description": ""} for n in (
            "introduction", "related_work", "research_gap", "contributions",
            "citations", "evidence")]
    result = {"case_id": case_id_of(case, case_path)}
    pending = []
    required_stds = set()

    for f in fields:
        name = f["name"]
        std = resolve_standard(name)
        if std and std in ep.STRUCTURAL_FIELDS:
            val = _structural_value(std, pack, evidence)
            result[name] = "" if val is None else val
            continue
        if std:
            result[name] = _semantic_seed(std)
            required_stds.add(std)
            pending.append({"field": name, "standard": std,
                            "reason": "语义字段待模型写作（model-first）"})
        else:
            result[name] = ""
            pending.append({"field": name, "standard": "",
                            "reason": "契约自定义字段：需模型按字段说明写作"})

    # 附加语义字段：即契约未写也保留结构，便于证据链复核
    for std in ep.SEMANTIC_FIELDS:
        if not any(resolve_standard(f["name"]) == std for f in fields):
            result.setdefault(std, _semantic_seed(std))

    # 强制证据链字段
    for std in MANDATORY_EXTRA:
        if not any(resolve_standard(f["name"]) == std for f in fields):
            required_stds.add(std)
            pending.append({"field": std, "standard": std,
                            "reason": "交付要求：必须由模型提供 %s" % std})

    result.setdefault("evidence_report", _evidence_report(pack, evidence))
    result.setdefault("review_flags", _review_flags(pack, evidence))
    result["status"] = "success" if not pending else "partial"
    result["pending_fields"] = [p["field"] for p in pending]
    result["pending_details"] = pending
    result["uncertainty"] = _uncertainty(pack)
    result["sources"] = _sources(pack)
    result["change_log"] = [{
        "action": "evidence_pack", "tool": "run_case.py",
        "note": "model-first：仅抽取结构与证据；语义字段 pending，等待 answers.json",
    }]
    return result, fields, cpath, pending


def build_answer_template(result, fields, pack, evidence, pending):
    return ep.build_answers_template(evidence)


def _field_map(fields):
    return {f["name"]: resolve_standard(f["name"]) for f in fields}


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


def _unwrap_answer(val):
    """兼容模板形态 {_status, _requirements, ..., value: ...}。"""
    if isinstance(val, dict) and "value" in val:
        extra = [k for k in val if k != "value" and not k.startswith("_")]
        if not extra:
            return val.get("value")
    return val


def apply_patch(result, patch, case=None, pack=None):
    spec, _ = find_contract(case or {})
    fields = contract_fields(spec) if spec else []
    fmap = _field_map(fields)
    by_std = {}
    for name, std in fmap.items():
        if std and std not in by_std:
            by_std[std] = name
    changed = []
    for key, raw_val in (patch or {}).items():
        if key.startswith("_"):
            continue
        val = _unwrap_answer(raw_val)
        std_key = resolve_standard(key)
        if key in fmap:
            std_key = fmap[key]
        targets = [n for n, s in fmap.items() if s and s == std_key] if std_key else []
        fallback = key if key in fmap else by_std.get(std_key, key)
        if fallback not in targets:
            targets.append(fallback)
        for target in targets:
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

    # 重新计算 pending：契约语义字段 + 强制证据链字段
    required_names = []
    for f in fields:
        std = resolve_standard(f["name"])
        if std and std in ep.STRUCTURAL_FIELDS:
            continue
        required_names.append((f["name"], std or ""))
    for std in MANDATORY_EXTRA:
        if std not in [s for _, s in required_names]:
            required_names.append((std, std))

    pending = []
    derived = []
    # 正文中是否已有可解析引用标记（决定 citations/bibliography 是否可由 compose 派生）
    prose_has_marker = False
    if pack:
        lookup = pb.make_lookup(pack.get("bibliography") or [])
        for f in fields:
            if resolve_standard(f["name"]) in ("introduction", "related_work",
                                               "background", "research_gap"):
                text = _as_text(result.get(f["name"]))
                if text and pb.resolve_markers(text, lookup)[0]:
                    prose_has_marker = True
                    break
    for name, std in required_names:
        val = result.get(name)
        if std in DERIVED_FIELDS and _is_empty(val) and prose_has_marker:
            derived.append({"field": name, "standard": std,
                            "reason": "由 compose.py 从正文引用派生"})
            continue
        if _is_empty(val) or _has_scaffold(val):
            pending.append({"field": name, "standard": std,
                            "reason": "仍为空或仍是脚手架，需模型写作"})
        elif isinstance(val, str) and PLACEHOLDER_RE.search(val):
            pending.append({"field": name, "standard": std, "reason": "含占位符"})

    result["pending_fields"] = [p["field"] for p in pending]
    result["pending_details"] = pending
    if derived:
        result["derived_pending"] = derived
    else:
        result.pop("derived_pending", None)
    explicit = str((patch or {}).get("status") or "").strip().lower()
    if explicit in ("undetermined", "refused", "failed"):
        result["status"] = explicit
    elif pending:
        result["status"] = "partial"
    elif explicit == "partial":
        result["status"] = "partial"
    else:
        result["status"] = "success"
    result.setdefault("change_log", []).append({
        "action": "apply_answers", "keys": changed,
        "mode": "model_written",
        "note": "合并模型 answers.json；pending=%d；未生成任何正文" % len(pending),
    })
    return result, pending


# ---------------------------------------------------------------- 校验

def _as_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(_as_text(x) for x in value)
    if isinstance(value, dict):
        for k in ("text", "content", "contribution", "paragraph", "value", "claim"):
            if isinstance(value.get(k), str):
                return value[k]
        return " ".join(_as_text(v) for v in value.values())
    return ""


def _get_std(result, fields, std, default=None):
    for f in fields:
        if resolve_standard(f["name"]) == std:
            val = result.get(f["name"])
            if not _is_empty(val):
                return val
    return result.get(std, default)


def _iter_text_fields(result, fields):
    prose_std = {"introduction", "related_work", "background", "research_gap",
                 "contributions"}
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
    known = {x[0] for x in out}
    skip_std = {"bibliography", "paper_metadata", "sources", "evidence",
                "citations", "input_stats", "uncertainty", "status", "outline",
                "evidence_report", "review_flags"}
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


def _check_quote(quote, bid, doc_id, blocks, block_by_id, doc_text, entries):
    """返回 (ok, locator_warning)；quote 必须能在材料或文献 raw 中找到。"""
    if not quote:
        return False, "缺 quote"
    if bid and bid in block_by_id:
        if _quote_in(block_by_id[bid].get("text") or "", quote):
            return True, ""
        ok, _ = _check_quote(quote, None, doc_id, blocks, block_by_id, doc_text, entries)
        if ok:
            return True, "定位不符：quote 可回查但不在 block %s" % bid
        return False, "quote 不在 block %s 中，且全文未找到" % bid
    hay = " ".join(doc_text.get(doc_id, [])) if doc_id else \
        " ".join(" ".join(v) for v in doc_text.values())
    if _quote_in(hay, quote):
        return True, ""
    for e in entries:
        if _quote_in(e.get("raw") or "", quote) or _quote_in(e.get("ref_quote") or "", quote):
            return True, ""
    return False, "quote 在材料与文献库中均未找到"


def validate(result, case=None, pack=None, workdir=None):
    spec, _ = find_contract(case or {})
    fields = contract_fields(spec) if spec else []
    if not fields and workdir:
        cf = Path(workdir) / "contract_fields.json"
        if cf.exists():
            fields = load_json(str(cf))
    if not fields and result:
        # 无契约时按标准核心字段校验
        fields = [{"name": n, "description": ""} for n in (
            "introduction", "related_work", "research_gap", "contributions",
            "citations", "evidence")]
    errors, warnings, metrics = [], [], {}
    pending = result.get("pending_fields") or []

    # 1. 契约字段与状态
    for f in fields:
        name = f["name"]
        std = resolve_standard(name)
        if name not in result:
            errors.append({"code": "missing_field", "field": name,
                           "detail": "result.json 缺少契约字段"})
        elif _is_empty(result.get(name)):
            if std in ep.STRUCTURAL_FIELDS:
                warnings.append({"code": "structural_field_empty", "field": name,
                                 "detail": "结构字段无材料值；不补造，需作者确认"})
            else:
                errors.append({"code": "empty_field", "field": name,
                               "detail": "契约字段为空；语义字段必须由模型写作"})
    for std in MANDATORY_EXTRA:
        val = _get_std(result, fields, std)
        if _is_empty(val):
            errors.append({"code": "empty_field", "field": std,
                           "detail": "%s 为空：必须由模型写作（含契约别名）" % std})
    if pending and str(result.get("status")) == "success":
        errors.append({"code": "status_mismatch",
                       "detail": "仍有 pending_fields 但 status=success"})
    if not pending and str(result.get("status")) == "partial":
        warnings.append({"code": "status_partial", "detail": "字段已齐但 status 仍为 partial"})
    for name, val in result.items():
        if isinstance(val, str) and PLACEHOLDER_RE.search(val):
            errors.append({"code": "placeholder", "field": name,
                           "detail": "含 TODO/__FILL__ 等占位符"})

    # 2. 引用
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
            unresolved_all.append({"field": fname, "marker": u["marker"],
                                   "reason": u["reason"]})
    for u in unresolved_all[:30]:
        errors.append({"code": "unresolved_citation", "field": u["field"],
                       "detail": "%s：%s" % (u["marker"], u["reason"])})
    for k in sorted(used_keys - cite_keys):
        warnings.append({"code": "citation_not_listed",
                         "detail": "正文使用但 citations 未列：%s（compose.py 可补齐）" % k})
    metrics["citations_used"] = len(used_keys)
    metrics["citations_listed"] = len(cite_keys)
    metrics["library_entries"] = len(entries)

    # 3. 证据回查（result.evidence / claim_ledger / gap_derivation / contributions）
    blocks = (pack or {}).get("blocks") or []
    block_by_id = {b.get("id"): b for b in blocks}
    doc_text = {}
    for b in blocks:
        doc_text.setdefault(b.get("doc_id"), []).append(b.get("text") or "")

    def check_quote(quote, bid=None, doc_id=None):
        return _check_quote(quote, bid, doc_id, blocks, block_by_id, doc_text, entries)

    evidence = _get_std(result, fields, "evidence") or []
    ev_ok, ev_bad = 0, 0
    for i, ev in enumerate(evidence):
        if not isinstance(ev, dict):
            continue
        quote = ev.get("quote") or ""
        if not quote:
            ev_bad += 1
            errors.append({"code": "evidence_no_quote", "detail": "evidence[%d] 缺 quote" % i})
            continue
        ok, note = check_quote(quote, ev.get("block_id"), ev.get("doc_id"))
        if ok:
            ev_ok += 1
            if note:
                warnings.append({"code": "block_locator_incorrect", "evidence": i,
                                 "detail": note})
        else:
            ev_bad += 1
            errors.append({"code": "quote_not_found", "evidence": i,
                           "detail": "evidence[%d]：%s：%s" % (i, note, quote[:80])})
    metrics["evidence_checked"] = len(evidence)
    metrics["evidence_verified"] = ev_ok
    metrics["evidence_failed"] = ev_bad

    # 4. claim ledger
    ledger = _get_std(result, fields, "claim_ledger") or []
    supported, judgments = 0, 0
    if isinstance(ledger, list) and ledger:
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
                if not re.search(r"(we (argue|believe|hypothesi|conjecture|posit|suggest)|"
                                 r"我们(认为|判断|推测|主张)|作者判断|our (view|judgment))",
                                 claim, re.I):
                    warnings.append({"code": "judgment_not_marked",
                                     "detail": "claim_ledger[%d] 标为作者判断但无判断措辞" % i})
            elif not keys and not has_quote:
                errors.append({"code": "claim_unsupported",
                               "detail": "claim_ledger[%d] 无引用且无证据" % i})
            else:
                supported += 1
            for j, ev in enumerate(cl.get("evidence") or []):
                if isinstance(ev, dict) and ev.get("quote"):
                    ok, note = check_quote(ev["quote"], ev.get("block_id"), ev.get("doc_id"))
                    if not ok:
                        errors.append({"code": "quote_not_found",
                                       "detail": "claim_ledger[%d].evidence[%d]：%s"
                                                 % (i, j, note)})
    else:
        warnings.append({"code": "no_claim_ledger",
                         "detail": "未提供 claim_ledger：无法逐条复核关键论断"})
    metrics["claims"] = len(ledger) if isinstance(ledger, list) else 0
    metrics["claims_supported"] = supported
    metrics["author_judgments"] = judgments

    # 5. 空白推导
    gaps = _get_std(result, fields, "gap_derivation") or []
    if isinstance(gaps, list) and gaps:
        for i, g in enumerate(gaps):
            if not isinstance(g, dict):
                continue
            if not (g.get("gap") or g.get("text")):
                errors.append({"code": "gap_empty", "detail": "gap_derivation[%d] 缺 gap" % i})
            for k in (g.get("supporting_works") or []):
                if str(k).lower() not in lookup["by_key"]:
                    errors.append({"code": "gap_work_unknown",
                                   "detail": "gap_derivation[%d] supporting_works 含文献库外条目：%s"
                                             % (i, k)})
            if g.get("status") != "author_judgment" and not (g.get("supporting_works") or []):
                warnings.append({"code": "gap_without_support",
                                 "detail": "gap_derivation[%d] 无 supporting_works 且未标作者判断" % i})
            for j, ev in enumerate(g.get("evidence") or []):
                if isinstance(ev, dict) and ev.get("quote"):
                    ok, note = check_quote(ev["quote"], ev.get("block_id"), ev.get("doc_id"))
                    if not ok:
                        errors.append({"code": "quote_not_found",
                                       "detail": "gap_derivation[%d].evidence[%d]：%s"
                                                 % (i, j, note)})
    metrics["gaps"] = len(gaps) if isinstance(gaps, list) else 0

    # 6. 贡献与对照
    contributions = _get_std(result, fields, "contributions") or []
    cont_ids = set()
    if isinstance(contributions, list):
        for i, c in enumerate(contributions):
            if isinstance(c, dict):
                cid = c.get("id") or c.get("contribution_id") or "C%d" % (i + 1)
                cont_ids.add(cid)
                if not (c.get("text") or c.get("contribution")):
                    errors.append({"code": "contribution_empty",
                                   "detail": "contributions[%d] 缺 text" % i})
                aq = c.get("anchor_quote") or ""
                if aq:
                    ok, note = check_quote(aq, c.get("block_id") or c.get("anchor"),
                                           c.get("doc_id"))
                    if not ok:
                        errors.append({"code": "quote_not_found",
                                       "detail": "contributions[%d].anchor_quote：%s"
                                                 % (i, note)})
                if not (c.get("anchor") or c.get("block_id")):
                    warnings.append({"code": "contribution_no_anchor",
                                     "detail": "contributions[%d] 未给方法/结果/图表锚点" % i})
            elif isinstance(c, str):
                cont_ids.add("C%d" % (i + 1))

    cms = _get_std(result, fields, "contribution_map") or []
    if isinstance(cms, list):
        for i, cm in enumerate(cms):
            if not isinstance(cm, dict):
                continue
            if not (cm.get("contribution") or cm.get("text")):
                errors.append({"code": "contribution_empty",
                               "detail": "contribution_map[%d] 缺 contribution" % i})
            cid = cm.get("contribution_id") or cm.get("id")
            if cid and cont_ids and cid not in cont_ids:
                warnings.append({"code": "contribution_id_not_found",
                                 "detail": "contribution_map[%d] 的 %s 不在 contributions 中"
                                           % (i, cid)})
            anchors = [cm.get("method_or_result_anchor"), cm.get("figure_or_table"),
                       cm.get("result_anchor")]
            if not any(anchors):
                warnings.append({"code": "contribution_no_anchor",
                                 "detail": "contribution_map[%d] 未给方法/结果/图表锚点" % i})
            aq = cm.get("anchor_quote") or ""
            if aq:
                ok, note = check_quote(aq, cm.get("block_id") or
                                       cm.get("method_or_result_anchor"),
                                       cm.get("doc_id"))
                if not ok:
                    errors.append({"code": "quote_not_found",
                                   "detail": "contribution_map[%d].anchor_quote：%s"
                                             % (i, note)})
            if cm.get("status") in ("candidate", "scaffold"):
                warnings.append({"code": "contribution_still_candidate",
                                 "detail": "contribution_map[%d] 仍是候选，需作者确认" % i})
    metrics["contributions_mapped"] = len(cms) if isinstance(cms, list) else 0
    metrics["contributions"] = len(contributions) if isinstance(contributions, list) else 0

    # 7. 相关工作分组
    groups = _get_std(result, fields, "related_work_groups") or []
    if isinstance(groups, list) and groups:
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
                    or g.get("conditions_or_limits")
                    or g.get("relation_to_this_work")):
                warnings.append({"code": "group_not_written",
                                 "detail": "%s 仍是脚手架，未写比较/局限/与本文关系" % name})
        metrics["groups"] = len(groups)
    else:
        warnings.append({"code": "no_groups", "detail": "未提供 related_work_groups"})

    # 8. 结构要素与引用覆盖
    intro = _as_text(_get_std(result, fields, "introduction"))
    rw = _as_text(_get_std(result, fields, "related_work"))
    lang = (pack or {}).get("language") or "en"
    if intro:
        if len(intro) < (400 if lang == "zh" else 1200):
            warnings.append({"code": "intro_short",
                             "detail": "引言过短（%d 字符），难覆盖背景/空白/方法/贡献" % len(intro)})
        checks = {
            "background": r"(recent|increasing|emerged|important|challenge|bottleneck|"
                          r"remain|main carrier|fundamental|近年来|日益|挑战|领域|瓶颈|"
                          r"载体|依赖|表明|背景)",
            "gap": r"(however|remains|limited|lack|fail|gap|尚未|缺乏|空白|然而|"
                   r"限制|无法|不足|难题|缺失)",
            "approach": r"(we (propose|introduce|present|develop|build)|本文|我们(提出|构建|设计))",
            "contribution": r"(contribution|we (show|demonstrate|release)|贡献|本文(表明|发布))",
        }
        for key, pat in checks.items():
            if not re.search(pat, intro, re.I):
                warnings.append({"code": "intro_missing_" + key,
                                 "detail": "引言缺少 %s 信号" % key})
        intro_res = pb.resolve_markers(intro, lookup, num_map=num_map)[0]
        if not intro_res and not re.search(r"\(\w+.*\d{4}\)", intro):
            errors.append({"code": "intro_no_citations",
                           "detail": "引言没有可解析的引用标记"})
        metrics["intro_citation_markers"] = len(intro_res)
    if rw:
        if len(rw) < (300 if lang == "zh" else 800):
            warnings.append({"code": "related_work_short",
                             "detail": "相关工作过短（%d 字符）" % len(rw)})
        comp = len(re.findall(r"(however|in contrast|unlike|whereas|while|limited|"
                              r"limitation|but|differs?|rather than|instead of|"
                              r"relative to|compared with|"
                              r"然而|相比|不同于|局限|但|相比之下|区别)", rw, re.I))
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

    # 9. 数字一致性（只查百分比/小数/3 位以上数字，年份与引用编号除外）
    hay = " ".join([b.get("text") or "" for b in blocks])
    hay += " " + " ".join(
        " ".join(str(e.get(k) or "") for k in
                 ("raw", "title", "journal", "venue", "doi", "pages", "volume"))
        for e in entries)
    years = {str(e.get("year")) for e in entries if e.get("year")}
    nums_bad = []
    scan = list(_iter_text_fields(result, fields))
    for cl in ledger if isinstance(ledger, list) else []:
        if isinstance(cl, dict):
            scan.append(("claim_ledger", cl.get("claim") or ""))
    for c in contributions if isinstance(contributions, list) else []:
        if isinstance(c, dict):
            scan.append(("contributions", c.get("text") or ""))
    for fname, text in scan:
        for tok in re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|％|×|x\b|倍)\b|\b\d{3,}\b", text or ""):
            base = re.sub(r"[^\d.]", "", tok)
            if not base or base in years or (len(base) == 4 and base.startswith(("19", "20"))):
                continue
            if base not in hay:
                nums_bad.append({"field": fname, "number": tok})
    if nums_bad:
        for n in nums_bad[:10]:
            warnings.append({"code": "number_not_in_source",
                             "detail": "%s 中的数字 %s 未在材料中找到，需核对"
                                       % (n["field"], n["number"])})
    metrics["numbers_unverified"] = len(nums_bad)

    # 10. model-first 完整性
    written = 0
    for std in ep.SEMANTIC_FIELDS:
        val = _get_std(result, fields, std)
        if not _is_empty(val):
            written += 1
    metrics["semantic_fields_written"] = written
    metrics["model_first"] = True
    if written < 8:
        warnings.append({"code": "few_semantic_fields",
                         "detail": "仅 %d 个语义字段有内容；任务四要素可能不完整" % written})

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
        "mode": "model_first_v3",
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
                      "keys": sorted(k for k in patch.keys() if not k.startswith("_"))},
                     ensure_ascii=False, indent=1))
    return 0


def cmd_validate(args):
    result = load_json(args.result)
    case = load_json(args.case) if args.case else {}
    pack = _load_pack(args.work, args.pack)
    if not pack:
        inp = args.input or (str(Path(args.case).parent) if args.case else None)
        if inp and Path(inp).exists():
            import ingest as ingest_mod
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
    pack = _load_pack(args.work, args.pack)
    ev = load_json(args.evidence) if args.evidence else {}
    if not ev and args.work and (Path(args.work) / "evidence_pack.json").exists():
        ev = load_json(str(Path(args.work) / "evidence_pack.json"))
    tpl = ep.build_answers_template(ev)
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
    t.add_argument("--evidence")
    t.add_argument("--out", required=True)
    t.set_defaults(func=cmd_template)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
