# 输出字段说明（result.json）

本 Skill 的最终结果写入 `/app/output/result.json`。字段名以 `case.json` 的
`output_contract` 为准；无契约时使用默认字段集
`title / language_direction / translated_segments / glossary / verification`。

## 通用字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `case_id` | string | 案例标识，取自 case.json；缺失时用 case.json 文件名或 `unknown-case` |
| `status` | string | `success` / `partial` / `undetermined` / `refused` / `failed` |
| `pending_fields` | list | 仍需 Agent 补答的契约字段；为空且 status=success 才表示完成 |
| `evidence` | list | `[{field, page, block_id 或 artifact_id, bbox, quote, segment_id}]`；quote 必须能在对应原文中找到 |
| `uncertainty` | list | 解析警告、低文本页、未译原因、材料解析失败、核验未决问题 |
| `sources` | list | `[{path, sha256, pages, material_type}]` 输入材料指纹与解析方式 |
| `change_log` | list | parse / baseline_enrich / apply_patch / verify 等动作记录 |

## 运行状态的含义

| status | 触发条件 |
|--------|----------|
| `failed` | 没有任何可用材料，或全部材料解析失败（result.json 仍会写出，进程返回 0） |
| `partial` | 材料已解析，但译文未全部完成 / 有未决核验问题 / 有材料解析失败 |
| `success` | 契约字段齐全，`translated_segments` 无 translation 为空，verify 无未决问题 |
| `undetermined` | 材料无法判断（例如扫描件无文本层且无 OCR） |
| `refused` | 任务超出材料范围或明确拒绝作答 |

## 翻译任务字段

### translated_segments（段落级双语对照）

每项一个翻译单元，与 `/app/work/parses/<name>.segments.json` 的 segment_id 一一对应：

| 键 | 说明 |
|----|------|
| `segment_id` | 全篇唯一段号（s1..sn），阅读顺序 |
| `type` | `heading` / `para` / `caption` / `table` / `reference` / `formula` / `footnote` |
| `page` | 页码（PDF 为真实页；文本材料为伪页） |
| `block_id` | 正文块证据 id（表格/公式用 `artifact_id`） |
| `bbox` | 位置（文本材料为合成 bbox，不代表真实版面） |
| `continues_from` | 跨页/跨栏接续的前段段号（可选） |
| `source` | 原文（保留原文片段，非 paraphrase） |
| `translation` | 译文；空字符串 `""` 表示未译（必须带 `flags: ["未译"]`，不用 null） |
| `notes` | 译法依据、术语出处、长句拆分说明、不确定点 |
| `flags` | `未译` / `保留原文` / `保留原式` / `待核` / `短块` |

**baseline 语义**：`run_case.py` 生成的草稿会把所有段列出。公式段与参考文献段按规则
`translation=source` + `flags:["保留原文"]/["保留原式"]`；其余段 `translation=""` +
`flags:["未译"]`。这不是“已完成的译文”，只是可编辑脚手架；`validate` 会报告
`untranslated_segments` 数量，`apply`/`verify` 在仍有空 translation 时保持 partial。

### glossary（术语表）

| 键 | 说明 |
|----|------|
| `term` | 源语言术语（原文拼写） |
| `translation` | 锁定译名；全篇唯一。baseline 中为空字符串 `""`，等待填写 |
| `count` | 原文出现次数（zh 引号术语可能为 null） |
| `first_page` / `first_block_id` | 首次出现位置（证据） |
| `confidence` | `high`（多词/缩写）/ `medium`（引号/英文术语）/ `low`（高频词/高频词组） |
| `note` | 候选来源说明或弃用别名说明 |

### verification（核验报告）

`run_case.py` 先写入核验脚手架（`status: pending_translation`，含单元总数/已译数/覆盖率）；
运行 `verify.py check` 后由脚本回写正式报告：

| 键 | 说明 |
|----|------|
| `coverage` | 已译单元数 / 单元总数 |
| `untranslated_segments` | 未译段号列表（前 50） |
| `problems` | 候选问题：`missing_numbers`、`missing_citation_*`、`negation_missing`、`limiter_missing` 等 |
| `glossary` | 术语一致性：`consistent` / `unused` / `under_used` / `left_untranslated` |
| `needs_human_confirmation` | 是否存在需要人工确认的候选问题 |

### language_direction

如 `en→zh`、`中译英`。自动填充顺序：case.json 显式字段 →
契约/题面中的“中译英/英译中” → 留 pending。

## 证据与来源

- 每段 baseline 的 evidence：`quote` 取该段原文前 200 字符，`validate` 会检查它是否真的
  出现在对应 block（表格/图注/公式按 artifact_id 到 Markdown/题注/公式文本中查找）；
- `sources[].material_type`：`pdf` / `txt` / `md` / `tex` / `docx` / `rst`，
  或 PDF 兜底的 `pdf-text-pdftotext` / `pdf-text-mutool` / `pdf-text-pypdf`；
- 文本材料的 `pages` 是伪页数，`warnings`/`uncertainty` 会明确说明。

## 别名映射（contract.py 自动解析）

- `translated_segments` ← `bilingual_segments` / `paragraph_translations` / `translations` / `译文` / `双语对照` 等
- `glossary` ← `terminology_table` / `term_glossary` / `术语表` / `术语` 等
- `language_direction` ← `translation_direction` / `source_language` / `翻译方向` 等
- `verification` ← `translation_checks` / `quality_checks` / `译文核验` / `核验报告` 等

契约里的字段名不重命名，别名只用于把契约字段接到正确的生成逻辑。
