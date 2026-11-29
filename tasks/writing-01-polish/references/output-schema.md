# result.json 字段说明

字段名以 case.json 的 `output_contract` 为准；本文件说明标准字段（别名映射见 contract.py ALIASES）。

## 标准字段

| 字段 | 类型 | 说明 | 填充方式 |
|------|------|------|----------|
| case_id | str | 案例标识，与 case.json 一致 | 自动 |
| revised_text | str | 润色后的完整文本；多文档时每份以 `## <文件名>` 标题分隔 | Agent（pending） |
| changes | list | 逐条修改记录（见下） | Agent（pending） |
| terminology_table | list | 术语表（见下）；case.json 提供术语约束时模板预填 | Agent（pending） |
| evidence | list | 关键修改的证据定位（见下） | Agent（pending） |
| sources | list | 输入文件 path/sha256/kind/chars | 自动 |
| input_stats | dict | 文档数/段落数/句数/词数/语言 | 自动 |
| confirm_items | list | 需要人工确认的条目 | Agent 可选（空列表不算 pending） |
| style_notes | list | 风格与语域说明 | Agent 可选（空列表不算 pending） |
| status | str | success / partial / undetermined / refused / failed | 自动计算 |
| pending_fields | list | 尚未填写的契约字段 | 自动计算 |
| uncertainty | list | 材料缺失、文体不明、保留项说明 | 自动 + Agent 补充 |
| change_log | list | 工具操作时间线 | 自动 |

## changes 记录

```json
{
  "id": "c1",
  "position": {"file": "sample_en.md", "paragraph": 2, "sentence": 1},
  "original": "原文片段（从 doc.json 逐字复制）",
  "revised": "改后片段",
  "type": "agreement",
  "reason": "可核对的具体理由",
  "severity": "error | style | suggestion"
}
```

- 多文档时 position 带 `file`（材料文件名），否则按「段落存在且 original 匹配」自动定位。
- PDF 来源可附加 `"page"`、`"block_id"` 到 position。
- 整段修改时 position 只写 `{"file": ..., "paragraph": n}`，original 为该段原文。
- `validate` 会回查：position 存在、original 能在对应段落/句子原文中找到（归一化后子串匹配）。

## terminology_table 条目

```json
{"term": "scRNA-seq",
 "standard_form": "single-cell RNA sequencing (scRNA-seq)",
 "variants": ["single cell RNA-seq", "scRNA seq"],
 "first_occurrence": {"paragraph": 1}}
```

## evidence 条目

```json
{"field": "changes", "change_id": "c1",
 "paragraph": 2, "sentence": 1, "quote": "原文片段（可从 doc.json 回查）"}
```

- `field` 指明证据服务哪个字段；quote 应能在对应位置原文中找到。
- PDF 材料可用 `page` + `block_id` 代替 paragraph/sentence。
