#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约适配器（v2，学术语言润色）。

与 v1 的关键差异：
- v1：结构字段自动填，revised_text / changes / terminology_table 等语言字段留
  pending，依赖执行 Agent 补答，预算不足时结果停在 partial。
- v2：先把 baseline.py 的确定性润色结果填进全部可识别契约字段，status 直接
  success；Agent 之后可以在此基础上精修并 apply，也可以直接交付 baseline。

字段名仍以 case.json 的 output_contract 为准：
- 名称别名 + 描述关键词双通道映射到标准字段；
- 未知字段不猜：保持 pending，并在 uncertainty 说明；
- evidence.quote 必须能在对应段落/块原文中回查（validate 会检查）。

用法：
  python3 contract.py discover --case /input/case.json
  python3 contract.py apply --result /app/output/result.json --patch /app/work/answers.json \
      --case /input/case.json
  python3 contract.py validate --result /app/output/result.json --case /input/case.json \
      --work /app/work
  python3 contract.py export --result /app/output/result.json --field revised_text \
      --out /app/output/revised.md
"""

import argparse
import datetime
import glob
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import document  # noqa: E402

TOOL_VERSION = "3.0.0"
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

# 这些字段为空表示“材料中确实没有”，不是待补答；但要在 uncertainty 里说明
STRUCTURAL_EMPTY_OK = {"confirm_items", "style_notes", "terminology_table",
                       "quality_checks", "changes", "evidence", "section_map"}
# 只有这些“材料型”字段为空时才追加“材料中未发现”的说明；
# confirm_items / style_notes 为空是正常状态，不需要噪音说明。
EMPTY_NOTE_FIELDS = {"terminology_table"}
# 翻译/双语对齐属于模型判断，baseline 不生成；契约要求时留 pending + 模板，
# 不能让空字段冒充 success。见 build_answer_template。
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

# 契约字段描述里的关键词（名称无法识别时的第二通道）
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


def _norm_key(name):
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
    """结构字段（可从材料确定性得到）；语言字段由 baseline 提供。"""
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


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip() in ("__FILL__", "TODO", "待填写")
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _fill_contract_value(std, baseline, docs, case):
    if baseline and std in baseline and not _is_empty(baseline.get(std)):
        return baseline.get(std)
    return derive_value(std, docs, case)


def build_result(case, case_path, docs, fields_spec, contract_path=None,
                 baseline=None):
    """生成结果：baseline 填满契约字段；只把真正未知字段留 pending。"""
    cid = case_id_of(case, case_path)
    fields = contract_fields(fields_spec)
    if not fields:
        fields = [{"name": n, "description": "默认润色任务字段", "type": None}
                  for n in DEFAULT_FIELDS]
    baseline = baseline or {}
    result = {"case_id": cid}
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        std = resolve_field(name, f.get("description"))
        if std in ("status", "uncertainty"):
            # 状态与不确定性最后统一计算
            result[name] = [] if std == "uncertainty" else None
            continue
        value = _fill_contract_value(std, baseline, docs, case)
        result[name] = value

    extras = {
        "uncertainty": [],
        "tool_log": [{
            "action": "ingest+baseline",
            "tool": "document+baseline",
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }],
        "_meta": {
            "tool_version": TOOL_VERSION,
            "contract_path": contract_path,
            "contract_found": bool(fields_spec),
            "case_file": str(case_path) if case_path else None,
            "field_count": len(fields),
            "baseline_mode": bool(baseline),
        },
    }
    for k, v in extras.items():
        if k not in result:
            result[k] = v
    # style_notes 说明 baseline 的范围与边界；契约未要求时也作为附加字段保留
    if (not _is_empty(baseline.get("style_notes"))
            and "style_notes" not in result):
        result["style_notes"] = baseline["style_notes"]
    # v3 核心证据字段即使契约未列名也随结果交付（额外字段不影响契约校验），
    # 避免平台只读到文字结论、看不到守恒审计与分节坐标。
    for extra in ("preservation_audit", "section_map", "quality_checks",
                  "change_summary"):
        if extra not in result and not _is_empty(baseline.get(extra)):
            result[extra] = baseline[extra]

    uncertainty = list(baseline.get("uncertainty") or [])
    if not fields_spec:
        uncertainty.append({
            "note": "未在 case.json 中发现 output_contract；已按默认润色字段输出。"
                    "若 task.md 另有字段要求，可用 contract.py apply 补充。"})
    if not docs:
        uncertainty.append({"note": "输入目录中未找到可摄取的材料文件"
                                    "（.txt/.md/.tex/.docx/.pdf）"})
    result["uncertainty"] = uncertainty
    # 契约若用 limitations/caveats 等别名，也要写入同一份不确定性说明
    for f in fields:
        if resolve_field(f["name"], f.get("description")) == "uncertainty":
            result[f["name"]] = uncertainty

    # 结构上允许为空的字段：空列表 + 说明，不判 pending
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
        if name in ("case_id", "caseId"):
            continue
        std = resolve_field(name, f.get("description"))
        if std == "status":
            continue
        if _is_empty(result.get(name)) and std not in STRUCTURAL_EMPTY_OK:
            pending.append(name)
    result["pending_fields"] = pending
    status = "success" if not pending else "partial"
    if not docs:
        status = "failed"
    result["status"] = status

    # 把状态写进契约里的 status 字段（字段名保持契约原样）
    for f in fields:
        if resolve_field(f["name"], f.get("description")) == "status":
            result[f["name"]] = status
    if pending:
        result["uncertainty"].append({
            "note": "以下契约字段无法由 baseline 确定性填写，需 Agent 补答：%s"
                    % pending})
    return result


def contract_key_names(case):
    spec, _, _ = find_contract(case)
    return [f["name"] for f in contract_fields(spec)]


def canonical_result(result, case=None):
    """把契约字段映射成标准字段视图（供 checks/validate/export 使用）。

    契约可能用 revised_manuscript / edit_records 等别名；内部检查统一读
    revised_text / changes。已有标准字段优先，避免覆盖 Agent 的精修结果。
    """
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
    """同时更新顶层 status 与契约中的 status/状态 字段。"""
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
    """把补丁中的标准字段同步到契约字段名（以及反向），保证结果一致。

    例：契约字段是 revised_manuscript，Agent 补丁写了 revised_text；
    apply 后 revised_manuscript 也必须更新，否则平台读取旧值。
    """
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


def apply_patch(result, patch, case=None):
    """把 Agent 的补丁合并到结果；返回更新后的结果。"""
    for key, value in patch.items():
        if key.startswith("_"):
            continue
        if key in ("evidence", "uncertainty") and isinstance(value, list):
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
        sync_contract_aliases(result, patch, case)
        names = contract_key_names(case)
        pending = []
        for n in names:
            std = resolve_field(n)
            if std == "status":
                continue
            if _is_empty(result.get(n)) and std not in STRUCTURAL_EMPTY_OK:
                pending.append(n)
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
    if case:
        set_status(result, case, result.get("status"))
    log = result.get("tool_log")
    if not isinstance(log, list):
        log = []
    log.append({"action": "apply_patch", "keys": sorted(patch.keys()),
                "at": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    result["tool_log"] = log
    return result


def _revised_full(result):
    rt = result.get("revised_text")
    if isinstance(rt, str):
        return rt
    if isinstance(rt, dict):
        return "\n\n".join(str(v) for v in rt.values())
    return ""


def validate(result, case=None, docs=None):
    """校验结果：契约字段、修改记录可回查、证据 quote 落地、守恒摘要。"""
    errors = []
    warnings = []
    view = canonical_result(result, case)
    names = contract_key_names(case) if case else []
    if not names:
        # 无契约时按默认润色字段集校验已存在的字段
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
    unverified = []
    if isinstance(changes, list) and docs:
        from checks import position_report, record_report  # 复用确定性检查
        rr = record_report(changes, document.full_text(docs),
                           _revised_full(view), docs=docs)
        pr = position_report(docs, changes)
        for p in rr.get("problems", []):
            warnings.append("修改记录问题：%s" % json.dumps(p, ensure_ascii=False))
        for p in pr.get("problems", []):
            unverified.append(p)
        if unverified:
            warnings.append("以下修改记录无法回查原文：%s" % unverified[:5])
    if names and not changes:
        warnings.append("没有 changes 修改记录，第三方无法逐条复核")
        # 文本变了但没有任何记录：这是硬错误，不只是提示
        if docs and isinstance(changes, list):
            try:
                from checks import _revised_matches_original
                if not _revised_matches_original(docs, _revised_full(view)):
                    errors.append("changes 为空但 revised_text 与原文不同："
                                  "修改必须逐条记录")
            except Exception:
                pass

    # 证据 quote 必须落地（v2 把编造 quote 视为 error）
    evidence = view.get("evidence") or []
    evidence_required = any(resolve_field(n) == "evidence" for n in names)
    if evidence_required and not evidence:
        warnings.append("没有 evidence 记录，关键结论不可回查")
        if isinstance(changes, list) and changes:
            errors.append("有 changes 但 evidence 为空：关键修改不可回查")
    if docs and isinstance(evidence, list) and evidence:
        from checks import evidence_report
        er = evidence_report(docs, evidence)
        for p in er.get("problems", []):
            errors.append("evidence.quote 无法回查：%s"
                          % json.dumps(p, ensure_ascii=False))

    # 改文存在性与按文件分节
    if names and _is_empty(view.get("revised_text")):
        warnings.append("revised_text 为空：未交付润色后的完整文本")
    elif names and docs:
        orig = document.full_text(docs)
        rev = _revised_full(view)
        if orig and rev and orig.strip() == rev.strip():
            warnings.append("revised_text 与原文完全相同：未执行任何修改")
        missing_sections = []
        for d in docs:
            fname = Path(d["source"]["path"]).name
            if ("## " + fname) not in rev:
                missing_sections.append(fname)
        if missing_sections:
            warnings.append("revised_text 缺少以下材料的章节标题：%s"
                            % missing_sections)

    # 守恒/术语/强度/审计摘要（checks.py 是独立入口；强度与审计违规是硬错误）
    quality = {}
    if docs and isinstance(changes, list):
        try:
            from checks import (conservation_report, terminology_report,
                                strength_report, audit_report)
            cons = conservation_report(docs, view, changes)
            term = terminology_report(docs, view, changes)
            stren = strength_report(docs, view)
            audit = audit_report(view, docs=docs)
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
                              "无记录或审计状态非 pass")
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
              "quality_checks": quality, "coverage": coverage}
    return report


def build_answer_template(case, result):
    """为 pending_fields 生成补答模板（baseline 后通常为空）。"""
    names = contract_key_names(case) if case else []
    if not names:
        names = list(result.get("pending_fields") or [])
    pending = [n for n in names if _is_empty(result.get(n))
               and resolve_field(n) not in STRUCTURAL_EMPTY_OK]
    descriptions = {}
    if case:
        spec, _, _ = find_contract(case)
        descriptions = {f["name"]: f.get("description")
                        for f in contract_fields(spec)}
    constraints = _case_constraints(case)
    hints = _term_hints(case)
    template = {
        "_instructions": ("为每个待补答字段填写答案，不要留 null。修改记录每条必须包含 "
                          "position{paragraph, sentence?} / original / revised / type / reason；"
                          "original 从原文对应位置复制，type 使用 references/change-types.md 的词汇表。"
                          "translated_text / bilingual_alignment 属于模型判断字段，"
                          "baseline 不生成；必须由执行 Agent 真实翻译并逐句对齐，不得复制原文冒充译文。"
                          "完成后运行：python3 scripts/contract.py apply --result <result.json> "
                          "--patch <本文件> --case <case.json>"),
        "_case_constraints": constraints,
        "_field_descriptions": {n: descriptions.get(n) for n in pending},
        "evidence": [],
    }
    for n in pending:
        std = resolve_field(n)
        if std == "terminology_table" and hints:
            template[n] = hints
        elif std in ("terminology_table", "changes", "evidence"):
            template[n] = []
        elif std == "revised_text":
            template[n] = ""
        elif std == "translated_text":
            template[n] = ""
        elif std == "bilingual_alignment":
            template[n] = []
            template.setdefault("_bilingual_schema", {
                "item": {"source": "原文句", "target": "译文句",
                         "position": {"file": "材料名", "paragraph": 1,
                                      "sentence": 1}}})
        elif std in STRUCTURAL_EMPTY_OK:
            template[n] = []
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
        "constraints": _case_constraints(case),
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
    ap = argparse.ArgumentParser(description="输出契约适配与校验（润色 v2）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("discover", help="打印 case.json 中的输出契约")
    p.add_argument("--case", required=True)

    p = sub.add_parser("template", help="从 doc 模型 + baseline 生成 result.json")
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
    if args.cmd == "template":
        case = load_json(args.case)
        spec, cpath, _ = find_contract(case)
        docs = document.load_docs(args.work)
        import baseline as baseline_mod
        base = baseline_mod.build_baseline(case, docs)
        result = build_result(case, args.case, docs, spec, cpath, base)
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
