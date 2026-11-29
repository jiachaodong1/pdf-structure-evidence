# 输出字段说明（result.json）

本 Skill 的最终结果写入 `/app/output/result.json`。字段名以 `case.json` 的
`output_contract` 为准；无契约时使用默认字段集
`title / language_direction / translated_segments / glossary / verification`。

## 通用字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `case_id` | string | 案例标识，取自 case.json |
| `status` | string | `success` / `partial` / `undetermined` / `refused` / `failed` |
| `pending_fields` | list | 尚未补答的契约字段；为空且 status=success 才表示完成 |
| `evidence` | list | `[{field, page, block_id 或 artifact_id, bbox, quote, segment_id}]`；quote 必须能在对应原文中找到 |
| `uncertainty` | list | 解析警告、低文本页、未译原因、核验未决问题 |
| `sources` | list | `[{path, sha256, pages}]` 输入材料指纹 |
| `change_log` | list | parse / apply_patch / verify 等动作记录 |

## 翻译任务字段

### translated_segments（段落级双语对照）

每项一个翻译单元，与 `/app/work/parses/<name>.segments.json` 的 segment_id 一一对应：

| 键 | 说明 |
|----|------|
| `segment_id` | 全篇唯一段号（s1..sn），阅读顺序 |
| `type` | `heading` / `para` / `caption` / `table` / `reference` / `formula` / `footnote` |
| `page` | 页码 |
| `block_id` | 正文块证据 id（表格/公式用 `artifact_id`） |
| `bbox` | 位置 |
| `continues_from` | 跨页/跨栏接续的前段段号（可选） |
| `source` | 原文（保留原文片段，非 paraphrase） |
| `translation` | 译文；null 表示未译（必须带 `flags: ["未译"]`） |
| `notes` | 译法依据、术语出处、长句拆分说明、不确定点 |
| `flags` | `未译` / `保留原文` / `保留原式` / `待核` / `短块` |

### glossary（术语表）

| 键 | 说明 |
|----|------|
| `term` | 源语言术语（原文拼写） |
| `translation` | 锁定译名；全篇唯一 |
| `count` | 原文出现次数（zh 引号术语可能为 null） |
| `first_page` / `first_block_id` | 首次出现位置（证据） |
| `confidence` | `high`（多词/缩写）/ `medium`（引号/英文术语）/ `low`（高频单字串） |
| `note` | 候选来源说明或弃用别名说明 |

### verification（核验报告，verify.py 回写）

| 键 | 说明 |
|----|------|
| `coverage` | 已译单元数 / 单元总数 |
| `untranslated_segments` | 未译段号列表 |
| `problems` | 候选问题：`missing_numbers`、`missing_citation_*`、`negation_missing`、`limiter_missing` 等 |
| `glossary` | 术语一致性：`consistent` / `unused` / `under_used` / `left_untranslated` |
| `needs_human_confirmation` | 是否存在需要人工确认的候选问题 |

### language_direction

如 `en→zh`、`中译英`。自动填充顺序：case.json 显式字段 →
契约描述中的"中译英/英译中" → 留 pending。

## 别名映射（contract.py 自动解析）

- `translated_segments` ← `bilingual_segments` / `paragraph_translations` / `translations` / `译文` / `双语对照` 等
- `glossary` ← `terminology_table` / `term_glossary` / `术语表` / `术语` 等
- `language_direction` ← `translation_direction` / `source_language` / `翻译方向` 等
- `verification` ← `translation_checks` / `quality_checks` / `译文核验` / `核验报告` 等

契约里的字段名不重命名，别名只用于把契约字段接到正确的生成逻辑。
