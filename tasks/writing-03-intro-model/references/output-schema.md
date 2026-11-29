# 输出字段与校验规则

## 结果文件

`/app/output/result.json` 必须包含：

- `case_id`：与 `case.json` 一致；
- `output_contract` 的全部字段（字段名不改）；
- `claim_ledger`、`evidence`、`citations`、`bibliography`；
- `status`、`pending_fields`、`uncertainty`、`sources`、`change_log`；
- `evidence_report`（取证统计）、`review_flags`（材料缺口）。

正文/文献表：`introduction.md`、`related_work.md`、`references.md`、
`manuscript_section.md`、`writing_report.md`。
校验：`/app/output/validation.json`。

## 语义字段

| 字段 | 类型 | 必写 | 内容 |
|------|------|------|------|
| `introduction` | string | 契约含则必写 | 4–6 段：背景→约束→为何现在→空白→方法→贡献 |
| `related_work` | string | 契约含则必写 | 2–5 组，同维度比较 |
| `research_gap` | string | 契约含则必写 | 由已引工作推出的空白 + 对应 + 范围 |
| `gap_derivation` | list[object] | 契约含则必写 | 空白/类型/支持文献/共同限制/对应贡献/证据 |
| `contributions` | list[object] | 契约含则必写 | id/text/anchor/anchor_quote/status |
| `related_work_groups` | list[object] | 契约含则必写 | group/dimension/members/what/limits/relation |
| `contribution_map` | list[object] | 契约含则必写 | 贡献→方法/结果/图表锚点 + scope |
| `claim_ledger` | list[object] | **始终必写** | claim/kind/citations/evidence/status/used_in |
| `evidence` | list[object] | **始终必写** | field/block_id/page/quote/supports |
| `citations` | list[object] | compose 派生 | key/authors/year/title/venue/doi/evidence |
| `bibliography` | list[object] | compose 派生 | 实际引用的文献表 |
| `background` | string | 可选 | 研究背景独立字段 |
| `comparison_matrix` | list[object] | 可选 | 同维度比较矩阵 |
| `timeline` | list[object] | 可选 | 组内年份（只用文献库年份） |

## 结构字段（自动）

`paper_metadata`、`abstract`、`outline`、`input_stats`、`sources`、`language`、
`citation_style`、`evidence_report`、`review_flags`、`uncertainty`、`status`、
`change_log`。这些字段由脚本填入，模型不应改写；若契约要求，脚本保证存在。

## validate 的错误（必须修）

| code | 含义 | 修法 |
|------|------|------|
| `missing_field` / `empty_field` | 契约字段缺失或为空 | 写作该字段；确实无法判断写 null + uncertainty 并保持 partial |
| `placeholder` | 含 TODO/__FILL__ 等 | 替换为真实内容或 null |
| `status_mismatch` | 有 pending 却 success | 改回 partial |
| `unresolved_citation` | 正文引用无法解析 | 改用文献库 key |
| `citation_not_in_library` | citations 含库外条目 | 删除或改 key |
| `quote_not_found` | 证据 quote 找不到 | 改成逐字原文或删论断 |
| `claim_unsupported` | 论断无引用/证据 | 补引用/证据或标作者判断 |
| `claim_citation_unknown` | 论断引用库外 key | 改 key |
| `group_member_unknown` | 分组成员不在文献库 | 改成员或删组 |
| `gap_work_unknown` | 空白支持文献不在库 | 改 key |
| `intro_no_citations` | 引言无可解析引用 | 给具体论断加引用 |
| `contribution_empty` | 贡献条目缺文本 | 补文本或删除 |

## validate 的 warning（建议修）

`status_partial`、`citation_metadata_incomplete`、`citation_not_listed`、
`quote_not_in_block`/`block_locator_incorrect`、`group_no_dimension`、
`group_not_written`、`group_not_cited_in_related_work`、`contribution_no_anchor`、
`contribution_still_candidate`、`gap_without_support`、`intro_short`、
`intro_missing_*`、`related_work_short`、`related_work_no_comparison`、
`number_not_in_source`、`few_semantic_fields`、`no_claim_ledger`、`no_groups`。

warning 不阻塞 `ok=true`，但会影响评审对完整性/可核验性的判断；能在预算内修就修。

## 自检清单

- [ ] result.json 可 `json.load`，`case_id` 一致
- [ ] 契约字段全部存在且非空（或 null + uncertainty + partial）
- [ ] `pending_fields` 为空，或 `status=partial` 且原因明确
- [ ] 引言含背景/问题/空白/方法/贡献信号，引用落在论断上
- [ ] 相关工作 2–5 组，每组有维度、做法、条件、局限、与本文关系
- [ ] 每条空白有 supporting works 或标作者判断
- [ ] 每条贡献有方法/结果/图表锚点
- [ ] claim_ledger 每条有引用或证据
- [ ] citations 的 key 全部在文献库；元数据齐全或已说明
- [ ] evidence quote 可回查；数字能在材料中找到
- [ ] validation.json `ok=true`
- [ ] 没有 TODO/__FILL__ 占位符；示例已标注“示例”
