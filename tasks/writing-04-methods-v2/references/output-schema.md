# 输出字段与证据格式（v2）

## 1. result.json 顶层

| 字段 | 必需 | 说明 |
|------|------|------|
| `case_id` | 是 | 与 `case.json` 一致；缺失或不一致会被 `validate` 报告 |
| 契约字段 | 是 | 字段名以 `output_contract` 为准，原样保留 |
| `methods_section` | 是 | 可编辑的 Methods & Experimental Setup 正文（baseline 自动生成） |
| `experimental_setup` | 是 | 训练/验证/测试/硬件/软件/环境/种子/重复 |
| `steps` | 是 | 有序步骤，每条含 input/operation/output/condition/sources |
| `parameters` | 是 | 参数表行，见下 |
| `datasets` | 是 | 数据集记录，见下；缺失字段写 `not reported` |
| `controls` | 是 | 基线对象、版本、同预算、指标、统计方式 |
| `reproducibility` | 是 | 七项复现清单 |
| `limitations` | 是 | 具体失效场景与适用范围 |
| `evidence` | 是 | 关键结论/数字的来源，见下 |
| `confirm_items` | 是 | 参数冲突、材料缺口、需作者确认的问题 |
| `change_records` | 是 | 修改记录（baseline 自动追加 `deterministic_baseline`） |
| `status` | 是 | `success / partial / undetermined / refused / failed` |
| `uncertainty` | 是 | 无法判断、未报告、材料冲突、解析警告 |
| `sources` | 是 | 输入材料清单：name/path/kind/sha256/pages/chars |
| `_meta` | 否 | 契约路径、自动填充字段、baseline 统计、fact 统计、生成时间 |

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

baseline 能自动填充上表中的全部写作/结构字段。只有**无法映射到规范名的未知契约字段**
才留 `pending_fields`；字段名不做改写。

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
  "usage": "training; model selection on newstest2013",
  "sources": [{"material": "...", "locator": "...", "quote": "..."}],
  "missing": [],
  "status": "reported"
}
```

v2 的 baseline 把缺失字段统一写成 `not reported`/`未报告`（`status=partially_reported`
或 `not_reported`），而不是留空；`missing` 保留原始缺失字段清单。缺失项同时写入
`confirm_items`，不用推断补齐。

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

- `field`：该证据支撑的字段或参数行（baseline 会为 methods_section、steps、
  experimental_setup、controls、reproducibility、parameters、datasets 分别生成）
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

类型：`parameter_conflict` / `gap` / `missing_material` / `remote_material`。
`validate` 要求每个检测到的冲突在正文/确认项/不确定性中被显式提到。

## 7. status 语义

| 值 | 含义 |
|----|------|
| `success` | 契约字段全部填写，证据可回查；缺口已在 confirm_items/uncertainty 说明 |
| `partial` | 主结果可用，但部分字段/材料缺失；必须写 `uncertainty` 或 `confirm_items` |
| `undetermined` | 无法从材料判断；说明原因 |
| `refused` | 拒绝作答；说明依据 |
| `failed` | 运行失败；说明错误 |

v2 baseline 在材料可读、契约字段可映射时直接给 `success`；未报告项不会被当成
pending，而是显式写入字段与 confirm_items。只有未知契约字段才会让状态回到 `partial`。

## 8. `_meta`

```json
{
  "tool": "contract.py",
  "version": "2.0.0",
  "contract_path": "/output_contract",
  "contract_found": true,
  "contract_fields": [{"name": "methods", "canonical": "methods_section", "description": "..."}],
  "filled_fields": ["methods_section", "steps", "parameters"],
  "auto_filled_fields": ["methods_section", "experimental_setup", "steps", "controls", "reproducibility", "limitations"],
  "baseline": {
    "generator": "baseline.py",
    "version": "2.0.0",
    "language": "en",
    "counts": {"methods_chars": 4183, "steps": 5, "controls": 1,
               "limitations": 6, "evidence": 186, "parameters": 25,
               "datasets": 1, "conflicts": 1, "gaps": 4}
  },
  "fact_stats": {"facts": 85, "parameters": 25, "conflicts": 1, "gaps": 4},
  "generated_at": "2026-01-01T00:00:00"
}
```

`_meta` 不参与契约校验，可保留供复核。
