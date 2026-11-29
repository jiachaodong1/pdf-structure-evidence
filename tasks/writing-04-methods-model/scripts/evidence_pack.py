#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
证据包（model-first v4 的核心）：把 facts.json 整理成「模型可直接写作」的材料，
但不生成任何正文句子。

输出两部分：
1. evidence_pack.json / evidence_pack.md
   - field_briefs：每个语义字段（methods_section / experimental_setup / steps /
     controls / reproducibility / limitations）的要求、必须包含项、可用事实、
     可用证据 ID、建议结构、自查清单；
   - evidence_index：E001… 的 material + locator + quote（quote 逐字来自材料）；
   - conflicts / gaps：必须显式处理的冲突与缺口；
   - writing_rules：数字、来源、冲突、缺口、方法章不写结果的硬规则。
2. answers.template.json
   - 语义字段留空（pending），由 Harness 模型真实写作；
   - 每个字段附带 requirement / facts / evidence_ids / outline / self_check。

设计原则：
- 只整理事实与来源，不拼接正文；
- evidence quote 一律取自 facts.source.quote（已由 materials.py 从原文定位）；
- 模型只能引用 E 编号或逐字 quote；apply 时把 E 编号展开成完整证据。
"""

import json
import re
from collections import OrderedDict
from pathlib import Path

SCHEMA_VERSION = "1.0"
TOOL_VERSION = "1.0.0"

SEMANTIC_FIELDS = [
    "methods_section", "experimental_setup", "steps", "controls",
    "reproducibility", "limitations",
]

FIELD_TYPES = {
    "methods_section": "string",
    "experimental_setup": "object_or_string",
    "steps": "list",
    "controls": "list",
    "reproducibility": "object",
    "limitations": "list",
}

CJK_RE = re.compile(r"[一-鿿]")
LATIN_RE = re.compile(r"[A-Za-z]")

# 字段要求：只写“必须报告什么”，不提供可抄的论文句子。
FIELD_SPECS = {
    "methods_section": {
        "requirement": (
            "写成可执行的 Methods & Experimental Setup 章节（Markdown）。按"
            "数据与预处理 → 模型/方法 → 训练设置 → 评测协议 → 基线与对照 → "
            "复现状态 → 限制条件的顺序组织；每一段先写材料报告了什么，再写"
            "材料没有报告什么。"),
        "must_include": [
            "数据集名称、版本、规模、预处理、划分与各子集用途（材料有的写，没有的写 not reported/未报告）",
            "模型/方法结构与关键配置（层数、维度、头数、词表、dropout 等，按材料实际项）",
            "优化器、学习率、batch、训练步数/epoch、warmup、正则化（按材料实际项）",
            "硬件（GPU/TPU 型号与数量）、软件版本、运行环境",
            "训练/验证/测试流程分开写；模型选择准则与最终评测分开",
            "基线与对照：对象、版本、是否同预算、指标、统计方式",
            "复现状态：代码版本、环境、命令、数据获取/许可、种子、重复次数",
            "参数冲突：写出双方取值与来源，并说明待作者确认",
            "限制条件：具体失效场景与适用范围",
        ],
        "avoid": [
            "不要在方法章写 BLEU/准确率等结果值（除非材料明确把它定义为协议/选择依据）",
            "不要写材料中没有的数字、版本、引用或数据集",
            "不要把多个操作压成一句；步骤细节放到 steps 字段",
        ],
        "outline": [
            "Data and preprocessing / 数据与预处理",
            "Model or method / 模型或方法",
            "Training setup / 训练设置",
            "Evaluation protocol / 评测协议",
            "Baselines and controls / 基线与对照",
            "Reproducibility status / 复现状态",
            "Limitations / 限制条件",
        ],
        "self_check": [
            "正文每个数字都能在 field facts 或 evidence quote 中找到",
            "训练/验证/测试条件没有串台",
            "每个冲突参数都写出双方取值或明确标注待确认",
            "未报告项写 not reported/未报告，并进入 confirm_items",
            "没有结果值、没有材料外引用",
        ],
        "evidence_min": 3,
    },
    "experimental_setup": {
        "requirement": (
            "训练、验证、测试分开描述；给出硬件、软件版本、运行环境、随机种子、"
            "重复次数。材料未报告的项写 not reported/未报告，并列入 confirm_items。"),
        "must_include": [
            "training：数据、batch、优化器、学习率、步数/epoch、warmup、精度",
            "validation：验证集名称/版本、模型选择准则、checkpoint 策略",
            "test：测试集、解码参数、评价指标",
            "hardware：GPU/TPU 型号与数量",
            "software：框架、Python、CUDA 等精确版本",
            "environment：容器/conda/OS（材料没有则 not reported）",
            "seed：随机种子",
            "repeats：独立重复次数与聚合方式",
        ],
        "avoid": [
            "不要把验证集写成测试集",
            "不要用“标准环境”“常见配置”替代版本号",
        ],
        "outline": ["training", "validation", "test", "hardware",
                    "software", "environment", "seed", "repeats"],
        "self_check": [
            "八个键都有值（可以是 not reported）",
            "训练/验证/测试没有混写",
            "版本与种子来自材料",
        ],
        "evidence_min": 2,
    },
    "steps": {
        "requirement": (
            "有序步骤列表。每步写清 input（输入）→ operation（操作）→ output（产物）"
            "→ condition（判断条件/分支），不要把多步压成一句。"),
        "must_include": [
            "数据准备/预处理步骤（输入数据、预处理操作、输出划分或文件）",
            "模型配置步骤（配置来源、关键结构参数）",
            "训练步骤（数据与配置、优化设置、输出 checkpoint、硬件/种子条件）",
            "评测步骤（checkpoint、测试集、解码参数、指标）",
            "对照步骤（如材料有基线/消融）",
        ],
        "avoid": [
            "不要只写“先预处理再训练”",
            "步骤顺序要与材料中的命令/章节一致",
            "不要把结果值写进步骤",
        ],
        "outline": ["prepare data", "configure model", "train", "evaluate",
                    "compare with baseline"],
        "self_check": [
            "至少 4 步",
            "每步四个键都有内容",
            "每步至少一条 evidence_id（材料没有的步骤不写）",
        ],
        "evidence_min": 2,
    },
    "controls": {
        "requirement": (
            "基线与对照：对象、版本、是否同预算（数据/算力/步数）、评价指标、"
            "统计方式。材料没有基线时，写 not reported 并说明不能支撑比较性结论。"),
        "must_include": [
            "baseline：基线对象/模型名",
            "version：版本、release 或年份",
            "same_budget：是否同数据、同算力、同步数",
            "metric：评价指标与聚合方式",
            "statistics：重复次数、均值/方差/置信区间/显著性检验",
        ],
        "avoid": [
            "不要写“显著优于”而没有统计检验",
            "不要把不同规模的实验当成同预算对照",
        ],
        "outline": ["baseline object", "version", "same-budget status",
                    "metric", "statistics"],
        "self_check": [
            "至少一条对照记录（没有基线也要写 not reported 记录）",
            "每条记录五个键都有值",
            "结论限定为材料能支撑的范围",
        ],
        "evidence_min": 1,
    },
    "reproducibility": {
        "requirement": (
            "复现清单：代码版本、环境、运行命令、数据获取方式/许可、随机种子、"
            "重复次数、硬件。材料没有的写 not reported/未报告，不要猜测。"),
        "must_include": [
            "code_version：git commit / release / 仓库",
            "environment：Python / 框架 / CUDA / 关键库版本",
            "command：数据准备、训练、评测命令或入口",
            "data_access：下载地址、许可、获取方式",
            "seed：随机种子",
            "repeats：独立重复次数与聚合方式",
            "hardware：GPU/TPU 型号与数量",
        ],
        "avoid": [
            "不要用“代码已开源”替代 commit/release",
            "不要把未报告的版本写成常见版本",
        ],
        "outline": ["code_version", "environment", "command", "data_access",
                    "seed", "repeats", "hardware"],
        "self_check": [
            "七个键都有值（可以是 not reported）",
            "命令逐字来自材料",
            "缺口同时进入 confirm_items",
        ],
        "evidence_min": 2,
    },
    "limitations": {
        "requirement": (
            "限制条件必须落到具体失效场景与适用范围：条件（when/if/在…下）+ "
            "具体对象（数据集/指标/硬件/语言/序列长度）+ 后果（不能外推/需要重跑）。"
            "限制应由材料缺口或冲突生成，不要写套话。"),
        "must_include": [
            "由未报告项导致的失效场景（如无 seed、无重复、无版本、无代码版本）",
            "由数据/划分缺失导致的适用范围限制",
            "由基线缺失或版本不明导致的比较性结论限制",
            "由冲突参数导致的可复现性限制",
        ],
        "avoid": [
            "“存在一定局限性”“泛化能力有限”“未来工作将进一步研究”",
            "没有条件、对象或后果的空泛句子",
        ],
        "outline": ["condition", "object", "consequence"],
        "self_check": [
            "至少 2 条",
            "每条含条件词、具体对象与后果",
            "没有纯套话",
        ],
        "evidence_min": 0,
    },
}

WRITING_RULES = [
    "语义字段必须由模型真实写作，不能留空；run_case.py 不会自动生成正文。",
    "正文中的每个数字、参数取值、版本、数据集与划分都必须来自 facts / evidence "
    "quote / 材料原文；不得为了句子通顺补数值。",
    "参数冲突不得静默取一个值：正文写出双方取值与来源，并保留在 confirm_items。",
    "材料未报告的内容写 not reported/未报告，并进入 confirm_items 与 uncertainty；"
    "不要猜测版本、种子、重复次数或硬件。",
    "evidence 用 E 编号引用（apply 会自动展开）；也可以写完整 "
    "{field, material, locator, quote}，但 quote 必须逐字来自材料。",
    "方法章不写结果值（BLEU/准确率等）；结果只用于确认协议时，需材料明确说明。",
    "语言跟随 case.language / task.md：中文任务写中文正文，术语保留英文原词。",
    "不得新增材料外的引用、文献编号、数据集或基线。",
]


# ---------------------------------------------------------------- 基础工具

def norm_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


def detect_language(case, materials, task_text=""):
    """优先 case.language；其次 task.md 的明确语言要求；否则按材料主体判断。"""
    if isinstance(case, dict):
        for key in ("language", "target_language", "lang", "locale",
                    "writing_language", "output_language"):
            val = case.get(key)
            if isinstance(val, str) and val.strip():
                low = val.strip().lower()
                if low in ("zh", "zh-cn", "zh_cn", "cn", "chinese", "中文",
                           "汉语", "简体中文"):
                    return "zh"
                if low in ("en", "en-us", "en_us", "english", "英文", "英语"):
                    return "en"
    if task_text:
        if re.search(r"(?:请|要求|需|必须)?\s*(?:用|以)\s*中文|"
                     r"中文(?:撰写|写作|输出|成稿|版)|简体中文|"
                     r"(?:输出|撰写|写作|成稿|回答|返回)(?:为|成|使用)?\s*中文",
                     task_text):
            return "zh"
        if re.search(r"(?:write|output|respond|answer)\s+in\s+English|"
                     r"(?:用|以)\s*英文|英文(?:撰写|写作|输出|成稿)|"
                     r"(?:output|write|respond|answer)\s+(?:in\s+)?English",
                     task_text, re.I):
            return "en"
    corpus = "\n".join((m.get("text") or "")[:20000] for m in materials or [])
    cjk = len(CJK_RE.findall(corpus))
    latin = len(LATIN_RE.findall(corpus))
    if cjk + latin == 0:
        return "en"
    return "zh" if cjk / float(cjk + latin) >= 0.2 else "en"


def _src_key(src):
    return (src.get("material"), src.get("locator"),
            norm_ws(src.get("quote"))[:200])


def _add_source(index, seen, src, supports, tag):
    if not isinstance(src, dict) or not norm_ws(src.get("quote")):
        return None
    key = _src_key(src)
    if key in seen:
        eid = seen[key]
        entry = index[eid]
        if supports not in entry["supports"]:
            entry["supports"].append(supports)
        if tag and tag not in entry["tags"]:
            entry["tags"].append(tag)
        return eid
    eid = "E%03d" % (len(index) + 1)
    entry = {
        "id": eid,
        "material": src.get("material"),
        "locator": src.get("locator"),
        "quote": norm_ws(src.get("quote"))[:400],
    }
    if src.get("page") is not None:
        entry["page"] = src.get("page")
    if src.get("block_id"):
        entry["block_id"] = src.get("block_id")
    entry["supports"] = [supports]
    entry["tags"] = [tag] if tag else []
    index[eid] = entry
    seen[key] = eid
    return eid


def _param_supports(row):
    target = row.get("target") or "general"
    name = row.get("name") or ""
    out = []
    if target in ("training", "model", "data", "general"):
        out += ["methods_section", "experimental_setup", "steps"]
    if target == "runtime":
        out += ["experimental_setup", "reproducibility"]
    if target == "evaluation":
        out += ["methods_section", "controls"]
    if name in ("seed", "repeats", "code_version", "mixed_precision"):
        out.append("reproducibility")
    if name in ("dataset", "train_size", "vocab_size", "batch_tokens"):
        out.append("datasets")
    # 去重保序
    seen, uniq = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq


def build_evidence_index(facts):
    """从 facts 的 source 建立 E 编号索引；顺序固定，保证可重复。"""
    index, seen = OrderedDict(), {}

    def add_many(sources, supports, tag):
        ids = []
        for s in sources or []:
            eid = _add_source(index, seen, s, supports[0], tag)
            if eid:
                for extra in supports[1:]:
                    if extra not in index[eid]["supports"]:
                        index[eid]["supports"].append(extra)
                ids.append(eid)
        return ids

    # 1) 参数行
    for row in facts.get("parameters", []) or []:
        add_many(row.get("sources", []), _param_supports(row),
                 "parameter:%s" % row.get("name"))
    # 2) 数据集
    for d in facts.get("datasets", []) or []:
        add_many(d.get("sources", []), ["datasets", "methods_section"],
                 "dataset:%s" % (d.get("slug") or d.get("name")))
    # 3) 环境
    env = facts.get("environment", {}) or {}
    add_many(env.get("sources", []), ["experimental_setup", "reproducibility"],
             "environment")
    # 4) 命令
    for c in facts.get("commands", []) or []:
        add_many([c.get("source")], ["steps", "reproducibility"], "command")
    # 5) 对照
    for c in facts.get("controls", []) or []:
        add_many([c.get("source")], ["controls", "methods_section"], "control")
    # 6) 协议细节
    for d in facts.get("details", []) or []:
        add_many([d.get("source")], ["methods_section", "experimental_setup"],
                 "detail:%s" % d.get("name"))
    # 7) 冲突双方来源
    for c in facts.get("conflicts", []) or []:
        for v in c.get("values", []) or []:
            add_many(v.get("sources", []),
                     ["methods_section", "limitations", "confirm_items"],
                     "conflict:%s" % c.get("name"))
    # 8) 其他事实（指标、划分、预处理、用途、复现线索、步骤候选）
    type_supports = {
        "metric": ["controls", "methods_section"],
        "split": ["datasets", "methods_section", "experimental_setup"],
        "dataset_preprocess": ["datasets", "methods_section", "steps"],
        "dataset_usage": ["datasets", "methods_section"],
        "dataset_scale": ["datasets", "methods_section"],
        "dataset_name": ["datasets", "methods_section"],
        "repro_hint": ["reproducibility"],
        "step_hint": ["steps"],
    }
    for f in facts.get("facts", []) or []:
        sup = type_supports.get(f.get("type"))
        if not sup:
            continue
        add_many([f.get("source")], sup, f.get("type"))
    return index


def _param_contexts(row):
    """参数行的全部上下文；兼容 contexts 列表与单值 context。"""
    ctxs = row.get("contexts")
    if isinstance(ctxs, list):
        return [c for c in ctxs if c]
    if row.get("context"):
        return [row["context"]]
    return []


def _param_compact(row, evidence_ids):
    src = (row.get("sources") or [{}])[0]
    ctxs = _param_contexts(row)
    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "value": row.get("value"),
        "unit": row.get("unit"),
        "target": row.get("target"),
        "contexts": "、".join(ctxs) or "-",
        # 多上下文参数：正文必须把每个上下文分开写，不能混用
        "multi_context": len(ctxs) > 1,
        "status": row.get("status"),
        "source": "%s / %s" % (src.get("material"), src.get("locator")),
        "evidence_ids": evidence_ids,
    }


def multi_context_params(facts):
    """返回需要分开写的参数：上下文 ≥2，或同名参数出现多个不同取值。

    model-first 下脚本不写正文，但必须把「哪些参数有多个上下文」显式交给
    模型，否则模型容易把 base/big、训练/测试等变体混写或写成 not reported。
    """
    rows = [r for r in (facts.get("parameters") or []) if isinstance(r, dict)]
    grouped = OrderedDict()
    for r in rows:
        key = (r.get("name") or "").strip().lower()
        if not key:
            continue
        item = grouped.setdefault(key, {"name": r.get("name"),
                                        "values": [], "contexts": []})
        v = r.get("value")
        if v not in item["values"]:
            item["values"].append(v)
        for c in _param_contexts(r):
            if c not in item["contexts"]:
                item["contexts"].append(c)
    out = []
    for item in grouped.values():
        if len(item["contexts"]) > 1 or len(item["values"]) > 1:
            item["reason"] = ("同一参数记录到多个上下文"
                              if len(item["contexts"]) > 1
                              else "同名参数有多个不同取值")
            out.append(item)
    return out


def _rows_for_targets(rows, targets):
    return [r for r in rows if (r.get("target") or "general") in targets]


def _ids_for_rows(rows, ev_index):
    """按参数行来源定位查 E 编号（同 quote 去重）。"""
    out = []
    for r in rows:
        for s in r.get("sources", []) or []:
            q = norm_ws(s.get("quote"))[:200]
            for eid, e in ev_index.items():
                if (e.get("material") == s.get("material")
                        and norm_ws(e.get("quote"))[:200] == q):
                    if eid not in out:
                        out.append(eid)
                    break
    return out


def _filter_evidence(ev_index, fields, tags=None, limit=30):
    """按 supports / tags 过滤证据；保持 E 编号顺序。"""
    out = []
    for eid, e in ev_index.items():
        if fields and not set(fields) & set(e.get("supports", [])):
            continue
        if tags and not any(t in (e.get("tags") or []) for t in tags):
            continue
        out.append(eid)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------- 字段简报

def _facts_for_field(canon, facts, ev_index):
    params = [r for r in facts.get("parameters", []) if isinstance(r, dict)]
    datasets = facts.get("datasets", []) or []
    env = facts.get("environment", {}) or {}
    commands = facts.get("commands", []) or []
    controls = facts.get("controls", []) or []
    details = facts.get("details", []) or []
    conflicts = facts.get("conflicts", []) or []
    gaps = facts.get("gaps", []) or []
    hints = []
    for f in facts.get("facts", []) or []:
        if f.get("type") != "step_hint":
            continue
        src = f.get("source") or {}
        hints.append({"title": f.get("value"),
                      "material": src.get("material"),
                      "locator": src.get("locator")})
        if len(hints) >= 12:
            break
    out = {}

    if canon == "methods_section":
        out["parameters"] = [_param_compact(r, _ids_for_rows([r], ev_index))
                             for r in params]
        out["multi_context_parameters"] = multi_context_params(facts)
        out["datasets"] = datasets
        out["environment"] = {k: v for k, v in env.items() if v and k != "sources"}
        out["controls"] = controls[:6]
        out["details"] = details[:20]
        out["commands"] = [{"text": c.get("text")} for c in commands[:6]]
        out["conflicts"] = [{"id": c.get("id"), "name": c.get("name"),
                             "values": [v.get("value") for v in c.get("values", [])]}
                            for c in conflicts]
        out["gaps"] = [{"category": g.get("category"),
                        "question": g.get("question")} for g in gaps]
        out["section_hints"] = hints
    elif canon == "experimental_setup":
        rows = _rows_for_targets(params, ("training", "runtime", "model"))
        out["parameters"] = [_param_compact(r, _ids_for_rows([r], ev_index))
                             for r in rows]
        out["multi_context_parameters"] = multi_context_params(facts)
        out["environment"] = {k: v for k, v in env.items() if v and k != "sources"}
        out["datasets"] = datasets
        out["details"] = [d for d in details
                          if d.get("name") in ("step_time", "training_hours",
                                               "training_days")]
        out["gaps"] = [{"category": g.get("category"),
                        "question": g.get("question")} for g in gaps
                       if g.get("category") in ("seed", "repeats",
                                                "software_version", "hardware")]
    elif canon == "steps":
        out["commands"] = [{"text": c.get("text"),
                            "source": "%s / %s" % (
                                (c.get("source") or {}).get("material"),
                                (c.get("source") or {}).get("locator"))}
                           for c in commands[:8]]
        out["datasets"] = [{"name": d.get("name"),
                            "preprocessing": d.get("preprocessing"),
                            "splits": d.get("splits"),
                            "sources": d.get("sources", [])[:1]}
                           for d in datasets]
        out["parameters"] = [_param_compact(r, _ids_for_rows([r], ev_index))
                             for r in params
                             if r.get("target") in ("model", "training",
                                                    "evaluation", "data")]
        out["controls"] = controls[:4]
        out["details"] = details[:12]
        out["section_hints"] = hints
    elif canon == "controls":
        out["controls"] = controls
        out["metrics"] = [r for r in params if r.get("name") == "metric"]
        out["repeats"] = [r for r in params if r.get("name") == "repeats"]
        out["gaps"] = [{"category": g.get("category"),
                        "question": g.get("question")} for g in gaps
                       if g.get("category") in ("control", "baseline_version",
                                                "evaluation_metric", "repeats")]
    elif canon == "reproducibility":
        rows = [r for r in params
                if r.get("name") in ("seed", "repeats", "code_version",
                                     "mixed_precision", "framework",
                                     "python_version", "cuda_version")]
        out["parameters"] = [_param_compact(r, _ids_for_rows([r], ev_index))
                             for r in rows]
        out["environment"] = {k: v for k, v in env.items() if v and k != "sources"}
        out["commands"] = [{"text": c.get("text"),
                            "source": "%s / %s" % (
                                (c.get("source") or {}).get("material"),
                                (c.get("source") or {}).get("locator"))}
                           for c in commands[:8]]
        out["gaps"] = [{"category": g.get("category"),
                        "question": g.get("question")} for g in gaps]
    elif canon == "limitations":
        out["gaps"] = gaps
        out["conflicts"] = conflicts
        out["datasets"] = [{"name": d.get("name"),
                            "missing": d.get("missing", [])}
                           for d in datasets]
        out["missing_environment"] = [
            k for k in ("hardware", "gpus", "gpu_type", "framework",
                        "framework_version", "python_version", "cuda_version")
            if not env.get(k)]
    return out


def build_field_briefs(facts, ev_index, contract_fields):
    """为每个语义字段构建写作简报；未知契约字段给通用提示。"""
    canon_to_name = {}
    for f in contract_fields or []:
        canon_to_name.setdefault(f.get("canonical"), f.get("name"))
    briefs = OrderedDict()

    for canon in SEMANTIC_FIELDS:
        spec = FIELD_SPECS[canon]
        name = canon_to_name.get(canon, canon)
        supports = ["methods_section"] if canon == "methods_section" else \
            [canon, "methods_section"]
        ev_ids = _filter_evidence(ev_index, supports, limit=30)
        briefs[canon] = {
            "contract_name": name,
            "field_type": FIELD_TYPES[canon],
            "required": True,
            "requirement": spec["requirement"],
            "must_include": spec["must_include"],
            "avoid": spec["avoid"],
            "outline": spec["outline"],
            "self_check": spec["self_check"],
            "evidence_min": spec["evidence_min"],
            "facts": _facts_for_field(canon, facts, ev_index),
            "evidence_ids": ev_ids,
        }

    # 无法映射到规范名的契约字段：保留原名，给通用写作要求
    for f in contract_fields or []:
        canon = f.get("canonical")
        name = f.get("name")
        if canon in SEMANTIC_FIELDS or name in briefs:
            continue
        if canon in ("parameters", "datasets", "environment", "sources",
                     "evidence", "confirm_items", "change_records",
                     "facts_summary", "status", "uncertainty"):
            continue
        briefs[name] = {
            "contract_name": name,
            "field_type": "string_or_list",
            "required": True,
            "requirement": (
                "该字段不在内置语义字段内，按 output_contract 的描述填写；"
                "只使用 facts / evidence / 材料原文中的事实。"),
            "must_include": [f.get("description") or "按契约说明"],
            "avoid": ["不要留空", "不要编造材料外事实"],
            "outline": [],
            "self_check": ["内容可由材料回查"],
            "evidence_min": 1,
            "facts": {},
            "evidence_ids": _filter_evidence(ev_index, [], limit=20),
        }
    return briefs


# ---------------------------------------------------------------- 证据包

def build_pack(case, facts, materials, task_text, contract_fields,
               missing=None, urls=None, ing_errors=None, case_path=None):
    lang = detect_language(case, materials, task_text)
    ev_index = build_evidence_index(facts)
    briefs = build_field_briefs(facts, ev_index, contract_fields)
    stats = facts.get("stats", {}) or {}
    contract_canon = {f.get("canonical") for f in contract_fields or []}
    semantic_fields = [c for c in SEMANTIC_FIELDS if c in contract_canon]
    if not semantic_fields:
        semantic_fields = list(SEMANTIC_FIELDS)
    pack = {
        "schema_version": SCHEMA_VERSION,
        "tool": "evidence_pack.py",
        "version": TOOL_VERSION,
        "case_id": None,
        "language": lang,
        "generated_for": "model-first methods writing",
        "task_excerpt": (task_text or "").strip()[:1200],
        "materials": [m["source"] for m in materials],
        "missing_materials": missing or [],
        "remote_urls": urls or [],
        "ingest_errors": ing_errors or [],
        "stats": stats,
        "semantic_fields": semantic_fields,
        "contract_fields": contract_fields or [],
        "field_briefs": briefs,
        "evidence_index": ev_index,
        "conflicts": facts.get("conflicts", []) or [],
        "gaps": facts.get("gaps", []) or [],
        "writing_rules": WRITING_RULES,
        "answers_schema": {
            "methods_section": "string（Markdown 正文，必写）",
            "experimental_setup": "object（training/validation/test/hardware/"
                                  "software/environment/seed/repeats）或 string",
            "steps": "list[object]：step/input/operation/output/condition/"
                     "evidence_ids",
            "controls": "list[object]：baseline/version/same_budget/metric/"
                        "statistics/status/evidence_ids",
            "reproducibility": "object：code_version/environment/command/"
                               "data_access/seed/repeats/hardware",
            "limitations": "list[string]：条件 + 对象 + 后果，至少 2 条",
            "evidence": "list：{field, evidence_id} 或 "
                        "{field, material, locator, quote}",
            "status": "success / partial / undetermined / refused / failed",
        },
        "provenance_policy": {
            "numbers": "正文数字只能来自 field facts、evidence quote 或材料原文；"
                       "validate 会拦截材料中不存在的数字。",
            "quotes": "evidence.quote 必须逐字来自材料；用 E 编号时 apply 自动展开。",
            "conflicts": "每个冲突参数必须在正文写出双方取值或明确标注待确认，"
                         "validate 会拦截静默取值。",
            "gaps": "材料未报告项写 not reported/未报告，并进入 confirm_items。",
            "results": "方法章不写结果值。",
        },
    }
    case_id = None
    if isinstance(case, dict):
        case_id = case.get("case_id") or case.get("caseId") or case.get("id")
    if not case_id and case_path:
        case_id = Path(case_path).stem
    pack["case_id"] = case_id or "unknown"
    return pack


def _truncate(text, n=200):
    text = norm_ws(text)
    return text if len(text) <= n else text[:n] + "…"


def _brief_md(canon, brief, ev_index):
    lines = ["### `%s`（契约字段 `%s`，类型 %s）" % (
        canon, brief.get("contract_name"), brief.get("field_type")), ""]
    lines.append("- **要求**：%s" % brief["requirement"])
    lines.append("- **必须包含**：")
    for x in brief["must_include"]:
        lines.append("  - %s" % x)
    if brief.get("avoid"):
        lines.append("- **避免**：")
        for x in brief["avoid"]:
            lines.append("  - %s" % x)
    if brief.get("outline"):
        lines.append("- **建议结构**：%s" % " → ".join(brief["outline"]))
    lines.append("- **自查**：")
    for x in brief["self_check"]:
        lines.append("  - [ ] %s" % x)
    lines.append("")

    facts = brief.get("facts") or {}
    if facts:
        lines.append("**可用事实（数字只能从这里或证据原文取）**：")
        lines.append("")
        params = facts.get("parameters") or []
        if params:
            by_target = OrderedDict()
            for p in params:
                by_target.setdefault(p.get("target") or "general", []).append(p)
            for target, rows in by_target.items():
                limit = 14 if canon == "methods_section" else 10
                bits = []
                for p in rows[:limit]:
                    ctx = ""
                    if len(rows) > 1 and p.get("contexts") not in ("", "-"):
                        ctx = " (%s)" % p.get("contexts")
                    eid = (" [" + "、".join(p.get("evidence_ids") or []) + "]") \
                        if p.get("evidence_ids") else ""
                    bits.append("`%s`=%s%s%s" % (p.get("name"), p.get("value"),
                                                 ctx, eid))
                lines.append("- 参数/%s：%s%s" % (
                    target, "；".join(bits),
                    "；……共 %d 行" % len(rows) if len(rows) > limit else ""))
        datasets = facts.get("datasets") or []
        multi = facts.get("multi_context_parameters") or []
        if multi:
            lines.append("")
            lines.append("**⚠ 多上下文参数（正文必须按上下文分开写，"
                         "不得混用或合并成一个值）**：")
            for m in multi:
                ctxs = "；".join(str(c) for c in m.get("contexts") or []) or "无上下文"
                lines.append("- `%s`：取值 %s；上下文：%s（%s）" % (
                    m.get("name"),
                    "、".join(str(v) for v in m.get("values") or []),
                    ctxs, m.get("reason")))
            lines.append("")
        if datasets:
            bits = []
            for d in datasets[:4]:
                if not isinstance(d, dict):
                    continue
                bits.append("%s（version=%s；scale=%s；preprocessing=%s；"
                            "splits=%s；usage=%s）" % (
                                d.get("name"), d.get("version"), d.get("scale"),
                                d.get("preprocessing"),
                                json.dumps(d.get("splits", {}),
                                           ensure_ascii=False),
                                d.get("usage")))
            if bits:
                lines.append("- 数据集：" + "；".join(bits))
        env = facts.get("environment") or {}
        if env:
            lines.append("- 环境：`%s`" % json.dumps(env, ensure_ascii=False))
        hints = facts.get("section_hints") or []
        if hints:
            bits = ["`%s`（%s / %s）" % (h.get("title"), h.get("material"),
                                         h.get("locator")) for h in hints[:10]]
            lines.append("- 章节线索（可再用 query.py 查看对应页）：" + "；".join(bits))
        cmds = facts.get("commands") or []
        if cmds:
            bits = ["`%s`" % _truncate(c.get("text"), 140) for c in cmds[:5]]
            lines.append("- 命令：" + "；".join(bits))
        ctrls = facts.get("controls") or []
        if ctrls:
            bits = []
            for c in ctrls[:4]:
                if isinstance(c, dict):
                    bits.append("%s（版本=%s；同预算=%s）" % (
                        _truncate(c.get("text") or c.get("baseline"), 120),
                        c.get("has_version"), c.get("same_budget")))
            if bits:
                lines.append("- 对照：" + "；".join(bits))
        details = facts.get("details") or []
        if details:
            bits = ["%s=%s%s" % (d.get("name"), d.get("value"),
                                 (" " + d["unit"]) if d.get("unit") else "")
                    for d in details[:8]]
            lines.append("- 协议细节：" + "；".join(bits))
        conflicts = facts.get("conflicts") or []
        if conflicts:
            bits = []
            for c in conflicts:
                vals = [v.get("value") if isinstance(v, dict) else v
                        for v in c.get("values", [])]
                bits.append("%s：%s" % (c.get("name"),
                                        "；".join(str(v) for v in vals)))
            lines.append("- 相关冲突：" + "；".join(bits))
        gaps = facts.get("gaps") or []
        if gaps:
            bits = ["[%s] %s" % (g.get("category"), _truncate(g.get("question"), 150))
                    for g in gaps[:10]]
            lines.append("- 相关缺口：" + "；".join(bits))
        lines.append("")

    ev_ids = brief.get("evidence_ids") or []
    if ev_ids:
        lines.append("**可用证据 ID**：%s（完整 quote 见 evidence_pack.json）" %
                     "、".join(ev_ids))
        lines.append("")
    return lines


def render_markdown(pack):
    lines = ["# Evidence Pack — Methods & Experimental Setup（model-first v4）", ""]
    lines.append("- case_id：`%s`" % pack.get("case_id"))
    lines.append("- 目标语言：`%s`" % pack.get("language"))
    lines.append("- 材料：%d 个" % len(pack.get("materials") or []))
    for m in pack.get("materials") or []:
        lines.append("  - `%s`（%s，%s 字符%s）" % (
            m.get("name"), m.get("kind"), m.get("chars") or 0,
            "，%s 页" % m.get("pages") if m.get("pages") else ""))
    if pack.get("missing_materials"):
        lines.append("- **声明未找到**：%s" % pack["missing_materials"])
    if pack.get("remote_urls"):
        lines.append("- **远程 URL（未读取）**：%s" % pack["remote_urls"])
    if pack.get("ingest_errors"):
        lines.append("- **摄取失败**：%s" % pack["ingest_errors"])
    st = pack.get("stats") or {}
    lines.append("- 事实 %s；参数 %s；数据集 %s；对照 %s；步骤候选 %s；冲突 %s；缺口 %s"
                 % (st.get("facts"), st.get("parameters"), st.get("datasets"),
                    st.get("controls"), st.get("steps"), st.get("conflicts"),
                    st.get("gaps")))
    lines.append("")

    lines.append("## 0. 怎么用这个包（模型必读）")
    lines.append("")
    lines.append("1. 本包只提供事实、参数、证据与写作要求；**正文必须由模型写入 "
                 "`/app/work/answers.json`**，run_case.py 不会生成任何句子。")
    lines.append("2. 六个语义字段必须全部填写，不能留空；材料没有的内容写 "
                 "`not reported`/`未报告`，并保留在 `confirm_items`。")
    lines.append("3. 正文数字只能来自本包 field facts、evidence quote 或材料原文；"
                 "不得补造。")
    lines.append("4. `evidence` 用 E 编号引用；每个语义字段至少 "
                 "`evidence_min` 条（见字段说明）。")
    lines.append("5. 参数冲突必须写出双方取值与来源；不要静默选一个。")
    lines.append("6. 方法章不写结果值（BLEU/准确率等）。")
    lines.append("")
    if pack.get("task_excerpt"):
        lines.append("### 题面摘录")
        lines.append("")
        lines.append(pack["task_excerpt"])
        lines.append("")

    lines.append("## 1. 必写语义字段")
    lines.append("")
    ev_index = pack.get("evidence_index") or {}
    for canon, brief in (pack.get("field_briefs") or {}).items():
        lines += _brief_md(canon, brief, ev_index)

    if pack.get("conflicts"):
        lines.append("## 2. 参数冲突（必须显式处理）")
        lines.append("")
        for c in pack["conflicts"]:
            lines.append("- **%s**：%s" % (
                c.get("name"),
                "；".join("%s（%s）" % (
                    v.get("value"),
                    "、".join(v.get("contexts") or ["无上下文"]))
                    for v in c.get("values", []))))
            lines.append("  - 确认问题：%s" % c.get("question"))
            for v in c.get("values", []):
                for s in (v.get("sources") or [])[:1]:
                    lines.append("  - 来源：%s / %s / `%s`" % (
                        s.get("material"), s.get("locator"),
                        _truncate(s.get("quote"), 160)))
        lines.append("")

    if pack.get("gaps"):
        lines.append("## 3. 材料缺口（写 not reported + confirm_items）")
        lines.append("")
        for g in pack["gaps"]:
            lines.append("- [%s] %s（%s）" % (
                g.get("category"), g.get("question"), g.get("severity")))
        lines.append("")

    lines.append("## 4. 证据索引（E 编号）")
    lines.append("")
    lines.append("共 %d 条证据，编号 `E001…E%03d`。每条含 "
                 "material + locator + quote（PDF 另含 page/block_id），"
                 "完整内容见 `evidence_pack.json` 的 `evidence_index`。" % (
                     len(ev_index), len(ev_index)))
    lines.append("")
    lines.append("引用时写 `{\"field\": \"...\", \"evidence_id\": \"E001\"}`；"
                 "apply 会自动展开成完整证据。每个字段的可用 E 编号已列在"
                 "该字段的「可用证据 ID」行；需要看 quote 原文时，用 "
                 "`query.py --facts /app/work/facts.json --grep \"关键词\"`，"
                 "或读取 evidence_pack.json 的 evidence_index[ID]。")
    lines.append("")
    supports = {}
    for eid, e in ev_index.items():
        for s in e.get("supports") or []:
            supports.setdefault(s, []).append(eid)
    for field in ("methods_section", "experimental_setup", "steps", "controls",
                  "reproducibility", "datasets"):
        ids = supports.get(field) or []
        if ids:
            lines.append("- `%s`：%s%s" % (
                field, "、".join(ids[:20]),
                "……共 %d 条" % len(ids) if len(ids) > 20 else ""))
    lines.append("")

    lines.append("## 5. 写作硬规则")
    lines.append("")
    for i, rule in enumerate(pack.get("writing_rules") or [], 1):
        lines.append("%d. %s" % (i, rule))
    lines.append("")
    lines.append("## 6. answers.json 字段类型")
    lines.append("")
    for k, v in (pack.get("answers_schema") or {}).items():
        lines.append("- `%s`：%s" % (k, v))
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- 补答模板

def _compact_facts(facts):
    """补答模板只放紧凑事实摘要；完整事实在 evidence_pack.md/json。"""
    out = []
    for p in (facts.get("parameters") or [])[:24]:
        ctx = ""
        ctxs = p.get("contexts")
        if ctxs and ctxs != "-":
            ctx = "（%s）" % ctxs
        out.append("参数 %s = %s（%s）%s" % (
            p.get("name"), p.get("value"), p.get("target") or "-", ctx))
    for m in (facts.get("multi_context_parameters") or [])[:8]:
        out.append("⚠ 多上下文 %s：取值 %s；上下文 %s" % (
            m.get("name"),
            "、".join(str(v) for v in m.get("values") or []),
            "；".join(str(c) for c in m.get("contexts") or [])))
    for d in (facts.get("datasets") or [])[:6]:
        if isinstance(d, dict):
            out.append("数据集 %s（version=%s，scale=%s）" % (
                d.get("name"), d.get("version"), d.get("scale")))
    env = facts.get("environment") or {}
    if env:
        out.append("环境 %s" % json.dumps(
            {k: v for k, v in env.items() if v and k != "sources"},
            ensure_ascii=False))
    for c in (facts.get("commands") or [])[:4]:
        out.append("命令 `%s`" % c.get("text"))
    for c in (facts.get("conflicts") or [])[:4]:
        vals = [v.get("value") if isinstance(v, dict) else v
                for v in c.get("values", [])]
        out.append("冲突 %s：%s" % (c.get("name"), " vs ".join(map(str, vals))))
    for g in (facts.get("gaps") or [])[:8]:
        out.append("缺口 [%s] %s" % (g.get("category"), g.get("question")))
    return out


def build_answers_template(pack, result):
    fields = pack.get("contract_fields") or []
    briefs = pack.get("field_briefs") or {}
    template = {
        "_case_id": pack.get("case_id"),
        "_language": pack.get("language"),
        "_evidence_pack": "evidence_pack.json（本文件同目录）",
        "_how_to_fill": [
            "把本文件复制为 answers.json，然后填写所有 pending 语义字段。",
            "六个语义字段必须全部写满；材料没有的内容写 not reported/未报告，"
            "并保留在 confirm_items。",
            "正文数字只能来自 _field_notes 里的 facts、evidence quote 或材料原文。",
            "evidence 用 {field, evidence_id} 引用；quote 必须逐字来自材料。",
            "参数冲突必须在正文写出双方；不要静默选择。",
            "写完后运行：contract.py apply → methods_checks.py all → "
            "contract.py validate → contract.py export。",
        ],
        "_write_policy": pack.get("provenance_policy"),
        "_field_notes": {},
        "evidence": [],
        "confirm_items": result.get("confirm_items", []),
        "status": "partial",
    }
    allowed_semantic = set(pack.get("semantic_fields") or SEMANTIC_FIELDS)
    for canon, brief in briefs.items():
        if canon in SEMANTIC_FIELDS and canon not in allowed_semantic:
            continue
        name = brief.get("contract_name") or canon
        ftype = brief.get("field_type")
        if ftype == "string":
            template[name] = ""
        elif ftype == "list":
            template[name] = []
        elif ftype == "object":
            template[name] = {}
        elif ftype == "object_or_string":
            template[name] = {}
        else:
            template[name] = ""
        template["_field_notes"][name] = {
            "canonical": canon,
            "requirement": brief["requirement"],
            "outline": brief["outline"],
            "evidence_min": brief["evidence_min"],
            "key_facts": _compact_facts(brief.get("facts") or {}),
            "evidence_ids": brief.get("evidence_ids", [])[:30],
            "detail": "完整 must_include / avoid / self_check 见 evidence_pack.md 同名字段",
        }
    for f in fields:
        name = f.get("name")
        canon = f.get("canonical")
        if name in template or canon in ("status", "uncertainty", "sources",
                                         "parameters", "datasets", "evidence",
                                         "confirm_items", "change_records",
                                         "environment", "facts_summary"):
            continue
        template[name] = ""
        ev_index = pack.get("evidence_index")
        if not isinstance(ev_index, dict):
            ev_index = {}
        template["_field_notes"][name] = {
            "canonical": canon,
            "requirement": f.get("description") or "按契约说明填写",
            "evidence_ids": _filter_evidence(ev_index, [], limit=20),
        }
    return template
