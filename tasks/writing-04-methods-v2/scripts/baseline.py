#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
确定性 baseline 写作器（v2 核心）。

从 facts.json 的参数、数据集、对照、协议细节、环境、命令与缺口，生成可编辑的
Methods & Experimental Setup 完整 baseline：

- methods_section：数据 → 模型 → 训练 → 评测 → 对照 → 冲突 → 复现状态 → 来源说明；
- experimental_setup：训练/验证/测试/硬件/软件/环境/种子/重复；
- steps：有序步骤（输入 → 操作 → 输出/判断条件），每条带来源；
- controls：基线对象、版本、同预算、指标、统计；
- reproducibility：七项复现清单；
- limitations：由实际缺口/冲突生成的具体失效场景；
- datasets：缺失字段显式写 not reported。

硬规则：
- 正文中的每个数字都来自 facts 或材料原文，不补造数值；
- 材料未报告的内容写 not reported / 未报告，并进入 confirm_items；
- 冲突保留双方来源，正文显式写出，不静默取值；
- 生成的语言跟随 case.json 的 language 或材料主体语言（zh / en）。
"""

import re
from collections import OrderedDict

VERSION = "2.0.0"

# 参数名的展示标签（英文, 中文）
PARAM_LABELS = {
    "batch_size": ("batch size", "批次大小"),
    "learning_rate": ("learning rate", "学习率"),
    "weight_decay": ("weight decay", "权重衰减"),
    "epochs": ("epochs", "训练轮数"),
    "max_steps": ("training steps", "总训练步数"),
    "warmup_steps": ("warmup steps", "预热步数"),
    "seed": ("random seed", "随机种子"),
    "dropout": ("dropout rate", "dropout 比例"),
    "optimizer": ("optimizer", "优化器"),
    "beta1": ("beta1", "beta1"),
    "beta2": ("beta2", "beta2"),
    "epsilon": ("epsilon", "epsilon"),
    "label_smoothing": ("label smoothing", "标签平滑"),
    "beam_size": ("beam size", "beam size"),
    "num_layers": ("layer count", "层数"),
    "hidden_size": ("hidden size", "隐藏维度"),
    "num_heads": ("attention heads", "注意力头数"),
    "num_gpus": ("GPU count", "GPU 数量"),
    "gpu_type": ("GPU type", "GPU 型号"),
    "dataset": ("dataset", "数据集"),
    "train_size": ("training set size", "训练集规模"),
    "vocab_size": ("vocabulary size", "词表规模"),
    "batch_tokens": ("tokens per batch", "每批 token 数"),
    "metric": ("evaluation metric", "评价指标"),
    "framework": ("framework", "框架"),
    "python_version": ("Python version", "Python 版本"),
    "cuda_version": ("CUDA version", "CUDA 版本"),
    "code_version": ("code version", "代码版本"),
    "repeats": ("repeat count", "重复次数"),
    "mixed_precision": ("mixed precision", "混合精度"),
}

MODEL_PARAMS = ["num_layers", "hidden_size", "num_heads", "vocab_size", "dropout"]
TRAIN_PARAMS = ["optimizer", "learning_rate", "batch_size", "max_steps", "epochs",
                "warmup_steps", "beta1", "beta2", "epsilon", "label_smoothing",
                "weight_decay", "batch_tokens", "mixed_precision"]
EVAL_PARAMS = ["metric", "beam_size"]
RUNTIME_PARAMS = ["seed", "num_gpus", "gpu_type", "framework",
                  "framework_version", "python_version", "cuda_version",
                  "code_version", "repeats", "mixed_precision"]

SPLIT_WORDS = {
    "train": ("train", "training", "训练"),
    "validation": ("valid", "validation", "dev", "development", "验证"),
    "test": ("test", "testing", "测试"),
}

CJK_RE = re.compile(r"[一-鿿]")
LATIN_RE = re.compile(r"[A-Za-z]")


# ---------------------------------------------------------------- 语言与文本

def detect_language(case, materials, task_text=""):
    """优先 case.language；否则按材料主体判断；默认英文。"""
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
    # 题面若显式要求语言，优先于材料语言；只匹配明确指令，避免平台中文模板误判。
    if task_text:
        if re.search(r"(?:请|要求|需|必须)?\s*(?:用|以)\s*中文|"
                     r"中文(?:撰写|写作|输出|成稿)|简体中文", task_text):
            return "zh"
        if re.search(r"(?:write|output|respond|answer)\s+in\s+English|"
                     r"(?:用|以)\s*英文|英文(?:撰写|写作|输出|成稿)",
                     task_text, re.I):
            return "en"
    corpus = []
    for m in materials or []:
        corpus.append((m.get("text") or "")[:20000])
    text = "\n".join(corpus)
    cjk = len(CJK_RE.findall(text))
    latin = len(LATIN_RE.findall(text))
    if cjk + latin == 0:
        return "en"
    return "zh" if cjk / float(cjk + latin) >= 0.2 else "en"


def _tr(lang, en, zh):
    return zh if lang == "zh" else en


def _join(items, lang, comma=", ", last_en=" and ", last_zh=" 和 "):
    items = [x for x in items if x]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return items[0] + (last_zh if lang == "zh" else last_en) + items[1]
    return comma.join(items[:-1]) + (last_zh if lang == "zh" else last_en) + items[-1]


def _val(row):
    val = str(row.get("value", "")).strip()
    unit = row.get("unit")
    if unit and str(unit).lower() not in val.lower():
        sep = "" if str(unit) in ("%",) else " "
        val = "%s%s%s" % (val, sep, unit)
    return val


def _label(name, lang):
    pair = PARAM_LABELS.get(name)
    if pair:
        return pair[1] if lang == "zh" else pair[0]
    return name.replace("_", " ")


def _context_label(ctx, lang, dataset_names=None):
    if not ctx:
        return ""
    dataset_names = dataset_names or {}
    if ctx.startswith("dataset:"):
        slug = ctx.split(":", 1)[1]
        name = dataset_names.get(slug)
        if name:
            return name
        return slug.replace("_", " ")
    mapping = {
        "model:base": ("base model", "base 模型"),
        "model:big": ("big model", "big 模型"),
        "model:architecture": ("model architecture", "模型结构"),
        "stage:training": ("training", "训练"),
        "stage:runtime": ("runtime", "运行时"),
        "stage:evaluation": ("evaluation", "评测"),
        "stage:legacy_override": ("legacy override", "legacy 覆盖"),
        "stage:command": ("command", "命令"),
        "stage:code": ("code default", "代码默认值"),
    }
    if ctx in mapping:
        return mapping[ctx][1] if lang == "zh" else mapping[ctx][0]
    return ctx.replace(":", " ")


def _sentences_text(parts):
    """把段落列表拼成 Markdown；每段之间空行。"""
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


# ---------------------------------------------------------------- 查询封装

class FactsView(object):
    def __init__(self, facts, lang):
        self.f = facts or {}
        self.lang = lang
        self.params = [r for r in (facts or {}).get("parameters", [])
                       if isinstance(r, dict)]
        self.datasets = [d for d in (facts or {}).get("datasets", [])
                         if isinstance(d, dict)]
        self.conflicts = (facts or {}).get("conflicts", []) or []
        self.gaps = (facts or {}).get("gaps", []) or []
        self.controls = (facts or {}).get("controls", []) or []
        self.commands = (facts or {}).get("commands", []) or []
        self.details = (facts or {}).get("details", []) or []
        self.env = (facts or {}).get("environment", {}) or {}
        self.conflict_names = {c.get("name") for c in self.conflicts}
        self.dataset_names = {}
        for d in self.datasets:
            if d.get("slug") and d.get("name"):
                self.dataset_names[d["slug"]] = d["name"]

    def rows(self, name):
        return [r for r in self.params if r.get("name") == name]

    def clean_rows(self, name):
        """排除已标记冲突的参数行；冲突单独成段。"""
        if name in self.conflict_names:
            return []
        return self.rows(name)

    def rows_for(self, names):
        out = []
        for n in names:
            out.extend(self.clean_rows(n))
        return out

    def facts_of(self, ftype, name=None):
        out = []
        for f in self.f.get("facts", []) or []:
            if f.get("type") != ftype:
                continue
            if name is not None and f.get("name") != name:
                continue
            out.append(f)
        return out

    def detail_rows(self, name):
        return [d for d in self.details if d.get("name") == name]

    def gap_categories(self):
        return {g.get("category") for g in self.gaps}

    def usable_datasets(self):
        """去掉明显由孤立数值产生的 unknown 数据集。"""
        real = [d for d in self.datasets
                if d.get("slug") != "unknown" and d.get("name")]
        return real or self.datasets

    def configured_dataset_slugs(self):
        """从配置/参数中的 dataset 行推断本次运行的数据集上下文。"""
        slugs = []
        for r in self.params:
            if r.get("name") != "dataset":
                continue
            for ctx in (r.get("contexts") or [r.get("context") or ""]):
                if ctx.startswith("dataset:"):
                    slug = ctx.split(":", 1)[1]
                    if slug and slug not in slugs:
                        slugs.append(slug)
        return slugs

    def narrative_datasets(self):
        """方法正文聚焦配置声明的数据集；其余数据集只在数据表/一句话中列出。"""
        ds = self.usable_datasets()
        slugs = self.configured_dataset_slugs()
        if slugs:
            picked = [d for d in ds if d.get("slug") in slugs]
            if picked:
                return picked
        return ds

    def narrative_rows(self, names):
        """有配置数据集时，排除只作用于其它数据集/任务的参数行，避免条件串台。"""
        rows = self.rows_for(names)
        slugs = self.configured_dataset_slugs()
        if not slugs:
            return rows
        out = []
        for r in rows:
            ctxs = r.get("contexts") or [r.get("context") or ""]
            dscoped = [c.split(":", 1)[1] for c in ctxs
                       if c.startswith("dataset:")]
            if dscoped and not any(s in slugs for s in dscoped):
                continue
            out.append(r)
        return out

    def metric_values(self):
        """优先配置中的 evaluation metric；论文正文只取主指标，避免混入
        regularization 句子里顺带提到的 perplexity/accuracy。"""
        vals = []
        for r in self.clean_rows("metric"):
            val = str(r.get("value") or "").strip()
            if val and val.lower() not in [v.lower() for v in vals]:
                vals.append(val)
        if vals:
            return vals
        paper = []
        for f in self.f.get("facts", []) or []:
            if f.get("type") == "metric" and f.get("value"):
                val = str(f["value"]).strip()
                if val and val.lower() not in [v.lower() for v in paper]:
                    paper.append(val)
        if not paper:
            return []
        for canonical in ("BLEU", "ROUGE", "F1", "accuracy", "AUC",
                          "RMSE", "MAE", "mAP", "perplexity"):
            for val in paper:
                if val.lower() == canonical.lower():
                    return [val]
        return paper[:1]

    def hardware(self):
        hw = self.env.get("hardware")
        if hw:
            return str(hw)
        gpus = self.env.get("gpus")
        gtype = self.env.get("gpu_type")
        if gpus and gtype:
            return "%s x %s" % (gpus, gtype)
        if gtype:
            return str(gtype)
        return None

    def software(self):
        bits = []
        if self.env.get("framework"):
            bits.append(str(self.env["framework"]))
        if self.env.get("framework_version"):
            bits.append("version %s" % self.env["framework_version"])
        if self.env.get("python_version"):
            bits.append("Python %s" % self.env["python_version"])
        if self.env.get("cuda_version"):
            bits.append("CUDA %s" % self.env["cuda_version"])
        core = bool(bits)
        if self.env.get("mixed_precision") is not None:
            bits.append("mixed precision %s" % self.env["mixed_precision"])
        if not core:
            if bits:
                return ("; ".join(bits) +
                        "; framework, Python and CUDA versions not reported")
            return None
        return "; ".join(bits) if bits else None

    def data_access_text(self, limit=260):
        """从 repro_hint 的整段文字中截取许可/下载相关片段，避免把整篇笔记塞进清单。"""
        for f in self.facts_of("repro_hint", "data_access"):
            val = re.sub(r"\s+", " ", str(f.get("value") or "")).strip()
            if not val:
                continue
            m = re.search(r"[^.;]*(?:license|licence|download|available at|"
                          r"data is available|获取|下载|许可)[^.;]*[.;]?",
                          val, re.I)
            if m:
                return m.group(0).strip(" -;")
            return val[:limit]
        return None

    def seed(self):
        rows = self.rows("seed")
        if rows:
            vals = []
            for r in rows:
                val = _val(r)
                if val not in vals:
                    vals.append(val)
            return _join(vals, self.lang)
        return None

    def repeats(self):
        rows = self.rows("repeats")
        if rows:
            vals = []
            for r in rows:
                val = _val(r)
                if val not in vals:
                    vals.append(val)
            return _join(vals, self.lang)
        return None

    def source_list(self, rows):
        out = []
        for r in rows:
            for s in r.get("sources", []) or []:
                out.append(s)
        return out

    def command_rows(self):
        out, seen = [], set()
        for c in self.commands:
            text = str(c.get("text") or "").strip()
            if not text or text in seen:
                continue
            seen.add(text)
            out.append(c)
        return out

    def data_commands(self):
        out = []
        for c in self.command_rows():
            low = c["text"].lower()
            if any(w in low for w in ("prepare", "preprocess", "download",
                                      "tokeniz", "data")):
                out.append(c)
        return out

    def train_commands(self):
        out = []
        for c in self.command_rows():
            if c in self.data_commands():
                continue
            out.append(c)
        return out

    def detail_values(self, name):
        return [x["value"] for x in self.detail_items(name)]

    def detail_items(self, name):
        """返回 [{'value','context'}]；同值去重，保留第一个非空上下文。"""
        out, seen = [], {}
        for d in self.detail_rows(name):
            val = str(d.get("value") or "").strip()
            if not val:
                continue
            ctx = d.get("context") or ""
            if val not in seen:
                seen[val] = len(out)
                out.append({"value": val, "context": ctx})
            else:
                cur = out[seen[val]]["context"]
                if (not cur and ctx) or \
                        (ctx in ("model:base", "model:big") and
                         cur not in ("model:base", "model:big")):
                    out[seen[val]]["context"] = ctx
        return out

    def narrative_detail_items(self, name):
        items = self.detail_items(name)
        slugs = self.configured_dataset_slugs()
        if not slugs:
            return items
        out = []
        for it in items:
            ctx = it.get("context") or ""
            if ctx.startswith("dataset:") and \
                    ctx.split(":", 1)[1] not in slugs:
                continue
            out.append(it)
        return out

    def detail_sources(self, name):
        return [d.get("source") for d in self.detail_rows(name)
                if d.get("source")]


# ---------------------------------------------------------------- 参数渲染

def render_param_rows(rows, lang, dataset_names=None):
    """把同一参数的行渲染成子句；不同取值/上下文分别展示，来源一起返回。"""
    if not rows:
        return [], []
    by_val = OrderedDict()
    counts = {}
    for r in rows:
        name = r.get("name")
        # 数值按归一值分组，避免 0.1 与 0.10、6 与 6 layers 被拆成两组
        if r.get("value_num") is not None:
            vkey = str(r["value_num"])
        else:
            vkey = str(r.get("value") or "").strip().lower()
        key = (name, vkey)
        by_val.setdefault(key, []).append(r)
        counts[name] = counts.get(name, 0) + 1
    clauses, sources = [], []
    for (name, _vkey), group in by_val.items():
        first = group[0]
        val = _val(first)
        label = _label(name, lang)
        ctxs = []
        for r in group:
            for ctx in (r.get("contexts") or [r.get("context") or ""]):
                if ctx and ctx not in ctxs:
                    ctxs.append(ctx)
        ctx_txt = ""
        # 只有同一参数存在多个不同取值时才显示上下文，避免把通用上下文
        # （model:architecture、stage:training）写进每个子句。
        show_ctx = bool(ctxs) and counts.get(name, 0) > 1
        if show_ctx:
            ctx_txt = _join([_context_label(c, lang, dataset_names)
                             for c in ctxs], lang)
        if ctx_txt:
            clauses.append("%s = %s (%s)" % (label, val, ctx_txt))
        else:
            clauses.append("%s = %s" % (label, val))
        for r in group:
            sources.extend(r.get("sources", []) or [])
    return clauses, sources


def _param_sentence(prefix, rows, lang, dataset_names=None, suffix=""):
    clauses, sources = render_param_rows(rows, lang, dataset_names)
    if not clauses:
        return "", []
    text = prefix + " " + _join(clauses, lang) + suffix
    return text, sources


def _render_detail(items, lang, fmt, force_ctx=False):
    """渲染协议细节；多取值时附加来源上下文，避免 base/big 条件串台。"""
    if not items:
        return ""
    multi = len(items) > 1 or force_ctx
    out = []
    for it in items:
        ctx = ""
        if multi and it.get("context"):
            ctx = _context_label(it["context"], lang)
        out.append(fmt(it.get("value"), ctx))
    return _join(out, lang)


# ---------------------------------------------------------------- 各部分文本

def build_data_parts(q, lang):
    parts, sources = [], []
    datasets = q.narrative_datasets()
    if not datasets:
        parts.append(_tr(
            lang,
            "No dataset name, version, scale, preprocessing or split is identified "
            "in the materials; these items are marked not reported and listed for "
            "author confirmation.",
            "材料未报告数据集名称、版本、规模、预处理与划分；这些项目以“未报告”"
            "标注，并列入作者确认项。"))
        return parts, sources

    for d in datasets[:4]:
        name = d.get("name") or _tr(lang, "not reported", "未报告")
        detail = []
        if d.get("version"):
            detail.append(_tr(lang, "version %s" % d["version"],
                              "版本 %s" % d["version"]))
        if d.get("scale"):
            detail.append(_tr(lang, "scale %s" % d["scale"],
                              "规模 %s" % d["scale"]))
        if detail:
            parts.append(_tr(
                lang,
                "The materials describe the dataset %s (%s)." % (
                    name, _join(detail, lang)),
                "材料描述了数据集 %s（%s）。" % (name, _join(detail, lang))))
        else:
            parts.append(_tr(
                lang,
                "The materials describe the dataset %s." % name,
                "材料描述了数据集 %s。" % name))
        if d.get("preprocessing"):
            parts.append(_tr(
                lang,
                "Preprocessing is reported as %s." % d["preprocessing"],
                "预处理的材料取值为 %s。" % d["preprocessing"]))
        split_text = _split_sentence(d, lang)
        if split_text:
            parts.append(split_text)
        if d.get("usage"):
            parts.append(_tr(
                lang,
                "The reported usage of the data is %s." % d["usage"],
                "材料对数据用途的说明为 %s。" % d["usage"]))
        for s in d.get("sources", []) or []:
            sources.append(s)

    primary = {d.get("slug") for d in datasets}
    extra = [d for d in q.usable_datasets() if d.get("slug") not in primary]
    if extra:
        names = [d.get("name") for d in extra[:4] if d.get("name")]
        if names:
            parts.append(_tr(
                lang,
                "Additional datasets reported in the materials are %s; they appear "
                "in the dataset table but are not part of the configured run "
                "described here." % _join(names, lang),
                "材料还报告了数据集 %s；它们列在数据表中，但不属于此处描述的"
                "配置运行。" % _join(names, lang)))
            for d in extra[:4]:
                for s in d.get("sources", []) or []:
                    sources.append(s)
    parts.append(_tr(
        lang,
        "The dataset table repeats the same fields in structured form and marks "
        "any missing entry as not reported.",
        "数据表以结构化形式重复上述字段，并把缺失项标注为“未报告”。"))

    prep = q.data_commands()
    if prep:
        cmds = ["`%s`" % c["text"] for c in prep[:2]]
        parts.append(_tr(
            lang,
            "Data preparation uses the documented command %s." % _join(cmds, lang),
            "数据准备使用材料中记录的命令 %s。" % _join(cmds, lang)))
        for c in prep[:2]:
            sources.append(c.get("source"))
    return parts, sources


def _split_clause(d, lang):
    """返回 'train = ..., validation = ..., test = ...' 形式的分句。"""
    splits = d.get("splits") or {}
    if not splits:
        return ""
    roles = {}
    for key, val in splits.items():
        kl = str(key).lower()
        role = None
        for r, words in SPLIT_WORDS.items():
            if any(w in kl for w in words):
                role = r
                break
        if role and role not in roles:
            roles[role] = str(val)
    if not roles:
        return _join(["%s = %s" % (k, v) for k, v in splits.items()], lang)
    bits = []
    zh_role = {"train": "训练", "validation": "验证", "test": "测试"}
    for role in ("train", "validation", "test"):
        if role in roles:
            bits.append("%s = %s" % (
                zh_role[role] if lang == "zh" else role, roles[role]))
    return _join(bits, lang)


def _split_sentence(d, lang):
    text = _split_clause(d, lang)
    if not text:
        return ""
    return _tr(lang, "The reported data splits are %s." % text,
               "材料记录的数据划分为 %s。" % text)


def build_model_parts(q, lang):
    rows = q.narrative_rows(MODEL_PARAMS)
    if not rows:
        return [_tr(lang,
                    "No model architecture parameter (layer count, hidden size, "
                    "attention heads, vocabulary size or dropout) is identified in "
                    "the materials.",
                    "材料未报告模型结构参数（层数、隐藏维度、注意力头数、词表规模或 "
                    "dropout）。")], []
    text, sources = _param_sentence(
        _tr(lang, "The model configuration reports", "模型配置报告"),
        rows, lang, q.dataset_names,
        _tr(lang, ".", "。"))
    return [text], sources


def build_training_parts(q, lang):
    parts, sources = [], []
    rows = q.narrative_rows(TRAIN_PARAMS)
    if rows:
        text, src = _param_sentence(
            _tr(lang, "The training configuration reports", "训练配置报告"),
            rows, lang, q.dataset_names, _tr(lang, ".", "。"))
        parts.append(text)
        sources.extend(src)
    else:
        parts.append(_tr(
            lang,
            "No optimizer, learning rate, batch size, step budget, warmup or "
            "precision setting is identified in the materials.",
            "材料未报告优化器、学习率、批次大小、训练步数、预热或精度设置。"))

    hw = q.hardware()
    if hw:
        parts.append(_tr(lang, "Training runs on %s." % hw,
                         "训练硬件为 %s。" % hw))
        sources.extend(q.env.get("sources", []) or [])

    seed = q.seed()
    if seed:
        parts.append(_tr(lang, "The random seed is %s." % seed,
                         "随机种子为 %s。" % seed))
        sources.extend(q.source_list(q.rows("seed")))

    # 步时与训练时长（材料原文中出现的协议细节）
    step_items = q.narrative_detail_items("step_time")
    hour_items = q.narrative_detail_items("training_hours")
    day_items = q.narrative_detail_items("training_days")
    dur_multi = (len(hour_items) + len(day_items)) > 1
    if step_items:
        txt = _render_detail(
            step_items, lang,
            lambda v, c: ("%s seconds%s" % (v, " (%s)" % c if c else "")))
        parts.append(_tr(
            lang, "The reported per-step time is %s." % txt,
            "材料报告的每步训练时间为 %s。" % txt))
        sources.extend(q.detail_sources("step_time"))
    if hour_items:
        txt = _render_detail(
            hour_items, lang,
            lambda v, c: ("%s hours%s" % (v, " (%s)" % c if c else "")),
            force_ctx=dur_multi)
        parts.append(_tr(
            lang, "The reported training duration is %s." % txt,
            "材料报告的训练时长为 %s。" % txt))
        sources.extend(q.detail_sources("training_hours"))
    if day_items:
        txt = _render_detail(
            day_items, lang,
            lambda v, c: ("%s days%s" % (v, " (%s)" % c if c else "")),
            force_ctx=dur_multi)
        parts.append(_tr(
            lang, "The reported training duration is %s." % txt,
            "材料报告的训练时长为 %s。" % txt))
        sources.extend(q.detail_sources("training_days"))
    return parts, sources


def build_evaluation_parts(q, lang):
    parts, sources = [], []
    datasets = q.narrative_datasets()
    for d in datasets[:4]:
        splits = d.get("splits") or {}
        role_values = {}
        for key, val in splits.items():
            kl = str(key).lower()
            for role, words in SPLIT_WORDS.items():
                if any(w in kl for w in words):
                    role_values.setdefault(role, str(val))
                    break
        if "validation" in role_values:
            parts.append(_tr(
                lang,
                "Model selection uses the validation split %s." %
                role_values["validation"],
                "模型选择使用验证集 %s。" % role_values["validation"]))
        if "test" in role_values:
            parts.append(_tr(
                lang,
                "Final evaluation uses the test split %s." %
                role_values["test"],
                "最终评测使用测试集 %s。" % role_values["test"]))
        if role_values:
            sources.extend(d.get("sources", []) or [])

    metrics = q.metric_values()
    if metrics:
        parts.append(_tr(
            lang,
            "The reported evaluation metric is %s." % _join(metrics, lang),
            "材料报告的评价指标为 %s。" % _join(metrics, lang)))
        sources.extend(q.source_list(q.rows("metric")))
        for f in q.facts_of("metric"):
            sources.append(f.get("source"))

    beam_rows = [r for r in q.narrative_rows(["beam_size"])]
    if beam_rows:
        text, src = _param_sentence(
            _tr(lang, "Inference uses", "推理使用"), beam_rows, lang,
            q.dataset_names, _tr(lang, ".", "。"))
        parts.append(text)
        sources.extend(src)

    ckpt_items = q.narrative_detail_items("checkpoint_average")
    if ckpt_items:
        txt = _render_detail(
            ckpt_items, lang,
            lambda v, c: ("last %s checkpoints%s" % (v, " (%s)" % c if c else "")))
        parts.append(_tr(
            lang, "Checkpoint averaging uses %s." % txt,
            "checkpoint 平均使用 %s。" % txt))
        sources.extend(q.detail_sources("checkpoint_average"))
    lp_items = q.narrative_detail_items("length_penalty")
    if lp_items:
        txt = _render_detail(
            lp_items, lang,
            lambda v, c: ("%s%s" % (v, " (%s)" % c if c else "")))
        parts.append(_tr(
            lang, "Inference uses a length penalty of %s." % txt,
            "推理使用长度惩罚 %s。" % txt))
        sources.extend(q.detail_sources("length_penalty"))
    max_items = q.narrative_detail_items("max_output_extra")
    if max_items:
        txt = _render_detail(
            max_items, lang,
            lambda v, c: ("input length + %s%s" % (v, " (%s)" % c if c else "")))
        parts.append(_tr(
            lang, "The maximum output length is %s." % txt,
            "最大输出长度为 %s。" % txt))
        sources.extend(q.detail_sources("max_output_extra"))

    if not parts:
        parts.append(_tr(
            lang,
            "No evaluation split, metric or decoding setting is identified in the "
            "materials.",
            "材料未报告评测划分、指标或解码设置。"))
    parts.append(_tr(
        lang,
        "No performance values are reported in this section; only the evaluation "
        "protocol and decoding settings are described.",
        "本节不报告性能数值，只描述评测协议与解码设置。"))
    return parts, sources


def _baseline_target(quote, lang):
    """从对照句子里提取比较对象；含数字时退回通用表述，避免把结果值写进方法。"""
    q = re.sub(r"\s+", " ", quote or "").strip()
    m = re.search(r"(?:outperforms?|surpasses?|better than)\s+(?:the\s+)?"
                  r"(.{3,120}?)(?:\s+by\s+|[,.;]|$)", q, re.I)
    if m:
        target = m.group(1).strip()
        if target and not re.search(r"\d", target):
            return target
    low = q.lower()
    if "ablation" in low:
        return _tr(lang, "the ablation condition described in the source",
                   "材料中描述的消融条件")
    if "baseline" in low:
        return _tr(lang, "the baseline named in the source",
                   "材料中命名的基线")
    if re.search(r"\bw/o\b|without", low):
        return _tr(lang, "the without-component condition described in the source",
                   "材料中描述的去组件条件")
    return _tr(lang, "the comparison condition described in the source",
               "材料中描述的比较条件")


def build_controls_parts(q, lang):
    parts, sources = [], []
    controls = q.controls
    metrics = q.metric_values()
    metric_txt = _join(metrics, lang) if metrics else _tr(lang, "not reported",
                                                          "未报告")
    repeats = q.repeats()
    if repeats:
        stat_txt = _tr(lang, "repeats are reported as %s; no other statistical "
                        "treatment is stated" % repeats,
                       "材料报告的重复次数为 %s，未说明其他统计处理" % repeats)
    else:
        stat_txt = _tr(lang, "repeat count, variance and significance tests are "
                        "not reported", "重复次数、方差与显著性检验均未报告")
    if controls:
        seen_targets = set()
        for c in controls:
            target = _baseline_target(c.get("text"), lang)
            if target in seen_targets:
                continue
            seen_targets.add(target)
            if len(seen_targets) > 3:
                break
            version = (_tr(lang, "a baseline version or year is mentioned in the source",
                           "材料提及了基线版本或年份")
                       if c.get("has_version") else
                       _tr(lang, "the baseline version is not reported",
                           "基线版本未报告"))
            budget = (_tr(lang, "the comparison is stated to use the same budget or compute",
                          "材料说明对照使用相同预算或算力")
                      if c.get("same_budget") else
                      _tr(lang, "equal-budget conditions are not stated",
                          "材料未说明同预算条件"))
            parts.append(_tr(
                lang,
                "For comparison, the materials describe %s; %s, %s, the metric is %s, "
                "and %s." % (target, version, budget, metric_txt, stat_txt),
                "对照方面，材料描述了 %s；%s，%s，评价指标为 %s，且%s。" % (
                    target, version, budget, metric_txt, stat_txt)))
            if c.get("source"):
                sources.append(c["source"])
    else:
        parts.append(_tr(
            lang,
            "No baseline or control experiment is reported in the materials; the "
            "baseline object, version, equal-budget condition and statistical "
            "treatment are marked not reported and listed for author confirmation.",
            "材料未报告基线或对照实验；基线对象、版本、同预算条件与统计处理均以"
            "“未报告”标注，并列入作者确认项。"))
    parts.append(_tr(
        lang,
        "The comparison remains a point estimate unless independent repetitions "
        "and a statistical test are documented.",
        "除非记录了独立重复与统计检验，否则该比较只能视为点估计。"))
    return parts, sources


def build_conflict_parts(q, lang):
    parts, sources = [], []
    for c in q.conflicts:
        vals = []
        for v in c.get("values", []):
            srcs = v.get("sources", []) or []
            src_txt = ""
            if srcs:
                src = srcs[0]
                src_txt = "%s, %s" % (src.get("material", ""),
                                      src.get("locator", ""))
            ctxs = [_context_label(x, lang, q.dataset_names)
                    for x in v.get("contexts", []) if x]
            ctx_txt = (" (%s)" % _join(ctxs, lang)) if ctxs else ""
            if src_txt:
                vals.append("%s [%s]%s" % (v.get("value"), src_txt, ctx_txt))
            else:
                vals.append("%s%s" % (v.get("value"), ctx_txt))
            for s in srcs:
                sources.append(s)
        label = _label(c.get("name"), lang)
        parts.append(_tr(
            lang,
            "The materials disagree on the %s value: %s. Both readings are "
            "reported and no value is selected silently; this conflict is listed "
            "for author confirmation." % (label, _join(vals, lang)),
            "参数 %s 在材料间不一致：%s。两种取值均保留，不静默选择；该冲突已列入"
            "作者确认项。" % (c.get("name"), "；".join(vals))))
    return parts, sources


def build_repro_parts(q, lang):
    parts, sources = [], []
    cmds = q.command_rows()
    if cmds:
        cmd_txt = _join(["`%s`" % c["text"] for c in cmds[:3]], lang)
        parts.append(_tr(lang,
                        "The materials provide the runnable command(s) %s." % cmd_txt,
                        "材料给出了可运行命令 %s。" % cmd_txt))
        for c in cmds[:3]:
            sources.append(c.get("source"))
    else:
        parts.append(_tr(lang,
                        "No runnable command is reported in the materials.",
                        "材料未报告可运行命令。"))

    missing = []
    if not q.env.get("framework") and not q.env.get("framework_version") \
            and not q.env.get("python_version") and not q.env.get("cuda_version"):
        missing.append(_tr(lang, "software versions", "软件版本"))
    if not q.rows("code_version") and \
            not any(f.get("name") == "code_version"
                    for f in q.facts_of("parameter")):
        missing.append(_tr(lang, "the code version", "代码版本"))
    if not q.repeats():
        missing.append(_tr(lang, "the number of independent repetitions", "重复次数"))
    if not q.hardware():
        missing.append(_tr(lang, "the GPU model and count", "GPU 型号与数量"))
    if not q.facts_of("repro_hint", "data_access"):
        missing.append(_tr(lang, "data access and license information",
                           "数据获取方式与许可"))
    if missing:
        parts.append(_tr(
            lang,
            "The extracted fields do not report %s; these items are marked not "
            "reported in the reproducibility checklist and listed for author "
            "confirmation." %
            _join(missing, lang),
            "抽取字段中未报告%s；这些项目在复现清单中以“未报告”标注，并列入作者确认项。" %
            _join(missing, lang)))
    parts.append(_tr(
        lang,
        "Every parameter-table row records at least one material, locator and "
        "verbatim quote; values absent from the materials are labeled not reported.",
        "参数表每一行都记录了材料、定位与原文引文；材料中没有的取值均标注为"
        "“未报告”。"))
    parts.append(_tr(
        lang,
        "These items are kept separate from the protocol narrative so that authors "
        "can confirm or amend them without rewriting the method.",
        "这些项目与协议正文分开记录，作者可在不改写方法的情况下确认或修订。"))
    return parts, sources


def build_methods_section(q, lang):
    sections = []
    if lang == "zh":
        title = "# 方法与实验设置"
        heads = ["## 数据与预处理", "## 模型", "## 训练设置", "## 评测协议",
                 "## 基线与对照", "## 参数冲突", "## 复现状态",
                 "## 范围与来源说明"]
    else:
        title = "# Methods and Experimental Setup"
        heads = ["## Data and preprocessing", "## Model", "## Training setup",
                 "## Evaluation protocol", "## Baselines and controls",
                 "## Parameter conflicts", "## Reproducibility status",
                 "## Scope and provenance"]
    sections.append(title)

    evidence = []

    def add_section(idx, parts, sources):
        if not parts:
            return
        sections.append(heads[idx])
        sections.append(_sentences_text(parts))
        for s in sources:
            if s and s.get("quote"):
                evidence.append({"field": "methods_section", "src": s})

    parts, src = build_data_parts(q, lang)
    add_section(0, parts, src)
    parts, src = build_model_parts(q, lang)
    add_section(1, parts, src)
    parts, src = build_training_parts(q, lang)
    add_section(2, parts, src)
    parts, src = build_evaluation_parts(q, lang)
    add_section(3, parts, src)
    parts, src = build_controls_parts(q, lang)
    add_section(4, parts, src)
    parts, src = build_conflict_parts(q, lang)
    add_section(5, parts, src)
    parts, src = build_repro_parts(q, lang)
    add_section(6, parts, src)
    scope = [_tr(
        lang,
        "This section is restricted to facts stated in the provided materials; "
        "values absent from the materials are labeled not reported rather than "
        "inferred. The accompanying parameter table records the parameter name, "
        "value, unit, target, context and at least one material, locator and "
        "verbatim quote. The dataset table reports the requested fields "
        "explicitly, including not reported entries, and the reproducibility "
        "checklist separates documented items from open items. Where sources "
        "disagree, both readings are retained and listed for author confirmation; "
        "no single value is selected silently. The section follows data "
        "preparation, model configuration, training, evaluation, baselines and "
        "reproducibility so that each claim can be checked against the "
        "corresponding material.",
        "本节只使用材料中陈述的事实；材料没有的取值标注为“未报告”，不做推断。"
        "参数表记录参数名称、取值、单位、作用对象、上下文，以及至少一条材料、"
        "定位与原文引文。数据表显式报告所要求的字段（包括未报告项），复现清单"
        "区分已记录项与待确认项。材料之间存在分歧时保留双方并列入作者确认，"
        "不静默选择任一取值。全节按数据准备、模型配置、训练、评测、基线与复现"
        "的顺序组织，便于逐条回查对应材料。")]
    sections.append(heads[7])
    sections.append(_sentences_text(scope))
    return "\n\n".join(sections), evidence


# ---------------------------------------------------------------- 结构化字段

def build_experimental_setup(q, lang):
    train_rows = q.narrative_rows(TRAIN_PARAMS)
    clauses, _ = render_param_rows(train_rows, lang, q.dataset_names)
    training_bits = []
    if clauses:
        training_bits.append(_join(clauses, lang))
    hw = q.hardware()
    if hw:
        training_bits.append("%s %s" % (_tr(lang, "hardware", "硬件"), hw))
    seed = q.seed()
    if seed:
        training_bits.append("%s %s" % (_tr(lang, "seed", "随机种子"), seed))
    if not training_bits:
        training = _tr(lang, "not reported (no training hyperparameters, hardware "
                        "or seed in the materials)",
                       "未报告（材料中没有训练超参数、硬件或种子）")
    else:
        training = "; ".join(training_bits)

    validation = None
    test = None
    for d in q.narrative_datasets()[:4]:
        splits = d.get("splits") or {}
        for key, val in splits.items():
            kl = str(key).lower()
            if any(w in kl for w in SPLIT_WORDS["validation"]) and not validation:
                validation = str(val)
            if any(w in kl for w in SPLIT_WORDS["test"]) and not test:
                test = str(val)
    ckpt_items = q.narrative_detail_items("checkpoint_average")
    val_text = validation or _tr(lang, "not reported", "未报告")
    if ckpt_items:
        txt = _render_detail(
            ckpt_items, lang,
            lambda v, c: ("last %s checkpoints%s" % (v, " (%s)" % c if c else "")))
        val_text += _tr(lang, "; checkpoint averaging uses %s" % txt,
                        "；checkpoint 平均使用 %s" % txt)
    test_text = test or _tr(lang, "not reported", "未报告")
    metrics = q.metric_values()
    if metrics:
        test_text += _tr(lang, "; metric %s" % _join(metrics, lang),
                         "；指标 %s" % _join(metrics, lang))
    beam_rows = q.narrative_rows(["beam_size"])
    if beam_rows:
        b_clauses, _ = render_param_rows(beam_rows, lang, q.dataset_names)
        test_text += "; " + _join(b_clauses, lang)

    software = q.software() or _tr(
        lang, "not reported in the extracted fields (no framework, Python or CUDA version identified)",
        "抽取字段中未报告（未识别到框架、Python 或 CUDA 版本）")
    env_bits = []
    if hw:
        env_bits.append(_tr(lang, "hardware %s" % hw, "硬件 %s" % hw))
    if q.software():
        env_bits.append(_tr(lang, "software stack %s" % q.software(),
                            "软件栈 %s" % q.software()))
    env_bits.append(_tr(
        lang, "container, OS and package lock are not reported in the extracted fields",
        "容器、操作系统与依赖锁文件在抽取字段中未报告"))
    environment = "; ".join(env_bits)
    repeats = q.repeats() or _tr(
        lang, "not reported; no independent runs or variance are reported",
        "未报告；材料没有独立重复运行或方差信息")
    return {
        "training": training,
        "validation": val_text,
        "test": test_text,
        "hardware": hw or _tr(lang, "not reported", "未报告"),
        "software": software,
        "environment": environment,
        "seed": seed or _tr(lang, "not reported", "未报告"),
        "repeats": repeats,
    }


def _find_prep_output(q):
    for c in q.data_commands():
        m = re.search(r"(?:--out|--output|--output_dir)[ =]\s*([^\s`]+)", c["text"])
        if m:
            return m.group(1)
    return None


def build_steps(q, lang):
    steps = []

    def add(label, inp, op, out, cond, sources):
        item = {"id": "S%02d" % (len(steps) + 1), "step": label,
                "input": inp, "operation": op, "output": out,
                "condition": cond, "sources": [s for s in sources if s]}
        if not item["sources"]:
            item["sources"] = []
        steps.append(item)

    datasets = q.narrative_datasets()
    prep = q.data_commands()
    if datasets or prep:
        d = datasets[0] if datasets else {}
        name = d.get("name") or _tr(lang, "the dataset described in the materials",
                                    "材料中描述的数据集")
        prep_out = _find_prep_output(q)
        inp = _tr(lang, "raw data for %s" % name,
                  "%s 的原始数据" % name)
        op = (d.get("preprocessing") or
              _tr(lang, "prepare the dataset as described in the materials",
                  "按材料说明准备数据集"))
        out = (prep_out or _tr(lang, "prepared training/validation/test splits",
                               "准备好的训练/验证/测试划分"))
        cond = _split_clause(d, lang) or _tr(
            lang, "split definitions are not reported; see confirmation items",
            "划分定义未报告；见确认项")
        src = list(d.get("sources", []) or [])
        for c in prep[:2]:
            src.append(c.get("source"))
        add(_tr(lang, "Prepare the training data", "准备训练数据"),
            inp, op, out, cond, src)

    model_rows = q.narrative_rows(MODEL_PARAMS)
    if model_rows:
        clauses, src = render_param_rows(model_rows, lang, q.dataset_names)
        ctxs = []
        for r in model_rows:
            for c in (r.get("contexts") or [r.get("context") or ""]):
                if c and c not in ctxs:
                    ctxs.append(c)
        preferred = [c for c in ctxs if c in ("model:base", "model:big")]
        if not preferred:
            preferred = [c for c in ctxs if c.startswith("dataset:")]
        cond = _join([_context_label(c, lang, q.dataset_names)
                      for c in preferred], lang) or _tr(
            lang, "configuration as reported", "按材料记录的配置")
        add(_tr(lang, "Configure the model", "配置模型"),
            _tr(lang, "the reported configuration or source description",
                "材料中的配置或源码说明"),
            _tr(lang, "set ", "设置 ") + _join(clauses, lang),
            _tr(lang, "a configured model", "完成配置的模型"),
            cond, src)

    train_rows = q.narrative_rows(TRAIN_PARAMS)
    if train_rows or q.hardware() or q.seed():
        clauses, src = render_param_rows(train_rows, lang, q.dataset_names)
        op_bits = []
        if clauses:
            op_bits.append(_tr(lang, "train with ", "使用以下设置训练：") +
                           _join(clauses, lang))
        else:
            op_bits.append(_tr(lang, "train the configured model as described",
                               "按材料说明训练配置好的模型"))
        cond_bits = []
        if q.hardware():
            cond_bits.append("%s %s" % (_tr(lang, "hardware", "硬件"), q.hardware()))
        if q.seed():
            cond_bits.append("%s %s" % (_tr(lang, "seed", "随机种子"), q.seed()))
        if not cond_bits:
            cond_bits.append(_tr(lang, "hardware and seed are not reported",
                                 "硬件与随机种子未报告"))
        out = _tr(lang, "trained model checkpoints", "训练好的模型 checkpoint")
        src = list(src) + list(q.env.get("sources", []) or []) \
            + q.source_list(q.rows("seed"))
        add(_tr(lang, "Train the model", "训练模型"),
            _tr(lang, "prepared data and the configured model",
                "准备好的数据与配置好的模型"),
            _join(op_bits, lang), out, _join(cond_bits, lang), src)

    eval_rows = q.narrative_rows(["metric"]) + q.narrative_rows(["beam_size"])
    has_eval = bool(eval_rows) or bool(q.metric_values()) or \
        bool(q.detail_values("checkpoint_average")) or \
        any((d.get("splits") or {}) for d in datasets)
    if has_eval:
        split_bits = []
        for d in datasets[:2]:
            for key, val in (d.get("splits") or {}).items():
                kl = str(key).lower()
                if any(w in kl for w in SPLIT_WORDS["test"]):
                    split_bits.append(str(val))
        test = _join(split_bits, lang) or _tr(lang, "the reported test split",
                                              "材料记录的测试集")
        metrics = q.metric_values()
        op = _tr(lang, "run inference and compute ",
                 "运行推理并计算 ") + (_join(metrics, lang) if metrics else
                                       _tr(lang, "the reported metric", "材料记录的指标"))
        beam_rows = q.narrative_rows(["beam_size"])
        if beam_rows:
            b_clauses, _ = render_param_rows(beam_rows, lang, q.dataset_names)
            op += "; " + _join(b_clauses, lang)
        cond_bits = []
        ckpt_items = q.narrative_detail_items("checkpoint_average")
        if ckpt_items:
            txt = _render_detail(
                ckpt_items, lang,
                lambda v, c: ("last %s checkpoints%s" %
                              (v, " (%s)" % c if c else "")))
            cond_bits.append(_tr(lang, "checkpoint averaging over %s" % txt,
                                 "对 %s 取平均" % txt))
        lp_items = q.narrative_detail_items("length_penalty")
        if lp_items:
            txt = _render_detail(
                lp_items, lang,
                lambda v, c: ("%s%s" % (v, " (%s)" % c if c else "")))
            cond_bits.append(_tr(lang, "length penalty %s" % txt,
                                 "长度惩罚 %s" % txt))
        cond = _join(cond_bits, lang) or _tr(
            lang, "decoding settings as reported", "按材料记录的解码设置")
        src = q.source_list(eval_rows)
        for f in q.facts_of("metric"):
            src.append(f.get("source"))
        for name in ("checkpoint_average", "length_penalty", "max_output_extra"):
            src.extend(q.detail_sources(name))
        add(_tr(lang, "Evaluate the trained model", "评测训练好的模型"),
            _tr(lang, "trained checkpoints and %s" % test,
                "训练好的 checkpoint 与 %s" % test),
            op, _tr(lang, "evaluation scores", "评测分数"), cond, src)

    if q.controls:
        src = [c.get("source") for c in q.controls[:3] if c.get("source")]
        add(_tr(lang, "Compare with the reported baseline", "与材料中的基线比较"),
            _tr(lang, "evaluation scores and the reported baseline results",
                "评测分数与材料中的基线结果"),
            _tr(lang, "compare under the conditions stated in the materials",
                "在材料说明的条件下进行比较"),
            _tr(lang, "a comparison consistent with the reported protocol",
                "与材料协议一致的比较"),
            _tr(lang, "baseline version and equal-budget status must be confirmed",
                "基线版本与同预算状态需作者确认"), src)
    return steps


def build_controls(q, lang):
    metrics = q.metric_values()
    metric_txt = _join(metrics, lang) if metrics else _tr(lang, "not reported",
                                                          "未报告")
    repeats = q.repeats()
    stat_txt = (_tr(lang, "repeats are reported as %s; no other statistical "
                    "treatment is stated" % repeats,
                   "材料报告的重复次数为 %s，未说明其他统计处理" % repeats)
                if repeats else
                _tr(lang, "not reported; no repeats, variance, confidence "
                    "interval or significance test are reported",
                    "未报告；材料没有重复次数、方差、置信区间或显著性检验"))
    if not q.controls:
        return [{
            "id": "K01",
            "baseline": _tr(lang, "not reported; no baseline or control "
                            "experiment is described in the materials",
                            "未报告；材料未描述基线或对照实验"),
            "version": _tr(lang, "not reported", "未报告"),
            "same_budget": _tr(lang, "not verified; the materials do not state "
                               "equal budget or compute",
                               "未核实；材料未说明相同预算或算力"),
            "metric": metric_txt,
            "statistics": stat_txt,
            "status": "not_reported",
        }]
    out, seen = [], set()
    for c in q.controls:
        target = _baseline_target(c.get("text"), lang)
        if target in seen:
            continue
        seen.add(target)
        out.append({
            "id": "K%02d" % (len(out) + 1),
            "baseline": target,
            "version": (_tr(lang, "a baseline version or year is mentioned in the source",
                            "材料提及了基线版本或年份")
                        if c.get("has_version") else
                        _tr(lang, "not reported in the provided materials",
                            "提供的材料中未报告")),
            "same_budget": (_tr(lang, "stated to use the same budget or compute",
                               "材料说明使用相同预算或算力")
                            if c.get("same_budget") else
                            _tr(lang, "not verified; the materials do not state "
                                "equal budget or compute",
                                "未核实；材料未说明相同预算或算力")),
            "metric": metric_txt,
            "statistics": stat_txt,
            "status": "reported",
            "source": c.get("source"),
        })
    return out


def build_reproducibility(q, lang):
    cmds = [c["text"] for c in q.command_rows()[:3]]
    data_access = q.data_access_text()
    code_rows = q.rows("code_version")
    return {
        "code_version": (_val(code_rows[0]) if code_rows else
                         _tr(lang, "not reported (no git commit or release "
                             "identifier in the materials)",
                             "未报告（材料中没有 git commit 或发布标识）")),
        "environment": (q.software() or
                        _tr(lang, "not reported (no framework, Python or CUDA "
                            "version in the materials)",
                            "抽取字段中未报告（未识别到框架、Python 或 CUDA 版本）")),
        "command": ("; ".join(cmds) if cmds else
                    _tr(lang, "not reported (no runnable command in the materials)",
                        "未报告（材料中没有可运行命令）")),
        "data_access": (data_access if data_access else
                        _tr(lang, "not reported (no download URL, license or "
                            "data-access statement in the materials)",
                            "未报告（材料中没有下载地址、许可或数据获取说明）")),
        "seed": q.seed() or _tr(lang, "not reported (no random seed in the materials)",
                                "未报告（材料中没有随机种子）"),
        "repeats": (q.repeats() or
                    _tr(lang, "not reported; confirm the number of independent "
                        "runs and whether variance is reported",
                        "未报告；需确认独立重复次数以及是否报告方差")),
        "hardware": (q.hardware() or
                     _tr(lang, "not reported (no GPU model or count in the materials)",
                         "未报告（材料中没有 GPU 型号或数量）")),
    }


def build_limitations(q, lang):
    caps = q.gap_categories()
    limits = []

    for c in q.conflicts:
        vals = [str(v.get("value")) for v in c.get("values", [])]
        if len(vals) >= 2:
            en_name = _label(c.get("name"), "en")
            zh_name = c.get("name")
            limits.append(_tr(
                lang,
                "The materials disagree on %s (%s); until the author confirms "
                "the value used in the reported run, reproducing either model setting "
                "cannot be assumed to match the reported configuration." % (
                    en_name, " vs ".join(vals[:3])),
                "参数 %s 存在 %s 两种来源；在作者确认实际运行值之前，该模型按任一取值"
                "复现都不能保证与报告配置一致。" % (
                    zh_name, " 与 ".join(vals[:3]))))
        break

    if "seed" in caps:
        limits.append(_tr(
            lang,
            "When the random seed is not reported, reruns can differ in "
            "initialization and data order; the documented configuration alone "
            "cannot guarantee bitwise or statistical reproducibility.",
            "当材料未报告随机种子时，重新运行会在初始化和数据顺序上产生差异；"
            "仅凭当前配置无法保证逐位复现或统计可复现。"))
    if "repeats" in caps:
        limits.append(_tr(
            lang,
            "When the number of independent repetitions is not reported, no "
            "variance or confidence interval can be computed; the model comparison "
            "remains a single-run point estimate.",
            "当独立重复次数未报告时，无法计算方差或置信区间；模型的比较只能"
            "视为单次运行的点估计。"))
    if "software_version" in caps:
        limits.append(_tr(
            lang,
            "If the framework, Python and CUDA versions are not reported, the same "
            "model configuration may resolve to different kernels and numerics on "
            "another hardware environment; exact reproduction requires the missing "
            "version pins.",
            "当框架、Python 与 CUDA 版本未报告时，同一模型配置在不同环境中可能触发"
            "不同内核与数值结果；精确复现需要补齐版本。"))
    if "code_version" in caps:
        limits.append(_tr(
            lang,
            "When no code commit or release identifier is reported, the described "
            "model pipeline can drift from the version that produced the results; exact "
            "reproduction requires pinning the code version.",
            "当代码提交或发布标识未报告时，所述模型流程可能与产生结果的版本发生"
            "漂移；精确复现需要固定代码版本。"))
    if "hardware" in caps:
        limits.append(_tr(
            lang,
            "When the GPU model and count are not reported, the stated step budget "
            "cannot be converted into wall-clock time or matched on different "
            "hardware; timing claims do not transfer.",
            "当 GPU 型号与数量未报告时，所述步数预算无法换算为实际耗时，也无法在"
            "不同硬件上对齐；时间相关的结论不能外推。"))
    if "dataset_version" in caps or "dataset_splits" in caps:
        limits.append(_tr(
            lang,
            "If the dataset version or split definition is incomplete, third "
            "parties cannot rebuild the same train/validation/test subsets; "
            "transferring the protocol to another dataset requires re-checking "
            "preprocessing and splits.",
            "当数据集版本或划分定义不完整时，第三方无法重建相同的训练/验证/测试"
            "子集；迁移到其他数据集时需要重新核对预处理与划分。"))
    if "control" in caps or "baseline_version" in caps:
        limits.append(_tr(
            lang,
            "When the baseline is missing or its version is not reported, the "
            "section cannot support a comparative claim; any statement that the model "
            "is better than the baseline needs a named baseline, equal-budget "
            "condition and statistical test.",
            "当基线缺失或其版本未报告时，本章节无法支撑模型的比较性结论；任何"
            "“优于基线”的说法都需要具名基线、同预算条件与统计检验。"))
    if "evaluation_metric" in caps:
        limits.append(_tr(
            lang,
            "When the evaluation metric and aggregation are not reported, the "
            "model comparison cannot be reproduced or tested for significance; the "
            "reported numbers remain descriptive only.",
            "当评价指标与聚合方式未报告时，模型的比较无法复现或做显著性检验；"
            "报告的数值只能作为描述性结果。"))
    if "command" in caps:
        limits.append(_tr(
            lang,
            "If no runnable command is reported, a reader cannot reconstruct the "
            "exact entry point and arguments; the model pipeline must be re-derived "
            "from the narrative before it can be rerun.",
            "当未报告可运行命令时，读者无法重建准确入口与参数；需要先根据叙述"
            "重新推导模型流程才能重跑。"))
    if "data_access" in caps:
        limits.append(_tr(
            lang,
            "When data access and license are not specified, third parties may be "
            "unable to obtain the exact data version; the pipeline is not "
            "independently reproducible even if the code is available.",
            "当数据获取方式与许可未说明时，第三方可能无法获得完全相同的数据版本；"
            "即使代码可得，流程也不能独立复现。"))

    datasets = q.narrative_datasets()
    if datasets:
        names = [d.get("name") for d in datasets[:2] if d.get("name")]
        if names:
            limits.append(_tr(
                lang,
                "The protocol is documented for %s; for other datasets or domains, "
                "the preprocessing, split and hyperparameter assumptions may not "
                "transfer without re-tuning and re-timing." % _join(names, lang),
                "该流程仅针对 %s 记录；对于其他数据集或领域，预处理、划分与超参数"
                "假设可能不适用，需要重新调参与重新计时。" % _join(names, lang)))

    if not limits:
        limits.append(_tr(
            lang,
            "If the materials are used outside the configuration described here, "
            "the reported parameters and settings may not transfer; the protocol "
            "must be re-validated before reuse.",
            "若将材料用于此处所述配置之外的场景，已报告参数与设置可能不适用；"
            "复用前必须重新验证流程。"))
    return limits[:8]


def normalize_datasets(q, lang):
    rows = q.usable_datasets()
    if not rows:
        return [{
            "id": "D01",
            "name": _tr(lang, "not reported", "未报告"),
            "slug": "not_reported",
            "version": _tr(lang, "not reported", "未报告"),
            "scale": _tr(lang, "not reported", "未报告"),
            "preprocessing": _tr(lang, "not reported", "未报告"),
            "splits": {"status": _tr(lang, "not reported", "未报告")},
            "usage": _tr(lang, "not reported", "未报告"),
            "sources": [],
            "missing": ["name", "version", "scale", "preprocessing", "splits"],
            "status": "not_reported",
        }]
    out = []
    for d in rows:
        nd = dict(d)
        original_missing = []
        for key in ("version", "scale", "preprocessing"):
            if not nd.get(key):
                original_missing.append(key)
                nd[key] = _tr(lang, "not reported", "未报告")
        if not nd.get("splits"):
            original_missing.append("splits")
            nd["splits"] = {"status": _tr(lang, "not reported", "未报告")}
        if not nd.get("usage"):
            original_missing.append("usage")
            nd["usage"] = _tr(lang, "not reported", "未报告")
        nd["status"] = "partially_reported" if original_missing else "reported"
        nd["missing"] = original_missing
        out.append(nd)
    return out


# ---------------------------------------------------------------- 证据

def _dedupe_sources(sources):
    out, seen = [], set()
    for s in sources:
        if not s or not s.get("quote"):
            continue
        key = (s.get("material"), s.get("locator"),
               re.sub(r"\s+", " ", s.get("quote") or "")[:200])
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out


def _evidence(field, sources, limit=200):
    out = []
    for s in _dedupe_sources(sources)[:limit]:
        ev = {"field": field, "material": s.get("material"),
              "locator": s.get("locator"), "quote": s.get("quote", "")}
        if s.get("page") is not None:
            ev["page"] = s["page"]
        if s.get("block_id"):
            ev["block_id"] = s["block_id"]
        out.append(ev)
    return out


# ---------------------------------------------------------------- 入口

def build_baseline(case, facts, materials, task_text="", ing_errors=None,
                   missing=None, urls=None):
    """生成全部可确定字段；返回 {fields, language, meta}。"""
    lang = detect_language(case, materials, task_text)
    q = FactsView(facts, lang)

    methods, methods_ev = build_methods_section(q, lang)
    setup = build_experimental_setup(q, lang)
    steps = build_steps(q, lang)
    controls = build_controls(q, lang)
    repro = build_reproducibility(q, lang)
    limits = build_limitations(q, lang)
    datasets = normalize_datasets(q, lang)

    # 证据：methods 段落 + 各结构字段 + 自动参数/数据集/对照
    evidence = []
    for item in methods_ev:
        evidence.extend(_evidence("methods_section", [item["src"]]))
    for name, rows in (("parameters", q.params),):
        srcs = []
        for r in rows:
            srcs.extend(r.get("sources", []) or [])
        evidence.extend(_evidence(name, srcs))
    for d in datasets:
        evidence.extend(_evidence("datasets", d.get("sources", []) or []))
    ctrl_src = []
    for c in q.controls:
        if c.get("source"):
            ctrl_src.append(c["source"])
    evidence.extend(_evidence("controls", ctrl_src))
    evidence.extend(_evidence("experimental_setup",
                              q.source_list(q.rows_for(TRAIN_PARAMS)) +
                              list(q.env.get("sources", []) or []) +
                              q.detail_sources("step_time") +
                              q.detail_sources("training_hours") +
                              q.detail_sources("training_days")))
    step_src = []
    for s in steps:
        step_src.extend(s.get("sources", []) or [])
    evidence.extend(_evidence("steps", step_src))
    repro_src = [c.get("source") for c in q.command_rows()[:3]]
    repro_src += list(q.env.get("sources", []) or [])
    repro_src += q.source_list(q.rows("seed"))
    repro_src += q.source_list(q.rows("repeats"))
    evidence.extend(_evidence("reproducibility", repro_src))
    # 去重（按 field/material/locator/quote）
    dedup, seen = [], set()
    for ev in evidence:
        key = (ev.get("field"), ev.get("material"), ev.get("locator"),
               re.sub(r"\s+", " ", ev.get("quote") or "")[:200])
        if key in seen:
            continue
        seen.add(key)
        dedup.append(ev)

    fields = {
        "methods_section": methods,
        "experimental_setup": setup,
        "steps": steps,
        "controls": controls,
        "reproducibility": repro,
        "limitations": limits,
        "datasets": datasets,
        "evidence": dedup,
    }
    meta = {
        "generator": "baseline.py",
        "version": VERSION,
        "language": lang,
        "auto_filled_fields": sorted(fields.keys()),
        "counts": {
            "methods_chars": len(methods),
            "steps": len(steps),
            "controls": len(controls),
            "limitations": len(limits),
            "evidence": len(dedup),
            "parameters": len(q.params),
            "datasets": len(datasets),
            "conflicts": len(q.conflicts),
            "gaps": len(q.gaps),
        },
        "not_reported_items": sorted({
            (g.get("category") or "") for g in q.gaps} |
            {(c.get("name") or "") for c in q.conflicts}),
        "public_basis": "只用 facts.json 与材料原文；未报告项显式标注，不补造数值。",
    }
    return {"fields": fields, "language": lang, "meta": meta}
