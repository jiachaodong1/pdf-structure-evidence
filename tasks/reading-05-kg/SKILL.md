---
name: literature-knowledge-graph
description: 文献知识图谱构建：从论文材料（JATS JSON/XML 或 PDF）抽取带证据的实体节点与关系边，做跨论文别名对齐与冲突记录，支持真实查询与 JSON-LD/Turtle 导出。每个节点和每条边都带 source_id + 段落 ID + 原文 quote 并可回查；契约驱动（读取 output_contract，问题字段留 pending + 补答模板）。Use when the task asks to extract entities and relations from scientific papers, build an evidence-bound knowledge graph, align entities across papers, or answer queries with source-backed subgraphs.
---

# 文献知识图谱构建（证据优先）

## 什么时候用

任务是从科研论文构建知识图谱时使用：

- 从论文抽取实体（研究者、材料、方法、任务、指标、数据集、模型、结论）与关系
- 跨论文实体对齐：别名/缩写/大小写归一、合并与不合并决策、冲突记录
- 图谱查询：回答“谁用了什么、谁优于谁、哪里冲突”，每个结果带原文证据
- 需要增量更新（新论文加入保留既有编号）与可读导出（JSON-LD / Turtle / Markdown）
- 材料为 JATS 段落 JSON/XML（本 Skill 主路径）或 PDF（解析器路径）

不适用：不需要证据回查的纯百科式概念图；需要外部知识库实体链接的任务。

## 必须执行（否则结果停在 partial）

1. 先运行 `run_case.py`，不要跳过确定性语料构建。
2. 读 `/app/work/case_brief.md` 与 `/app/work/answers.template.json`。
   若 `pending_fields` 非空，**必须逐字段依据原文补答，不能留 null**。
3. 每个节点/边带 `source_id + paragraph_id + quote`，`quote` 用
   `graph_query.py --grep-paragraphs` 定位后**逐字复制**（validate 回查）。
4. 跨论文对齐决策显式记录到 `alignment`（merged / not_merged / conflicts）。
5. `apply` 后必须运行 `validate`；`apply` 会自动补 ≥3 条查询，预算允许时再用
   `queries.json` 覆盖为更贴合题面的查询，最后导出。
6. 确实无法回答时：`status=partial` 或 `undetermined`，`uncertainty` 写明原因；不编造。

## 运行环境

- Python 3.8+，脚本只用标准库（json/re/hashlib/argparse/xml.etree）
- PDF 材料路径需要 PyMuPDF（`import pymupdf`，旧版 `import fitz`）；JATS 材料不需要
- 不联网、不安装依赖；缺 PyMuPDF 且输入是 PDF 时脚本明确报错，不伪造结果

评测环境中 Skill 通常安装在 `/skills/weekly-skill`：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单、`output_contract`（输出字段）
- `/input/task.md`：题面与任务要求
- 论文材料（按题面「输入修订」）：`corpus-manifest.json`（DOI/作者/哈希/许可证）、
  `material.json`（两篇正文段落汇总索引）、`primary-material.json` /
  `secondary-material.json`（两篇论文正文）、可能还有 `secondary-publisher.xml`
- 或 PDF 材料（解析器路径）

**输出**

- `/app/output/result.json`：最终结果，包含
  - `case_id`
  - `output_contract` 要求的全部字段（字段名以 case.json 为准；图谱字段映射见下）
  - `knowledge_graph`：`nodes` / `edges` / `alignment`（merged/not_merged/conflicts）/
    `queries`（≥3 个已执行查询，含子图与证据）
  - `evidence`：扁平证据列表，每条含 `field, source_id, paragraph_id, quote`
  - `status`：`success` / `partial` / `undetermined` / `refused` / `failed`
  - `pending_fields` / `uncertainty` / `sources` / `change_log`
- `/app/output/graph.jsonld`、`graph.ttl`、`graph.md`：可读导出（供复核）
- 中间产物：`/app/work/corpus.json`、`paragraphs.jsonl`、`corpus_brief.md`、
  `answers.template.json`、`query-results.json`

字段 schema 与类型枚举见 `references/entity-relation-schema.md`；证据规则见
`references/evidence-rules.md`。

## 工作流程（按顺序，控制模型请求数）

### 第 1 步：语料构建 + 契约骨架（1 个脚本调用）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

脚本会：发现材料（manifest/primary/secondary/XML/PDF）→ 构建统一段落索引
（`corpus.json` + `paragraphs.jsonl`，含每篇 SHA-256）→ 按 `output_contract`
生成 result.json 骨架 → 写出 `case_brief.md` 与 `answers.template.json`。

