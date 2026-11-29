# 输出字段说明（v2）

`result.json` = `case_id` + 契约字段（名称以 case.json 的 `output_contract` 为准）+ 证据与状态字段。下面的“标准字段”是脚本内部名；`contract.py` 会通过别名与关键词模糊映射把题目字段名落到标准字段。

## 1. 契约字段

### formatted_references（列表）

按目标样式格式化的文献表，每条包含：

| 字段 | 含义 |
|---|---|
| `index` | 最终文献编号/列表序号（APA 为字母序位置；数字制为印刷编号或首次出现顺序） |
| `formatted` | 目标样式字符串（APA/GB-T/IEEE） |
| `style` | `apa` / `gbt7714` / `ieee` |
| `doi` / `doi_declared` | 合法 DOI / 原始声明的 DOI 字符串 |
| `authors` / `year` / `year_suffix` / `title` / `journal` / `volume` / `issue` / `pages` / `type` | 解析后的元数据 |
| `page` / `block_id` / `source_file` | PDF 页码/块号，或文献库文件路径 |
| `source` | `pdf` / `bibtex` / `ris` / `enw` / `nbib` / `csv` / `text` / `inline` / `manuscript_refs` |
| `printed_number` / `source_number` / `number_aliases` | 印刷编号、稿件引用编号、被合并条目的编号别名 |
| `status` | `ok` / `merged` |
| `merged_from` / `merge_reasons` | 被合并的输入序号与判据 |
| `raw` | 条目原始文本（证据可回查） |
| `confidence` | 作者/标题/期刊/DOI 的启发式置信度 |

### citation_issues（列表）

| 字段 | 含义 |
|---|---|
| `id` | `iss-01` … |
| `type` | 问题类型（见下） |
| `severity` | `error` / `warning` / `info` |
| `page` / `block_id` / `source_file` | 证据定位 |
| `quote` | 原文 quote（正文句子或条目原文） |
| `detail` / `suggestion` / `marker` | 说明、建议、相关引用标记 |
| `entry_index` | 相关文献编号（如有） |

问题类型：`missing_reference`、`duplicate_reference`、`duplicate_reference_candidate`、`uncited_reference`、`numbering_gap`、`first_use_out_of_order`、`mixed_citation_styles`、`target_style_mismatch`、`incomplete_entry`、`doi_format_invalid`、`year_suffix_ambiguity`、`year_suffix_required`、`superscript_uncertain`、`citation_at_paragraph_end`、`numbering_after_dedup`、`format_inconsistent`。

### citation_map（列表）

每条正文引用标记一条：

```json
{
  "marker": "[20, 36]", "kind": "numeric", "page": 3, "block_id": "p3-b12",
  "source": "paper.pdf", "sentence": "…",
  "maps_to": [{"entry_index": 20, "source_number": 20,
               "authors": ["…"], "year": "2024", "title": "…"}],
  "status": "ok", "matched_by": "number", "confidence": 0.9
}
```

`status`：`ok` / `missing` / `ambiguous`。同一文献的多个印刷编号（去重别名）只保留一个目标。

### in_text_citations（列表）

`kind`（`numeric` / `superscript` / `author_year` / `narrative`）、`marker`、`numbers`、`items`、`page`、`block_id`、`source`、`position`、`block_order`、`at_paragraph_end`、`sentence`、`confidence`。

### dedup_report（对象；多文档时为列表）

`input_count`、`output_count`、`merge_groups`（`keep_input`/`keep_index`/`merged_inputs`/`merged_labels`/`reason`/`reasons`/`confidence`/`evidence`）、`review_candidates`（Jaccard 0.6–0.8，未合并）、`rules`、`note`。

### style_used（字符串）

样式显示名：`APA 7th`、`GB/T 7714-2015 顺序编码制`、`IEEE Reference Guide (numeric)`。

### manuscript（对象）

```json
{
  "path": "/app/output/manuscript.md",
  "format": "markdown",
  "style": "GB/T 7714-2015 顺序编码制",
  "kind": "annotated | converted | renumbered",
  "annotated": true, "converted": false, "renumbered": false,
  "chars": 12345,
  "variants": {"annotated": "...", "converted": "...", "renumbered": "...", "main": "..."},
  "note": "..."
}
```

### verification_notes / deduplication_decision（字符串）

- `verification_notes`：离线核验说明（条目数、DOI 可提取/格式有效/无 DOI、字段缺口、去重统计），并明确“DOI 真实性与数据库元数据未联网核验”。
- `deduplication_decision`：逐组说明保留条目、被合并输入序号、判据与置信度；列出未自动合并的人工复核候选。

### renumbering_proposal（对象）

`{旧编号: 新编号}`；无编号变化时为 `{}`。

### sources / uncertainty / change_log / data_gaps / manual_review_items

- `sources`：`[{path, sha256, pages}]`
- `uncertainty`：解析警告、低文本页、启发式字段、离线核验边界
- `change_log`：`[{action, detail, old_to_new?}]`（若契约字段名为 change_log，会追加工具运行记录）
- `data_gaps`：材料缺口（缺文献库、PDF 解析失败、转换未解析标记等）
- `manual_review_items`：疑似重复、未引用/缺失引用等需人工确认的条目

## 2. 证据字段

```json
{"field": "formatted_references", "page": null, "block_id": null,
 "source_file": "/input/refs.bib",
 "quote": "@article{smith2020, author = {Smith, John and Doe, Jane}, ..."}
```

`validate` 的 quote 回查顺序：对应 block 原文 → 文献表原文 → `source_file` 文件全文（归一化空白/标点后子串匹配）。

## 3. 状态与待补答

- `status`：`success` / `partial` / `undetermined` / `refused` / `failed`
- `pending_fields`：只包含“材料中无法推导”的字段；引用管理字段（格式化文献表、问题、映射、去重、样式、稿件、核验、去重决策、编号）正常情况全部自动填充
- 结构性空列表（如无重复时的 merge_groups、无编号变化时的 renumbering_proposal）不算待补答，会在 `uncertainty` 说明

## 4. 原始产物

`/app/work/parses/*.parse.json` 保存块级解析；`/app/work/citations/*.citations.json` 保存完整分析报告；`/app/output/bibliography.json` 是便于继续编辑的文献表快照。
