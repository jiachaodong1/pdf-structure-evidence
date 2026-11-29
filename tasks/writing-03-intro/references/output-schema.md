# 输出字段与校验规则

本文件说明 `result.json` 的标准字段、契约别名、状态语义与 `contract.py validate` 的检查项。字段名最终以 `case.json` 的 `output_contract` 为准；未识别的自定义字段会原样保留并列入 `pending_fields`。

## 1. 顶层字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `case_id` | string | 与 `case.json` 的 `case_id`/`caseId`/`id` 一致 |
| 契约字段 | any | 字段名不改；类型按契约说明，通常是 string/list/dict |
| `claim_ledger` | list | 论断—引用—证据账本；本题通用交付 |
| `evidence` | list | 证据列表，每条含 `field/page/block_id/quote` |
| `citations` | list | 实际引用条目，按首次出现排序 |
| `bibliography` | list | 实际引用文献表（按样式格式化）；未引用条目不列入 |
| `status` | string | `success` / `partial` / `undetermined` / `refused` / `failed` |
| `pending_fields` | list[str] | 仍为空或仍是脚手架的契约字段 |
| `pending_details` | list[dict] | 每个 pending 的原因与标准字段映射 |
| `uncertainty` | list[str] | 材料缺口、解析警告、无法判断项 |
| `sources` | list[dict] | 输入路径、类型、字节数、SHA-256 |
| `change_log` | list[dict] | draft / apply_patch / compose 记录 |
| `output_files` | dict | 导出的 Markdown 文件路径（compose 写入） |

## 2. 契约字段别名

`contract.py` 会把常见名字归一到标准字段（大小写、空格、下划线不敏感）：

| 标准字段 | 常见别名 |
|----------|----------|
| introduction | introduction, intro, intro_text, intro_draft, introduction_text, introduction_section, introduction_and_background, 引言, 绪论 |
| related_work | related_work(s), related_work_section, related_work_draft, literature_review, related_literature, lit_review, 相关工作, 文献综述 |
| background | research_background, background, background_section, 研究背景 |
| research_gap | research_gap, gap, gap_analysis, gap_statement, problem_statement, 研究空白, 研究缺口, 问题陈述 |
| contributions | contributions, contribution, contribution_statement, contributions_list, key_contributions, 主要贡献, 贡献 |
| claim_ledger | claim_ledger, claims, claim_evidence, claim_source_map, claim_map, 论断证据表, 论断表 |
| citations | citations, citation_list, citations_used, cited_references, references_used, citation_entries, 引用列表 |
| evidence | evidence, source_map, evidence_list, source_evidence, supporting_evidence, 证据 |
| related_work_groups | related_work_groups, related_work_taxonomy, groups, taxonomy, grouping, 相关工作分组 |
| contribution_map | contribution_map, contribution_evidence, contribution_alignment, contribution_to_evidence, 贡献对照 |
| bibliography | bibliography, references, reference_list, works_cited, 参考文献, 文献表 |
| gap_derivation | gap_derivation, gap_reasoning, 空白推导 |
| comparison_matrix | comparison_matrix, comparison_table, 比较矩阵 |
| paper_metadata | paper_metadata, metadata, paper_info, paper_profile, 论文信息 |
| abstract | abstract, summary, 摘要 |
| outline | outline, section_outline, structure, 大纲, 提纲 |
| input_stats | input_stats, statistics, stats, 输入统计 |
| language | language, 语言 |
| citation_style | citation_style, style, 引用格式 |
| uncertainty | uncertainty, uncertainties, limitations, 不确定性 |
| status | status, 运行状态 |
| change_log | change_log, changelog, 修改记录 |

## 3. `claim_ledger` 条目

```json
{
  "id": "CL1",
  "claim": "Flat parsing pipelines cannot preserve merged-table topology.",
  "kind": "gap",
  "citation_keys": ["key1", "key2"],
  "evidence": [{"page": 2, "block_id": "p2-b7", "quote": "原文句"}],
  "status": "supported",
  "used_in": "introduction"
}
```

- `kind`：`background` / `problem` / `gap` / `contribution` / `method` / `result` / `comparison` / `limitation`
- `status`：
  - `supported`：有至少一个可解析引用，或有可回查证据
  - `inferred`：由多条证据归纳，仍建议给依据；validate 会按普通论断检查
  - `author_judgment`：作者判断，正文必须有 “we argue/we believe/我们判断/我们推测” 等显式措辞，不挂虚假引用
