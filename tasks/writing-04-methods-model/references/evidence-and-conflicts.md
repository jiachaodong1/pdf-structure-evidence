# 证据、数字、冲突与缺口规则

## 1. 证据编号（E 编号）

`run_case.py` 从 facts 的每个 `source` 生成稳定编号：

- `E001`、`E002`……顺序固定，同一材料 + 定位 + quote 只保留一条；
- 每条含 `material`、`locator`、`quote`，PDF 另含 `page`、`block_id`；
- `supports` 记录该证据可支撑的规范字段（methods_section / experimental_setup /
  steps / controls / reproducibility / limitations / datasets）；
- `evidence_pack.md` 只列编号与按字段的可用 ID，完整 quote 在
  `evidence_pack.json` 的 `evidence_index`；apply 会自动展开。

模型在 answers.json 中写：

```json
{"field": "methods_section", "evidence_id": "E012"}
```

`contract.py apply` 会从 `work/evidence_pack.json` 展开为完整证据。E 编号不存在时：

- apply 返回 `ok: false`、`evidence_ids_unresolved: ["E999"]`，exit 1；
- validate 报 `evidence_ids_unresolved` / `evidence_malformed`。

也可以直接写完整证据：

```json
{"field": "steps", "material": "config.json",
 "locator": "config:training.batch_size", "quote": "\"batch_size\": 32"}
```

quote 必须逐字来自材料；validate 会按空白归一化后做子串回查。

## 2. 定位格式

| 材料 | locator 示例 | 说明 |
|------|--------------|------|
| PDF | `p7/p7-b6\|5.1 Training Data and Batching` | 页码 + block_id；可选章节 |
| 配置 | `config:training.batch_size` | 键路径 |
| 日志 | `line 6` | 行号 |
| 代码 | `line 12` | 行号 |
| 文本/Markdown | `lines 15-15` | 行范围 |
| 表格 | `p3/p3-t1` | 表格 id |

PDF 证据额外带 `page` 与 `block_id`；validate 会检查 block_id 是否存在、page 是否一致。

## 3. 数字规则

1. 正文数字必须能在以下任一来源找到：
   - facts 的 `value` / `value_num`；
   - 模型选定 evidence 的 quote；
   - 材料原文。
2. `methods_checks.params_report` 会区分两档：
   - **材料中完全不存在** → `unknown_numbers`，validate 报
     `prose_numbers_fabricated`（硬错误）；
   - 材料中有、但不在 facts/选定 evidence 中 → `weak_provenance`（warning）。
3. 年份（1900–2100 的四位数字）、章节号、图/表/公式编号、引用编号会被跳过。
4. 科学计数法按数值归一：`10−9`、`1e-9`、`0.000000001` 视为同一值；但正文建议保留
   材料写法。
5. 不要四舍五入后当作原文值；如换算，正文注明“由 X 换算”并保留原始来源。

## 4. 冲突规则

冲突由 facts 判定：同一参数在配置/日志/代码与其它来源取值不一致，且不属于不同
数据集/模型规模/实验设置。冲突在 result 中保留：

```json
{
  "name": "<parameter>",
  "values": [
    {"value": "<value-A>", "contexts": ["<context-1>"],
     "sources": [{"material": "config.json", "locator": "config:<key>",
                  "quote": "<key>: <value-A>"}]},
    {"value": "<value-B>", "contexts": ["<context-2>"],
     "sources": [{"material": "run.log", "locator": "line N",
                  "quote": "legacy override ... <value-B> ..."}]}
  ]
}
```

**正文覆盖标准**：所有不同取值都必须出现在语义正文中（数值按归一比较）。只写
“有冲突/待确认”但没有写出第二个取值，validate 报 `conflicts_silent`。建议写法：

```text
The learning rate is reported as A in <source 1>; <source 2> also records B as a
legacy override. Both values are reported and the value used for the reported run
is pending author confirmation.
```

`confirm_items` 中保留自动生成的确认问题；不要删除。

## 5. 缺口规则

facts 的 `gaps` 覆盖常见缺口：seed、repeats、software_version、hardware、dataset
（version/splits/preprocessing/usage）、control、baseline_version、
evaluation_metric、command、code_version、data_access、steps。

写法：

- 正文写 `not reported` / `未报告` / `not applicable`；
- `confirm_items` 保留问题（自动生成）；
- 限制条件说明该缺口导致的失效场景。

只写“未报告”但不追问、或只追问但正文留空，都不算完成。

## 6. 常见失败与修复

| 现象 | 检查器 | 修复 |
|------|--------|------|
| 正文出现材料外数字 | `prose_numbers_fabricated` | 删除或改为材料中的值；不确定则列入 confirm_items |
| 参数行无来源 | `parameter_sources_unverified` | 检查 facts；不要删来源 |
| 冲突只写一个值 | `conflicts_silent` | 写出双方取值 |
| quote 找不到 | `evidence_unverified` | 改用 E 编号；或从材料逐字复制 |
| E 编号不存在 | `evidence_ids_unresolved` | 用 pack 中存在的 ID |
| 语义字段无证据 | `semantic_evidence_missing` | 选对应字段的 E 编号 |
| 空字段 | `missing_fields` | 补写；材料没有写 not reported |
| TODO/待补 | `placeholders` | 改成真实内容 |
