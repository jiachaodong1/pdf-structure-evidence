#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
写作包构建：把摄取结果变成“可写的证据包”。

产出：
- paper_profile：标题/作者/年份/摘要/关键词
- source_facts：按背景、问题、空白、方法、结果、贡献、局限分类的原文句 + 定位
- contributions / gaps：候选贡献与空白推导
- related_work_groups：按论文 Related Work 小节或题名路线聚类的分组
- comparison_matrix：组内成员的可比维度（已有转述句、年份、来源）
- claim_candidates / evidence_seed：Agent 写 claim_ledger 的起点
- coverage：引用覆盖与元数据缺口

所有事实都来自输入材料；不生成材料外的事实。
"""

import re

import citation_analyzer
import ingest as ingest_mod

NUM_RE = re.compile(r"\[(\d{1,3}(?:\s*[,;–—-]\s*\d{1,3})*)\]")
AT_RE = re.compile(r"\[(@[^\[\]]+)\]")
CITE_RE = re.compile(r"\\(?:cite|citep|citet|citealp|citeauthor)\*?\{([^}]+)\}")
KEY_BRACKET_RE = re.compile(r"\[([A-Za-z][A-Za-z0-9_.:/-]{1,60})\]")
AUTHOR_YEAR_RE = re.compile(
    r"\(([A-Z][A-Za-z'’\-]+)(?:\s+(?:et al\.?|and\s+[A-Z][A-Za-z'’\-]+))?,\s*"
    r"((?:19|20)\d{2}[a-z]?)\)")
NARRATIVE_RE = re.compile(
    r"\b([A-Z][A-Za-z'’\-]+)(?:\s+et al\.?)?\s+\(((?:19|20)\d{2}[a-z]?)\)")
AUTHOR_YEAR_GROUP_RE = re.compile(r"\(([^()]*?(?:19|20)\d{2}[a-z]?[^()]*)\)")
NUMBER_TOKEN_RE = re.compile(
    r"(?<![\w.])(\d+(?:[.,]\d+)?\s*(?:%|％|×|x\b|倍|万|k\b|K\b|M\b)?)")

STOPWORDS = set("""
a an the of for and or in on to with by from at as is are was were be been being
this that these those we our us they their it its can could may might will would
using use used based via toward towards new novel approach method methods paper
study research propose proposed introduce presented show shows results result
however moreover furthermore therefore thus while although because between among
into over under more less than most such other others not no non can cannot
""".split())

ROUTE_LEXICON = [
    ("survey", ["survey", "review", "overview", "taxonomy", "综述"]),
    ("benchmark", ["benchmark", "dataset", "corpus", "evaluation suite", "leaderboard",
                   "基准", "数据集", "评测"]),
    ("parsing", ["parsing", "parse", "extraction", "extract", "ocr", "layout",
                 "document understanding", "document ai", "解析", "抽取", "版面"]),
    ("multimodal", ["multimodal", "multi-modal", "vision-language", "vlm", "mllm",
                    "large language model", "llm", "多模态", "大模型", "视觉语言"]),
    ("retrieval", ["retrieval", "retrieve", "rag", "search", "检索", "问答"]),
    ("generation", ["generation", "generate", "synthesis", "synthesize", "diffusion",
                    "生成", "合成"]),
    ("graph", ["graph", "knowledge graph", "kg", "relation", "图谱", "知识图谱"]),
    ("evaluation", ["metric", "evaluation", "judge", "assessment", "评价", "指标"]),
    ("application", ["clinical", "biomedical", "medical", "robot", "recommendation",
                     "scientific", "education", "医疗", "临床", "推荐", "教育"]),
]

KIND_LABEL = {
    "en": {"background": "Background", "problem": "Problem", "gap": "Gap",
           "contribution": "Contribution", "method": "Method", "result": "Result",
           "limitation": "Limitation"},
    "zh": {"background": "背景", "problem": "问题", "gap": "空白",
           "contribution": "贡献", "method": "方法", "result": "结果",
           "limitation": "局限"},
}


def norm_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


def surname(entry):
    authors = entry.get("authors") or []
    if not authors:
        return ""
    a = str(authors[0]).strip()
    if "," in a:
        return a.split(",")[0].strip()
    toks = re.findall(r"[A-Za-z\u4e00-\u9fff'’\-]+", a)
    if not toks:
        return ""
    if len(toks) >= 2 and len(toks[-1]) <= 3 and toks[-1].isupper():
        return toks[-2]
    return toks[-1]


def short_author(entry, style="ieee"):
    s = surname(entry)
    if not s:
        return entry.get("bibkey") or "Anon"
    n = len(entry.get("authors") or [])
    if n >= 3:
        return "%s et al." % s
    if n == 2:
        s2 = surname({"authors": entry["authors"][1:]})
        return "%s and %s" % (s, s2)
    return s


def make_lookup(entries):
    by_key, by_num, by_author_year = {}, {}, {}
    for e in entries:
        k = str(e.get("bibkey") or "").lower()
        if k:
            by_key[k] = e
        for num in (e.get("index"), e.get("printed_number")):
            if num is not None:
                by_num[str(num)] = e
        s = surname(e).lower()
        y = str(e.get("year") or "")
        if s:
            by_author_year.setdefault((s, y), []).append(e)
    return {"by_key": by_key, "by_num": by_num, "by_author_year": by_author_year,
            "entries": entries}


def _expand_numeric(inner):
    nums = []
    for part in re.split(r"\s*[,;]\s*", inner):
        m = re.match(r"(\d+)\s*[–—-]\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 0 < b - a <= 30:
                nums.extend(range(a, b + 1))
            else:
                nums.extend([a, b])
        else:
            for x in re.findall(r"\d+", part):
                nums.append(int(x))
    return nums


def extract_markers(text):
    """返回所有引用标记：{raw, kind, keys/numbers, start, end}。"""
    out = []
    for m in AT_RE.finditer(text):
        keys = [re.sub(r"^@", "", x).strip()
                for x in re.split(r"\s*[;,]\s*", m.group(1)) if x.strip()]
        out.append({"raw": m.group(0), "kind": "at", "keys": keys,
                    "start": m.start(), "end": m.end()})
    for m in CITE_RE.finditer(text):
        keys = [x.strip() for x in m.group(1).split(",") if x.strip()]
        out.append({"raw": m.group(0), "kind": "latex", "keys": keys,
                    "start": m.start(), "end": m.end()})
    for m in NUM_RE.finditer(text):
        out.append({"raw": m.group(0), "kind": "numeric",
                    "numbers": _expand_numeric(m.group(1)),
                    "start": m.start(), "end": m.end()})
    for m in KEY_BRACKET_RE.finditer(text):
        out.append({"raw": m.group(0), "kind": "key", "keys": [m.group(1).strip()],
                    "start": m.start(), "end": m.end()})
    for m in AUTHOR_YEAR_RE.finditer(text):
        out.append({"raw": m.group(0), "kind": "author_year",
                    "author": m.group(1), "year": m.group(2),
                    "start": m.start(), "end": m.end()})
    for m in AUTHOR_YEAR_GROUP_RE.finditer(text):
        pairs = []
        for seg in re.split(r"\s*;\s*", m.group(1)):
            mm = re.match(r"\s*([A-Z][A-Za-z'’\-]+)(?:\s+et al\.?)?,\s*"
                          r"((?:19|20)\d{2}[a-z]?)\s*$", seg)
            if mm:
                pairs.append([mm.group(1), mm.group(2)])
        if pairs:
            out.append({"raw": m.group(0), "kind": "author_year_group",
                        "pairs": pairs, "start": m.start(), "end": m.end()})
    for m in NARRATIVE_RE.finditer(text):
        out.append({"raw": m.group(0), "kind": "narrative",
                    "author": m.group(1), "year": m.group(2),
                    "start": m.start(), "end": m.end()})
    out.sort(key=lambda x: x["start"])
    # 去掉被更长标记包含的重复项（如 [@key] 被 key 规则再次匹配）
    clean = []
    for x in out:
        if any(y is not x and y["start"] <= x["start"] and y["end"] >= x["end"]
               and (y["end"] - y["start"]) > (x["end"] - x["start"]) for y in out):
            continue
        clean.append(x)
    return clean


def resolve_markers(text, lookup, num_map=None):
    """把标记解析成文献条目；返回 (resolved, unresolved)。

    num_map：成稿后的显示编号 -> 条目（优先于文献库原始序号）。
    """
    resolved, unresolved = [], []
    num_map = num_map or {}
    seen = set()
    for m in extract_markers(text):
        keys = []
        if m["kind"] in ("at", "latex", "key"):
            for k in m.get("keys") or []:
                e = lookup["by_key"].get(str(k).lower())
                if e:
                    keys.append(e)
                else:
                    # 兼容 authorYear 形式的 key
                    mm = re.match(r"([A-Za-z]+)(\d{4})$", str(k))
                    if mm:
                        cands = lookup["by_author_year"].get(
                            (mm.group(1).lower(), mm.group(2)), [])
                        if len(cands) == 1:
                            keys.append(cands[0])
                        else:
                            unresolved.append({"marker": m["raw"], "reason": "未知 key %s" % k})
                    else:
                        unresolved.append({"marker": m["raw"], "reason": "未知 key %s" % k})
        elif m["kind"] == "numeric":
            for n in m.get("numbers") or []:
                e = num_map.get(str(n)) or lookup["by_num"].get(str(n))
                if e:
                    keys.append(e)
                else:
                    unresolved.append({"marker": m["raw"],
                                       "reason": "文献表无编号 %s" % n})
        elif m["kind"] == "author_year_group":
            for author, year in m.get("pairs") or []:
                cands = lookup["by_author_year"].get((author.lower(), year), [])
                if len(cands) == 1:
                    keys.append(cands[0])
                elif len(cands) > 1:
                    unresolved.append({"marker": m["raw"],
                                       "reason": "同名同年多条，需具体化"})
                else:
                    unresolved.append({"marker": "%s, %s" % (author, year),
                                       "reason": "文献库无匹配作者-年份"})
        else:
            cands = lookup["by_author_year"].get(
                (str(m.get("author", "")).lower(), str(m.get("year", ""))), [])
            if len(cands) == 1:
                keys.append(cands[0])
            elif len(cands) > 1:
                unresolved.append({"marker": m["raw"],
                                   "reason": "同名同年多条，需具体化"})
            else:
                unresolved.append({"marker": m["raw"],
                                   "reason": "文献库无匹配作者-年份"})
        uniq = []
        for e in keys:
            if e["bibkey"] not in [x["bibkey"] for x in uniq]:
                uniq.append(e)
        if uniq:
            resolved.append({"marker": m, "entries": uniq})
            for e in uniq:
                seen.add(e["bibkey"])
        elif not keys and m["kind"] in ("numeric", "author_year", "narrative"):
            pass
    return resolved, unresolved


def classify_sentence(sent, section=""):
    s = sent.lower()
    sec = (section or "").lower()
    cjk = len(re.findall(r"[\u4e00-\u9fff]", sent))
    words = len(re.findall(r"[A-Za-z]+", sent)) + cjk // 2
    if words < 6:
        return None
    if re.search(r"\b(contributions?|we (propose|introduce|present|develop|design|release|contribute|make))\b", s) or \
            re.search(r"(本文|我们).{0,12}(提出|提出一种|构建|发布|贡献|设计)", sent):
        return "contribution"
    if re.search(r"(实验表明|实验显示|结果表明|results? show|we (show|demonstrate|find))", sent, re.I):
        return "result"
    if re.search(r"\b(however|remains?|limited|lack|fail|cannot|struggle|unable|overlook|suffer|absence|not yet|gap|challenge)\b", s) or \
            re.search(r"(然而|仍有|尚未|缺乏|不足|无法|难以|挑战|空白)", sent):
        if any(k in sec for k in ("introduction", "related", "background", "引言", "相关", "背景")):
            return "gap"
        return "problem"
    if re.search(r"\b(outperform|improve[sd]?|achiev|accuracy|f1|bleu|rouge|results? show|demonstrat|significan)\b", s) or \
            re.search(r"(提升|优于|达到|准确率|实验结果|实验表明|实验显示|结果表明|显著)", sent):
        return "result"
    if re.search(r"\b(we (use|adopt|build|train|fine-tune|combine|formulate|compute)|our (method|approach|framework|model|pipeline))\b", s) or \
            any(k in sec for k in ("method", "approach", "方法")):
        return "method"
    if re.search(r"\b(recent|increasing|emerged|important|widely|growing|advance|demand)\b", s) or \
            re.search(r"(近年来|日益|广泛关注|快速发展)", sent):
        return "background"
    if re.search(r"\b(limitation|future work|restricted|only works?|fails? to)\b", s) or \
            any(k in sec for k in ("conclusion", "discussion", "结论", "讨论")):
        return "limitation"
    return None


def citation_numbers(sent):
    return [x for x in re.findall(
        r"(?<![\w.])(\d+(?:\.\d+)?\s*(?:%|％|×|x\b|倍|k\b|K\b|M\b))", sent)]


def build(pack):
    """在 ingest pack 上补充证据包字段，返回同一 dict。"""
    entries = pack.get("bibliography") or []
    lookup = make_lookup(entries)
    blocks = pack.get("blocks") or []
    language = pack.get("language") or "en"
    label = KIND_LABEL.get(language, KIND_LABEL["en"])

    # 1) 每个块的引用上下文
    contexts = []
    facts = []
    for b in blocks:
        text = b.get("text") or ""
        if not text or b.get("type") in ("heading", "reference"):
            continue
        if re.match(r"^\s*(source|note|说明|注)[:：]", text, re.I):
            continue
        if re.search(r"(仅作本地测试|local test|not the platform|verbatim for local|"
                     r"合成 mock|虚构论文|测试用合成值|不是任何真实论文|"
                     r"synthetic mock|not a real paper)", text, re.I):
            continue
        sec = b.get("section") or ""
        for sent in ingest_mod.split_sentences(text):
            res, unres = resolve_markers(sent, lookup)
            keys = []
            for r in res:
                for e in r["entries"]:
                    if e["bibkey"] not in keys:
                        keys.append(e["bibkey"])
            kind = classify_sentence(sent, sec)
            nums = citation_numbers(sent)
            if res or kind:
                ctx = {
                    "doc_id": b.get("doc_id"), "page": b.get("page"),
                    "block_id": b.get("id"), "section": sec,
                    "sentence": sent, "quote": sent,
                    "citation_keys": keys, "numbers": nums,
                }
                contexts.append(ctx)
                for e in [x for r in res for x in r["entries"]]:
                    e.setdefault("contexts", []).append({
                        "page": b.get("page"), "block_id": b.get("id"),
                        "section": sec, "sentence": sent, "quote": sent,
                    })
            if kind:
                facts.append({
                    "id": "fact-%d" % (len(facts) + 1),
                    "kind": kind,
                    "text": sent,
                    "quote": sent,
                    "doc_id": b.get("doc_id"),
                    "page": b.get("page"),
                    "block_id": b.get("id"),
                    "section": sec,
                    "citation_keys": keys,
                    "numbers": nums,
                    "source": (b.get("doc_id") or "") + (
                        (":p%s" % b.get("page")) if b.get("page") else ""),
                })
    # 2) 摘要句子也进入背景/贡献候选（去重）
    abstract = (pack.get("paper") or {}).get("abstract") or ""
    if abstract:
        for sent in ingest_mod.split_sentences(abstract)[:12]:
            if len(sent) < 40:
                continue
            if re.search(r"(合成 mock|虚构论文|测试用合成值|不是任何真实论文|"
                         r"synthetic mock|not a real paper)", sent, re.I):
                continue
            if any(norm_ws(sent) == f["text"] for f in facts):
                continue
            kind = classify_sentence(sent, "Abstract") or "background"
            ab = _find_quote_block(pack, sent)
            facts.append({
                "id": "fact-%d" % (len(facts) + 1), "kind": kind, "text": sent,
                "quote": sent, "doc_id": "paper",
                "page": ab.get("page") if ab else 1,
                "block_id": ab.get("id") if ab else (pack.get("paper") or {}).get("abstract_block"),
                "section": "Abstract", "citation_keys": [], "numbers": citation_numbers(sent),
                "source": "paper:abstract",
            })

    # 3) 分类汇总、限量
    by_kind = {}
    for f in facts:
        by_kind.setdefault(f["kind"], []).append(f)
    limits = {"background": 30, "problem": 20, "gap": 25, "contribution": 15,
              "method": 25, "result": 25, "limitation": 15}
    selected = []
    for kind, items in by_kind.items():
        # 优先含引用、含数字、来自 Intro/Related/Experiment 的句子
        items.sort(key=lambda f: (
            -(1 if f["citation_keys"] else 0),
            -(1 if f["numbers"] else 0),
            -(1 if any(k in (f["section"] or "").lower() for k in
                       ("introduction", "related", "experiment", "result",
                        "引言", "相关", "实验", "结果")) else 0),
            len(f["text"]),
        ))
        selected.extend(items[:limits.get(kind, 20)])
    selected.sort(key=lambda f: (f.get("doc_id") or "", f.get("page") or 0,
                                 str(f.get("block_id") or "")))
    for i, f in enumerate(selected):
        f["id"] = "fact-%d" % (i + 1)
    _ensure_quote_locations(pack, selected)

    # 4) 贡献候选
    pack["citation_contexts"] = contexts
    contributions = _pick_contributions(selected, pack)
    # 5) 空白候选
    gaps = _pick_gaps(selected, contributions)
    # 6) 相关工作分组（依赖 citation_contexts）
    groups = _build_groups(pack, lookup)
    # 7) 贡献-结果对照候选
    cont_map = _contribution_map(contributions, selected, pack)
    # 8) claim 候选
    claims = _claim_candidates(selected, pack, label)
    # 9) 证据种子
    evidence = _seed_evidence(pack, contributions, gaps, entries)
    # 10) 覆盖统计
    coverage = _coverage(pack, groups)

    pack.update({
        "source_facts": selected,
        "facts_by_kind": {k: [f for f in selected if f["kind"] == k]
                          for k in limits},
        "citation_contexts": contexts,
        "contributions": contributions,
        "gaps": gaps,
        "related_work_groups": groups,
        "comparison_matrix": _matrix(groups, lookup),
        "contribution_map": cont_map,
        "claim_candidates": claims,
        "evidence_seed": evidence,
        "coverage": coverage,
    })
    if not selected:
        pack.setdefault("warnings", []).append("未提取到可用事实句：材料可能为空或为扫描件")
    return pack


def _pick_contributions(facts, pack):
    cands = [f for f in facts if f["kind"] == "contribution"]
    # 优先论文 Introduction 里的 contributions 段落
    out, seen = [], set()
    for f in cands:
        key = norm_ws(f["text"]).lower()[:120]
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "id": "C%d" % (len(out) + 1), "text": f["text"], "quote": f["quote"],
            "page": f.get("page"), "block_id": f.get("block_id"),
            "doc_id": f.get("doc_id"), "section": f.get("section"),
            "citation_keys": f.get("citation_keys") or [],
            "numbers": f.get("numbers") or [],
            "source": "source_fact", "status": "candidate",
        })
        if len(out) >= 8:
            break
    # 摘要中的 "we introduce" 也保留
    return out


def _pick_gaps(facts, contributions):
    gaps = [f for f in facts if f["kind"] == "gap"]
    out = []
    for f in gaps[:10]:
        support = f.get("citation_keys") or []
        addr = []
        for c in contributions:
            overlap = _overlap(f["text"], c["text"])
            if overlap >= 2:
                addr.append(c["id"])
        out.append({
            "id": "G%d" % (len(out) + 1),
            "gap": f["text"], "quote": f["quote"],
            "page": f.get("page"), "block_id": f.get("block_id"),
            "doc_id": f.get("doc_id"), "section": f.get("section"),
            "supporting_works": support,
            "supported": bool(support),
            "common_limitation": f["text"],
            "how_addressed": addr,
            "status": "supported" if support else "author_judgment",
        })
    return out


def _overlap(a, b):
    ta = {w.lower() for w in re.findall(r"[A-Za-z\u4e00-\u9fff]{3,}", a or "")}
    tb = {w.lower() for w in re.findall(r"[A-Za-z\u4e00-\u9fff]{3,}", b or "")}
    return len(ta & tb)


def _route_of(entry):
    text = " ".join([str(entry.get("title") or ""),
                     str(entry.get("journal") or ""),
                     str(entry.get("raw") or "")]).lower()
    best, best_n = None, 0
    for route, pats in ROUTE_LEXICON:
        n = sum(1 for p in pats if p in text)
        if n > best_n:
            best, best_n = route, n
    return best


def _build_groups(pack, lookup):
    entries = pack.get("bibliography") or []
    language = pack.get("language") or "en"
    groups = []
    # A. 优先沿用论文 Related Work 小节
    rw_secs = [s for s in _all_sections(pack)
               if re.search(r"related\s*work|literature\s*review|相关工作|文献综述",
                            s.get("title") or "", re.I)
               and s.get("kind") != "outline"]
    if rw_secs and entries:
        # 选“有子节且有引用上下文”的 Related Work，而不是提纲里的同名占位
        best = None
        for s in rw_secs:
            sub = _subsections(pack, s)
            n_ctx = 0
            for c in pack.get("citation_contexts") or []:
                if c.get("section") == s.get("title") or any(
                        c.get("section") == x.get("title") for x in sub):
                    n_ctx += 1
            score = (1 if sub else 0, n_ctx, len(sub))
            if best is None or score > best[0]:
                best = (score, s, sub)
        if best:
            _, rw_sec, sub = best
            if sub:
                for i, s in enumerate(sub):
                    members, details = _members_in_section(pack, s, lookup)
                    if members:
                        groups.append(_group_obj(
                            i + 1, s.get("title") or "Group %d" % (i + 1),
                            members, details, language, source="paper_related_work"))
            else:
                members, details = _members_in_section(pack, rw_sec, lookup)
                if members:
                    groups.append(_group_obj(
                        1, rw_sec.get("title") or "Related Work",
                        members, details, language, source="paper_related_work"))
    # B. 题名路线聚类补齐
    grouped = {k for g in groups for k in g["members"]}
    buckets = {}
    for e in entries:
        if e["bibkey"] in grouped:
            continue
        route = _route_of(e) or "other"
        buckets.setdefault(route, []).append(e)
    idx = len(groups) + 1
    for route, items in sorted(buckets.items(), key=lambda x: -len(x[1])):
        if len(items) < 2 and groups:
            continue
        members = [e["bibkey"] for e in items[:10]]
        details = [_member_detail(e, lookup) for e in items[:10]]
        name = _route_name(route, language)
        groups.append(_group_obj(idx, name, members, details, language,
                                 source="title_route"))
        idx += 1
    # C. 仍未被分组的条目
    grouped = {k for g in groups for k in g["members"]}
    rest = [e for e in entries if e["bibkey"] not in grouped]
    if rest:
        members = [e["bibkey"] for e in rest[:10]]
        groups.append(_group_obj(idx, "其他相关工作" if language == "zh" else "Other related work",
                                 members, [_member_detail(e, lookup) for e in rest[:10]],
                                 language, source="remainder"))
    for g in groups:
        g["dimension"] = g.get("dimension") or ""
    return groups


def _all_sections(pack):
    out = []
    for doc_id, d in (pack.get("docs") or {}).items():
        for s in d.get("sections") or []:
            item = dict(s)
            item["doc_id"] = doc_id
            item["kind"] = d.get("kind")
            item["format"] = d.get("format")
            out.append(item)
    return out


def _subsections(pack, parent):
    """返回父节之后、下一个同级/更高级标题之前的子节（支持编号与无编号）。"""
    secs = _all_sections(pack)
    doc_id = parent.get("doc_id")
    p_level = int(parent.get("level") or 1)
    p_title = parent.get("title") or ""
    start = None
    for i, s in enumerate(secs):
        if s.get("doc_id") != doc_id:
            continue
        if s.get("title") == p_title and (s.get("block_id") == parent.get("block_id")):
            start = i
            break
    if start is None:
        return []
    out = []
    for s in secs[start + 1:]:
        if s.get("doc_id") != doc_id:
            break
        title = s.get("title") or ""
        level = int(s.get("level") or 1)
        if not title:
            continue
        if level <= p_level:
            break
        out.append(s)
    return out[:10]


def _members_in_section(pack, sec, lookup):
    title = sec.get("title") or ""
    members, details = [], []
    seen = set()
    for ctx in pack.get("citation_contexts") or []:
        s = ctx.get("section") or ""
        if not s:
            continue
        if s != title and title not in s and not s.startswith(title):
            continue
        for key in ctx.get("citation_keys") or []:
            if key in seen:
                # 追加转述句
                for d in details:
                    if d["key"] == key and ctx["sentence"] not in d["reported_claims"]:
                        d["reported_claims"].append(ctx["sentence"])
                        d["evidence"].append(_ctx_evidence(ctx))
                continue
            e = lookup["by_key"].get(str(key).lower())
            if not e:
                continue
            seen.add(key)
            members.append(e["bibkey"])
            details.append({
                "key": e["bibkey"], "title": e.get("title") or "",
                "year": e.get("year"), "venue": e.get("journal") or "",
                "reported_claims": [ctx["sentence"]],
                "evidence": [_ctx_evidence(ctx)],
            })
    return members, details


def _ctx_evidence(ctx):
    return {"page": ctx.get("page"), "block_id": ctx.get("block_id"),
            "quote": ctx.get("quote") or ctx.get("sentence"),
            "doc_id": ctx.get("doc_id"), "section": ctx.get("section")}


def _member_detail(e, lookup):
    ctxs = e.get("contexts") or []
    return {
        "key": e["bibkey"], "title": e.get("title") or "",
        "year": e.get("year"), "venue": e.get("journal") or "",
        "reported_claims": [c.get("sentence") for c in ctxs[:3]],
        "evidence": [_ctx_evidence(c) for c in ctxs[:3]],
    }


def _group_obj(idx, name, members, details, language, source):
    display = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", name or "").strip() or name
    return {
        "id": "RW%d" % idx,
        "group": display,
        "name": display,
        "source_title": name,
        "dimension": "" if language == "en" else "",
        "members": members,
        "member_details": details,
        "what_they_do": "",
        "limitations": "",
        "relation_to_this_work": "",
        "source": source,
        "status": "scaffold",
    }


def _route_name(route, language):
    zh = {
        "survey": "综述与领域梳理", "benchmark": "基准与数据集", "parsing": "文档解析与抽取",
        "multimodal": "多模态与大模型", "retrieval": "检索与增强生成",
        "generation": "生成与合成", "graph": "图与知识图谱",
        "evaluation": "评测与指标", "application": "领域应用", "other": "其他代表性工作",
    }
    en = {
        "survey": "Surveys and landscape reviews", "benchmark": "Benchmarks and datasets",
        "parsing": "Document parsing and extraction", "multimodal": "Multimodal LLMs",
        "retrieval": "Retrieval and RAG", "generation": "Generation and synthesis",
        "graph": "Graphs and knowledge graphs", "evaluation": "Evaluation and metrics",
        "application": "Domain applications", "other": "Other representative work",
    }
    return (zh if language == "zh" else en).get(route, route)


def _matrix(groups, lookup):
    rows = []
    for g in groups:
        for d in g.get("member_details") or []:
            e = lookup["by_key"].get(str(d["key"]).lower()) or {}
            rows.append({
                "group": g["group"], "key": d["key"], "title": d.get("title"),
                "year": d.get("year"), "venue": d.get("venue"),
                "reported_claim": (d.get("reported_claims") or [""])[0],
                "evidence": (d.get("evidence") or [{}])[0],
                "route": _route_of(e) or "",
                "metadata_complete": bool(d.get("title")) and bool(d.get("year")),
            })
    return rows


def _contribution_map(contributions, facts, pack):
    results = [f for f in facts if f["kind"] in ("result", "method")]
    figs = []
    for d in (pack.get("docs") or {}).values():
        for f in d.get("figures") or []:
            figs.append({"id": f.get("id"), "page": f.get("page"),
                         "caption": f.get("caption") or "", "type": "figure"})
        for t in d.get("tables") or []:
            figs.append({"id": t.get("id"), "page": t.get("page"),
                         "caption": t.get("caption") or "", "type": "table"})
    out = []
    for c in contributions:
        best, best_score = None, 0
        for r in results:
            score = _overlap(c["text"], r["text"])
            if score > best_score:
                best, best_score = r, score
        anchors = []
        for a in figs:
            score = _overlap(c["text"], a.get("caption") or "")
            if score >= 3:
                anchors.append({"id": a["id"], "type": a["type"], "page": a["page"]})
        out.append({
            "id": "CM%d" % (len(out) + 1),
            "contribution": c["text"],
            "contribution_id": c["id"],
            "method_or_result_anchor": best["id"] if best else "",
            "anchor_quote": best["quote"] if best else "",
            "figure_or_table": anchors[:3],
            "claim_id": "",
            "evidence": ([{"page": best.get("page"), "block_id": best.get("block_id"),
                           "quote": best.get("quote")}] if best else []),
            "scope_caveat": "需作者确认适用范围；不得外推到材料未覆盖的数据/任务",
            "status": "candidate",
        })
    return out


def _claim_candidates(facts, pack, label):
    out = []
    for f in facts:
        if len(out) >= 40:
            break
        out.append({
            "id": "CL%d" % (len(out) + 1),
            "claim": f["text"],
            "kind": f["kind"],
            "citation_keys": f.get("citation_keys") or [],
            "evidence": [{"page": f.get("page"), "block_id": f.get("block_id"),
                          "quote": f.get("quote"), "doc_id": f.get("doc_id")}],
            "status": "supported",
            "used_in": "",
        })
    return out


def _find_quote_block(pack, quote):
    q = norm_ws(quote).lower()
    if not q:
        return None
    for b in pack.get("blocks") or []:
        if q in norm_ws(b.get("text")).lower():
            return b
    return None


def _best_quote(pack, quote):
    """返回 (block, 可回查片段)：优先整句；跨块时取最长可匹配片段。"""
    b = _find_quote_block(pack, quote)
    if b:
        return b, quote
    try:
        from difflib import SequenceMatcher
    except Exception:
        return None, quote
    q = norm_ws(quote)
    best = (0, None, "")
    for b in pack.get("blocks") or []:
        bt = norm_ws(b.get("text"))
        if not bt:
            continue
        sm = SequenceMatcher(None, q.lower(), bt.lower())
        for m in sm.get_matching_blocks():
            if m.size > best[0]:
                best = (m.size, b, q[m.a:m.a + m.size])
    if best[0] >= 40:
        return best[1], best[2]
    return None, quote


def _ensure_quote_locations(pack, facts):
    """把跨块句子的 quote 收敛为可回查片段，保证证据不因块拼接而失效。"""
    block_by_id = {b.get("id"): b for b in pack.get("blocks") or []}
    for f in facts:
        b = block_by_id.get(f.get("block_id"))
        q = f.get("quote") or f.get("text") or ""
        if b and norm_ws(q).lower() in norm_ws(b.get("text")).lower():
            continue
        nb, frag = _best_quote(pack, q)
        if nb:
            f["block_id"] = nb.get("id")
            f["page"] = nb.get("page")
            f["quote"] = frag
            if f.get("text") == q:
                f["text"] = frag
    return facts


def _seed_evidence(pack, contributions, gaps, entries):
    out = []
    paper = pack.get("paper") or {}
    if paper.get("title"):
        out.append({"field": "paper_metadata", "claim": "论文标题",
                    "page": 1, "block_id": paper.get("title_block"),
                    "quote": paper.get("title_quote") or paper["title"]})
    if paper.get("abstract"):
        sents = ingest_mod.split_sentences(paper["abstract"])
        q = sents[0] if sents else paper["abstract"][:300]
        b, frag = _best_quote(pack, q)
        out.append({"field": "paper_metadata", "claim": "摘要首句",
                    "page": b.get("page") if b else 1,
                    "block_id": b.get("id") if b else None, "quote": frag})
    for c in contributions[:5]:
        out.append({"field": "contributions", "claim": c["text"],
                    "page": c.get("page"), "block_id": c.get("block_id"),
                    "quote": c.get("quote")})
    for g in gaps[:3]:
        out.append({"field": "research_gap", "claim": g["gap"],
                    "page": g.get("page"), "block_id": g.get("block_id"),
                    "quote": g.get("quote")})
    for e in entries[:3]:
        q = e.get("ref_quote") or e.get("raw") or ""
        b, frag = _best_quote(pack, q[:300])
        out.append({"field": "citations", "claim": e.get("title") or e["bibkey"],
                    "page": b.get("page") if b else e.get("ref_page"),
                    "block_id": b.get("id") if b else None,
                    "quote": frag})
    return out


def _coverage(pack, groups):
    entries = pack.get("bibliography") or []
    cited = set()
    for c in pack.get("citation_contexts") or []:
        cited.update(c.get("citation_keys") or [])
    missing = []
    for e in entries:
        lack = []
        if not e.get("authors"):
            lack.append("authors")
        if not e.get("year"):
            lack.append("year")
        if not e.get("title"):
            lack.append("title")
        if not e.get("journal"):
            lack.append("venue")
        if lack:
            missing.append({"key": e["bibkey"], "missing": lack})
    grouped = {k for g in groups for k in g["members"]}
    return {
        "library_entries": len(entries),
        "entries_with_context": len(cited),
        "entries_grouped": len(grouped),
        "entries_ungrouped": [e["bibkey"] for e in entries if e["bibkey"] not in grouped],
        "metadata_incomplete": missing,
        "groups": len(groups),
        "key_works": sorted(cited)[:20],
    }
