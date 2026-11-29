#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图谱查询与导出：真实查询执行、结果子图 + 支撑证据、JSON-LD / Turtle / 可读 Markdown。

查询输入（work/queries.json，由 Agent 编写查询意图与命中的节点/边）：
  [{"id": "q1", "query": "自然语言查询", "nodes": ["n1", "n4"], "edges": ["e2"],
    "answer": "依据子图的一句话答案", "unresolved": "无法确定的部分（可空）"}]

执行时自动扩展 1 跳邻域，并为子图中每个节点/边回填语料证据（quote + 段落原文节选）。

用法：
  python graph_query.py --graph out/result.json --corpus work/corpus.json --grep "关键词"
  python graph_query.py --graph out/result.json --node n1 --radius 1
  python graph_query.py --graph out/result.json --relation outperforms
  python graph_query.py --graph out/result.json --corpus work/corpus.json \
      --run-queries work/queries.json --out work/query-results.json
  python graph_query.py --graph out/result.json --export-jsonld out/graph.jsonld
  python graph_query.py --graph out/result.json --export-turtle out/graph.ttl
  python graph_query.py --graph out/result.json --export-md out/graph.md
"""

import argparse
import json
import re
import sys
from pathlib import Path


def load_json(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return json.load(f)


def norm_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


def load_corpus_text(corpus_path):
    """加载 {source_id: {paragraph_id: text}}，用于给查询结果回填证据原文。"""
    texts = {}
    try:
        corpus = load_json(corpus_path) if Path(corpus_path).exists() else None
    except Exception:
        corpus = None
    for p in (corpus or {}).get("papers", []):
        texts[p["source_id"]] = {r["paragraph_id"]: r["text"]
                                 for r in p.get("paragraphs", [])}
    return texts


def get_kg(result):
    kg = result.get("knowledge_graph", {})
    if not kg.get("nodes") and result.get("nodes"):
        kg = {"nodes": result.get("nodes", []), "edges": result.get("edges", []),
              "alignment": result.get("alignment", {}),
              "queries": result.get("queries", [])}
    return kg


def node_map(kg):
    return {n.get("id"): n for n in kg.get("nodes", [])}


def edge_map(kg):
    return {e.get("id"): e for e in kg.get("edges", [])}


def subgraph(kg, node_ids, edge_ids, radius=1):
    """返回 {nodes: [...], edges: [...]}：给定集合 + radius 跳邻域。"""
    nm, em = node_map(kg), edge_map(kg)
    selected = set(node_ids)
    if radius > 0:
        for _ in range(radius):
            for e in kg.get("edges", []):
                if e.get("source") in selected or e.get("target") in selected:
                    selected.add(e.get("source"))
                    selected.add(e.get("target"))
    edges_out = [e for e in kg.get("edges", [])
                 if e.get("id") in set(edge_ids)
                 or (e.get("source") in selected and e.get("target") in selected)]
    for e in edges_out:
        selected.add(e.get("source"))
        selected.add(e.get("target"))
    return {"nodes": [nm[i] for i in selected if i in nm], "edges": edges_out}


def attach_evidence(sub, texts, limit=3):
    """为子图节点/边回填证据：quote + 段落原文节选。"""
    ev_nodes, ev_edges = [], []
    for n in sub.get("nodes", []):
        para = (texts.get(n.get("source_id")) or {}).get(n.get("paragraph_id"))
        if para:
            ev_nodes.append({
                "node": n.get("id"), "name": n.get("name"),
                "source_id": n.get("source_id"), "paragraph_id": n.get("paragraph_id"),
                "quote": n.get("quote"), "paragraph_excerpt": norm_ws(para)[:400],
            })
    for e in sub.get("edges", []):
        para = (texts.get(e.get("source_id")) or {}).get(e.get("paragraph_id"))
        if para:
            ev_edges.append({
                "edge": e.get("id"),
                "triple": "%s -[%s]-> %s" % (e.get("source"), e.get("relation"),
                                             e.get("target")),
                "condition": e.get("condition"), "evidence_kind": e.get("evidence_kind"),
                "source_id": e.get("source_id"), "paragraph_id": e.get("paragraph_id"),
                "quote": e.get("quote"), "paragraph_excerpt": norm_ws(para)[:400],
            })
    return ev_nodes[:limit], ev_edges[:limit]


def build_query_result(kg, spec, texts):
    """把一条查询规格执行成结果（子图 + 逐条证据）。"""
    sub = subgraph(kg, spec.get("nodes", []), spec.get("edges", []), radius=1)
    evn, eve = attach_evidence(sub, texts)
    unresolved = spec.get("unresolved") or []
    if isinstance(unresolved, str):
        unresolved = [unresolved]
    return {
        "id": spec.get("id"),
        "query": spec.get("query"),
        "answer": spec.get("answer", ""),
        "subgraph": sub,
        "evidence": {"nodes": evn, "edges": eve},
        "unresolved": unresolved,
    }


def auto_query_specs(kg, limit=3):
    """从已有节点/边自动生成至少 3 条真实可执行的查询。

    目的：查询是题目要求的交付物；若 Agent 预算不足或漏跑 queries.json，
    结果不应停在 queries=[]。查询只复用图中已有节点/边与原文 quote，
    不引入图外事实。
    """
    nodes = kg.get("nodes") or []
    edges = kg.get("edges") or []
    if not nodes:
        return []
    nm = node_map(kg)
    degree = {}
    for e in edges:
        for key in ("source", "target"):
            nid = e.get(key)
            degree[nid] = degree.get(nid, 0) + 1

    def rank(n):
        t = str(n.get("type") or "").lower()
        bonus = 2 if t in ("method", "task", "model", "metric", "conclusion") else 0
        return (bonus, degree.get(n.get("id"), 0))

    ordered = sorted(nodes, key=rank, reverse=True)

    def name_of(nid):
        return (nm.get(nid) or {}).get("name") or nid

    specs, used_edges = [], set()

    # q1：中心实体的直接关系
    hub = ordered[0]
    hub_id = hub.get("id")
    inc = [e for e in edges
           if hub_id in (e.get("source"), e.get("target"))]
    if inc:
        rels = []
        for e in inc[:6]:
            used_edges.add(e.get("id"))
            rels.append("%s -[%s]-> %s" % (
                name_of(e.get("source")), e.get("relation"),
                name_of(e.get("target"))))
        specs.append({
            "id": "q1",
            "query": "%s 在论文中与哪些实体发生关系？" % hub.get("name"),
            "nodes": [hub_id],
            "edges": [e.get("id") for e in inc[:6]],
            "answer": "原文证据支持的关系：%s。" % "；".join(rels),
        })

    # q2：取一条未被 q1 覆盖的边，回答两端关系
    for e in edges:
        if e.get("id") in used_edges:
            continue
        used_edges.add(e.get("id"))
        specs.append({
            "id": "q2",
            "query": "%s 与 %s 之间是什么关系？" % (
                name_of(e.get("source")), name_of(e.get("target"))),
            "nodes": [e.get("source"), e.get("target")],
            "edges": [e.get("id")],
            "answer": "原文：%s（关系：%s）" % (
                (e.get("quote") or "").strip()[:300], e.get("relation")),
        })
        break

    # q3：图谱总体结构与主要关系类型
    if len(specs) < limit or limit > 2:
        counts = {}
        for e in edges:
            rel = e.get("relation") or "related"
            counts[rel] = counts.get(rel, 0) + 1
        top_rels = sorted(counts.items(), key=lambda kv: -kv[1])[:5]
        specs.append({
            "id": "q3",
            "query": "图谱包含哪些主要节点与关系类型？",
            "nodes": [n.get("id") for n in ordered[:3]],
            "edges": [e.get("id") for e in edges[:6]],
            "answer": "图谱共 %d 个节点、%d 条边；主要关系类型：%s。" % (
                len(nodes), len(edges),
                "、".join("%s(%d)" % (k, v) for k, v in top_rels) or "无"),
        })

    # 图很小/无边时，用单节点的原文证据补足 3 条查询
    for n in ordered:
        if len(specs) >= limit:
            break
        nid = n.get("id")
        if any(s.get("nodes") == [nid] for s in specs):
            continue
        used_ids = {s.get("id") for s in specs}
        k = 1
        while "q%d" % k in used_ids:
            k += 1
        specs.append({
            "id": "q%d" % k,
            "query": "原文如何描述 %s？" % n.get("name"),
            "nodes": [n.get("id")], "edges": [],
            "answer": "原文：%s" % (n.get("quote") or "").strip()[:300],
        })

    return specs[:limit]


def run_queries(graph_path, corpus_path, queries_path, out_path):
    try:
        result = load_json(graph_path)
    except Exception:
        result = None
    kg = get_kg(result) if result else {"nodes": [], "edges": [], "queries": []}
    texts = load_corpus_text(corpus_path)
    try:
        specs = load_json(queries_path)
    except Exception:
        specs = []
    if isinstance(specs, dict):
        specs = specs.get("queries", [])
    out = []
    for spec in specs:
        sub = subgraph(kg, spec.get("nodes", []), spec.get("edges", []), radius=1)
        evn, eve = attach_evidence(sub, texts)
        unresolved = spec.get("unresolved", [])
        if isinstance(unresolved, str):
            unresolved = [unresolved]
        out.append({
            "id": spec.get("id"),
            "query": spec.get("query"),
            "answer": spec.get("answer", ""),
            "subgraph": sub,
            "evidence": {"nodes": evn, "edges": eve},
            "unresolved": unresolved or [],
        })
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return out


def match_nodes(kg, needle):
    """按 id / name / aliases 子串匹配节点。"""
    nm = node_map(kg)
    needle_l = needle.lower()
    hits = []
    for nid, n in nm.items():
        hay = " | ".join([nid, n.get("name", "")] +
                         [a.get("surface", "") for a in n.get("aliases") or []])
        if needle_l in hay.lower():
            hits.append(n)
    return hits


def export_jsonld(graph_path, out_path):
    result = load_json(graph_path)
    kg = get_kg(result)
    ctx = {
        "@context": {
            "kg": "https://example.org/kg#", "name": "http://schema.org/name",
            "type": "http://schema.org/additionalType", "source": "kg:source",
            "paragraphId": "kg:paragraphId", "quote": "kg:quote",
            "alias": "kg:alias", "relation": "kg:relation",
            "from": "kg:from", "to": "kg:to", "condition": "kg:condition",
            "evidenceKind": "kg:evidenceKind", "confidence": "kg:confidence",
        }
    }
    graph = []
    for n in kg.get("nodes", []):
        node = {"@id": "kg:" + n.get("id", ""), "@type": n.get("type"),
                "name": n.get("name"),
                "source": n.get("source_id"), "paragraphId": n.get("paragraph_id"),
                "quote": n.get("quote"), "confidence": n.get("confidence")}
        if n.get("aliases"):
            node["alias"] = [a.get("surface") for a in n["aliases"]]
        graph.append(node)
    for e in kg.get("edges", []):
        graph.append({"@id": "kg:" + e.get("id", ""), "@type": "Relationship",
                      "relation": e.get("relation"), "from": "kg:" + e.get("source", ""),
                      "to": "kg:" + e.get("target", ""), "source": e.get("source_id"),
                      "paragraphId": e.get("paragraph_id"), "quote": e.get("quote"),
                      "condition": e.get("condition"),
                      "evidenceKind": e.get("evidence_kind"),
                      "confidence": e.get("confidence")})
    doc = dict(ctx)
    doc["@graph"] = graph
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)


def export_turtle(graph_path, out_path):
    result = load_json(graph_path)
    kg = get_kg(result)
    lines = ["@prefix kg: <https://example.org/kg#> .",
             "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .", ""]

    def esc(text):
        return (text or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")

    for n in kg.get("nodes", []):
        nid = "kg:" + n.get("id", "")
        lines.append('%s rdfs:label "%s" .' % (nid, esc(n.get("name"))))
        lines.append('%s a "%s" .' % (nid, esc(n.get("type"))))
        lines.append('%s kg:source "%s" ; kg:paragraphId "%s" ; kg:quote "%s" .'
                     % (nid, esc(n.get("source_id")), esc(n.get("paragraph_id")),
                        esc(n.get("quote"))))
        for a in n.get("aliases") or []:
            lines.append('%s kg:alias "%s" .' % (nid, esc(a.get("surface"))))
        lines.append("")
    for e in kg.get("edges", []):
        lines.append('kg:%s kg:%s kg:%s .' % (e.get("source"), e.get("relation"),
                                              e.get("target")))
        lines.append('kg:%s kg:source "%s" ; kg:paragraphId "%s" ; kg:quote "%s" .'
                     % (e.get("id"), esc(e.get("source_id")), esc(e.get("paragraph_id")),
                        esc(e.get("quote"))))
        if e.get("condition"):
            lines.append('kg:%s kg:condition "%s" .' % (e.get("id"), esc(e.get("condition"))))
        lines.append("")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def export_md(graph_path, out_path):
    result = load_json(graph_path)
    kg = get_kg(result)
    lines = ["# 文献知识图谱（可读版）", ""]
    by_type = {}
    for n in kg.get("nodes", []):
        by_type.setdefault(n.get("type", "?"), []).append(n)
    lines.append("## 节点（按类型）")
    for t, ns in sorted(by_type.items()):
        lines.append("")
        lines.append("### %s（%d）" % (t, len(ns)))
        for n in ns:
            alias = "（别名：%s）" % ", ".join(a.get("surface", "")
                                               for a in n.get("aliases") or []) \
                if n.get("aliases") else ""
            lines.append("- `%s` **%s**%s — %s / %s / quote: “%s”"
                         % (n.get("id"), n.get("name"), alias,
                            n.get("source_id"), n.get("paragraph_id"), n.get("quote")))
    lines.append("")
    lines.append("## 边（三元组）")
    for e in kg.get("edges", []):
        cond = "（条件：%s）" % e.get("condition") if e.get("condition") else ""
        lines.append("- `%s` %s -[%s]-> %s %s — %s / %s（%s）"
                     % (e.get("id"), e.get("source"), e.get("relation"),
                        e.get("target"), cond, e.get("source_id"),
                        e.get("paragraph_id"), e.get("evidence_kind")))
    al = kg.get("alignment", {})
    if al.get("merged") or al.get("not_merged") or al.get("conflicts"):
        lines.append("")
        lines.append("## 对齐与冲突记录")
        for m in al.get("merged", []):
            lines.append("- 合并：`%s` 吸收 %s（依据：%s）"
                         % (m.get("kept_id"), m.get("absorbed_ids"), m.get("basis")))
        for m in al.get("not_merged", []):
            lines.append("- 不合并：`%s` 与 `%s`（原因：%s）"
                         % (m.get("node_a"), m.get("node_b"), m.get("reason")))
        for c in al.get("conflicts", []):
            lines.append("- 冲突：%s → %s" % (c.get("edges"), c.get("description")))
    if kg.get("queries"):
        lines.append("")
        lines.append("## 已执行查询")
        for q in kg.get("queries"):
            lines.append("- `%s`：%s → 子图节点 %d / 边 %d"
                         % (q.get("id"), q.get("query"),
                            len(q.get("subgraph", {}).get("nodes", [])),
                            len(q.get("subgraph", {}).get("edges", []))))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def grep_paragraphs(corpus_path, needle, limit=8, context=240):
    """在语料段落中检索关键词，返回定位片段（供 Agent 找证据、逐字复制 quote）。"""
    corpus = load_json(corpus_path) if Path(corpus_path).exists() else None
    hits = []
    try:
        rx = re.compile(needle, re.I)
    except re.error:
        rx = re.compile(re.escape(needle), re.I)
    for p in (corpus or {}).get("papers", []):
        for r in p.get("paragraphs", []):
            m = rx.search(r.get("text", ""))
            if not m:
                continue
            text = r["text"]
            start = max(0, m.start() - context // 2)
            end = min(len(text), m.end() + context // 2)
            hits.append({"source_id": p["source_id"],
                         "paragraph_id": r["paragraph_id"],
                         "section": r.get("section"),
                         "snippet": norm_ws(text[start:end])})
            if len(hits) >= limit:
                return hits
    return hits


def main():
    ap = argparse.ArgumentParser(description="图谱查询与导出")
    ap.add_argument("--graph", required=True, help="result.json 路径")
    ap.add_argument("--corpus", default=None, help="corpus.json 路径（回填证据用）")
    ap.add_argument("--grep", help="按名称/别名/ID 检索节点")
    ap.add_argument("--grep-paragraphs", help="在语料段落中检索关键词（找证据用）")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--node", help="按节点 ID 输出 1 跳子图")
    ap.add_argument("--radius", type=int, default=1)
    ap.add_argument("--relation", help="按关系类型过滤边")
    ap.add_argument("--run-queries", help="queries.json 路径（批量执行）")
    ap.add_argument("--out", help="--run-queries 的结果输出路径")
    ap.add_argument("--export-jsonld", help="导出 JSON-LD 到该路径")
    ap.add_argument("--export-turtle", help="导出 Turtle 到该路径")
    ap.add_argument("--export-md", help="导出可读 Markdown 到该路径")
    args = ap.parse_args()

    result = None
    try:
        result = load_json(args.graph)
    except Exception as exc:
        if not args.grep_paragraphs:
            print(json.dumps({"ok": False, "errors": ["graph JSON 读取失败：%s" % exc]},
                             ensure_ascii=False))
            return 0
    kg = get_kg(result) if result else {"nodes": [], "edges": [], "queries": []}

    if args.export_jsonld:
        export_jsonld(args.graph, args.export_jsonld)
        print("JSON-LD 已导出：%s" % args.export_jsonld)
    if args.export_turtle:
        export_turtle(args.graph, args.export_turtle)
        print("Turtle 已导出：%s" % args.export_turtle)
    if args.export_md:
        export_md(args.graph, args.export_md)
        print("Markdown 已导出：%s" % args.export_md)
    if args.export_jsonld or args.export_turtle or args.export_md:
        return 0

    if args.run_queries:
        out = run_queries(args.graph, args.corpus, args.run_queries, args.out)
        print(json.dumps({"ok": True, "count": len(out), "out": args.out},
                         ensure_ascii=False, indent=1))
        return 0

    if args.grep_paragraphs:
        hits = grep_paragraphs(args.corpus, args.grep_paragraphs, limit=args.limit)
        print(json.dumps({"count": len(hits), "hits": hits},
                         ensure_ascii=False, indent=1))
        return 0

    if args.grep:
        hits = match_nodes(kg, args.grep)
        print(json.dumps({"count": len(hits), "nodes": hits[:20]},
                         ensure_ascii=False, indent=1))
        return 0

    if args.node:
        sub = subgraph(kg, [args.node], [], radius=args.radius)
        if args.corpus:
            texts = load_corpus_text(args.corpus)
            evn, eve = attach_evidence(sub, texts)
        else:
            evn, eve = [], []
        print(json.dumps({"subgraph": sub, "evidence": {"nodes": evn, "edges": eve}},
                         ensure_ascii=False, indent=1))
        return 0

    if args.relation:
        edges = [e for e in kg.get("edges", []) if e.get("relation") == args.relation]
        print(json.dumps({"count": len(edges), "edges": edges},
                         ensure_ascii=False, indent=1))
        return 0

    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
