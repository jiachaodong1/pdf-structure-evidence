# 字段字典（Nanopublication 结果结构，v2）

本文件定义 `result.json` 中 nanopublication 相关字段的语义、类型与约束，
供下游程序解析与人工复核对照。示例一律标注为示例。

## 结果顶层字段

| 字段 | 类型 | 语义 | 填写方式 |
|------|------|------|----------|
| `case_id` | string | 案例标识，与 `/input/case.json` 一致 | 脚本自动 |
| `nanopublications` | array | 按 nanopublication 结构组织的断言列表（核心交付） | `extract.py` 自动 |
| `assertions` | array | 与 `nanopublications` 一一对应的断言摘要（np_id + text + triple + scope + modality + confidence） | `extract.py` / `finalize` 自动 |
| `evidence` | array | 全部断言的证据汇总（含 np_id、document、page、block_id/artifact_id、quote） | 自动聚合 |
| `provenance` | array | 整份结果的来源元数据（文献、源文件 SHA-256、方法） | 自动 |
| `pubinfo` | object | 生成者、生成时间、许可 | 自动 |
| `publication` | object | 来源文献元数据（标题/作者/年份/arXiv/DOI/版本） | 自动（可复核） |
| `quality_report` | object | 抽取/拒绝/去重/缺口统计与判定规则 | 自动 |
| `status` | string | `success` / `partial` / `undetermined` / `refused` / `failed` | 自动重算 |
| `pending_fields` | array | 无法确定性回答的契约字段（标准 nanopub 契约为空） | 自动 |
| `uncertainty` | array | 未报告、无法判断、材料冲突、启发式字段的说明 | 自动 + 人工可补 |
| `sources` | array | 输入文件路径、SHA-256、页数 | 自动 |
| `change_log` | array | 解析/后处理的变更记录 | 自动 |

## 单条 nanopublication 结构

```json
{
  "id": "np-1",
  "assertion": {
    "text": "原文连续子串（一句/一个分句）",
    "triple": {
      "subject": "主体（取自谓词前原文）",
      "predicate": "受控谓词（见 relation-vocabulary.md）",
      "object": "对象（取自谓词后原文，修饰/并列边界截断）"
    },
    "scope": null,
    "modality": "reported"
  },
  "provenance": {
    "publication": {
      "title": "...", "authors": ["..."], "year": 2026,
      "arxiv_id": "...", "version": "v1", "doi": "...",
      "authors_source": "document | pdf_metadata | front_page_heuristic",
      "year_source": "arxiv_id | body_year_mode"
    },
    "location": {
      "page": 2,
      "block_id": "p2-b3",
      "document": "/input/paper.pdf",
      "section": "Abstract"
    },
    "method": "deterministic claim extraction v2.0.0 ..."
  },
  "pubinfo": {
    "creator": "pdf-nanopub-evidence-v2 (extract.py) v2.0.0",
    "created": "ISO8601",
    "license": "CC0（仅断言文本）；quote 版权属原文"
  },
  "evidence": [
    {
      "type": "direct_quote",
      "page": 2,
      "block_id": "p2-b3",
      "document": "/input/paper.pdf",
      "section": "Abstract",
      "quote": "原文逐字片段"
    }
  ],
  "extraction": {
    "rule": "active | passive | copula | zh_active",
    "matched_span": [123, 130],
    "sentence_id": "p2-b3-s2",
    "strength": 5.2,
    "extractor_version": "2.0.0"
  },
  "checks": [
    {"check": "C4_evidence", "status": "pass", "detail": "quote 在原文 ... 中找到"}
  ],
  "confidence": {
    "level": "high | medium | low",
    "score": 0.95,
    "signals": ["triple_complete", "controlled_predicate",
                "subject_grounded", "quote_grounded", "section:abstract"],
    "review_required": false,
    "basis": "确定性评分：...；0 警告 / 0 失败"
  }
}
```

## `quality_report` 结构

```json
{
  "extractor_version": "2.0.0",
  "documents": [
    {
      "source_document": "/input/paper.pdf",
      "sentences_scanned": 240,
      "candidates_after_dedup": 75,
      "selected": 16,
      "accepted": 16,
      "rejected_count": 5,
      "rejected": [
        {"reason": "duplicate", "detail": "same_triple",
         "page": 2, "block_id": "p2-b3", "sentence": "..."}
      ],
      "gaps": []
    }
  ],
  "totals": {
    "accepted": 16,
    "rejected": 5,
    "cross_document_duplicates": 0,
    "gaps": 0
  },
  "rules": {
    "granularity": "按句/分号/对照从句/编号列表拆分；C1 超限拒绝",
    "subject": "subject 取谓词前原文；裸代词/停用词/超长主体拒绝",
    "direction": "subject 在谓词前、object 在谓词后；C9 主体=对象拒绝",
    "grounding": "quote 为原文连续子串；C4 未落地拒绝",
    "duplicate": "文本相似度≥0.82 或三元组相同去重",
    "confidence": "检查通过项累加；低分保留并标记 review_required"
  }
}
```

## 证据类型受控词表

| type | 含义 |
|------|------|
| `direct_quote` | 正文原句引用（默认形态） |
| `table_data` | 表格数据（artifact_id + 可选 cell 定位） |
| `figure_caption` | 图或题注（artifact_id） |
| `formula_text` | 公式文本（artifact_id 或 block_id） |
| `inferred_from` | 非直接引用的推论（必须写明推断依据与原文位置） |
| `multiple_sources` | 多个位置共同支撑（各条 evidence 分别列出） |

## 状态与待补答

- 标准 nanopub 契约：六个核心字段全部自动填充，`pending_fields=[]`，
  `status=success`。
- 契约含额外判断字段（如自定义 `novelty_analysis`）：该字段进入
  `pending_fields`，生成 `answers.template.json`；补答后 `apply` + `finalize`。
- 0 条断言：`status=partial`，空字段进入 `pending_fields`，
  `quality_report.gaps` 写明原因。
- 输入缺失/解析失败：`status=failed`，`uncertainty` 写明。

## 置信度判定

见 `assertion-rules.md` 的"置信度"一节。要点：

- 检查失败/警告与确定性信号共同决定 `score`；
- `high ≥0.80`、`medium ≥0.60`、`low <0.60`；
- `low` 不丢弃，标 `review_required=true` 供人工复核。
