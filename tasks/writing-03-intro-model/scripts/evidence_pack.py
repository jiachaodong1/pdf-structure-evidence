#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
证据包构建（model-first v3 的核心）。

只做三件事：
1. 把输入材料整理成可按 block/page/quote 回查的证据条目；
2. 为每个语义字段给出字段要求、写作大纲、可用证据、示例结构与自查清单；
3. 所有语义字段保持 pending，不生成任何正文句子。

写作由 Harness 模型完成：模型读取 evidence_pack.json / answers.template.json 后，
在 answers.json 中真实写作；脚本只负责合并与校验。
"""

import json
import re

import pack_builder as pb

# 语义字段：必须由模型写作，脚本不自动填正文
SEMANTIC_FIELDS = [
    "introduction", "related_work", "background", "research_gap",
    "gap_derivation", "contributions", "related_work_groups",
    "contribution_map", "claim_ledger", "comparison_matrix", "timeline",
    "citations", "evidence", "bibliography",
]

# 结构字段：可直接从材料确定，不含正文判断
STRUCTURAL_FIELDS = [
    "paper_metadata", "abstract", "outline", "input_stats", "sources",
    "language", "citation_style", "status", "uncertainty", "change_log",
    "evidence_report", "review_flags", "writing_report",
    "title", "authors", "keywords", "year", "venue", "doi",
]

LIST_FIELDS = {
    "contributions", "related_work_groups", "contribution_map", "claim_ledger",
    "comparison_matrix", "timeline", "citations", "evidence", "bibliography",
    "gap_derivation",
}

FIELD_LABEL = {
    "en": {
        "introduction": "Introduction",
        "related_work": "Related Work",
        "background": "Research background",
        "research_gap": "Research gap",
        "gap_derivation": "Gap derivation record",
        "contributions": "Contributions",
        "related_work_groups": "Related-work groups",
        "contribution_map": "Contribution-evidence map",
        "claim_ledger": "Claim-citation-evidence ledger",
        "comparison_matrix": "Comparison matrix",
        "timeline": "Timeline",
        "citations": "Citations",
        "evidence": "Evidence table",
        "bibliography": "Bibliography",
    },
    "zh": {
        "introduction": "引言",
        "related_work": "相关工作",
        "background": "研究背景",
        "research_gap": "研究空白",
        "gap_derivation": "空白推导记录",
        "contributions": "贡献",
        "related_work_groups": "相关工作分组",
        "contribution_map": "贡献-证据对照",
        "claim_ledger": "论断-引用-证据账本",
        "comparison_matrix": "比较矩阵",
        "timeline": "时间线",
        "citations": "引用列表",
        "evidence": "证据表",
        "bibliography": "参考文献表",
    },
}


def clip(text, n=360):
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def locator(item):
    page = item.get("page")
    bid = item.get("block_id") or item.get("id")
    if page and bid:
        return "p%s/%s" % (page, bid)
    if bid:
        return str(bid)
    return item.get("section") or ""


def _fact_eid(f):
    return "F%s" % re.sub(r"^fact-", "", str(f.get("id") or ""))


def _fact_evidence(f, quote_len=320):
    return {
        "eid": _fact_eid(f),
        "kind": f.get("kind"),
        "text": clip(f.get("text"), 420),
        "quote": clip(f.get("quote") or f.get("text"), quote_len),
        "locator": locator(f),
        "page": f.get("page"),
        "block_id": f.get("block_id"),
        "doc_id": f.get("doc_id"),
        "section": f.get("section") or "",
        "citation_keys": list(f.get("citation_keys") or []),
        "numbers": list(f.get("numbers") or []),
    }


def _ctx_evidence(ctx, eid):
    return {
        "eid": eid,
        "kind": "citation_context",
        "text": clip(ctx.get("sentence"), 320),
        "quote": clip(ctx.get("sentence"), 320),
        "locator": locator(ctx),
        "page": ctx.get("page"),
        "block_id": ctx.get("block_id"),
        "doc_id": ctx.get("doc_id"),
        "section": ctx.get("section") or "",
        "citation_keys": list(ctx.get("citation_keys") or []),
    }


def _entries_with_context(entries, limit=40):
    out = []
    for e in entries[:limit]:
        ctxs = e.get("contexts") or []
        out.append({
            "key": e.get("bibkey"),
            "authors": e.get("authors") or [],
            "year": e.get("year"),
            "title": e.get("title") or "",
            "venue": e.get("journal") or "",
            "doi": e.get("doi") or "",
            "type": e.get("type") or "",
            "raw": clip(e.get("raw"), 500),
            "contexts": [{
                "section": c.get("section") or "",
                "locator": locator(c),
                "quote": clip(c.get("sentence") or c.get("quote"), 320),
            } for c in ctxs[:3]],
        })
    return out


def _group_evidence(groups, limit=40):
    out = []
    for g in groups:
        for d in g.get("member_details") or []:
            if len(out) >= limit:
                return out
            for i, ev in enumerate((d.get("evidence") or [])[:2]):
                out.append({
                    "eid": "RW%s-%s-%d" % (g.get("id", ""), d.get("key"), i + 1),
                    "kind": "group_member_claim",
                    "text": clip((d.get("reported_claims") or [""])[i]
                                 if i < len(d.get("reported_claims") or []) else ev.get("quote"), 360),
                    "quote": clip(ev.get("quote"), 360),
                    "locator": locator(ev),
                    "page": ev.get("page"),
                    "block_id": ev.get("block_id"),
                    "doc_id": ev.get("doc_id"),
                    "section": ev.get("section") or g.get("group") or "",
                    "citation_keys": [d.get("key")] if d.get("key") else [],
                    "group_id": g.get("id"),
                    "group": g.get("group"),
                })
    return out


def _figures(pack, limit=20):
    out = []
    for doc_id, d in (pack.get("docs") or {}).items():
        for f in (d.get("figures") or []) + (d.get("tables") or []):
            out.append({
                "eid": "FIG-%s" % (f.get("id") or len(out) + 1),
                "kind": "figure_or_table_caption",
                "text": clip(f.get("caption"), 320),
                "quote": clip(f.get("caption"), 320),
                "locator": locator(f),
                "page": f.get("page"),
                "block_id": f.get("id"),
                "doc_id": doc_id,
                "section": f.get("caption") or "",
                "citation_keys": [],
            })
            if len(out) >= limit:
                return out
    return out


def _dedupe_evidence(items, limit):
    out, seen = [], set()
    for x in items:
        sig = (x.get("block_id"), (x.get("quote") or "")[:80])
        if sig in seen:
            continue
        seen.add(sig)
        out.append(x)
        if len(out) >= limit:
            break
    return out


def _facts_by_kind(pack, kinds, limit):
    items = []
    for k in kinds:
        items.extend([f for f in (pack.get("source_facts") or []) if f.get("kind") == k])
    return [_fact_evidence(f) for f in items[:limit]]


def _keys_of(items):
    keys = []
    for x in items:
        for k in x.get("citation_keys") or []:
            if k not in keys:
                keys.append(k)
    return keys


def _example_shape(field):
    shapes = {
        "introduction": {
            "type": "string",
            "shape": "<4-6 段目标语言正文：领域脉络(1-2 条代表引用) → 具体技术约束/失败模式 → "
                     "为什么现在仍缺什么 → 由已引工作推出的空白 → 本文做法与范围 → 贡献概览；"
                     "引用写在具体论断后，用 [@bibkey]>",
        },
        "related_work": {
            "type": "string",
            "shape": "<2-5 个分组，每组一段：比较维度 → 代表工作与做法(引全) → 结论/适用条件 → "
                     "共同局限 → 与本文关系；组间在同一维度比较取舍，不按时间逐篇罗列；"
                     "引用用 [@bibkey]>",
        },
        "background": {
            "type": "string",
            "shape": "<研究背景段落：领域事实 → 具体问题/约束 → 为什么现在值得做；引用落在论断上>",
        },
        "research_gap": {
            "type": "string",
            "shape": "<1-2 段：已引工作的共同限制/未覆盖场景/冲突结论 → 仍未解决的具体问题 → "
                     "本文如何对应；点名 supporting works>",
        },
        "gap_derivation": {
            "type": "list[object]",
            "shape": '[{"id": "G1", "gap": "<空白表述>", "gap_type": '
                     '"shared_limitation|uncovered_setting|conflicting_evidence|evaluation_blind_spot", '
                     '"supporting_works": ["<bibkey>"], "common_limitation": "<共同限制>", '
                     '"how_addressed": ["C1"], "evidence": [{"block_id": "<id>", "quote": "<逐字>"}], '
                     '"status": "supported|author_judgment"}]',
        },
        "contributions": {
            "type": "list[object]",
            "shape": '[{"id": "C1", "text": "<做了什么 + 范围边界>", '
                     '"anchor": "<section/table/figure/block_id>", '
                     '"anchor_quote": "<材料逐字句>", "status": "verified|candidate"}]',
        },
        "related_work_groups": {
            "type": "list[object]",
            "shape": '[{"id": "RW1", "group": "<路线名>", "dimension": "<比较维度>", '
                     '"members": ["<bibkey>"], "what_they_do": "<准确转述，带 [@key]>", '
                     '"conditions_or_limits": "<适用条件 + 共同局限>", '
                     '"relation_to_this_work": "<继承/改变/不比较>"}]',
        },
        "contribution_map": {
            "type": "list[object]",
            "shape": '[{"id": "CM1", "contribution_id": "C1", "contribution": "<贡献句>", '
                     '"method_or_result_anchor": "<block_id/section>", '
                     '"anchor_quote": "<逐字>", "figure_or_table": ["<table/figure id>"], '
                     '"scope_caveat": "<适用边界>"}]',
        },
        "claim_ledger": {
            "type": "list[object]",
            "shape": '[{"id": "CL1", "claim": "<正文关键论断>", '
                     '"kind": "background|problem|gap|method|result|contribution|comparison", '
                     '"citation_keys": ["<bibkey>"], '
                     '"evidence": [{"block_id": "<id>", "quote": "<逐字>"}], '
                     '"status": "supported|author_judgment", "used_in": "introduction"}]',
        },
        "comparison_matrix": {
            "type": "list[object]",
            "shape": '[{"group": "<路线>", "key": "<bibkey>", "dimension": "<比较维度>", '
                     '"this_work": "<本文在此维度的取舍>", "prior": "<该工作在此维度的表现>"}]',
        },
        "timeline": {
            "type": "list[object]",
            "shape": '[{"year": 2022, "key": "<bibkey>", "group": "<路线>"}]',
        },
        "citations": {
            "type": "list[object]",
            "shape": '[{"key": "<bibkey>", "authors": ["..."], "year": 2024, '
                     '"title": "...", "venue": "...", "doi": "...", '
                     '"evidence": [{"locator": "<p/block>", "quote": "<逐字>"}]}]',
        },
        "evidence": {
            "type": "list[object]",
            "shape": '[{"field": "introduction", "block_id": "<id>", "page": 2, '
                     '"quote": "<输入材料逐字句>", "supports": "CL1"}]',
        },
        "bibliography": {
            "type": "list[object]",
            "shape": '[{"key": "<bibkey>", "authors": ["..."], "year": 2024, '
                     '"title": "...", "venue": "...", "doi": "..."}]',
        },
    }
    return shapes.get(field, {"type": "string", "shape": "<按字段要求写作>"})


def _requirements(field, zh):
    req_en = {
        "introduction": [
            "Write 4-6 paragraphs in the target language; the text must read as a paper introduction, not an outline.",
            "Paragraph 1: field context with 1-2 representative works cited; no generic 'recent years have attracted widespread attention'.",
            "Paragraph 2: a concrete technical constraint or failure mode with an observable consequence, not a vague importance statement.",
            "Paragraph 3: why the problem is actionable now and what remains missing; connect to cited work, not to intuition.",
            "Paragraph 4: the research gap derived from cited works, then the proposed approach and its scope.",
            "Close with 3-4 verifiable contributions or a clear contribution overview; each must be traceable to method/result/figure.",
            "Every non-obvious factual claim carries [@bibkey]; do not stack citations only at paragraph end.",
            "Do not invent numbers, results, datasets, or citations. Author judgment must be phrased as judgment.",
        ],
        "related_work": [
            "Organize 2-5 groups by problem setting, method route, or data/evaluation protocol; do not list papers chronologically.",
            "Each group states its comparison dimension, representative works (all cited), what they do, conditions of validity, shared limitation, and relation to this work.",
            "Paraphrase each cited work accurately; do not turn a paper's claim into a stronger claim than the source supports.",
            "Include one cross-group trade-off sentence on the same dimension (e.g., coverage vs verifiability).",
            "Name the closest prior work and state the concrete difference; do not claim novelty without this contrast.",
            "Only cite keys that exist in the evidence pack bibliography; no invented references.",
        ],
        "background": [
            "State the field context and the specific problem with citations to representative work.",
            "Explain the technical constraint and why it matters now; avoid generic importance claims.",
        ],
        "research_gap": [
            "Derive the gap from cited works: shared limitation, uncovered setting, conflicting conclusions, or evaluation blind spot.",
            "Name the supporting works explicitly and state what this work changes; add a scope caveat.",
            "If the gap is the authors' judgment rather than a cited finding, say so explicitly.",
        ],
        "gap_derivation": [
            "One object per gap; each must have supporting_works with real bibkeys or status=author_judgment.",
            "common_limitation must be traceable to the cited works; how_addressed must reference contribution ids.",
            "Include at least one evidence quote per supported gap.",
        ],
        "contributions": [
            "Write 3-4 contribution items; each states what was done (method, resource, protocol) and its scope boundary.",
            "Each item has an anchor: section, table, figure, or block_id, plus a verbatim anchor_quote from the materials.",
            "Do not claim 'first', 'state-of-the-art', or 'general' without a cited comparison and an explicit scope caveat.",
        ],
        "related_work_groups": [
            "Each group needs a dimension, members, what_they_do, conditions_or_limits, relation_to_this_work.",
            "Members must be real bibkeys and must also appear in related_work prose.",
            "Groups should be mutually distinguishable; merge overlapping groups rather than duplicating members.",
        ],
        "contribution_map": [
            "Map every contribution id to a method/result anchor and, where available, a figure or table.",
            "scope_caveat states what the evidence does not cover.",
        ],
        "claim_ledger": [
            "Record every key claim used in introduction/related_work/gap/contributions.",
            "Each claim needs citation_keys or a verbatim evidence quote; otherwise status=author_judgment and explicit judgment wording.",
            "Numbers in claims must appear verbatim in the materials.",
        ],
        "comparison_matrix": [
            "Compare groups on the same dimensions; leave a cell empty rather than inventing a value.",
        ],
        "timeline": [
            "Only include years present in the bibliography; do not infer missing years.",
        ],
        "citations": [
            "Only cite entries that exist in the input bibliography; copy authors/year/title/venue faithfully.",
            "If metadata is missing, leave it empty and record the gap in uncertainty; do not fabricate.",
        ],
        "evidence": [
            "Every quote must be copied verbatim from the input materials or bibliography raw text.",
            "Give block_id/page when available; field names the result field the evidence supports.",
        ],
        "bibliography": [
            "List only works actually cited in the prose; do not pad the list.",
        ],
    }
    req_zh = {
        "introduction": [
            "写 4-6 段目标语言正文，必须是论文引言而不是提纲。",
            "第 1 段：领域脉络 + 1-2 条代表工作引用；禁止“近年来受到广泛关注”式空转。",
            "第 2 段：具体技术约束或失败模式，写出可观察后果，不写泛泛的重要性。",
            "第 3 段：为什么现在可做、仍缺什么；必须接已引工作，不靠直觉。",
            "第 4 段：由已引工作推出研究空白，再写本文做法与适用范围。",
            "结尾给 3-4 条可核对贡献或清楚的贡献概览，每条能回到方法/结果/图表。",
            "每个非显然事实论断后写 [@bibkey]；不要只在段末堆引用。",
            "不得编造数字、结果、数据集或文献；作者判断要明确写成判断。",
        ],
        "related_work": [
            "按问题设定、方法路线或数据/评价协议分 2-5 组；不要按时间逐篇罗列。",
            "每组写：比较维度、代表工作（引全）、做法、适用条件、共同局限、与本文关系。",
            "准确转述每篇工作；不得把原文结论强化成更强的主张。",
            "至少写一句跨组、同一维度上的取舍比较（如覆盖 vs 可验证）。",
            "点名最接近的工作并写清具体差异；没有对照不得声称新颖。",
            "只引用证据包文献库中的 key，不得新增文献。",
        ],
        "background": [
            "写领域脉络与具体问题，引用代表工作。",
            "说明技术约束与为什么现在值得做，避免泛泛的重要性叙述。",
        ],
        "research_gap": [
            "空白必须由已引工作推出：共同限制、未覆盖场景、冲突结论或评价盲点。",
            "点名 supporting works，说明本文如何改变，并给适用范围。",
            "若空白是作者判断而非文献结论，必须明确说明。",
        ],
        "gap_derivation": [
            "每条空白一个对象；supporting_works 必须是真实 bibkey，或 status=author_judgment。",
            "common_limitation 必须能回到已引工作；how_addressed 必须对应贡献 id。",
            "有文献支撑的空白至少给一条证据 quote。",
        ],
        "contributions": [
            "写 3-4 条贡献；每条写清做了什么（方法/资源/协议）与范围边界。",
            "每条给锚点：章节、表、图或 block_id，并附材料逐字 anchor_quote。",
            "没有对照与范围限定，不得写“首个/最优/通用”。",
        ],
        "related_work_groups": [
            "每组必须有 dimension、members、what_they_do、conditions_or_limits、relation_to_this_work。",
            "members 必须是真实 bibkey，且必须在 related_work 正文出现。",
            "组间要能区分；重叠组应合并而不是重复成员。",
        ],
        "contribution_map": [
            "每条贡献 id 对应方法/结果锚点，有图表则补图表锚点。",
            "scope_caveat 写清证据未覆盖的范围。",
        ],
        "claim_ledger": [
            "记录引言/相关工作/空白/贡献中的每条关键论断。",
            "每条论断需 citation_keys 或逐字证据；否则 status=author_judgment 并写判断措辞。",
            "论断中的数字必须在材料中逐字出现。",
        ],
        "comparison_matrix": [
            "同一维度比较各组；没有依据的单元格留空，不编造。",
        ],
        "timeline": [
            "只使用文献库中已有的年份，不推断缺失年份。",
        ],
        "citations": [
            "只引用输入文献库中的条目；作者/年份/标题/来源照抄。",
            "元数据缺失就留空并在 uncertainty 说明，不得补造。",
        ],
        "evidence": [
            "每条 quote 必须逐字来自输入材料或文献条目原文。",
            "有 block_id/page 就写；field 指明该证据支撑的结果字段。",
        ],
        "bibliography": [
            "只列正文实际引用的文献，不凑数。",
        ],
    }
    return (req_zh if zh else req_en).get(field, [])


def _outline(field, zh):
    zh_map = {
        "introduction": [
            "1. 领域事实：谁在什么任务上做到什么（引 1-2 条代表工作）",
            "2. 具体约束/失败模式：在什么输入或条件下失效，后果是什么",
            "3. 为什么现在：新能力/新数据让问题可解，但仍缺什么",
            "4. 研究空白：由已引工作的共同限制或未覆盖场景推出",
            "5. 本文做法：一句可复述的核心主张 + 适用范围",
            "6. 贡献概览：3-4 条，与方法/结果/图表对应",
        ],
        "related_work": [
            "1. 选定 2-5 条路线，并给每组一个比较维度",
            "2. 每组：代表工作与做法（引全）",
            "3. 每组：结论/适用条件",
            "4. 每组：共同局限（空白的来源）",
            "5. 每组：与本文的继承/改变/不比较",
            "6. 收束：跨组取舍 + 最接近工作与差异",
        ],
        "research_gap": [
            "1. 已引工作的共同限制/未覆盖场景/冲突结论",
            "2. 仍未解决的具体问题（一句）",
            "3. 本文表示/方法/数据/评价如何对应",
            "4. 适用范围与不适用范围",
        ],
        "gap_derivation": [
            "1. 从证据中选 1-3 个真实缺口",
            "2. 每个缺口列 supporting works 与共同限制",
            "3. 对应贡献 id",
            "4. 给可回查证据；无文献支撑则标 author_judgment",
        ],
        "contributions": [
            "1. 方法/资源/协议各是什么",
            "2. 证据锚点：章节/表/图/block",
            "3. 范围边界：数据、语言、任务、指标",
        ],
        "related_work_groups": [
            "1. 组名与比较维度",
            "2. 成员（真实 key）",
            "3. 做法与结论",
            "4. 适用条件与共同局限",
            "5. 与本文关系",
        ],
        "contribution_map": [
            "1. 贡献 id → 方法/结果锚点",
            "2. 图表锚点（如有）",
            "3. 适用范围与反例",
        ],
        "claim_ledger": [
            "1. 从引言/相关工作/空白/贡献中抽关键论断",
            "2. 标 kind 与 used_in",
            "3. 挂 citation_keys 或逐字证据",
            "4. 作者判断显式标注",
        ],
        "evidence": [
            "1. 为每条关键论断找逐字证据",
            "2. 记录 block_id/page/section",
            "3. 标明支撑的论断 id",
        ],
    }
    en_map = {
        "introduction": [
            "1. Field facts: who does what, with 1-2 representative citations",
            "2. Concrete constraint/failure mode and its observable consequence",
            "3. Why now: new capability/data makes it actionable, what is still missing",
            "4. Gap derived from cited works' shared limits or uncovered settings",
            "5. This work: one restatable claim plus scope",
            "6. Contribution overview: 3-4 items tied to method/result/figure",
        ],
        "related_work": [
            "1. Choose 2-5 routes and one comparison dimension per group",
            "2. Per group: representative works and what they do (all cited)",
            "3. Per group: conclusions and conditions of validity",
            "4. Per group: shared limitation (source of the gap)",
            "5. Per group: inherit/change/not-comparable relation to this work",
            "6. Close with a cross-group trade-off and the closest work delta",
        ],
        "research_gap": [
            "1. Shared limitation / uncovered setting / conflicting conclusion in cited work",
            "2. The still-unresolved specific problem (one sentence)",
            "3. How this work's representation/method/data/evaluation addresses it",
            "4. Scope where it applies and where it does not",
        ],
        "gap_derivation": [
            "1. Select 1-3 real gaps from evidence",
            "2. List supporting works and the common limitation",
            "3. Map to contribution ids",
            "4. Attach verifiable evidence; mark author_judgment if uncited",
        ],
        "contributions": [
            "1. What was done: method/resource/protocol",
            "2. Evidence anchor: section/table/figure/block",
            "3. Scope boundary: data, language, task, metric",
        ],
        "related_work_groups": [
            "1. Group name and comparison dimension",
            "2. Members (real keys)",
            "3. What they do and conclude",
            "4. Conditions and shared limitation",
            "5. Relation to this work",
        ],
        "contribution_map": [
            "1. Contribution id -> method/result anchor",
            "2. Figure/table anchors when available",
            "3. Scope caveat and counterexample",
        ],
        "claim_ledger": [
            "1. Extract key claims from intro/related work/gap/contributions",
            "2. Tag kind and used_in",
            "3. Attach citation_keys or verbatim evidence",
            "4. Mark author judgment explicitly",
        ],
        "evidence": [
            "1. Find verbatim evidence for each key claim",
            "2. Record block_id/page/section",
            "3. Name the claim id it supports",
        ],
    }
    return (zh_map if zh else en_map).get(field, [])


def _checklist(field, zh):
    zh_map = {
        "introduction": [
            "背景是否指向真实脉络与具体未解决问题，而不是空转？",
            "空白是否由已引文献推出，并说明本文如何填补？",
            "引用是否落在具体论断上，而不是段末堆叠？",
            "贡献是否与本文实际方法/图表/结果一一对应？",
            "是否有材料外数字、文献或结果？",
        ],
        "related_work": [
            "是否按路线分组，而不是逐篇摘要拼接？",
            "每组是否在同一维度比较取舍，并写清适用条件与局限？",
            "是否点名最接近工作并写清差异？",
            "分组依据能否被独立复核（members 与正文一致）？",
        ],
        "research_gap": [
            "每条空白是否有 supporting works 或明确标为作者判断？",
            "是否说明本文工作与空白的对应关系？",
            "是否夸大适用范围？",
        ],
        "gap_derivation": [
            "supporting_works 是否都在文献库中？",
            "how_addressed 是否对应真实贡献 id？",
            "证据 quote 是否逐字可回查？",
        ],
        "contributions": [
            "每条贡献是否有方法/结果/图表锚点？",
            "是否写了范围边界，避免外推？",
            "是否使用无对照的“首个/最优/通用”？",
        ],
        "related_work_groups": [
            "成员是否都在文献库且出现在正文？",
            "维度是否成立，组间是否重叠？",
            "局限是否来自已引工作而非臆测？",
        ],
        "contribution_map": [
            "贡献 id 是否与 contributions 一致？",
            "锚点 quote 是否逐字可回查？",
            "scope_caveat 是否准确？",
        ],
        "claim_ledger": [
            "每条关键论断是否有引用或证据？",
            "作者判断是否显式标注？",
            "数字是否都能在材料中找到？",
        ],
        "evidence": [
            "quote 是否逐字来自材料？",
            "block_id/page 是否指向正确位置？",
            "是否覆盖了关键论断？",
        ],
    }
    en_map = {
        "introduction": [
            "Does the background point to a real line of work and a specific unresolved problem?",
            "Is the gap derived from cited work and mapped to this work?",
            "Are citations attached to specific claims rather than dumped at paragraph ends?",
            "Do contributions match the actual method/figures/results?",
            "Any number, citation, or result not present in the materials?",
        ],
        "related_work": [
            "Is the section grouped by route rather than paper-by-paper summary?",
            "Does each group compare on the same dimension and state conditions/limits?",
            "Is the closest work named with a concrete delta?",
            "Can the grouping be independently verified (members match prose)?",
        ],
        "research_gap": [
            "Does each gap have supporting works or an explicit author-judgment status?",
            "Is the mapping from gap to this work explicit?",
            "Is the scope overstated?",
        ],
        "gap_derivation": [
            "Are all supporting_works in the bibliography?",
            "Do how_addressed ids match real contributions?",
            "Are evidence quotes verbatim?",
        ],
        "contributions": [
            "Does each contribution have a method/result/figure anchor?",
            "Is the scope boundary stated?",
            "Are unsupported 'first/best/general' claims avoided?",
        ],
        "related_work_groups": [
            "Are members in the bibliography and cited in prose?",
            "Is the dimension valid and are groups non-overlapping?",
            "Are limitations derived from cited work rather than guessed?",
        ],
        "contribution_map": [
            "Do contribution ids match the contributions list?",
            "Are anchor quotes verbatim?",
            "Is scope_caveat accurate?",
        ],
        "claim_ledger": [
            "Does every key claim have a citation or evidence?",
            "Are author judgments explicit?",
            "Are all numbers found in the materials?",
        ],
        "evidence": [
            "Are quotes verbatim from the materials?",
            "Do block_id/page point to the right location?",
            "Are key claims covered?",
        ],
    }
    return (zh_map if zh else en_map).get(field, [])


def _select_field_evidence(field, pack, facts, group_ev, fig_ev, entries):
    if field == "introduction":
        items = _facts_by_kind(pack, ["background", "problem", "gap", "method",
                                      "result", "contribution"], 30)
        items += group_ev[:10]
        return _dedupe_evidence(items, 24)
    if field == "related_work":
        items = group_ev + _facts_by_kind(pack, ["gap", "problem", "method"], 12)
        return _dedupe_evidence(items, 24)
    if field in ("research_gap", "gap_derivation"):
        items = _facts_by_kind(pack, ["gap", "limitation", "problem"], 18)
        items += group_ev[:10]
        return _dedupe_evidence(items, 18)
    if field in ("contributions", "contribution_map"):
        items = _facts_by_kind(pack, ["contribution", "method", "result"], 22)
        items += fig_ev
        return _dedupe_evidence(items, 22)
    if field == "related_work_groups":
        return _dedupe_evidence(group_ev, 24)
    if field == "claim_ledger":
        items = [x for x in _facts_by_kind(pack, ["background", "problem", "gap",
                                                  "method", "result", "contribution"], 40)
                 if x.get("citation_keys") or x.get("numbers")]
        items += group_ev[:8]
        return _dedupe_evidence(items, 24)
    if field == "evidence":
        items = _facts_by_kind(pack, ["background", "problem", "gap", "method",
                                      "result", "contribution", "limitation"], 40)
        items += group_ev[:16]
        return _dedupe_evidence(items, 36)
    if field in ("citations", "bibliography"):
        return []
    if field == "comparison_matrix":
        return _dedupe_evidence(group_ev, 20)
    if field == "timeline":
        return _dedupe_evidence(group_ev, 20)
    return _facts_by_kind(pack, ["background", "problem", "gap", "method",
                                 "result", "contribution"], 20)


def build(pack):
    """返回 evidence_pack dict；不写入任何正文。"""
    language = (pack.get("language") or "en")
    zh = language == "zh"
    labels = FIELD_LABEL.get(language, FIELD_LABEL["en"])
    groups = pack.get("related_work_groups") or []
    entries = pack.get("bibliography") or []
    group_ev = _group_evidence(groups, 60)
    fig_ev = _figures(pack, 20)

    # 完整证据索引：事实 + 分组转述 + 图表题注
    all_facts = pack.get("source_facts") or []
    evidence_index = [_fact_evidence(f) for f in all_facts[:60]]
    evidence_index += group_ev[:30]
    evidence_index += fig_ev[:10]
    evidence_index = _dedupe_evidence(evidence_index, 80)

    guides = {}
    for field in SEMANTIC_FIELDS:
        items = _select_field_evidence(field, pack, all_facts, group_ev,
                                       fig_ev, entries)
        if field in ("citations", "bibliography"):
            items = []
        guides[field] = {
            "field": field,
            "label": labels.get(field, field),
            "status": "PENDING_MODEL_WRITE",
            "kind": "list" if field in LIST_FIELDS else "string",
            "required": True,
            "requirements": _requirements(field, zh),
            "outline": _outline(field, zh),
            "checklist": _checklist(field, zh),
            "example_shape": _example_shape(field),
            "evidence": items,
            "evidence_ids": [x.get("eid") for x in items],
            "citation_keys_available": _keys_of(items) if field not in (
                "citations", "bibliography") else [e.get("bibkey") for e in entries],
        }

    return {
        "schema_version": "model-first-v3",
        "case_id": pack.get("case_id"),
        "language": language,
        "citation_style": pack.get("style"),
        "paper": pack.get("paper") or {},
        "task": pack.get("task") or {},
        "materials": [m for m in (pack.get("materials") or [])
                      if m.get("kind") not in ("case", "task")],
        "evidence_index": evidence_index,
        "groups": [{
            "id": g.get("id"),
            "group": g.get("group"),
            "source": g.get("source"),
            "members": g.get("members") or [],
            "member_details": g.get("member_details") or [],
            "dimension_candidates": (["问题设定", "方法路线", "数据与评价协议",
                                      "输出表示", "适用条件"] if zh else
                                     ["problem setting", "method route",
                                      "data/evaluation protocol", "output representation",
                                      "conditions of validity"]),
            "note": ("成员与转述来自材料；维度与比较句必须由模型写作"
                     if zh else
                     "Members and paraphrases come from materials; dimensions and "
                     "comparisons must be written by the model"),
        } for g in groups],
        "bibliography": _entries_with_context(entries, 60),
        "coverage": pack.get("coverage") or {},
        "field_guides": guides,
        "warnings": list(pack.get("warnings") or []),
        "stats": {
            "materials": len([m for m in (pack.get("materials") or [])
                              if m.get("kind") not in ("case", "task")]),
            "bibliography": len(entries),
            "groups": len(groups),
            "evidence_items": len(evidence_index),
            "source_facts": len(all_facts),
            "semantic_fields_pending": list(SEMANTIC_FIELDS),
        },
        "instructions": {
            "zh": "本文件只提供证据与写作要求，不提供正文草稿。"
                  "模型必须在 answers.json 中真实写作；不得把证据句直接拼成正文，"
                  "不得编造文献、数字或结果。",
            "en": "This file provides evidence and writing requirements only, not draft prose. "
                  "The model must write real prose in answers.json; do not concatenate evidence "
                  "sentences into body text and do not invent citations, numbers, or results.",
        }.get(language, "This file provides evidence and writing requirements only."),
    }


def _compact_evidence(items, limit=12):
    """模板用证据摘要：保留 locator/quote/citation，去掉重复的 text。"""
    out = []
    for x in (items or [])[:limit]:
        item = {}
        for k in ("eid", "kind", "locator", "page", "block_id", "section"):
            if x.get(k) not in (None, "", []):
                item[k] = x.get(k)
        if x.get("quote"):
            item["quote"] = clip(x["quote"], 240)
        if x.get("citation_keys"):
            item["citation_keys"] = x["citation_keys"]
        out.append(item)
    return out


def _compact_entry(e):
    return {
        "key": e.get("key") or e.get("bibkey"),
        "authors": e.get("authors") or [],
        "year": e.get("year"),
        "title": e.get("title") or "",
        "venue": e.get("venue") or e.get("journal") or "",
        "doi": e.get("doi") or "",
        "contexts": [{"locator": c.get("locator"), "quote": clip(c.get("quote"), 240)}
                     for c in (e.get("contexts") or [])[:2]],
    }


def build_answers_template(evidence_pack):
    """生成丰富的补答模板：字段要求 + 证据 + 大纲 + 示例结构 + 自查清单。"""
    tpl = {
        "_instructions": {
            "status": "MODEL_MUST_WRITE",
            "purpose": "在 answers.json 中真实写作所有语义字段；本模板的 value 全部为 null。",
            "how_to_use": [
                "可复制本模板为 answers.json，把每个字段的 value 从 null 改成成稿。",
                "也可直接使用 answers.skeleton.json（更短），键名不变。",
                "正文引用用 [@bibkey]（只允许文献库中的 key）；compose.py 会统一为目标样式。",
                "每条关键论断在 claim_ledger 中有 citation_keys 或逐字 evidence；"
                "作者判断写 status=author_judgment 并使用判断措辞。",
                "不得把 evidence 中的句子直接拼接成正文；必须自己组织论证与比较。",
                "不得写材料中没有的数字、结果、数据集或文献。",
                "写完后运行 apply -> compose -> validate；validate.ok=true 才算完成。",
            ],
            "language": evidence_pack.get("language"),
            "citation_style": evidence_pack.get("citation_style"),
            "field_order": list(SEMANTIC_FIELDS),
        },
        "_review_checklist": [
            "背景是否指向真实脉络与具体未解决问题？",
            "相关工作是否按路线分组并在同一维度比较取舍？",
            "研究空白是否由已引文献推出并对应本文工作？",
            "贡献是否逐条对应方法/结果/图表锚点且不夸大？",
            "引用是否只来自文献库，元数据是否可回查？",
            "证据 quote 是否逐字来自材料？",
        ],
    }
    for field in SEMANTIC_FIELDS:
        g = (evidence_pack.get("field_guides") or {}).get(field) or {}
        entry = {
            "_status": "PENDING_MODEL_WRITE",
            "_requirements": g.get("requirements") or [],
            "_outline": g.get("outline") or [],
            "_evidence": _compact_evidence(g.get("evidence"), 12),
            "_citation_keys_available": (g.get("citation_keys_available") or [])[:40],
            "_example_shape": g.get("example_shape") or {},
            "_checklist": g.get("checklist") or [],
            "value": None,
        }
        if len(g.get("evidence") or []) > 12:
            entry["_evidence_note"] = "模板只列前 12 条；完整证据见 evidence_pack.json"
        if field in ("citations", "bibliography"):
            bib = evidence_pack.get("bibliography") or []
            entry["_evidence"] = [_compact_entry(e) for e in bib[:20]]
            if len(bib) > 20:
                entry["_evidence_note"] = "模板只列前 20 条；完整文献库见 evidence_pack.json"
        tpl[field] = entry
    return tpl


def build_answers_skeleton(evidence_pack):
    """短骨架：只保留字段名与 null 值，便于模型直接填写。"""
    sk = {
        "_instructions": "把 null 改成成稿。引用用 [@bibkey]，只用文献库 key；"
                         "每条关键论断在 claim_ledger 挂引用或逐字证据；"
                         "不得编造文献/数字/结果。字段要求见 evidence_pack.json 的 "
                         "field_guides 或 query.py --field <name>。",
        "_language": evidence_pack.get("language"),
        "_citation_style": evidence_pack.get("citation_style"),
    }
    for field in SEMANTIC_FIELDS:
        sk[field] = None
    return sk
