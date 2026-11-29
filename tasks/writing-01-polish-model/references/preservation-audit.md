# 守恒审计 preservation_audit（model-first）

`preservation_audit` 是交付给第三方复核的“审计表”，不是语义等价证明。
它由 `contract.py apply` / `finalize` 在合并模型答案后**现场重算**：
模型在 answers.json 里写 `preservation_audit` 会被忽略。

## 1. 何时生成

| 阶段 | 状态 | 内容 |
|---|---|---|
| run_case | `not_run` | 只输出原文受保护 token 清单（`protected_inventory`）与说明 |
| apply（有模型答案） | `pass` / `fail` | 按当前 revised_text/changes 重算 10 类 token + 三层强度 |
| 无材料 | `not_run` | 不得自报 pass |
| 模型答案缺失 revised_text | `fail` 或 `not_run` | 由重算结果决定；validate 会报错 |

## 2. 字段结构

```json
{
  "method": "checks.extract_protected + section_style.strength_counts",
  "status": "pass",
  "protected_total": 30,
  "classes": {
    "number": {"label": "数字与量值", "original_count": 4, "revised_count": 4,
               "tokens": 4, "missing_from_revised": [], "added_in_revised": [],
               "status": "pass"},
    "unit": {"...": "..."},
    "citation": {}, "fig_ref": {}, "formula": {}, "hedge": {}, "causal": {},
    "negation": {}, "conditional": {}, "quantifier": {}
  },
  "strength": {
    "weak": {"original": 3, "revised": 3, "status": "preserved"},
    "moderate": {"original": 3, "revised": 3, "status": "preserved"},
    "strong": {"original": 5, "revised": 5, "status": "preserved"},
    "status": "preserved",
    "note": "限定词只允许同层级内改写法；跨层升降级一律视为改坏"
  },
  "terminology": {
    "entries": 6, "checked_core_forms": 4, "missing_core_forms": [],
    "status": "pass",
    "note": "只核对术语核心形式是否出现；全称/缩写选择由 terminology_table 记录"
  },
  "entries": [
    {"class": "number", "token": "23.5%", "original_count": 1,
     "revised_count": 1, "status": "preserved", "change_ids": []}
  ],
  "unrecorded_changes": [],
  "prohibited_changes": [],
  "sections": [],
  "notes": ["逐 token 比对原文与改文；status=preserved 表示出现次数一致。"]
}
```

## 3. status 的读法

- `preserved`：该 token 在原文/改文出现次数一致。
- `changed_recorded`：变化已由 changes 覆盖；**仍需人工判断是否合理**。
- `changed_unrecorded`：受保护 token 消失/新增但无记录 → 视为改坏。
- `changed_prohibited`：数字/单位/引用/图表指向被改 → **即使有记录也不接受**。
- `pass`：无 unrecorded、无 prohibited、强度三层的 `status` 均为
  `preserved`。
- `fail`：上述任一不满足。
- `not_run`：没有材料或尚未收到模型修订文本；不得写成 pass。

## 4. 三层强度

- `weak/moderate/strong` 各自记录 `original` 与 `revised` 出现次数。
- 任何一层计数变化 → `strength.status=violation` → 审计 fail。
- 逐条 changes 也会被检查：某条记录自身跨层（`may → prove`）即使有记录
  也报错。
- 词形变化（suggest→suggests、show→shown）仍属同一层，不报错。

## 5. 术语核心形式

- 只核对 `terminology_table` 中 `first_occurrence` 非空的条目。
- 标准形式中的核心缩写/术语（如 `scRNA-seq`）必须在改文中出现。
- 不把“全称未出现”直接判错：期刊可能只用缩写；全称/缩写选择由
  terminology_table 记录。
- `first_occurrence=null` 的术语（材料中未出现英文形式）不参与核对，
  避免把中文译名误判为标准形式缺失。

## 6. 审计与 validate 的关系

- `checks.audit`：既信存储的 `preservation_audit`，也按当前文本重算；
  两者不一致 → 报“与当前文本不一致”。
- `validate`：`preservation_audit` 不是 pass → 硬错误；`status=success`
  会被降为 `partial`。
- 删除 `preservation_audit` 字段不能绕过：`audit_report` 会按当前文本
  现场重算。

## 7. 第三方怎么读

1. 先看 `status` 与 `classes.*.status`，定位哪一类失败；
2. 看 `entries` 中 `changed_recorded` 的 `change_ids`，逐条核对 reason；
3. 看 `prohibited_changes`，确认数字/单位/引用/图表是否被改；
4. 看 `strength` 三层计数，确认限定强度未变；
5. 最后看 `terminology` 的核心形式与 `sections` 的分节强度。

审计通过不等于润色质量高；它只证明“事实载体与限定强度未被改坏”。
“改得对、说得像”仍需逐条 changes 与人工判断。
