#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约适配器（model-first v4）：发现 case.json 的 output_contract，生成结构化草稿，
合并模型写入的 answers.json，校验字段/证据/参数来源/冲突/数字，并导出可编辑稿件。

与 v2 的关键差异：
- 不再 import baseline.py，语义字段（methods_section / experimental_setup /
  steps / controls / reproducibility / limitations）一律 pending，由模型真实写作；
- apply 支持用 evidence_id 引用 evidence_pack.json 中的证据，避免手抄 quote 出错；
- validate 把“材料外数字、静默冲突、坏 quote、缺语义字段/证据”作为硬错误。

用法：
  python contract.py discover --case /input/case.json
  python contract.py template --case /input/case.json --work /app/work \
      --output /app/output/result.json
  python contract.py apply --result /app/output/result.json --patch /app/work/answers.json \
      --case /input/case.json --work /app/work
  python contract.py validate --result /app/output/result.json --case /input/case.json \
      --work /app/work
  python contract.py export --result /app/output/result.json --out /app/output

原则：
- 契约字段名不改写，原样写入 result.json；
- 能由材料确定的结构字段自动填，语义字段留 pending；
- 无法确认的内容不编造，写入 uncertainty / confirm_items。
"""

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

TOOL_VERSION = "4.0.0"
STATUS_VALUES = {"success", "partial", "undetermined", "refused", "failed"}

CONTRACT_KEYS = [
    "output_contract", "outputContract", "output_schema", "outputSchema",
    "required_outputs", "requiredOutputs", "deliverables", "result_schema",
    "resultSchema", "outputs",
]

DEFAULT_FIELDS = [
    "methods_section", "experimental_setup", "steps", "parameters",
    "datasets", "controls", "reproducibility", "limitations", "evidence",
    "confirm_items", "status", "uncertainty", "sources",
]

# 规范字段 -> 别名（比较时统一小写、空格/连字符转下划线）
ALIASES = {
    "methods_section": ["methods_section", "method_section", "methods",
                        "method", "methodology", "methodology_section",
                        "methods_and_experiments", "methods_experiments",
                        "methods_and_experimental_setup",
                        "methods_and_experiments_section",
                        "method_text", "methods_text", "section_text",
                        "方法与实验", "方法章节", "方法", "实验方法"],
    "experimental_setup": ["experimental_setup", "experiment_setup", "setup",
                           "experimental_settings", "experiment_settings",
                           "experimental_configuration",
                           "experiment_configuration",
                           "experimental_conditions", "experiment_environment",
                           "实验设置", "实验条件"],
    "steps": ["steps", "step", "procedure", "workflow", "protocol",
              "experimental_steps", "method_steps", "method_procedure",
              "experimental_procedure", "procedure_steps",
              "步骤", "实验步骤", "方法步骤"],
    "parameters": ["parameters", "parameter", "params", "hyperparameters",
                   "hyper_parameters", "param_table", "parameter_table",
                   "parameters_table", "parameter_settings",
                   "hyperparameter_table", "training_parameters",
                   "参数", "参数表"],
    "datasets": ["datasets", "dataset", "data", "data_description",
                 "dataset_description", "data_splits", "dataset_splits",
                 "dataset_table", "data_table", "dataset_details",
                 "数据集", "数据", "数据集表"],
    "controls": ["controls", "control", "baselines", "baseline",
                 "comparison", "comparisons", "control_experiments",
                 "baseline_comparison", "baselines_and_controls",
                 "control_settings", "comparison_group", "baseline_table",
                 "对照", "对照实验", "基线"],
    "reproducibility": ["reproducibility", "reproduction", "reproducible",
                        "reproducibility_checklist", "reproduction_checklist",
                        "reproducibility_items", "reproducibility_information",
                        "reproduction_items", "repro_checklist",
                        "repro_checklist_items",
                        "复现", "复现清单", "可复现性"],
    "limitations": ["limitations", "limitation", "scope", "constraints",
                    "limitation_conditions", "failure_scenarios",
                    "scope_and_limitations", "limit_section",
                    "限制", "局限性", "限制条件"],
    "evidence": ["evidence", "source_mapping", "sources_mapping",
                 "source_evidence", "source_map", "provenance",
                 "source_mapping_table", "证据", "来源映射"],
    "confirm_items": ["confirm_items", "pending_confirmation",
                      "human_confirmation", "human_review", "open_questions",
                      "author_confirmation", "confirmation_items",
                      "human_check_items", "manual_check_items",
                      "待确认", "人工确认", "追问清单"],
    "change_records": ["change_records", "revision_log", "change_log",
                       "modification_records", "修改记录", "变更记录"],
    "sources": ["sources", "input_sources", "material_sources",
                "input_materials", "materials_used", "来源", "材料清单"],
    "environment": ["environment", "runtime", "hardware_software",
                    "环境", "运行环境"],
    "status": ["status", "run_status", "状态"],
    "uncertainty": ["uncertainty", "uncertainties",
                    "uncertainties_and_limits", "不确定性", "不确定项"],
    "facts_summary": ["facts_summary", "fact_ledger", "facts", "事实清单"],
}

ALIAS_LOOKUP = {}
for canon, names in ALIASES.items():
    for n in names:
        ALIAS_LOOKUP[re.sub(r"[\s\-]+", "_", n.lower())] = canon

# 契约字段名可能不在别名表（如 repro / limits / writeup）；用包含关系兜底，
# 避免语义字段因命名差异被留空。
FUZZY_FIELDS = [
    (r"(^|_)methods?($|_)", "methods_section"),
    (r"(^|_)methodology($|_)", "methods_section"),
    (r"(experiment|setup|setting|condition)", "experimental_setup"),
    (r"(step|procedure|workflow|protocol)", "steps"),
    (r"(param|hyper)", "parameters"),
    (r"(dataset|^data$|data_)", "datasets"),
    (r"(control|baseline|compar)", "controls"),
    (r"(repro|reproduc)", "reproducibility"),
    (r"(limit|scope|constraint)", "limitations"),
    (r"(evidence|source_map|provenance)", "evidence"),
    (r"(confirm|human_review|open_question|pending)", "confirm_items"),
    (r"(change|revision|modification)", "change_records"),
]

WRITING_FIELDS = {"methods_section", "experimental_setup", "steps", "controls",
                  "reproducibility", "limitations"}
STRUCT_FIELDS = {"parameters", "datasets", "environment", "sources", "evidence",
                 "confirm_items", "change_records", "facts_summary"}
LIST_FIELDS = {"steps", "controls", "limitations", "confirm_items", "evidence",
               "change_records", "uncertainty", "datasets", "parameters"}

PLACEHOLDER_RE = re.compile(
    r"(TODO|TBD|FIXME|XXX|PLACEHOLDER|__FILL__|<fill|待补答|待填写)", re.I)


def norm_field(name):
    return re.sub(r"[\s\-]+", "_", str(name or "").strip().lower())


def canonical_field(name):
    n = norm_field(name)
    if n in ALIAS_LOOKUP:
        return ALIAS_LOOKUP[n]
    for pat, canon in FUZZY_FIELDS:
        if re.search(pat, n):
            return canon
    return n


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def find_case_file(input_dir):
    input_dir = Path(input_dir)
    for name in ("case.json", "case_info.json", "input.json"):
        p = input_dir / name
        if p.is_file():
            return p
    hits = sorted(input_dir.glob("*.json"))
    for p in hits:
        try:
            data = load_json(p)
        except Exception:
            continue
        if isinstance(data, dict) and ("case_id" in data or "output_contract" in data):
            return p
    return hits[0] if hits else None


# ---------------------------------------------------------------- 契约发现

def _looks_like_field_map(obj):
    if not isinstance(obj, dict) or not obj:
        return False
    keys = {norm_field(k) for k in obj.keys()}
    if keys & set(ALIAS_LOOKUP.keys()):
        return True
    return False


def _parse_contract_value(val):
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("{") or s.startswith("["):
            try:
                return json.loads(s)
            except Exception:
                return None
    return val


def find_contract(obj, path=""):
    """递归找契约；返回 (contract_obj, 路径)。"""
    if isinstance(obj, dict):
        for key in CONTRACT_KEYS:
            if key in obj:
                val = _parse_contract_value(obj[key])
                if isinstance(val, (dict, list)):
                    return val, path + "/" + key
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                got = find_contract(v, path + "/" + str(k))
                if got:
                    return got
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            got = find_contract(v, path + "/%d" % i)
            if got:
                return got
    return None


def contract_fields(case):
    """返回 [{'name','canonical','description','required'}]；找不到用默认字段。"""
    found = find_contract(case) if isinstance(case, dict) else None
    contract, cpath = found if found else (None, None)
    fields = []

    def add(name, desc="", required=True):
        name = str(name).strip()
        if not name:
            return
        if any(f["name"] == name for f in fields):
            return
        fields.append({"name": name, "canonical": canonical_field(name),
                       "description": str(desc or ""), "required": required})

    if isinstance(contract, dict):
        inner = None
        for k in ("fields", "required", "required_fields", "properties"):
            if k in contract and isinstance(contract[k], (dict, list)):
                inner = contract[k]
                break
        if inner is not None and not _looks_like_field_map(contract):
            if isinstance(inner, dict):
                for k, v in inner.items():
                    add(k, v)
            else:
                for item in inner:
                    if isinstance(item, str):
                        add(item)
                    elif isinstance(item, dict):
                        add(item.get("name") or item.get("field") or
                            item.get("field_name") or item.get("key") or
                            item.get("id") or item.get("output"),
                            item.get("description") or item.get("desc") or "")
        else:
            for k, v in contract.items():
                if isinstance(v, dict):
                    add(k, v.get("description") or v.get("desc") or
                        json.dumps(v, ensure_ascii=False)[:300])
                elif isinstance(v, list) and v and all(isinstance(x, str) for x in v):
                    add(k, "；".join(v))
                else:
                    add(k, v)
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                add(item.get("name") or item.get("field") or
                    item.get("field_name") or item.get("key") or
                    item.get("id") or item.get("output"),
                    item.get("description") or item.get("desc") or "")

    if not fields:
        fields = [{"name": f, "canonical": f, "description": "", "required": True}
                  for f in DEFAULT_FIELDS]
        cpath = None
    return fields, cpath


def case_id_of(case, case_path=None):
    if isinstance(case, dict):
        for key in ("case_id", "caseId", "id", "slug"):
            if case.get(key):
                return str(case[key])
    if case_path:
        return Path(case_path).stem
    return "unknown"


# ---------------------------------------------------------------- 结果草稿

def _material_index(work_dir):
    work = Path(work_dir)
    index = {}
    for p in sorted((work / "materials").glob("*.material.json")):
        m = load_json(p)
        src = m.get("source", {})
        index[src.get("name")] = m
        if src.get("path"):
            index[Path(src["path"]).name] = m
    return index


def _evidence_from_source(field, src):
    ev = {"field": field, "material": src.get("material"),
          "locator": src.get("locator"), "quote": src.get("quote", "")}
    if src.get("page") is not None:
        ev["page"] = src["page"]
    if src.get("block_id"):
        ev["block_id"] = src["block_id"]
    return ev


def build_auto_evidence(facts, limit=60):
    evidence = []
    seen = set()

    def add(field, src):
        key = (field, src.get("material"), src.get("quote"))
        if key in seen or not src.get("quote"):
            return
        seen.add(key)
        evidence.append(_evidence_from_source(field, src))

    for row in facts.get("parameters", []):
        for src in row.get("sources", [])[:2]:
            add("parameters", src)
    for d in facts.get("datasets", []):
        for src in d.get("sources", [])[:2]:
            add("datasets", src)
    for c in facts.get("controls", [])[:10]:
        add("controls", c.get("source", {}))
    for c in facts.get("conflicts", []):
        for val in c.get("values", []):
            for src in val.get("sources", [])[:1]:
                add("confirm_items", src)
    return evidence[:limit]


def build_auto_confirm_items(facts, missing_materials=None, urls=None):
    items = []
    for c in facts.get("conflicts", []):
        items.append({
            "id": c["id"], "type": "parameter_conflict",
            "parameter": c["name"], "question": c["question"],
            "values": [v["value"] for v in c.get("values", [])],
            "source": (c.get("values") or [{}])[0].get("sources", [{}])[0]
            if c.get("values") else {},
        })
    for g in facts.get("gaps", []):
        items.append({"id": g["id"], "type": "gap",
                      "category": g["category"], "question": g["question"]})
    for m in missing_materials or []:
        items.append({"id": "MISSING-%s" % len(items), "type": "missing_material",
                      "question": "声明材料未找到：%s。请确认路径或补充材料。" % m})
    for u in urls or []:
        items.append({"id": "URL-%s" % len(items), "type": "remote_material",
                      "question": "材料为远程 URL，本 Skill 不联网，未读取：%s。请提供本地副本或确认可忽略。" % u})
    return items


def _auto_value(canonical, facts, materials, materials_meta, missing=None, urls=None):
    if canonical == "parameters":
        return facts.get("parameters", [])
    if canonical == "datasets":
        return facts.get("datasets", [])
    if canonical == "environment":
        return facts.get("environment", {})
    if canonical == "sources":
        return materials_meta
    if canonical == "evidence":
        return build_auto_evidence(facts)
    if canonical == "confirm_items":
        return build_auto_confirm_items(facts, missing, urls)
    if canonical == "change_records":
        return []
    if canonical == "facts_summary":
        return {"stats": facts.get("stats", {}),
                "conflicts": facts.get("conflicts", []),
                "gaps": facts.get("gaps", [])}
    if canonical == "status":
        return None
    if canonical == "uncertainty":
        return None
    return None


def build_uncertainty(facts, materials, ing_errors, missing, urls):
    notes = []
    for e in ing_errors or []:
        notes.append("材料解析失败：%s（%s）" % (e.get("file"), e.get("error")))
    for m in missing or []:
        notes.append("声明材料未找到：%s" % m)
    for u in urls or []:
        notes.append("远程材料未读取（不联网）：%s" % u)
    for m in materials or []:
        for w in m.get("warnings", []) or []:
            notes.append("%s：%s" % (m["source"]["name"], w))
    if facts.get("conflicts"):
        notes.append("检测到 %d 个参数取值冲突，已写入 confirm_items，正文不得静默取一个值。"
                     % len(facts["conflicts"]))
    if facts.get("gaps"):
        notes.append("材料缺口 %d 项（种子/重复/版本/基线等），已写入 confirm_items。"
                     % len(facts["gaps"]))
    notes.append("参数与数据集为确定性规则抽取，可能漏检；正文数字必须逐条回查 facts.json。")
    return notes


def _word_count(text):
    return len(re.findall(r"[A-Za-z0-9]+|[一-鿿]", text or ""))


def _contract_length_hint(fields, result):
    """从契约说明里读取字数区间；只做提示，不为凑字数补造内容。"""
    for f in fields or []:
        if f.get("canonical") != "methods_section":
            continue
        desc = f.get("description") or ""
        m = re.search(r"(\d{3,4})\s*[-–~至]\s*(\d{3,4})\s*(?:词|words?)",
                      desc, re.I)
        if not m:
            m = re.search(r"(?:至少|不少于|>=?)\s*(\d{3,4})\s*(?:词|words?)",
                          desc, re.I)
            if m:
                lo, hi = int(m.group(1)), None
            else:
                continue
        else:
            lo, hi = int(m.group(1)), int(m.group(2))
        text = result.get(f["name"]) or result.get("methods_section") or ""
        n = _word_count(text)
        if n < lo:
            return ("methods_section 约 %d 词，低于契约建议的 %d%s 词；"
                    "请用材料内细节补足，不要为凑字数补造内容。" % (
                        n, lo, ("-%d" % hi) if hi else "+"))
    return None


def build_result(case, work_dir, case_path=None, materials=None, facts=None,
                 materials_meta=None, ing_errors=None, missing=None, urls=None,
                 task_text="", language="en", evidence_pack_path=None):
    materials = materials or []
    facts = facts or {}
    materials_meta = materials_meta or [m["source"] for m in materials]
    fields, cpath = contract_fields(case)
    case_id = case_id_of(case, case_path)
    result = {
        "case_id": case_id,
        "status": "partial",
        "pending_fields": [],
        "uncertainty": [],
        "sources": materials_meta,
        "change_records": [],
    }
    filled = {}
    for f in fields:
        name, canon = f["name"], f["canonical"]
        if canon in ("status", "uncertainty"):
            continue
        val = _auto_value(canon, facts, materials, materials_meta, missing, urls)
        # 结构化字段允许为空（参数/数据集/环境等由事实决定，不能为凑数编造）
        allow_empty = canon in STRUCT_FIELDS or canon in ("change_records",
                                                          "confirm_items")
        if val is None or (not allow_empty and isinstance(val, (list, dict, str))
                           and len(val) == 0):
            result[name] = None
            result["pending_fields"].append(name)
        else:
            result[name] = val
            filled[name] = canon

    # v4：不生成任何正文。六个语义字段保持 pending，等待模型写入 answers.json。
    # 只有结构化字段（parameters / datasets / environment / sources / evidence /
    # confirm_items）由事实账本填充。

    # Harbor 必需字段（即使契约未列也输出）
    result.setdefault("sources", materials_meta)
    if "evidence" not in result or _is_empty(result.get("evidence")):
        result["evidence"] = build_auto_evidence(facts)
    if "confirm_items" not in result:
        result["confirm_items"] = build_auto_confirm_items(facts, missing, urls)
    if "uncertainty" not in result:
        result["uncertainty"] = []
    result["uncertainty"] = build_uncertainty(facts, materials, ing_errors,
                                              missing, urls)
    length_hint = _contract_length_hint(fields, result)
    if length_hint:
        result["uncertainty"].append(length_hint)
    result["uncertainty"].append(
        "model-first v4：语义字段（methods_section / experimental_setup / steps / "
        "controls / reproducibility / limitations）由模型依据 evidence_pack 写作，"
        "run_case.py 不生成正文；材料未报告项必须写 not reported 并列入 "
        "confirm_items，冲突保留双方来源。")
    result["parameters"] = result.get("parameters") or facts.get("parameters", [])
    if _is_empty(result.get("datasets")):
        result["datasets"] = facts.get("datasets", [])
    result["environment"] = result.get("environment") or facts.get("environment", {})

    # 重新计算 pending：只有契约中仍为空（且不是可空字段）的字段才 pending
    allow_empty = set(STRUCT_FIELDS) | {"change_records", "confirm_items"}
    pending = []
    for f in fields:
        name, canon = f["name"], f["canonical"]
        if canon in ("status", "uncertainty", "sources") or canon in allow_empty:
            continue
        if name not in result or _is_empty(result.get(name)):
            pending.append(name)
    result["pending_fields"] = pending
    if pending:
        if not isinstance(result.get("uncertainty"), list):
            result["uncertainty"] = []
        result["uncertainty"].append(
            "以下契约字段仍需模型写入 answers.json（不能留空）：%s；"
            "请先读 /app/work/evidence_pack.md 与 answers.template.json。" % pending)

    result["_meta"] = {
        "tool": "contract.py",
        "version": TOOL_VERSION,
        "contract_path": cpath,
        "contract_found": bool(cpath),
        "contract_fields": fields,
        "filled_fields": sorted(filled.keys()),
        "auto_filled_fields": sorted(filled.keys()),
        "semantic_fields_pending": pending,
        "language": language,
        "evidence_pack": evidence_pack_path,
        "fact_stats": facts.get("stats", {}),
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    result["status"] = "partial" if result["pending_fields"] else "success"
    _sync_contract_meta(result, case)
    return result, fields


def _sync_contract_meta(result, case):
    """把 status/uncertainty/sources 同步到契约里的别名（如 run_status）。"""
    if case is None:
        return
    fields, _ = contract_fields(case)
    for f in fields:
        canon = f["canonical"]
        if canon == "status" and result.get("status") is not None:
            result[f["name"]] = result["status"]
        elif canon == "uncertainty":
            result[f["name"]] = result.get("uncertainty", [])
        elif canon == "sources" and result.get("sources") is not None:
            result[f["name"]] = result["sources"]


def build_answer_template(result, facts, task_text="", pack=None):
    """生成补答模板。有 evidence_pack 时使用其字段简报；否则给通用说明。"""
    if pack is not None:
        try:
            import evidence_pack
            return evidence_pack.build_answers_template(pack, result)
        except Exception:
            pass
    fields = result.get("_meta", {}).get("contract_fields", [])
    notes = {}
    for f in fields:
        if f["name"] not in result.get("pending_fields", []):
            continue
        canon = f["canonical"]
        note = {
            "canonical": canon,
            "description": f.get("description", ""),
            "expected_type": "list" if canon in LIST_FIELDS else "string",
            "must_answer": True,
            "guidance": ("语义字段必须由模型依据材料真实写作；材料没有的内容写 "
                         "not reported/未报告 并列入 confirm_items。"),
        }
        notes[f["name"]] = note
    template = {
        "_case_id": result.get("case_id"),
        "_instructions": [
            "run_case.py 不生成正文；所有 pending 语义字段必须由模型写入 answers.json。",
            "只依据材料与 /app/work/facts.json / evidence_pack.json 填写；"
            "不得补造数值、版本或引用。",
            "evidence 用 {field, evidence_id} 引用 evidence_pack.json；"
            "quote 必须能在材料原文找到。",
            "参数冲突不得静默取一个值：正文写明冲突并列入 confirm_items。",
            "无法从材料确认的内容写 not reported/未报告，列入 confirm_items 与 uncertainty。",
            "完成后运行 methods_checks.py all → contract.py apply → "
            "contract.py validate → contract.py export。",
        ],
        "_field_notes": notes,
        "_six_elements": {
            "steps": "步骤：输入→操作→输出/判断条件",
            "setup": "实验设置：训练/验证/测试分开；硬件、软件、环境、种子、重复",
            "parameters": "参数表：名称、取值、单位、作用对象、来源",
            "datasets": "数据集：名称、版本、规模、预处理、划分、用途",
            "controls": "对照：基线版本、同预算条件、指标与统计",
            "repro_limits": "复现清单 + 具体失效场景的限制条件",
        },
        "evidence": [],
        "confirm_items": result.get("confirm_items", []),
        "status": "partial",
        "uncertainty": result.get("uncertainty", []),
    }
    for name in result.get("pending_fields", []):
        canon = None
        for f in fields:
            if f["name"] == name:
                canon = f["canonical"]
                break
        template[name] = [] if canon in LIST_FIELDS else ""
    return template


# ---------------------------------------------------------------- 合并

def _is_empty(val):
    if val is None:
        return True
    if isinstance(val, str):
        return not val.strip() or bool(PLACEHOLDER_RE.search(val))
    if isinstance(val, (list, dict)):
        return len(val) == 0
    return False


def load_evidence_pack(work_dir):
    """读取 work/evidence_pack.json；不存在返回 None。"""
    if not work_dir:
        return None
    p = Path(work_dir) / "evidence_pack.json"
    if not p.is_file():
        return None
    try:
        return load_json(p)
    except Exception:
        return None


def _evidence_entry(entry, pack):
    """把 {field, evidence_id} 展开为完整证据；返回 (entry, unresolved_id)。"""
    if not isinstance(entry, dict):
        return entry, None
    eid = entry.get("evidence_id") or entry.get("evidenceId")
    if not eid:
        raw = entry.get("id")
        if isinstance(raw, str) and re.match(r"^E\d{3,}$", raw):
            eid = raw
    if not eid:
        return entry, None
    index = (pack or {}).get("evidence_index") or {}
    base = index.get(str(eid))
    if not base:
        item = dict(entry)
        item["_unresolved_evidence_id"] = str(eid)
        return item, str(eid)
    out = {
        "field": entry.get("field") or "",
        "material": base.get("material"),
        "locator": base.get("locator"),
        "quote": base.get("quote"),
    }
    if base.get("page") is not None:
        out["page"] = base["page"]
    if base.get("block_id"):
        out["block_id"] = base["block_id"]
    if entry.get("note"):
        out["note"] = entry["note"]
    return out, None


def apply_patch(result, patch, case=None, pack=None):
    if not isinstance(patch, dict):
        raise ValueError("answers 必须是 JSON 对象")
    fields, _ = contract_fields(case) if case is not None else ([], None)
    contract_names = [f["name"] for f in fields]
    canon_to_name = {f["canonical"]: f["name"] for f in fields}
    now = datetime.datetime.now().isoformat(timespec="seconds")
    unresolved = []

    def target_name(key):
        if key in result or key in contract_names:
            return key
        canon = canonical_field(key)
        return canon_to_name.get(canon, key)

    for key, val in patch.items():
        if key.startswith("_"):
            continue
        key = target_name(key)
        canon = canonical_field(key)
        if canon in ("status", "uncertainty"):
            if canon == "status":
                if val in STATUS_VALUES:
                    result["status"] = val
                    result[key] = val
                continue
            if isinstance(val, list):
                merged = list(result.get("uncertainty", []))
                for x in val:
                    if x not in merged:
                        merged.append(x)
                result["uncertainty"] = merged
                result[key] = merged
            continue
        if canon in ("evidence", "confirm_items", "change_records"):
            if not isinstance(val, list):
                continue
            target = key if key in result else canon
            merged = list(result.get(target, []))
            if canon == "evidence":
                for x in val:
                    item, bad = _evidence_entry(x, pack)
                    if bad:
                        unresolved.append(bad)
                    if item not in merged:
                        merged.append(item)
            else:
                for x in val:
                    if x not in merged:
                        merged.append(x)
            result[target] = merged
            if canon == "evidence" and target != "evidence":
                result["evidence"] = merged
            continue
        result[key] = val
        result.setdefault("change_records", []).append({
            "field": key, "action": "agent_filled", "at": now,
        })

    # 重新计算 pending（契约字段中仍为空者）
    names = contract_names or [k for k in result.keys() if not k.startswith("_")]
    pending = []
    for name in names:
        if name in ("status", "uncertainty", "sources"):
            continue
        if canonical_field(name) in STRUCT_FIELDS:
            continue
        if name not in result or _is_empty(result.get(name)):
            pending.append(name)
    result["pending_fields"] = pending
    result.setdefault("_meta", {})["semantic_fields_pending"] = [
        p for p in pending if canonical_field(p) in WRITING_FIELDS]
    result.setdefault("_meta", {})["unresolved_evidence"] = unresolved
    if "status" not in patch:
        result["status"] = "success" if not pending else "partial"
    elif result.get("status") == "partial" and not pending:
        # 模板默认 partial；字段全部填满且无 pending 时按 success 交付，
        # 缺口仍在 confirm_items/uncertainty 中如实记录。
        result["status"] = "success"
    _sync_contract_meta(result, case)
    return result


# ---------------------------------------------------------------- 校验

def _load_material_index(work_dir):
    return _material_index(work_dir)


def _find_material(index, name):
    if not name:
        return None
    if name in index:
        return index[name]
    base = Path(str(name)).name
    if base in index:
        return index[base]
    for k, m in index.items():
        if Path(k).name == base:
            return m
    return None


def _quote_in_material(quote, material):
    q = re.sub(r"\s+", " ", quote or "").strip()
    if not q:
        return False
    text = material.get("text") or ""
    if q in re.sub(r"\s+", " ", text):
        return True
    for u in material.get("units", []):
        if q in re.sub(r"\s+", " ", u.get("text") or ""):
            return True
    return False


def _verify_evidence(evidence, index):
    checked, unverified = 0, []
    for i, ev in enumerate(evidence or []):
        if not isinstance(ev, dict):
            unverified.append({"index": i, "reason": "evidence 不是对象"})
            continue
        quote = ev.get("quote") or ""
        mat_name = ev.get("material") or ev.get("file") or ev.get("source")
        m = _find_material(index, mat_name)
        checked += 1
        if not m:
            unverified.append({"index": i, "field": ev.get("field"),
                               "material": mat_name,
                               "reason": "材料未找到"})
            continue
        if not _quote_in_material(quote, m):
            unverified.append({"index": i, "field": ev.get("field"),
                               "material": mat_name,
                               "reason": "quote 未在材料原文中找到",
                               "quote": quote[:160]})
            continue
        # PDF 页码 / block_id 回查
        if m["source"].get("kind") == "pdf":
            bids = {}
            for u in m.get("units", []):
                if u.get("block_id"):
                    bids[u["block_id"]] = u.get("page")
            bid = ev.get("block_id")
            if bid and bid not in bids:
                unverified.append({"index": i, "field": ev.get("field"),
                                   "material": mat_name,
                                   "reason": "block_id 不存在：%s" % bid})
            elif bid and ev.get("page") and bids[bid] != ev.get("page"):
                unverified.append({"index": i, "field": ev.get("field"),
                                   "material": mat_name,
                                   "reason": "page 与 block_id 不一致"})
    return checked, unverified


def _all_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).startswith("_"):
                continue
            yield from _all_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _all_strings(v)


def _mentions_conflict(result, conflict):
    """冲突必须在正文/确认项/不确定性中被显式处理，而不是只藏在参数表里。"""
    canon = ("methods_section", "experimental_setup", "steps", "controls",
             "reproducibility", "limitations", "confirm_items", "uncertainty",
             "change_records")
    names = set(canon)
    for f in (result.get("_meta", {}) or {}).get("contract_fields", []) or []:
        if f.get("canonical") in canon:
            names.add(f.get("name"))
    corpus = " ".join(" ".join(_all_strings(result.get(k))) for k in names)
    if conflict.get("name") and conflict["name"] in corpus:
        return True
    for v in conflict.get("values", []):
        if str(v.get("value")) in corpus:
            return True
    return False


def validate(result, case=None, work_dir=None):
    issues, warnings = [], []
    case_id = case_id_of(case) if case is not None else result.get("case_id")
    if result.get("case_id") != case_id:
        issues.append({"code": "case_id_mismatch",
                       "detail": "result=%s case=%s" % (result.get("case_id"), case_id)})

    fields, _ = contract_fields(case) if case is not None else ([], None)
    names = [f["name"] for f in fields] or [k for k in result.keys()
                                            if not k.startswith("_")]
    canon_by_name = {f["name"]: f["canonical"] for f in fields}
    skip_canon = {"status", "uncertainty", "sources", "change_records",
                  "confirm_items"} | set(STRUCT_FIELDS)
    missing, placeholders = [], []
    for name in names:
        if canon_by_name.get(name, name) in skip_canon:
            continue
        val = result.get(name)
        if _is_empty(val):
            missing.append(name)
        elif isinstance(val, str) and PLACEHOLDER_RE.search(val):
            placeholders.append(name)
    if missing:
        issues.append({"code": "missing_fields", "fields": missing})
    if placeholders:
        issues.append({"code": "placeholders", "fields": placeholders})

    status = result.get("status")
    if status not in STATUS_VALUES:
        issues.append({"code": "bad_status", "detail": status})
    pending = result.get("pending_fields") or []
    if status == "success" and (missing or pending):
        issues.append({"code": "status_success_with_pending",
                       "fields": sorted(set(missing) | set(pending))})
    if status in ("partial", "undetermined", "failed") and not (
            result.get("uncertainty") or result.get("confirm_items")):
        issues.append({"code": "partial_without_uncertainty",
                       "detail": "非 success 状态必须写明 uncertainty 或 confirm_items"})

    index = _load_material_index(work_dir) if work_dir else {}
    checked, unverified = 0, []
    if index:
        checked, unverified = _verify_evidence(result.get("evidence", []), index)
        if unverified:
            issues.append({"code": "evidence_unverified",
                           "count": len(unverified), "items": unverified[:20]})
    else:
        warnings.append({"code": "no_work_dir",
                         "detail": "未提供 --work 或 materials/，跳过证据 quote 回查"})
        if work_dir and (result.get("evidence") or []):
            issues.append({
                "code": "evidence_without_materials",
                "detail": "有 evidence 但没有可回查的材料；无法验证 quote，"
                          "不能声称来源可回查。"})

    # E 编号未解析 / 证据缺字段
    unresolved_ev, malformed_ev = [], []
    for i, ev in enumerate(result.get("evidence", []) or []):
        if not isinstance(ev, dict):
            malformed_ev.append({"index": i, "reason": "不是对象"})
            continue
        eid = ev.get("_unresolved_evidence_id") or ev.get("evidence_id")
        if eid and not (ev.get("material") and ev.get("quote")):
            unresolved_ev.append(str(eid))
        elif not (ev.get("material") and ev.get("quote")):
            malformed_ev.append({"index": i, "reason": "缺少 material 或 quote"})
    if unresolved_ev:
        issues.append({"code": "evidence_ids_unresolved",
                       "ids": sorted(set(unresolved_ev))})
    if malformed_ev:
        issues.append({"code": "evidence_malformed",
                       "count": len(malformed_ev), "items": malformed_ev[:20]})

    # 每个已填写的语义字段必须至少有一条证据
    ev_min = {"methods_section": 3, "experimental_setup": 2, "steps": 2,
              "controls": 1, "reproducibility": 2, "limitations": 0}
    ev_fields = {}
    for ev in result.get("evidence", []) or []:
        if not isinstance(ev, dict):
            continue
        canon = canonical_field(ev.get("field"))
        ev_fields[canon] = ev_fields.get(canon, 0) + 1
    missing_ev = []
    for f in fields:
        canon = f["canonical"]
        if canon not in ev_min:
            continue
        if _is_empty(result.get(f["name"])):
            continue
        if ev_fields.get(canon, 0) < ev_min[canon]:
            missing_ev.append({"field": f["name"], "canonical": canon,
                               "have": ev_fields.get(canon, 0),
                               "need": ev_min[canon]})
    if missing_ev:
        pack = load_evidence_pack(work_dir)
        pack_empty = not ((pack or {}).get("evidence_index") or {})
        if pack_empty and not (result.get("evidence") or []):
            warnings.append({"code": "semantic_evidence_missing_no_pack_evidence",
                             "items": missing_ev})
        else:
            issues.append({"code": "semantic_evidence_missing",
                           "items": missing_ev})

    # 参数表来源回查
    param_issues, param_rows = [], result.get("parameters") or []
    for row in param_rows:
        if not isinstance(row, dict):
            continue
        sources = row.get("sources")
        if sources is None and row.get("source"):
            sources = [row["source"]]
        if not sources:
            param_issues.append({"parameter": row.get("name"),
                                 "reason": "缺少来源"})
            continue
        for src in sources:
            if not index:
                continue
            m = _find_material(index, src.get("material"))
            if not m:
                param_issues.append({"parameter": row.get("name"),
                                     "reason": "来源材料未找到：%s" % src.get("material")})
            elif not _quote_in_material(src.get("quote"), m):
                param_issues.append({"parameter": row.get("name"),
                                     "reason": "来源 quote 未在材料中找到",
                                     "quote": (src.get("quote") or "")[:120]})
    if param_issues:
        issues.append({"code": "parameter_sources_unverified",
                       "count": len(param_issues), "items": param_issues[:20]})

    # 冲突是否在正文显式处理（只看语义正文，不把 confirm_items 当挡箭牌）
    facts_path = Path(work_dir) / "facts.json" if work_dir else None
    prose_numbers = None
    if facts_path and facts_path.is_file():
        facts = load_json(facts_path)
        try:
            import methods_checks
        except Exception:
            methods_checks = None
        uncovered = []
        for c in facts.get("conflicts", []):
            if methods_checks is not None:
                covered = methods_checks.conflict_covered_prose(result, c)
            else:
                covered = _mentions_conflict(result, c)
            if not covered:
                uncovered.append(c["name"])
        if uncovered:
            issues.append({"code": "conflicts_silent", "parameters": uncovered})
        gap_categories = [g["category"] for g in facts.get("gaps", [])]
        mentioned = " ".join(_all_strings(result))
        uncovered_gaps = [g for g in gap_categories if g not in mentioned]
        if uncovered_gaps:
            warnings.append({"code": "gaps_not_mentioned",
                             "categories": sorted(set(uncovered_gaps))[:20]})

    # 正文数字对账：材料中不存在的数字 = 编造；材料有但未在 facts/证据引用的
    # 数字只给 warning（模型可能从材料其他段落读到）。
    if work_dir:
        try:
            import methods_checks
            pr = methods_checks.params_report(result, work_dir)
            prose_numbers = pr
            if pr.get("unknown_numbers"):
                issues.append({
                    "code": "prose_numbers_fabricated",
                    "count": pr.get("unknown_count"),
                    "items": pr["unknown_numbers"][:20],
                })
            if pr.get("weak_provenance"):
                warnings.append({
                    "code": "prose_numbers_weak_provenance",
                    "count": len(pr["weak_provenance"]),
                    "items": pr["weak_provenance"][:20],
                })
        except Exception as exc:
            warnings.append({"code": "number_check_unavailable",
                             "detail": str(exc)})

    # 方法章不应写结果值（启发式提示，不替代硬校验）
    try:
        import methods_checks
        rr = methods_checks.results_report(result)
        if rr.get("hits"):
            warnings.append({"code": "results_in_methods",
                             "count": rr.get("count"),
                             "items": rr["hits"][:10]})
    except Exception as exc:
        warnings.append({"code": "results_check_unavailable", "detail": str(exc)})

    # 六要素覆盖（启发式，供自查；低于 75 只警告，不替代硬校验）
    coverage = None
    try:
        import methods_checks
        coverage = methods_checks.coverage_report(result)
        if coverage.get("score", 0) < 75:
            warnings.append({"code": "coverage_below_75",
                             "score": coverage.get("score")})
    except Exception as exc:
        warnings.append({"code": "coverage_unavailable", "detail": str(exc)})

    report = {
        "ok": not issues,
        "case_id": result.get("case_id"),
        "status": status,
        "contract_fields": names,
        "pending_fields": pending,
        "missing_fields": missing,
        "issue_count": len(issues),
        "issues": issues,
        "warnings": warnings,
        "evidence_checked": checked,
        "evidence_unverified": len(unverified),
        "parameter_rows": len(param_rows),
        "parameter_issues": len(param_issues),
        "prose_number_check": prose_numbers,
        "coverage": coverage,
    }
    return report


# ---------------------------------------------------------------- 导出

def _as_text(val):
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, dict):
        lines = []
        for k, v in val.items():
            if str(k).startswith("_") or k in ("source", "sources"):
                continue
            lines.append("- %s: %s" % (k, _as_text(v)))
        return "\n".join(lines)
    if isinstance(val, list):
        lines = []
        for item in val:
            if isinstance(item, str):
                lines.append("- " + item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("question")
                if text:
                    lines.append("- " + str(text))
                elif item.get("step"):
                    detail = []
                    for k in ("input", "operation", "output", "condition"):
                        if item.get(k):
                            detail.append("%s: %s" % (k, _as_text(item[k])))
                    suffix = (" (" + "; ".join(detail) + ")") if detail else ""
                    lines.append("- %s%s" % (item["step"], suffix))
                else:
                    parts = ["%s: %s" % (k, _as_text(v)) for k, v in item.items()
                             if k not in ("source", "sources")
                             and not str(k).startswith("_")]
                    lines.append("- " + "; ".join(parts))
            else:
                lines.append("- " + str(item))
        return "\n".join(lines)
    return json.dumps(val, ensure_ascii=False, indent=1)


def _param_table(rows, lang="en"):
    if not rows:
        return "_（材料未提供参数表）_"
    if lang == "zh":
        lines = ["| # | 参数 | 取值 | 单位 | 作用对象 | 上下文 | 来源 | 状态 |",
                 "|---|------|------|------|----------|--------|------|------|"]
    else:
        lines = ["| # | Parameter | Value | Unit | Target | Context | Source | Status |",
                 "|---|-----------|-------|------|--------|---------|--------|--------|"]
    for r in rows:
        if not isinstance(r, dict):
            continue
        src = (r.get("sources") or [r.get("source") or {}])[0]
        loc = "%s / %s" % (src.get("material", ""), src.get("locator", ""))
        ctx = "、".join(r.get("contexts") or ([r.get("context")] if r.get("context") else []))
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r.get("id", ""), r.get("name", ""), r.get("value", ""),
            r.get("unit") or "", r.get("target") or "", ctx or "-", loc,
            r.get("status", "")))
    return "\n".join(lines)


def _dataset_table(rows, lang="en"):
    if not rows:
        return "_（材料未提供数据集信息）_"
    if lang == "zh":
        lines = ["| # | 数据集 | 版本 | 规模 | 预处理 | 划分 | 用途 |",
                 "|---|--------|------|------|--------|------|------|"]
    else:
        lines = ["| # | Dataset | Version | Scale | Preprocessing | Splits | Usage |",
                 "|---|---------|---------|-------|---------------|--------|-------|"]
    for d in rows:
        if not isinstance(d, dict):
            continue
        splits = d.get("splits") or {}
        split_text = "; ".join("%s=%s" % (k, v) for k, v in splits.items())
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            d.get("id", ""), d.get("name", ""), d.get("version") or "not reported",
            d.get("scale") or "not reported", d.get("preprocessing") or "not reported",
            split_text or "not reported", d.get("usage") or ""))
    return "\n".join(lines)


def field_value(result, canonical, default=None):
    """按规范名取值：先看规范键，再按契约字段映射找别名键。"""
    val = result.get(canonical)
    if not _is_empty(val):
        return val
    for f in (result.get("_meta", {}) or {}).get("contract_fields", []) or []:
        if f.get("canonical") == canonical:
            val = result.get(f.get("name"))
            if not _is_empty(val):
                return val
    return default if val is None else val


def export_result(result, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lang = ((result.get("_meta") or {}).get("language") or "en")
    if lang not in ("zh", "en"):
        text = _as_text(field_value(result, "methods_section"))
        cjk = len(re.findall(r"[一-鿿]", text))
        latin = len(re.findall(r"[A-Za-z]", text))
        lang = "zh" if cjk > latin * 0.2 else "en"
    if lang == "zh":
        head = {"main": "# 方法与实验设置", "setup": "### 实验设置",
                "steps": "### 步骤", "params": "## 参数表",
                "datasets": "## 数据集与划分", "controls": "### 基线与对照",
                "repro": "### 复现清单", "limits": "### 限制条件",
                "structured": "## 结构化字段（机器校验结果，不属于正文叙事）",
                "review": "# 复核记录（不属于正文）",
                "confirm": "## 作者确认项", "uncert": "## 不确定性",
                "changes": "## 修改记录"}
    else:
        head = {"main": "# Methods and Experimental Setup",
                "setup": "### Experimental setup",
                "steps": "### Step-by-step procedure",
                "params": "## Parameter table",
                "datasets": "## Datasets and splits",
                "controls": "### Baselines and controls",
                "repro": "### Reproducibility checklist",
                "limits": "### Limitations",
                "structured": "## Structured fields (machine-checked, not part of the narrative)",
                "review": "# Review notes (not part of the manuscript)",
                "confirm": "## Author confirmation items",
                "uncert": "## Uncertainty", "changes": "## Change records"}
    main = _as_text(field_value(result, "methods_section"))
    # 正文若已带标题，不再重复添加总标题
    if main.lstrip().startswith("#"):
        parts = [main, ""]
    else:
        parts = [head["main"], ""]
        if main:
            parts += [main, ""]
    params = field_value(result, "parameters")
    if params:
        parts += [head["params"], "", _param_table(params, lang), ""]
    datasets = field_value(result, "datasets")
    if datasets:
        parts += [head["datasets"], "",
                  _dataset_table(datasets, lang), ""]
    # 结构化字段集中放在一个附录小节，避免与 methods_section 的叙事标题重复
    structured = []
    setup = _as_text(field_value(result, "experimental_setup"))
    if setup:
        structured += [head["setup"], "", setup, ""]
    steps = field_value(result, "steps")
    if steps:
        structured += [head["steps"], "", _as_text(steps), ""]
    controls = _as_text(field_value(result, "controls"))
    if controls:
        structured += [head["controls"], "", controls, ""]
    repro = _as_text(field_value(result, "reproducibility"))
    if repro:
        structured += [head["repro"], "", repro, ""]
    limits = _as_text(field_value(result, "limitations"))
    if limits:
        structured += [head["limits"], "", limits, ""]
    if structured:
        parts += [head["structured"], ""] + structured
    methods_path = out / "methods.md"
    methods_path.write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8")

    review = [head["review"], ""]
    review += [head["confirm"], ""]
    review += [_as_text(result.get("confirm_items")) or "_none_", ""]
    review += [head["uncert"], ""]
    review += [_as_text(result.get("uncertainty")) or "_none_", ""]
    review += [head["changes"], ""]
    review += [_as_text(result.get("change_records")) or "_none_", ""]
    review_path = out / "review_notes.md"
    review_path.write_text("\n".join(review).rstrip() + "\n", encoding="utf-8")
    return {"methods": str(methods_path), "review_notes": str(review_path)}


# ---------------------------------------------------------------- CLI

def _load_case(args):
    case_path = Path(args.case) if getattr(args, "case", None) else None
    if case_path and case_path.is_dir():
        case_path = find_case_file(case_path)
    case = load_json(case_path) if case_path and case_path.is_file() else None
    return case, case_path


def main():
    ap = argparse.ArgumentParser(description="输出契约适配器（方法与实验章节写作）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("discover")
    p.add_argument("--case", required=True)

    p = sub.add_parser("template")
    p.add_argument("--case", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--output", required=True)

    p = sub.add_parser("apply")
    p.add_argument("--result", required=True)
    p.add_argument("--patch", required=True)
    p.add_argument("--case")
    p.add_argument("--work", default="/app/work",
                   help="包含 evidence_pack.json 的工作目录（默认 /app/work）")

    p = sub.add_parser("validate")
    p.add_argument("--result", required=True)
    p.add_argument("--case")
    p.add_argument("--work")

    p = sub.add_parser("export")
    p.add_argument("--result", required=True)
    p.add_argument("--out", required=True)

    args = ap.parse_args()
    if args.cmd == "discover":
        case, cpath = _load_case(args)
        fields, found = contract_fields(case)
        print(json.dumps({"case_id": case_id_of(case, cpath),
                          "contract_path": found, "fields": fields},
                         ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "template":
        case, cpath = _load_case(args)
        work = Path(args.work)
        facts = load_json(work / "facts.json") if (work / "facts.json").is_file() else {}
        materials = []
        for mp in sorted((work / "materials").glob("*.material.json")):
            materials.append(load_json(mp))
        result, _ = build_result(case, work, cpath, materials, facts)
        pack = load_evidence_pack(work)
        save_json(work / "answers.template.json",
                  build_answer_template(result, facts, pack=pack))
        save_json(args.output, result)
        print(json.dumps({"ok": True, "case_id": result["case_id"],
                          "status": result["status"],
                          "pending_fields": result["pending_fields"],
                          "result": args.output,
                          "template": str(work / "answers.template.json")},
                         ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "apply":
        result = load_json(args.result)
        patch = load_json(args.patch)
        case, _ = _load_case(args)
        pack = load_evidence_pack(getattr(args, "work", None))
        apply_patch(result, patch, case, pack=pack)
        save_json(args.result, result)
        unresolved = (result.get("_meta") or {}).get("unresolved_evidence", [])
        out = {"ok": not unresolved, "status": result.get("status"),
               "pending_fields": result.get("pending_fields", []),
               "change_records": len(result.get("change_records", [])),
               "evidence_ids_unresolved": unresolved}
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0 if not unresolved else 1
    if args.cmd == "validate":
        result = load_json(args.result)
        case, _ = _load_case(args)
        report = validate(result, case, args.work)
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if report["ok"] else 1
    if args.cmd == "export":
        result = load_json(args.result)
        print(json.dumps({"ok": True, "outputs": export_result(result, args.out)},
                         ensure_ascii=False, indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