- 贡献类论断建议在 `contribution_map` 中有对应条目

## 4. `related_work_groups` 条目

```json
{
  "group": "Flat Markdown pipelines",
  "dimension": "output representation and verifiability",
  "members": ["key1", "key2"],
  "what_they_do": "……",
  "limitations": "……",
  "relation_to_this_work": "……",
  "status": "written"
}
```

- `members` 必须全部是文献库 `bibkey`
- 每组至少写 `dimension` 与 `what_they_do`；`limitations` / `relation_to_this_work` 建议必填
- validate 会检查：成员存在、比较维度非空、组内成员是否在 related_work 正文出现

## 5. `contribution_map` 条目

```json
{
  "contribution": "We introduce a benchmark of N pages.",
  "method_or_result_anchor": "p7-b3 或 result-3 或 Table 2",
  "anchor_quote": "原文证据句",
  "figure_or_table": [{"id": "p5-t1", "type": "table", "page": 5}],
  "claim_id": "CL6",
  "evidence": [{"page": 7, "block_id": "p7-b3", "quote": "原文句"}],
  "scope_caveat": "仅覆盖……，不外推到……",
  "status": "verified"
}
```

- `status=verified` 表示作者已核对锚点；`candidate` 会被 validate 提示
- `scope_caveat` 写不适用范围，防止贡献夸大

## 6. `citations` 条目（compose 自动生成，也可由 Agent 填）

```json
{
  "key": "key1", "index": 1,
  "authors": ["A. Author", "B. Author"],
  "year": "2024", "title": "Title", "venue": "Venue", "doi": "10.xxxx/yyyy",
  "evidence": [{"page": 10, "block_id": "p10-b3", "quote": "文献条目原文"}],
  "cited_in": ["introduction", "related_work"],
  "formatted": "IEEE/APA/GB-T 格式化结果"
}
```

## 7. `evidence` 条目

```json
{"field": "introduction", "claim": "论断摘要（可选）", "page": 2,
 "block_id": "p2-b7", "quote": "材料原文片段"}
```

- `quote` 必须是原文/文献条目的连续片段（允许空白归一化）
- 指定 `block_id` 时先查该块；不匹配会 warning 并回退全文检索
- 文献证据可用 `block_id` 为参考文献块，或 `quote` 为条目原文

## 8. validate 检查项

| 检查 | 级别 | 说明 |
|------|------|------|
| 契约字段缺失/为空 | error | 应写 null 并在 uncertainty 说明无法判断 |
| pending 与 status 不一致 | error | 有 pending 却写 success |
| 占位符 TODO/__FILL__ | error | 不允许 |
| 未解析引用 | error | key/编号/作者-年份在文献库中找不到 |
| citations 含库外条目 | error | 引用必须来自文献库 |
| quote 找不到 | error | 证据句在材料与文献库中均不存在 |
| quote 定位 block 不符 | warning | 可回查但定位需修正 |
| 论断无引用且无证据 | error | 非作者判断必须给依据 |
| 作者判断无显式措辞 | warning | 需在正文标明判断 |
| 贡献无锚点 | warning | 建议补方法/结果/图表 |
| 分组成员不存在 | error | 成员必须是 bibkey |
| 分组无比较维度/未写 | warning | 避免脚手架直接提交 |
| 组内成员未在 related_work 出现 | warning | 检查分组与正文一致性 |
| 引言缺背景/空白/方法/贡献信号 | warning | 结构完整性 |
| 相关工作缺比较性表述 | warning | 可能是逐篇罗列 |
| 数字未在材料中找到 | warning | 百分比/小数/3 位以上数字 |
| 引用元数据缺作者/年份/标题 | warning | 需核对或说明 |

## 9. 状态语义

- `success`：契约字段齐全，validate 无 error；仍可能有 warning（建议修复但不阻塞）
- `partial`：有字段未完成/仍为脚手架；必须写 `pending_fields` 与 `uncertainty`
- `undetermined`：材料不足，无法判断；写明缺什么
- `refused`：请求超出范围或违反规则；写明依据
- `failed`：脚本/输入失败；写明错误与已保存的部分结果
