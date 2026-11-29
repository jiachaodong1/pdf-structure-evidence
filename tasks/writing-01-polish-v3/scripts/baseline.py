#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
确定性 baseline 润色器（v3 核心）。

v3 在 v2 的基础上增加三类能力：
1. 分节坐标：识别 Abstract/Introduction/Methods/Results/Discussion/Conclusion，
   统计每节限定词层级、数字密度、第一人称与被动密度，写入 `section_map`；
2. 限定强度守恒守卫：任何规则候选若跨 weak/moderate/strong 层级改动，一律丢弃；
   `preservation_audit` 逐类审计数字/引用/图表/限定/因果/否定/条件/量词；
3. 直译腔、可数/不可数、缩写与口语化规则扩充；语义判断候选仍只进
   `confirm_items`，不改写。

baseline 仍只做“确定性安全编辑”：标点与空格、拼写、冠词、主谓一致、时态、
单复数、术语统一、冗余/语域、直译腔。每条编辑写入 changes
（original/revised/type/reason/position），可逐条回查。

输出（供 contract.build_result 使用）：
{revised_text, changes, terminology_table, preservation_audit, section_map,
 evidence, confirm_items, style_notes, uncertainty, input_stats, sources, stats}

命令行自检：
  python3 baseline.py --work /app/work --case /input/case.json --output /app/work/baseline.json
