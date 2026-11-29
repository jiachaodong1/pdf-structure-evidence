#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图谱契约：发现 output_contract、生成结果骨架、合并 Agent 草稿、校验证据回查。

职责分工：实体/关系抽取由 Agent 完成（写入 answers.json），
本脚本负责确定性部分：schema 约束、节点去重建议、证据 quote 回查、
契约字段补全、跨篇对齐记录校验。

用法：
  python graph_contract.py skeleton --case case.json --work /app/work --output /app/output
  python graph_contract.py template --case case.json --work /app/work
  python graph_contract.py apply --result out/result.json --patch work/answers.json \
      --case case.json --work work
  python graph_contract.py validate --result out/result.json --case case.json --work work
  python graph_contract.py suggest --nodes work/answers.json
"""

import argparse
import datetime
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# 契约字段 → 标准图谱结构键的别名映射
FIELD_ALIASES = {
    "knowledge_graph": "knowledge_graph", "graph": "knowledge_graph",
    "kg": "knowledge_graph", "knowledgegraph": "knowledge_graph",
    "nodes": "nodes", "entities": "nodes", "entity_list": "nodes",
    "edges": "edges", "relations": "edges", "relationships": "edges",
    "evidence": "evidence", "evidences": "evidence", "proofs": "evidence",
    "queries": "queries", "graph_queries": "queries", "query_results": "queries",
    "alignment": "alignment", "merge_records": "alignment",
    "cross_paper_alignment": "alignment", "entity_alignment": "alignment",
    "conflicts": "conflicts", "cross_paper_conflicts": "conflicts",
}

# 标准图谱字段（骨架必含）
GRAPH_KEYS = ("nodes", "edges", "queries", "alignment", "conflicts")

# 实体类型与关系类型枚举（详见 references/entity-relation-schema.md）
ENTITY_TYPES = ("researcher", "organization", "material", "method", "task",
                "metric", "dataset", "model", "finding", "condition", "concept")
RELATION_TYPES = ("uses", "evaluates", "compares", "outperforms", "supports",
                  "contradicts", "part_of", "produces", "reports", "based_on")
EVIDENCE_KINDS = ("direct", "reported", "citation_context", "inference")
CONFIDENCE_LEVELS = ("high", "medium", "low")

PLACEHOLDER_RE = re.compile(r"__FILL__|TODO|PLACEHOLDER|待填", re.I)


def load_json(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return json.load(f)


def load_json_or_none(path):
    """容错读取 JSON：文件缺失或解析失败返回 None，不抛 traceback。"""
    p = Path(path)
    if not p.exists():
        return None
    try:
        return load_json(p)
    except Exception as exc:
        return {"_load_error": str(exc)}


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def norm_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


def norm_quote(text):
    return norm_ws(text).lower()


def find_case_file(input_dir):
    base = Path(input_dir)
    for p in (base / "case.json", base / "input.json"):
        if p.exists():
            return p
    for p in sorted(base.glob("*.json")):
        try:
            obj = load_json(p)
        except Exception:
            continue
        if isinstance(obj, dict) and ("output_contract" in obj
                                      or "outputContract" in obj
                                      or "case_id" in obj
                                      or "required_outputs" in obj):
            return p
    return None


def find_contract(obj, path=""):
    """递归查找输出契约（output_contract / outputContract / output_schema /
    required_outputs / outputs），返回 (spec, 所在路径)。"""
    if isinstance(obj, dict):
        for key, val in obj.items():
            if key in ("output_contract", "outputContract", "output_schema",
                       "required_outputs", "outputs", "output"):
                if isinstance(val, (dict, list, str)):
                    return val, (path + "." + key if path else key)
            if isinstance(val, (dict, list)):
                found, p = find_contract(val, path + "." + key if path else key)
                if found is not None:
                    return found, p
    elif isinstance(obj, list):
        for i, val in enumerate(obj):
            found, p = find_contract(val, "%s[%d]" % (path, i))
            if found is not None:
                return found, p
    return None, None


def contract_fields(spec):
    """把契约规范展开为 [(字段名, 说明)]。"""
    fields = []
    if isinstance(spec, dict):
        for k, v in spec.items():
            if isinstance(v, str):
                fields.append((k, v))
            elif isinstance(v, dict) and "description" in v:
                fields.append((k, v["description"]))
            elif isinstance(v, dict):
                fields.append((k, json.dumps(v, ensure_ascii=False)[:200]))
            else:
                fields.append((k, str(v)[:200]))
    elif isinstance(spec, list):
        for item in spec:
            if isinstance(item, str):
                fields.append((item, ""))
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    fields.append((name, item.get("description", "")))
    elif isinstance(spec, str):
        try:
            parsed = json.loads(spec)
            return contract_fields(parsed)
        except Exception:
            fields.append((spec, ""))
    return fields


def map_contract_field(name):
    """契约字段名 → 标准图谱键；未知字段返回 None（留给 Agent 补答）。"""
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    return FIELD_ALIASES.get(key, FIELD_ALIASES.get(name.lower()))


def load_corpus_index(work_dir):
    """加载 paragraphs.jsonl → {(source_id, paragraph_id): text}。"""
    index = {}
    path = Path(work_dir) / "paragraphs.jsonl"
    if not path.exists():
        return index
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except Exception:
                continue
            index[(rec.get("source_id"), rec.get("paragraph_id"))] = rec.get("text", "")
    return index


def build_skeleton(case, case_path, work_dir):
    """生成 result.json 骨架：契约字段全量占位 + 标准图谱结构。"""
    spec, cpath = find_contract(case)
    fields = contract_fields(spec) if spec is not None else []
    case_id = case.get("case_id") or (case_path.stem if case_path else "unknown")
    kg = {"nodes": [], "edges": [], "queries": [],
          "alignment": {"merged": [], "not_merged": [], "conflicts": []},
          "conflicts": []}
    result = {
        "case_id": case_id,
        "knowledge_graph": kg,
        "status": "partial",
        "pending_fields": [],
        "uncertainty": [],
        "sources": [],
        "change_log": [],
        "_meta": {"contract_path": cpath, "contract_fields": [f[0] for f in fields],
                  "graph_keys": {}, "pending_contract_fields": []},
    }
    # 契约字段映射：能映射到图谱结构的直接建别名键
    for name, desc in fields:
        std = map_contract_field(name)
        if std is None:
            result["_meta"]["pending_contract_fields"].append(
                {"field": name, "description": desc})
            result[name] = None
            result["pending_fields"].append(name)
        elif std == "knowledge_graph":
            pass  # 主结构已存在
        elif std == "nodes":
            result[name] = kg["nodes"]
        elif std == "edges":
            result[name] = kg["edges"]
        elif std == "evidence":
            result[name] = []
        elif std == "queries":
            result[name] = kg["queries"]
        elif std == "alignment":
            result[name] = kg["alignment"]
        elif std == "conflicts":
            result[name] = kg["conflicts"]
        result["_meta"]["graph_keys"][name] = std
    # 题面强制要求：节点/边/对齐/查询/证据即使契约没写，也保留在图谱结构里
    if "nodes" not in result.get("_meta", {}).get("graph_keys", {}).values():
        result["nodes"] = kg["nodes"]
        result["edges"] = kg["edges"]
        result["evidence"] = []
    if spec is None:
        result["_meta"]["contract_found"] = False
        result["uncertainty"].append(
            {"note": "case.json 中未发现 output_contract，按默认图谱结构输出"})
    pending = [f for f in ("knowledge_graph",) if kg["nodes"] == []]
    result["pending_fields"] = sorted(set(result["pending_fields"] + pending))
    # sources：语料文件的哈希证据
    corpus_path = Path(work_dir) / "corpus.json"
    if corpus_path.exists():
        try:
            corpus = load_json(corpus_path)
            for p in corpus.get("papers", []):
                result["sources"].append({
                    "source_id": p["source_id"], "file": p["file"],
                    "sha256": p["sha256"], "kind": p["kind"],
                    "paragraphs": p["stats"]["paragraphs"],
                })
        except Exception:
            pass
    return result


def build_template(case, result):
    """生成 answers.template.json：图谱草稿模板 + 待补答字段说明。"""
    tpl = {
        "_instructions": [
            "这是知识图谱草稿模板。把实体/关系抽取结果填入后保存为 work/answers.json，"
            "再运行 graph_contract.py apply 合并、validate 校验。",
            "每个节点/边必须带 source_id + paragraph_id + quote（quote 从段落原文逐字复制，"
            "validate 会回查）。source_id 与 paragraph_id 见 work/corpus_brief.md 与 "
            "work/paragraphs.jsonl。",
            "position 用材料自带的段落 ID；材料没有 PDF 页码时不得声称页码。",
            "跨论文对齐决策写入 alignment：merged（合并依据）/ not_merged（不得合并的原因）/ "
            "conflicts（冲突关系的处置）。",
            "queries 写至少 3 个真实查询（query + 命中的 nodes/edges + answer），"
            "运行 graph_query.py --run-queries 生成带证据的结果子图。",
        ],
        "nodes": [
            {"id": "n1", "name": "", "type": "method", "source_id": "",
             "paragraph_id": "", "quote": "", "section": "",
             "aliases": [], "confidence": "high", "note": ""}
        ],
        "edges": [
            {"id": "e1", "source": "n1", "target": "n2", "relation": "uses",
             "direction": "n1->n2", "condition": "", "source_id": "",
             "paragraph_id": "", "quote": "", "evidence_kind": "direct",
             "confidence": "high", "note": ""}
        ],
        "alignment": {"merged": [], "not_merged": [], "conflicts": []},
        "queries": [],
        "status": "",
    }
    pending = result.get("_meta", {}).get("pending_contract_fields", [])
    if pending:
        tpl["_instructions"].append("以下契约字段无法自动生成，必须依据原文补答：")
        for p in pending:
            tpl[p["field"]] = ""
            tpl["_instructions"].append("  - `%s`：%s" % (p["field"], p["description"]))
    return tpl


def _collect_graph_entries(kg):
    """收集图谱里所有需要证据的条目：nodes / edges / alignment / queries。"""
    entries = []
    for n in kg.get("nodes", []):
        entries.append(("nodes/%s" % n.get("id"), n))
    for e in kg.get("edges", []):
        entries.append(("edges/%s" % e.get("id"), e))
    al = kg.get("alignment", {})
    for i, m in enumerate(al.get("merged", [])):
        entries.append(("alignment/merged[%d]" % i, m))
    for i, m in enumerate(al.get("not_merged", [])):
        entries.append(("alignment/not_merged[%d]" % i, m))
    for i, c in enumerate(al.get("conflicts", [])):
        entries.append(("alignment/conflicts[%d]" % i, c))
    for i, q in enumerate(kg.get("queries", [])):
        entries.append(("queries/%s" % q.get("id", i), q))
    return entries


def flatten_evidence(kg):
    """把每个实质条目的定位信息展开成扁平 evidence 列表。"""
    out = []
    for field, item in _collect_graph_entries(kg):
        if not isinstance(item, dict):
            continue
        if item.get("source_id") and item.get("paragraph_id"):
            out.append({
                "field": field, "source_id": item["source_id"],
                "paragraph_id": item["paragraph_id"], "quote": item.get("quote", ""),
            })
        # 对齐记录通常带多条证据
        for ev in item.get("evidence") or []:
            if isinstance(ev, dict) and ev.get("source_id"):
                out.append({"field": field, **ev})
    return out


def apply_patch(result, patch, work_dir):
    """把 answers.json（dict）或 query-results.json（list）合并进 result.json。

    返回变更说明列表。list 补丁按 queries 处理。
    """
    changes = []
    kg = result.setdefault("knowledge_graph",
                           {"nodes": [], "edges": [], "queries": [],
                            "alignment": {"merged": [], "not_merged": [], "conflicts": []},
                            "conflicts": []})
    list_patch = isinstance(patch, list)
    if list_patch:
        # query-results.json 按设计就是 list；若 Agent 把 answers 误写成顶层 list，
        # 这里显式记录假设，避免静默吞错。
        patch = {"queries": patch}
        changes.append("补丁为顶层 list，按 queries 合并；若本应是 nodes/edges，"
                       "请改为含 nodes/edges 的 JSON 对象")
    if not isinstance(patch, dict):
        return ["补丁不是 JSON 对象或列表，跳过"]
    for key in ("nodes", "edges", "queries"):
        if key in patch and isinstance(patch[key], list):
            kg[key] = patch[key]
            changes.append("合并 %s：%d 条" % (key, len(patch[key])))
    if "alignment" in patch and isinstance(patch["alignment"], dict):
        for key in ("merged", "not_merged", "conflicts"):
            if key in patch["alignment"] and isinstance(patch["alignment"][key], list):
                kg.setdefault("alignment", {})[key] = patch["alignment"][key]
                changes.append("合并 alignment.%s：%d 条"
                               % (key, len(patch["alignment"][key])))
    if "conflicts" in patch and isinstance(patch["conflicts"], list):
        kg["conflicts"] = patch["conflicts"]
    # 查询是任务交付物：若 Agent 没写 queries，apply 时从图中自动生成 ≥3 条，
    # 保证 queries 不为空、状态可到 success；不改抽取/校验逻辑。
    if not kg.get("queries") and kg.get("nodes"):
        try:
            import graph_query
            specs = graph_query.auto_query_specs(kg)
            if specs:
                corpus_path = Path(work_dir) / "corpus.json"
                texts = graph_query.load_corpus_text(corpus_path)
                kg["queries"] = [graph_query.build_query_result(kg, s, texts)
                                 for s in specs]
                changes.append("自动生成查询：%d 条" % len(kg["queries"]))
        except Exception as exc:
            changes.append("自动生成查询失败：%s" % exc)
    # 证据
    result["evidence"] = flatten_evidence(kg)
    # 契约别名字段与待补答字段
    meta = result.get("_meta", {})
    graph_keys = meta.get("graph_keys", {})
    alias_map = {"nodes": kg.get("nodes", []), "edges": kg.get("edges", []),
                 "evidence": result.get("evidence", []), "queries": kg.get("queries", []),
                 "alignment": kg.get("alignment", {}), "conflicts": kg.get("conflicts", [])}
    for cname, std in graph_keys.items():
        if std in alias_map:
            result[cname] = alias_map[std]
    remaining = []
    for p in meta.get("pending_contract_fields", []):
        field = p["field"]
        if field in patch and patch[field] not in (None, "", [], {}):
            result[field] = patch[field]
            changes.append("补答契约字段 %s" % field)
        else:
            remaining.append(p)
            result[field] = None
    meta["pending_contract_fields"] = remaining
    result["pending_fields"] = [p["field"] for p in remaining]
    query_count = len(kg.get("queries") or [])
    if kg.get("nodes") and result.get("status") in (None, "partial", "undetermined"):
        result["status"] = ("success" if not remaining and query_count >= 3 else "partial")
    if patch.get("status"):
        result["status"] = patch["status"]
    if "uncertainty" in patch and isinstance(patch["uncertainty"], list):
        result["uncertainty"] = patch["uncertainty"]
    result.setdefault("change_log", []).append({
        "step": "apply", "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "changes": changes,
    })
    return changes


def validate(result, case, work_dir):
    """校验 result.json：schema、ID 唯一、端点存在、quote 回查、对齐记录、占位符。"""
    errors, warnings = [], []
    case_id = case.get("case_id") if isinstance(case, dict) else None
    if case_id and result.get("case_id") != case_id:
        errors.append("case_id 与 case.json 不一致：%r != %r"
                      % (result.get("case_id"), case_id))
    index = load_corpus_index(work_dir)
    known_sources = set(s for s, _ in index.keys())
    kg = result.get("knowledge_graph", {})
    nodes = kg.get("nodes", [])
    edges = kg.get("edges", [])
    if not nodes:
        errors.append("knowledge_graph.nodes 为空：未完成实体抽取")
    node_ids = {}
    for n in nodes:
        nid = n.get("id")
        if not nid:
            errors.append("存在没有 id 的节点")
            continue
        if nid in node_ids:
            errors.append("节点 id 重复：%s" % nid)
        node_ids[nid] = n
        for req in ("name", "type", "source_id", "paragraph_id", "quote"):
            if not n.get(req):
                errors.append("节点 %s 缺少字段 %s" % (nid, req))
        if n.get("type") not in ENTITY_TYPES:
            warnings.append("节点 %s 的 type %r 不在枚举中（%s）"
                            % (nid, n.get("type"), ", ".join(ENTITY_TYPES)))
        if n.get("confidence") not in CONFIDENCE_LEVELS:
            warnings.append("节点 %s 的 confidence %r 应为 high/medium/low"
                            % (nid, n.get("confidence")))
        if PLACEHOLDER_RE.search(str(n.get("name", ""))):
            errors.append("节点 %s 的 name 含占位符" % nid)
        record_position_check(*check_position(n, index, known_sources, "节点 %s" % nid),
                               errors, warnings)
        if n.get("aliases"):
            for a in n["aliases"]:
                if not isinstance(a, dict) or not a.get("surface"):
                    errors.append("节点 %s 的 aliases 元素需含 surface" % nid)
                elif not (a.get("source_id") and a.get("paragraph_id") and a.get("quote")):
                    warnings.append("节点 %s 别名 %r 出处不完整（需 source_id/paragraph_id/quote）"
                                    % (nid, a.get("surface")))
    edge_ids = {}
    for e in edges:
        eid = e.get("id")
        if not eid:
            errors.append("存在没有 id 的边")
            continue
        if eid in edge_ids:
            errors.append("边 id 重复：%s" % eid)
        edge_ids[eid] = e
        for req in ("source", "target", "relation", "source_id", "paragraph_id", "quote"):
            if not e.get(req):
                errors.append("边 %s 缺少字段 %s" % (eid, req))
        if e.get("source") not in node_ids:
            errors.append("边 %s 的 source %r 不是已定义节点" % (eid, e.get("source")))
        if e.get("target") not in node_ids:
            errors.append("边 %s 的 target %r 不是已定义节点" % (eid, e.get("target")))
        if e.get("source") == e.get("target"):
            errors.append("边 %s 是自环（source == target）" % eid)
        exp_dir = "%s->%s" % (e.get("source"), e.get("target"))
        if e.get("direction") and e.get("direction") != exp_dir:
            warnings.append("边 %s 的 direction %r 与端点不一致（应为 %r）"
                            % (eid, e.get("direction"), exp_dir))
        if e.get("relation") not in RELATION_TYPES:
            warnings.append("边 %s 的 relation %r 不在枚举中（%s）；如确需新类型，"
                            "在 note 中说明并在 SKILL 维护清单更新"
                            % (eid, e.get("relation"), ", ".join(RELATION_TYPES)))
        if e.get("evidence_kind") not in EVIDENCE_KINDS:
            errors.append("边 %s 的 evidence_kind %r 应为 direct/reported/"
                          "citation_context/inference" % (eid, e.get("evidence_kind")))
        record_position_check(*check_position(e, index, known_sources, "边 %s" % eid),
                               errors, warnings)
    # 对齐记录
    al = kg.get("alignment", {})
    for i, m in enumerate(al.get("merged", [])):
        for req in ("kept_id", "absorbed_ids", "basis"):
            if not m.get(req):
                errors.append("alignment.merged[%d] 缺少字段 %s" % (i, req))
        for nid in [m.get("kept_id")] + list(m.get("absorbed_ids") or []):
            if nid and nid not in node_ids:
                errors.append("alignment.merged[%d] 引用了未定义节点 %s" % (i, nid))
        if not (m.get("source_id") and m.get("paragraph_id") and m.get("quote")):
            warnings.append("alignment.merged[%d] 合并依据缺少出处"
                            "（source_id/paragraph_id/quote），合并须可回查" % i)
        else:
            record_position_check(
                *check_position(m, index, known_sources, "alignment.merged[%d]" % i),
                errors, warnings)
    for i, m in enumerate(al.get("not_merged", [])):
        for req in ("node_a", "node_b", "reason"):
            if not m.get(req):
                errors.append("alignment.not_merged[%d] 缺少字段 %s" % (i, req))
        for nid in (m.get("node_a"), m.get("node_b")):
            if nid and nid not in node_ids:
                errors.append("alignment.not_merged[%d] 引用了未定义节点 %s" % (i, nid))
    for i, c in enumerate(al.get("conflicts", [])):
        if c.get("edges") is None or not c.get("description"):
            errors.append("alignment.conflicts[%d] 缺少字段 edges 或 description" % i)
    # 查询要求：至少 3 个真实查询
    queries = kg.get("queries", [])
    if len(queries) < 3:
        warnings.append("题目要求至少 3 个实际执行的查询，当前 %d 个；"
                        "不足 3 个时 status 不应为 success" % len(queries))
    for q in queries:
        if not q.get("id") or not q.get("query"):
            errors.append("存在缺少 id/query 的查询记录")
        if not q.get("subgraph"):
            warnings.append("查询 %s 没有执行结果子图（用 graph_query.py --run-queries 生成）"
                            % q.get("id", "?"))
    # 去重提示：canon 相同的节点必须有对齐记录
    canon_groups = suggest_merges(nodes)
    for group in canon_groups:
        if len(group["ids"]) > 1 and group["canon"]:
            recorded = set()
            for m in al.get("merged", []):
                recorded.update([m.get("kept_id")] + list(m.get("absorbed_ids") or []))
            for m in al.get("not_merged", []):
                recorded.update([m.get("node_a"), m.get("node_b")])
            if not any(nid in recorded for nid in group["ids"]):
                warnings.append("节点 %s 的规范化名称相同（%s）但未记录对齐决策"
                                % (group["ids"], group["canon"]))
    # 覆盖率提示：已用到的实体类型 / 关系类型（仅提示，不强行凑类）
    used_types = {n.get("type") for n in nodes if n.get("type") in ENTITY_TYPES}
    unused_types = [t for t in ENTITY_TYPES if t not in used_types]
    if nodes and unused_types:
        warnings.append("实体类型未覆盖：%s（schema 共 %d 类；按语料实际出现抽取，不强行凑类）"
                        % (", ".join(unused_types), len(ENTITY_TYPES)))
    used_rels = {e.get("relation") for e in edges if e.get("relation") in RELATION_TYPES}
    unused_rels = [r for r in RELATION_TYPES if r not in used_rels]
    if edges and unused_rels:
        warnings.append("关系类型未覆盖：%s（schema 共 %d 类）"
                        % (", ".join(unused_rels), len(RELATION_TYPES)))
    # 孤立节点（不参与任何边）
    endpoints = {e.get("source") for e in edges} | {e.get("target") for e in edges}
    isolated = [nid for nid in node_ids if nid not in endpoints]
    if isolated:
        warnings.append("孤立节点（不参与任何边）：%s" % isolated)
    # 查询证据引用的节点/边必须存在（证据元素可能是 id 字符串或节点/边对象）
    def _ref_id(ref):
        return ref.get("id") if isinstance(ref, dict) else ref
    for q in queries:
        qid = q.get("id", "?")
        ev = q.get("evidence") if isinstance(q.get("evidence"), dict) else {}
        for ref in ev.get("nodes", []):
            rid = _ref_id(ref)
            if rid and rid not in node_ids:
                warnings.append("查询 %s 证据引用了未定义节点 %s" % (qid, rid))
        for ref in ev.get("edges", []):
            rid = _ref_id(ref)
            if rid and rid not in edge_ids:
                warnings.append("查询 %s 证据引用了未定义边 %s" % (qid, rid))
    # 状态与 pending 一致性
    if result.get("status") == "success" and result.get("pending_fields"):
        warnings.append("status=success 但 pending_fields 非空：%s"
                        % result["pending_fields"])
    if result.get("status") == "success" and len(queries) < 3:
        warnings.append("status=success 但查询不足 3 个")
    if PLACEHOLDER_RE.search(json.dumps(result, ensure_ascii=False)):
        errors.append("结果中存在占位符（__FILL__/TODO/待填）")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "nodes": len(nodes), "edges": len(edges), "queries": len(queries),
            "evidence": len(result.get("evidence", []))}


def check_position(item, index, known_sources, label):
    """检查条目定位：source 存在、段落存在、quote 能在段落原文中找到。

    返回 (级别, 消息)，级别为 "error" / "warning" / None（None 表示通过）。
    """
    sid, pid, quote = item.get("source_id"), item.get("paragraph_id"), item.get("quote")
    if not sid or not pid:
        return "error", "%s 缺少 source_id/paragraph_id" % label
    if sid not in known_sources:
        return "error", "%s 的 source_id %r 不在语料中（语料：%s）" % (
            label, sid, sorted(known_sources)[:6])
    text = index.get((sid, pid))
    if text is None:
        return "error", "%s 的段落 (%s, %s) 在语料索引中不存在" % (label, sid, pid)
    if not quote:
        return "error", "%s 缺少 quote" % label
    q = norm_quote(quote)
    t = norm_quote(text)
    if q and q not in t:
        return "error", "%s 的 quote 无法在段落 (%s, %s) 原文中找到（可能未逐字复制或定位错段）" \
                        % (label, sid, pid)
    if len(q) < 10:
        return "warning", "%s 的 quote 过短（%d 字符），复核是否支撑结论" % (label, len(q))
    return None, None


def record_position_check(level, msg, errors, warnings):
    """把 check_position 的结果写入对应列表。"""
    if msg is None:
        return
    (errors if level == "error" else warnings).append(msg)


def canon(text):
    """保守规范化：NFKC（全角/半角、兼容字符）→ 小写 → 去标点 → 压缩空白。

    不展开缩写、不翻译、不做激进合并。
    """
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = re.sub(r"[^a-z0-9一-鿿]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def acronym_candidates(nodes):
    """全称与首字母缩写候选：如 "Retrieval-Augmented Generation" ↔ "RAG"。"""
    pairs = []
    for n in nodes:
        name = (n.get("name") or "").strip()
        words = re.findall(r"[A-Za-z一-鿿][A-Za-z0-9一-鿿]*", name)
        if len(words) < 2:
            continue
        acronym = "".join(w[0] for w in words if w and w[0].isascii()
                          and w[0].isalpha()).lower()
        if len(acronym) < 2:
            continue
        for m in nodes:
            other = (m.get("name") or "").strip()
            if other == name:
                continue
            if other.lower() == acronym and len(acronym) >= 2:
                pairs.append({"full": name, "full_id": n.get("id"),
                              "acronym": other, "acronym_id": m.get("id")})
    return pairs


def suggest_merges(nodes):
    """按规范化名称分组 + 缩写候选，输出去重建议（最终决策由 Agent 记录到 alignment）。"""
    groups, by_canon = [], {}
    for n in nodes:
        c = canon(n.get("name"))
        if not c:
            continue
        by_canon.setdefault(c, []).append(n.get("id"))
    for c, ids in by_canon.items():
        groups.append({"canon": c, "ids": sorted(set(ids))})
    return groups


def main():
    ap = argparse.ArgumentParser(description="图谱契约：骨架/模板/合并/校验")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("skeleton")
    p1.add_argument("--case", required=True)
    p1.add_argument("--work", default="/app/work")
    p1.add_argument("--output", default="/app/output")
    p2 = sub.add_parser("template")
    p2.add_argument("--case", required=True)
    p2.add_argument("--work", default="/app/work")
    p2.add_argument("--result", default=None)
    p3 = sub.add_parser("apply")
    p3.add_argument("--result", required=True)
    p3.add_argument("--patch", required=True)
    p3.add_argument("--case", default=None)
    p3.add_argument("--work", default="/app/work")
    p4 = sub.add_parser("validate")
    p4.add_argument("--result", required=True)
    p4.add_argument("--case", default=None)
    p4.add_argument("--work", default="/app/work")
    p5 = sub.add_parser("suggest")
    p5.add_argument("--nodes", required=True, help="answers.json 或含 nodes 的 JSON")
    args = ap.parse_args()

    if args.cmd == "suggest":
        try:
            obj = load_json(args.nodes)
        except Exception as exc:
            print(json.dumps({"ok": False, "errors": ["nodes JSON 读取失败：%s" % exc]},
                             ensure_ascii=False))
            return 0
        nodes = obj.get("nodes", []) if isinstance(obj, dict) else obj
        groups = suggest_merges(nodes)
        acro = acronym_candidates(nodes)
        print(json.dumps({
            "same_canon_groups": [g for g in groups if len(g["ids"]) > 1],
            "acronym_candidates": acro,
        }, ensure_ascii=False, indent=1))
        return 0

    case = None
    case_path = None
    if getattr(args, "case", None) and Path(args.case).exists():
        case_path = Path(args.case)
        try:
            case = load_json(case_path)
        except Exception as exc:
            print(json.dumps({"ok": False, "errors": ["case JSON 读取失败：%s" % exc]},
                             ensure_ascii=False))
            return 0
    if args.cmd == "skeleton":
        result = build_skeleton(case or {}, case_path, args.work)
        out = Path(args.output)
        out.mkdir(parents=True, exist_ok=True)
        result_path = out / "result.json"
        save_json(result_path, result)
        tpl = build_template(case or {}, result)
        save_json(Path(args.work) / "answers.template.json", tpl)
        print(json.dumps({
            "ok": True, "result": str(result_path),
            "template": str(Path(args.work) / "answers.template.json"),
            "pending_fields": result["pending_fields"],
            "contract_found": result.get("_meta", {}).get("contract_path") is not None,
        }, ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "template":
        result = None
        if args.result and Path(args.result).exists():
            try:
                result = load_json(args.result)
            except Exception as exc:
                print(json.dumps({"ok": False, "errors": ["result JSON 读取失败：%s" % exc]},
                                 ensure_ascii=False))
                return 0
        if result is None:
            result = build_skeleton(case or {}, case_path, args.work)
        tpl = build_template(case or {}, result)
        save_json(Path(args.work) / "answers.template.json", tpl)
        print(json.dumps({"ok": True, "template": str(Path(args.work) / "answers.template.json")}))
        return 0
    if args.cmd == "apply":
        try:
            result = load_json(args.result)
            patch = load_json(args.patch)
        except Exception as exc:
            print(json.dumps({"ok": False, "errors": ["补丁/结果 JSON 读取失败：%s" % exc]},
                             ensure_ascii=False))
            return 0
        changes = apply_patch(result, patch, args.work)
        save_json(args.result, result)
        print(json.dumps({"ok": True, "changes": changes,
                          "status": result.get("status"),
                          "pending_fields": result.get("pending_fields")},
                         ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "validate":
        try:
            result = load_json(args.result)
        except Exception as exc:
            report = {"ok": False, "errors": ["result JSON 读取失败：%s" % exc],
                      "warnings": [], "nodes": 0, "edges": 0, "queries": 0, "evidence": 0}
            print(json.dumps(report, ensure_ascii=False, indent=1))
            return 0
        case_obj = case or {}
        report = validate(result, case_obj, args.work)
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if report["ok"] else 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
