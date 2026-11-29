# 输出字段说明

## 1. `*.notes.json`（中间结构）

```json
{
  "schema_version": "1.0",
  "tool": {"name": "notes", "version": "1.0.0"},
  "source": {"path": "/input/paper.pdf", "sha256": "...", "pages": 16},
  "paper_card": {
    "title": "...",
    "title_block": "p1-b0",
    "authors": ["..."],
    "affiliations": ["..."],
    "venue": "...",
    "year": "2026",
    "doi": "...",
    "arxiv_id": "...",
    "research_question": "原文句/片段",
    "background": "原文句",
    "methods": "原文句",
    "data": "原文句",
    "key_results": "原文句或 null",
    "limitations": "原文句或 null",
    "conclusion": "原文句"
  },
  "paper_card_candidates": {
    "research_question": [{"page": 6, "block_id": "p6-b25", "quote": "..."}],
    "key_results": [],
    "limitations": []
  },
  "card_slot_sources": {
    "research_question": {"page": null, "block_id": "p6-b25",
                          "bbox": [x0, y0, x1, y1], "quote": "..."}
  },
  "section_notes": [
    {
      "order": 1,
      "section_title": "Abstract",
      "level": 1,
      "page": 1,
      "block_id": "p1-b22",
      "next_section": "Keywords",
      "section_kind": "abstract",
      "purpose": "该节首句/摘要句（原文）",
      "purpose_block": "p1-b23",
      "key_sentences": [{"kind": "methods", "text": "...", "block_id": "..."}],
      "note": "..."
    }
  ],
  "terms": [{"term": "...", "expansion": "...", "kind": "abbreviation",
             "first_page": 1, "first_block": "p1-b20",
             "definition_quote": "...", "occurrences": 12, "confidence": 0.9}],
  "key_sentences": [...],
  "coverage": {"sections": 23, "section_notes": 23, "paper_card_slots": 7},
  "warnings": ["..."]
}
```

### `paper_card` 语义槽

`research_question` / `background` / `methods` / `data` / `key_results` /
`limitations` / `conclusion`。值优先来自原文信号句；无匹配时为 `null`，
需 Agent 依据 `paper_card_candidates` 或原文补答。

### `section_notes` 字段

| 字段 | 说明 |
|------|------|
| `order` | 章节顺序 |
| `section_title` / `level` | 原文章节标题与层级 |
| `page` / `block_id` | 章节标题位置 |
| `next_section` | 下一节标题（承接关系） |
| `section_kind` | abstract/introduction/methods/results/discussion/conclusion/... |
| `purpose` / `purpose_block` | 该节首句与所在块（证据锚点） |
| `key_sentences` | 该节命中的信号句：`{kind, quote, page, block_id}` |
| `note` | 备注（抽取式拼接；无内容为空串） |

## 2. `result.json`（最终结果）

- 契约字段：`paper_card` / `section_notes` / `terms` / `evidence`（字段名以 case.json 为准）
- `evidence`：`[{field, slot, page, block_id/artifact_id, bbox, quote}]`
- `status`：`success / partial / undetermined / refused / failed`
- `uncertainty`：空槽、低文本页、启发式说明、原文未报告项
- `sources`：输入路径、SHA-256、页数
- `pending_fields`：`paper_card` 空槽时非空

## 3. 契约别名

| 契约字段 | 标准字段 |
|----------|----------|
| `paper_card` / `papercard` / `论文卡片` | `paper_card` |
| `section_notes` / `sectionnotes` / `章节笔记` | `section_notes` |
| `structured_notes` / `notes` / `结构化笔记` | `notes` |
| `terms` / `术语表` | `terms` |

## 4. 状态规则

- `paper_card` 有空槽 → `status=partial`，`pending_fields` 含 `paper_card`，生成模板
- Agent 补答后 `apply` 重算 pending；全部非空 → `status=success`
- 原文确实未报告：写 `"原文未报告"` + `uncertainty`，不要留 null 或编造
