#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约适配器（v2）：发现 case.json 里的 output_contract，按字段生成结果，
支持自动填充、补丁合并与校验。

v2 相对 v1 的变化：
1. 契约字段别名大幅扩展，并增加关键词模糊映射：常见引用管理字段
   （formatted_references/citation_issues/citation_map/in_text_citations/
   dedup_report/style_used/manuscript/verification_notes/deduplication_decision/
   renumbering_proposal）在不同题目里的命名差异都能自动落到标准字段。
2. 所有可从材料确定性得出的字段自动填满；只有真正无法从材料推导的字段才 pending。
3. dedup_report 单文档时返回对象（多文档才返回列表），减少无意义嵌套。
4. evidence 记录带 source_file；validate 支持在原始文献库文件（BibTeX/RIS/
   EndNote/manuscript）中回查 quote，并检查引用字段的内部一致性。
5. 占位符、空字段、状态、证据回查、引用索引一致性统一校验。
"""

import argparse
import datetime
import glob
import json
import re
import sys
from pathlib import Path

TOOL_VERSION = "2.0.0"
STATUS_VALUES = {"success", "partial", "undetermined", "refused", "failed"}

CONTRACT_KEYS = [
    "output_contract", "outputContract", "output_schema", "outputSchema",
    "required_outputs", "requiredOutputs", "deliverables", "result_schema",
    "resultSchema", "outputs",
]

DEFAULT_FIELDS = [
    "formatted_references", "citation_issues", "citation_map",
    "in_text_citations", "dedup_report", "style_used", "manuscript",
    "verification_notes", "deduplication_decision", "references", "evidence",
]

# 这些字段为空表示“材料中确实没有”，不是待补答；但要在 uncertainty 里说明
STRUCTURAL_EMPTY_OK = {"tables", "figures", "formulas", "references", "keywords",
                       "citation_issues", "in_text_citations", "citation_map",
                       "dedup_report", "formatted_references", "renumbering_proposal",
                       "manual_review_items", "data_gaps", "uncertainty", "sources"}

# 字段别名（按优先级从高到低匹配；长别名优先）
ALIASES = [
    ("sections", ["table_of_contents", "tableofcontents", "toc", "outline",
                  "section_hierarchy", "sectionhierarchy", "sections", "headings",
                  "section_list", "structure", "章节", "章节结构", "目录"]),
    ("full_text", ["full_text_with_pages", "fulltextwithpages", "full_text",
                   "fulltext", "plain_text", "plaintext", "reading_order",
                   "readingorder", "markdown", "body_text", "bodytext", "content",
                   "全文", "正文"]),
    ("title", ["paper_title", "document_title", "papertitle", "title", "标题", "题目"]),
    ("authors", ["author_list", "authors_list", "authorlist", "authors",
                 "author", "作者"]),
    ("affiliations", ["affiliations", "affiliation", "institutions",
                      "institution", "单位", "机构"]),
    ("abstract", ["abstract_text", "abstracttext", "abstract", "summary", "摘要"]),
    ("keywords", ["keywords", "keyword", "关键词", "关键字"]),
    ("tables", ["tables", "table_list", "tablelist", "table_markdown",
                "tablemarkdown", "表格"]),
    ("figures", ["figures", "figure_list", "figurelist", "figure_captions",
                 "figurecaptions", "图", "图注"]),
    ("formulas", ["formulas", "equations", "equation_list", "formula_list",
                  "公式"]),
    ("formatted_references",
     ["formatted_references", "formatted_reference_list",
      "formatted_references_list", "formatted_bibliography",
      "bibliography_formatted", "reference_list_formatted",
      "references_formatted", "reference_formatting", "reference_entries",
      "bibliography_entries", "format_converted_references",
      "converted_references", "reference_list_converted",
      "格式化参考文献", "格式化文献表", "参考文献表",
      "规范文献表", "文献表格式化", "目标文献表", "转换后文献表"]),
    ("deduplication_decision",
     ["deduplication_decision", "deduplication_decisions", "dedup_decision",
      "merge_decision", "merge_decisions", "duplicate_decision",
      "duplicate_resolution", "merge_resolution", "dedup_resolution",
      "去重决策", "合并决策", "归并决策", "去重判定", "去重处理"]),
    ("verification_notes", ["verification_notes", "verification_report",
                            "doi_check_notes", "doi_verification_notes",
                            "doi_check", "doi_checks", "doi_validation",
                            "doi_note", "doi_notes", "doi_verification",
                            "source_verification", "reference_verification",
                            "verification", "核验说明", "核验记录",
                            "doi核验", "doi 核验", "来源核验", "文献核验",
                            "真实性核验", "核实说明"]),
    ("citation_issues", ["citation_issues", "citation_issue_list",
                         "consistency_issues", "consistency_report",
                         "consistency_check", "citation_problems",
                         "citation_errors", "issues_found", "issue_list",
                         "problems", "问题清单", "一致性问题", "引用问题",
                         "引用核查", "校验结果", "一致性核查"]),
    ("in_text_citations",
     ["in_text_citations", "intext_citations", "in_text_citation",
      "text_citations", "citation_markers", "citation_marker",
      "citation_instances", "citations_in_text", "intext_markers",
      "body_citations", "citation_insertions", "inserted_citations",
      "citation_placements", "citation_positions", "正文引用", "文中引用",
      "引用标记", "引用位置", "引用插入", "引用位置建议"]),
    ("citation_map", ["citation_map", "citation_mapping", "citation_matches",
                      "citation_match", "cite_map", "claim_citation_map",
                      "claim_source_map", "sentence_citation_map",
                      "reference_mapping", "citation_correspondence",
                      "引用映射", "引用对应表", "正文文献对应", "论断引用对应"]),
    ("dedup_report", ["dedup_report", "deduplication_report", "merge_report",
                      "merge_log", "duplicate_report", "duplicates_report",
                      "deduplicated_entries", "duplicate_entries",
                      "merged_entries", "去重报告", "去重结果", "重复文献报告",
                      "合并报告", "合并记录"]),
    ("renumbering_proposal",
     ["renumbering_proposal", "renumbering", "renumbered_mapping",
      "numbering_updates", "numbering_changes", "numbering_proposal",
      "编号更新", "重编号", "编号重排", "重新编号"]),
    ("manual_review_items",
     ["manual_review_items", "manual_review", "human_review_items",
      "review_items", "needs_review", "人工确认项", "人工复核项", "待确认项"]),
    ("change_summary",
     ["change_summary", "changes", "change_log", "modification_records",
      "modifications", "revision_log", "edit_log", "改动记录", "修改记录",
      "变更记录", "改动说明"]),
    ("data_gaps",
     ["data_gaps", "data_gap", "gaps", "missing_materials", "limitations",
      "limitations_and_gaps", "材料缺口", "数据缺口", "限制与缺口"]),
    ("sources",
     ["sources", "source_files", "input_sources", "source_provenance",
      "来源文件", "输入来源", "数据来源"]),
    ("uncertainty",
     ["uncertainty", "uncertainties", "uncertainty_notes", "caveats",
      "不确定性", "不确定项", "局限说明"]),
    ("citation_summary", ["citation_summary", "citation_statistics",
                          "citation_stats", "citation_overview",
                          "summary_of_citations", "引用概况", "引用统计",
                          "引用汇总"]),
    ("manuscript", ["manuscript", "manuscript_with_citations",
                    "annotated_manuscript", "converted_manuscript",
                    "edited_manuscript", "updated_manuscript",
                    "revised_manuscript", "corrected_manuscript",
                    "final_manuscript", "edited_document", "updated_draft",
                    "稿件", "修改稿", "修订稿", "定稿", "可编辑稿件"]),
    ("style_used", ["style_used", "citation_style", "target_style",
                    "reference_style", "citation_format", "target_format",
                    "output_style", "reference_format", "style_name",
                    "引用样式", "参考文献格式", "格式规范", "目标样式",
                    "目标格式", "样式"]),
    ("references", ["references", "bibliography", "reference_list",
                    "referencelist", "reference_records", "parsed_references",
                    "reference_metadata", "citations", "参考文献", "文献记录",
                    "文献元数据"]),
    ("page_count", ["page_count", "pagecount", "num_pages", "numpages",
                    "pages", "页数"]),
    ("metadata", ["metadata", "meta", "元数据"]),
    ("doi", ["doi", "dois", "doi_list", "doilist"]),
    ("evidence", ["evidence", "证据列表", "证据"]),
    ("status", ["status", "运行状态"]),
]

# 关键词模糊映射：别名没命中时兜底（正则，按优先级从高到低）
FUZZY_RULES = [
    ("deduplication_decision",
     r"(dedup|duplicate|merge|去重|重复|合并|归并).*(decision|judg|判|决)|"
     r"(decision|judg|判|决).*(dedup|duplicate|merge|去重|合并)"),
    ("verification_notes", r"verif|doi.?check|来源核验|核实|核验|真实性"),
    ("renumbering_proposal", r"renumber|numbering|编号|重排"),
    ("formatted_references",
     r"(formatted|format|converted|convert|target|格式化|转换|目标).*"
     r"(reference|bibliograph|文献)|"
     r"(reference|bibliograph|文献).*"
     r"(format|converted|convert|target|格式化|转换|output|目标)"),
    ("citation_issues",
     r"(issue|problem|consisten|error|问题|一致|核查|校验|错误)"),
    ("in_text_citations",
     r"(in.?text|正文|文中).*(citation|引用)|(citation|引用).*(marker|标记|位置)"),
    ("citation_map", r"(map|match|correspond|映射|对应|claim)"),
    ("dedup_report", r"(dedup|duplicate|merge|去重|重复|合并)"),
    ("citation_summary", r"(summary|statistic|count|概况|统计|数量)"),
    ("manuscript", r"(manuscript|draft|revised|edited|稿件|修改稿|定稿|版本)"),
    ("style_used", r"(style|format|样式|格式|规范)"),
]


def _norm_key(name):
    """字段名归一化：小写、空格/连字符转下划线。"""
    return re.sub(r"[\s\-]+", "_", str(name).strip().lower())


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def find_case_file(input_dir):
    """在输入目录中寻找 case.json（大小写兼容）。"""
    input_dir = Path(input_dir)
    for name in ("case.json", "Case.json", "CASE.json"):
        p = input_dir / name
        if p.exists():
            return p
    matches = sorted(glob.glob(str(input_dir / "*.json")))
    case_hints = tuple(CONTRACT_KEYS) + ("case_id", "caseId", "input_files",
                                         "inputFiles", "task", "materials")
    for m in matches:
        try:
            d = load_json(m)
        except Exception:
            continue
        if isinstance(d, dict) and any(k in d for k in case_hints):
            return Path(m)
    return None


def find_contract(obj, path=""):
    """递归查找输出契约；返回 (spec, path, key)。"""
    if isinstance(obj, dict):
        for key in CONTRACT_KEYS:
            if key in obj and obj[key]:
                return obj[key], path + "/" + key, key
        for key, val in obj.items():
            found = find_contract(val, path + "/" + str(key))
            if found[0] is not None:
                return found
    elif isinstance(obj, list):
        for i, val in enumerate(obj):
            found = find_contract(val, path + "/%d" % i)
            if found[0] is not None:
                return found
    return None, path, None


def find_contract_in_text(text):
    """从 task.md 等文本中提取 output_contract（JSON 代码块/内嵌 JSON）。

    某些评测把契约只写在题面里而不是 case.json；此函数作为兜底。
    """
    if not text:
        return None, None, None
    decoder = json.JSONDecoder()
    for m in re.finditer(r"\{", text or ""):
        try:
            obj, _ = decoder.raw_decode(text[m.start():])
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        spec, path, key = find_contract(obj)
        if spec is not None:
            return spec, "task.md" + path, key
    return None, None, None


def contract_fields(spec):
    """把契约 spec 解析成 [{name, description, type}]。"""
    fields = []
    if spec is None:
        return fields
    if isinstance(spec, str):
        text = spec.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                return contract_fields(json.loads(text))
            except Exception:
                pass
        for line in text.splitlines():
            m = re.match(r"^\s*[-*]?\s*([A-Za-z_一-鿿][\w一-鿿]*)\s*[:：]\s*(.+)$",
                         line)
            if m:
                fields.append({"name": m.group(1),
                               "description": m.group(2).strip(),
                               "type": None})
        return fields
    if isinstance(spec, dict):
        for wrapper in ("fields", "properties", "required", "items"):
            if wrapper in spec and isinstance(spec[wrapper], (dict, list)):
                inner = contract_fields(spec[wrapper])
                if inner:
                    return inner
        for name, val in spec.items():
            if name in ("type", "description", "$schema"):
                continue
            desc = None
            ftype = None
            if isinstance(val, str):
                desc = val
            elif isinstance(val, dict):
                desc = val.get("description") or val.get("desc")
                ftype = val.get("type")
            fields.append({"name": name, "description": desc, "type": ftype})
        return fields
    if isinstance(spec, list):
        for item in spec:
            if isinstance(item, str):
                fields.append({"name": item, "description": None, "type": None})
            elif isinstance(item, dict):
                name = (item.get("name") or item.get("field")
                        or item.get("field_name") or item.get("id")
                        or item.get("key"))
                if name:
                    fields.append({
                        "name": name,
                        "description": item.get("description") or item.get("desc"),
                        "type": item.get("type"),
                    })
        return fields
    return fields


def resolve_field(name, description=None):
    """把契约字段映射到解析器的标准字段（别名 → 模糊关键词 → 描述消歧）。"""
    k = _norm_key(name)
    best = None
    best_len = 0
    for std, aliases in ALIASES:
        for alias in aliases:
            a = _norm_key(alias)
            if k == a:
                best, best_len = std, len(a)
                break
            if a in k and len(a) > best_len:
                best = std
                best_len = len(a)
        if best == std and best_len == len(_norm_key(name)):
            break
    if not best:
        for std, pattern in FUZZY_RULES:
            if re.search(pattern, k, re.IGNORECASE):
                best = std
                break
    if best is None:
        # 最后兜底：字段名/描述含“文献/引用”时归入最接近的引用管理字段，
        # 避免因题目自造字段名而落成 pending。
        blob = (k + " " + (description or "").lower())
        if re.search(r"reference|bibliograph|文献", blob):
            if re.search(r"核验|verif|doi|真实", blob):
                best = "verification_notes"
            elif re.search(r"去重|dedup|duplicate|merge|重复|合并", blob):
                best = "dedup_report"
            elif re.search(r"问题|issue|consisten|error|一致|错误|校验", blob):
                best = "citation_issues"
            elif re.search(r"映射|map|match|correspond|对应", blob):
                best = "citation_map"
            elif re.search(r"格式化|formatted|format(?:ted)?\s+(?:reference|"
                           r"bibliograph)|format\s+list", blob):
                best = "formatted_references"
            elif re.search(r"样式|style|格式规范|format spec", blob):
                best = "style_used"
            elif re.search(r"稿|manuscript|draft", blob):
                best = "manuscript"
            elif re.search(r"数量|count|统计|summary|概况", blob):
                best = "citation_summary"
            else:
                best = "formatted_references"
        elif re.search(r"citation|引用", blob):
            if re.search(r"位置|marker|标记|正文|in.?text", blob):
                best = "in_text_citations"
            elif re.search(r"问题|issue|consisten|错误", blob):
                best = "citation_issues"
            elif re.search(r"映射|map|match|对应", blob):
                best = "citation_map"
            elif re.search(r"数量|count|统计|summary", blob):
                best = "citation_summary"
        if best is None:
            # 不含“文献/引用”字样、但描述明确指向某类产物的字段
            if re.search(r"核验|verif|真实性|doi.*(?:check|valid)", blob):
                best = "verification_notes"
            elif re.search(r"可编辑稿件|修改稿|修订稿|定稿|manuscript|draft",
                           blob):
                best = "manuscript"
            elif re.search(r"去重决策|合并决策|dedup.*decision|merge.*decision",
                           blob):
                best = "deduplication_decision"
            elif re.search(r"去重|duplicate|merge report|合并报告", blob):
                best = "dedup_report"
            elif re.search(r"引用样式|参考文献格式|目标样式|style", blob):
                best = "style_used"
            elif re.search(r"正文引用|引用标记|in.?text", blob):
                best = "in_text_citations"
            elif re.search(r"引用.*(?:统计|概况)|citation.*summary", blob):
                best = "citation_summary"
            elif re.search(r"格式化.*(?:文献|reference)|formatted.*reference",
                           blob):
                best = "formatted_references"
            elif re.search(r"引用.*问题|一致性问题|issue|problem", blob):
                best = "citation_issues"
            elif re.search(r"引用.*映射|映射|correspond", blob):
                best = "citation_map"
    if best is None:
        return None
    # 描述消歧：reference_list/references 可能是“格式化文献表”
    d = (description or "").lower()
    if best == "references" and re.search(
            r"格式|format|样式|style|转换|目标|规范", d):
        return "formatted_references"
    if best == "dedup_report" and re.search(r"决策|decision|judg|判", d):
        return "deduplication_decision"
    if best == "citation_issues" and re.search(r"修改记录|改动|change", d):
        return "change_summary"
    return best


def _find_key_recursive(obj, keys):
    if isinstance(obj, dict):
        for key in keys:
            if key in obj and obj[key] not in (None, ""):
                return obj[key]
        for val in obj.values():
            found = _find_key_recursive(val, keys)
            if found not in (None, ""):
                return found
    elif isinstance(obj, list):
        for val in obj:
            found = _find_key_recursive(val, keys)
            if found not in (None, ""):
                return found
    return None


def case_id_of(case, case_path=None):
    top_keys = ("case_id", "caseId", "task_id", "taskId", "uid", "id")
    if isinstance(case, dict):
        for key in top_keys:
            if case.get(key) not in (None, ""):
                return str(case[key])
    found = _find_key_recursive(case, ("case_id", "caseId", "task_id", "taskId"))
    if found not in (None, ""):
        return str(found)
    if case_path:
        return Path(case_path).stem
    return "unknown-case"


def _doc_field(doc, *keys):
    cur = doc
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def collect_docs(work_dir):
    """读取 work 目录（含子目录）下所有 *.parse.json。"""
    docs = []
    for path in sorted(str(p) for p in Path(work_dir).rglob("*.parse.json")):
        try:
            docs.append(load_json(path))
        except Exception:
            continue
    return docs


def full_text_from_docs(docs, with_pages=False):
    """按阅读顺序拼接正文；with_pages=True 时返回按页结构。"""
    pages_out = []
    for doc in docs:
        name = Path(doc.get("source", {}).get("path", "input.pdf")).name
        for pg in doc.get("pages", []):
            blocks = [b for b in pg.get("blocks", [])
                      if b.get("type") not in ("figure_label",)]
            text = "\n\n".join(b.get("text", "") for b in blocks if b.get("text"))
            if with_pages:
                pages_out.append({"source": name, "page": pg.get("page"),
                                  "text": text})
            else:
                pages_out.append("[%s p.%s]\n%s" % (name, pg.get("page"), text))
    if with_pages:
        return pages_out
    return "\n\n".join(pages_out)


def _all_sections(docs):
    out = []
    for doc in docs:
        for s in doc.get("document", {}).get("sections", []) or []:
            out.append(dict(s))
    return out


def _all_tables(docs):
    out = []
    for doc in docs:
        out.extend(doc.get("tables", []) or [])
    return out


def _all_figures(docs):
    out = []
    for doc in docs:
        out.extend(doc.get("figures", []) or [])
    return out


def _all_formulas(docs):
    out = []
    for doc in docs:
        out.extend(doc.get("formulas", []) or [])
    return out


def _all_references(docs):
    out = []
    for doc in docs:
        out.extend(doc.get("document", {}).get("references", []) or [])
    return out


def _all_citation_reports(docs):
    """读取每个文档的 citation_analyzer 报告（run_case 注入在 doc['citations']）。"""
    out = []
    for doc in docs:
        rep = doc.get("citations")
        if isinstance(rep, dict) and rep:
            rep = dict(rep)
            rep["_source"] = doc.get("source", {}).get("path")
            out.append(rep)
    return out


def _all_dois(docs):
    dois = []
    for doc in docs:
        for ref in doc.get("document", {}).get("references", []) or []:
            if ref.get("doi"):
                dois.append(ref["doi"])
    for rep in _all_citation_reports(docs):
        for e in rep.get("formatted_references") or []:
            if e.get("doi"):
                dois.append(e["doi"])
    seen = set()
    out = []
    for d in dois:
        d = str(d).strip()
        if d and d not in seen:
            seen.add(d)
            out.append(d)
    return out


def _name_count(value):
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value)
    return max(1, len([p for p in re.split(r"[,;]", str(value)) if p.strip()]))


def _merge_report_lists(reports, key, source_tag=False):
    """合并多个报告的列表字段；多报告时给每条加 source_doc。"""
    out = []
    for i, rep in enumerate(reports):
        for item in rep.get(key) or []:
            if isinstance(item, dict):
                item = dict(item)
                if source_tag:
                    item.setdefault("source_doc", rep.get("_source") or i + 1)
            out.append(item)
    return out


def _reference_records_from_reports(reports):
    """无 PDF 文献表时，用格式化条目反推结构化文献记录。"""
    out = []
    for rep in reports:
        for e in rep.get("formatted_references") or []:
            out.append({
                "index": e.get("index"), "formatted": e.get("formatted"),
                "style": e.get("style"), "raw": e.get("raw"),
                "authors": e.get("authors"), "year": e.get("year"),
                "year_suffix": e.get("year_suffix"),
                "title": e.get("title"), "journal": e.get("journal"),
                "volume": e.get("volume"), "issue": e.get("issue"),
                "pages": e.get("pages"), "doi": e.get("doi"),
                "type": e.get("type"), "source": e.get("source"),
                "source_file": e.get("source_file"),
                "page": e.get("page"), "block_id": e.get("block_id"),
                "printed_number": e.get("printed_number"),
            })
    return out


def derive_value(std_field, docs, case):
    """从解析结果中取得标准字段值；无法确定时返回 None。"""
    if not docs:
        return None
    if std_field == "title":
        for doc in docs:
            t = _doc_field(doc, "document", "title")
            if t:
                return t
        return None
    if std_field == "authors":
        meta_author = None
        heuristic = None
        for doc in docs:
            meta = _doc_field(doc, "source", "metadata") or {}
            if meta.get("author") and not meta_author:
                meta_author = meta["author"]
            authors = _doc_field(doc, "document", "authors") or []
            if authors and not heuristic:
                heuristic = authors
        if heuristic:
            if not meta_author or _name_count(heuristic) > _name_count(meta_author):
                return heuristic
        return meta_author
    if std_field == "affiliations":
        for doc in docs:
            affiliations = _doc_field(doc, "document", "affiliations") or []
            if affiliations:
                return affiliations
        return None
    if std_field == "abstract":
        parts = [_doc_field(d, "document", "abstract") for d in docs]
        parts = [p for p in parts if p]
        return "\n\n".join(parts) if parts else None
    if std_field == "keywords":
        out = []
        for d in docs:
            out.extend(_doc_field(d, "document", "keywords") or [])
        return out or None
    if std_field == "sections":
        return _all_sections(docs) or None
    if std_field == "tables":
        return _all_tables(docs) or None
    if std_field == "figures":
        return _all_figures(docs) or None
    if std_field == "formulas":
        return _all_formulas(docs) or None
    if std_field == "full_text":
        return full_text_from_docs(docs, with_pages=False) or None
    if std_field == "page_count":
        return sum(int(_doc_field(d, "coverage", "pages") or 0) for d in docs)
    if std_field == "metadata":
        return [_doc_field(d, "source", "metadata") for d in docs]
    if std_field == "doi":
        return _all_dois(docs) or None

    # ---- 引用管理字段（来自 citation_analyzer 报告） ----
    reports = _all_citation_reports(docs)
    multi = len(reports) > 1
    if std_field == "formatted_references":
        return _merge_report_lists(reports, "formatted_references",
                                   source_tag=multi) or None
    if std_field == "citation_issues":
        return _merge_report_lists(reports, "citation_issues",
                                   source_tag=multi) or None
    if std_field == "in_text_citations":
        return _merge_report_lists(reports, "in_text_citations",
                                   source_tag=multi) or None
    if std_field == "citation_map":
        return _merge_report_lists(reports, "citation_map",
                                   source_tag=multi) or None
    if std_field == "dedup_report":
        if not reports:
            return None
        if len(reports) == 1:
            return reports[0].get("dedup_report")
        # 多文档：合并成与单文档一致的对象形态，避免契约类型在 1/多之间跳变
        out = {"input_count": 0, "output_count": 0,
               "merge_groups": [], "review_candidates": []}
        for i, rep in enumerate(reports):
            dr = rep.get("dedup_report")
            if not isinstance(dr, dict):
                continue
            out["input_count"] += dr.get("input_count") or 0
            out["output_count"] += dr.get("output_count") or 0
            for key in ("merge_groups", "review_candidates"):
                for item in dr.get(key) or []:
                    item = dict(item)
                    item["source_doc"] = rep.get("_source") or i + 1
                    out[key].append(item)
            if dr.get("downgraded_to_review"):
                out.setdefault("downgraded_to_review", []).extend(
                    dr.get("downgraded_to_review") or [])
        return out
    if std_field == "renumbering_proposal":
        if not reports:
            return None
        if len(reports) == 1:
            return reports[0].get("renumbering_proposal")
        out = []
        for i, rep in enumerate(reports):
            prop = rep.get("renumbering_proposal")
            if prop:
                out.append({"source_doc": rep.get("_source") or i + 1,
                            "old_to_new": prop})
        return out or None
    if std_field == "verification_notes":
        if not reports:
            return None
        if len(reports) == 1:
            return reports[0].get("verification_notes")
        return "\n\n".join(
            "[%s] %s" % (rep.get("_source") or i + 1,
                         rep.get("verification_notes") or "")
            for i, rep in enumerate(reports) if rep.get("verification_notes"))
    if std_field == "deduplication_decision":
        if not reports:
            return None
        if len(reports) == 1:
            return reports[0].get("deduplication_decision")
        return "\n\n".join(
            "[%s] %s" % (rep.get("_source") or i + 1,
                         rep.get("deduplication_decision") or "")
            for i, rep in enumerate(reports)
            if rep.get("deduplication_decision"))
    if std_field == "citation_summary":
        if not reports:
            return None
        sums = [rep.get("summary") or {} for rep in reports]
        merged = {
            "style": reports[0].get("style"),
            "style_name": reports[0].get("style_name"),
            "style_display": reports[0].get("style_display"),
            "in_text_citation_count": sum(
                s.get("in_text_citation_count", 0) for s in sums),
            "entry_count": sum(s.get("entry_count", 0) for s in sums),
            "issue_count": sum(s.get("issue_count", 0) for s in sums),
            "error_count": sum(s.get("error_count", 0) for s in sums),
            "warning_count": sum(s.get("warning_count", 0) for s in sums),
            "dedup_merged": any(s.get("dedup_merged") for s in sums),
            "renumbering_needed": any(s.get("renumbering_needed")
                                      for s in sums),
            "conversion_needed": any(s.get("conversion_needed")
                                     for s in sums),
        }
        return merged
    if std_field == "sources":
        return [{
            "path": d.get("source", {}).get("path"),
            "sha256": d.get("source", {}).get("sha256"),
            "pages": d.get("source", {}).get("pages"),
        } for d in docs]
    if std_field == "uncertainty":
        return []
    if std_field == "change_summary":
        if not reports:
            return None
        records = []
        for i, rep in enumerate(reports):
            tag = rep.get("_source") or i + 1
            dedup = rep.get("dedup_report") or {}
            if dedup.get("merge_groups"):
                records.append({
                    "action": "deduplicate",
                    "source_doc": tag,
                    "detail": "按可解释判据合并 %d 组重复文献（%d → %d 条）"
                              % (len(dedup["merge_groups"]),
                                 dedup.get("input_count"),
                                 dedup.get("output_count")),
                })
            prop = rep.get("renumbering_proposal")
            if prop:
                records.append({
                    "action": "renumber",
                    "source_doc": tag,
                    "detail": "按首次出现/印刷编号生成新旧编号映射",
                    "old_to_new": prop,
                })
            conv = (rep.get("conversion") or {})
            cstats = conv.get("stats") or {}
            if cstats.get("converted"):
                records.append({
                    "action": "convert_citation_style",
                    "source_doc": tag,
                    "detail": "转换 %d 处正文引用标记为目标样式 %s"
                              % (cstats.get("converted"),
                                 rep.get("style_display")),
                    "skipped": cstats.get("skipped", 0),
                })
            records.append({
                "action": "format_references",
                "source_doc": tag,
                "detail": "按 %s 格式化 %d 条文献"
                          % (rep.get("style_display"),
                             len(rep.get("formatted_references") or [])),
            })
            if rep.get("citation_issues"):
                records.append({
                    "action": "flag_citation_issues",
                    "source_doc": tag,
                    "detail": "检出 %d 个引用/文献表问题（错误 %d）"
                              % (len(rep["citation_issues"]),
                                 (rep.get("summary") or {}).get("error_count", 0)),
                })
        return records or None
    if std_field == "manual_review_items":
        if not reports:
            return None
        items = []
        for i, rep in enumerate(reports):
            tag = rep.get("_source") or i + 1
            for rc in (rep.get("dedup_report") or {}).get("review_candidates") or []:
                items.append({
                    "type": "possible_duplicate",
                    "source_doc": tag,
                    "detail": "条目 %s 与 %s 标题相似（Jaccard=%.2f），未自动合并"
                              % (rc.get("entry_a_index"),
                                 rc.get("entry_b_index"), rc.get("jaccard")),
                })
            for iss in rep.get("citation_issues") or []:
                if iss.get("severity") == "error":
                    items.append({
                        "type": iss.get("type"), "source_doc": tag,
                        "detail": iss.get("detail"),
                        "page": iss.get("page"), "block_id": iss.get("block_id"),
                    })
            cstats = (rep.get("conversion") or {}).get("stats") or {}
            if cstats.get("skipped"):
                items.append({
                    "type": "unparsed_citation_marker", "source_doc": tag,
                    "detail": "%d 处引用标记无法完全解析，已保留原文"
                              % cstats["skipped"],
                })
        return items or None
    if std_field == "style_used":
        styles = [rep.get("style_display") or rep.get("style")
                  for rep in reports if rep.get("style")]
        if not styles:
            return None
        # 去重且保持出现顺序
        seen = set()
        uniq = [s for s in styles if not (s in seen or seen.add(s))]
        return "；".join(uniq)
    if std_field == "manuscript":
        if len(reports) == 1:
            ms = reports[0].get("manuscript")
            if isinstance(ms, dict) and ms:
                return ms
            return None
        out = []
        for i, rep in enumerate(reports):
            ms = rep.get("manuscript")
            if isinstance(ms, dict) and ms:
                ms = dict(ms)
                ms["source_doc"] = rep.get("_source") or i + 1
                out.append(ms)
        return out or None
    if std_field == "references":
        # 引用管理任务中，reference(s)/bibliography 通常指“可交付的文献表”：
        # 优先返回带 formatted 的结构化条目，其次才是原始解析记录。
        recs = _reference_records_from_reports(reports)
        if recs:
            return recs
        return _all_references(docs) or None
    return None


def build_evidence(std_field, docs, result):
    """为字段构建可回查的证据记录。"""
    evidence = []
    if std_field == "title":
        for d in docs:
            bid = _doc_field(d, "document", "title_block")
            if bid:
                page, bbox = find_block(d, bid)
                evidence.append({"field": "title", "page": page,
                                 "block_id": bid, "bbox": bbox,
                                 "quote": _doc_field(d, "document", "title")})
    elif std_field == "abstract":
        for d in docs:
            bid = _doc_field(d, "document", "abstract_block")
            if bid:
                page, bbox = find_block(d, bid)
                evidence.append({"field": "abstract", "page": page,
                                 "block_id": bid, "bbox": bbox,
                                 "quote": (_doc_field(d, "document", "abstract")
                                           or "")[:200]})
    elif std_field == "sections":
        for s in (result.get("sections") or [])[:8]:
            evidence.append({"field": "sections", "page": s.get("page"),
                             "block_id": s.get("block_id"), "bbox": s.get("bbox"),
                             "quote": s.get("title")})
    elif std_field == "tables":
        for t in (result.get("tables") or [])[:8]:
            evidence.append({"field": "tables", "page": t.get("page"),
                             "artifact_id": t.get("id"), "bbox": t.get("bbox"),
                             "quote": (t.get("caption") or "")[:120]})
    elif std_field == "figures":
        for f in (result.get("figures") or [])[:8]:
            evidence.append({"field": "figures", "page": f.get("page"),
                             "artifact_id": f.get("id"), "bbox": f.get("bbox"),
                             "quote": (f.get("caption") or "")[:120]})
    elif std_field == "formulas":
        for f in (result.get("formulas") or [])[:8]:
            evidence.append({"field": "formulas", "page": f.get("page"),
                             "artifact_id": f.get("id"), "bbox": f.get("bbox"),
                             "quote": (f.get("text") or "")[:120]})
    elif std_field == "references":
        for r in (result.get("references") or [])[:10]:
            evidence.append({"field": "references", "page": r.get("page"),
                             "block_id": r.get("block_id"),
                             "source_file": r.get("source_file"),
                             "quote": (r.get("text") or r.get("raw") or "")[:160]})
    elif std_field == "formatted_references":
        for e in (result.get("formatted_references") or [])[:80]:
            evidence.append({
                "field": "formatted_references",
                "page": e.get("page"), "block_id": e.get("block_id"),
                "source_file": e.get("source_file"),
                "quote": (e.get("raw") or e.get("formatted") or "")[:160],
            })
    elif std_field == "citation_issues":
        for i in (result.get("citation_issues") or [])[:60]:
            if not i.get("quote"):
                continue
            evidence.append({
                "field": "citation_issues", "page": i.get("page"),
                "block_id": i.get("block_id"),
                "source_file": i.get("source_file"),
                "quote": (i.get("quote") or "")[:160],
            })
    elif std_field == "in_text_citations":
        for c in (result.get("in_text_citations") or [])[:80]:
            evidence.append({
                "field": "in_text_citations", "page": c.get("page"),
                "block_id": c.get("block_id"),
                "source_file": c.get("source"),
                "quote": (c.get("sentence") or "")[:160],
            })
    elif std_field == "citation_map":
        for m in (result.get("citation_map") or [])[:80]:
            evidence.append({
                "field": "citation_map", "page": m.get("page"),
                "block_id": m.get("block_id"),
                "source_file": m.get("source"),
                "quote": (m.get("sentence") or "")[:160],
            })
    elif std_field == "dedup_report":
        dr = result.get("dedup_report")
        groups = []
        if isinstance(dr, dict):
            groups = dr.get("merge_groups") or []
        elif isinstance(dr, list):
            for d in dr:
                groups.extend((d or {}).get("merge_groups") or [])
        for g in groups[:40]:
            ev = g.get("evidence") or {}
            evidence.append({
                "field": "dedup_report", "page": None, "block_id": None,
                "source_file": ev.get("keep_source_file"),
                "quote": (ev.get("keep_raw") or "")[:160],
                "merged_quote": (ev.get("merged_raw") or "")[:160],
                "merged_source_file": ev.get("merged_source_file"),
            })
    elif std_field == "verification_notes":
        for e in (result.get("formatted_references") or [])[:6]:
            evidence.append({
                "field": "verification_notes",
                "page": e.get("page"), "block_id": e.get("block_id"),
                "source_file": e.get("source_file"),
                "quote": (e.get("raw") or "")[:160],
            })
    elif std_field == "style_used":
        for c in (result.get("in_text_citations") or [])[:3]:
            evidence.append({
                "field": "style_used", "page": c.get("page"),
                "block_id": c.get("block_id"),
                "source_file": c.get("source"),
                "quote": (c.get("sentence") or "")[:160],
            })
    elif std_field == "manuscript":
        ms = result.get("manuscript")
        paths = []
        if isinstance(ms, dict):
            paths = [ms.get("path")]
        elif isinstance(ms, list):
            paths = [m.get("path") for m in ms if isinstance(m, dict)]
        for p in paths:
            if p:
                evidence.append({"field": "manuscript", "page": None,
                                 "block_id": None, "source_file": p,
                                 "quote": "可编辑稿件文件（Markdown）"})
    elif std_field == "full_text":
        for d in docs:
            pages = [_doc_field(d, "coverage", "pages") or 0]
            evidence.append({"field": "full_text",
                             "page": "1-%s" % (pages[0] if pages else "?"),
                             "block_id": None,
                             "quote": "按页拼接，页内按 block 顺序"})
    return evidence


def find_block(doc, block_id):
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("id") == block_id:
                return pg.get("page"), b.get("bbox")
    return None, None


def find_block_full(doc, block_id):
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("id") == block_id:
                return pg.get("page"), b.get("bbox"), b.get("text", "")
    return None, None, None


def _norm_quote(text):
    """证据比对用的归一化：去掉空白、省略号与常见标点。"""
    if not text:
        return ""
    text = re.sub(r"[…\.]{2,}", "", str(text))
    text = re.sub(r"[\s\"'“”‘’`]+", "", text)
    return text.lower()


# ---------------------------------------------------------------- 结果构建

def build_result(case, case_path, docs, fields_spec, contract_path=None,
                 data_gaps=None):
    """生成结果草稿：契约字段 + evidence/status/uncertainty/sources。"""
    cid = case_id_of(case, case_path)
    fields = contract_fields(fields_spec)
    if not fields:
        fields = [{"name": n, "description": "默认引用管理字段",
                   "type": None} for n in DEFAULT_FIELDS]
    result = {"case_id": cid}
    evidence = []
    pending = []
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        std = resolve_field(name, f.get("description"))
        value = derive_value(std, docs, case) if std else None
        if std == "data_gaps" and data_gaps:
            value = list(data_gaps)
        if value is None and std == "evidence":
            value = []
        if value is None and std == "status":
            continue
        result[name] = value
        if std:
            view = dict(result)
            view[std] = value
            evidence.extend(build_evidence(std, docs, view))

    extras = {
        "evidence": evidence,
        "uncertainty": [],
        "sources": [{
            "path": d.get("source", {}).get("path"),
            "sha256": d.get("source", {}).get("sha256"),
            "pages": d.get("source", {}).get("pages"),
        } for d in docs],
        "change_log": [{
            "action": "parse",
            "tool": "pdf_structure",
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }],
        "_meta": {
            "tool_version": TOOL_VERSION,
            "contract_path": contract_path,
            "contract_found": bool(fields_spec),
            "case_file": str(case_path) if case_path else None,
            "field_count": len(fields),
        },
    }
    if data_gaps:
        extras["data_gaps"] = list(data_gaps)
    for k, v in extras.items():
        if k not in result:
            result[k] = v
    if isinstance(result.get("evidence"), list) and result["evidence"] is not evidence:
        result["evidence"] = list(result["evidence"]) + evidence

    # 不确定性：解析警告 + 低文本页 + 启发式字段 + 未填字段
    uncertainty = []
    for d in docs:
        for w in d.get("warnings", []) or []:
            uncertainty.append({"source": d.get("source", {}).get("path"),
                                "note": w})
        low = _doc_field(d, "coverage", "low_text_pages") or []
        if low:
            uncertainty.append({"source": d.get("source", {}).get("path"),
                                "note": "低文本页（可能为扫描/图片页）：%s" % low})
        meta = _doc_field(d, "source", "metadata") or {}
        if _doc_field(d, "document", "authors_method") and not meta.get("author"):
            uncertainty.append({"source": d.get("source", {}).get("path"),
                                "note": "作者为启发式提取，建议核对原文"})
        if _doc_field(d, "document", "affiliations_method"):
            uncertainty.append({"source": d.get("source", {}).get("path"),
                                "note": "单位为启发式提取，建议核对原文"})
    reports = _all_citation_reports(docs)
    if reports:
        uncertainty.append({
            "note": "DOI 真实性与数据库元数据未联网核验；本 Skill 只做 DOI "
                    "字符串格式与条目内部一致性检查，真实性需人工/联网复核。"})
    if not fields_spec:
        uncertainty.append({
            "note": "未在 case.json 中发现 output_contract；已按引用管理默认字段集输出。"
                    "若 task.md 另有问题或字段要求，请用 contract.py apply 补充。"})
    result["uncertainty"] = (result.get("uncertainty") or []) + uncertainty

    if not docs:
        result["status"] = "failed"
        result["uncertainty"].append({"note": "输入目录中未找到可解析的材料"})

    # 重新计算 pending：结构性空列表不算待补答
    pending = []
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        if not _is_empty(result.get(name)):
            continue
        std = resolve_field(name, f.get("description"))
        if docs and std in STRUCTURAL_EMPTY_OK:
            result[name] = {} if std in ("renumbering_proposal",
                                         "dedup_report") else []
            result["uncertainty"].append({
                "note": "未在材料中发现 %s（已按空列表输出，缺口见 data_gaps）"
                        % name})
            continue
        pending.append(name)
    result["pending_fields"] = pending
    if pending and docs:
        result["uncertainty"].append({
            "note": "以下字段无法从材料自动推导，需 Agent 依据题面补答：%s"
                    % pending})
    if docs and result.get("status") != "failed":
        # 引用管理字段自动填充后通常没有 pending；保留 partial 语义
        result["status"] = "success" if not pending else "partial"
    return result


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip() in ("__FILL__", "TODO", "待填写")
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def contract_key_names(case):
    spec, _, _ = find_contract(case)
    return [f["name"] for f in contract_fields(spec)]


def apply_patch(result, patch, case=None):
    """把 Agent 的答案补丁合并到结果；返回更新后的结果。"""
    for key, value in patch.items():
        if key.startswith("_"):
            continue
        if key in ("evidence", "sources", "uncertainty") and isinstance(value, list):
            existing = result.get(key)
            if isinstance(existing, list):
                existing.extend(value)
            else:
                result[key] = value
        elif key == "status":
            if value in STATUS_VALUES:
                result["status"] = value
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key].update(value)
        else:
            result[key] = value
    if case:
        names = contract_key_names(case)
        pending = [n for n in names if _is_empty(result.get(n))]
    else:
        pending = [n for n in (result.get("pending_fields") or [])
                   if _is_empty(result.get(n))]
    result["pending_fields"] = pending
    if pending:
        if result.get("status") not in ("failed", "refused", "undetermined"):
            result["status"] = "partial"
    else:
        if result.get("status") not in ("failed", "refused", "undetermined"):
            result["status"] = "success"
    log = result.get("change_log")
    if not isinstance(log, list):
        log = []
    log.append({"action": "apply_patch", "keys": sorted(patch.keys()),
                "at": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    result["change_log"] = log
    return result


# ---------------------------------------------------------------- 校验

def _source_text_cache(result):
    """读取 sources / evidence.source_file 指向的文本文件，用于 quote 回查。"""
    cache = {}
    paths = []
    for s in result.get("sources") or []:
        if isinstance(s, dict) and s.get("path"):
            paths.append(s["path"])
    for e in result.get("evidence") or []:
        if isinstance(e, dict) and e.get("source_file"):
            paths.append(e["source_file"])
    for p in paths:
        if not p or p in cache:
            continue
        try:
            path = Path(p)
            if path.is_file() and path.stat().st_size <= 5 * 1024 * 1024:
                cache[p] = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
    return cache


def validate(result, case=None, docs=None):
    """校验结果：字段完整性、占位符、证据可回查性、引用索引一致性。"""
    errors = []
    warnings = []
    names = contract_key_names(case) if case else []
    cid = result.get("case_id")
    if not cid:
        errors.append("缺少 case_id")
    missing = [n for n in names if n not in result]
    empty = []
    for n in names:
        if not _is_empty(result.get(n)):
            continue
        std = resolve_field(n)
        if std in STRUCTURAL_EMPTY_OK:
            warnings.append("字段 `%s` 为空（材料中未发现该类对象）" % n)
        else:
            empty.append(n)
    status = result.get("status")
    if missing:
        errors.append("缺少契约字段：%s" % missing)
    if empty:
        if status == "success":
            errors.append("status=success 但契约字段为空：%s" % empty)
        else:
            warnings.append("status=%s，以下字段为空（需在 uncertainty 说明原因）：%s"
                            % (status, empty))
    if status not in STATUS_VALUES:
        errors.append("status 非法：%r（允许：%s）" % (status, sorted(STATUS_VALUES)))

    # 占位符扫描
    blob = json.dumps(result, ensure_ascii=False)
    for placeholder in ("__FILL__", "TODO", "待填写", "PLACEHOLDER"):
        if placeholder in blob:
            warnings.append("结果中仍含占位符：%s" % placeholder)

    # 引用字段内部一致性
    freqs = result.get("formatted_references") or []
    if isinstance(freqs, list):
        idxs = [e.get("index") for e in freqs if isinstance(e, dict)]
        dup_idx = sorted({i for i in idxs if idxs.count(i) > 1})
        if dup_idx:
            errors.append("formatted_references 的 index 重复：%s" % dup_idx)
        valid_idx = set(idxs)
        cmap = result.get("citation_map") or []
        bad_targets = []
        if isinstance(cmap, list):
            for m in cmap:
                for t in (m or {}).get("maps_to") or []:
                    ei = t.get("entry_index")
                    if ei is not None and valid_idx and ei not in valid_idx:
                        bad_targets.append(ei)
        if bad_targets:
            errors.append("citation_map 指向不存在的文献编号：%s"
                          % sorted(set(bad_targets))[:10])
    issues = result.get("citation_issues") or []
    if isinstance(issues, list):
        iss_ids = [i.get("id") for i in issues if isinstance(i, dict) and i.get("id")]
        dup_iss = sorted({x for x in iss_ids if iss_ids.count(x) > 1})
        if dup_iss:
            errors.append("citation_issues 的 id 重复：%s" % dup_iss)

    # 证据检查
    evidence = result.get("evidence") or []
    if names and not evidence:
        warnings.append("没有 evidence 记录，关键结论不可回查")
    block_ids = set()
    artifact_ids = set()
    for d in (docs or []):
        for pg in d.get("pages", []):
            for b in pg.get("blocks", []):
                block_ids.add(b.get("id"))
        for t in d.get("tables", []) or []:
            artifact_ids.add(t.get("id"))
        for f in d.get("figures", []) or []:
            artifact_ids.add(f.get("id"))
    bad = []
    for e in evidence:
        bid = e.get("block_id")
        aid = e.get("artifact_id")
        if bid and block_ids and bid not in block_ids:
            bad.append(bid)
        if aid and artifact_ids and aid not in artifact_ids:
            bad.append(aid)
    if bad:
        warnings.append("证据指向不存在的 block/artifact：%s" % bad[:10])

    # quote 落地校验：block 原文 → 文献表原文 → 原始文本文件
    unverified = []
    source_cache = _source_text_cache(result)
    ref_texts = []
    for d in (docs or []):
        for ref in (_doc_field(d, "document", "references") or []):
            ref_texts.append(ref.get("text") or "")
    for e in evidence:
        bid = e.get("block_id")
        quote = e.get("quote")
        if not quote:
            continue
        if quote.startswith("可编辑稿件文件") or quote.startswith("按页拼接"):
            continue
        found = None
        if bid:
            for d in (docs or []):
                _, _, text = find_block_full(d, bid)
                if text:
                    found = text
                    break
        nq = _norm_quote(quote)
        ok = bool(found is not None and (not nq or nq in _norm_quote(found)))
        if not ok:
            for rt in ref_texts:
                if nq and nq in _norm_quote(rt):
                    ok = True
                    break
        if not ok:
            sf = e.get("source_file")
            candidates = []
            if sf:
                candidates.append(sf)
            # 文件名兜底匹配 sources 里的路径
            if sf:
                base = Path(sf).name
                candidates += [p for p in source_cache if Path(p).name == base]
            for p in candidates:
                text = source_cache.get(p)
                if text is None:
                    try:
                        text = Path(p).read_text(encoding="utf-8",
                                                 errors="replace")
                        source_cache[p] = text
                    except Exception:
                        continue
                if nq and nq in _norm_quote(text):
                    ok = True
                    break
        if not ok and found is None and not bid and not e.get("source_file"):
            # 纯说明性证据（无定位信息）不强制回查
            continue
        if not ok:
            unverified.append({"block_id": bid,
                               "source_file": e.get("source_file"),
                               "quote": str(quote)[:80]})
    if unverified:
        warnings.append("以下证据 quote 未能在原文/来源文件中找到（可能跨块或需人工复核）：%s"
                        % unverified[:5])

    coverage = {}
    if docs:
        coverage = {
            "documents": len(docs),
            "pages": sum(int(_doc_field(d, "coverage", "pages") or 0) for d in docs),
            "tables": sum(len(d.get("tables", []) or []) for d in docs),
            "figures": sum(len(d.get("figures", []) or []) for d in docs),
            "references": sum(len(_doc_field(d, "document", "references") or [])
                              for d in docs),
            "low_text_pages": [p for d in docs
                               for p in (_doc_field(d, "coverage",
                                                    "low_text_pages") or [])],
        }
    report = {
        "ok": not errors, "errors": errors, "warnings": warnings,
        "missing_fields": missing, "empty_fields": empty,
        "evidence_total": len(evidence),
        "evidence_unverified": len(unverified),
        "coverage": coverage,
    }
    return report


def build_answer_template(case, result):
    """为 pending_fields 生成 answers.template.json（含字段说明与检索提示）。"""
    names = contract_key_names(case) if case else []
    if not names:
        names = list(result.get("pending_fields") or [])
    pending = [n for n in names if _is_empty(result.get(n))]
    descriptions = {}
    if case:
        spec, _, _ = find_contract(case)
        descriptions = {f["name"]: f.get("description")
                        for f in contract_fields(spec)}
    template = {
        "_instructions": "为每个待补答字段填写答案；evidence 中给出 page + block_id + quote，"
                         "quote 必须从对应 block 或原始文件的原文复制。完成后运行："
                         "python3 scripts/contract.py apply --result <result.json> "
                         "--patch <本文件> --case <case.json>",
        "_field_descriptions": {n: descriptions.get(n) for n in pending},
        "_hints": {n: "python3 scripts/query.py --parse <parse.json> --grep \"关键词\""
                   for n in pending},
        "evidence": [],
    }
    for n in pending:
        template[n] = None
    return template


def discover(case_path):
    case = load_json(case_path)
    spec, path, key = find_contract(case)
    fields = contract_fields(spec)
    return {
        "case_file": str(case_path),
        "case_id": case_id_of(case, case_path),
        "contract_key": key,
        "contract_path": path,
        "fields": fields,
        "used_default": not bool(fields),
    }


def main():
    ap = argparse.ArgumentParser(description="输出契约适配与校验")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("discover", help="打印 case.json 中的输出契约")
    p.add_argument("--case", required=True)

    p = sub.add_parser("template", help="从解析结果生成 result.json 草稿")
    p.add_argument("--case", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--output", required=True)

    p = sub.add_parser("apply", help="合并 Agent 答案补丁")
    p.add_argument("--result", required=True)
    p.add_argument("--patch", required=True)
    p.add_argument("--case", default=None)

    p = sub.add_parser("answer-template", help="为 pending_fields 生成补答模板")
    p.add_argument("--case", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--out", required=True)

    p = sub.add_parser("validate", help="校验 result.json")
    p.add_argument("--result", required=True)
    p.add_argument("--case", default=None)
    p.add_argument("--work", default=None)

    args = ap.parse_args()
    if args.cmd == "discover":
        print(json.dumps(discover(args.case), ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "template":
        case = load_json(args.case)
        spec, cpath, _ = find_contract(case)
        docs = collect_docs(args.work)
        result = build_result(case, args.case, docs, spec, cpath)
        save_json(args.output, result)
        print(json.dumps({"ok": True, "output": args.output,
                          "status": result.get("status"),
                          "pending_fields": result.get("pending_fields"),
                          "fields": list(result.keys())},
                         ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "apply":
        result = load_json(args.result)
        patch = load_json(args.patch)
        case = load_json(args.case) if args.case else None
        result = apply_patch(result, patch, case)
        save_json(args.result, result)
        print(json.dumps({"ok": True, "status": result.get("status"),
                          "pending_fields": result.get("pending_fields")},
                         ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "answer-template":
        result = load_json(args.result)
        case = load_json(args.case)
        template = build_answer_template(case, result)
        save_json(args.out, template)
        print(json.dumps({"ok": True, "out": args.out,
                          "pending_fields": [k for k in template
                                             if not k.startswith("_")]},
                         ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "validate":
        result = load_json(args.result)
        case = load_json(args.case) if args.case else None
        docs = collect_docs(args.work) if args.work else None
        report = validate(result, case, docs)
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if report["ok"] else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
