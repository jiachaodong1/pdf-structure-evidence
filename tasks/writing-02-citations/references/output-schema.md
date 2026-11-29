# 结果与引用报告字段说明

## result.json（契约输出）

| 字段 | 类型 | 说明 |
|------|------|------|
| `case_id` | string | 与 case.json 一致 |
| `formatted_references` | list | 每项：`index, formatted, style, doi, type, authors, year, title, journal, volume, issue, pages, page, block_id, source, printed_number, status, merged_from, raw, confidence` |
| `citation_issues` | list | 每项：`id, type, severity(error/warning/info), page, block_id, quote, detail, suggestion, marker` |
| `citation_map` | list | 每项：`marker, kind, page, block_id, source, sentence, maps_to[], status(ok/missing/ambiguous), matched_by(number/author_year), confidence`；末项可能是 `renumbering_proposal` 元信息（kind=meta） |
| `in_text_citations` | list | 每项：`kind(numeric/author_year/narrative/superscript), marker, numbers[]/items[], page, block_id, sentence, at_paragraph_end, confidence` |
| `dedup_report` | list | 每文档一份：`input_count, output_count, merge_groups[{keep_index, merged_index, reason, confidence, evidence}], rules, review_candidates` |
| `style_used` | string | `apa` / `gbt7714` / `ieee` |
| `manuscript` | dict | `{path, format, annotated, chars, note}`：指向 /app/output/manuscript.md 的描述符 |
| `evidence` | list | `{field, page, block_id 或 artifact_id, bbox, quote}`；quote 必须能在原文中找到 |
| `sources` | list | `{path, sha256, pages}` |
| `status` | string | `success/partial/undetermined/refused/failed` |
| `uncertainty` | list | 解析警告、低文本页、启发式字段、材料缺口 |
| `change_log` | list | 每次解析/合并/补答动作 |

说明：

- `pending_fields` 与 `_meta` 属于内部状态，分别写入 `/app/work/pending_fields.json` 与 `/app/work/run_meta.json`，不写入最终 `result.json`（`pending_fields` 仅当 `output_contract` 显式声明时保留）。
- 纯文本稿件的 `block_id` 为 `p1-b{n}`（n 为段落序号），PDF 块为 `p{page}-b{order}`；引用、映射与证据沿用同一 block_id 回查原文。

## citation report（parse.json 的 `citations` 字段 / work/citations/*.citations.json）

| 字段 | 说明 |
|------|------|
| `style` / `style_name` / `style_reasons` | 目标样式与判定依据（关键词命中/外部指定/形态推断） |
| `in_text_citations` | 正文引用标记（同上表） |
| `entries` | 解析后的条目（含 `printed_number`、`_orig_index` 之外的全部字段） |
| `dedup_report` | 去重报告（判据、合并证据、疑似重复候选） |
| `formatted_references` | 格式化文献表（每项含 `raw`、`confidence` 与证据字段） |
| `citation_map` | 正文引用 → 条目映射 + 重编号提案元项 |
| `citation_issues` | 一致性问题清单 |
| `renumbering_proposal` | `{old: new}` 或 null；字母序文献表为 null |
| `reference_list_order` | `alphabetical`（ACM/APA 常见）或 `first_use_or_unknown` |
| `summary` | `in_text_citation_count, numeric_markers, author_year_markers, entry_count, dedup_merged, issue_count, error_count, warning_count, renumbering_needed` |

## issue 类型一览

| type | severity | 含义 |
|------|----------|------|
| `missing_reference` | error | 正文引用了文献表没有的编号 / 作者-年组合 |
| `numbering_gap` | error | 文献表印刷编号不连续（已去重合并时跳过） |
| `uncited_reference` | warning | 文献表条目未在正文被引用 |
| `duplicate_reference` | warning | 自动归并的重复条目（含判据与置信度） |
| `duplicate_reference_candidate` | info | Jaccard 0.6–0.8 疑似重复，需人工确认 |
| `first_use_out_of_order` | warning | 数字制引用首次出现顺序与编号顺序不一致 |
| `mixed_citation_styles` | warning | 正文同时出现数字制与著者-出版年 |
| `year_suffix_ambiguity` | warning | (Author, Year) 对应多条，未用 a/b 后缀 |
| `format_inconsistent` | warning/info | DOI 缺失/结尾标点不统一 |
| `superscript_uncertain` | info | 上标推断的引用，需人工复核 |
| `citation_at_paragraph_end` | info | 引用集中在段落末尾，建议逐句核对 |

## 契约字段别名（contract.py 映射）

`formatted_references` ← formatted_references/formatted_bibliography/参考文献表 等；`citation_issues` ← citation_issues/consistency_issues/一致性问题 等；`citation_map` ← citation_map/引用映射 等；`in_text_citations` ← in_text_citations/citation_markers/正文引用 等；`dedup_report` ← dedup_report/merge_report/去重报告 等；`style_used` ← style_used/citation_style/引用样式 等；`manuscript` ← manuscript/edited_manuscript/稿件 等；`citation_summary` ← citation_summary/引用概况。完整列表见 `scripts/contract.py` 的 `ALIASES`。