### 第 2 步：定位证据（用检索，不要整份读语料）

```bash
python3 "$SKILL_DIR/scripts/graph_query.py" --graph /app/output/result.json \
  --corpus /app/work/corpus.json --grep-paragraphs "关键术语" --limit 8
```

从 snippet 里逐字复制 quote；记下 `source_id` 与 `paragraph_id`。
去重建议可参考：

```bash
python3 "$SKILL_DIR/scripts/graph_contract.py" suggest --nodes /app/work/answers.json
```

### 第 3 步：抽取节点与边（写 answers.json）

从 `answers.template.json` 复制为 `answers.json` 后填写：

```json
{
  "nodes": [
    {"id": "n1", "name": "MethodName", "type": "method",
     "source_id": "primary", "paragraph_id": "p-12",
     "quote": "We propose MethodName, which ...",
     "aliases": [], "confidence": "high", "note": ""}
  ],
  "edges": [
    {"id": "e1", "source": "n1", "target": "n3", "relation": "uses",
     "direction": "n1->n3", "condition": "on the X dataset",
     "source_id": "primary", "paragraph_id": "p-15",
     "quote": "MethodName is trained on the X dataset.",
     "evidence_kind": "direct", "confidence": "high", "note": ""}
  ],
  "alignment": {"merged": [], "not_merged": [], "conflicts": []},
  "queries": []
}
```

规则（详见 schema 文档）：

- 实体必须真实出现在段落中，禁止常识补全；数值逐字来自原文。
- 缩写定义对（"X (Y)"）是一个节点 + aliases，不是两个节点。
- 关系只建直接证据支持的；共现不是关系；转述/引用上下文/推测分别标
  `reported` / `citation_context` / `inference`。
- 同名不同对象分两个节点，写入 `not_merged`。

### 第 4 步：合并与校验

```bash
python3 "$SKILL_DIR/scripts/graph_contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json --work /app/work

python3 "$SKILL_DIR/scripts/graph_contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

`validate` 返回 `ok: true` 才算通过；error 必须修（quote 回查失败、缺字段、
ID 重复、端点不存在、evidence_kind 非枚举）。warning 逐条复核：未记录对齐决策、
查询不足 3 个、孤立节点、实体/关系类型未覆盖、别名出处不全、边方向不一致、
对齐 merged 缺出处、查询证据引用未定义节点/边。

> `apply` 合并 nodes/edges 后，若 `queries` 为空，会**自动生成至少 3 条**
> 基于现有节点/边与原文 quote 的查询（q1 中心实体关系、q2 单边关系、
> q3 图谱概览；小图用单节点证据补足）。这是保底交付，不替代更好的自定义查询。

### 第 5 步：执行 ≥3 个真实查询（可选增强）

如果预算允许，编写更贴合题面的 `/app/work/queries.json`（查询意图 + 命中的
节点/边 id），覆盖自动查询没有回答的问题：

```json
[
  {"id": "q1", "query": "MethodName 使用了哪些数据集？",
   "nodes": ["n1", "n3"], "edges": ["e1"],
   "answer": "……", "unresolved": []}
]
```

```bash
python3 "$SKILL_DIR/scripts/graph_query.py" --graph /app/output/result.json \
  --corpus /app/work/corpus.json --run-queries /app/work/queries.json \
  --out /app/work/query-results.json

python3 "$SKILL_DIR/scripts/graph_contract.py" apply \
  --result /app/output/result.json --patch /app/work/query-results.json \
  --case /input/case.json --work /app/work
```

### 第 6 步：导出与收尾

```bash
python3 "$SKILL_DIR/scripts/graph_query.py" --graph /app/output/result.json \
  --export-jsonld /app/output/graph.jsonld \
  --export-turtle /app/output/graph.ttl \
  --export-md /app/output/graph.md
