#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约适配器（model-first v4，学术语言润色）。

与 v3 的关键差异：
- v3：baseline.py 用规则自动生成 revised_text / changes，run_case 直接交付 success。
- v4：脚本**不生成任何润色正文**。run_case 只填结构字段、原文坐标、受保护
  token 与证据包；revised_text / changes / terminology_table / confirm_items /
  style_notes / change_summary 等语义字段由执行模型写入 answers.json。
- apply 合并模型答案后，现场重算 preservation_audit / section_map / evidence /
  quality_checks，并重新判定 status；模型自报的审计结果一律忽略。
- validate 对“文本有改动但无记录”“记录无法回查”“编造 quote”“强度跨层”
  “数字/单位/引用/图表被改”报错。

字段名仍以 case.json 的 output_contract 为准：
- 名称别名 + 描述关键词双通道映射到标准字段；
- 未知字段不猜：保持 pending，并在 uncertainty 说明；
- evidence.quote 由 apply 从 changes 的 original 自动派生，必须能回查原文。

用法：
  python3 contract.py discover --case /input/case.json
  python3 contract.py apply --result /app/output/result.json \
      --patch /app/work/answers.json --case /input/case.json --work /app/work
  python3 contract.py finalize --result /app/output/result.json \
      --case /input/case.json --work /app/work
  python3 contract.py validate --result /app/output/result.json \
      --case /input/case.json --work /app/work
  python3 contract.py export --result /app/output/result.json \
      --field revised_text --out /app/output/revised.md
