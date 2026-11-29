#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
事实账本与参数对账：从已摄取材料中抽取参数、数据集、对照、步骤、环境与命令，
并为每条事实保留来源（材料 / 定位 / 原文引文）。

输出 <work>/facts.json：
{
  "facts": [{"id","type","name","value","value_num","unit","target","context",
             "source":{"material","path","locator","quote","page","block_id"},
             "confidence","extractor"}],
  "parameters": [{"id","name","value","unit","target","context","status",
                  "sources":[...],"alternatives":[...]}],
  "datasets": [...], "controls": [...], "steps": [...], "commands": [...],
  "environment": {...}, "conflicts": [...], "gaps": [...], "stats": {...}
}

原则：
- 只抽取材料中出现的事实，不做单位换算以外的推断；
- 同一参数在不同来源取值不一致时保留全部取值并标记 conflict，不静默选一个；
- 找不到的必需信息进入 gaps，供 Agent 写入人工确认项。
"""

import argparse
import json
import re
import sys
from collections import OrderedDict
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SCHEMA_VERSION = "1.0"

# ---------------------------------------------------------------- 名称归一

# 规范参数名 -> 同义词（比较时统一小写、空格/连字符转下划线）
PARAM_SYNONYMS = {
    "batch_size": ["batch_size", "batchsize", "batch size", "train_batch_size",
                   "micro_batch_size", "per_device_train_batch_size"],
    "learning_rate": ["learning_rate", "learning rate", "lr", "init_lr",
                      "base_lr", "peak_lr", "max_lr"],
    "weight_decay": ["weight_decay", "weight decay", "wd"],
    "epochs": ["epochs", "num_epochs", "num epochs", "max_epochs",
               "training epochs"],
    "max_steps": ["max_steps", "num_train_steps", "total_steps",
                  "max train steps"],
    "warmup_steps": ["warmup_steps", "warmup steps", "warmup", "warmup_steps"],
    "seed": ["seed", "random_seed", "manual_seed", "random seed"],
    "dropout": ["dropout", "dropout_rate", "dropout rate", "pdrop", "p_drop"],
    "optimizer": ["optimizer", "optim", "opt", "optimizer_type"],
    "beta1": ["beta1", "beta_1", "β1", "adam_beta1"],
    "beta2": ["beta2", "beta_2", "β2", "adam_beta2"],
    "epsilon": ["epsilon", "eps", "ε", "ϵ", "adam_eps"],
    "label_smoothing": ["label_smoothing", "label smoothing", "εls",
                        "ls", "smoothing"],
    "beam_size": ["beam_size", "beam size", "beam", "num_beams"],
    "num_layers": ["num_layers", "n_layers", "layers", "encoder layers",
                   "decoder layers", "num encoder layers"],
    "hidden_size": ["hidden_size", "d_model", "dmodel", "model_dim",
                    "embedding_size", "hidden_dim"],
    "num_heads": ["num_heads", "n_heads", "heads", "attention heads",
                  "num attention heads"],
    "num_gpus": ["num_gpus", "gpus", "n_gpu", "gpu_count", "num devices"],
    "gpu_type": ["gpu_type", "gpu", "device", "accelerator"],
    "dataset": ["dataset", "train_data", "training_data", "corpus",
                "benchmark"],
    "train_size": ["train_size", "num_train", "training examples",
                   "train examples", "sentence pairs", "training samples"],
    "vocab_size": ["vocab_size", "vocabulary size", "vocab", "vocabulary"],
    "batch_tokens": ["batch_tokens", "tokens per batch", "max_tokens",
                     "tokens_per_batch"],
    "metric": ["metric", "evaluation metric", "measure", "score"],
    "framework": ["framework", "library", "software"],
    "python_version": ["python_version", "python"],
    "cuda_version": ["cuda_version", "cuda"],
    "code_version": ["code_version", "git_commit", "commit", "revision"],
    "repeats": ["repeats", "repeat", "num_runs", "runs", "trials",
                "repetitions"],
    "mixed_precision": ["mixed_precision", "fp16", "bf16", "amp"],
}

SYN_MAP = {}
for canon, names in PARAM_SYNONYMS.items():
    for n in names:
        SYN_MAP[n.lower().replace("-", "_").replace(" ", "_")] = canon
        SYN_MAP[n.lower()] = canon

# 参数行的 target（作用对象）分类
TARGET_WORDS = [
    ("training", ["train", "optim", "lr", "batch", "epoch", "step", "warmup",
                  "dropout", "label", "regular", "loss"]),
    ("model", ["model", "layer", "head", "hidden", "dim", "arch", "encoder",
               "decoder", "attention", "vocab", "embed"]),
    ("data", ["data", "dataset", "corpus", "split", "tokenizer", "vocab"]),
    ("runtime", ["runtime", "gpu", "device", "precision", "seed", "cuda",
                 "python", "pytorch", "tensorflow", "framework"]),
    ("evaluation", ["eval", "metric", "beam", "test", "valid"]),
]

DATASET_PATTERNS = [
    ("WMT 2014 English-German", r"WMT\s*2014\s+English[\s\-–]*(?:to[\s\-]*)?German", "wmt14_en_de"),
    ("WMT 2014 English-French", r"WMT\s*2014\s+English[\s\-–]*(?:to[\s\-]*)?French", "wmt14_en_fr"),
    ("ImageNet-1K", r"ImageNet(?:-1K|-1k)?", "imagenet"),
    ("CIFAR-10", r"CIFAR[\s\-]*10", "cifar10"),
    ("CIFAR-100", r"CIFAR[\s\-]*100", "cifar100"),
    ("MNIST", r"\bMNIST\b", "mnist"),
    ("SQuAD", r"SQuAD(?:\s*v?[12](?:\.0)?)?", "squad"),
    ("GLUE", r"\bGLUE\b", "glue"),
    ("SuperGLUE", r"SuperGLUE", "superglue"),
    ("COCO", r"(?:MS\s*)?COCO", "coco"),
    ("LibriSpeech", r"LibriSpeech", "librispeech"),
    ("WikiText-103", r"WikiText[\s\-]*103", "wikitext103"),
    ("Penn Treebank", r"Penn\s+Treebank|\bPTB\b", "ptb"),
    ("IMDB", r"\bIMDB\b", "imdb"),
    ("Amazon Reviews", r"Amazon\s+Reviews?", "amazon_reviews"),
    ("Multi-30k", r"Multi-?30k", "multi30k"),
]

DATASET_CANON = {slug: name for name, _pat, slug in DATASET_PATTERNS}
DATASET_CANON.update({"wmt_2014_en_de": "WMT 2014 English-German",
                      "wmt_2014_english_german": "WMT 2014 English-German",
                      "wmt_2014_en_fr": "WMT 2014 English-French",
                      "wmt_2014_english_french": "WMT 2014 English-French"})

SPLIT_WORDS = {
    "train": ["train", "training", "训练"],
    "validation": ["valid", "validation", "dev", "development", "验证"],
    "test": ["test", "testing", "测试"],
}


def norm_key(text):
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def norm_ident(text):
    return re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")


def canonical_param(name):
    raw = (name or "").strip().lstrip("-")
    k = raw.lower()
    if k in SYN_MAP:
        return SYN_MAP[k]
    k2 = k.replace("-", "_").replace(" ", "_")
    if k2 in SYN_MAP:
        return SYN_MAP[k2]
    # 常见复合键兜底
    if "batch" in k2 and "size" in k2:
        return "batch_size"
    if k2 in ("num_layers", "n_layer", "n_layers"):
        return "num_layers"
    if k2 in ("d_model", "dmodel", "model_dim"):
        return "hidden_size"
    return None


def infer_target(name, key_path=""):
    text = (key_path + " " + (name or "")).lower()
    scores = []
    for target, words in TARGET_WORDS:
        score = sum(1 for w in words if re.search(r"\b%s" % re.escape(w), text))
        scores.append((score, target))
    scores.sort(reverse=True)
    return scores[0][1] if scores and scores[0][0] > 0 else "general"


def infer_unit(key, value_text):
    k = (key or "").lower()
    v = (value_text or "").strip()
    if v.endswith("%") or k.endswith("_pct") or "percent" in k:
        return "%"
    if "steps" in k:
        return "steps"
    if "epochs" in k or k == "epochs":
        return "epochs"
    if "hours" in k or k.endswith("_h"):
        return "h"
    if "days" in k:
        return "days"
    if "seconds" in k or k.endswith("_s"):
        return "s"
    if "gpus" in k or "num_gpus" in k:
        return "GPUs"
    if "layers" in k:
        return "layers"
    if "heads" in k:
        return "heads"
    if "vocab" in k:
        return "tokens"
    if "tokens" in k:
        return "tokens"
    if "pairs" in k or "train_size" in k:
        return "pairs"
    m = re.search(r"\b(million|billion)\b", v, re.I)
    if m:
        return m.group(1).lower()
    return None


def normalize_number(value):
    """把各种写法的数值统一成 Decimal 字符串；失败返回 None。"""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            d = Decimal(str(value))
        except InvalidOperation:
            return None
        return fmt_decimal(d)
    s = str(value).strip()
    if not s:
        return None
    s = (s.replace("−", "-").replace("–", "-").replace("×", "x")
         .replace(" ", "").replace(",", ""))
    m = re.match(r"^10\^(-?\d+)$", s)
    if m:
        try:
            return fmt_decimal(Decimal(1).scaleb(int(m.group(1))))
        except InvalidOperation:
            return None
    # PDF 中的 10−9 常被抽成 "10-9"：仅在整体形如 10-数字 时按幂处理
    m = re.match(r"^10-(\d{1,2})$", s)
    if m:
        try:
            return fmt_decimal(Decimal(1).scaleb(-int(m.group(1))))
        except InvalidOperation:
            return None
    mult = Decimal(1)
    m = re.search(r"(million|billion|thousand)$", s, re.I)
    if m:
        mult = {"million": Decimal(1000000),
                "billion": Decimal(1000000000),
                "thousand": Decimal(1000)}[m.group(1).lower()]
        s = s[:m.start()]
    pct = s.endswith("%")
    if pct:
        s = s[:-1]
    try:
        d = Decimal(s) * mult
    except InvalidOperation:
        return None
    if pct:
        d = d / Decimal(100)
    return fmt_decimal(d)


def fmt_decimal(d):
    try:
        d = d.normalize()
    except InvalidOperation:
        return None
    if d == d.to_integral_value():
        return str(d.quantize(Decimal(1)))
    return format(d, "f")


def parse_value(value):
    """返回 (display, value_num, unit_numeric)。"""
    if isinstance(value, bool):
        return str(value), None, None
    if isinstance(value, (int, float)):
        return str(value), normalize_number(value), None
    s = str(value).strip()
    # PDF 中 10−9 常被抽成 "10−9"：按 10 的幂处理，避免误读为 10
    m_pow = re.match(r"^10[−\-](\d{1,2})$", s)
    if m_pow:
        try:
            num = fmt_decimal(Decimal(1).scaleb(-int(m_pow.group(1))))
            return s, num, None
        except InvalidOperation:
            pass
    m = re.match(
        r"^([+-]?\d[\d,\.]*(?:[eE][+\-−]?\d+)?)\s*"
        r"(million|billion|thousand|[MmKkBb])?(?=\s|$|\b)", s)
    if m:
        mult_word = m.group(2)
        mult_map = {"m": "million", "k": "thousand", "b": "billion"}
        if mult_word and len(mult_word) == 1:
            mult_word = mult_map.get(mult_word.lower(), mult_word)
        num_text = m.group(1) + (" " + mult_word if mult_word else "")
        num = normalize_number(num_text)
        if num is not None:
            unit = None
            rest = s[m.end():].strip()
            if rest:
                um = re.search(
                    r"(steps|epochs|hours?|days?|seconds?|GPUs?|layers?|"
                    r"heads?|tokens?|pairs?|sentences?|images?|samples?|%)",
                    rest, re.I)
                if um:
                    unit = um.group(1)
            return s, num, unit
    return s, normalize_number(s), None


# ---------------------------------------------------------------- Fact 基础

class FactBook(object):
    def __init__(self):
        self.facts = []
        self._seen = set()

    def add(self, fact_type, name, value, source, unit=None, target="general",
            context="", confidence="high", extractor="text"):
        display, num, unit2 = parse_value(value)
        if unit is None:
            unit = unit2
        if unit is None and isinstance(value, str):
            unit = infer_unit(name, value)
        # 取值文本已包含单位词时，不再重复标记单位
        if unit and unit.lower() in str(display).lower().split():
            unit = None
        context = context or ""
        key = (fact_type, name, num if num is not None else display,
               unit or "", context, source.get("quote", "")[:160])
        if key in self._seen:
            return None
        self._seen.add(key)
        fact = {
            "id": "F%04d" % (len(self.facts) + 1),
            "type": fact_type,
            "name": name,
            "value": display,
            "value_num": num,
            "unit": unit,
            "target": target,
            "context": context,
            "source": source,
            "confidence": confidence,
            "extractor": extractor,
        }
        self.facts.append(fact)
        return fact


def source_of(material, locator, quote, page=None, block_id=None):
    src = {
        "material": material["source"]["name"],
        "path": material["source"]["path"],
        "locator": locator,
        "quote": re.sub(r"\s+", " ", quote or "").strip(),
    }
    if page is not None:
        src["page"] = page
    if block_id:
        src["block_id"] = block_id
    return src


def context_from_text(text):
    t = text or ""
    low = t.lower()
    for name, pat, slug in DATASET_PATTERNS:
        if re.search(pat, t, re.I):
            return "dataset:" + slug
    if re.search(r"\bWSJ\b|Penn\s+Treebank|constituency\s+parsing|"
                 r"semi[- ]supervised|BerkleyParser", t, re.I):
        return "dataset:ptb"
    if re.search(r"\bbase\s+models?\b", low):
        return "model:base"
    if re.search(r"\bbig\s+models?\b", low):
        return "model:big"
    if "legacy" in low or "override" in low:
        return "stage:legacy_override"
    return ""


def is_scoped_context(ctx):
    return ctx.startswith("dataset:") or ctx.startswith("model:")


def slug_dataset(name):
    if not name:
        return None
    low = name.lower()
    if "wmt" in low and "2014" in low:
        if "german" in low or "en-de" in low or "en_de" in low or "de-en" in low:
            return "wmt14_en_de"
        if "french" in low or "en-fr" in low or "en_fr" in low or "fr-en" in low:
            return "wmt14_en_fr"
    for known_name, _pat, slug in DATASET_PATTERNS:
        if low == known_name.lower():
            return slug
    return re.sub(r"[^a-z0-9]+", "_", low).strip("_") or None


def dataset_display(slug, fallback=None):
    if slug in DATASET_CANON:
        return DATASET_CANON[slug]
    return fallback or (slug or "").replace("_", " ")


# ---------------------------------------------------------------- 配置抽取

def _config_quote(text, key, value):
    last = str(key).split(".")[-1]
    val = value if not isinstance(value, (dict, list)) else None
    # 在原始文本中找 key 的赋值片段（保留原文写法）
    pats = [
        r'["\']?%s["\']?\s*[:=]\s*[^,}\n]{1,120}' % re.escape(last),
        r'["\']?%s["\']?' % re.escape(last),
    ]
    for pat in pats:
        m = re.search(pat, text)
        if m:
            q = m.group(0).strip().rstrip(",").strip()
            if val is None or str(val) in q or not q:
                return q
    return "%s = %s" % (last, val if val is not None else "")


def _data_context(data):
    """从配置 data 子树推断数据集上下文。"""
    if not isinstance(data, dict):
        return ""
    for key in ("dataset", "datasets", "corpus", "name", "train_data"):
        val = data.get(key)
        if isinstance(val, str):
            slug = slug_dataset(val)
            if slug:
                return "dataset:" + slug
        if isinstance(val, list) and val and isinstance(val[0], str):
            slug = slug_dataset(val[0])
            if slug:
                return "dataset:" + slug
    return ""


def extract_config(material, book):
    flat = material.get("flat_config") or []
    raw = material.get("text") or ""
    data = material.get("config")
    data_ctx = _data_context(data.get("data", {})) if isinstance(data, dict) else ""
    if not data_ctx and isinstance(data, dict):
        data_ctx = _data_context(data)
    # 若配置声明了 base/big 模型，训练参数归入对应模型上下文，避免与论文的
    # base/big 两套训练步数产生伪冲突
    model_ctx = ""
    if isinstance(data, dict) and isinstance(data.get("model"), dict):
        mname = str(data["model"].get("name", "")).lower()
        if "base" in mname:
            model_ctx = "model:base"
        elif "big" in mname or "large" in mname:
            model_ctx = "model:big"

    for key, value in flat:
        if isinstance(value, (dict, list)):
            continue
        low = key.lower()
        quote = _config_quote(raw, key, value)
        loc = "config:%s" % key
        target = infer_target(key, key)
        if low.startswith("data") or ".data." in low:
            target = "data"
        ctx = ""
        if low.startswith("data") or ".data." in low:
            ctx = data_ctx
        elif low.startswith("model") or ".model." in low:
            ctx = "model:architecture"
        elif low.startswith("training") or ".training." in low:
            ctx = model_ctx or "stage:training"
        elif low.startswith("runtime") or ".runtime." in low:
            ctx = "stage:runtime"
        elif low.startswith("eval") or ".eval." in low:
            ctx = data_ctx or "stage:evaluation"
        canon = canonical_param(key.split(".")[-1])
        if canon:
            book.add("parameter", canon, value,
                     source_of(material, loc, quote),
                     target=target, context=ctx, extractor="config")
        else:
            ftype = "config"
            if "baseline" in low or "comparison" in low:
                ftype = "control"
            elif any(w in low for w in ("gpu", "cuda", "python", "pytorch",
                                        "tensorflow", "framework", "precision")):
                ftype = "env"
            elif "dataset" in low or "corpus" in low:
                ftype = "dataset"
            book.add(ftype, key.split(".")[-1], value,
                     source_of(material, loc, quote),
                     target=target, context=ctx, extractor="config")

    # 数据集结构（名称 / 规模 / 划分 / 预处理）
    if isinstance(data, dict):
        d = data.get("data") if isinstance(data.get("data"), dict) else {}
        for key, value in d.items():
            low = str(key).lower()
            if isinstance(value, dict):
                for sk, sv in value.items():
                    book.add("split", "%s.%s" % (key, sk), sv,
                             source_of(material, "config:data.%s.%s" % (key, sk),
                                       _config_quote(raw, sk, sv)),
                             target="data", context=data_ctx, extractor="config")
                continue
            if low in ("dataset", "name", "corpus"):
                book.add("dataset_name", low, value,
                         source_of(material, "config:data.%s" % key,
                                   _config_quote(raw, key, value)),
                         target="data", context=data_ctx, extractor="config")
            elif low in ("train_pairs", "num_train", "train_size", "size"):
                book.add("dataset_scale", low, value,
                         source_of(material, "config:data.%s" % key,
                                   _config_quote(raw, key, value)),
                         target="data", context=data_ctx, extractor="config")
            elif low in ("tokenizer", "preprocessing", "preprocess"):
                book.add("dataset_preprocess", low, value,
                         source_of(material, "config:data.%s" % key,
                                   _config_quote(raw, key, value)),
                         target="data", context=data_ctx, extractor="config")
            elif low in ("valid", "validation", "dev", "test", "train"):
                book.add("split", "data.%s" % key, value,
                         source_of(material, "config:data.%s" % key,
                                   _config_quote(raw, key, value)),
                         target="data", context=data_ctx, extractor="config")


# ---------------------------------------------------------------- 日志抽取

LOG_PAIR = re.compile(r"(?<![\w/])([A-Za-z_][\w.\-]{0,40})\s*[=:]\s*([^\s,;|]+)")
LOG_SKIP_KEYS = {"http", "https", "file", "path", "msg", "message", "info",
                 "warning", "error", "time", "date", "level"}


def extract_log(material, book, run_ctx=""):
    for u in material.get("units", []):
        line = u.get("text") or ""
        quote = line
        loc = u.get("locator") or "line ?"
        low = line.lower()
        for m in LOG_PAIR.finditer(line):
            key, val = m.group(1), m.group(2).strip().strip("\"'")
            kl = key.lower()
            if kl in LOG_SKIP_KEYS:
                continue
            if kl == "type":
                m_type = re.search(r"type\s*=\s*([A-Za-z]+\s+[A-Za-z0-9]+)", line)
                if m_type:
                    val = m_type.group(1)
            canon = canonical_param(kl)
            target = "runtime" if any(w in low for w in ("gpu", "cuda")) else "training"
            ctx = context_from_text(line) or run_ctx
            if canon:
                book.add("parameter", canon, val,
                         source_of(material, loc, quote),
                         target=target, context=ctx, extractor="log")
            elif kl in ("step", "loss", "acc", "accuracy", "bleu", "epoch"):
                book.add("log_metric", kl, val,
                         source_of(material, loc, quote),
                         target="training", context=ctx, extractor="log",
                         confidence="medium")
            elif kl in ("gpu", "gpus", "device", "type"):
                book.add("env", "gpu_type" if kl == "type" else kl, val,
                         source_of(material, loc, quote),
                         target="runtime", context=ctx, extractor="log")


# ---------------------------------------------------------------- 代码抽取

ARG_RE = re.compile(
    r"add_argument\(\s*[\"']--?([\w\-]+)[\"'][^)]*?"
    r"(?:default\s*=\s*([^,)]+))?[^)]*\)", re.S)
ASSIGN_RE = re.compile(r"^\s*([A-Za-z_][\w]*)\s*=\s*([^#\n]+?)\s*(?:#.*)?$")
SEED_RE = re.compile(
    r"(?:manual_seed|np\.random\.seed|random\.seed|set_seed|seed_everything)"
    r"\s*\(\s*(\d+)\s*\)")
CMD_RE = re.compile(
    r"^\s*(?:sudo\s+)?(python3?|bash|sh|conda|pip3?|git|docker|torchrun|"
    r"accelerate|deepspeed|nohup)\s+(.+)$")


def _unquote(val):
    return str(val).strip().strip("\"'").strip()


def extract_code(material, book, run_ctx=""):
    for u in material.get("units", []):
        line = u.get("text") or ""
        loc = u.get("locator") or "line ?"
        src = source_of(material, loc, line)
        ctx = run_ctx or "stage:code"
        m = ARG_RE.search(line)
        if m:
            key, val = m.group(1), m.group(2)
            canon = canonical_param(key)
            if canon and val is not None:
                book.add("parameter", canon, _unquote(val), src,
                         target=infer_target(key), context=ctx,
                         extractor="code")
        m = SEED_RE.search(line)
        if m:
            book.add("parameter", "seed", m.group(1), src,
                     target="runtime", context=ctx, extractor="code")
        m = CMD_RE.match(line)
        if m:
            cmd = line.strip()
            book.add("command", "command", cmd, src,
                     target="runtime", context="stage:command", extractor="code")
        if line.lstrip().startswith("#"):
            continue
        m = ASSIGN_RE.match(line)
        if m:
            key, val = m.group(1), m.group(2)
            canon = canonical_param(key)
            if canon and not val.startswith(("(", "[", "{")):
                num = normalize_number(_unquote(val))
                if num is not None or canon in ("optimizer", "gpu_type",
                                                "framework", "metric"):
                    book.add("parameter", canon, _unquote(val), src,
                             target=infer_target(key), context=ctx,
                             extractor="code")


# ---------------------------------------------------------------- 文本抽取

SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")

TEXT_PATTERNS = [
    (r"batch size(?: of)?\s+(\d[\d,]*)", "batch_size", "training", None),
    (r"learning rate(?: of| to| =)?\s*([0-9][0-9.eE+\-−]*)", "learning_rate", "training", None),
    (r"warmup[_ ]steps\s*(?:=|of|was|to)?\s*(\d[\d,]*)", "warmup_steps", "training", "steps"),
    (r"(?:trained|training)(?: for| over)?(?: a total of)?\s+(\d[\d,]*)\s+(?:training\s+)?steps", "max_steps", "training", "steps"),
    (r"(?:for|over)\s+(?:a total of\s+)?(\d[\d,]*)\s+(?:training\s+)?steps", "max_steps", "training", "steps"),
    (r"(\d+)\s*(?:NVIDIA\s+)?(P100|V100|A100|H100|A6000|A800|TPU(?:\s*v\d)?)\s*GPUs?", "gpu_type", "runtime", "GPUs"),
    (r"(?<![\w])(\d+)\s*(?:NVIDIA\s+)?GPUs?", "num_gpus", "runtime", "GPUs"),
    (r"(\d+(?:\.\d+)?)\s*(million|billion)\s+(sentence pairs|pairs|tokens|examples|images)", "train_size", "data", None),
    (r"(\d+(?:\.\d+)?)\s*M\s+(sentences|pairs|tokens|examples|images)", "train_size", "data", None),
    (r"(\d[\d,]*)\s+(?:word-piece|wordpiece|BPE)\s+vocabulary", "vocab_size", "data", "tokens"),
    (r"vocabulary of (?:about |approximately )?(\d[\d,]*\s*[KkMm]?)\s*tokens", "vocab_size", "data", "tokens"),
    (r"(\d[\d,]*)\s+(source|target) tokens", "batch_tokens", "training", "tokens"),
    (r"dropout(?: rate)?(?:\s+of|\s*=|:)?\s*(?:Pdrop\s*=\s*)?(\d+(?:\.\d+)?)", "dropout", "training", None),
    (r"Pdrop\s*=\s*(\d+(?:\.\d+)?)", "dropout", "training", None),
    (r"label smoothing(?: of value)?\s*(?:ϵls\s*=\s*)?([\d.]+)", "label_smoothing", "training", None),
    (r"(?:β1|beta1|beta_1)\s*=\s*([\d.]+)", "beta1", "training", None),
    (r"(?:β2|beta2|beta_2)\s*=\s*([\d.]+)", "beta2", "training", None),
    (r"(?:ϵ|ε|epsilon)\s*=\s*(10[−\-]\d+|[\d.]+(?:[eE][+\-]?\d+)?)", "epsilon", "training", None),
    (r"beam size(?: of)?\s*(\d+)", "beam_size", "evaluation", None),
    (r"(?:N|n)\s*=\s*(\d+)\s+identical layers", "num_layers", "model", "layers"),
    (r"d_?model\s*=\s*(\d+)", "hidden_size", "model", None),
    (r"h\s*=\s*(\d+)\s+(?:parallel attention layers|heads)", "num_heads", "model", "heads"),
    (r"seed(?: of| was| is| =| set to)?\s*(\d+)", "seed", "runtime", None),
    (r"\b(AdamW?|SGD|RMSprop|LAMB)\b", "optimizer", "training", None),
    (r"\b(BLEU|ROUGE(?:-L)?|F1(?:-score)?|accuracy|AUC|RMSE|MAE|mAP|perplexity)\b", "metric", "evaluation", None),
    (r"\b(PyTorch|TensorFlow|CUDA|Python|JAX)\s*(?:v|version)?\s*([0-9][\w.\-+]*)", "framework_version", "runtime", None),
    (r"(\d+)\s+(?:random\s+)?(?:seeds|runs|repetitions|trials)", "repeats", "runtime", None),
    (r"(\d+)\s*/\s*(\d+)\s*/\s*(\d+)", "split_ratio", "data", None),
]

# 协议细节：只用于方法叙事的确定性补充，不进入参数表，避免参数表噪声。
# (名称, 正则, 取值分组, 单位)
DETAIL_PATTERNS = [
    ("step_time", r"(?:each training step|step time|per step)[^.;]{0,50}?"
                  r"(\d+(?:\.\d+)?)\s*seconds?", 1, "s"),
    ("training_hours", r"(?:trained|training)[^.;]{0,90}?"
                       r"(\d+(?:\.\d+)?)\s*hours?", 1, "h"),
    ("training_days", r"(?:trained|training)[^.;]{0,90}?"
                      r"(\d+(?:\.\d+)?)\s*days?", 1, "days"),
    ("checkpoint_average", r"averag\w*\s+the\s+last\s+(\d+)\s+checkpoints?", 1, None),
    ("length_penalty", r"length penalty\s*(?:α|alpha)?\s*=\s*([\d.]+)", 1, None),
    ("max_output_extra", r"maximum output length[^.;]{0,60}?\+\s*(\d+)", 1, None),
]

BASELINE_RE = re.compile(
    r"\b(baseline|baselines|compare|comparison|compared|ablation|control|"
    r"vanilla|w/o|without|outperform|surpass|state-of-the-art|better than)\b",
    re.I)
COMMAND_LINE_RE = re.compile(
    r"^\s*(?:sudo\s+)?(python3?|bash|sh|conda|pip3?|git|docker|torchrun|"
    r"accelerate|deepspeed)\s+\S+")


def _sentences(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    parts = SENT_SPLIT.split(text)
    return [p.strip() for p in parts if p.strip()]


def _context_for_sentence(sent):
    ctx = context_from_text(sent)
    if ctx:
        return ctx
    low = sent.lower()
    if any(w in low for w in ("base model", "base models")):
        return "model:base"
    if any(w in low for w in ("big model", "big models")):
        return "model:big"
    return ""


def extract_text(material, book):
    for u in material.get("units", []):
        if u.get("kind") in ("table", "table_row", "reference"):
            continue
        section = (u.get("meta") or {}).get("section") or ""
        if re.match(r"^\s*(references|bibliography|参考文献)\b", section, re.I):
            continue
        unit_text = u.get("text") or ""
        page = u.get("page")
        bid = u.get("block_id")
        # Markdown/TeX 标题作为候选步骤（PDF 走 sections 分支）
        if u.get("kind") == "heading" and re.search(
                r"method|model|architecture|approach|experiment|implementation|training|evaluation|optimization|"
                r"setup|procedure|protocol|data", unit_text, re.I):
            title = re.sub(r"^\s{0,3}#{1,6}\s+", "", unit_text).strip()
            book.add("step_hint", "section", title,
                     source_of(material, u.get("locator") or "heading", title,
                               page, bid),
                     target="general", context="", extractor="heading",
                     confidence="medium")
        # 命令 / 代码行形态
        for raw_line in unit_text.splitlines():
            if COMMAND_LINE_RE.match(raw_line):
                book.add("command", "command", raw_line.strip(),
                         source_of(material, u.get("locator") or "text",
                                   raw_line.strip(), page, bid),
                         target="runtime", context="stage:command",
                         extractor="text")
        # 行内反引号命令（如数据准备命令）
        for cm in re.finditer(r"`((?:python3?|bash|torchrun|conda|pip3?)\s+[^`\n]+)`",
                              unit_text):
            book.add("command", "command", cm.group(1).strip(),
                     source_of(material, u.get("locator") or "text",
                               cm.group(1).strip(), page, bid),
                     target="runtime", context="stage:command",
                     extractor="text")
        for sent in _sentences(unit_text):
            ctx = _context_for_sentence(sent)
            loc = (u.get("locator") or "text")
            if section:
                loc = "%s|%s" % (loc, section)
            src = source_of(material, loc, sent, page, bid)
            for pat, name, target, unit in TEXT_PATTERNS:
                for m in re.finditer(pat, sent, re.I):
                    val = m.group(1)
                    if name == "train_size":
                        val = m.group(0)
                    if name == "gpu_type":
                        gtype = m.group(2)
                        book.add("env", "gpu_type", gtype, src,
                                 target="runtime", context=ctx, extractor="text")
                        book.add("parameter", "num_gpus", m.group(1), src,
                                 target="runtime", context=ctx, extractor="text")
                        continue
                    if name == "framework_version":
                        book.add("env", "framework", val, src, target="runtime",
                                 context=ctx, extractor="text")
                        book.add("env", "framework_version", m.group(2), src,
                                 target="runtime", context=ctx, extractor="text")
                        continue
                    if name == "split_ratio":
                        book.add("split", "split_ratio",
                                 "%s/%s/%s" % (m.group(1), m.group(2), m.group(3)),
                                 src, target="data", context=ctx,
                                 extractor="text")
                        continue
                    if name == "metric":
                        book.add("metric", "metric", val, src,
                                 target="evaluation", context=ctx,
                                 extractor="text")
                        continue
                    book.add("parameter", name, val, src, unit=unit,
                             target=target, context=ctx, extractor="text")
            # 协议细节（训练时长/步时/checkpoint 平均/解码参数）
            for dname, dpat, dgroup, dunit in DETAIL_PATTERNS:
                for m in re.finditer(dpat, sent, re.I):
                    val = m.group(dgroup) if m.groups() else m.group(0)
                    # 细节所在章节也能提供上下文（如 6.3 Constituency Parsing → PTB）
                    dctx = ctx or context_from_text(section or "")
                    book.add("detail", dname, val, src, unit=dunit,
                             target="evaluation" if dname in
                             ("length_penalty", "max_output_extra",
                              "checkpoint_average") else "training",
                             context=dctx, extractor="text",
                             confidence="medium")
            # 数据集提及
            for dname, dpat, dslug in DATASET_PATTERNS:
                if re.search(dpat, sent, re.I):
                    book.add("dataset_mention", "dataset", dname,
                             source_of(material, loc, sent, page, bid),
                             target="data", context="dataset:" + dslug,
                             extractor="text")
            # 数据集预处理 / 用途（数据说明与论文正文共同覆盖）
            dctx = ctx or context_from_text(section or "")
            for upat in (r"preprocessing\s*:\s*([^.;\n]{3,140})",
                         r"(?:encoded using|split tokens into|tokeniz(?:ed|ation) "
                         r"(?:using|with))\s+([^.;]{3,100})"):
                um = re.search(upat, sent, re.I)
                if um:
                    book.add("dataset_preprocess", "preprocessing", um.group(1),
                             source_of(material, loc, sent, page, bid),
                             target="data", context=dctx, extractor="text",
                             confidence="medium")
            um = re.search(r"(?:usage|used for)\s*[:\-]\s*([^.\n]{3,180})",
                           sent, re.I)
            if um:
                book.add("dataset_usage", "usage", um.group(1),
                         source_of(material, loc, sent, page, bid),
                         target="data", context=dctx, extractor="text",
                         confidence="medium")
            # 对照 / 基线
            if BASELINE_RE.search(sent):
                book.add("control", "control", sent.strip(),
                         source_of(material, loc, sent, page, bid),
                         target="evaluation", context=ctx, extractor="text",
                         confidence="medium")
            # 复现相关线索
            low = sent.lower()
            if re.search(r"(code|implementation|source code|github)\s+(?:is\s+)?(?:available|released)", low):
                book.add("repro_hint", "code_availability", sent.strip(),
                         source_of(material, loc, sent, page, bid),
                         target="runtime", context=ctx, extractor="text")
            if re.search(r"(license|downloaded from|available at https?://|data is available)", low):
                book.add("repro_hint", "data_access", sent.strip(),
                         source_of(material, loc, sent, page, bid),
                         target="data", context=ctx, extractor="text")
    # 章节标题作为候选步骤
    for s in material.get("sections", []) or []:
        title = s.get("title") or ""
        if re.search(r"method|model|architecture|approach|experiment|implementation|training|evaluation|optimization|"
                     r"setup|procedure|protocol|data", title, re.I):
            book.add("step_hint", "section", title,
                     source_of(material, "p%s/%s" % (s.get("page"), s.get("block_id")),
                               title, s.get("page"), s.get("block_id")),
                     target="general", context="", extractor="section",
                     confidence="medium")


# ---------------------------------------------------------------- 汇总与对账

def build_parameter_rows(facts):
    groups = OrderedDict()
    enum_params = {"optimizer", "metric", "gpu_type", "framework",
                   "mixed_precision", "code_version"}
    for f in facts:
        if f["type"] != "parameter":
            continue
        # 数值按归一值分组；枚举参数按小写分组；上下文只做展示/冲突判断
        if f["value_num"] is not None:
            val_key = f["value_num"]
        elif f["name"] in enum_params:
            val_key = str(f["value"]).strip().lower()
        else:
            val_key = str(f["value"]).strip()
        key = (f["name"], val_key)
        g = groups.get(key)
        if not g:
            g = {
                "id": "P%03d" % (len(groups) + 1),
                "name": f["name"],
                "value": f["value"],
                "value_num": f["value_num"],
                "unit": f["unit"],
                "target": f["target"],
                "context": f["context"],
                "contexts": [],
                "status": "confirmed",
                "sources": [],
                "fact_ids": [],
            }
            groups[key] = g
        elif not g["unit"] and f["unit"]:
            g["unit"] = f["unit"]
        if f["context"] and f["context"] not in g["contexts"]:
            g["contexts"].append(f["context"])
        if not g["context"] and f["context"]:
            g["context"] = f["context"]
        g["sources"].append(f["source"])
        g["fact_ids"].append(f["id"])
    return list(groups.values())


def detect_conflicts(facts, param_rows):
    by_name = OrderedDict()
    for f in facts:
        if f["type"] != "parameter" or f["value_num"] is None:
            continue
        by_name.setdefault(f["name"], []).append(f)
    conflicts = []
    conflict_names = set()
    operational = {"config", "log", "code"}
    for name, items in by_name.items():
        vals = OrderedDict()
        for f in items:
            vals.setdefault(f["value_num"], []).append(f)
        if len(vals) <= 1:
            continue
        # 只有“配置/日志/代码”与其它来源的数值不一致才算冲突；
        # 论文正文里不同实验设置（如 base/big、En-De/En-Fr、WSJ）只是变体。
        op_items = [f for f in items if f.get("extractor") in operational]
        if not op_items:
            continue
        conflict = False
        for a in op_items:
            for b in items:
                if a["value_num"] == b["value_num"]:
                    continue
                ca, cb = a.get("context", ""), b.get("context", "")
                if is_scoped_context(ca) and is_scoped_context(cb) and ca != cb:
                    continue
                conflict = True
                break
            if conflict:
                break
        if not conflict:
            continue
        conflict = {
            "id": "C%03d" % (len(conflicts) + 1),
            "name": name,
            "severity": "high",
            "values": [],
            "question": "",
        }
        for vnum, vfacts in vals.items():
            conflict["values"].append({
                "value": vfacts[0]["value"],
                "value_num": vnum,
                "unit": vfacts[0].get("unit"),
                "contexts": sorted({x.get("context", "") for x in vfacts}),
                "sources": [x["source"] for x in vfacts],
            })
        conflict["question"] = (
            "参数 %s 在不同材料中取值不一致（%s）。请确认实际使用的是哪个值，"
            "或说明它们分别作用于哪个实验/阶段。" % (
                name, "；".join("%s（%s）" % (v["value"], "、".join(v["contexts"]) or "无上下文")
                               for v in conflict["values"])))
        conflicts.append(conflict)
        conflict_names.add(name)
    for row in param_rows:
        if row["name"] in conflict_names:
            row["status"] = "conflict"
    return conflicts


def build_datasets(facts, materials):
    """按数据集聚合名称、版本、规模、预处理、划分。"""
    records = OrderedDict()

    def rec(slug, display=None):
        slug = slug or "unknown"
        r = records.get(slug)
        if not r:
            r = {
                "id": "D%02d" % (len(records) + 1),
                "name": dataset_display(slug, display),
                "slug": slug,
                "version": None,
                "scale": None,
                "preprocessing": None,
                "splits": {},
                "usage": None,
                "sources": [],
                "missing": [],
            }
            records[slug] = r
        return r

    def add_source(r, src):
        if src and src not in r["sources"]:
            r["sources"].append(src)

    for f in facts:
        if f["type"] in ("dataset_name", "dataset_mention"):
            slug = None
            if f["context"].startswith("dataset:"):
                slug = f["context"].split(":", 1)[1]
            slug = slug or slug_dataset(str(f["value"]))
            r = rec(slug, str(f["value"]))
            if f["value"] and not r["name"]:
                r["name"] = str(f["value"])
            add_source(r, f["source"])
        elif f["type"] == "dataset_scale":
            slug = f["context"].split(":", 1)[1] if f["context"].startswith("dataset:") else None
            r = rec(slug)
            if not r["scale"]:
                r["scale"] = str(f["value"])
            add_source(r, f["source"])
        elif f["type"] == "dataset_preprocess":
            slug = f["context"].split(":", 1)[1] if f["context"].startswith("dataset:") else None
            r = rec(slug)
            val = str(f["value"]).strip()
            if not r["preprocessing"] or len(val) > len(r["preprocessing"]):
                r["preprocessing"] = val
            add_source(r, f["source"])
        elif f["type"] == "dataset_usage":
            slug = f["context"].split(":", 1)[1] if f["context"].startswith("dataset:") else None
            r = rec(slug)
            val = str(f["value"]).strip()
            if not r["usage"] or len(val) > len(r["usage"]):
                r["usage"] = val
            add_source(r, f["source"])
        elif f["type"] == "split":
            slug = f["context"].split(":", 1)[1] if f["context"].startswith("dataset:") else None
            r = rec(slug)
            key = str(f["name"]).split(".")[-1].lower()
            role = None
            for k, words in SPLIT_WORDS.items():
                if any(w in key for w in words):
                    role = k
                    break
            if role:
                r["splits"][role] = str(f["value"])
            else:
                r["splits"][key] = str(f["value"])
            add_source(r, f["source"])

    # 从文本句子补充分规模/预处理/划分
    for f in facts:
        if f["type"] not in ("parameter", "dataset_mention"):
            continue
        ctx = f["context"]
        if not ctx.startswith("dataset:"):
            continue
        slug = ctx.split(":", 1)[1]
        r = rec(slug)
        quote = f["source"].get("quote") or ""
        if f["name"] == "train_size":
            val = f["value"]
            full = val if ("sentence" in val.lower() or "pair" in val.lower()) \
                else val + " sentence pairs"
            if not r["scale"] or re.fullmatch(r"[\d,]+", str(r["scale"])):
                r["scale"] = full
                add_source(r, f["source"])
        for role, pat in (("train", r"train(?:ing)?\s*(?:set\s*)?[=:]\s*([^;.\n]+)"),
                          ("validation", r"newstest\s*2013|dev(?:elopment)?\s+set"),
                          ("test", r"newstest\s*2014|test\s+set")):
            m = re.search(pat, quote, re.I)
            if m and role not in r["splits"]:
                r["splits"][role] = m.group(1).strip() if m.groups() else m.group(0)
                add_source(r, f["source"])

    # 统一名称与缺失项
    for r in records.values():
        if r["slug"] in DATASET_CANON:
            r["name"] = DATASET_CANON[r["slug"]]
        elif not r["name"]:
            r["name"] = r["slug"].replace("_", " ")
        if "wmt" in r["slug"]:
            r["version"] = r.get("version") or "WMT 2014"
        missing = []
        if not r["version"]:
            missing.append("version")
        if not r["scale"]:
            missing.append("scale")
        if not r["preprocessing"]:
            missing.append("preprocessing")
        if not r["splits"]:
            missing.append("splits")
        if not r["usage"]:
            missing.append("usage")
        r["missing"] = missing

    # 无上下文的数据说明：若只有一条，归到第一个真实数据集（通常是主实验）；
    # 多条无上下文说明不猜测归属，保留为 unknown 记录。
    real = [r for r in records.values() if r["slug"] != "unknown"]
    if real:
        for ftype, field in (("dataset_preprocess", "preprocessing"),
                             ("dataset_usage", "usage")):
            ctxless = [f for f in facts if f["type"] == ftype and
                       not f["context"].startswith("dataset:")]
            if len(ctxless) == 1 and not real[0].get(field):
                real[0][field] = str(ctxless[0]["value"])
                add_source(real[0], ctxless[0]["source"])
                if field in real[0]["missing"]:
                    real[0]["missing"].remove(field)
        return real
    return list(records.values())


def build_controls(facts):
    controls = []
    seen = set()
    for f in facts:
        if f["type"] != "control":
            continue
        text = str(f["value"]).strip()
        if text in seen:
            continue
        seen.add(text)
        low = text.lower()
        controls.append({
            "id": "K%02d" % (len(controls) + 1),
            "text": text,
            "has_version": bool(re.search(r"\bv\d|\bversion\b|\brelease\b", low)),
            "same_budget": bool(re.search(r"same (?:budget|compute|setting|condition)|"
                                          r"equal (?:budget|compute)|"
                                          r"under the same", low)),
            "source": f["source"],
        })
    return controls


def build_steps(facts, materials):
    steps = []
    seen = set()
    for f in facts:
        if f["type"] not in ("step_hint", "command"):
            continue
        text = str(f["value"]).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        steps.append({
            "id": "S%02d" % (len(steps) + 1),
            "text": text,
            "kind": "section" if f["type"] == "step_hint" else "command",
            "source": f["source"],
        })
    return steps


def build_environment(facts):
    env = {"hardware": None, "gpus": None, "gpu_type": None,
           "framework": None, "framework_version": None,
           "python_version": None, "cuda_version": None,
           "mixed_precision": None, "sources": []}
    for f in facts:
        name = f["name"]
        val = str(f["value"])
        if name == "num_gpus":
            env["gpus"] = val
        elif name == "gpu_type":
            env["gpu_type"] = val
        elif name == "framework":
            env["framework"] = val
        elif name == "framework_version":
            env["framework_version"] = val
        elif name == "python_version":
            env["python_version"] = val
        elif name == "cuda_version":
            env["cuda_version"] = val
        elif name == "mixed_precision":
            env["mixed_precision"] = val
        else:
            continue
        if f["source"] not in env["sources"]:
            env["sources"].append(f["source"])
    if env["gpus"] and env["gpu_type"]:
        env["hardware"] = "%s x %s" % (env["gpus"], env["gpu_type"])
    elif env["gpu_type"]:
        env["hardware"] = env["gpu_type"]
    return env


def build_gaps(facts, datasets, controls, commands, environment):
    have = {}
    for f in facts:
        have.setdefault(f["name"], []).append(f)

    gaps = []

    def gap(category, question, severity="medium", hint=None):
        gaps.append({
            "id": "G%02d" % (len(gaps) + 1),
            "category": category,
            "severity": severity,
            "question": question,
            "hint": hint or "",
        })

    if "seed" not in have:
        gap("seed", "材料中没有随机种子。请作者确认本次实验使用的 seed（若未固定请明确说明）。", "high")
    if "repeats" not in have:
        gap("repeats", "材料未报告独立重复次数/重复运行方式。请确认每种设置运行了几次、是否报告均值与方差。", "high")
    if not any(k in have for k in ("framework_version", "python_version", "cuda_version")):
        gap("software_version", "材料未报告软件版本（PyTorch/TensorFlow、Python、CUDA）。请补充精确版本号。", "high")
    if not environment.get("gpus") and not environment.get("gpu_type"):
        gap("hardware", "材料未报告硬件（GPU 型号/数量）。请补充训练与评测硬件。", "high")
    if not datasets:
        gap("dataset", "未识别到数据集信息。请提供数据集名称、版本、规模与划分。", "high")
    else:
        for d in datasets:
            for miss in d.get("missing", []):
                gap("dataset_%s" % miss,
                    "数据集 %s 缺少 %s。请补充或说明材料中确实未提供。" % (d["name"], miss),
                    "high" if miss in ("version", "splits") else "medium")
    if not controls:
        gap("control", "材料中未识别到基线/对照设置。请说明基线对象、版本与比较条件。", "high")
    elif not any(c.get("has_version") for c in controls):
        gap("baseline_version", "基线/对照缺少版本信息。请补充基线版本，或说明比较对象来自何处。", "medium")
    if "metric" not in have:
        gap("evaluation_metric", "材料未报告评价指标及统计方式。请补充指标定义、聚合方式与统计检验。", "high")
    if not commands:
        gap("command", "材料中没有可复现的训练/评测命令。请提供实际使用的命令与配置路径。", "high")
    if "code_version" not in have:
        gap("code_version", "材料未提供代码版本（git commit / release）。请补充以便复现。", "medium")
    if not any(f["type"] == "repro_hint" and f["name"] == "data_access" for f in facts):
        gap("data_access", "材料未说明数据获取方式/许可。请补充下载地址、许可与预处理脚本。", "medium")
    if not any(f["type"] in ("step_hint",) for f in facts):
        gap("steps", "未识别到方法/实验章节结构。请依据材料补全有序步骤。", "medium")
    return gaps


# ---------------------------------------------------------------- 入口

def build_facts(materials, work_dir=None):
    book = FactBook()
    # 从配置文件推断本次运行的模型上下文（base/big），用于日志/脚本的默认归属
    run_ctx = ""
    for m in materials:
        data = m.get("config")
        if isinstance(data, dict) and isinstance(data.get("model"), dict):
            mname = str(data["model"].get("name", "")).lower()
            if "base" in mname:
                run_ctx = "model:base"
            elif "big" in mname or "large" in mname:
                run_ctx = "model:big"
    for m in materials:
        kind = m["source"]["kind"]
        if kind == "config":
            extract_config(m, book)
        elif kind == "log":
            extract_log(m, book, run_ctx)
        elif kind == "code":
            extract_code(m, book, run_ctx)
        if kind in ("pdf", "text", "docx"):
            extract_text(m, book)
        elif kind == "table":
            for u in m.get("units", []):
                book.add("table_row", "table_row", u.get("text", ""),
                         source_of(m, u.get("locator") or "row", u.get("text", "")),
                         target="data", context="", extractor="table",
                         confidence="medium")

    facts = book.facts
    param_rows = build_parameter_rows(facts)
    conflicts = detect_conflicts(facts, param_rows)
    datasets = build_datasets(facts, materials)
    controls = build_controls(facts)
    commands = [f for f in facts if f["type"] == "command"]
    steps = build_steps(facts, materials)
    environment = build_environment(facts)
    details = [f for f in facts if f["type"] == "detail"]
    gaps = build_gaps(facts, datasets, controls, commands, environment)

    by_type = {}
    for f in facts:
        by_type[f["type"]] = by_type.get(f["type"], 0) + 1
    result = {
        "schema_version": SCHEMA_VERSION,
        "tool": "facts.py",
        "materials": [m["source"] for m in materials],
        "facts": facts,
        "parameters": param_rows,
        "datasets": datasets,
        "controls": controls,
        "steps": steps,
        "commands": [
            {"text": f["value"], "source": f["source"]} for f in commands
        ],
        "environment": environment,
        "details": [
            {"id": f["id"], "name": f["name"], "value": f["value"],
             "unit": f["unit"], "context": f.get("context", ""),
             "source": f["source"]} for f in details
        ],
        "conflicts": conflicts,
        "gaps": gaps,
        "stats": {
            "facts": len(facts),
            "by_type": by_type,
            "parameters": len(param_rows),
            "datasets": len(datasets),
            "controls": len(controls),
            "steps": len(steps),
            "commands": len(commands),
            "details": len(details),
            "conflicts": len(conflicts),
            "gaps": len(gaps),
        },
    }
    if work_dir:
        work_dir = Path(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
        with open(work_dir / "facts.json", "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    return result


def main():
    ap = argparse.ArgumentParser(description="从材料模型构建事实账本")
    ap.add_argument("--work", required=True, help="包含 materials/ 的工作目录")
    ap.add_argument("--out", help="facts.json 输出路径（默认 <work>/facts.json）")
    args = ap.parse_args()
    work = Path(args.work)
    models = []
    for p in sorted((work / "materials").glob("*.material.json")):
        with open(p, "r", encoding="utf-8") as f:
            models.append(json.load(f))
    result = build_facts(models, work)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    print(json.dumps({"ok": True, "stats": result["stats"],
                      "conflicts": result["conflicts"],
                      "gaps": result["gaps"]},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
