# result.json 字段说明（v2）

字段名以 case.json 的 `output_contract` 为准；本文件说明标准字段与 v2 的填充方式。
契约别名（如 `revised_manuscript`、`edit_records`、`glossary`、`source_map`）会映射到
标准字段，但输出时**保留契约原字段名**。

## 标准字段

| 字段 | 类型 | 说明 | v2 填充方式 |
|------|------|------|-------------|
| case_id | str | 案例标识，与 case.json 一致 | 自动 |
| revised_text | str | 润色后的完整文本；多文档时每份以 `## <文件名>` 标题分隔 | baseline 自动 |
| revised_sections | dict | 按文件名分节的润色文本（契约要求时） | baseline 自动 |
| changes | list | 逐条修改记录（见下） | baseline 自动 |
| terminology_table | list | 术语表（见下） | baseline 自动 |
| evidence | list | 修改的证据定位（见下） | baseline 自动 |
| sources | list | 输入文件 path/sha256/kind/chars | 自动 |
| input_stats | dict | 文档数/段落数/句数/词数/语言 | 自动 |
| confirm_items | list | 需要人工/Agent 语义判断的候选 | baseline 自动（可为空） |
| style_notes | list | baseline 范围与修改统计 | baseline 自动 |
| change_summary | str | 修改摘要（契约要求时） | baseline 自动 |
| quality_checks | dict | 守恒/术语自检摘要（契约要求时） | baseline 自动 |
| status | str | success / partial / undetermined / refused / failed | 按契约字段填充情况自动 |
| pending_fields | list | 尚未填写的契约字段 | 自动 |
| uncertainty | list | 材料缺失、无修改文件、baseline 边界、异常 | 自动 + baseline |
| tool_log | list | 工具操作时间线（内部审计） | 自动 |

## changes 记录

```json
{
  "id": "c1",
  "position": {"file": "sample_en.md", "paragraph": 2, "sentence": 3,
               "page": 1, "block_id": "p1-b2"},
  "original": "原文片段（从 doc.json 逐字复制）",
  "revised": "改后片段",
  "type": "agreement",
  "reason": "可核对的具体理由",
  "severity": "error | style | suggestion",
  "rule": "baseline 规则 id（Agent 精修可省略）"
}
```

- 多文档时 position 必带 `file`（材料文件名）；PDF 来源附 `page`、`block_id`。
- `validate` 回查：position 存在、original 能在对应段落/句子原文中找到（写法级子串）。
- baseline 每条记录对应一处实际编辑；Agent 精修时同样要求“有改动必有记录”。

## terminology_table 条目

```json
{"term": "scRNA-seq",
 "standard_form": "single-cell RNA sequencing (scRNA-seq)",
 "variants": ["single cell RNA sequencing", "scRNA seq"],
 "first_occurrence": {"file": "sample_en.md", "paragraph": 2, "sentence": 1,
                      "quote": "single cell RNA sequencing"},
 "occurrences": 2,
 "source": "case_constraint | detected_definition",
 "note": "未在正文出现时的说明（可选）"}
```

- `source=case_constraint`：来自 case.json 的术语约束
- `source=detected_definition`：来自正文“全称 (缩写)”显式定义
- `first_occurrence` 为 null 表示该英文形式未在可润色正文出现；不应编造

## evidence 条目

```json
{"field": "changes", "change_id": "c1",
 "file": "sample_en.md", "paragraph": 2, "sentence": 1,
 "quote": "原文片段（可从 doc.json 回查）"}
```

- `quote` 必须能在对应段落/块原文中找到；v2 的 `validate` 把编造 quote 视为 error
- PDF 材料可用 `page` + `block_id` 定位

## status 语义

- `success`：契约字段全部可填且非空，`pending_fields=[]`；表示“结果可交付”，
  不表示 baseline 达到人工润色水平（边界见 style_notes / uncertainty）
- `partial`：存在无法识别的契约字段，或 validate 发现硬错误，或材料缺失
- `failed`：没有可摄取材料
- `undetermined` / `refused`：需要人工判断或明确拒绝

## 契约别名与内部视图

- 内部校验使用 `contract.canonical_result`：把 `revised_manuscript`、`edit_records`
  等契约字段映射成 `revised_text`、`changes` 后交给 checks.py / validate。
- `apply` 补丁会同步标准字段与契约字段（例如补丁写 `revised_text`，契约字段
  `revised_manuscript` 也会更新），避免平台读到旧值。