"""

import argparse
import datetime
import difflib
import glob
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import checks  # noqa: E402
import document  # noqa: E402
import preservation  # noqa: E402
import section_style  # noqa: E402

TOOL_VERSION = "4.0.0"
STATUS_VALUES = {"success", "partial", "undetermined", "refused", "failed"}

CONTRACT_KEYS = [
    "output_contract", "outputContract", "output_schema", "outputSchema",
    "required_outputs", "requiredOutputs", "deliverables", "result_schema",
    "resultSchema", "outputs",
]

DEFAULT_FIELDS = [
    "revised_text", "changes", "terminology_table", "preservation_audit",
    "section_map", "evidence", "sources", "input_stats", "confirm_items",
    "style_notes",
]

# 这些字段为空表示“材料中确实没有”，不是待补答
STRUCTURAL_EMPTY_OK = {"confirm_items", "style_notes", "terminology_table",
                       "quality_checks", "changes", "evidence", "section_map",
                       "change_summary"}
EMPTY_NOTE_FIELDS = {"terminology_table"}

# 由 apply/finalize 现场计算的字段：模型不得自行声明，写了也会被忽略
AUTO_FIELDS = {"preservation_audit", "section_map", "evidence",
               "quality_checks", "sources", "input_stats"}

# 必须由模型写入 / 判断的字段
REQUIRED_MODEL_FIELDS = ("revised_text", "changes")
MODEL_JUDGMENT_FIELDS = {"translated_text", "bilingual_alignment"}

# 字段别名（名称→标准字段；长别名优先匹配）
ALIASES = [
    ("revised_text", ["revised_text", "polished_text", "polished_manuscript",
                      "revised_manuscript", "revised_draft", "final_text",
                      "final_manuscript", "rewritten_text", "edited_text",
                      "edited_manuscript", "corrected_text", "proofread_text",
                      "润色后文本", "修改后文本", "改后文本", "终稿", "终稿全文",
                      "润色稿", "润色结果", "修改后全文"]),
    ("revised_sections", ["revised_sections", "section_texts", "per_section_text",
                          "polished_sections", "section_revisions",
                          "分节文本", "分节润色"]),
    ("revised_paragraphs", ["revised_paragraphs", "paragraph_revisions",
                            "paragraph_texts", "逐段改文", "段落修订"]),
    ("changes", ["changes", "change_records", "change_record", "edits",
                 "edit_log", "edit_records", "modifications", "revision_records",
                 "revision_notes", "change_list", "sentence_edits", "revisions",
                 "revision_list", "modification_records", "revision_log",
                 "change_log", "edits_list", "revision_table", "edit_table",
                 "differences", "diff",
                 "修改记录", "修改说明", "逐句修改", "改动说明", "修改清单",
                 "修改条目", "编辑记录", "差异清单", "修改表"]),
    ("terminology_table", ["terminology_table", "term_table", "terminology",
                           "terms", "glossary", "term_list", "术语表",
                           "术语对照表", "术语列表"]),
    ("preservation_audit", ["preservation_audit", "conservation_audit",
                            "protection_audit", "preservation_report",
                            "semantic_preservation", "protected_token_audit",
                            "conservation_report", "守恒审计", "语义守恒",
                            "保护项审计", "守恒检查", "数字与限定词审计"]),
    ("section_map", ["section_map", "section_audit", "section_structure",
                     "section_profile", "章节结构", "分节结构", "分节审计"]),
    ("evidence", ["evidence", "proofs", "evidence_map", "source_map",
                  "fact_map", "source_evidence", "证据", "证据链",
                  "来源映射"]),
    ("sources", ["sources", "input_sources", "source_files", "inputs",
                 "materials_used", "material_sources", "来源", "输入来源"]),
    ("input_stats", ["input_stats", "stats", "input_statistics",
                     "document_stats", "input_summary", "统计", "输入统计"]),
    ("translated_text", ["translated_text", "translation", "english_version",
                         "chinese_version", "译文", "翻译稿"]),
    ("bilingual_alignment", ["bilingual_alignment", "alignment",
                             "bilingual_pairs", "sentence_alignment",
                             "双语对照", "中英对照", "句对齐", "双语对齐"]),
    ("style_notes", ["style_notes", "style_analysis", "style_guide", "notes",
                     "风格说明", "风格分析", "修订说明"]),
    ("confirm_items", ["confirm_items", "manual_confirmation",
                       "pending_confirmations", "manual_review",
                       "needs_confirmation", "issues", "problems",
                       "open_questions", "待确认项", "人工确认项",
                       "人工复核项", "待确认问题", "问题清单"]),
    ("change_summary", ["change_summary", "summary_of_changes",
                        "revision_summary", "summary", "overview", "修改摘要",
                        "修改概述", "修订摘要", "变更摘要"]),
    ("quality_checks", ["quality_checks", "quality_check", "checks",
                        "self_check", "consistency_check",
                        "conservation_check", "quality_report",
                        "质量检查", "自检"]),
    ("status", ["status", "run_status", "运行状态", "状态"]),
    ("uncertainty", ["uncertainty", "uncertainties", "limitations", "caveats",
                     "anomalies", "exceptions", "warnings",
                     "不确定性", "不确定性说明", "边界说明", "边界与异常"]),
]

DESC_HINTS = [
    ("revised_text", ("润色后", "改后", "修改后", "终稿", "完整文本",
                      "polished", "revised text", "edited text", "final text",
                      "full text", "corrected text", "proofread")),
    ("changes", ("修改记录", "逐条", "修改说明", "change record", "list of edits",
                 "edit log", "modification", "revision record", "diff")),
    ("terminology_table", ("术语", "terminolog", "glossary")),
    ("translated_text", ("译文", "translation", "英文版", "中文版",
                         "target language")),
    ("bilingual_alignment", ("双语", "对照", "bilingual", "alignment",
                             "中英")),
    ("preservation_audit", ("守恒", "preservation", "protected token",
                            "数字/引用", "限定词", "conservation audit")),
    ("section_map", ("章节", "section", "分节", "语域")),
    ("evidence", ("证据", "evidence", "quote")),
    ("sources", ("来源", "source", "input file", "sha-256", "sha256")),
    ("input_stats", ("统计", "statistic", "counts", "字数")),
    ("confirm_items", ("人工确认", "确认项", "confirm", "manual review",
                       "问题清单", "issue", "problem")),
    ("style_notes", ("风格", "语域", "style", "register")),
    ("change_summary", ("修改摘要", "修订摘要", "变更摘要", "change summary",
                        "revision summary", "summary of changes")),
    ("uncertainty", ("不确定", "uncertain", "限制", "limitation", "caveat",
                     "缺口", "边界", "异常", "anomal", "exception")),
    ("status", ("状态", "status")),
]

TERM_HINT_KEYS = ["terminology", "term_table", "glossary", "terms", "术语表",
                  "terminology_hints", "term_list"]


# ------------------------------------------------------------------ 基础工具

def _norm_key(name):
    return re.sub(r"[\s\-]+", "_", str(name).strip().lower())


def load_json(path):
    # utf-8-sig 兼容带 BOM 的 case.json
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip() in ("__FILL__", "TODO", "待填写")
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def find_case_file(input_dir):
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
        for line in text.splitlines():
            m = re.match(r"^\s*[-*]?\s*([A-Za-z_一-鿿][\w一-鿿]*)\s*[:：]\s*(.+)$",
                         line)
            if m:
                fields.append({"name": m.group(1), "description": m.group(2).strip(),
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


def resolve_field(name, description=None):
    """契约字段 → 标准字段：名称别名优先，描述关键词兜底。"""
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
    if best:
        return best
    if description:
        d = str(description).lower()
        for std, kws in DESC_HINTS:
            for kw in kws:
                if kw in d:
                    return std
    return None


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


def _term_hints(case):
    for key in TERM_HINT_KEYS:
        val = case.get(key) if isinstance(case, dict) else None
        if val is None:
            val = _find_key_recursive(case, (key,))
        if isinstance(val, list):
            return val
    return None


def _case_constraints(case):
    keys = ("genre", "document_type", "doc_type", "audience", "target_style",
            "target_language", "style_guide", "requirements", "instructions",
            "constraints")
    out = {}
    if isinstance(case, dict):
        for k in keys:
            v = case.get(k)
            if v is None:
                v = _find_key_recursive(case, (k,))
            if v not in (None, ""):
                out[k] = v
    return out


def derive_value(std_field, docs, case):
    """可从材料确定性得到的结构字段。"""
    if not docs:
        return None
    if std_field == "sources":
        return [{
            "path": d.get("source", {}).get("path"),
            "sha256": d.get("source", {}).get("sha256"),
            "kind": d.get("source", {}).get("kind"),
            "chars": d.get("source", {}).get("chars"),
        } for d in docs]
    if std_field == "input_stats":
        return {
            "documents": len(docs),
            "paragraphs": sum(d.get("stats", {}).get("paragraphs", 0) for d in docs),
            "sentences": sum(d.get("stats", {}).get("sentences", 0) for d in docs),
            "words": sum(d.get("stats", {}).get("words", 0) for d in docs),
            "language": {Path(d["source"]["path"]).name:
                         d.get("stats", {}).get("language") for d in docs},
        }
    return None


def _empty_for(std):
    if std in ("changes", "terminology_table", "section_map", "evidence",
               "confirm_items", "style_notes", "bilingual_alignment",
               "sources"):
        return []
    if std in ("input_stats", "quality_checks"):
        return {}
    if std == "preservation_audit":
        return {"status": "not_run",
                "note": "model-first：尚未收到模型修订文本，审计未运行。"}
    return ""


# ------------------------------------------------------------------ 结果组装

def build_result(case, case_path, docs, fields_spec, contract_path=None,
                 seed=None):
    """生成 model-first 结果：结构字段由脚本填，语义字段留空待模型。

    seed 可以包含脚本已确定的字段（sources/input_stats/section_map/
    terminology_table/style_notes/preservation_audit 等）；revised_text /
    changes 等语义字段必须留空，由执行模型在 answers.json 写入。
    """
    cid = case_id_of(case, case_path)
    fields = contract_fields(fields_spec)
    if not fields:
        fields = [{"name": n, "description": "默认润色任务字段", "type": None}
                  for n in DEFAULT_FIELDS]
    seed = seed or {}
    result = {"case_id": cid}
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        std = resolve_field(name, f.get("description"))
        if std in ("status", "uncertainty"):
            result[name] = [] if std == "uncertainty" else None
            continue
        value = seed.get(std) if std in seed else None
        if _is_empty(value):
            value = derive_value(std, docs, case)
        if _is_empty(value) and std in AUTO_FIELDS:
            value = _empty_for(std)
        if value is None:
            value = _empty_for(std)
        result[name] = value

    extras = {
        "uncertainty": list(seed.get("uncertainty") or []),
        "tool_log": [{
            "action": "ingest+evidence-pack",
            "tool": "document+evidence_pack",
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }],
        "_meta": {
            "tool_version": TOOL_VERSION,
            "design": "model-first",
            "contract_path": contract_path,
            "contract_found": bool(fields_spec),
            "case_file": str(case_path) if case_path else None,
            "field_count": len(fields),
            "semantic_fields_pending": [],
        },
    }
    for k, v in extras.items():
        if k not in result:
            result[k] = v
    if not _is_empty(seed.get("style_notes")) and "style_notes" not in result:
        result["style_notes"] = seed["style_notes"]
    # 证据字段即使契约未列名也随结果交付（额外字段不影响契约校验）
    for extra in ("preservation_audit", "section_map", "evidence",
                  "quality_checks", "change_summary"):
        if extra not in result:
            result[extra] = seed.get(extra) if not _is_empty(seed.get(extra)) \
                else _empty_for(extra)

    uncertainty = list(seed.get("uncertainty") or [])
    if not fields_spec:
        uncertainty.append({
            "note": "未在 case.json 中发现 output_contract；已按默认润色字段输出。"
                    "若 task.md 另有字段要求，可用 contract.py apply 补充。"})
    if not docs:
        uncertainty.append({"note": "输入目录中未找到可摄取的材料文件"
                                    "（.txt/.md/.tex/.docx/.pdf）"})
    result["uncertainty"] = uncertainty
    for f in fields:
        if resolve_field(f["name"], f.get("description")) == "uncertainty":
            result[f["name"]] = uncertainty

    for f in fields:
        name = f["name"]
        std = resolve_field(name, f.get("description"))
        if std in STRUCTURAL_EMPTY_OK and name in result and _is_empty(result[name]):
            result[name] = []
            if std in EMPTY_NOTE_FIELDS:
                result["uncertainty"].append({
                    "note": "材料中未发现 %s 内容（已按空列表输出）" % name})

    pending = []
    for f in fields:
        name = f["name"]
        std = resolve_field(name, f.get("description"))
        if name in ("case_id", "caseId") or std == "status":
            continue
        if std in AUTO_FIELDS:
            continue
        if _is_empty(result.get(name)) and std not in STRUCTURAL_EMPTY_OK:
            pending.append(name)
    result["pending_fields"] = pending
    status = "success" if not pending else "partial"
    if not docs:
        status = "failed"
    result["status"] = status
    for f in fields:
        if resolve_field(f["name"], f.get("description")) == "status":
            result[f["name"]] = status
    if pending:
        result["uncertainty"].append({
            "note": "以下契约字段需要执行模型写入 answers.json 后 apply 补答：%s"
                    % pending})
    semantic = []
    for std in REQUIRED_MODEL_FIELDS:
        if _is_empty(seed.get(std)):
            semantic.append(std)
    for std in MODEL_JUDGMENT_FIELDS:
        if any(resolve_field(f["name"], f.get("description")) == std
               for f in fields) and _is_empty(seed.get(std)):
            semantic.append(std)
    result["_meta"]["semantic_fields_pending"] = semantic
    result["uncertainty"].append({
        "note": "model-first：revised_text 与 changes 由执行模型真实撰写；"
                "脚本不生成润色正文，也不把规则替换冒充模型改写。"})
    return result


def contract_key_names(case):
    spec, _, _ = find_contract(case)
    return [f["name"] for f in contract_fields(spec)]


def canonical_result(result, case=None):
    """把契约字段映射成标准字段视图（供 checks/validate/export 使用）。"""
    view = dict(result)
    if not case:
        return view
    for f in contract_fields(find_contract(case)[0]):
        name = f["name"]
        std = resolve_field(name, f.get("description"))
        if not std or name == std:
            continue
        value = result.get(name)
        if not _is_empty(value) and _is_empty(view.get(std)):
            view[std] = value
    return view


def set_status(result, case, status):
    result["status"] = status
    if case:
        for f in contract_fields(find_contract(case)[0]):
            if resolve_field(f["name"], f.get("description")) == "status":
                result[f["name"]] = status
    return result


def _contract_names_for_std(case, std):
    names = []
    for f in contract_fields(find_contract(case)[0]):
        if resolve_field(f["name"], f.get("description")) == std:
            names.append(f["name"])
    return names


def sync_contract_aliases(result, patch, case):
    """把补丁中的标准字段同步到契约字段名（以及反向）。"""
    if not case:
        return result
    for key, value in patch.items():
        if key.startswith("_") or key == "status":
            continue
        std = resolve_field(key)
        if not std:
            continue
        result[std] = result.get(key, value)
        for name in _contract_names_for_std(case, std):
            if name != std:
                result[name] = result[std]
    return result


# ------------------------------------------------------------------ 修订文本组装

def _raw_paragraph_text(p):
    """段落原文；Markdown 标题保留 `#` 前缀，便于拼回可编辑稿。"""
    text = p.get("text") or ""
    prefix = p.get("prefix")
    if prefix and text and not text.startswith("#"):
        return "%s %s" % (prefix, text)
    return text


def _compose_sections(mapping, docs):
    """{文件名: 正文} → `## 文件名` 分隔的完整文本；缺省文件用原文。"""
    parts = []
    seen = set()
    for d in docs or []:
        fname = Path(d["source"]["path"]).name
        body = mapping.get(fname)
        if body is None:
            body = "\n\n".join(_raw_paragraph_text(p)
                               for p in d.get("paragraphs") or [])
        else:
            seen.add(fname)
        parts.append("## %s\n\n%s" % (fname, str(body).strip()))
    # 映射里有、材料里没有的文件：保留内容但标注文件名
    for fname, body in mapping.items():
        if fname in seen:
            continue
        parts.append("## %s\n\n%s" % (fname, str(body).strip()))
    return "\n\n".join(parts)


def _compose_paragraphs(items, docs):
    """[{file, paragraph, text}] → 完整文本；未列出的段落保持原文。"""
    if not docs:
        return ""
    by_file = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        fname = it.get("file")
        idx = it.get("paragraph")
        text = it.get("text")
        if not fname or idx is None or text is None:
            continue
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            continue
        by_file.setdefault(fname, {})[idx] = str(text)
    parts = []
    for d in docs:
        fname = Path(d["source"]["path"]).name
        replacements = by_file.get(fname) or {}
        paras = []
        for p in d.get("paragraphs") or []:
            paras.append(replacements.get(p.get("index"),
                                           _raw_paragraph_text(p)))
        parts.append("## %s\n\n%s" % (fname, "\n\n".join(paras)))
    return "\n\n".join(parts)


def compose_revised(result, docs):
    """把模型答案组装成完整 revised_text。

    优先级：revised_text（字符串/字典）> revised_sections > revised_paragraphs。
    只做结构拼接，不改写任何内容。
    """
    rt = result.get("revised_text")
    if isinstance(rt, str) and rt.strip():
        text = rt
        # 单文件且模型没写 `## 文件名` 时补标题，便于逐文件核对
        if docs and len(docs) == 1 and not re.search(r"(?m)^##\s+\S+\.\w+\s*$", text):
            fname = Path(docs[0]["source"]["path"]).name
            text = "## %s\n\n%s" % (fname, text.strip())
        return text
    if isinstance(rt, dict) and rt:
        return _compose_sections({str(k): v for k, v in rt.items()}, docs)
    rs = result.get("revised_sections")
    if isinstance(rs, dict) and rs:
        return _compose_sections({str(k): v for k, v in rs.items()}, docs)
    rp = result.get("revised_paragraphs")
    if isinstance(rp, list) and rp:
        return _compose_paragraphs(rp, docs)
    return ""


def align_revised(docs, revised_text):
    """把 revised_text 按文件/段落对齐回原文坐标。

    返回 ({(doc_index, paragraph): revised_paragraph_text}, report)。
    段落数一致时按顺序映射；不一致时用 difflib 做段落级对齐，未匹配段落
    保留原文，并在 report 中标注 approximate。
    """
    sections = checks._split_revised_sections(revised_text)
    if not sections and docs and len(docs) == 1:
        sections = {Path(docs[0]["source"]["path"]).name: revised_text}
    mapping, details = {}, []
    for di, d in enumerate(docs):
        fname = Path(d["source"]["path"]).name
        body = sections.get(fname)
        if body is None:
            details.append({"file": fname, "status": "missing_section",
                            "matched": 0,
                            "total": len(d.get("paragraphs") or [])})
            for p in d.get("paragraphs") or []:
                mapping[(di, p.get("index"))] = p.get("text") or ""
            continue
        orig = [p.get("text") or "" for p in d.get("paragraphs") or []]
        rev = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        if len(orig) == len(rev):
            for p, text in zip(d.get("paragraphs") or [], rev):
                mapping[(di, p.get("index"))] = text
            details.append({"file": fname, "status": "exact",
                            "matched": len(rev), "total": len(orig)})
            continue
        sm = difflib.SequenceMatcher(
            None, [document.norm_ws(x) for x in orig],
            [document.norm_ws(x) for x in rev], autojunk=False)
        matched = 0
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    mapping[(di, (d["paragraphs"])[i1 + k].get("index"))] = \
                        rev[j1 + k]
                    matched += 1
            elif tag == "replace":
                for k in range(min(i2 - i1, j2 - j1)):
                    mapping[(di, (d["paragraphs"])[i1 + k].get("index"))] = \
                        rev[j1 + k]
                    matched += 1
        for p in d.get("paragraphs") or []:
            key = (di, p.get("index"))
            if key not in mapping:
                mapping[key] = p.get("text") or ""
        details.append({"file": fname, "status": "approximate",
                        "matched": matched, "total": len(orig),
                        "revised_paragraphs": len(rev)})
    overall = "exact"
    if any(x["status"] != "exact" for x in details):
        overall = "approximate"
    return mapping, {"status": overall, "documents": details}


def derive_evidence(changes):
    """从修改记录派生 evidence：quote 用 original，保证可回查。"""
    out, seen = [], set()
    for c in changes or []:
        if not isinstance(c, dict):
            continue
        pos = c.get("position") or {}
        quote = c.get("original")
        if not quote:
            continue
        key = (c.get("id"), pos.get("file"), pos.get("paragraph"),
               pos.get("sentence"), quote)
        if key in seen:
            continue
        seen.add(key)
        item = {
            "field": "changes",
            "change_id": c.get("id"),
            "file": pos.get("file"),
            "paragraph": pos.get("paragraph"),
            "sentence": pos.get("sentence"),
            "quote": quote,
        }
        if pos.get("page") is not None:
            item["page"] = pos.get("page")
        if pos.get("block_id"):
            item["block_id"] = pos.get("block_id")
        out.append(item)
    return out


def summarize_changes(changes):
    """确定性修改摘要（只统计模型写入的记录，不生成正文）。"""
    if not changes:
        return "模型未做任何修改（或材料已合规）。"
    by_type = {}
    by_file = {}
    for c in changes:
        if not isinstance(c, dict):
            continue
        by_type[c.get("type") or "other"] = by_type.get(
            c.get("type") or "other", 0) + 1
        f = (c.get("position") or {}).get("file") or "unknown"
        by_file[f] = by_file.get(f, 0) + 1
    return "共 %d 条修改；类型分布 %s；文件分布 %s。" % (
        len(changes), json.dumps(by_type, ensure_ascii=False),
        json.dumps(by_file, ensure_ascii=False))


def _summarize_quality(reports):
    out = {}
    for r in (reports or {}).get("reports", []):
        name = r.get("check")
        out["%s_ok" % name] = r.get("ok")
        probs = r.get("problems") or []
        if probs:
            out["%s_problems" % name] = probs[:5]
        if r.get("missing_from_revised"):
            out["conservation_missing"] = r["missing_from_revised"][:10]
        if r.get("added_in_revised"):
            out["conservation_added"] = r["added_in_revised"][:10]
    out["ok"] = bool((reports or {}).get("ok"))
    return out


def _add_uncertainty(result, note):
    notes = result.setdefault("uncertainty", [])
    if not isinstance(notes, list):
        notes = []
        result["uncertainty"] = notes
    if note not in [n.get("note") if isinstance(n, dict) else n for n in notes]:
        notes.append({"note": note})


def _compute_pending(result, case):
    names = contract_key_names(case) if case else list(DEFAULT_FIELDS)
    pending = []
    for n in names:
        std = resolve_field(n)
        if std == "status":
            continue
        if std in AUTO_FIELDS:
            continue
        if _is_empty(result.get(n)) and std not in STRUCTURAL_EMPTY_OK:
            pending.append(n)
    return pending


def finalize_result(result, case, docs, work_dir=None):
    """用当前 revised_text/changes 重算审计、分节、证据与状态。"""
    revised = compose_revised(result, docs)
    if revised:
        result["revised_text"] = revised
    revisions = canonical_result(result, case)
    changes = revisions.get("changes") or []
    terms = revisions.get("terminology_table") or []
    revised_map, align = align_revised(docs, revised) if revised else (
        {}, {"status": "no_revised_text", "documents": []})
    smap = section_style.build_section_map(docs, revised_map)
    result["section_map"] = smap
    audit = preservation.build_preservation_audit(
        docs, revised, changes, terms, smap)
    result["preservation_audit"] = audit
    result["evidence"] = derive_evidence(changes)
    view = canonical_result(result, case)
    try:
        reports = checks.run_all(docs, view) if revised else {
            "ok": False, "reports": []}
    except Exception as exc:
        reports = {"ok": False,
                   "error": "%s: %s" % (type(exc).__name__, exc),
                   "reports": []}
    result["quality_checks"] = _summarize_quality(reports)
    if _is_empty(result.get("change_summary")):
        result["change_summary"] = summarize_changes(changes)
    # 契约可能用 revised_manuscript / conservation_audit 等别名：
    # 自动字段也要同步到契约字段名，否则平台会读到旧值/空值。
    result.setdefault("_meta", {})["alignment"] = align
    sync_contract_aliases(result, {
        "revised_text": result.get("revised_text"),
        "section_map": result.get("section_map"),
        "preservation_audit": result.get("preservation_audit"),
        "evidence": result.get("evidence"),
        "quality_checks": result.get("quality_checks"),
        "change_summary": result.get("change_summary"),
    }, case)
    if align.get("status") != "exact" and revised:
        _add_uncertainty(result, "改文与原文的段落结构未能精确对齐（%s）；"
                                 "section_map 为近似统计，请以逐条 changes 为准。"
                         % align.get("status"))
    if revised and audit.get("status") != "pass":
        _add_uncertainty(result, "守恒审计未通过（status=%s）；"
                                 "请修复数字/单位/引用/图表/限定强度或补齐记录。"
                         % audit.get("status"))
    if not (result.get("quality_checks") or {}).get("ok"):
        _add_uncertainty(result, "确定性检查未全过（见 quality_checks）；"
                                 "术语/差异等非硬检查也应在 style_notes 说明或修复。")

    pending = _compute_pending(result, case)
    result["pending_fields"] = pending
    status = result.get("status")
    if status in ("failed", "refused", "undetermined"):
        pass
    elif not docs:
        status = "failed"
    elif not revised.strip():
        status = "partial"
    elif pending:
        status = "partial"
    elif audit.get("status") != "pass":
        status = "partial"
    elif not all((result.get("quality_checks") or {}).get("%s_ok" % n)
                 is not False
                 for n in ("conservation", "strength", "audit", "structure",
                           "position", "record", "evidence")):
        # 有硬检查未过（记录不可回查、段落结构变化、quote 不落地等）：
        # 不能报 success；让执行模型先修复。
        status = "partial"
        _add_uncertainty(result, "确定性检查未全过（见 quality_checks）；"
                                 "status 保持 partial，修复后重跑 apply/checks/validate。")
    else:
        status = "success"
    set_status(result, case, status)
    # 辅助字段只用于组装，不进入最终 result 顶层；但保存在 _meta 里，
    # 便于同一案例分批 apply 时合并（重复 apply 同一份答案仍幂等）。
    meta = result.setdefault("_meta", {})
    if isinstance(result.get("revised_sections"), dict):
        meta["answer_sections"] = result["revised_sections"]
    if isinstance(result.get("revised_paragraphs"), list):
        meta["answer_paragraphs"] = result["revised_paragraphs"]
    result.pop("revised_sections", None)
    result.pop("revised_paragraphs", None)
    return result


# ------------------------------------------------------------------ 补丁合并

def apply_patch(result, patch, case=None, docs=None, work_dir=None):
    """把模型答案合并到结果；忽略模型自报的审计/分节/证据。"""
    patch = dict(patch or {})
    ignored = {}
    for key in list(patch.keys()):
        if key.startswith("_"):
            continue
        std = resolve_field(key)
        if std in AUTO_FIELDS:
            ignored[key] = patch.pop(key)
    for key in ("status", "pending_fields"):
        if key in patch:
            ignored[key] = patch.pop(key)
    # 分批提交时若本轮只给 revised_sections/revised_paragraphs，
    # 清掉上一轮的 revised_text，避免旧全文覆盖新分节。
    if ("revised_sections" in patch or "revised_paragraphs" in patch) \
            and "revised_text" not in patch:
        result["revised_text"] = ""
    for key, value in patch.items():
        if key.startswith("_"):
            continue
        if key in ("revised_sections", "revised_paragraphs"):
            meta = result.get("_meta") or {}
            if key == "revised_sections":
                existing = result.get(key) or meta.get("answer_sections") or {}
                merged = dict(existing) if isinstance(existing, dict) else {}
                if isinstance(value, dict):
                    merged.update(value)
                result[key] = merged
            else:
                existing = result.get(key) or meta.get("answer_paragraphs") or []
                combined = {}
                for it in list(existing) + list(value or []):
                    if not isinstance(it, dict):
                        continue
                    k = (it.get("file"), it.get("paragraph"))
                    combined[k] = it
                result[key] = list(combined.values())
            continue
        if key == "changes" and isinstance(value, list):
            # 按 id 合并：分批提交时保留先前批次；同 id 以新记录为准。
            existing = result.get(key) if isinstance(result.get(key), list) else []
            merged, order = {}, []
            for c in list(existing) + list(value):
                if not isinstance(c, dict):
                    continue
                cid = c.get("id") or ("auto-%d" % len(order))
                if cid not in merged:
                    order.append(cid)
                merged[cid] = c
            result[key] = [merged[k] for k in order]
            continue
        if key in ("evidence", "uncertainty") and isinstance(value, list):
            existing = result.get(key)
            if isinstance(existing, list) and key == "uncertainty":
                existing.extend(value)
            elif key == "uncertainty":
                result[key] = value
            continue
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key].update(value)
        else:
            result[key] = value
    if case:
        sync_contract_aliases(result, patch, case)
    if docs:
        finalize_result(result, case, docs, work_dir)
    else:
        # 没有 docs 时仍尽量把 revised_sections 拼成全文；审计无法重算，
        # 因此 status 只能是 partial（见下）。
        if _is_empty(result.get("revised_text")):
            composed = compose_revised(result, None)
            if composed:
                result["revised_text"] = composed
        pending = _compute_pending(result, case) if case else [
            n for n in (result.get("pending_fields") or [])
            if _is_empty(result.get(n))]
        result["pending_fields"] = pending
        if result.get("status") not in ("failed", "refused", "undetermined"):
            # 没有 docs 就无法现场重算审计；此时不能把 status 抬成 success。
            if not _is_empty(_revised_full(result)):
                result["status"] = "partial"
                _add_uncertainty(result, "apply 未收到 --work，无法重算 "
                                         "preservation_audit/section_map；"
                                         "status 保持 partial。")
            else:
                result["status"] = "success" if not pending else "partial"
        if case:
            set_status(result, case, result.get("status"))
    log = result.get("tool_log")
    if not isinstance(log, list):
        log = []
    entry = {"action": "apply_patch", "keys": sorted(patch.keys()),
             "at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    if ignored:
        entry["ignored_auto_fields"] = sorted(ignored.keys())
        _add_uncertainty(result, "answers 中的 %s 由脚本现场重算，已忽略模型自报值。"
                         % sorted(ignored.keys()))
    log.append(entry)
    result["tool_log"] = log
    return result


def _revised_full(result):
    rt = result.get("revised_text")
    if isinstance(rt, str):
        return rt
    if isinstance(rt, dict):
        return "\n\n".join("## %s\n\n%s" % (k, v) for k, v in rt.items())
    return ""


# ------------------------------------------------------------------ 校验

def validate(result, case=None, docs=None):
    """校验结果：契约字段、修改记录可回查、证据 quote 落地、守恒摘要。"""
    errors, warnings = [], []
    view = canonical_result(result, case)
    names = contract_key_names(case) if case else []
    if not names:
        names = [n for n in DEFAULT_FIELDS if n in result]
    cid = result.get("case_id")
    if not cid:
        errors.append("缺少 case_id")
    missing = [n for n in names if n not in result]
    empty = []
    for n in names:
        std = resolve_field(n)
        if std == "status":
            continue
        if not _is_empty(result.get(n)):
            continue
        if std in STRUCTURAL_EMPTY_OK:
            warnings.append("字段 `%s` 为空（材料中未发现该类内容）" % n)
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
    blob = json.dumps(result, ensure_ascii=False)
    for placeholder in ("__FILL__", "TODO", "待填写", "PLACEHOLDER"):
        if placeholder in blob:
            warnings.append("结果中仍含占位符：%s" % placeholder)

    changes = view.get("changes")
    if names and changes is not None and not isinstance(changes, list):
        errors.append("changes 必须是列表（逐条修改记录）")
    changes = changes if isinstance(changes, list) else []
    revised_full = _revised_full(view)

    # model-first 硬要求：必须交付完整改文
    if _is_empty(revised_full) and status not in ("failed", "refused"):
        errors.append("revised_text 为空：model-first 要求执行模型写入完整润色文本")
    if changes and not revised_full:
        errors.append("有 changes 但 revised_text 为空：改文缺失")
    if revised_full and not docs and status not in ("failed", "refused",
                                                   "undetermined"):
        audit_status = (view.get("preservation_audit") or {}).get("status") \
            if isinstance(view.get("preservation_audit"), dict) else None
        if audit_status != "pass":
            errors.append("未提供 --work，无法现场重算 preservation_audit"
                          "（当前 status=%s）；请带 --work 重跑 validate"
                          % audit_status)

    unverified = []
    if docs:
        rr = checks.record_report(changes, document.full_text(docs),
                                  revised_full, docs=docs)
        for p in rr.get("problems", []):
            errors.append("修改记录问题：%s"
                          % json.dumps(p, ensure_ascii=False))
        pr = checks.position_report(docs, changes)
        unverified = pr.get("problems", [])
        for p in unverified:
            errors.append("修改记录无法回查原文：%s"
                          % json.dumps(p, ensure_ascii=False))
        if not changes:
            if revised_full and not checks._revised_matches_original(docs, revised_full):
                errors.append("changes 为空但 revised_text 与原文不同："
                              "修改必须逐条记录")
        st = checks.structure_report(docs, {"revised_text": revised_full})
        for p in st.get("problems", []):
            msg = "结构检查：%s" % json.dumps(p, ensure_ascii=False)
            if "段落数变化" in (p.get("issue") or ""):
                warnings.append(msg)
            else:
                errors.append(msg)

    evidence = view.get("evidence") or []
    evidence_required = any(resolve_field(n) == "evidence" for n in names)
    if evidence_required and not evidence and changes:
        errors.append("有 changes 但 evidence 为空：关键修改不可回查")
    if docs and isinstance(evidence, list) and evidence:
        er = checks.evidence_report(docs, evidence)
        for p in er.get("problems", []):
            errors.append("evidence.quote 无法回查：%s"
                          % json.dumps(p, ensure_ascii=False))

    if names and docs and not _is_empty(revised_full):
        orig = document.full_text(docs)
        if orig and revised_full and orig.strip() == revised_full.strip():
            warnings.append("revised_text 与原文完全相同：未执行任何修改")
        missing_sections = []
        for d in docs:
            fname = Path(d["source"]["path"]).name
            if ("## " + fname) not in revised_full:
                missing_sections.append(fname)
        if missing_sections:
            warnings.append("revised_text 缺少以下材料的章节标题：%s"
                            % missing_sections)

    quality = {}
    if docs:
        try:
            cons = checks.conservation_report(docs, view, changes)
            term = checks.terminology_report(docs, view, changes)
            stren = checks.strength_report(docs, view)
            audit = checks.audit_report(view, docs=docs)
            quality = {
                "conservation_ok": cons.get("ok"),
                "conservation_missing": cons.get("missing_from_revised", [])[:10],
                "conservation_added": cons.get("added_in_revised", [])[:10],
                "terminology_ok": term.get("ok"),
                "terminology_problems": term.get("problems", [])[:10],
                "strength_ok": stren.get("ok"),
                "strength_problems": stren.get("problems", [])[:10],
                "preservation_audit_ok": audit.get("ok"),
                "preservation_audit_problems": audit.get("problems", [])[:10],
            }
            if not cons.get("ok"):
                warnings.append("守恒检查有未记录的变化（见 quality_checks）")
            if not term.get("ok"):
                warnings.append("术语检查有未解决问题（见 quality_checks）")
            if not stren.get("ok"):
                errors.append("限定强度层级发生变化：润色不得升降级"
                              "（见 quality_checks.strength_problems）")
            if not audit.get("ok"):
                errors.append("preservation_audit 未通过：受保护 token 变化"
                              "无记录、数字/单位/引用/图表被改或审计非 pass")
        except Exception as exc:
            warnings.append("守恒/术语/强度摘要生成失败：%s" % exc)

    coverage = {}
    if docs:
        coverage = {
            "documents": len(docs),
            "paragraphs": sum(d.get("stats", {}).get("paragraphs", 0) for d in docs),
            "sentences": sum(d.get("stats", {}).get("sentences", 0) for d in docs),
            "languages": {Path(d["source"]["path"]).name:
                          d.get("stats", {}).get("language") for d in docs},
        }
    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "missing_fields": missing, "empty_fields": empty,
              "change_records_unverified": len(unverified),
              "quality_checks": quality, "coverage": coverage,
              "design": "model-first"}
    return report


# ------------------------------------------------------------------ 模板

def build_answer_template(case, result, evidence_pack_path=None):
    """生成模型作答模板：语义字段 + 明确规则 + 一条通用示例。"""
    names = contract_key_names(case) if case else []
    descriptions = {}
    if case:
        spec, _, _ = find_contract(case)
        descriptions = {f["name"]: f.get("description")
                        for f in contract_fields(spec)}
    pending = result.get("pending_fields") or []
    semantic = (result.get("_meta") or {}).get("semantic_fields_pending") or []
    template = {
        "_design": "model-first v4：脚本不生成润色正文；以下字段必须由执行模型真实撰写。",
        "_instructions": (
            "1) 阅读 /app/work/evidence_pack.md 与 /app/work/evidence/ 下的逐句证据；"
            "长材料可用 python3 scripts/query.py --doc /app/work/docs/<name>.doc.json "
            "按段落定位。"
            "2) 在 revised_text 写入完整润色文本（多文件用 `## 文件名` 分节）；"
            "也可用 revised_sections {文件名: 正文} 或 revised_paragraphs "
            "[{file, paragraph, text}] 分批提交（未列出的段落保持原文）。"
            "3) 每一处实际修改都要写一条 changes：position{file, paragraph, sentence?}、"
            "original（从原文逐字复制）、revised（改动片段）、type（change-types.md 词汇）、"
            "reason（具体可核对的理由）、severity。"
            "4) 不得改数字/单位/引用编号/图表指向/限定词强度；不得新增材料外事实；"
            "不得整段重写。"
            "5) preservation_audit / section_map / evidence / quality_checks 由 apply "
            "现场重算，不要填写；写了也会被忽略。"
            "6) 写完后依次运行 apply、checks.py all、validate；validate 返回 ok=true 才算完成。"
        ),
        "_forbidden": [
            "用规则替换/模板批量生成 revised_text 后冒充模型润色",
            "改数字、数值精度、单位、引用编号、图表/公式指向",
            "把 may/suggest/indicate 升级为 show/demonstrate/prove，或反向降级",
            "把相关（associated with）改成因果（caused by）",
            "删除否定、条件、量词或局限表述",
            "新增材料中没有的数据、文献、结论",
            "整段重写或用一句话概括原段",
            "编造 original 或 quote（必须能在原文回查）",
        ],
        "_required_flow": [
            "python3 scripts/run_case.py --input /input --output /app/output --work /app/work",
            "读 evidence_pack.md / evidence/ 与 answers.template.json",
            "写 /app/work/answers.json（含 revised_text 与逐条 changes）",
            "python3 scripts/contract.py apply --result /app/output/result.json "
            "--patch /app/work/answers.json --case /input/case.json --work /app/work",
            "python3 scripts/checks.py all --work /app/work --answers /app/output/result.json",
            "python3 scripts/contract.py validate --result /app/output/result.json "
            "--case /input/case.json --work /app/work",
        ],
        "_case_constraints": _case_constraints(case or {}),
        "_field_descriptions": {n: descriptions.get(n) for n in
                                (pending + semantic) if n in descriptions},
        "_semantic_fields": semantic,
        "_pending_contract_fields": pending,
        "_answer_schema": {
            "revised_text": "完整润色文本（字符串，多文件用 ## 文件名 分节）",
            "revised_sections": "{文件名: 该文件完整润色正文}（可选，二选一）",
            "revised_paragraphs": "[{file, paragraph, text}]（可选，适合长文分批）",
            "changes": [{
                "id": "c1",
                "position": {"file": "材料名", "paragraph": 1, "sentence": 1},
                "original": "原文逐字片段",
                "revised": "改后片段",
                "type": "agreement",
                "reason": "主语为复数，谓语用 show",
                "severity": "error",
            }],
            "terminology_table": [{
                "term": "术语", "standard_form": "标准写法",
                "variants": ["旧写法"], "first_occurrence": None,
                "occurrences": 1, "source": "model",
            }],
            "confirm_items": [{
                "file": "材料名", "paragraph": 1, "quote": "需确认的原文",
                "candidate": "claim_strength", "reason": "需作者确认证据强度",
            }],
            "style_notes": ["语域/分节/未改项的说明"],
            "change_summary": "修改摘要",
        },
        "_example_change": {
            "_label": "示例（合成，不是正式案例答案）",
            "id": "c1",
            "position": {"file": "example.md", "paragraph": 2, "sentence": 1},
            "original": "The results shows a effect.",
            "revised": "The results show an effect.",
            "type": "agreement",
            "reason": "主语 results 为复数用 show；effect 前用 an",
            "severity": "error",
        },
        "_status": {
            "pending_fields": pending,
            "semantic_fields_pending": semantic,
            "note": "revised_text 与 changes 必须真实撰写；不能留空冒充 success。"
                    "脚本只做坐标、证据与守恒审计。",
        },
    }
    if evidence_pack_path:
        template["_evidence_pack"] = str(evidence_pack_path)

    # 只放语义字段；结构字段已由 run_case 填好
    template["revised_text"] = ""
    template["changes"] = []
    template["terminology_table"] = (result.get("terminology_table") or [])
    template["confirm_items"] = []
    template["style_notes"] = result.get("style_notes") or []
    template["change_summary"] = ""
    for std in ("translated_text", "bilingual_alignment"):
        if any(resolve_field(n) == std for n in names):
            template[std] = [] if std == "bilingual_alignment" else ""
            if std == "bilingual_alignment":
                template.setdefault("_bilingual_schema", {
                    "item": {"source": "原文句", "target": "译文句",
                             "position": {"file": "材料名", "paragraph": 1,
                                          "sentence": 1}}})
    return template


# ------------------------------------------------------------------ CLI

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
        "constraints": _case_constraints(case),
        "design": "model-first",
    }


def export_field(result, field, out):
    value = result.get(field)
    if value is None:
        return False
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, str):
        with open(out, "w", encoding="utf-8") as f:
            f.write(value)
    else:
        save_json(out, value)
    return True


def main():
    ap = argparse.ArgumentParser(description="输出契约适配与校验（model-first v4）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("discover", help="打印 case.json 中的输出契约")
    p.add_argument("--case", required=True)

    p = sub.add_parser("apply", help="合并模型答案并现场重算审计")
    p.add_argument("--result", required=True)
    p.add_argument("--patch", required=True)
    p.add_argument("--case", default=None)
    p.add_argument("--work", default=None)

    p = sub.add_parser("finalize", help="按当前 revised_text/changes 重算审计与状态")
    p.add_argument("--result", required=True)
    p.add_argument("--case", default=None)
    p.add_argument("--work", required=True)

    p = sub.add_parser("answer-template", help="为语义字段生成作答模板")
    p.add_argument("--case", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--out", required=True)

    p = sub.add_parser("export", help="导出结果字段为可编辑文件")
    p.add_argument("--result", required=True)
    p.add_argument("--field", default="revised_text")
    p.add_argument("--out", required=True)

    p = sub.add_parser("validate", help="校验 result.json")
    p.add_argument("--result", required=True)
    p.add_argument("--case", default=None)
    p.add_argument("--work", default=None)

    args = ap.parse_args()
    if args.cmd == "discover":
        print(json.dumps(discover(args.case), ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "apply":
        result = load_json(args.result)
        patch = load_json(args.patch)
        case = load_json(args.case) if args.case else None
        docs = document.load_docs(args.work) if args.work else None
        result = apply_patch(result, patch, case, docs=docs, work_dir=args.work)
        save_json(args.result, result)
        print(json.dumps({
            "ok": True, "status": result.get("status"),
            "pending_fields": result.get("pending_fields"),
            "audit_status": (result.get("preservation_audit") or {}).get("status"),
            "changes": len(result.get("changes") or []),
            "alignment": (result.get("_meta") or {}).get("alignment"),
            "quality_ok": (result.get("quality_checks") or {}).get("ok"),
        }, ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "finalize":
        result = load_json(args.result)
        case = load_json(args.case) if args.case else None
        docs = document.load_docs(args.work)
        result = finalize_result(result, case, docs, args.work)
        save_json(args.result, result)
        print(json.dumps({
            "ok": True, "status": result.get("status"),
            "pending_fields": result.get("pending_fields"),
            "audit_status": (result.get("preservation_audit") or {}).get("status"),
            "alignment": (result.get("_meta") or {}).get("alignment"),
        }, ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "answer-template":
        result = load_json(args.result)
        case = load_json(args.case)
        template = build_answer_template(case, result)
        save_json(args.out, template)
        print(json.dumps({"ok": True, "out": args.out,
                          "semantic_fields": template.get("_semantic_fields"),
                          "pending_fields": template["_status"]["pending_fields"]},
                         ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "export":
        result = load_json(args.result)
        ok = export_field(result, args.field, args.out)
        print(json.dumps({"ok": ok, "field": args.field, "out": args.out},
                         ensure_ascii=False, indent=1))
        return 0 if ok else 1
    if args.cmd == "validate":
        result = load_json(args.result)
        case = load_json(args.case) if args.case else None
        docs = document.load_docs(args.work) if args.work else None
        report = validate(result, case, docs)
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if report["ok"] else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
