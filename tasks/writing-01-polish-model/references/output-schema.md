# result.json 字段说明（model-first v4）

`/app/output/result.json` 是最终结果。字段名以 `case.json` 的
`output_contract` 为准；没有契约时使用默认字段集。下表按“填充来源”标注。

## 1. 字段与填充来源

| 标准字段 | 填充来源 | 说明 |
|---|---|---|
| `case_id` | 脚本 | 来自 case.json；找不到时用文件名 |
| `revised_text` | **模型** | 完整润色文本；多文件用 `## 文件名` 分节。模型未写 → 空，status=partial |
| `changes` | **模型** | 逐条修改记录；文本有改动时必须非空 |
| `terminology_table` | 脚本候选 + 模型确认 | 脚本从 case 约束/显式定义/拼写漂移给候选；模型可改 |
| `preservation_audit` | apply 现场重算 | 10 类 token + 三层强度；模型自报值被忽略 |
| `section_map` | 脚本 + apply | run_case 先给原文统计；apply 按改文重算 |
| `evidence` | apply 自动派生 | 从 changes 的 original 派生 quote；保证可回查 |
| `sources` | 脚本 | 输入路径、SHA-256、类型、字符数 |
| `input_stats` | 脚本 | 文档/段落/句子/词数、语言 |
| `confirm_items` | **模型** | 需要作者确认的语义问题 |
| `style_notes` | **模型**（脚本给初始范围说明） | 语域、分节、未改项、大改理由 |
| `change_summary` | 模型或 apply 自动统计 | 为空时 apply 生成类型/文件分布摘要 |
| `quality_checks` | apply | 9 项检查摘要（conservation/terminology/strength/audit/diffstat/structure/position/record/evidence） |
| `status` | apply/finalize | success/partial/undetermined/refused/failed |
| `pending_fields` | apply/finalize | 仍为空的契约字段（排除自动字段） |
| `uncertainty` | 脚本 + apply | 材料缺失、PDF 低文本、审计失败、对齐近似等 |
| `tool_log` | 脚本 + apply | 运行动作与时间；不记录模型推理 |
| `_meta` | 脚本 | 版本、design=model-first、契约位置、alignment、semantic_fields_pending |

## 2. 契约别名

`output_contract` 可能用别名：

- `revised_manuscript` / `polished_text` / `final_text` → `revised_text`
- `edit_records` / `change_records` / `修改记录` → `changes`
- `glossary` / `term_table` / `术语表` → `terminology_table`
- `conservation_audit` / `语义守恒` → `preservation_audit`
- `section_audit` / `章节结构` → `section_map`
- `source_map` / `证据链` → `evidence`
- `revision_summary` / `修改摘要` → `change_summary`

`apply` 会把标准字段同步到契约字段名，保证平台读取的是最新值。

## 3. 附加字段

即使契约没有列 `preservation_audit` / `section_map` / `evidence` /
`quality_checks`，结果也会附带这些字段，避免“只有文字结论、没有审计证据”。
额外字段不影响契约校验。

## 4. status

| 值 | 含义 |
|---|---|
| `success` | 契约字段齐、revised_text 非空、审计 pass、强度未跨层、validate 无硬错误 |
| `partial` | 仍有字段待模型补答，或审计/强度未通过；需在 uncertainty 说明 |
| `undetermined` | 材料不足/冲突，无法判断；写明原因 |
| `refused` | 任务超出润色范围（如要求改数据/结论）；写明依据 |
| `failed` | 无材料/摄取失败；仍写 result.json 与 uncertainty，审计 not_run |

## 5. 输出文件

- `/app/output/result.json`：最终结果（必需）
- `/app/output/revised.md`：`contract.py export` 导出的可编辑润色稿
- `/app/work/docs/*.doc.json`：段落-句子坐标模型
- `/app/work/evidence_pack.json` / `.md` / `evidence/*.md`：证据包
- `/app/work/answers.template.json`：语义字段作答模板
- `/app/work/case_brief.md`：运行简报与下一步命令

这些中间产物可复查，但不是正式案例答案；示例文件均标注“示例”。
