#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约适配器：发现 case.json 的 output_contract，生成结果草稿，
合并 Agent 补答，校验字段/证据/参数来源，并导出可编辑稿件。

用法：
  python contract.py discover --case /input/case.json
  python contract.py template --case /input/case.json --work /app/work \
      --output /app/output/result.json
  python contract.py apply --result /app/output/result.json --patch /app/work/answers.json \
      --case /input/case.json
  python contract.py validate --result /app/output/result.json --case /input/case.json \
      --work /app/work
  python contract.py export --result /app/output/result.json --out /app/output

原则：
- 契约字段名不改写，原样写入 result.json；
- 能由材料确定的结构字段自动填，写作字段留 pending 并生成补答模板；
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

TOOL_VERSION = "2.0.0"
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
    return ALIAS_LOOKUP.get(n, n)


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
                    "baseline 未为凑字数扩写，可用材料内细节精修。" % (
                        n, lo, ("-%d" % hi) if hi else "+"))
    return None


def build_result(case, work_dir, case_path=None, materials=None, facts=None,
                 materials_meta=None, ing_errors=None, missing=None, urls=None,
                 task_text=""):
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
        # change_records / confirm_items 允许为空，不强制补答
        allow_empty = canon in ("change_records", "confirm_items")
        if val is None or (not allow_empty and isinstance(val, (list, dict, str))
                           and len(val) == 0):
            result[name] = None
            result["pending_fields"].append(name)
        else:
            result[name] = val
            filled[name] = canon

    # v2：确定性 baseline 写作（不依赖 Agent 补答）
    baseline_meta = None
    baseline_error = None
    try:
        import baseline as baseline_mod
        base = baseline_mod.build_baseline(
            case=case, facts=facts, materials=materials, task_text=task_text,
            ing_errors=ing_errors, missing=missing, urls=urls)
        auto = base.get("fields", {}) or {}
        # 契约字段名原样写入；同时保留规范字段名供导出使用
        for f in fields:
            canon = f["canonical"]
            val = auto.get(canon)
            if val is not None and not _is_empty(val):
                result[f["name"]] = val
                filled[f["name"]] = canon
                if canon not in result or _is_empty(result.get(canon)):
                    result[canon] = val
        for canon, val in auto.items():
            if not _is_empty(val):
                result.setdefault(canon, val)
        baseline_meta = base.get("meta")
        now = datetime.datetime.now().isoformat(timespec="seconds")
        for f in fields:
            if f["name"] in filled and f["canonical"] in auto:
                result["change_records"].append({
                    "field": f["name"], "action": "deterministic_baseline",
                    "tool": "baseline.py", "version": baseline_mod.VERSION,
                    "at": now,
                })
    except Exception as exc:  # baseline 失败不阻塞结构化字段
        baseline_error = "%s: %s" % (type(exc).__name__, exc)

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
    if baseline_meta:
        result["uncertainty"].append(
            "已由 baseline.py 确定性生成 Methods & Experiments baseline；"
            "材料未报告项以 not reported 写入并列入 confirm_items，"
            "参数冲突保留双方来源，未补造数值。")
    if baseline_error:
        result["uncertainty"].append("baseline 生成失败，写作字段保留补答：%s"
                                     % baseline_error)
    result["parameters"] = result.get("parameters") or facts.get("parameters", [])
    if _is_empty(result.get("datasets")):
        result["datasets"] = facts.get("datasets", [])
    result["environment"] = result.get("environment") or facts.get("environment", {})

    # 重新计算 pending：只有契约中仍为空（且不是可空字段）的字段才 pending
    allow_empty = {"change_records", "confirm_items"}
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
            "契约字段未能自动填充，需 Agent 依据材料补答：%s；"
            "未知契约字段请原样保留并说明，不能留空交卷。" % pending)

    result["_meta"] = {
        "tool": "contract.py",
        "version": TOOL_VERSION,
        "contract_path": cpath,
        "contract_found": bool(cpath),
        "contract_fields": fields,
        "filled_fields": sorted(filled.keys()),
        "auto_filled_fields": sorted(
            {f["name"] for f in fields
             if f["canonical"] in (baseline_meta or {}).get(
                 "auto_filled_fields", [])}),
        "baseline": baseline_meta,
        "baseline_error": baseline_error,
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


def build_answer_template(result, facts, task_text=""):
    """生成可填写的补答模板（扁平字段 + 下划线元数据）。"""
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
        }
        if canon == "methods_section":
            note["guidance"] = ("写成可执行的 Methods & Experiments 章节（Markdown）。"
                                "按数据→模型/方法→训练设置→评测→复现的顺序；每个数字"
                                "必须来自 facts_preview 或材料，并在 evidence 中给出引文。")
        elif canon == "experimental_setup":
            note["guidance"] = ("分别写训练/验证/测试流程；硬件、软件版本、运行环境、"
                                "随机种子、重复次数；材料未报告的写“未报告”并列入 confirm_items。")
        elif canon == "steps":
            note["guidance"] = ("有序步骤列表；每步写输入→操作→输出/判断条件，"
                                "避免把多步压成一句。")
        elif canon == "controls":
            note["guidance"] = ("基线与对照：对象、版本、是否同预算、评价指标与统计方式；"
                                "无法确认的对照条件写入 confirm_items。")
        elif canon == "reproducibility":
            note["guidance"] = ("复现清单：代码版本、环境、命令、数据获取、种子、重复次数、硬件。")
        elif canon == "limitations":
            note["guidance"] = ("限制条件要落到具体失效场景与适用范围；避免“泛化能力有限”套话。")
        note["relevant_facts"] = _relevant_fact_ids(canon, facts)
        notes[f["name"]] = note
    template = {
        "_case_id": result.get("case_id"),
        "_instructions": [
            "run_case.py 已用 baseline.py 确定性生成方法与实验章节；"
            "只有 pending_fields 中的未知契约字段需要补答。",
            "只依据材料与 /app/work/facts.json 填写；不得补造数值、版本或引用。",
            "每个数字/参数在 evidence 中给出 material + locator + quote（quote 必须能在材料原文找到）。",
            "参数冲突不得静默取一个值：正文写明冲突并列入 confirm_items。",
            "无法从材料确认的内容写“未报告”，列入 confirm_items 与 uncertainty。",
            "若精修 baseline，必须保留原有数字与来源；完成后运行 "
            "methods_checks.py all → contract.py apply → contract.py validate → contract.py export。",
        ],
        "_baseline": result.get("_meta", {}).get("baseline"),
        "_field_notes": notes,
        "_six_elements": {
            "steps": "步骤：输入→操作→输出/判断条件",
            "setup": "实验设置：训练/验证/测试分开；硬件、软件、环境、种子、重复",
            "parameters": "参数表：名称、取值、单位、作用对象、来源",
            "datasets": "数据集：名称、版本、规模、预处理、划分、用途",
            "controls": "对照：基线版本、同预算条件、指标与统计",
            "repro_limits": "复现清单 + 具体失效场景的限制条件",
        },
        "_evidence_format": {
            "field": "字段名",
            "material": "材料文件名",
            "locator": "定位（PDF: p3/b5；配置: config:key；日志: line 12）",
            "quote": "材料原文片段（逐字复制）",
            "page": "PDF 页码（可选）",
            "block_id": "PDF block id（可选）",
        },
        "_facts_preview": {
            "parameters": facts.get("parameters", [])[:40],
            "datasets": facts.get("datasets", []),
            "conflicts": facts.get("conflicts", []),
            "gaps": facts.get("gaps", []),
            "environment": facts.get("environment", {}),
            "commands": facts.get("commands", [])[:10],
            "steps_candidates": facts.get("steps", [])[:15],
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


def _relevant_fact_ids(canon, facts):
    wanted = {
        "methods_section": ("parameter", "dataset_mention", "step_hint", "control"),
        "experimental_setup": ("parameter", "env"),
        "steps": ("step_hint", "command"),
        "controls": ("control",),
        "reproducibility": ("command", "env", "parameter", "repro_hint"),
        "limitations": ("parameter", "dataset_mention"),
    }.get(canon, ())
    ids = [f["id"] for f in facts.get("facts", []) if f["type"] in wanted]
    return ids[:60]


# ---------------------------------------------------------------- 合并

def _is_empty(val):
    if val is None:
        return True
    if isinstance(val, str):
        return not val.strip() or bool(PLACEHOLDER_RE.search(val))
    if isinstance(val, (list, dict)):
        return len(val) == 0
    return False


def apply_patch(result, patch, case=None):
    if not isinstance(patch, dict):
        raise ValueError("answers 必须是 JSON 对象")
    fields, _ = contract_fields(case) if case is not None else ([], None)
    contract_names = [f["name"] for f in fields]
    canon_to_name = {f["canonical"]: f["name"] for f in fields}
    now = datetime.datetime.now().isoformat(timespec="seconds")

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
            merged = list(result.get(key, []))
            for x in val:
                if x not in merged:
                    merged.append(x)
            result[key] = merged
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
        if name not in result or _is_empty(result.get(name)):
            pending.append(name)
    result["pending_fields"] = pending
    if "status" not in patch:
        result["status"] = "success" if not pending else "partial"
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
                  "confirm_items"}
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

    # 冲突是否被显式处理
    facts_path = Path(work_dir) / "facts.json" if work_dir else None
    if facts_path and facts_path.is_file():
        facts = load_json(facts_path)
        uncovered = [c["name"] for c in facts.get("conflicts", [])
                     if not _mentions_conflict(result, c)]
        if uncovered:
            issues.append({"code": "conflicts_silent", "parameters": uncovered})
        gap_categories = [g["category"] for g in facts.get("gaps", [])]
        mentioned = " ".join(_all_strings(result))
        uncovered_gaps = [g for g in gap_categories if g not in mentioned]
        if uncovered_gaps:
            warnings.append({"code": "gaps_not_mentioned",
                             "categories": sorted(set(uncovered_gaps))[:20]})

    # 六要素覆盖（启发式，供自查）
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


def export_result(result, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lang = ((result.get("_meta") or {}).get("baseline") or {}).get(
        "language", "en")
    if lang == "zh":
        head = {"main": "# 方法与实验设置", "setup": "## 实验设置",
                "steps": "## 步骤", "params": "## 参数表",
                "datasets": "## 数据集与划分", "controls": "## 基线与对照",
                "repro": "## 复现清单", "limits": "## 限制条件",
                "review": "# 复核记录（不属于正文）",
                "confirm": "## 作者确认项", "uncert": "## 不确定性",
                "changes": "## 修改记录"}
    else:
        head = {"main": "# Methods and Experimental Setup",
                "setup": "## Experimental setup",
                "steps": "## Step-by-step procedure",
                "params": "## Parameter table",
                "datasets": "## Datasets and splits",
                "controls": "## Baselines and controls",
                "repro": "## Reproducibility checklist",
                "limits": "## Limitations",
                "review": "# Review notes (not part of the manuscript)",
                "confirm": "## Author confirmation items",
                "uncert": "## Uncertainty", "changes": "## Change records"}
    main = _as_text(result.get("methods_section"))
    # 正文若已带标题，不再重复添加总标题
    if main.lstrip().startswith("#"):
        parts = [main, ""]
    else:
        parts = [head["main"], ""]
        if main:
            parts += [main, ""]
    setup = _as_text(result.get("experimental_setup"))
    if setup:
        parts += [head["setup"], "", setup, ""]
    steps = result.get("steps")
    if steps:
        parts += [head["steps"], "", _as_text(steps), ""]
    if result.get("parameters"):
        parts += [head["params"], "", _param_table(result["parameters"], lang), ""]
    if result.get("datasets"):
        parts += [head["datasets"], "",
                  _dataset_table(result["datasets"], lang), ""]
    controls = _as_text(result.get("controls"))
    if controls:
        parts += [head["controls"], "", controls, ""]
    repro = _as_text(result.get("reproducibility"))
    if repro:
        parts += [head["repro"], "", repro, ""]
    limits = _as_text(result.get("limitations"))
    if limits:
        parts += [head["limits"], "", limits, ""]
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
        save_json(work / "answers.template.json", build_answer_template(result, facts))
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
        apply_patch(result, patch, case)
        save_json(args.result, result)
        print(json.dumps({"ok": True, "status": result.get("status"),
                          "pending_fields": result.get("pending_fields", []),
                          "change_records": len(result.get("change_records", []))},
                         ensure_ascii=False, indent=1))
        return 0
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