"""

import argparse
import json
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import checks  # noqa: E402
import document  # noqa: E402
import preservation  # noqa: E402
import section_style  # noqa: E402

# ============================================================ 编辑记录

class Edit(object):
    """一处候选/已选修改。start/end 为原文段落内的字符偏移。"""

    __slots__ = ("start", "end", "original", "revised", "type", "reason",
                 "severity", "rule", "priority")

    def __init__(self, start, end, original, revised, type_, reason,
                 severity="error", rule="", priority=100):
        self.start = start
        self.end = end
        self.original = original
        self.revised = revised
        self.type = type_
        self.reason = reason
        self.severity = severity
        self.rule = rule
        self.priority = priority


def _emit(out, m, revised, type_, reason, severity="error", rule="", priority=100):
    """把一次正则匹配登记为候选编辑；改文与原文相同则跳过。"""
    original = m.group(0)
    if revised is None or revised == original:
        return
    out.append(Edit(m.start(), m.end(), original, revised, type_, reason,
                    severity, rule, priority))


def _match_case(original, replacement):
    """保留句首大写：In order to → To。"""
    if original[:1].isupper() and replacement[:1].islower():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _hard_tokens(text):
    """硬受保护 token（数字/引用/图表指向）签名；用于拒绝危险编辑。

    用归一化 key + 类别做签名：Fig.2 与 Fig. 2 视为同一图表指向（格式统一），
    而 23.5% 与 25.3% 的 key 不同，会被拒绝。
    """
    toks = checks.extract_protected(text)
    out = {}
    for key, info in toks.items():
        cls = info.get("class")
        if cls not in ("number", "citation", "fig_ref"):
            continue
        # 图表指向的句点只是格式（Table.1 / Fig.2），归一化时忽略
        out[key.replace(".", "") if cls == "fig_ref" else key] = cls
    return out


# ============================================================ 英文规则

# 常见拼写错误（只收确定性高的词；有争议/双拼写不收）
TYPOS = {
    "teh": "the", "adn": "and", "recieve": "receive", "recieved": "received",
    "seperate": "separate", "seperated": "separated", "occured": "occurred",
    "occuring": "occurring", "accomodate": "accommodate",
    "acheive": "achieve", "acheived": "achieved", "thier": "their",
    "alot": "a lot", "untill": "until", "wether": "whether",
    "writen": "written", "begining": "beginning", "comparision": "comparison",
    "experment": "experiment", "signficant": "significant",
    "signifcant": "significant", "reccomend": "recommend",
    "reccommend": "recommend", "enviroment": "environment",
    "goverment": "government", "publically": "publicly",
    "inital": "initial", "maintainance": "maintenance",
    "neccessary": "necessary", "posession": "possession",
    "prevelant": "prevalent", "sucess": "success", "sucessful": "successful",
    "tommorow": "tomorrow", "wierd": "weird", "withing": "within",
}

# 情态动词后的动词原形
MODAL_BASE = {
    "provides": "provide", "shows": "show", "indicates": "indicate",
    "suggests": "suggest", "demonstrates": "demonstrate",
    "confirms": "confirm", "implies": "imply", "reveals": "reveal",
    "represents": "represent", "results": "result", "performs": "perform",
    "contains": "contain", "requires": "require", "needs": "need",
    "uses": "use", "makes": "make", "gives": "give", "offers": "offer",
    "allows": "allow", "enables": "enable", "improves": "improve",
    "increases": "increase", "decreases": "decrease", "remains": "remain",
    "becomes": "become", "appears": "appear", "seems": "seem",
    "has": "have", "does": "do", "is": "be", "are": "be", "was": "be",
    "were": "be", "goes": "go", "works": "work", "helps": "help",
}

# have/has/had 后的过去分词
PARTICIPLE = {
    "indicates": "indicated", "shows": "shown", "suggests": "suggested",
    "demonstrates": "demonstrated", "confirms": "confirmed",
    "provides": "provided", "performs": "performed", "contains": "contained",
    "requires": "required", "needs": "needed", "uses": "used",
    "makes": "made", "gives": "given", "offers": "offered",
    "allows": "allowed", "enables": "enabled", "improves": "improved",
    "increases": "increased", "decreases": "decreased",
    "remains": "remained", "becomes": "become", "appears": "appeared",
    "seems": "seemed", "is": "been", "are": "been", "was": "been",
    "were": "been", "do": "done", "does": "done", "go": "gone",
    "goes": "gone", "works": "worked", "helps": "helped",
}

# 错误过去分词 → 正确过去分词
WRONG_PP = {
    "became": "become", "went": "gone", "saw": "seen", "took": "taken",
    "gave": "given", "wrote": "written", "began": "begun", "came": "come",
    "ran": "run", "did": "done", "knew": "known", "grew": "grown",
}

# 复数主语 + 单数谓语 → 复数谓语
PLURAL_SUBJECTS = (
    "results", "findings", "studies", "analyses", "methods", "experiments",
    "observations", "measurements", "samples", "cells", "genes", "patients",
    "authors", "researchers", "conclusions", "models", "approaches",
    "pipelines", "algorithms", "frameworks", "datasets", "cohorts",
    "participants", "subjects", "trials", "features", "clusters",
)

BASE_VERB = {
    "shows": "show", "indicates": "indicate", "suggests": "suggest",
    "demonstrates": "demonstrate", "confirms": "confirm",
    "provides": "provide", "performs": "perform", "contains": "contain",
    "requires": "require", "needs": "need", "uses": "use", "makes": "make",
    "gives": "give", "offers": "offer", "allows": "allow",
    "enables": "enable", "improves": "improve", "increases": "increase",
    "decreases": "decrease", "remains": "remain", "becomes": "become",
    "appears": "appear", "seems": "seem", "has": "have", "does": "do",
}

# 单数主语 + 动词原形 → 第三人称单数
SINGULAR_SUBJECTS = (
    "conclusion", "study", "analysis", "result", "finding", "method",
    "approach", "model", "system", "pipeline", "algorithm", "framework",
    "paper", "report", "article", "research", "work", "evidence", "dataset",
    "sample", "patient", "cell", "gene", "protein", "process", "procedure",
    "experiment", "observation", "measurement", "technique", "tool",
    "platform", "network", "score", "value", "rate", "ratio",
    "increase", "decrease", "improvement", "difference", "relationship",
    "association", "effect", "impact", "role", "mechanism", "hypothesis",
    "assumption", "limitation", "challenge", "problem", "task", "goal",
    "objective", "aim", "purpose", "model", "design", "strategy", "scheme",
)

THIRD_PERSON = {
    "need": "needs", "show": "shows", "indicate": "indicates",
    "suggest": "suggests", "demonstrate": "demonstrates",
    "confirm": "confirms", "provide": "provides", "perform": "performs",
    "contain": "contains", "require": "requires", "use": "uses",
    "make": "makes", "give": "gives", "offer": "offers", "allow": "allows",
    "enable": "enables", "improve": "improves", "increase": "increases",
    "decrease": "decreases", "remain": "remains", "become": "becomes",
    "appear": "appears", "seem": "seems", "have": "has", "do": "does",
    # v3 扩充：论文高频谓语（主语为单数学术名词时）
    "support": "supports", "report": "reports", "reveal": "reveals",
    "fail": "fails", "depend": "depends", "rely": "relies",
    "consist": "consists", "occur": "occurs", "exist": "exists",
    "differ": "differs", "contribute": "contributes", "lead": "leads",
    "cause": "causes", "affect": "affects", "predict": "predicts",
    "represent": "represents", "include": "includes", "achieve": "achieves",
    "outperform": "outperforms", "validate": "validates",
    "highlight": "highlights", "emphasize": "emphasizes",
    "examine": "examines", "evaluate": "evaluates", "assess": "assesses",
    "identify": "identifies", "describe": "describes",
    "discuss": "discusses", "propose": "proposes", "present": "presents",
    "obtain": "obtains", "yield": "yields", "satisfy": "satisfies",
    "underlie": "underlies",
}

# a + 元音字母但实际读辅音的词（不加 n）
A_EXCEPT = {
    "one", "once", "ones", "unique", "uniquely", "uniform", "uniformly",
    "union", "unions", "unit", "units", "united", "universal",
    "universally", "university", "universities", "user", "users",
    "useful", "usefully", "usual", "usually", "utility", "utilities",
    "utensil", "utensils", "european", "europeans", "eukaryote",
    "eukaryotes", "eukaryotic", "ubiquitous", "ewe", "ewes", "u",
    "priori", "posteriori",
}
# u 开头但读元音、需要 an 的常见词（仅白名单，避免 a unilateral → an unilateral）
U_AN_PREFIXES = (
    "umbrella", "uncle", "under", "understand", "unexpected", "unfair",
    "unfortunately", "unknown", "unlikely", "unusual", "update", "urgent",
    "urban", "ultimate", "unable", "unavailable", "uncertain", "unclear",
    "undoubtedly", "unemployed", "unemployment", "unintended",
    "unprecedented", "unstable", "uterus",
)
# an + 辅音字母但实际读元音的词（保留 an）
AN_EXCEPT = {
    "hour", "hours", "hourly", "honest", "honestly", "honesty", "honor",
    "honors", "honorable", "honour", "honours", "honourable", "heir",
    "heirs", "herb", "herbs", "historic", "historical", "historian",
}
# an + 元音字母但读辅音的词（改为 a）
AN_TO_A = {
    "user", "users", "unique", "uniform", "union", "unit", "units",
    "united", "universal", "university", "universities", "usual",
    "usually", "utility", "one", "once", "european", "eukaryote",
    "eukaryotic",
}

# 数词后的可数名词复数
COUNT_NOUNS = {
    "method": "methods", "approach": "approaches", "model": "models",
    "sample": "samples", "patient": "patients", "cell": "cells",
    "gene": "genes", "study": "studies", "experiment": "experiments",
    "dataset": "datasets", "cohort": "cohorts", "case": "cases",
    "group": "groups", "parameter": "parameters", "feature": "features",
    "cluster": "clusters", "replicate": "replicates", "batch": "batches",
    "condition": "conditions", "treatment": "treatments",
    "protein": "proteins", "variant": "variants", "sequence": "sequences",
    "read": "reads", "participant": "participants", "subject": "subjects",
    "trial": "trials", "site": "sites", "analysis": "analyses",
    "hypothesis": "hypotheses", "category": "categories",
    "class": "classes", "type": "types", "species": "species",
    "phenomenon": "phenomena", "criterion": "criteria",
}
NUMBER_WORDS = {
    "zero": 0, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12,
}

# 不可数名词误加复数
UNCOUNTABLE = {
    "evidences": "evidence", "informations": "information",
    "knowledges": "knowledge", "advices": "advice",
    "equipments": "equipment", "softwares": "software",
    "hardwares": "hardware", "feedbacks": "feedback",
}


def _verbs_pattern(mapping):
    return "|".join(sorted((re.escape(k) for k in mapping), key=len, reverse=True))


def rule_punct_space_before(text):
    out = []
    for m in re.finditer(r"[ \t]+([,.;:!?])", text):
        _emit(out, m, m.group(1), "punctuation", "英文标点前不应有空格",
              "style", "punct_space_before", 10)
    for m in re.finditer(r"[ \t]+([，。；：！？、])", text):
        _emit(out, m, m.group(1), "punctuation", "中文标点前不应有空格",
              "style", "punct_space_before_zh", 10)
    return out


def rule_punct_space_after(text):
    out = []
    # 逗号/分号/冒号后缺空格；排除 1,000 与 10:30 这类数字连写
    for m in re.finditer(r"([,;:])(?=[A-Za-z0-9])", text):
        before = text[m.start() - 1] if m.start() > 0 else ""
        after = text[m.end()] if m.end() < len(text) else ""
        if before.isdigit() and after.isdigit():
            continue
        _emit(out, m, m.group(1) + " ", "punctuation", "英文标点后应有空格",
              "style", "punct_space_after", 10)
    return out


def rule_dup_punct(text):
    out = []
    for m in re.finditer(r"([,;:])\1+", text):
        _emit(out, m, m.group(1), "punctuation", "重复英文标点合并",
              "style", "dup_punct", 10)
    for m in re.finditer(r"([，。；：！？、])\1+", text):
        _emit(out, m, m.group(1), "punctuation", "重复中文标点合并",
              "style", "dup_punct_zh", 10)
    return out


DUP_FUNC_WORDS = ("the", "a", "an", "of", "to", "in", "on", "at", "for",
                  "with", "and", "or", "is", "are", "was", "were", "be",
                  "been", "it", "this", "these", "those")


def rule_dup_word(text):
    out = []
    rx = re.compile(r"\b(" + "|".join(DUP_FUNC_WORDS) + r")\s+\1\b", re.I)
    for m in rx.finditer(text):
        _emit(out, m, m.group(1), "redundancy", "重复功能词合并",
              "error", "dup_word", 20)
    return out


def rule_typos(text):
    out = []
    rx = re.compile(r"\b(" + "|".join(sorted((re.escape(k) for k in TYPOS),
                                             key=len, reverse=True)) + r")\b",
                    re.I)
    for m in rx.finditer(text):
        word = TYPOS[m.group(1).lower()]
        if m.group(0)[:1].isupper() or m.start() == 0:
            word = word[0].upper() + word[1:]
        _emit(out, m, word, "spelling",
              "拼写错误：%s → %s" % (m.group(0), word),
              "error", "typo", 25)
    return out


def rule_phrases(text):
    out = []
    # 多词冗余/搭配（语义不变，逐条可解释）
    pairs = [
        (r"\bin order to\b", "to", "wordiness", "in order to 冗余，改为 to",
         "in_order_to"),
        (r"\bdue to the fact that\b", "because", "wordiness",
         "due to the fact that 冗余，改为 because", "due_to_fact"),
        (r"\bin spite of the fact that\b", "although", "wordiness",
         "in spite of the fact that 冗余，改为 although", "in_spite_fact"),
        (r"\bat this point in time\b", "now", "wordiness",
         "at this point in time 冗余，改为 now", "at_this_point"),
        (r"\bin the event that\b", "if", "wordiness",
         "in the event that 冗余，改为 if", "in_event_that"),
        (r"\bhas the ability to\b", "can", "wordiness",
         "has the ability to 冗余，改为 can", "has_ability"),
        (r"\bis able to\b", "can", "wordiness", "is able to 冗余，改为 can",
         "is_able_to"),
        (r"\bmake use of\b", "use", "wordiness", "make use of 冗余，改为 use",
         "make_use_of"),
        (r"\ba large number of\b", "many", "wordiness",
         "a large number of 冗余，改为 many", "large_number"),
        (r"\bstatistical significant\b", "statistically significant",
         "grammar", "修饰形容词 significant 应使用副词 statistically",
         "statistical_significant"),
        (r"\bsignificantly (difference|differences|correlation|association|"
         r"effect|effects|improvement|reduction)\b", r"significant \1",
         "grammar", "修饰名词应使用形容词 significant", "significantly_noun"),
        (r"\bcomprises of\b", "comprises", "grammar",
         "comprise 为及物动词，不接 of（或改用 consists of）", "comprises_of"),
        (r"\bis composed by\b", "is composed of", "preposition",
         "表示组成应用 be composed of", "composed_by"),
    ]
    for pat, rep, typ, reason, rule_id in pairs:
        rx = re.compile(pat, re.I)
        for m in rx.finditer(text):
            expanded = m.expand(rep) if "\\" in rep else rep
            revised = _match_case(m.group(0), expanded)
            if m.start() == 0 and revised[:1].islower():
                revised = revised[0].upper() + revised[1:]
            _emit(out, m, revised, typ, reason, "style", rule_id, 8)
    # 搭配：was consist with → was consistent with
    rx = re.compile(r"\b(is|are|was|were|be|been)\s+consist\s+with\b", re.I)
    for m in rx.finditer(text):
        _emit(out, m, m.group(1) + " consistent with", "collocation",
              "consist 为动词，be 动词后应使用形容词 consistent",
              "error", "consist_with", 12)
    rx = re.compile(r"\b(is|are|was|were)\s+consisted\s+of\b", re.I)
    for m in rx.finditer(text):
        _emit(out, m, "consisted of", "grammar",
              "be consisted of 应为主动形式 consisted of",
              "error", "be_consisted_of", 12)
    # et al / e.g / i.e 缺句点
    rx = re.compile(r"\bet al(?=\s+[A-Z(])")
    for m in rx.finditer(text):
        _emit(out, m, "et al.", "punctuation", "et al. 缺少缩写句点",
              "style", "et_al_period", 15)
    for pat, rep, reason in ((r"\be\.g(?=[\s,;])", "e.g.", "e.g. 缺少句点"),
                             (r"\bi\.e(?=[\s,;])", "i.e.", "i.e. 缺少句点")):
        rx = re.compile(pat)
        for m in rx.finditer(text):
            _emit(out, m, rep, "punctuation", reason, "style",
                  "latin_abbrev_period", 15)
    # 句首逻辑连接词后缺逗号：However the → However, the
    rx = re.compile(
        r"\b(However|Therefore|Moreover|Furthermore|Additionally|"
        r"Consequently|Nevertheless|Nonetheless|Thus|Hence)\s+"
        r"(?=(?:the|this|these|those|it|we|they|there|a|an|our|its|their|"
        r"such|most|many|some)\b)", re.I)
    for m in rx.finditer(text):
        _emit(out, m, m.group(1) + ", ", "punctuation",
              "逻辑连接词后应有逗号", "style", "connective_comma", 12)
    return out


# ---------------------------------------------------------------- v3 规则
# 直译腔/搭配/可数性：只收语义不变、可逐条解释的写法；有争议的表达只进
# confirm_items，不自动改。

COUNT_NOUNS_V3 = (
    "studies", "patients", "samples", "cells", "cases", "participants",
    "methods", "papers", "experiments", "genes", "datasets", "subjects",
    "trials", "models", "features", "variables", "observations",
)
UNCOUNT_NOUNS_V3 = (
    "evidence", "information", "research", "equipment", "software",
    "literature", "knowledge", "advice", "feedback", "hardware",
)

# 缩写展开（学术正式语体；引号内的原文不改）
CONTRACTIONS = [
    (r"\bit's been\b", "it has been"),
    (r"\bit's\b", "it is"),
    (r"\bthere's been\b", "there has been"),
    (r"\bthere's\b", "there is"),
    (r"\bthat's\b", "that is"),
    (r"\bwhat's\b", "what is"),
    (r"\bwe've\b", "we have"),
    (r"\bwe're\b", "we are"),
    (r"\bwe'll\b", "we will"),
    (r"\bthey've\b", "they have"),
    (r"\bthey're\b", "they are"),
    (r"\bI'm\b", "I am"),
    (r"\bI've\b", "I have"),
    (r"\bcan't\b", "cannot"),
    (r"\bwon't\b", "will not"),
    (r"\bshan't\b", "shall not"),
    (r"\bdon't\b", "do not"),
    (r"\bdoesn't\b", "does not"),
    (r"\bdidn't\b", "did not"),
    (r"\bisn't\b", "is not"),
    (r"\baren't\b", "are not"),
    (r"\bwasn't\b", "was not"),
    (r"\bweren't\b", "were not"),
    (r"\bhasn't\b", "has not"),
    (r"\bhaven't\b", "have not"),
    (r"\bhadn't\b", "had not"),
    (r"\bcouldn't\b", "could not"),
    (r"\bshouldn't\b", "should not"),
    (r"\bwouldn't\b", "would not"),
    (r"\bmustn't\b", "must not"),
    (r"\blet's\b", "let us"),
]

_CONTRACTION_CANON = [(re.compile(p, re.I), r) for p, r in CONTRACTIONS]


def _canonicalize_contractions(text):
    for rx, rep in _CONTRACTION_CANON:
        text = rx.sub(rep, text)
    return text


def _inside_quotes(text, pos):
    """双引号/中文引号内视为直接引语，不做缩写展开。"""
    prefix = text[:pos]
    if prefix.count('"') % 2 == 1:
        return True
    if prefix.count("“") > prefix.count("”"):
        return True
    return False


def _strength_signature(text):
    c = section_style.strength_counts(text)
    return (c["weak"], c["moderate"], c["strong"])


def _logic_signature(text):
    """因果/否定/条件标记的类别计数（同义替换不改变计数，删/加会改变）。

    中文片段不参与该守卫：中文连接词的同义替换（关系/关联）会被正则误判为
    新增因果标记；中文规则改动仍由 checks.py 的 conservation 逐条核对。
    """
    if re.search(r"[一-鿿]", text):
        return (0, 0, 0)
    text = _canonicalize_contractions(text)
    # “the reason is because/that”统一视为一个因果标记，允许语法修正
    text = re.sub(r"\bthe reason is (?:because|that)\b", "because", text,
                  flags=re.I)
    out = []
    for cls in ("causal", "negation", "conditional"):
        pat = checks.PROTECTED_PATTERNS.get(cls)
        if not pat:
            out.append(0)
            continue
        out.append(len(re.findall(pat, text, re.I)))
    return tuple(out)


def rule_contractions(text):
    out = []
    for rx, rep in _CONTRACTION_CANON:
        for m in rx.finditer(text):
            if _inside_quotes(text, m.start()):
                continue
            revised = _match_case(m.group(0), rep)
            _emit(out, m, revised, "tone",
                  "口语缩写改为学术正式语体：%s → %s"
                  % (m.group(0), revised), "style",
                  "contraction", 9)
    return out


def rule_v3_phrases(text):
    out = []
    pairs = [
        # 直译腔/冗余（语义不变）
        (r"\bIn the aspect of\b", "Regarding", "chinglish",
         "“In the aspect of”为直译腔，改为 Regarding", "in_aspect_of", 8),
        (r"\bIt is worth being pointed out that\b", "It is worth noting that",
         "chinglish", "直译腔“worth being pointed out”改为 worth noting",
         "worth_being_pointed", 8),
        (r"\bthe reason is because\b", "the reason is that", "grammar",
         "the reason is because 结构重复，改为 the reason is that",
         "reason_is_because", 10),
        (r"\bIn our knowledge\b", "To our knowledge", "chinglish",
         "固定表达应为 To our knowledge", "in_our_knowledge", 8),
        (r"\bprovide a description of\b", "describe", "wordiness",
         "冗余名词化 provide a description of → describe",
         "provide_description", 6),
        (r"\bmake a contribution to\b", "contribute to", "wordiness",
         "冗余名词化 make a contribution to → contribute to",
         "make_contribution", 6),
        (r"\bas compared to\b", "compared with", "wordiness",
         "as compared to 冗余，改为 compared with", "as_compared_to", 8),
        (r"\bin comparison to\b", "compared with", "preposition",
         "in comparison to 改为更常见的 compared with",
         "in_comparison_to", 8),
        (r"\bdifferent than\b", "different from", "preposition",
         "学术书面语用 different from", "different_than", 9),
        (r"\b(have|has|had)\s+an?\s+affect\s+on\b", r"\1 an effect on",
         "word_choice", "名词应为 effect：have an effect on",
         "affect_noun", 9),
        (r"\bthe affect of\b", "the effect of", "word_choice",
         "名词应为 effect：the effect of", "affect_of", 9),
        (r"\bcan be able to\b", "can", "redundancy",
         "can 与 be able to 语义重复，保留 can", "can_be_able", 6),
        (r"\bmost of (studies|patients|cells|samples|cases|participants)\b",
         r"most \1", "grammar",
         "most of + 复数名词缺定冠词时改为 most + 名词", "most_of_plural", 8),
        (r"\bin despite of\b", "despite", "preposition",
         "in despite of 冗余，改为 despite", "in_despite_of", 5),
        (r"\bdespite of\b", "despite", "preposition",
         "despite of 改为 despite", "despite_of", 10),
        # more and more：形容词/副词与可数名词分开处理，避免生成
        # “increasingly studies”这类不合法搭配
        (r"\bmore and more (important|common|popular|complex|difficult|"
         r"expensive|frequent|reliant|dependent|challenging)\b",
         r"increasingly \1", "chinglish",
         "more and more + 形容词改为 increasingly + 形容词",
         "more_and_more_adj", 7),
        (r"\bmore and more (studies|researchers|papers|methods|tools|"
         r"datasets|experiments)\b", r"an increasing number of \1",
         "chinglish", "more and more + 可数复数改为 an increasing number of",
         "more_and_more_noun", 7),
    ]
    for pat, rep, typ, reason, rule_id, prio in pairs:
        rx = re.compile(pat, re.I)
        for m in rx.finditer(text):
            expanded = m.expand(rep) if "\\" in rep else rep
            revised = _match_case(m.group(0), expanded)
            if m.start() == 0 and revised[:1].islower():
                revised = revised[0].upper() + revised[1:]
            _emit(out, m, revised, typ, reason, "style", rule_id, prio)
    return out


def rule_v3_countability(text):
    out = []
    # amount of + 可数复数 → number of
    rx = re.compile(
        r"\b(a large |a small |a significant |an? |the )?amount of\s+"
        r"(%s)\b" % "|".join(COUNT_NOUNS_V3), re.I)
    for m in rx.finditer(text):
        prefix = m.group(1) or ""
        revised = prefix + "number of " + m.group(2)
        _emit(out, m, revised, "word_choice",
              "可数复数名词用 number of，不用 amount of", "style",
              "amount_count", 7)
    # much + 可数复数 → many
    rx = re.compile(r"\bmuch\s+(%s)\b" % "|".join(COUNT_NOUNS_V3), re.I)
    for m in rx.finditer(text):
        _emit(out, m, "many " + m.group(1), "grammar",
              "可数复数名词用 many，不用 much", "error",
              "much_count", 8)
    # many + 不可数 → much
    rx = re.compile(r"\bmany\s+(%s)\b" % "|".join(UNCOUNT_NOUNS_V3), re.I)
    for m in rx.finditer(text):
        _emit(out, m, "much " + m.group(1), "grammar",
              "不可数名词用 much，不用 many", "error",
              "many_uncount", 8)
    # 不规则单复数/易错复数
    pairs = [
        (r"\ba\s+criteria\b", "a criterion", "criterion 为单数，criteria 为复数"),
        (r"\ban\s+criteria\b", "a criterion", "criterion 为单数，criteria 为复数"),
        (r"\ba\s+phenomena\b", "a phenomenon", "phenomenon 为单数，phenomena 为复数"),
        (r"\ban\s+phenomena\b", "a phenomenon", "phenomenon 为单数，phenomena 为复数"),
        (r"\bone\s+criteria\b", "one criterion", "one 后接单数 criterion"),
        (r"\bone\s+phenomena\b", "one phenomenon", "one 后接单数 phenomenon"),
        (r"\bthis\s+criteria\b", "this criterion", "this 后接单数 criterion"),
        (r"\bthis\s+phenomena\b", "this phenomenon", "this 后接单数 phenomenon"),
        (r"\bthese\s+phenomenon\b", "these phenomena", "these 后接复数 phenomena"),
    ]
    for pat, rep, reason in pairs:
        rx = re.compile(pat, re.I)
        for m in rx.finditer(text):
            _emit(out, m, _match_case(m.group(0), rep), "singular_plural",
                  reason, "error", "irregular_plural", 9)
    # be + depend/rely on（误把动词当形容词）
    for pat, rep, reason in (
            (r"\b(is|was)\s+depend\s+on\b", r"depends on",
             "depend 为动词，主语单数用 depends on"),
            (r"\b(are|were)\s+depend\s+on\b", r"depend on",
             "depend 为动词，主语复数用 depend on"),
            (r"\b(is|was)\s+rely\s+on\b", r"relies on",
             "rely 为动词，主语单数用 relies on"),
            (r"\b(are|were)\s+rely\s+on\b", r"rely on",
             "rely 为动词，主语复数用 rely on")):
        rx = re.compile(pat, re.I)
        for m in rx.finditer(text):
            _emit(out, m, rep, "grammar", reason, "error", "be_verb_on", 9)
    return out


def rule_fig_format(text):
    out = []
    rx = re.compile(r"\b(Fig|Figs)\.?\s*(\d+[A-Za-z]?)\b")
    for m in rx.finditer(text):
        _emit(out, m, m.group(1) + ". " + m.group(2), "format",
              "图编号格式统一为 Fig. + 空格 + 编号",
              "style", "fig_format", 15)
    rx = re.compile(r"\bTable\.\s*(\d+[A-Za-z]?)\b")
    for m in rx.finditer(text):
        _emit(out, m, "Table " + m.group(1), "format",
              "Table 后不应加句点", "style", "table_format", 15)
    rx = re.compile(r"(图|表)\s+(\d+[A-Za-z]?)")
    for m in rx.finditer(text):
        _emit(out, m, m.group(1) + m.group(2), "format",
              "中文图表编号与数字之间不留空格", "style", "fig_format_zh", 15)
    return out


# 动词原形 → 过去分词（用于“主语 + have/has + 动词”的复合修正）
BASE_TO_PP = {
    "indicate": "indicated", "show": "shown", "suggest": "suggested",
    "demonstrate": "demonstrated", "confirm": "confirmed",
    "provide": "provided", "perform": "performed", "contain": "contained",
    "require": "required", "need": "needed", "use": "used", "make": "made",
    "give": "given", "offer": "offered", "allow": "allowed",
    "enable": "enabled", "improve": "improved", "increase": "increased",
    "decrease": "decreased", "remain": "remained", "become": "become",
    "appear": "appeared", "seem": "seemed", "do": "done", "go": "gone",
}
PP_FORMS = set(PARTICIPLE.values()) | set(BASE_TO_PP.values())


_PREP_TAIL = re.compile(
    r"\b(?:of|with|by|in|on|for|from|to|using|via|through|under|across|"
    r"between|among|within|without)\s+"
    r"(?:(?:the|a|an|this|these|those|our|their|its|all|each|every|some|"
    r"many|most)\s+)?$", re.I)


def _preceded_by_prep(text, start):
    """名词前是否是介词短语（of this study 等）。

    “the results of this study suggest”里 study 不是主语，不能改成
    study suggests；保守跳过，避免把正确的复数谓语改错。
    """
    return bool(_PREP_TAIL.search(text[:start]))


def rule_subject_have_verb(text):
    """主语 + have/has + 动词：同时修正助动词与过去分词。

    避免 singular_subject（study have→has）与 perfect_participle
    （have indicates→indicated）各改一半、产生 “study has indicates”。
    """
    out = []
    subjects = tuple(dict.fromkeys(PLURAL_SUBJECTS + SINGULAR_SUBJECTS))
    verb_forms = (set(PARTICIPLE) | set(THIRD_PERSON) | set(THIRD_PERSON.values())
                  | PP_FORMS | set(BASE_TO_PP))
    rx = re.compile(r"\b(" + "|".join(subjects) + r")\s+(have|has|had)\s+("
                    + "|".join(sorted((re.escape(v) for v in verb_forms),
                                      key=len, reverse=True)) + r")\b", re.I)
    for m in rx.finditer(text):
        if _preceded_by_prep(text, m.start()):
            continue
        subj = m.group(1)
        aux = m.group(2).lower()
        verb = m.group(3).lower()
        plural = subj.lower() in PLURAL_SUBJECTS
        if aux == "had":
            new_aux = "had"
        else:
            new_aux = "have" if plural else "has"
        if verb in PP_FORMS:
            new_verb = verb
        elif verb in PARTICIPLE:
            new_verb = PARTICIPLE[verb]
        elif verb in BASE_TO_PP:
            new_verb = BASE_TO_PP[verb]
        else:
            continue
        _emit(out, m, subj + " " + new_aux + " " + new_verb, "agreement",
              "主语 %s 为%s，完成时结构应为 %s + 过去分词 %s"
              % (subj, "复数" if plural else "单数", new_aux, new_verb),
              "error", "subject_have_verb", 20)
    return out


def rule_modal_base(text):
    out = []
    rx = re.compile(r"\b(can|could|may|might|must|shall|should|will|would)"
                    r"\s+(" + _verbs_pattern(MODAL_BASE) + r")\b", re.I)
    for m in rx.finditer(text):
        base = MODAL_BASE[m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + base, "agreement",
              "情态动词 %s 后应接动词原形 %s" % (m.group(1), base),
              "error", "modal_base", 30)
    return out


def rule_perfect_participle(text):
    out = []
    rx = re.compile(r"\b(have|has|had)\s+(" + _verbs_pattern(PARTICIPLE) + r")\b",
                    re.I)
    for m in rx.finditer(text):
        pp = PARTICIPLE[m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + pp, "tense",
              "have/has/had 后应使用过去分词 %s" % pp,
              "error", "perfect_participle", 30)
    rx = re.compile(r"\b(have|has|had)\s+(" + _verbs_pattern(WRONG_PP) + r")\b",
                    re.I)
    for m in rx.finditer(text):
        pp = WRONG_PP[m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + pp, "tense",
              "have/has/had 后应使用过去分词 %s" % pp,
              "error", "wrong_participle", 30)
    return out


def rule_plural_subject(text):
    out = []
    rx = re.compile(r"\b(" + "|".join(PLURAL_SUBJECTS) + r")\s+("
                    + _verbs_pattern(BASE_VERB) + r")\b", re.I)
    for m in rx.finditer(text):
        base = BASE_VERB[m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + base, "agreement",
              "主语 %s 为复数，谓语应为 %s" % (m.group(1), base),
              "error", "plural_subject", 40)
    return out


def rule_singular_subject(text):
    out = []
    rx = re.compile(r"\b(" + "|".join(SINGULAR_SUBJECTS) + r")\s+("
                    + _verbs_pattern(THIRD_PERSON) + r")\b", re.I)
    for m in rx.finditer(text):
        if _preceded_by_prep(text, m.start()):
            continue
        third = THIRD_PERSON[m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + third, "agreement",
              "主语 %s 为单数，谓语应为第三人称单数 %s"
              % (m.group(1), third), "error", "singular_subject", 40)
    return out


def rule_be_agreement(text):
    out = []
    # 复数主语 + was/is/has → were/are/have
    to_plural = {"was": "were", "is": "are", "has": "have"}
    # 数量/集合短语的真正主语是 of 前的 head noun（number/variety/…），
    # 不能因为 of 后名词是复数就把 was 改成 were。
    head_of = re.compile(
        r"\b(?:number|variety|range|set|series|total|percentage|proportion|"
        r"majority|minority|group|collection|pair|one|use|analysis|"
        r"combination|subset|selection|list|type|kind)\s+of\s+"
        r"(?:the\s+)?(?:\d+\s+)?$", re.I)
    rx = re.compile(r"\b(" + "|".join(PLURAL_SUBJECTS) + r")\s+("
                    + "|".join(to_plural) + r")\b", re.I)
    for m in rx.finditer(text):
        if head_of.search(text[:m.start()]):
            continue
        rep = to_plural[m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + rep, "agreement",
              "主语 %s 为复数，be/have 应为 %s" % (m.group(1), rep),
              "error", "be_plural_subject", 40)
    # 单数主语 + are/were/have → is/was/has
    to_singular = {"are": "is", "were": "was", "have": "has"}
    rx = re.compile(r"\b(" + "|".join(SINGULAR_SUBJECTS) + r")\s+("
                    + "|".join(to_singular) + r")\b", re.I)
    for m in rx.finditer(text):
        if _preceded_by_prep(text, m.start()):
            continue
        rep = to_singular[m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + rep, "agreement",
              "主语 %s 为单数，be/have 应为 %s" % (m.group(1), rep),
              "error", "be_singular_subject", 40)
    return out


def rule_pronoun_agreement(text):
    """代词与谓语一致：we/they/you + 单数谓语；he/she/it + 原形谓语。"""
    out = []
    base = {"provides": "provide", "shows": "show", "indicates": "indicate",
            "suggests": "suggest", "demonstrates": "demonstrate",
            "confirms": "confirm", "performs": "perform",
            "contains": "contain", "requires": "require", "needs": "need",
            "uses": "use", "makes": "make", "gives": "give",
            "offers": "offer", "allows": "allow", "enables": "enable",
            "improves": "improve", "increases": "increase",
            "decreases": "decrease", "remains": "remain",
            "becomes": "become", "appears": "appear", "seems": "seem",
            "has": "have", "does": "do", "is": "are", "was": "were"}
    rx = re.compile(r"\b(we|they|you)\s+(" + _verbs_pattern(base) + r")\b",
                    re.I)
    for m in rx.finditer(text):
        rep = base[m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + rep, "agreement",
              "主语 %s 为复数，谓语应为 %s" % (m.group(1), rep),
              "error", "pronoun_plural", 40)
    third = {"need": "needs", "show": "shows", "indicate": "indicates",
             "suggest": "suggests", "demonstrate": "demonstrates",
             "confirm": "confirms", "provide": "provides",
             "perform": "performs", "contain": "contains",
             "require": "requires", "use": "uses", "make": "makes",
             "give": "gives", "offer": "offers", "allow": "allows",
             "enable": "enables", "improve": "improves",
             "increase": "increases", "decrease": "decreases",
             "remain": "remains", "become": "becomes",
             "appear": "appears", "seem": "seems", "have": "has",
             "do": "does", "are": "is"}
    rx = re.compile(r"\b(he|she|it)\s+(" + _verbs_pattern(third) + r")\b",
                    re.I)
    for m in rx.finditer(text):
        rep = third[m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + rep, "agreement",
              "主语 %s 为单数，谓语应为 %s" % (m.group(1), rep),
              "error", "pronoun_singular", 40)
    # I 的特殊形式（不处理 were，保留虚拟语气 if I were）
    rx = re.compile(r"\b(I)\s+(is|are|has|does)\b")
    for m in rx.finditer(text):
        rep = {"is": "am", "are": "am", "has": "have", "does": "do"}[
            m.group(2).lower()]
        _emit(out, m, m.group(1) + " " + rep, "agreement",
              "主语 I 的谓语应为 %s" % rep, "error", "pronoun_i", 40)
    return out


def rule_there_be(text):
    out = []
    many = ("many", "several", "numerous", "two", "three", "four", "five",
            "six", "seven", "eight", "nine", "ten", "a number of",
            "a variety of", "a range of")
    rx = re.compile(r"\bThere is\s+(" + "|".join(many) + r")\b", re.I)
    for m in rx.finditer(text):
        there = "There" if m.group(0)[:1].isupper() else "there"
        _emit(out, m, there + " are " + m.group(1), "agreement",
              "There be 句型应与后接复数名词一致：There are %s" % m.group(1),
              "error", "there_is_plural", 35)
    rx = re.compile(r"\bThere are\s+(a|an|one|each|every)\b(?!\s+(?:number|"
                    r"variety|range|series|set|total|majority|minority|"
                    r"group|pair|few|lot|couple)\b)", re.I)
    for m in rx.finditer(text):
        there = "There" if m.group(0)[:1].isupper() else "there"
        _emit(out, m, there + " is " + m.group(1), "agreement",
              "There be 句型应与后接单数名词一致：There is %s" % m.group(1),
              "error", "there_are_singular", 35)
    return out


QUANT_PLURAL = ("a number of", "the majority of", "a majority of",
                "a variety of", "a range of", "one of", "each of",
                "many of", "most of", "some of", "none of")


def rule_quantifier_plural(text):
    out = []
    rx = re.compile(r"\b(" + "|".join(sorted(QUANT_PLURAL, key=len,
                                            reverse=True)) + r")\s+"
                    r"(the\s+)?("
                    + "|".join(sorted(COUNT_NOUNS, key=len, reverse=True))
                    + r")\b", re.I)
    for m in rx.finditer(text):
        noun = m.group(3)
        plural = COUNT_NOUNS[noun.lower()]
        if noun[:1].isupper():
            plural = plural[0].upper() + plural[1:]
        article = m.group(2) or ""
        _emit(out, m, m.group(1) + " " + article + plural, "singular_plural",
              "量词短语 %s 后应接复数名词 %s" % (m.group(1), plural),
              "error", "quantifier_plural", 26)
    return out


def rule_less_fewer(text):
    out = []
    count_plural = ("samples", "patients", "cells", "genes", "studies",
                    "methods", "participants", "subjects", "cases", "events",
                    "features", "reads", "variants", "individuals", "trials",
                    "experiments", "models")
    rx = re.compile(r"\bless\s+(" + "|".join(count_plural) + r")\b", re.I)
    for m in rx.finditer(text):
        _emit(out, m, "fewer " + m.group(1), "grammar",
              "可数复数名词前应用 fewer 而不是 less",
              "error", "less_fewer", 20)
    return out


def rule_pvalue_format(text):
    out = []
    rx = re.compile(r"\b(p|P)\s*([=<>])\s*(\d)")
    for m in rx.finditer(text):
        _emit(out, m, m.group(1) + " " + m.group(2) + " " + m.group(3),
              "typography", "统计量 p 与运算符/数值之间应有空格",
              "style", "pvalue_format", 15)
    return out


def rule_demonstrative(text):
    out = []
    plural = ("findings", "results", "studies", "methods", "experiments",
              "observations", "analyses", "conclusions", "authors", "cells",
              "genes", "patients", "samples", "models", "approaches",
              "limitations", "features")
    rx = re.compile(r"\bThis\s+(" + "|".join(plural) + r")\b", re.I)
    for m in rx.finditer(text):
        _emit(out, m, "These " + m.group(1), "agreement",
              "指示词 This 与复数名词 %s 数不一致" % m.group(1),
              "error", "demonstrative_this", 25)
    singular = ("finding", "result", "study", "method", "experiment",
                "observation", "analysis", "conclusion", "author", "cell",
                "gene", "patient", "sample", "model", "approach",
                "limitation", "feature")
    rx = re.compile(r"\bThese\s+(" + "|".join(singular) + r")\b", re.I)
    for m in rx.finditer(text):
        _emit(out, m, "This " + m.group(1), "agreement",
              "指示词 These 与单数名词 %s 数不一致" % m.group(1),
              "error", "demonstrative_these", 25)
    return out


def rule_article(text):
    out = []
    # a → an（a/e/i/o 开头，或 u 开头且在元音白名单中；排除读辅音词与大写缩写）
    rx = re.compile(r"\b(a)\s+([aeiou][A-Za-z\-]*)\b", re.I)
    for m in rx.finditer(text):
        word = m.group(2)
        low = word.lower()
        if low in A_EXCEPT or low.startswith("eu"):
            continue
        if low[:1] == "u" and not low.startswith(U_AN_PREFIXES):
            continue
        if any(ch.isupper() for ch in word):
            continue
        prefix = ("An" if (m.group(1)[:1].isupper() or m.start() == 0)
                  else "an")
        _emit(out, m, prefix + " " + word, "article",
              "冠词应与后接词首音一致：a %s → an %s" % (word, word),
              "error", "article_a_an", 22)
    # a + 全大写缩写（读元音字母音）→ an
    rx = re.compile(r"\b(a)\s+([A-Z][A-Z0-9\-]{1,})\b")
    for m in rx.finditer(text):
        acro = m.group(2)
        if acro[0] in "AEFHILMNORSX":
            prefix = ("An" if (m.group(1)[:1].isupper() or m.start() == 0)
                      else "an")
            _emit(out, m, prefix + " " + acro, "article",
                  "缩写 %s 首字母读元音，冠词用 an" % acro,
                  "error", "article_a_an_acronym", 22)
    # an → a（辅音字母开头，排除 h 不发音词与驼峰缩写）
    rx = re.compile(r"\b(an)\s+([bcdfgjklmnpqrstvwxyz][A-Za-z\-]*)\b", re.I)
    for m in rx.finditer(text):
        word = m.group(2)
        low = word.lower()
        if low in AN_EXCEPT:
            continue
        if any(ch.isupper() for ch in word):
            continue
        prefix = ("A" if (m.group(1)[:1].isupper() or m.start() == 0)
                  else "a")
        _emit(out, m, prefix + " " + word, "article",
              "冠词应与后接词首音一致：an %s → a %s" % (word, word),
              "error", "article_an_a", 22)
    # an + 读辅音的元音词
    rx = re.compile(r"\b(an)\s+(" + "|".join(sorted(AN_TO_A)) + r")\b", re.I)
    for m in rx.finditer(text):
        prefix = ("A" if (m.group(1)[:1].isupper() or m.start() == 0)
                  else "a")
        _emit(out, m, prefix + " " + m.group(2), "article",
              "冠词应与后接词首音一致：an %s → a %s"
              % (m.group(2), m.group(2)), "error", "article_an_a_u", 22)
    return out


def rule_number_plural(text):
    out = []
    rx = re.compile(r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|"
                    r"twelve|zero|\d{1,4})\s+("
                    + "|".join(sorted(COUNT_NOUNS, key=len, reverse=True))
                    + r")\b", re.I)
    for m in rx.finditer(text):
        num = m.group(1)
        if num.isdigit():
            value = int(num)
        else:
            value = NUMBER_WORDS.get(num.lower())
        if value is None or value == 1:
            continue
        noun = m.group(2)
        plural = COUNT_NOUNS[noun.lower()]
        if noun[:1].isupper():
            plural = plural[0].upper() + plural[1:]
        _emit(out, m, num + " " + plural, "singular_plural",
              "数词 %s 后应接复数名词 %s" % (num, plural),
              "error", "number_plural", 26)
    return out


def rule_uncountable(text):
    out = []
    rx = re.compile(r"\b(" + "|".join(sorted(UNCOUNTABLE, key=len, reverse=True))
                    + r")\b", re.I)
    for m in rx.finditer(text):
        word = UNCOUNTABLE[m.group(1).lower()]
        if m.group(0)[:1].isupper():
            word = word[0].upper() + word[1:]
        _emit(out, m, word, "singular_plural",
              "不可数名词不应加复数：%s → %s" % (m.group(0), word),
              "error", "uncountable", 26)
    return out


def rule_a_lot(text):
    out = []
    third = {"indicate": "indicates", "show": "shows", "suggest": "suggests",
             "demonstrate": "demonstrates", "confirm": "confirms",
             "provide": "provides"}
    rx = re.compile(r"\ba lot of\s+(evidences?)\s+("
                    + "|".join(third) + r")\b", re.I)
    for m in rx.finditer(text):
        verb = third[m.group(2).lower()]
        rep = "substantial evidence " + verb
        _emit(out, m, _match_case(m.group(0), rep), "tone",
              "口语化量词 a lot of 与不可数名词复数化一并修正为学术语域",
              "style", "a_lot_evidence", 6)
    rx = re.compile(r"\ba lot of\s+(evidence|research|data|information|"
                    r"work|progress|attention)\b", re.I)
    for m in rx.finditer(text):
        _emit(out, m, _match_case(m.group(0), "substantial " + m.group(1)),
              "tone", "口语化量词 a lot of 改为学术语域 substantial",
              "style", "a_lot_uncountable", 6)
    rx = re.compile(r"\ba lot of\s+(studies|papers|methods|samples|patients|"
                    r"cells|genes|experiments|researchers|authors)\b", re.I)
    for m in rx.finditer(text):
        _emit(out, m, _match_case(m.group(0), "many " + m.group(1)),
              "tone", "口语化量词 a lot of 改为学术语域 many",
              "style", "a_lot_countable", 6)
    return out


# 名词化改写：助动词形态 → 目标动词形态（0 原形 / 1 三单 / 2 过去式 / 3 进行时）
NOMINAL_AUX = {
    "make": 0, "makes": 1, "made": 2, "making": 3,
    "conduct": 0, "conducts": 1, "conducted": 2, "conducting": 3,
    "perform": 0, "performs": 1, "performed": 2, "performing": 3,
}
NOMINAL_FORMS = {
    "analysis": ("analyze", "analyzes", "analyzed", "analyzing"),
    "comparison": ("compare", "compares", "compared", "comparing"),
    "evaluation": ("evaluate", "evaluates", "evaluated", "evaluating"),
    "assessment": ("assess", "assesses", "assessed", "assessing"),
    "investigation": ("investigate", "investigates", "investigated",
                      "investigating"),
}


def rule_nominalization(text):
    out = []
    rx = re.compile(r"\b(make|makes|made|making|conduct|conducts|conducted|"
                    r"conducting|perform|performs|performed|performing)\s+an?\s+"
                    r"(analysis|comparison|evaluation|assessment|investigation)"
                    r"\s+of\b(?!\s+(?:variance|covariance)\b)", re.I)
    for m in rx.finditer(text):
        aux = m.group(1).lower()
        obj = m.group(2).lower()
        verb = NOMINAL_FORMS[obj][NOMINAL_AUX[aux]]
        _emit(out, m, verb, "wordiness",
              "冗余名词化（%s %s of）改为动词 %s"
              % (m.group(1), m.group(2), verb), "style",
              "nominalization", 6)
    return out


def rule_capitalization(text):
    out = []
    # 段首小写（排除 e.g./i.e./驼峰缩写等）
    m = re.match(r"^([a-z][A-Za-z'\-]{2,})", text)
    if m:
        word = m.group(1)
        if not any(ch.isupper() for ch in word) and word.lower() not in (
                "e.g", "i.e", "et al"):
            _emit(out, m, word[0].upper() + word[1:], "capitalization",
                  "段首句首字母应大写", "error", "capitalize_paragraph", 55)
    # 独立小写 i
    for m in re.finditer(r"(?<![\w.])i(?![\w.])", text):
        _emit(out, m, "I", "capitalization", "第一人称代词 I 应大写",
              "error", "capitalize_i", 25)
    return out


# ============================================================ 中文规则

def rule_zh_redundancy(text):
    out = []
    # 大约在 45% 左右 → 约为 45%
    rx = re.compile(r"大约(?:在)?\s*([0-9]+(?:\.[0-9]+)?(?:%|‰)?)\s*左右")
    for m in rx.finditer(text):
        _emit(out, m, "约为" + m.group(1), "redundancy",
              "“大约”与“左右”语义重复，合并为“约为”", "style",
              "zh_approx", 6)
    # 存在一定的关系 → 存在一定关联
    rx = re.compile(r"存在一定的关系")
    for m in rx.finditer(text):
        _emit(out, m, "存在一定关联", "redundancy",
              "“一定的关系”冗余，改为“一定关联”", "style",
              "zh_relation", 6)
    # 一系列的实验 / 大量的研究（“的”字冗余）
    for pat, rep in ((r"一系列的实验", "一系列实验"),
                     (r"大量的研究", "大量研究"),
                     (r"大量的实验", "大量实验"),
                     (r"大量的数据", "大量数据"),
                     (r"部分的研究", "部分研究")):
        rx = re.compile(pat)
        for m in rx.finditer(text):
            _emit(out, m, rep, "redundancy",
                  "“%s”中的“的”字冗余，改为“%s”" % (pat, rep),
                  "style", "zh_de_redundancy", 8)
    return out


def rule_zh_register(text):
    out = []
    # 这个现象/结果/结论… → 该现象/结果/结论…（书面语）
    for pat, rep in ((r"这个现象", "该现象"), (r"这个结果", "该结果"),
                     (r"这个结论", "该结论"), (r"这个发现", "该发现"),
                     (r"这个问题", "该问题"), (r"这个假设", "该假设"),
                     (r"这个模型", "该模型"), (r"这个方法", "该方法")):
        rx = re.compile(pat)
        for m in rx.finditer(text):
            _emit(out, m, rep, "register",
                  "口语指示词“这个”改为书面语“该”", "style",
                  "zh_register_this", 10)
    # 可能和 X → 可能与 X（学术书面语）
    rx = re.compile(r"可能和(?=[一-鿿])")
    for m in rx.finditer(text):
        _emit(out, m, "可能与", "register",
              "“和”在学术书面语中宜用“与”", "style",
              "zh_register_and", 10)
    # 我们的研究（结果/发现/工作）→ 本研究（结果/发现/工作）
    # 排除“我们的研究团队/小组/机构”等，避免把团队改成“本研究团队”
    rx = re.compile(r"我们的研究(结果|发现|工作)?(?!团队|小组|组|机构|中心|人员|者)")
    for m in rx.finditer(text):
        tail = m.group(1) or ""
        _emit(out, m, "本研究" + tail, "register",
              "“我们的研究”改为更常见的学术书面语“本研究”", "style",
              "zh_register_our", 10)
    return out


# 规则表：(优先级, 函数)。英文规则只作用于 body/caption/heading；中文规则同样。
RULES = [
    rule_phrases,
    rule_contractions,
    rule_v3_phrases,
    rule_v3_countability,
    rule_a_lot,
    rule_nominalization,
    rule_punct_space_before,
    rule_punct_space_after,
    rule_dup_punct,
    rule_zh_redundancy,
    rule_zh_register,
    rule_fig_format,
    rule_dup_word,
    rule_article,
    rule_demonstrative,
    rule_uncountable,
    rule_number_plural,
    rule_typos,
    rule_subject_have_verb,
    rule_modal_base,
    rule_perfect_participle,
    rule_plural_subject,
    rule_singular_subject,
    rule_be_agreement,
    rule_pronoun_agreement,
    rule_there_be,
    rule_quantifier_plural,
    rule_less_fewer,
    rule_pvalue_format,
    rule_capitalization,
]


def collect_rule_edits(text):
    """运行全部规则并解决重叠：按起点优先、同起点取更长/更高优先级。"""
    candidates = []
    for fn in RULES:
        try:
            candidates.extend(fn(text))
        except Exception:
            # 单条规则异常不影响其它规则；错误由 run_case 汇报
            continue
    kept = []
    for e in candidates:
        if not e.original or not e.revised:
            continue
        # 硬受保护 token 在编辑前后必须一致
        if _hard_tokens(e.original) != _hard_tokens(e.revised):
            continue
        # 限定强度不得跨层；因果/否定/条件标记的类别计数不得变化
        if _strength_signature(e.original) != _strength_signature(e.revised):
            continue
        if _logic_signature(e.original) != _logic_signature(e.revised):
            continue
        # 编辑片段必须真的落在原文上
        if text[e.start:e.end] != e.original:
            continue
        kept.append(e)
    kept.sort(key=lambda e: (e.start, e.priority, -(e.end - e.start)))
    selected = []
    last_end = -1
    for e in kept:
        if e.start < last_end:
            continue
        selected.append(e)
        last_end = e.end
    return selected


def apply_edits(text, edits):
    """从右向左应用非重叠编辑。"""
    out = text
    for e in sorted(edits, key=lambda x: x.start, reverse=True):
        out = out[:e.start] + e.revised + out[e.end:]
    return out


def _sentence_spans(para):
    """返回 [(sentence_index, start, end)]；句子是段落 text 的子串。"""
    text = para.get("text") or ""
    spans = []
    pos = 0
    for s in para.get("sentences") or []:
        stext = s.get("text") or ""
        if not stext:
            continue
        idx = text.find(stext, pos)
        if idx < 0:
            continue
        spans.append((s.get("index"), idx, idx + len(stext)))
        pos = idx + len(stext)
    return spans


def sentence_of(para, start, end):
    for sid, s0, s1 in _sentence_spans(para):
        if s0 <= start and end <= s1:
            return sid
    return None


ABBREV_TOKENS = set(a.lower() for a in document.ABBREV) | {
    "fig.", "figs.", "eq.", "eqs.", "ref.", "refs.", "no.", "nos.",
    "vol.", "pp.", "p.", "al.", "vs.", "etc.", "approx.", "ca.",
    "e.g.", "i.e.", "cf.", "sect.", "sec.", "suppl.",
}


def sentence_capitalization_edits(para):
    """英文句子（非段首）首字母小写 → 大写。

    文档模型的句子切分只在上句以大写/数字开头时切分，因此小写句首会粘在
    上一句里；这里直接在原文中查找“. ”后的小写词，并跳过 e.g./i.e./et al.
    Fig. 等缩写，避免把缩写后的接续词误大写。
    """
    out = []
    if para.get("kind") not in ("body", "caption"):
        return out
    text = para.get("text") or ""
    for m in re.finditer(r"(?<=[.!?])\s+([a-z][a-z'\-]{2,})", text):
        word = m.group(1)
        if word in ("e.g", "i.e"):
            continue
        before = text[:m.start()].rstrip()
        tok_m = re.search(r"([A-Za-z][A-Za-z.\-]*)$", before)
        tok = tok_m.group(1).lower() if tok_m else ""
        if tok in ABBREV_TOKENS or re.match(r"^(?:[a-z]\.){2,}$", tok):
            continue
        start = m.start(1)
        out.append(Edit(start, start + 1, text[start], text[start].upper(),
                        "capitalization", "句首字母应大写", "error",
                        "capitalize_sentence", 55))
    return out


# ============================================================ 术语表与替换

TERM_HINT_KEYS = ("terminology", "term_table", "glossary", "terms", "术语表",
                  "terminology_hints", "term_list")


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


def case_term_hints(case):
    for key in TERM_HINT_KEYS:
        val = case.get(key) if isinstance(case, dict) else None
        if val is None:
            val = _find_key_recursive(case, (key,))
        if isinstance(val, list) and val:
            return val
        if isinstance(val, dict):
            # 兼容 {"terms": [...]} / {"preferred_terms": [...]} / {term: standard}
            for sub in ("terms", "entries", "items", "list", "glossary",
                        "preferred_terms", "preferred"):
                if isinstance(val.get(sub), list) and val[sub]:
                    return val[sub]
            if val and all(isinstance(v, str) for v in val.values()):
                return [{"term": k, "standard_form": v}
                        for k, v in val.items()]
    return []


# 缩写全称检测：首字母缩写校验时忽略的功能词
INITIAL_STOPWORDS = {
    "the", "a", "an", "this", "these", "those", "our", "their", "its",
    "with", "of", "for", "and", "or", "in", "on", "by", "from", "to",
    "using", "used", "use", "under", "both", "as", "at", "we", "they",
    "it", "that", "which", "when", "where", "while", "however", "moreover",
    "furthermore", "thus", "hence", "therefore", "also", "often",
    "typically", "generally", "commonly", "widely", "recently",
    "previously", "new", "novel", "true", "proposed",
}


def _initials(expansion):
    letters = []
    for w in re.findall(r"[A-Za-z]+", expansion or ""):
        if w.lower() in INITIAL_STOPWORDS:
            continue
        letters.append(w[0].upper())
    return "".join(letters)


def detect_defined_terms(text):
    """检测“全称 (缩写)”显式定义，并用首字母校验过滤误报。

    从括号前的文本中尝试 1..8 个词的候选后缀，选择首字母与缩写一致的最长
    候选（如 maximum likelihood estimator → MLE；Bradley-Terry-Luce → BTL）。
    只检测显式定义，不猜测领域缩写。
    """
    out, seen = [], set()
    for m in re.finditer(r"\(([A-Z][A-Z0-9\-]{1,10})\)", text or ""):
        acro = m.group(1)
        target = re.sub(r"[^A-Z0-9]", "", acro.upper())
        if not target or target in seen:
            continue
        prefix = text[:m.start()]
        toks = list(re.finditer(r"[A-Za-z][A-Za-z\-]*", prefix))
        best = None
        for k in range(1, min(8, len(toks)) + 1):
            start = toks[-k].start()
            expansion = prefix[start:].strip()
            if not expansion or len(expansion) > 90:
                continue
            if not re.fullmatch(
                    r"[A-Za-z][A-Za-z\-]*(?:\s+[A-Za-z][A-Za-z\-]*)*",
                    expansion):
                continue
            if _initials(expansion) == target:
                best = expansion
                break
        if best:
            seen.add(target)
            out.append((best, acro))
    return out


def _term_parts(entry):
    """从 case 术语约束中得到 term / standard_form / 全称 / 缩写。"""
    term = str(entry.get("term") or entry.get("abbreviation")
               or entry.get("abbr") or entry.get("short")
               or entry.get("standard_form") or entry.get("standard")
               or entry.get("preferred") or "").strip()
    standard = str(entry.get("standard_form") or entry.get("standard")
                   or entry.get("preferred") or entry.get("full_form")
                   or term).strip()
    abbr = ""
    full = str(entry.get("full_name") or entry.get("expansion") or "").strip()
    m = re.search(r"^(.*?)\s*\(([^()]+)\)\s*$", standard)
    if m:
        if not full:
            full = m.group(1).strip()
        abbr = m.group(2).strip()
    if not full:
        full = standard
    if not abbr:
        abbr = str(entry.get("abbr") or entry.get("abbreviation") or "").strip()
    if not abbr:
        # term 本身像缩写时（含大写或连字符的短形式），取 term
        if re.search(r"[A-Z]", term) and len(term) <= 24:
            abbr = term
    return term, standard, full, abbr


def _surface_regex(surface):
    parts = [p for p in re.split(r"[\s\-]+", surface.strip()) if p]
    if not parts:
        return None
    core = r"[\s\-]*".join(re.escape(p) for p in parts)
    return re.compile(r"(?<![A-Za-z0-9])" + core + r"(?![A-Za-z0-9])", re.I)


def _surface_variants(term, standard, full, abbr):
    """生成可匹配的写法（去重，保持顺序）。"""
    out = []
    for s in (standard, term, full, abbr):
        if s and s not in out:
            out.append(s)
    # 连字符/空格互换的常见写法
    for s in (term, full, abbr):
        if not s:
            continue
        alt = s.replace("-", " ")
        if alt not in out:
            out.append(alt)
        alt2 = s.replace(" ", "-")
        if alt2 not in out:
            out.append(alt2)
    # 缩写去连字符（scRNA-seq → scRNAseq）
    if abbr and "-" in abbr:
        alt = abbr.replace("-", "")
        if alt not in out:
            out.append(alt)
    return out


def _collect_term_occurrences(docs, surfaces):
    """在所有材料的 body/heading/caption 段落中查找术语写法。"""
    rx_list = [(_surface_regex(s), s) for s in surfaces if s]
    rx_list = [(rx, s) for rx, s in rx_list if rx is not None]
    occ = []
    for di, d in enumerate(docs):
        fname = Path(d["source"]["path"]).name
        for p in d.get("paragraphs") or []:
            if p.get("kind") not in ("body", "heading", "caption"):
                continue
            text = p.get("text") or ""
            found = []
            for rx, surface in rx_list:
                for m in rx.finditer(text):
                    found.append((m.start(), m.end(), m.group(0), surface))
            # 同一位置取最长匹配
            found.sort(key=lambda x: (x[0], -(x[1] - x[0])))
            chosen = []
            last = -1
            for item in found:
                if item[0] < last:
                    continue
                chosen.append(item)
                last = item[1]
            for start, end, surface_text, _canon in chosen:
                occ.append({
                    "doc_index": di, "file": fname,
                    "paragraph": p.get("index"),
                    "sentence": sentence_of(p, start, end),
                    "page": p.get("page"), "block_id": p.get("block_id"),
                    "start": start, "end": end, "surface": surface_text,
                })
    occ.sort(key=lambda o: (o["doc_index"], o["paragraph"] or 0, o["start"]))
    return occ


def _already_expanded(text, end, abbr):
    if not abbr:
        return False
    tail = text[end:end + len(abbr) + 8]
    return re.match(r"\s*\(\s*" + re.escape(abbr) + r"\s*\)", tail, re.I) is not None


def build_terminology(case, docs):
    """构建术语表，并生成术语统一候选编辑。

    返回 (table, candidates, note)
      table: 术语表条目（hints 在前，原文定义缩写补充在后）
      candidates: [Edit]，由调用方按文档/段落归并
      note: 需要写入 uncertainty 的说明
    """
    hints = case_term_hints(case)
    entries = []
    notes = []
    for h in hints:
        if not isinstance(h, dict):
            continue
        term, standard, full, abbr = _term_parts(h)
        if not (term or standard):
            continue
        surfaces = _surface_variants(term, standard, full, abbr)
        # 组织方可能直接给出 variants / avoid / nonstandard 写法
        for key in ("variants", "avoid", "nonstandard", "nonstandard_forms"):
            extra = h.get(key)
            if isinstance(extra, list):
                for v in extra:
                    if isinstance(v, str) and v.strip() and v.strip() not in surfaces:
                        surfaces.append(v.strip())
        occ = _collect_term_occurrences(docs, surfaces)
        entries.append({
            "_hint": h, "term": term or standard, "standard": standard,
            "full": full, "abbr": abbr, "surfaces": surfaces, "occ": occ,
            "source": "case_constraint",
        })

    # 自动检测原文中的“全称 (缩写)”定义，补充术语表（不替换，仅记录）
    seen_terms = {e["term"].lower() for e in entries}
    for d in docs:
        fname = Path(d["source"]["path"]).name
        for p in d.get("paragraphs") or []:
            if p.get("kind") not in ("body", "heading", "caption"):
                continue
            text = p.get("text") or ""
            for expansion, acro in detect_defined_terms(text):
                key = acro.lower()
                if key in seen_terms:
                    continue
                seen_terms.add(key)
                standard = expansion + " (" + acro + ")"
                surfaces = _surface_variants(acro, standard, expansion, acro)
                occ = _collect_term_occurrences(docs, surfaces)
                entries.append({
                    "_hint": {}, "term": acro, "standard": standard,
                    "full": expansion, "abbr": acro, "surfaces": surfaces,
                    "occ": occ, "source": "detected_definition",
                })

    table = []
    candidates_by_para = {}  # (doc_index, paragraph) -> [Edit]
    for e in entries:
        occ = e["occ"]
        first = occ[0] if occ else None
        variants = []
        canon = {e["term"].lower(), e["standard"].lower()}
        for s in e["surfaces"]:
            if not s or s.lower() in canon:
                continue
            if checks.norm(s) not in [checks.norm(v) for v in variants]:
                variants.append(s)
        item = {
            "term": e["term"],
            "standard_form": e["standard"],
            "variants": variants,
            "first_occurrence": None,
            "occurrences": len(occ),
            "source": e["source"],
        }
        if first:
            item["first_occurrence"] = {
                "file": first["file"], "paragraph": first["paragraph"],
                "sentence": first["sentence"], "quote": first["surface"],
            }
        else:
            notes.append("术语 %s 未在可润色正文中出现（术语表保留约束，未做替换）"
                         % e["term"])
            item["note"] = "可润色正文中未出现该英文形式；术语表保留约束，未做替换"
        table.append(item)

        if not occ:
            continue
        # 每个文件内首次出现写全称（缩写），后续统一为短形式 term。
        # 按文件而不是跨文件计算“首次”，避免同一内容的多格式材料里
        # 第二份文件开头只剩缩写、没有全称。
        by_file = OrderedDict()
        for o in occ:
            by_file.setdefault(o["file"], []).append(o)
        for _fname, file_occ in by_file.items():
            for i, o in enumerate(file_occ):
                d = docs[o["doc_index"]]
                p = next((x for x in d.get("paragraphs") or []
                          if x.get("index") == o["paragraph"]), None)
                if p is None:
                    continue
                text = p.get("text") or ""
                desired = (e["standard"] if i == 0
                           else (e["term"] or e["standard"]))
                # 用精确字符串比较：scRNA seq 与 scRNA-seq 归一化后相同，但
                # 连字符/空格写法仍需统一，不能被 norm 误判为“已一致”。
                if o["surface"] == desired:
                    continue
                if i == 0 and _already_expanded(text, o["end"], e["abbr"]):
                    continue
                if text[o["start"]:o["end"]] != o["surface"]:
                    continue
                reason = ("术语首次出现写全称（缩写）：%s → %s"
                          % (o["surface"], desired) if i == 0 else
                          "术语全篇统一为规范形式：%s → %s"
                          % (o["surface"], desired))
                ed = Edit(o["start"], o["end"], o["surface"], desired,
                          "terminology", reason, "style",
                          "terminology_first" if i == 0
                          else "terminology_unify", 1)
                candidates_by_para.setdefault(
                    (o["doc_index"], o["paragraph"]), []).append(ed)

    if not hints:
        notes.append("case.json 未提供术语约束；术语表仅收录原文中带定义的缩写，"
                     "未做术语改写。")
    return table, candidates_by_para, notes


# ============================================================ 主流程

def _doc_name(doc):
    return Path(doc["source"]["path"]).name


def _input_stats(docs):
    return {
        "documents": len(docs),
        "paragraphs": sum(d.get("stats", {}).get("paragraphs", 0) for d in docs),
        "sentences": sum(d.get("stats", {}).get("sentences", 0) for d in docs),
        "words": sum(d.get("stats", {}).get("words", 0) for d in docs),
        "language": {_doc_name(d): d.get("stats", {}).get("language")
                     for d in docs},
    }


def _sources(docs):
    return [{
        "path": d.get("source", {}).get("path"),
        "sha256": d.get("source", {}).get("sha256"),
        "kind": d.get("source", {}).get("kind"),
        "chars": d.get("source", {}).get("chars"),
    } for d in docs]


# 英美拼写/写法漂移（同文件同时出现时只提示，不自动选边）
VARIANT_PAIRS = [
    ("tumour", "tumor"), ("colour", "color"), ("behaviour", "behavior"),
    ("analyse", "analyze"), ("analysed", "analyzed"),
    ("modelling", "modeling"), ("labelled", "labeled"),
    ("randomised", "randomized"), ("centre", "center"),
    ("fibre", "fiber"), ("litre", "liter"),
    ("data set", "dataset"), ("T-cell", "T cell"),
    ("health care", "healthcare"),
]

# 常见学科缩写白名单（不提示“未定义”）：只收高频、跨领域都认识的写法。
COMMON_ABBREV = {
    "DNA", "RNA", "PCR", "MRI", "CT", "AI", "ML", "API", "CPU", "GPU",
    "USA", "UK", "EU", "WHO", "NIH", "SD", "SE", "CI", "OR", "HR", "RR",
    "AUC", "ROC", "PCA", "UMAP", "TSNE", "FDR", "ANOVA", "GLM", "MLE",
    "RLHF", "BTL", "PL", "IRL", "MDP", "SGD", "CNN", "RNN", "LLM", "NLP",
}


def _detect_confirm_items(docs, doc_edits):
    """检测 baseline 不做、但值得人工/Agent 判断的候选（不改写）。

    检测在“已应用 baseline 的改文”上进行：已被规则修掉的问题不再重复提示。
    v3 增加：讨论/结论中的绝对化主张、缺少数值的“显著”表述、双重限定词、
    直译腔提示、未定义缩写；这些都需要语义判断，只提示不改写。
    """
    items = []
    _, para_section = section_style.classify_paragraphs(docs)
    for di, d in enumerate(docs):
        fname = _doc_name(d)
        doc_text = "\n\n".join(p.get("text") or ""
                               for p in d.get("paragraphs") or [])
        defined = {m.group(2).lower() for m in re.finditer(
            r"([A-Za-z][A-Za-z0-9\- ]{2,60})\s*\(([A-Z][A-Za-z0-9\-]{1,9})\)",
            doc_text)}
        # 英美拼写/写法漂移：同文件同时出现两种写法，只提示统一
        for a, b in VARIANT_PAIRS:
            ca = len(re.findall(r"\b%s\b" % re.escape(a), doc_text, re.I))
            cb = len(re.findall(r"\b%s\b" % re.escape(b), doc_text, re.I))
            if ca and cb:
                items.append({
                    "file": fname, "paragraph": None, "sentence": None,
                    "candidate": "spelling_variant_drift",
                    "quote": "%s (%d) / %s (%d)" % (a, ca, b, cb),
                    "reason": "同一文件混用两种写法；按目标期刊/术语表统一"
                              "（baseline 不自动选边）",
                })
        # 缩写定义晚于首次使用
        for m in re.finditer(
                r"([A-Za-z][A-Za-z0-9\- ]{2,60})\s*\(([A-Z][A-Za-z0-9\-]{1,9})\)",
                doc_text):
            acro = m.group(2)
            first = re.search(r"\b%s\b" % re.escape(acro), doc_text)
            if first and first.start() < m.start(2) \
                    and acro not in COMMON_ABBREV:
                items.append({
                    "file": fname, "paragraph": None, "sentence": None,
                    "candidate": "abbreviation_order",
                    "quote": acro,
                    "reason": "缩写在全称定义之前已出现；建议首次出现处写"
                              "“全称（缩写）”（baseline 不猜测全称）",
                })
        for p in d.get("paragraphs") or []:
            if p.get("kind") != "body":
                continue
            original = p.get("text") or ""
            edits = doc_edits.get((di, p.get("index"))) or []
            current = apply_edits(original, edits) if edits else original
            section = para_section.get((di, p.get("index")))
            for s in p.get("sentences") or []:
                text = s.get("text") or ""
                lang = document.detect_language(text)
                too_long = ((lang in ("en", "mixed") and
                             len(re.findall(r"[A-Za-z0-9]+", text)) > 40) or
                            (lang == "zh" and len(text) > 80))
                if too_long:
                    items.append({
                        "file": fname, "paragraph": p.get("index"),
                        "sentence": s.get("index"), "candidate": "sentence_split",
                        "quote": text[:160],
                        "reason": "句子较长，建议人工确认是否拆分（baseline 不自动切分）",
                    })
                # 讨论/结论中的绝对化主张：只提示，不降级（降级也是改坏）
                if section in ("discussion", "conclusion"):
                    m = re.search(
                        r"\b(definitively|undoubtedly|unquestionably|"
                        r"conclusively|always|never|proves?\s+that|"
                        r"proven\s+that)\b", text, re.I)
                    if m:
                        items.append({
                            "file": fname, "paragraph": p.get("index"),
                            "sentence": s.get("index"),
                            "candidate": "claim_strength",
                            "section": section, "quote": m.group(0),
                            "reason": "讨论/结论中的绝对化措辞；需确认是否为作者原意，"
                                      "不得擅自升级或降级限定强度",
                        })
                # 无数字支撑的“显著/大幅”表述
                if not re.search(r"\d", text):
                    m = re.search(
                        r"\b(significant|substantial|marked|dramatic|"
                        r"considerable)\s+(improvement|increase|decrease|"
                        r"reduction|effect|impact|difference)\b", text, re.I)
                    if not m:
                        m = re.search(
                            r"\b(?:was|were|is|are)\s+(?:statistically\s+)?"
                            r"significant\b", text, re.I)
                    if m:
                        items.append({
                            "file": fname, "paragraph": p.get("index"),
                            "sentence": s.get("index"),
                            "candidate": "quantify_claim",
                            "quote": m.group(0),
                            "reason": "定性“显著/大幅”表述未给数值；建议确认是否补充"
                                      "具体数值，或保留原文（baseline 不增删数据）",
                        })
                # 双重限定词（冗余，但删一个是否改变强度需判断）
                m = re.search(r"\b(?:may|might|could)\s+(?:possibly|potentially)\b",
                              text, re.I)
                if m:
                    items.append({
                        "file": fname, "paragraph": p.get("index"),
                        "sentence": s.get("index"),
                        "candidate": "double_hedge", "quote": m.group(0),
                        "reason": "双重限定词冗余；是否合并需确认语气，baseline 不改",
                    })
            # 中文冗余名词化（仅提示）
            for m in re.finditer(r"进行了[^。；]{0,30}?(分析|研究|探讨|比较|评估)",
                                 current):
                items.append({
                    "file": fname, "paragraph": p.get("index"),
                    "sentence": None, "candidate": "nominalization",
                    "quote": m.group(0),
                    "reason": "“进行了……分析/研究”属名词化表达，"
                              "可考虑改为动词（需人工判断）",
                })
            for m in re.finditer(
                    r"\b(very important|a lot of)\b",
                    current, re.I):
                items.append({
                    "file": fname, "paragraph": p.get("index"),
                    "sentence": None, "candidate": "register",
                    "quote": m.group(0),
                    "reason": "口语化/空洞表达，建议人工确认是否改写",
                })
            # 直译腔提示（可自动修的不在此列）
            for m in re.finditer(
                    r"\b(with the development of|pay attention to|"
                    r"in the field of|This is because)\b", current, re.I):
                items.append({
                    "file": fname, "paragraph": p.get("index"),
                    "sentence": None, "candidate": "translationese",
                    "quote": m.group(0),
                    "reason": "直译腔/冗长表达；是否改写需结合上下文判断",
                })
            # 未定义缩写（同文件出现 >=2 次且无“全称 (缩写)”定义）
            for m in re.finditer(r"\b[A-Z][A-Z0-9\-]{1,7}\b", current):
                acro = m.group(0)
                if acro in COMMON_ABBREV or acro.lower() in defined:
                    continue
                if len(re.findall(r"\b%s\b" % re.escape(acro), doc_text)) < 2:
                    continue
                items.append({
                    "file": fname, "paragraph": p.get("index"),
                    "sentence": None, "candidate": "undefined_abbreviation",
                    "quote": acro,
                    "reason": "缩写在本文件出现多次但未见“全称 (缩写)”定义；"
                              "请确认首次出现是否需要补全称（baseline 不猜测全称）",
                })
    # 去重 + 限量（v3 上限 12：覆盖更多类别，同时保持可复核）
    seen, out = set(), []
    for it in items:
        key = (it["file"], it["paragraph"], it.get("candidate"),
               it.get("quote"))
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    # 缩写类最多 3 条，避免淹没其他候选
    abbrev = [x for x in out if x.get("candidate") == "undefined_abbreviation"]
    if len(abbrev) > 3:
        drop = set(id(x) for x in abbrev[3:])
        out = [x for x in out if id(x) not in drop]
    return out[:12]


def build_baseline(case, docs):
    """核心入口：规则化 baseline → 完整契约字段素材。"""
    case = case or {}
    table, term_candidates, term_notes = build_terminology(case, docs)

    doc_edits = {}       # (doc_index, paragraph) -> [Edit]
    rule_counter = Counter()
    for di, d in enumerate(docs):
        for p in d.get("paragraphs") or []:
            if p.get("kind") not in ("body", "caption", "heading"):
                continue
            text = p.get("text") or ""
            if not text:
                continue
            edits = collect_rule_edits(text) if p.get("kind") != "heading" \
                else []
            edits.extend(sentence_capitalization_edits(p))
            # 术语编辑可作用于标题（首次出现可能在小标题）
            for e in term_candidates.get((di, p.get("index")), []):
                if e.original and text[e.start:e.end] == e.original:
                    if _hard_tokens(e.original) == _hard_tokens(e.revised):
                        edits.append(e)
            # 合并、去重、解决重叠（术语优先级最高）
            final = _select_final(edits)
            if p.get("kind") in ("body", "caption"):
                final = _ensure_paragraph_capital(text, final)
                final = _select_final(final)
            for e in final:
                rule_counter[e.rule] += 1
            doc_edits[(di, p.get("index"))] = final

    # 组装 revised_text 与 changes
    sections, section_texts, changes, evidence = [], {}, [], []
    revised_paras = {}
    cid = 0
    doc_stats = []
    for di, d in enumerate(docs):
        fname = _doc_name(d)
        paras_out = []
        n_edits = 0
        for p in d.get("paragraphs") or []:
            text = p.get("text") or ""
            edits = doc_edits.get((di, p.get("index"))) or []
            if edits:
                text = apply_edits(text, edits)
                n_edits += len(edits)
                for e in edits:
                    cid += 1
                    pos = {"file": fname, "paragraph": p.get("index")}
                    sent = sentence_of(p, e.start, e.end)
                    if sent is not None:
                        pos["sentence"] = sent
                    if p.get("page") is not None:
                        pos["page"] = p.get("page")
                    if p.get("block_id"):
                        pos["block_id"] = p.get("block_id")
                    rec = {
                        "id": "c%d" % cid,
                        "position": pos,
                        "original": e.original,
                        "revised": e.revised,
                        "type": e.type,
                        "reason": e.reason,
                        "severity": e.severity,
                        "rule": e.rule,
                    }
                    changes.append(rec)
                    evidence.append({
                        "field": "changes", "change_id": rec["id"],
                        "file": fname, "paragraph": p.get("index"),
                        "sentence": sent, "quote": e.original,
                    })
            revised_paras[(di, p.get("index"))] = text
            if p.get("kind") == "heading" and p.get("prefix"):
                text = p["prefix"] + " " + text
            paras_out.append(text)
        body = "\n\n".join(paras_out) if paras_out else \
            "（无可提取文本，见 uncertainty）"
        sections.append("## %s\n\n%s" % (fname, body))
        section_texts[fname] = body
        doc_stats.append({"file": fname, "paragraphs": len(paras_out),
                          "changes": n_edits})

    revised_text = "\n\n".join(sections)
    section_map = section_style.build_section_map(docs, revised_paras)
    preservation_audit = preservation.build_preservation_audit(
        docs, revised_text, changes, table, section_map)
    confirm_items = _detect_confirm_items(docs, doc_edits)

    # 风格说明与不确定性
    type_counts = Counter(c["type"] for c in changes)
    edited_docs = {s["file"] for s in doc_stats if s["changes"]}
    style_notes = [
        "baseline 模式：确定性规则化最小编辑，只改可解释、可逐条回查的问题；"
        "不整段重写，不做结论强度与学科判断层面的改写。",
        "本次共应用 %d 条规则化修改，涉及 %d/%d 个文件；修改类型：%s。"
        % (len(changes), len(edited_docs), len(docs),
           json.dumps(dict(type_counts), ensure_ascii=False)),
        "数字、单位、引用编号、图表指向在编辑前后守恒；逐条检查见 checks.py。",
        "需要语义判断的候选见 confirm_items；未确认部分不写入 revised_text。",
        "分节语气：%d 个章节已识别；各节限定词层级与数字密度见 section_map，"
        "baseline 不按章节改写结论强度。" % len(section_map),
        "守恒审计：preservation_audit.status=%s；受保护 token %d 个；"
        "限定强度 %s。"
        % (preservation_audit.get("status"),
           preservation_audit.get("protected_total", 0),
           preservation_audit.get("strength", {}).get("status")),
    ]
    style_notes.extend(section_style.section_style_notes(section_map))
    uncertainty = []
    if not changes and docs:
        uncertainty.append({"note": "未发现可安全自动修正的问题；所有文本原样保留。"})
    for s in doc_stats:
        if s["changes"] == 0:
            uncertainty.append({
                "note": "文件 %s 未发现可安全自动修正的问题，原文保留。" % s["file"]})
    for n in term_notes:
        uncertainty.append({"note": n})
    for d in docs:
        info = d.get("pdf_info") or {}
        for w in (info.get("warnings") or [])[:5]:
            uncertainty.append({"note": "PDF %s：%s" % (_doc_name(d), w)})
    uncertainty.append({
        "note": "baseline 不覆盖语义级改写（句式重构、结论强度调整、学科用词选择）；"
                "此类候选列入 confirm_items，由执行 Agent/人工复核。"})

    # 可选契约字段：修改摘要、分节文本、自检结果（均为确定性生成）
    change_summary = (
        "共应用 %d 条规则化修改，涉及 %d/%d 个文件；类型分布 %s。"
        "数字/单位/引用/图表指向守恒；语义级改写候选见 confirm_items。"
        % (len(changes), len(edited_docs), len(docs),
           json.dumps(dict(type_counts), ensure_ascii=False)))
    quality_checks = {}
    try:
        cons = checks.conservation_report(
            docs, {"revised_text": revised_text}, changes)
        term = checks.terminology_report(
            docs, {"revised_text": revised_text,
                   "terminology_table": table}, changes)
        so = section_style.strength_counts(document.full_text(docs))
        sr = section_style.strength_counts(revised_text)
        quality_checks = {
            "conservation_ok": cons.get("ok"),
            "conservation_missing": cons.get("missing_from_revised", [])[:10],
            "conservation_added": cons.get("added_in_revised", [])[:10],
            "terminology_ok": term.get("ok"),
            "terminology_problems": term.get("problems", [])[:10],
            "strength_ok": so == sr,
            "strength_original": so,
            "strength_revised": sr,
            "preservation_audit_status": preservation_audit.get("status"),
            "preservation_audit_ok": preservation_audit.get("status") == "pass",
            "method": "checks.py + preservation.py 确定性核对",
        }
    except Exception as exc:
        quality_checks = {"error": "%s: %s" % (type(exc).__name__, exc)}

    stats = {
        "changes": len(changes),
        "changes_by_type": dict(type_counts),
        "edits_by_rule": dict(rule_counter),
        "documents": doc_stats,
        "confirm_items": len(confirm_items),
        "sections": len(section_map),
        "preservation_status": preservation_audit.get("status"),
    }
    return {
        "revised_text": revised_text,
        "revised_sections": section_texts,
        "changes": changes,
        "terminology_table": table,
        "preservation_audit": preservation_audit,
        "section_map": section_map,
        "evidence": evidence,
        "confirm_items": confirm_items,
        "style_notes": style_notes,
        "change_summary": change_summary,
        "quality_checks": quality_checks,
        "uncertainty": uncertainty,
        "input_stats": _input_stats(docs),
        "sources": _sources(docs),
        "stats": stats,
    }


def _ensure_paragraph_capital(text, edits):
    """段落首个单词若全小写，保证改文段首大写。

    规则编辑可能从段首开始（results shows → results show），此时把大写合并进
    该编辑的 revised，避免另加一条与它重叠的记录。驼峰缩写（scRNA-seq）与
    e.g./i.e. 等不处理。
    """
    if not text or not ("a" <= text[0] <= "z"):
        return edits
    m = re.match(r"[A-Za-z][A-Za-z'\-]*", text)
    word = m.group(0) if m else ""
    if any(ch.isupper() for ch in word[1:]):
        return edits
    if word.lower() in ("e.g", "i.e", "et"):
        return edits
    at_start = [e for e in edits if e.start == 0]
    if at_start:
        e = min(at_start, key=lambda x: x.end)
        if e.revised[:1].islower():
            e.revised = e.revised[0].upper() + e.revised[1:]
        return edits
    if len(text) >= 2 and text[1].islower():
        return edits + [Edit(0, 1, text[0], text[0].upper(),
                             "capitalization", "段首句首字母应大写",
                             "error", "capitalize_paragraph", 55)]
    return edits


def _select_final(edits):
    """术语编辑优先；同起点取更长；其余按规则优先级。"""
    kept = []
    for e in edits:
        if not e.original or not e.revised:
            continue
        if _hard_tokens(e.original) != _hard_tokens(e.revised):
            continue
        if _strength_signature(e.original) != _strength_signature(e.revised):
            continue
        if _logic_signature(e.original) != _logic_signature(e.revised):
            continue
        kept.append(e)
    kept.sort(key=lambda e: (e.start, e.priority, -(e.end - e.start)))
    out, last_end = [], -1
    for e in kept:
        if e.start < last_end:
            continue
        out.append(e)
        last_end = e.end
    return out


def main():
    ap = argparse.ArgumentParser(description="确定性 baseline 润色器（自检入口）")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--output", default=None)
    args = ap.parse_args()

    docs = document.load_docs(args.work)
    case = {}
    if Path(args.case).exists():
        with open(args.case, encoding="utf-8") as f:
            case = json.load(f)
    data = build_baseline(case, docs)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    print(json.dumps({
        "ok": bool(docs),
        "documents": len(docs),
        "changes": len(data["changes"]),
        "terminology": len(data["terminology_table"]),
        "confirm_items": len(data["confirm_items"]),
        "stats": data["stats"],
        "output": args.output,
    }, ensure_ascii=False, indent=1))
    return 0 if docs else 1


if __name__ == "__main__":
    sys.exit(main())
