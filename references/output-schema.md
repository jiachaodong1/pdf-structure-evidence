# 输出字段说明

## 1. `*.parse.json`（中间结构，供检索与复核）

```json
{
  "schema_version": "1.0",
  "tool": {"name": "pdf_structure", "version": "1.0.0"},
  "source": {
    "path": "/input/paper.pdf",
    "sha256": "...",
    "bytes": 123456,
    "pages": 12,
    "pages_parsed": 12,
    "metadata": {"title": "...", "author": "..."}
  },
  "document": {
    "title": "...",
    "title_block": "p1-b0",
    "abstract": "...",
    "abstract_block": "p1-b5",
    "keywords": ["..."],
    "authors": ["..."],
    "affiliations": ["..."],
    "authors_method": "heuristic-first-pages",
    "affiliations_method": "heuristic-first-pages",
    "authors_confidence": 0.6,
    "affiliations_confidence": 0.5,
    "body_font_size": 9.0,
    "sections": [
      {"title": "1 Introduction", "level": 1, "page": 2,
       "block_id": "p2-b3", "bbox": [x0, y0, x1, y1], "number": "1"}
    ],
    "references": [
      {"index": 1, "text": "...", "page": 12, "block_id": "p12-b4", "doi": "..."}
    ]
  },
  "pages": [
    {
      "page": 1,
      "width": 612, "height": 792,
      "text_layer": true,
      "ocr": false,
      "chars": 3200,
      "margins": [{"text": "...", "bbox": [...], "zone": "header"}],
      "blocks": [
        {
          "id": "p1-b0",
          "order": 0,
          "type": "heading|body|caption|formula|footnote|figure_label",
          "text": "...",
          "bbox": [x0, y0, x1, y1],
          "font_size": 18.0,
          "bold_ratio": 1.0,
          "lines": [{"text": "...", "bbox": [...]}],
          "evidence": {"page": 1, "bbox": [...], "block_id": "p1-b0",
                       "method": "pymupdf-text"}
        }
      ],
      "tables": ["p3-t1"],
      "figures": ["p3-f1"]
    }
  ],
  "tables": [
    {"id": "p3-t1", "page": 3, "bbox": [...], "rows": 5, "cols": 4,
     "cells": [["..."]], "markdown": "| ... |", "fill_ratio": 0.95,
     "caption": "Table 1. ...", "caption_block": "p3-b2",
     "continued_from": null,
     "method": "pymupdf-find_tables-lines", "confidence": 0.98}
  ],
  "figures": [
    {"id": "p3-f1", "page": 3, "bbox": [...], "image_bbox": [...],
     "caption": "Figure 1. ...", "caption_block": "p3-b7",
     "image_present": true, "confidence": 0.9}
  ],
  "formulas": [
    {"id": "p4-eq1", "page": 4, "number": "1", "text": "...", "bbox": [...],
     "block_id": "p4-b9"}
  ],
  "coverage": {
    "pages": 12, "pages_with_text": 11, "ocr_pages": [],
    "low_text_pages": [7], "total_chars": 40000,
    "tables": 3, "figures": 5, "formulas": 2, "sections": 18, "references": 40
  },
  "warnings": ["..."]
}
```

### 证据 ID 规则

| 类型 | ID 格式 | 例 |
|------|---------|----|
| 文本块 | `p{页}-b{页内序号}` | `p3-b7` |
| 表格 | `p{页}-t{页内序号}` | `p5-t1` |
| 图 | `p{页}-f{页内序号}` | `p2-f1` |
| 公式 | `p{页}-eq{页内序号}` | `p4-eq1` |
| 参考文献 | 使用其 `block_id` | `p12-b4` |

`bbox` 使用 PDF 页面坐标（点，左上角为原点），格式 `[x0, y0, x1, y1]`。

## 2. `result.json`（最终提交结果）

```json
{
  "case_id": "...",
  "<output_contract 字段名>": "...",
  "evidence": [
    {"field": "title", "page": 1, "block_id": "p1-b0",
     "bbox": [...], "quote": "原文片段"}
  ],
  "status": "success|partial|undetermined|refused|failed",
  "uncertainty": [
    {"source": "/input/paper.pdf", "note": "第 7 页为扫描页，无 OCR 工具"}
  ],
  "sources": [
    {"path": "/input/paper.pdf", "sha256": "...", "pages": 12}
  ],
  "change_log": [{"action": "parse", "tool": "pdf_structure", "at": "..."}],
  "pending_fields": [],
  "_meta": {"tool_version": "1.0.0", "contract_path": "/output_contract"}
}
```

### 状态含义

| status | 含义 | 使用条件 |
|--------|------|----------|
| `success` | 成功 | 契约字段齐全，关键结论有证据 |
| `partial` | 部分完成 | 有字段未填、材料缺失或只完成部分页面 |
| `undetermined` | 无法判断 | 材料不足/冲突，无法给出可靠结论 |
| `refused` | 拒答 | 任务超出材料或安全边界，需写明理由 |
| `failed` | 失败 | 无 PDF、解析崩溃、加密无法打开等 |

### 契约字段别名映射（常见）

| 契约字段 | 解析器字段 |
|----------|-----------|
| `paper_title` / `document_title` | `title` |
| `author_list` / `authors` | `authors` |
| `abstract_text` / `summary` | `abstract` |
| `section_hierarchy` / `toc` / `headings` | `sections` |
| `table_list` / `table_markdown` | `tables` |
| `figure_captions` / `figure_list` | `figures` |
| `equation_list` / `equations` | `formulas` |
| `bibliography` / `reference_list` | `references` |
| `reading_order` / `plain_text` / `markdown` | `full_text` |
| `num_pages` / `pages` | `page_count` |

契约字段名本身不会被改写；映射只用于决定如何从解析结果填充。

## 3. `answers.json`（Agent 补答补丁）

```json
{
  "字段名": "答案",
  "evidence": [
    {"field": "字段名", "page": 3, "block_id": "p3-b7", "quote": "原文片段"}
  ]
}
```

`contract.py apply` 会：

- 普通键：覆盖或合并到 `result.json`
- `evidence` / `uncertainty` / `sources`：追加
- 重新计算 `pending_fields` 与 `status`
- 追加一条 `change_log`