```

再跑一次 validate；`status` 与 `pending_fields` 一致后结束。

### 预算不足时（64 请求 / 900 秒）

按优先级降级：① nodes/edges 落地并 apply（partial）→ ② 3 个查询 → ③ 对齐记录 →
④ 导出。每步都写盘，随时可停。

## 输出契约的处理

- `case.json` 的契约键可能是 `output_contract` / `outputContract` /
  `output_schema` / `required_outputs` / `outputs`；脚本递归查找。
- 契约字段名映射到标准图谱键：`knowledge_graph`/`graph`→主结构，`nodes`/`entities`
  →节点，`edges`/`relations`→边，`evidence`→扁平证据，`queries`→查询，
  `alignment`/`merge_records`/`cross_paper_alignment`→对齐，`conflicts`→冲突。
- 无法映射的字段（题目问题）留 `null` 并列入 `pending_fields` +
  `answers.template.json`，Agent 必须依据原文补答。
- 找不到契约时按默认图谱结构输出，并在 uncertainty 说明。

## 跨论文对齐（“对得齐”）

- 默认不合并；合并必须有正向身份证据（唯一标识符、显式 "the same as"、唯一命名实体同出处）。
- 同名不同对象 → `not_merged` 记录原因；不强迫合并，不把不同论文的条件/样本/数值合成一个结论。
- 同内容多格式（同 SHA-256）不是跨篇证据，`build_corpus.py` 会告警。
- 位置规则：用材料自带的段落 ID，材料无 PDF 页码时不得声称页码。

## 限制（必须如实告知）

- 抽取质量依赖 Agent 通读；脚本保证可复核性（quote 回查）但不保证召回率。
- 材料 JSON 形态是启发式识别；段落数异常时人工核对。
- 公式引用线性化原文，不做 LaTeX 还原。
- 详见 `references/limitations.md` 的失败模式表。

## 最小示例（示例，不是正式案例结果）

输入 `/input/case.json`：

```json
{
  "case_id": "example-kg-001",
  "output_contract": {
    "knowledge_graph": "带证据的节点与边",
    "nodes": "实体节点列表",
    "edges": "关系边列表",
    "evidence": "扁平证据列表"
  }
}
```

材料 `/input/primary-material.json`（示意）：

```json
{"body": [{"paragraph_id": "p-1", "section": "Methods",
           "text": "We evaluate CADP-Bench with CADP-Model on three tasks."}]}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

示意输出（`/app/output/result.json` 节选，已标注为示例）：

```json
{
  "case_id": "example-kg-001",
  "knowledge_graph": {
    "nodes": [{"id": "n1", "name": "CADP-Model", "type": "model",
               "source_id": "primary", "paragraph_id": "p-1",
               "quote": "CADP-Model", "confidence": "high"}],
    "edges": [{"id": "e1", "source": "n1", "target": "n2", "relation": "evaluates",
               "direction": "n1->n2", "condition": "",
               "source_id": "primary", "paragraph_id": "p-1",
               "quote": "evaluate CADP-Bench with CADP-Model on three tasks",
               "evidence_kind": "direct", "confidence": "high"}],
    "alignment": {"merged": [], "not_merged": [], "conflicts": []},
    "queries": []
  },
  "nodes": [{"id": "n1", "name": "CADP-Model", "type": "model", "source_id": "primary", "paragraph_id": "p-1", "quote": "CADP-Model", "confidence": "high"}],
  "evidence": [{"field": "nodes/n1", "source_id": "primary", "paragraph_id": "p-1", "quote": "CADP-Model"}],
  "status": "partial",
  "uncertainty": [],
  "sources": [{"source_id": "primary", "file": "primary-material.json", "sha256": "…"}]
}
```

## 自检清单

- [ ] `result.json` 能被 `json.load` 解析；`case_id` 与 case.json 一致
- [ ] `output_contract` 字段全部存在且非空（或已写明无法判断）
- [ ] 每个节点/边有 `source_id + paragraph_id + quote`，validate 回查通过
- [ ] 同名候选节点都有 merged 或 not_merged 记录；merged 带可回查出处
- [ ] 至少 3 个已执行查询，含子图与证据
- [ ] 边 `direction` 与 source->target 一致；别名条目出处齐全
- [ ] `status` 与 `pending_fields` / `uncertainty` 一致
- [ ] 没有 `__FILL__`、`TODO` 等占位符；示例输出已标注“示例”

## 文件说明

- `scripts/build_corpus.py`：JATS JSON/XML 与 PDF → 统一段落索引（corpus.json / paragraphs.jsonl）
- `scripts/graph_contract.py`：契约发现、骨架/模板、apply、validate（quote 回查）、去重建议
- `scripts/graph_query.py`：段落检索、查询执行与子图证据、JSON-LD / Turtle / Markdown 导出
- `scripts/run_case.py`：案例入口（语料 + 骨架 + 简报 + 模板）
- `scripts/pdf_structure.py`：PDF 解析器（复用自 pdf-structure-evidence Skill）
- `references/entity-relation-schema.md`：节点/边/对齐/查询字段与类型枚举
- `references/evidence-rules.md`：证据强度、quote 回查、跨论文对齐、诚实性规则
- `references/limitations.md`：限制、失败模式、维护信息
- `references/ab-comparison.md`：本地 mock 加固前后对照记录与异常路径行为（非正式 Benchmark）
- `examples/`：最小示例（示例数据）
