#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
方法与实验章节的确定性复核：
- params：正文数字是否都能在材料中找到；参数表每行是否有来源；冲突是否被显式处理
- coverage：六类要素（步骤/设置/参数/数据集/对照/复现与限制）覆盖度
- repro：复现清单（代码版本/环境/命令/数据获取/种子/重复/硬件）
- limits：限制条件是否具体（失效场景而非套话）
- evidence：证据 quote 是否能在材料原文中找到
- placeholders：是否残留 TODO/待补 等占位符

用法：
  python methods_checks.py all --work /app/work --answers /app/work/answers.json
  python methods_checks.py params --work /app/work --answers /app/output/result.json
  python methods_checks.py coverage --answers /app/output/result.json
"""

import argparse
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

NUM_RE = re.compile(
    r"(?<![\w])(\d[\d,]*(?:\.\d+)?(?:[eE][+\-−]?\d+)?|10[−\-]\d+)"
    r"(?:\s*(million|billion|thousand))?(?:\s*%|\s*percent)?(?![\w])", re.I)
NUM_BROAD_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?(?:[eE][+\-−]?\d+)?|10[−\-]\d+)"
    r"(?:\s*(million|billion|thousand))?", re.I)
PLACEHOLDER_RE = re.compile(
    r"(TODO|TBD|FIXME|XXX|PLACEHOLDER|__FILL__|<fill|待补答|待填写)", re.I)

GENERIC_LIMIT_RE = re.compile(
    r"(may not generalize|泛化能力有限|存在局限|有一定的局限|limited by (?:data|compute)|"
    r"future work|有待进一步|尚需研究|仍需探索)", re.I)
CONDITION_RE = re.compile(
    r"\b(when|if|only|under|with|unless|where|beyond|larger|smaller|"
    r"low-resource|single|until|without|instead of|rather than)\b|"
    r"(在|当|仅|只|除非|对于|针对|超过|低于|单一|更大|更小|长句|低资源)", re.I)
SPECIFIC_RE = re.compile(
    r"(BLEU|ROUGE|F1|accuracy|AUC|RMSE|GPU|P100|V100|A100|seed|epoch|step|"
    r"token|sentence|dataset|language|domain|English|German|French|WMT|"
    r"newstest|transformer|model|hardware|batch|learning rate|dropout|"
    r"framework|Python|CUDA|code version|commit|release|checkpoint|baseline|"
    r"precision|数据集|语言|句子|模型|硬件|批次|随机种子|代码版本|版本|基线|"
    r"学习率|超参|训练|参数|冲突)")


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def norm_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


def fmt_decimal(d):
    try:
        d = d.normalize()
    except InvalidOperation:
        return None
    if d == d.to_integral_value():
        return str(d.quantize(Decimal(1)))
    return format(d, "f")


def canonical_number(token, mult=None):
    if token is None:
        return None
    s = str(token).strip().replace(",", "")
    s = s.replace("−", "-").replace("–", "-")
    m = re.match(r"^10-(\d{1,2})$", s)
    if m:
        s = "1e-%s" % m.group(1)
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if mult:
        factor = {"million": Decimal(1000000), "billion": Decimal(1000000000),
                  "thousand": Decimal(1000)}.get(mult.lower())
        if factor:
            d = d * factor
    return fmt_decimal(d)


def _field_map(result):
    meta = result.get("_meta") or {}
    out = {}
    for f in meta.get("contract_fields", []) or []:
        out.setdefault(f.get("canonical"), []).append(f.get("name"))
    return out


def values_for(result, canonical):
    vals = []
    fmap = _field_map(result)
    names = list(fmap.get(canonical, [])) + [canonical]
    for name in names:
        if name in result and result[name] not in (None, "", [], {}):
            vals.append(result[name])
    return vals


def first_value(result, canonical, default=None):
    vals = values_for(result, canonical)
    return vals[0] if vals else default


def as_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict):
        return "；".join("%s=%s" % (k, as_text(v)) for k, v in value.items())
    if isinstance(value, list):
        return "\n".join(as_text(v) for v in value)
    return str(value)


PROSE_SKIP_KEYS = {"source", "sources", "material", "locator", "quote",
                   "path", "block_id", "page", "fact_ids", "sha256",
                   "material_json", "parse_json"}


def _prose_strings(obj):
    """只取正文/说明性字符串，跳过来源定位字段（避免把 line 15-15 当数字）。"""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).startswith("_") or str(k) in PROSE_SKIP_KEYS:
                continue
            yield from _prose_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _prose_strings(v)


def _writing_corpus(result):
    fields = ("methods_section", "experimental_setup", "steps", "controls",
              "reproducibility", "limitations")
    chunks = []
    for f in fields:
        chunks.extend(_prose_strings(first_value(result, f)))
    return "\n".join(chunks)


def conflict_covered_prose(result, conflict):
    """冲突是否在语义正文中被显式处理：所有不同取值都必须出现。

    取值匹配同时接受原文写法与归一数值（0.0001 == 1e-4）。
    只看 methods_section / experimental_setup / steps / controls /
    reproducibility / limitations，不把 confirm_items 当挡箭牌。
    只写“有一个冲突/待确认”但没写出双方取值，不算覆盖。
    """
    text = _writing_corpus(result)
    low = text.lower()
    text_nums = set()
    for m in NUM_BROAD_RE.finditer(text):
        c = canonical_number(m.group(1), m.group(2))
        if c is not None:
            text_nums.add(c)
    values = []
    for v in conflict.get("values", []) or []:
        val = str(v.get("value") or "").strip()
        if not val:
            continue
        num = v.get("value_num")
        if val.lower() in low:
            continue
        if num is not None and str(num) in text_nums:
            continue
        values.append(val)
    return not values


def _all_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if not str(k).startswith("_"):
                yield from _all_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _all_strings(v)


def _material_texts(work_dir):
    work = Path(work_dir)
    texts = []
    for p in sorted((work / "materials").glob("*.material.json")):
        m = load_json(p)
        name = m.get("source", {}).get("name", p.name)
        text = m.get("text") or ""
        texts.append((name, text))
    return texts


def known_numbers(work_dir):
    known = set()
    for _name, text in _material_texts(work_dir):
        for m in NUM_BROAD_RE.finditer(text):
            c = canonical_number(m.group(1), m.group(2))
            if c is not None:
                known.add(c)
    facts_path = Path(work_dir) / "facts.json"
    if facts_path.is_file():
        facts = load_json(facts_path)
        for f in facts.get("facts", []):
            if f.get("value_num"):
                known.add(str(f["value_num"]))
            src = f.get("source") or {}
            for m in NUM_BROAD_RE.finditer(src.get("quote") or ""):
                c = canonical_number(m.group(1), m.group(2))
                if c is not None:
                    known.add(c)
    return known


def extract_prose_numbers(text):
    out = []
    for m in NUM_RE.finditer(text or ""):
        token = m.group(0)
        before = text[max(0, m.start() - 32):m.start()]
        after = text[m.end():m.end() + 8]
        low_before = before.lower()
        # 引用编号 [12]
        if re.search(r"\[\s*$", before):
            continue
        # 章节 / 图表 / 公式 / § 引用（含 Eq. (3) 这类括号写法）
        if re.search(r"(section|sec\.?|§|fig\.?|figure|table|tab\.?|"
                     r"eq\.?|equation|algorithm|appendix|arxiv:|version)\s*"
                     r"[\(\[]?\s*$", low_before):
            continue
        # 版本号 v1.2（数字前是 v）与 top-10 指标名
        if re.search(r"(?:\bv|top[-\s]?)$", low_before):
            continue
        # 日期片段
        if re.search(r"\d{4}-\d{2}-$", before) or re.match(r"^-\d{2}", after):
            continue
        # 维度写法 10×10 / 10 x 10
        if re.match(r"^\s*[×xX]\s*\d", after):
            continue
        num = canonical_number(m.group(1), m.group(2))
        if num is None:
            continue
        out.append({"token": token, "value_num": num,
                    "context": norm_ws(text[max(0, m.start() - 45):m.end() + 45])})
    return out


# ---------------------------------------------------------------- params

def strong_numbers(result, work_dir):
    """正文数字的强来源：facts.value_num + 参数值 + 模型选定 evidence 的 quote。

    比 known_numbers 更严格：只统计事实账本与模型实际引用的证据。
    """
    strong = set()
    facts_path = Path(work_dir) / "facts.json"
    facts = load_json(facts_path) if facts_path.is_file() else {}
    for f in facts.get("facts", []) or []:
        if f.get("value_num"):
            strong.add(str(f["value_num"]))
    for row in facts.get("parameters", []) or []:
        if isinstance(row, dict) and row.get("value_num"):
            strong.add(str(row["value_num"]))
    for ev in result.get("evidence", []) or []:
        if not isinstance(ev, dict):
            continue
        for m in NUM_BROAD_RE.finditer(ev.get("quote") or ""):
            c = canonical_number(m.group(1), m.group(2))
            if c is not None:
                strong.add(c)
    return strong


def params_report(result, work_dir):
    known = known_numbers(work_dir)
    strong = strong_numbers(result, work_dir)
    corpus = _writing_corpus(result)
    unknown, weak = [], []
    for item in extract_prose_numbers(corpus):
        # 独立年份不作为参数
        try:
            v = float(item["value_num"])
        except ValueError:
            v = None
        is_year = (v is not None and 1900 <= v <= 2100
                   and re.fullmatch(r"\d{4}", item["token"]))
        if item["value_num"] not in known:
            if not is_year:
                unknown.append(item)
            continue
        if is_year or item["value_num"] in strong:
            continue
        weak.append(item)

    table_issues, table_rows = [], first_value(result, "parameters", []) or []
    for row in table_rows:
        if not isinstance(row, dict):
            continue
        if row.get("value_num") and str(row["value_num"]) not in known:
            table_issues.append({"parameter": row.get("name"),
                                 "value": row.get("value"),
                                 "reason": "参数值未在材料中找到"})
        sources = row.get("sources")
        if sources is None and row.get("source"):
            sources = [row["source"]]
        if not sources:
            table_issues.append({"parameter": row.get("name"),
                                 "reason": "缺少来源"})
    # 冲突覆盖：只看语义正文，不把 confirm_items 当挡箭牌
    facts_path = Path(work_dir) / "facts.json"
    uncovered, prose_uncovered = [], []
    if facts_path.is_file():
        facts = load_json(facts_path)
        for c in facts.get("conflicts", []):
            if not conflict_covered_prose(result, c):
                item = {"conflict": c.get("id"),
                        "parameter": c.get("name"),
                        "values": [v.get("value") for v in c.get("values", [])]}
                uncovered.append(item)
                prose_uncovered.append(dict(item))
    report = {
        "ok": not unknown and not table_issues and not uncovered,
        "unknown_numbers": unknown,
        "unknown_count": len(unknown),
        "weak_provenance": weak[:20],
        "weak_provenance_count": len(weak),
        "parameter_rows": len(table_rows),
        "table_issues": table_issues,
        "conflicts_uncovered": uncovered,
        "conflicts_not_in_prose": prose_uncovered,
        "known_numbers": len(known),
        "strong_numbers": len(strong),
    }
    return report


# ---------------------------------------------------------------- coverage

def _steps_count(result):
    steps = first_value(result, "steps")
    if isinstance(steps, list):
        return len([s for s in steps if s])
    text = as_text(steps)
    return len(re.findall(r"(?m)^\s*(?:\d+[.)、]|[-*])\s+\S+", text))


def _setup_score(result):
    setup = first_value(result, "experimental_setup")
    methods = as_text(first_value(result, "methods_section"))
    text = (as_text(setup) + "\n" + methods).lower()
    groups = {
        "hardware": r"(gpu|cpu|tpu|nvidia|p100|v100|a100|machine|硬件|显卡|机器)",
        "software": r"(pytorch|tensorflow|python|cuda|version|jax|软件|版本)",
        "seed": r"(seed|random seed|deterministic|种子|随机)",
        "repeats": r"(repeat|repetition|runs?|trials?|times|重复|多次|次数)",
        "environment": r"(environment|docker|conda|virtualenv|os |环境)",
        "split": r"(train|validation|valid|dev|test|训练|验证|测试)",
    }
    hit = [k for k, pat in groups.items() if re.search(pat, text)]
    return len(hit) / 6.0, hit


def _dataset_score(result):
    rows = first_value(result, "datasets", []) or []
    scores = []
    for d in rows:
        if not isinstance(d, dict):
            continue
        fields = ["name", "version", "scale", "preprocessing", "splits"]
        present = sum(1 for f in fields if d.get(f))
        scores.append(present / float(len(fields)))
    if not scores:
        return 0.0, 0, []
    return sum(scores) / len(scores), len(rows), scores


def _controls_score(result):
    controls = first_value(result, "controls")
    text = as_text(controls).lower()
    if not text.strip():
        return 0.0, {}
    groups = {
        "baseline": r"(baseline|baselines|control|vanilla|基线|对照)",
        "version": r"(version|v\d|release|版本|年份|20\d{2})",
        "same_budget": r"(same (?:budget|compute|condition|setting)|equal budget|同预算|同等条件|相同的)",
        "metric": r"(bleu|rouge|f1|accuracy|auc|rmse|metric|指标)",
        "statistics": r"(mean|variance|std|deviation|confidence|significance|"
                      r"统计|均值|方差|置信|显著|重复)",
    }
    hit = [k for k, pat in groups.items() if re.search(pat, text)]
    return len(hit) / float(len(groups)), hit


REPRO_ITEMS = {
    "code_version": r"(git|commit|code version|repository|release|代码版本|提交)",
    "environment": r"(pytorch|tensorflow|python|cuda|cudnn|jax|environment|"
                   r"环境|版本)",
    "command": r"(python3?\s|bash\s|torchrun|conda\s|pip\s|command|命令)",
    "data_access": r"(download|available|license|http|url|获取|下载|许可)",
    "seed": r"(seed|random|deterministic|种子|随机)",
    "repeats": r"(repeat|repetition|runs?|trials?|times|重复|次数)",
    "hardware": r"(gpu|cpu|tpu|nvidia|p100|v100|a100|machine|硬件|显卡)",
}


def _repro_detail(result):
    repro = first_value(result, "reproducibility")
    text = as_text(repro).lower()
    methods = as_text(first_value(result, "methods_section")).lower()
    combined = text + "\n" + methods
    items = {}
    for key, pat in REPRO_ITEMS.items():
        items[key] = bool(re.search(pat, combined))
    if isinstance(repro, dict):
        for key in ("code_version", "environment", "hardware", "seed",
                    "command", "data_access", "repeats"):
            val = as_text(repro.get(key)).lower()
            if val:
                items[key] = True
    return items


def _limitation_items(result):
    raw = first_value(result, "limitations")
    if isinstance(raw, list):
        items = [as_text(x) for x in raw if as_text(x).strip()]
    else:
        text = as_text(raw)
        items = [x.strip() for x in re.split(r"(?<=[。.!?])\s+|\n+", text) if x.strip()]
    out = []
    for item in items:
        specific = (len(item) >= 30 and bool(CONDITION_RE.search(item)) and
                    bool(SPECIFIC_RE.search(item)) and
                    not (GENERIC_LIMIT_RE.search(item) and len(item) < 80))
        generic = bool(GENERIC_LIMIT_RE.search(item)) and len(item) < 80
        out.append({"text": item[:300], "specific": specific, "generic": generic})
    return out


def coverage_report(result):
    elements = {}
    notes = []

    n_steps = _steps_count(result)
    elements["steps"] = {"present": n_steps > 0, "count": n_steps,
                         "score": min(1.0, n_steps / 4.0)}
    if n_steps < 3:
        notes.append("步骤少于 3 条：请写清每步输入→操作→输出/判断条件。")

    setup_score, setup_hits = _setup_score(result)
    elements["setup"] = {"present": setup_score > 0, "hit": setup_hits,
                         "score": setup_score}
    if setup_score < 0.6:
        notes.append("实验设置缺少：%s。" % (
            "、".join(sorted(set(["hardware", "software", "seed", "repeats",
                                 "environment", "split"]) - set(setup_hits)))))

    rows = first_value(result, "parameters", []) or []
    rows = [r for r in rows if isinstance(r, dict)]
    sourced = [r for r in rows if r.get("sources") or r.get("source")]
    source_ratio = (len(sourced) / float(len(rows))) if rows else 0.0
    elements["parameters"] = {
        "present": bool(rows), "count": len(rows),
        "source_ratio": round(source_ratio, 3),
        "score": 0.5 * min(1.0, len(rows) / 5.0) + 0.5 * source_ratio,
    }
    if not rows:
        notes.append("参数表为空：请给出名称/取值/单位/作用对象/来源。")
    elif source_ratio < 1:
        notes.append("有参数行缺少来源。")

    ds_score, ds_count, ds_parts = _dataset_score(result)
    elements["datasets"] = {"present": ds_count > 0, "count": ds_count,
                            "completeness": [round(x, 2) for x in ds_parts],
                            "score": (0.2 * min(1.0, ds_count) +
                                      0.8 * ds_score) if ds_count else 0.0}
    if ds_count == 0:
        notes.append("数据集信息为空：请给出名称、版本、规模、预处理与划分。")
    elif ds_score < 0.8:
        notes.append("数据集字段不完整（版本/规模/预处理/划分）。")

    ctrl_score, ctrl_hits = _controls_score(result)
    elements["controls"] = {"present": ctrl_score > 0, "hit": ctrl_hits,
                            "score": ctrl_score}
    if ctrl_score == 0:
        notes.append("对照/基线为空：请写基线版本、同预算条件、指标与统计。")

    repro_items = _repro_detail(result)
    repro_score = sum(1 for v in repro_items.values() if v) / float(len(REPRO_ITEMS))
    elements["reproducibility"] = {
        "present": any(repro_items.values()), "hit": sorted(
            [k for k, v in repro_items.items() if v]),
        "missing": sorted([k for k, v in repro_items.items() if not v]),
        "score": repro_score,
    }
    if repro_score < 0.7:
        notes.append("复现清单缺少：%s。" % "、".join(
            elements["reproducibility"]["missing"]))

    limits = _limitation_items(result)
    limit_score = (sum(1 for x in limits if x["specific"]) / float(len(limits))
                   if limits else 0.0)
    elements["limitations"] = {"present": bool(limits), "count": len(limits),
                               "specific_count": sum(1 for x in limits if x["specific"]),
                               "score": limit_score,
                               "items": limits}
    if not limits:
        notes.append("限制条件为空：请给出具体失效场景与适用范围。")
    elif limit_score < 1:
        notes.append("有泛化套话或缺少具体条件：请改写为“在…条件下会失效”。")

    weights = {"steps": 15, "setup": 15, "parameters": 20, "datasets": 15,
               "controls": 10, "reproducibility": 15, "limitations": 10}
    score = round(sum(weights[k] * elements[k]["score"] for k in weights))
    present_all = all(elements[k]["present"] for k in
                      ("steps", "setup", "parameters", "datasets", "controls",
                       "reproducibility", "limitations"))
    return {
        "ok": present_all and score >= 75,
        "score": score,
        "elements": elements,
        "missing": [k for k in weights if not elements[k]["present"]],
        "notes": notes,
    }


# ---------------------------------------------------------------- evidence

def _material_index(work_dir):
    index = {}
    for p in sorted((Path(work_dir) / "materials").glob("*.material.json")):
        m = load_json(p)
        src = m.get("source", {})
        index[src.get("name")] = m
        if src.get("path"):
            index[Path(src["path"]).name] = m
    return index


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
    q = norm_ws(quote)
    if not q:
        return False
    if q in norm_ws(material.get("text")):
        return True
    for u in material.get("units", []):
        if q in norm_ws(u.get("text")):
            return True
    return False


def evidence_report(result, work_dir):
    index = _material_index(work_dir)
    verified, unverified = 0, []
    for i, ev in enumerate(result.get("evidence", []) or []):
        if not isinstance(ev, dict):
            unverified.append({"index": i, "reason": "evidence 不是对象"})
            continue
        mat = _find_material(index, ev.get("material") or ev.get("file") or
                             ev.get("source"))
        if not mat:
            unverified.append({"index": i, "field": ev.get("field"),
                               "reason": "材料未找到：%s" % ev.get("material")})
            continue
        if not _quote_in_material(ev.get("quote"), mat):
            unverified.append({"index": i, "field": ev.get("field"),
                               "reason": "quote 未在材料原文中找到",
                               "quote": norm_ws(ev.get("quote"))[:160]})
            continue
        verified += 1
    return {"ok": not unverified, "verified": verified,
            "unverified": unverified, "unverified_count": len(unverified)}


# ---------------------------------------------------------------- 其他报告

RESULT_METRIC = r"(BLEU|ROUGE(?:-L)?|F1(?:-score)?|accuracy|AUC|RMSE|MAE|mAP|perplexity)"
RESULT_AFTER_RE = re.compile(
    r"\b(?:\d+\.\d+|\d{2,})\s*%?\s*" + RESULT_METRIC + r"\b", re.I)
RESULT_BEFORE_RE = re.compile(
    RESULT_METRIC + r"[^.\n]{0,25}?\b(?:\d+\.\d+|\d{2,})\b", re.I)
RESULT_VERB_RE = re.compile(
    r"\b(?:achiev\w*|reach\w*|outperform\w*|surpass\w*|improv\w*)\b"
    r"[^.\n]{0,40}\b\d+\.\d+\b", re.I)


def results_report(result):
    """方法章不应写结果值：检测“指标 + 数值”或“提升/达到 + 小数”的句式。

    只做启发式提示；不判断该数值是否被材料定义为协议的一部分。
    """
    text = _writing_corpus(result)
    hits = []
    for pat, kind in ((RESULT_AFTER_RE, "metric_after_number"),
                      (RESULT_BEFORE_RE, "number_after_metric"),
                      (RESULT_VERB_RE, "improvement_verb")):
        for m in pat.finditer(text):
            nums = re.findall(r"\d+(?:\.\d+)?", m.group(0))
            # 纯年份/数据集版本（如 newstest2014）不是结果值
            if nums and all(
                    re.fullmatch(r"\d{4}", n) and 1900 <= float(n) <= 2100
                    for n in nums):
                continue
            # top-10 accuracy 之类的指标名不是结果值
            if re.search(r"top[-\s]?\d+\s*%?\s*$",
                         text[max(0, m.start() - 20):m.end()], re.I):
                continue
            # 指标阈值/协议选择（如 "accuracy of 0.87" 作为判定阈值）
            # 只对“指标在前”句式豁免，避免漏拦真正的结果值
            if kind == "number_after_metric":
                window = text[max(0, m.start() - 60):m.end() + 60]
                if re.search(r"threshold|cut-?off|selected|chosen|protocol|"
                             r"阈值|截断|选取|协议", window, re.I):
                    continue
            hits.append({
                "kind": kind,
                "text": norm_ws(text[max(0, m.start() - 60):m.end() + 60]),
            })
    return {"ok": not hits, "hits": hits[:20], "count": len(hits)}


def placeholders_report(result):
    hits = []
    skip = {"confirm_items", "uncertainty", "review_notes"}
    for key, val in result.items():
        if key.startswith("_") or key in skip:
            continue
        for s in _all_strings(val):
            if PLACEHOLDER_RE.search(s):
                hits.append({"field": key, "text": s[:160]})
    return {"ok": not hits, "hits": hits}


def repro_report(result):
    items = _repro_detail(result)
    missing = [k for k, v in items.items() if not v]
    repro = first_value(result, "reproducibility")
    explicit_missing = []
    if isinstance(repro, dict):
        for k, v in repro.items():
            if re.search(r"(not reported|unknown|未报告|不详)", as_text(v), re.I):
                explicit_missing.append(k)
    return {"ok": len(missing) <= 1, "items": items, "missing": missing,
            "explicitly_missing": explicit_missing}


def limits_report(result):
    items = _limitation_items(result)
    bad = [x for x in items if not x["specific"]]
    return {"ok": bool(items) and not bad, "count": len(items),
            "specific": sum(1 for x in items if x["specific"]),
            "issues": bad}


# ---------------------------------------------------------------- context

def _param_context_list(row):
    ctxs = row.get("contexts")
    if isinstance(ctxs, list):
        return [c for c in ctxs if c]
    if row.get("context"):
        return [row["context"]]
    return []


def _ctx_present(ctx, low):
    """上下文是否出现在正文；英文按词边界，避免 base 命中 database。"""
    s = str(ctx or "").strip().lower()
    if not s:
        return True
    if re.search(r"[a-z]", s):
        return re.search(r"(?<![a-z0-9])" + re.escape(s) + r"(?![a-z0-9])",
                         low) is not None
    return s in low


def _value_present(value, text):
    """取值是否出现在正文；支持 1e-4 与 0.0001 这类等价写法。"""
    s = str(value or "").strip().lower()
    if not s:
        return True
    if s in text.lower():
        return True
    target = canonical_number(s)
    if target is None:
        return False
    for m in NUM_RE.finditer(text):
        if canonical_number(m.group(1), m.group(2)) == target:
            return True
    return False


def context_report(result, work_dir):
    """多上下文参数的一致性提示（warning 级，不拦截）。

    「写满」不等于「写好」：同名参数出现多个上下文或多个取值时，正文必须
    把每个上下文/取值都写出来；缺哪个就提示哪个，但不判 fail，避免误杀
    合法的合并表述。
    """
    facts_path = Path(work_dir) / "facts.json"
    if not facts_path.is_file():
        return {"ok": True, "warning_count": 0, "issues": [],
                "note": "facts.json 不存在，跳过上下文检查"}
    facts = load_json(facts_path)
    corpus = _writing_corpus(result)
    low = corpus.lower()
    grouped = {}
    for row in facts.get("parameters", []) or []:
        if not isinstance(row, dict):
            continue
        name = (row.get("name") or "").strip()
        if not name:
            continue
        item = grouped.setdefault(name.lower(), {
            "name": name, "values": [], "contexts": []})
        v = row.get("value")
        if v not in item["values"]:
            item["values"].append(v)
        for c in _param_context_list(row):
            if c not in item["contexts"]:
                item["contexts"].append(c)
    issues = []
    for item in grouped.values():
        multi = len(item["contexts"]) > 1 or len(item["values"]) > 1
        if not multi:
            continue
        missing_ctx = [c for c in item["contexts"]
                       if not _ctx_present(c, low)]
        missing_val = [v for v in item["values"]
                       if not _value_present(v, corpus)]
        if missing_ctx or missing_val:
            issues.append({
                "parameter": item["name"],
                "contexts": item["contexts"],
                "values": item["values"],
                "missing_contexts": missing_ctx,
                "missing_values": missing_val,
                "hint": "多上下文参数需在正文按上下文分别写出；"
                        "完全未报告时写 not reported 并进入 confirm_items",
            })
    return {"ok": True, "warning_count": len(issues), "issues": issues[:30]}


# ---------------------------------------------------------------- CLI

def load_answers(path):
    return load_json(path)


def main():
    ap = argparse.ArgumentParser(description="方法与实验章节确定性复核")
    ap.add_argument("cmd", choices=["params", "coverage", "repro", "limits",
                                    "evidence", "placeholders", "results",
                                    "context", "all"])
    ap.add_argument("--answers", required=True, help="answers.json 或 result.json")
    ap.add_argument("--work", help="包含 materials/ 与 facts.json 的工作目录")
    args = ap.parse_args()
    result = load_answers(args.answers)

    if args.cmd == "coverage":
        rep = coverage_report(result)
    elif args.cmd == "repro":
        rep = repro_report(result)
    elif args.cmd == "limits":
        rep = limits_report(result)
    elif args.cmd == "placeholders":
        rep = placeholders_report(result)
    elif args.cmd == "results":
        rep = results_report(result)
    elif args.cmd == "evidence":
        if not args.work:
            ap.error("evidence 需要 --work")
        rep = evidence_report(result, args.work)
    elif args.cmd == "params":
        if not args.work:
            ap.error("params 需要 --work")
        rep = params_report(result, args.work)
    elif args.cmd == "context":
        if not args.work:
            ap.error("context 需要 --work")
        rep = context_report(result, args.work)
    else:
        if not args.work:
            ap.error("all 需要 --work")
        ctx = context_report(result, args.work)
        rep = {
            "params": params_report(result, args.work),
            "coverage": coverage_report(result),
            "repro": repro_report(result),
            "limits": limits_report(result),
            "evidence": evidence_report(result, args.work),
            "placeholders": placeholders_report(result),
            "results": results_report(result),
            "context": ctx,
        }
        rep["ok"] = all([rep["params"]["ok"], rep["coverage"]["ok"],
                         rep["repro"]["ok"], rep["limits"]["ok"],
                         rep["evidence"]["ok"], rep["placeholders"]["ok"],
                         rep["results"]["ok"]])
        rep["score"] = rep["coverage"]["score"]
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
