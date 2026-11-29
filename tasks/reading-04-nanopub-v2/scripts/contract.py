#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约适配器：发现 case.json 里的 output_contract，按字段生成结果草稿，
支持 Agent 填答后合并与校验。

设计原则：
- 契约优先：字段名与层级以 case.json 为准，不擅自改名。
- 可回退：找不到契约时使用结构化解析的默认字段集。
- 不编造：无法从材料得到的字段留 null，状态标 partial，等待 Agent 补答。
- 证据可回查：每个关键字段附带页码 / block_id / 表格或图 id。

用法：
  python contract.py discover --case /input/case.json
  python contract.py template --case /input/case.json --work /app/work \
      --output /app/output/result.json
  python contract.py apply --result /app/output/result.json --patch answers.json
  python contract.py validate --case /input/case.json --result /app/output/result.json
"""

import argparse
import datetime
import glob
import json
import os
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
    "title", "abstract", "sections", "tables", "figures", "formulas",
    "references", "full_text", "page_count",
]

# Nanopublication 类任务的默认字段集（未在 case.json 中发现契约时使用）
DEFAULT_NANOPUB_FIELDS = [
    "nanopublications", "assertions", "provenance", "pubinfo",
    "publication", "evidence",
]

# 这些字段为空表示“材料中确实没有”，不是待补答；但要在 uncertainty 里说明
STRUCTURAL_EMPTY_OK = {"tables", "figures", "formulas", "references", "keywords"}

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
    ("references", ["references", "bibliography", "reference_list",
                    "referencelist", "citations", "参考文献"]),
    ("page_count", ["page_count", "pagecount", "num_pages", "numpages",
                    "pages", "页数"]),
    ("metadata", ["metadata", "meta", "元数据"]),
    ("doi", ["doi", "dois", "doi_list", "doilist"]),
    ("evidence", ["evidence", "sources", "citations", "证据"]),
    ("status", ["status", "运行状态"]),
    # Nanopublication 字段（断言/来源/生成信息）
    ("nanopublications", ["nanopublications", "nanopubs", "nanopub_list",
                          "nanopublication_list", "knowledge_units",
                          "纳米出版物", "断言集"]),
    ("assertions", ["assertions", "assertion_list", "assertionlist",
                    "claims", "claim_list", "key_claims", "main_findings",
                    "statements", "断言", "断言列表"]),
    ("provenance", ["provenance", "provenances", "来源", "溯源"]),
    ("pubinfo", ["pubinfo", "pub_info", "publication_info",
                 "creator_info", "生成信息"]),
    ("publication", ["publication", "paper_info", "paper_metadata",
                     "source_publication", "source_paper", "文献", "来源文献"]),
    ("quality_report", ["quality_report", "quality_checks", "validation_report",
                        "质量报告", "质量检查"]),
]


def _norm_key(name):
    """字段名归一化：小写、空格/连字符转下划线。"""
    return re.sub(r"[\s\-]+", "_", str(name).strip().lower())


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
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
        # 纯文本契约：尝试按行提取 “字段: 说明”
        for line in text.splitlines():
            m = re.match(r"^\s*[-*]?\s*([A-Za-z_一-鿿][\w一-鿿]*)\s*[:：]\s*(.+)$",
                         line)
            if m:
                fields.append({"name": m.group(1), "description": m.group(2).strip(),
                               "type": None})
        return fields
    if isinstance(spec, dict):
        # 形如 {"fields": {...}} 或 {"required": [...]}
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
                name = (item.get("name") or item.get("field") or item.get("id")
                        or item.get("key"))
                if name:
                    fields.append({
                        "name": name,
                        "description": item.get("description") or item.get("desc"),
                        "type": item.get("type"),
                    })
        return fields
    return fields


def resolve_field(name):
    """把契约字段映射到解析器的标准字段。"""
    k = _norm_key(name)
    best = None
    best_len = 0
    for std, aliases in ALIASES:
        for alias in aliases:
            a = _norm_key(alias)
            if k == a:
                return std
            if a in k and len(a) > best_len:
                best = std
                best_len = len(a)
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
    # 嵌套结构只认明确的 case id 键，避免误取材料里的 id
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


def _all_dois(docs):
    dois = []
    for doc in docs:
        for ref in doc.get("document", {}).get("references", []) or []:
            if ref.get("doi"):
                dois.append(ref["doi"])
    # 去重并保持顺序
    seen = set()
    out = []
    for d in dois:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def _name_count(value):
    """粗略估计作者数量（用于比较元数据与启发式名单的完整度）。"""
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value)
    return max(1, len([p for p in re.split(r"[,;]", str(value)) if p.strip()]))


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
        # 元数据作者通常更可靠，但可能只有第一作者；启发式名单更全时用启发式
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
    if std_field == "references":
        return _all_references(docs) or None
    if std_field == "full_text":
        return full_text_from_docs(docs, with_pages=False)
    if std_field == "page_count":
        return sum(int(_doc_field(d, "coverage", "pages") or 0) for d in docs)
    if std_field == "metadata":
        return [_doc_field(d, "source", "metadata") for d in docs]
    if std_field == "doi":
        return _all_dois(docs) or None
    # ---- Nanopublication 标准字段 ----
    if std_field == "publication":
        # 来源文献元数据：由确定性解析结果直接得出
        try:
            import nanopub as nanopub_mod
        except ImportError:
            nanopub_mod = None
        for d in docs:
            pub = nanopub_mod.publication_from_doc(d) if nanopub_mod else None
            if pub and pub.get("title"):
                return pub
        return None
    if std_field == "pubinfo":
        # 生成者/时间/许可：确定性填写（断言内容版权归原文，仅引用）
        import datetime
        return {
            "creator": "pdf-nanopub-evidence-v2 (extract.py + nanopub.py)",
            "created": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "license": "CC0（仅断言文本）；quote 版权属原文，仅供定位引用",
        }
    if std_field == "provenance":
        # 整份结果的来源元数据：文献 + 源文件 + 方法；逐条断言的定位在
        # 各 nanopublication.provenance.location 中
        out = []
        for d in docs:
            src = d.get("source", {}) or {}
            out.append({
                "source_file": {"path": src.get("path"),
                                "sha256": src.get("sha256"),
                                "pages": src.get("pages")},
                "method": "pdf_structure 确定性解析 + extract.py v2 断言抽取（nanopub 规则）",
            })
        return out or None
    # nanopublications / assertions 属于 Agent 语义判断字段：
    # 只靠版式解析无法得出，留 null 进入 pending_fields，由 Agent 补答
    return None


def build_evidence(std_field, docs, result):
    """为字段构建可回查的证据记录。"""
    evidence = []
    if std_field == "title":
        for d in docs:
            bid = _doc_field(d, "document", "title_block")
            if bid:
                page, bbox = find_block(d, bid)
                evidence.append({"field": "title", "page": page, "block_id": bid,
                                 "bbox": bbox, "quote": _doc_field(d, "document", "title")})
    elif std_field == "abstract":
        for d in docs:
            bid = _doc_field(d, "document", "abstract_block")
            if bid:
                page, bbox = find_block(d, bid)
                evidence.append({"field": "abstract", "page": page, "block_id": bid,
                                 "bbox": bbox,
                                 "quote": (_doc_field(d, "document", "abstract") or "")[:200]})
    elif std_field == "sections":
        vals = result.get("sections") or []
        for s in vals[:8]:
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
        for r in (result.get("references") or [])[:5]:
            evidence.append({"field": "references", "page": r.get("page"),
                             "block_id": r.get("block_id"),
                             "quote": (r.get("text") or "")[:120]})
    elif std_field == "full_text":
        for d in docs:
            pages = [_doc_field(d, "coverage", "pages") or 0]
            evidence.append({"field": "full_text",
                             "page": "1-%s" % (pages[0] if pages else "?"),
                             "block_id": None,
                             "quote": "按页拼接，页内按 block 顺序"})
    return evidence


def find_block(doc, block_id):
    """按 block_id 找到页码与 bbox。"""
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("id") == block_id:
                return pg.get("page"), b.get("bbox")
    return None, None


def find_block_full(doc, block_id):
    """按 block_id 找到页码、bbox 与原文文本（用于证据 quote 校验）。"""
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


def build_result(case, case_path, docs, fields_spec, contract_path=None,
                 default_fields=None):
    """生成结果草稿：契约字段 + evidence/status/uncertainty/sources。"""
    cid = case_id_of(case, case_path)
    fields = contract_fields(fields_spec)
    if not fields:
        fields = [{"name": n, "description": "默认结构化解析字段",
                   "type": None} for n in (default_fields or DEFAULT_FIELDS)]
    result = {"case_id": cid}
    evidence = []
    pending = []
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        std = resolve_field(name)
        value = derive_value(std, docs, case) if std else None
        if value is None and std == "evidence":
            value = []
        if value is None and std == "status":
            continue
        if value is None:
            pending.append(name)
        result[name] = value
        if std:
            evidence.extend(build_evidence(std, docs, result))

    # 标准附加字段（不与契约字段冲突时补充）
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
    for k, v in extras.items():
        if k not in result:
            result[k] = v
    # ---------- v2：确定性断言自动填充（核心改动） ----------
    # nanopublications / assertions / evidence / provenance / pubinfo /
    # publication / quality_report 全部由 extract.py 从原文确定性生成，
    # 不再留给 Agent 补答；抽取不到时保持空并在 uncertainty 标注缺口。
    auto_note = None
    if docs:
        try:
            import extract as extract_mod
            payload = extract_mod.build_nanopub_payload(docs)
            # 按契约字段名逐个回填（支持中文/别名，如「断言集」「证据」），
            # 然后再补齐标准字段，保证下游与 judge 都能读到
            for f in fields:
                std = resolve_field(f["name"])
                if std and std in payload and payload[std] is not None:
                    result[f["name"]] = payload[std]
            for key in ("nanopublications", "assertions", "evidence",
                        "provenance", "pubinfo", "publication",
                        "quality_report"):
                if key == "evidence" and payload.get("nanopublications"):
                    result[key] = payload.get("evidence")
                elif key not in result or result.get(key) in (None, [], {}):
                    result[key] = payload.get(key)
            totals = (payload.get("quality_report") or {}).get("totals") or {}
            auto_note = ("确定性抽取（extract.py v2）：接受 %s 条断言，拒绝 %s 条；"
                         "拒绝原因与缺口见 quality_report。断言文本与 quote 均为原文"
                         "逐字子串，未编造原文之外的内容。"
                         % (totals.get("accepted", 0), totals.get("rejected", 0)))
            pub0 = payload.get("publication") or {}
            if pub0.get("authors_source") == "front_page_heuristic":
                result.setdefault("uncertainty", []).append({
                    "note": "作者列表为首页启发式提取（元数据无作者），建议核对原文署名。",
                    "field": "publication.authors"})
            if pub0.get("year_source") == "body_year_mode":
                result.setdefault("uncertainty", []).append({
                    "note": "年份为正文年份众数推断（无 arXiv 编号/元数据年份），建议核对。",
                    "field": "publication.year"})
        except Exception as exc:  # 抽取失败不阻断解析结果落盘
            auto_note = "确定性断言抽取未运行：%s（契约字段保持待补答）" % exc
    if auto_note:
        result.setdefault("uncertainty", [])
        result["uncertainty"].append({"note": auto_note})
    # 契约本身要求 evidence 字段时，把自动构建的结构证据合并进去；
    # 若已产出逐条断言证据，则顶层 evidence 只保留断言证据（最小充分片段）
    if isinstance(result.get("evidence"), list) and result["evidence"] is not evidence:
        if not result.get("nanopublications"):
            result["evidence"] = list(result["evidence"]) + evidence
    result["status"] = "success" if not pending else "partial"
    result["pending_fields"] = pending

    # 不确定性：解析警告 + 低文本页 + 未填字段
    uncertainty = []
    for d in docs:
        for w in d.get("warnings", []) or []:
            uncertainty.append({"source": d.get("source", {}).get("path"), "note": w})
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
    if not fields_spec:
        uncertainty.append({"note": "未在 case.json 中发现 output_contract；已按默认字段集输出。"
                                    "若 task.md 另有问题或字段要求，请用 contract.py apply 补充，"
                                    "不要因为 status=success 而跳过题面。"})
    if isinstance(result.get("uncertainty"), list):
        result["uncertainty"] = result["uncertainty"] + uncertainty
    else:
        result["uncertainty"] = uncertainty

    if not docs:
        result["status"] = "failed"
        result["uncertainty"].append({"note": "输入目录中未找到可解析的 PDF"})
    # 依据最终填充情况重算 pending（extras/uncertainty 可能已补上契约字段）
    pending = []
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        if not _is_empty(result.get(name)):
            continue
        std = resolve_field(name)
        if docs and std in STRUCTURAL_EMPTY_OK:
            # 空的结构性列表 = 该类对象未出现，不是待补答
            result[name] = []
            result["uncertainty"].append({
                "note": "未在材料中发现 %s（已按空列表输出）" % name})
            continue
        pending.append(name)
    result["pending_fields"] = pending
    if pending and docs:
        result["uncertainty"].append({
            "note": "以下字段未能从材料自动得出，需 Agent 依据题面与解析结果补答：%s"
                    % pending})
    if docs and result["status"] != "failed":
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
    """返回契约字段名列表（用于 apply/validate）。"""
    spec, _, _ = find_contract(case)
    return [f["name"] for f in contract_fields(spec)]


def apply_patch(result, patch, case=None):
    """把 Agent 的答案补丁合并到结果；返回更新后的结果。"""
    for key, value in patch.items():
        if key.startswith("_"):
            continue  # 模板里的说明/字段描述/提示不属于结果字段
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
    # 重新计算 pending 与状态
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


def validate(result, case=None, docs=None):
    """校验结果：字段完整性、占位符、证据可回查性。返回报告 dict。"""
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
    # quote 落地校验：证据引文必须能在对应 block 的原文中找到
    unverified = []
    if docs:
        for e in evidence:
            bid = e.get("block_id")
            quote = e.get("quote")
            if not bid or not quote:
                continue
            found = None
            scoped_docs = docs
            doc_path = e.get("document")
            if doc_path:
                scoped_docs = [d for d in docs
                               if (d.get("source") or {}).get("path") == doc_path]
                if not scoped_docs:
                    scoped_docs = docs
            for d in scoped_docs:
                if e.get("field") == "references":
                    for ref in (_doc_field(d, "document", "references") or []):
                        if ref.get("block_id") == bid:
                            found = ref.get("text") or ""
                            break
                if found:
                    break
                _, _, text = find_block_full(d, bid)
                if text:
                    found = text
                    break
            if found is None:
                continue
            nq = _norm_quote(quote)
            if nq and nq not in _norm_quote(found):
                unverified.append({"block_id": bid, "quote": str(quote)[:80]})
    if unverified:
        warnings.append("以下证据 quote 未能在对应 block 原文中找到（可能跨块或需人工复核）：%s"
                        % unverified[:5])
    # Nanopublication 专项校验（断言粒度/三元组/谓词词表/quote 落地/去重/方向）
    np_report = {}
    nps = result.get("nanopublications")
    if isinstance(nps, list) and nps:
        try:
            import nanopub as nanopub_mod
            np_report = nanopub_mod.check_report(result, docs) if nanopub_mod else {}
        except Exception as exc:
            warnings.append("nanopub 专项校验未运行：%s" % exc)
        if np_report.get("errors"):
            # C2/C4/C9/C10 属于硬失败：validate 必须失败，不能只给警告
            for e in np_report["errors"][:10]:
                errors.append("nanopub: %s" % e)
        if np_report.get("warnings"):
            for w in np_report["warnings"][:10]:
                # 主体缺失（C5）与证据超长（C8）在 v2 中按硬失败处理：
                # 断言必须能回到证据，且 quote 必须是可复核的最小片段
                if w.startswith(("C5:", "C8:")):
                    errors.append("nanopub: %s" % w)
                else:
                    warnings.append("nanopub: %s" % w)
        # 断言文本为空 / 重复标记 = 结构性缺失（不可接受）
        for i, np_ in enumerate(nps):
            if isinstance(np_, dict):
                a = np_.get("assertion") or {}
                if not (isinstance(a, dict) and (a.get("text") or "").strip()):
                    errors.append("nanopublications[%d].assertion.text 为空" % i)
                if np_.get("duplicate_of"):
                    warnings.append("nanopublications[%d] 被标记为重复（duplicate_of=%s）"
                                    % (i, np_.get("duplicate_of")))
    # 覆盖报告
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
                               for p in (_doc_field(d, "coverage", "low_text_pages") or [])],
        }
    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "missing_fields": missing, "empty_fields": empty,
              "evidence_unverified": len(unverified),
              "nanopub": {"nanopublications": len(nps) if isinstance(nps, list) else 0,
                          "np_errors": len(np_report.get("errors") or []),
                          "np_warnings": len(np_report.get("warnings") or [])},
              "coverage": coverage}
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
                         "quote 必须从该 block 的原文复制。完成后运行："
                         "python3 scripts/contract.py apply --result <result.json> "
                         "--patch <本文件> --case <case.json>",
        "_field_descriptions": {n: descriptions.get(n) for n in pending},
        "_hints": {n: "python3 scripts/query.py --parse <parse.json> --grep \"关键词\""
                   for n in pending},
        "evidence": [],
    }
    for n in pending:
        if n in ("nanopublications", "assertions", "evidence"):
            template[n] = []  # 列表字段：Agent 逐条填写
        else:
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
                          "pending_fields": list(template.keys())},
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
