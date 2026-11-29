# 输出字段与证据格式

## 1. result.json 顶层

| 字段 | 必需 | 说明 |
|------|------|------|
| `case_id` | 是 | 与 `case.json` 一致；缺失或不一致会被 `validate` 报告 |
| 契约字段 | 是 | 字段名以 `output_contract` 为准，原样保留 |
| `parameters` | 建议 | 参数表行，见下 |
| `datasets` | 建议 | 数据集记录，见下 |
| `evidence` | 是 | 关键结论/数字的来源，见下 |
| `confirm_items` | 是 | 参数冲突、材料缺口、需作者确认的问题 |
| `change_records` | 是 | 补答/修改记录（`contract.py apply` 自动追加） |
| `status` | 是 | `success / partial / undetermined / refused / failed` |
| `uncertainty` | 是 | 无法判断、未报告、材料冲突、解析警告 |
| `sources` | 是 | 输入材料清单：name/path/kind/sha256/pages/chars |
| `_meta` | 否 | 契约路径、自动填充字段、fact 统计、生成时间 |

## 2. 契约字段别名（内部规范名）

| 规范名 | 常见契约别名 |
|--------|--------------|
| `methods_section` | methods / method / methodology / methods_and_experiments / 方法 |
| `experimental_setup` | experiment_setup / setup / experimental_settings / 实验设置 |
| `steps` | procedure / workflow / protocol / experimental_steps / 步骤 |
| `parameters` | params / hyperparameters / param_table / parameter_table / 参数表 |
| `datasets` | dataset / data_description / data_splits / 数据集 |
| `controls` | baselines / baseline / comparison / control_experiments / 对照 |
| `reproducibility` | reproduction / reproducibility_checklist / 复现清单 |
| `limitations` | limitation / scope / constraints / 限制条件 |
| `evidence` | source_mapping / sources_mapping / 证据 |
| `confirm_items` | pending_confirmation / human_review / open_questions / 待确认 |
| `change_records` | revision_log / change_log / 修改记录 |
| `environment` | runtime / hardware_software / 运行环境 |
| `facts_summary` | fact_ledger / facts / 事实清单 |

未知字段不做改名：原样输出并在 `pending_fields` 中要求补答。

## 3. 参数行 `parameters[]`

```json
{
  "id": "P001",
  "name": "batch_size",
  "value": "32",
  "value_num": "32",
  "unit": null,
  "target": "training",
  "context": "model:base",
  "contexts": ["model:base"],
  "status": "confirmed",
  "sources": [
    {"material": "config.json", "locator": "config:training.batch_size",
     "quote": "\"batch_size\": 32"}
  ],
  "fact_ids": ["F0024"]
}
```

| 字段 | 说明 |
|------|------|
| `name` | 规范参数名（batch_size / learning_rate / seed / max_steps …） |
| `value` | 展示值，保留材料写法（如 `4.5 million sentence pairs`） |
| `value_num` | 归一数值（供对账；字符串或 null） |
| `unit` | 单位（steps / epochs / h / GPUs / layers / tokens / % …） |
| `target` | 作用对象：training / model / data / runtime / evaluation |
| `context` / `contexts` | 上下文：`model:base`、`model:big`、`dataset:wmt14_en_de`、`stage:training` 等 |
| `status` | `confirmed` / `conflict` |
| `sources` | 至少一条来源；`quote` 必须能在材料中找到 |

## 4. 数据集 `datasets[]`

```json
{
  "id": "D01",
  "name": "WMT 2014 English-German",
  "version": "WMT 2014",
  "scale": "4.5 million sentence pairs",
  "preprocessing": "byte-pair encoding (BPE)",
  "splits": {"train": "...", "validation": "newstest2013", "test": "newstest2014"},
  "usage": "training and evaluation",
  "sources": [{"material": "...", "locator": "...", "quote": "..."}],
  "missing": ["version", "splits"]
}
```

`missing` 列出材料未提供的字段；同时写入 `confirm_items`，不要用推断补齐。

## 5. 证据 `evidence[]`

```json
{
  "field": "methods_section",
  "material": "paper.pdf",
  "locator": "p7/p7-b6|5.1 Training Data and Batching",
  "quote": "We trained on the standard WMT 2014 English-German dataset ...",
  "page": 7,
  "block_id": "p7-b6"
}
```

- `field`：该证据支撑的字段或参数行
- `material`：材料文件名（与 `work/materials/*.material.json` 的 `source.name` 一致）
- `locator`：PDF `p7/p7-b6`；配置 `config:training.batch_size`；日志 `line 12`；文本 `lines 15-15`
- `quote`：从材料原文逐字复制；可跨行，`validate` 按空白归一化后回查
- PDF 额外给 `page` + `block_id`；`validate` 会检查 block_id 是否存在、page 是否一致

## 6. confirm_items[]

```json
{
  "id": "C001",
  "type": "parameter_conflict",
  "parameter": "learning_rate",
  "question": "参数 learning_rate 在不同材料中取值不一致（0.0001；0.0007）。请确认实际使用值。",
  "values": ["0.0001", "0.0007"],
  "source": {"material": "config.json", "locator": "config:training.learning_rate",
             "quote": "\"learning_rate\": 0.0001"}
}
```

类型：`parameter_conflict` / `gap` / `missing_material` / `remote_material` / `source_scope` / `comparison_condition`。
`validate` 要求每个检测到的冲突在正文/确认项/不确定性中被显式提到。

## 7. status 语义

| 值 | 含义 |
|----|------|
| `success` | 契约字段全部填写，证据可回查；缺口已在 confirm_items/uncertainty 说明 |
| `partial` | 主结果可用，但部分字段/材料缺失；必须写 `uncertainty` 或 `confirm_items` |
| `undetermined` | 无法从材料判断；说明原因 |
| `refused` | 拒绝作答；说明依据 |
| `failed` | 运行失败；说明错误 |

`status=success` 时 `pending_fields` 必须为空；非 success 时必须有 `uncertainty` 或
`confirm_items`。

## 8. `_meta`（可选）

```json
{
  "tool": "contract.py",
  "version": "1.0.0",
  "contract_path": "/output_contract",
  "contract_found": true,
  "contract_fields": [{"name": "methods", "canonical": "methods_section", "description": "..."}],
  "filled_fields": ["parameters", "datasets"],
  "fact_stats": {"facts": 76, "parameters": 25, "conflicts": 1, "gaps": 4},
  "generated_at": "2026-01-01T00:00:00"
}
```

`_meta` 不参与契约校验，可保留供复核。
