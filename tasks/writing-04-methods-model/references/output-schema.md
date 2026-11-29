# 输出字段与证据格式（v4）

## 1. result.json 顶层

| 字段 | 必需 | 说明 |
|------|------|------|
| `case_id` | 是 | 与 case.json 一致 |
| 契约字段 | 是 | 字段名以 `output_contract` 为准，原样保留 |
| `methods_section` | 是 | 模型写作的正文；run_case 后为 null，apply 后填入 |
| `experimental_setup` | 是 | training/validation/test/hardware/software/environment/seed/repeats |
| `steps` | 是 | 有序步骤，每条含 step/input/operation/output/condition/evidence_ids |
| `parameters` | 是 | 参数表行，自动填充；每行至少一条 sources |
| `datasets` | 是 | 数据集记录，自动填充；缺失字段写 not reported |
| `controls` | 是 | 基线对象、版本、同预算、指标、统计方式；模型写作 |
| `reproducibility` | 是 | 七项复现清单；模型写作 |
| `limitations` | 是 | 具体失效场景与适用范围；模型写作 |
| `evidence` | 是 | material + locator + quote，或 apply 展开后的完整证据 |
| `confirm_items` | 是 | 参数冲突、材料缺口、需作者确认的问题；自动生成 |
| `change_records` | 是 | 修改记录；apply 追加 `agent_filled` |
| `status` | 是 | success / partial / undetermined / refused / failed |
| `uncertainty` | 是 | 无法判断、未报告、材料冲突、解析警告 |
| `sources` | 是 | 输入材料清单：name/path/kind/sha256/pages/chars |
| `pending_fields` | 是 | apply 前为六个语义字段；apply 后应为空 |
| `_meta` | 否 | 契约路径、字段、语言、证据包路径、fact 统计、生成时间 |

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

未知契约字段保留原名，模板给通用写作要求；不能留空。

## 3. answers.json（模型写作）

```json
{
  "methods_section": "Markdown 正文",
  "experimental_setup": {"training": "...", "validation": "...", "test": "...",
    "hardware": "...", "software": "...", "environment": "...",
    "seed": "...", "repeats": "..."},
  "steps": [{"step": "...", "input": "...", "operation": "...", "output": "...",
             "condition": "...", "evidence_ids": ["E001"]}],
  "controls": [{"baseline": "...", "version": "...", "same_budget": "...",
                "metric": "...", "statistics": "...", "status": "...",
                "evidence_ids": ["E002"]}],
  "reproducibility": {"code_version": "...", "environment": "...",
    "command": "...", "data_access": "...", "seed": "...",
    "repeats": "...", "hardware": "..."},
  "limitations": ["条件 + 对象 + 后果"],
  "evidence": [{"field": "methods_section", "evidence_id": "E001"}],
  "status": "success"
}
```

类型：

- `methods_section`：string；`experimental_setup`：object 或 string；
- `steps` / `controls` / `limitations`：list；
- `reproducibility`：object；
- `evidence`：list，元素为 `{field, evidence_id}` 或完整证据；
- `status`：五个枚举值之一。

## 4. 参数行 `parameters[]`

```json
{
  "id": "P001",
  "name": "batch_size",
  "value": "N",
  "value_num": "N",
  "unit": null,
  "target": "training",
  "context": "model:base",
  "contexts": ["model:base"],
  "status": "confirmed",
  "sources": [{"material": "config.json",
               "locator": "config:training.batch_size",
               "quote": "\"batch_size\": N"}],
  "fact_ids": ["F0024"]
}
```

`status` 为 `confirmed` / `conflict`；冲突行必须能在正文中找到双方取值。

## 5. 数据集 `datasets[]`

```json
{
  "id": "D01",
  "name": "Example dataset",
  "version": "v1.0",
  "scale": "N examples",
  "preprocessing": "tokenizer / normalization as reported",
  "splits": {"train": "train split", "validation": "validation split",
             "test": "test split"},
  "usage": "training; model selection on the validation split",
  "sources": [{"material": "...", "locator": "...", "quote": "..."}],
  "missing": [],
  "status": "reported"
}
```

缺失字段由 run_case 写 `not reported`，`missing` 保留原始缺失清单；缺失项同时进入
`confirm_items`。

## 6. 证据 `evidence[]`

```json
{
  "field": "methods_section",
  "material": "paper.pdf",
  "locator": "p7/p7-b6|<section title>",
  "quote": "We trained on the <dataset name> dataset ...",
  "page": 7,
  "block_id": "p7-b6"
}
```

- `field` 可用契约名或规范名；validate 会做别名归一；
- 每个已填语义字段至少有 `evidence_min` 条（methods ≥3、setup ≥2、steps ≥2、
  controls ≥1、repro ≥2、limitations ≥0）；
- quote 必须能在材料原文找到；PDF 额外检查 block_id/page。

## 7. confirm_items[]

```json
{
  "id": "C001",
  "type": "parameter_conflict",
  "parameter": "<parameter>",
  "question": "参数 <parameter> 在材料间取值不一致（A；B）。请确认实际使用值。",
  "values": ["A", "B"],
  "source": {"material": "config.json", "locator": "config:<key>",
             "quote": "<key>: A"}
}
```

类型：`parameter_conflict` / `gap` / `missing_material` / `remote_material`。
自动生成，不要求模型重写；模型可以追加，但不要删除。

## 8. status 语义

| 值 | 含义 |
|----|------|
| `success` | 契约字段全部填写，证据可回查；缺口已在 confirm_items/uncertainty 说明 |
| `partial` | 主结果可用，但部分字段/材料缺失；必须写 uncertainty 或 confirm_items |
| `undetermined` | 无法从材料判断；说明原因 |
| `refused` | 拒绝作答；说明依据 |
| `failed` | 运行失败；说明错误 |

## 9. `_meta`

```json
{
  "tool": "contract.py",
  "version": "4.0.0",
  "contract_path": "/output_contract",
  "contract_found": true,
  "contract_fields": [{"name": "methods", "canonical": "methods_section"}],
  "filled_fields": ["parameters", "datasets"],
  "auto_filled_fields": ["parameters", "datasets"],
  "semantic_fields_pending": ["methods_section", "steps"],
  "language": "en",
  "evidence_pack": "/app/work/evidence_pack.json",
  "unresolved_evidence": [],
  "fact_stats": {"facts": 88, "parameters": 25},
  "generated_at": "2026-01-01T00:00:00"
}
```

`_meta` 不参与契约校验，可保留供复核。
