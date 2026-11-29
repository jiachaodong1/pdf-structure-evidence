#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约适配器（学术语言润色版）：发现 case.json 里的 output_contract，
按字段生成结果草稿，支持 Agent 填答后合并、导出与校验。

设计原则：
- 契约优先：字段名与层级以 case.json 为准，不擅自改名。
- 结构字段自动填（sources / input_stats 等可从材料确定性得到）。
- 问题字段（revised_text / changes 等需要语言判断的）留 pending，
  并在 answers.template.json 中给出字段说明与预填提示。
- 证据可回查：修改记录的 original 必须能在对应段落/句子的原文中找到。

用法：
  python3 contract.py discover --case /input/case.json
  python3 contract.py template --case /input/case.json --work /app/work \
      --output /app/output/result.json
  python3 contract.py apply --result /app/output/result.json --patch /app/work/answers.json \
      --case /input/case.json
  python3 contract.py answer-template --case /input/case.json \
      --result /app/output/result.json --out /app/work/answers.template.json
  python3 contract.py export --result /app/output/result.json --field revised_text \
      --out /app/output/revised.md
  python3 contract.py validate --result /app/output/result.json --case /input/case.json \
      --work /app/work
"""

import argparse
import datetime
import glob
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import document  # noqa: E402

TOOL_VERSION = "1.0.0"
STATUS_VALUES = {"success", "partial", "undetermined", "refused", "failed"}

CONTRACT_KEYS = [
    "output_contract", "outputContract", "output_schema", "outputSchema",
    "required_outputs", "requiredOutputs", "deliverables", "result_schema",
    "resultSchema", "outputs",
]

DEFAULT_FIELDS = [
    "revised_text", "changes", "terminology_table", "evidence", "sources",
    "input_stats", "confirm_items", "style_notes",
]

# 这些字段为空表示“材料中确实没有”，不是待补答；但要在 uncertainty 里说明
STRUCTURAL_EMPTY_OK = {"confirm_items", "style_notes", "translated_text",
                       "bilingual_alignment"}

# 字段别名（按优先级从高到低匹配；长别名优先）
ALIASES = [
    ("revised_text", ["revised_text", "polished_text", "polished_manuscript",
                      "revised", "final_text", "final_manuscript", "rewritten_text",
                      "edited_text", "edited_manuscript", "润色后文本", "修改后文本",
                      "改后文本", "终稿", "润色稿"]),
    ("changes", ["changes", "change_records", "change_record", "edits", "edit_log",
                 "edit_records", "modifications", "revision_records",
                 "revision_notes", "change_list", "sentence_edits",
                 "修改记录", "修改说明", "逐句修改", "改动说明", "修改清单"]),
    ("terminology_table", ["terminology_table", "term_table", "terminology",
                           "terms", "glossary", "术语表"]),
    ("evidence", ["evidence", "proofs", "证据"]),
    ("sources", ["sources", "input_sources", "source_files", "来源"]),
    ("input_stats", ["input_stats", "stats", "input_statistics",
                     "document_stats", "统计", "输入统计"]),
    ("translated_text", ["translated_text", "translation", "english_version",
                         "chinese_version", "译文", "翻译稿"]),
    ("style_notes", ["style_notes", "style_analysis", "notes", "风格说明",
                     "风格分析"]),
    ("confirm_items", ["confirm_items", "manual_confirmation",
                       "pending_confirmations", "待确认项", "人工确认项"]),
    ("status", ["status", "运行状态"]),
    ("uncertainty", ["uncertainty", "不确定性"]),
]

# case.json 里可能提供的术语表键（作为补答模板的预填）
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


def resolve_field(name):
    """把契约字段映射到标准字段。"""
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
    found = _find_key_recursive(case, ("case_id", "caseId", "task_id", "taskId"))
    if found not in (None, ""):
        return str(found)
    if case_path:
        return Path(case_path).stem
    return "unknown-case"


def _term_hints(case):
    """从 case.json 提取组织方给定的术语约束（作为模板预填）。"""
    for key in TERM_HINT_KEYS:
        val = case.get(key) if isinstance(case, dict) else None
        if val is None:
            val = _find_key_recursive(case, (key,))
        if isinstance(val, list):
            return val
    return None


def _case_constraints(case):
    """读取体裁/受众/风格等输入约束，供简报与模板使用。"""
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
    """从材料确定性得到的字段值；无法确定时返回 None（→ pending）。"""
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
            "language": {Path(d["source"]["path"]).name: d.get("stats", {}).get("language")
                         for d in docs},
        }
    if std_field == "evidence":
        return []
    return None


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip() in ("__FILL__", "TODO", "待填写")
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def build_result(case, case_path, docs, fields_spec, contract_path=None):
    """生成结果草稿：契约字段 + status/uncertainty/sources/change_log。"""
    cid = case_id_of(case, case_path)
    fields = contract_fields(fields_spec)
    if not fields:
        fields = [{"name": n, "description": "默认润色任务字段",
                   "type": None} for n in DEFAULT_FIELDS]
    result = {"case_id": cid}
    pending = []
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        std = resolve_field(name)
        value = derive_value(std, docs, case) if std else None
        if std == "status" and value is None:
            continue
        if value is None:
            pending.append(name)
        result[name] = value

    extras = {
        "uncertainty": [],
        "change_log": [{
            "action": "ingest",
            "tool": "document",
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

    result["status"] = "success" if not pending else "partial"
    result["pending_fields"] = pending

    uncertainty = list(result.get("uncertainty") or [])
    if not fields_spec:
        uncertainty.append({"note": "未在 case.json 中发现 output_contract；已按默认润色字段输出。"
                                    "若 task.md 另有字段或问题要求，请用 contract.py apply 补充。"})
    if not docs:
        uncertainty.append({"note": "输入目录中未找到可摄取的材料文件"
                                    "（.txt/.md/.tex/.docx/.pdf）"})
    if uncertainty:
        result["uncertainty"] = uncertainty

    if not docs:
        result["status"] = "failed"
        return result

    # 依据最终填充情况重算 pending
    pending = []
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        if not _is_empty(result.get(name)):
            continue
        std = resolve_field(name)
        if docs and std in STRUCTURAL_EMPTY_OK:
            result[name] = []
            (result.setdefault("uncertainty", [])).append({
                "note": "材料中未发现 %s（已按空列表输出）" % name})
            continue
        pending.append(name)
    result["pending_fields"] = pending
    if pending:
        (result.setdefault("uncertainty", [])).append({
            "note": "以下字段需 Agent 依据题面与材料完成（语言判断类）：%s" % pending})
    result["status"] = "success" if not pending else "partial"
    return result


def contract_key_names(case):
    spec, _, _ = find_contract(case)
    return [f["name"] for f in contract_fields(spec)]


def apply_patch(result, patch, case=None):
    """把 Agent 的答案补丁合并到结果；返回更新后的结果。"""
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
        names = contract_key_names(case)
        pending = [n for n in names if _is_empty(result.get(n))
                   and resolve_field(n) not in STRUCTURAL_EMPTY_OK]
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


def _revised_full(result):
    rt = result.get("revised_text")
    if isinstance(rt, str):
        return rt
    if isinstance(rt, dict):
        return "\n\n".join(str(v) for v in rt.values())
    return ""


def validate(result, case=None, docs=None):
    """校验结果：契约字段、修改记录可回查、证据 quote 落地。返回报告 dict。"""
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

    # 修改记录可回查：每条记录的 original 必须能在对应段落/句子的原文中找到
    changes = result.get("changes")
    if names and changes is not None and not isinstance(changes, list):
        errors.append("changes 必须是列表（逐条修改记录）")
    unverified = []
    if isinstance(changes, list) and docs:
        from checks import position_report, record_report  # 复用确定性检查
        rr = record_report(changes, document.full_text(docs), _revised_full(result))
        pr = position_report(docs, changes)
        for p in rr.get("problems", []):
            warnings.append("修改记录问题：%s" % json.dumps(p, ensure_ascii=False))
        for p in pr.get("problems", []):
            unverified.append(p)
        if unverified:
            warnings.append("以下修改记录无法回查原文：%s" % unverified[:5])
    if names and not changes:
        warnings.append("没有 changes 修改记录，第三方无法逐条复核")

    # 改文存在性
    if names and _is_empty(result.get("revised_text")):
        warnings.append("revised_text 为空：未交付润色后的完整文本")
    elif names and docs:
        orig = document.full_text(docs)
        rev = _revised_full(result)
        if orig and rev and orig.strip() == rev.strip():
            warnings.append("revised_text 与原文完全相同：未执行任何修改")

    # 证据检查
    evidence = result.get("evidence") or []
    if names and not evidence:
        warnings.append("没有 evidence 记录，关键结论不可回查")
    if docs and evidence:
        bad = []
        for e in evidence:
            para = e.get("paragraph")
            if para is None and not e.get("block_id"):
                bad.append(str(e)[:80])
                continue
            if para is not None and not any(
                    document.find_paragraph(d, para) for d in docs):
                bad.append("paragraph %s 不存在" % para)
        if bad:
            warnings.append("证据指向不存在的段落：%s" % bad[:5])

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
              "coverage": coverage}
    return report


def build_answer_template(case, result):
    """为 pending_fields 生成 answers.template.json（含说明与预填提示）。"""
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
            template["_notes"] = ("terminology_table 已用 case.json 提供的术语约束预填，"
                                  "请核对并补充 first_occurrence 等信息")
        elif std == "terminology_table":
            template[n] = []
        elif std == "changes":
            template[n] = []
        elif std == "revised_text":
            template[n] = ""
        elif std == "evidence":
            template[n] = []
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
    ap = argparse.ArgumentParser(description="输出契约适配与校验（润色版）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("discover", help="打印 case.json 中的输出契约")
    p.add_argument("--case", required=True)

    p = sub.add_parser("template", help="从 doc 模型生成 result.json 草稿")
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
