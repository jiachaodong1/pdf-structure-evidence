# preservation_audit 字段说明（v3）

`preservation_audit` 是给第三方复核的**守恒审计表**：逐类列出原文/改文的
受保护 token、出现次数、变化是否有修改记录，以及限定词三层强度计数。
它不是语义等价证明，也不能替代人工判断。

## 1. 生成方式

`baseline.py` 在生成 `revised_text`、`changes`、`terminology_table`、
`section_map` 后调用 `preservation.py` 自动生成；`run_case.py` 把它写入
`result.json`。即使 `output_contract` 没有列这个字段，也会作为附加字段交付。

## 2. 字段结构

```json
{
  "method": "checks.extract_protected + section_style.strength_counts",
  "status": "pass",
  "protected_total": 30,
  "classes": {
    "number": {
      "label": "数字与量值",
      "original_count": 12,
      "revised_count": 12,
      "tokens": 7,
      "missing_from_revised": [],
      "added_in_revised": [],
      "status": "pass"
    }
  },
  "strength": {
    "weak": {"original": 3, "revised": 3, "status": "preserved"},
    "moderate": {"original": 3, "revised": 3, "status": "preserved"},
    "strong": {"original": 6, "revised": 6, "status": "preserved"},
    "status": "preserved",
    "note": "限定词只允许同层级内改写法；跨层级升降级一律视为改坏"
  },
  "terminology": {
    "entries": 2,
    "checked_core_forms": 2,
    "missing_core_forms": [],
    "status": "pass",
    "note": "只核对术语核心形式是否出现；全称/缩写选择由 terminology_table 记录"
  },
  "entries": [
    {
      "class": "number",
      "token": "23.5%",
      "original_count": 1,
      "revised_count": 1,
      "status": "preserved",
      "change_ids": []
    },
    {
      "class": "fig_ref",
      "token": "Fig. 2",
      "original_count": 2,
      "revised_count": 2,
      "status": "preserved",
      "change_ids": []
    }
  ],
  "unrecorded_changes": [],
  "sections": [],
  "notes": ["..."]
}
```

## 3. status 语义

| status | 含义 | 处置 |
|--------|------|------|
| `pass` | 所有受保护 token 计数一致，或变化已有记录；强度三层不变 | 可交付；仍需人工抽查 |
| `fail` | 存在 `changed_unrecorded`、`changed_prohibited` 或强度跨层 | `validate` 报硬错误，降级 partial；撤销改动或补记录/恢复原文 |
| `not_run` | 没有材料，或 baseline 失败 | 结果应为 `failed`/`partial`，不伪造 pass |

单条 entry 的 status：

- `preserved`：原文/改文出现次数相同；
- `changed_recorded`：次数不同，但有 changes 覆盖该 token 的变化（限定/因果/
  否定/条件/量词允许，仍需人工判断）；
- `changed_prohibited`：数字/引用/图表指向被改，**即使有 changes 记录也不接受**
  → 审计 fail；
- `changed_unrecorded`：次数不同且无记录 → 审计 fail。

## 4. 怎么读审计表

1. 先看 `status` 与 `strength.status`；
2. 若有 `prohibited_changes`（数字/引用/图表），直接恢复原文——这类改动
   不允许用“有记录”辩护；
3. 若有 `unrecorded_changes`，逐条看 `class/token`，决定恢复原文还是补记录；
4. 看 `changed_recorded` 的条目：有记录不等于合理（例如把 `may` 改成
   `might` 可能同层，但语用不同）；
5. 看 `classes.*.missing_from_revised` 与 `added_in_revised`，确认没有
   静默增删；
6. 看 `terminology.missing_core_forms`，确认术语标准形式仍在改文中；
7. `entries` 是逐 token 明细，`classes` 是汇总。

## 5. 与 section_map 的关系

- `section_map` 记录**分节**的限定强度计数与 `strength_preserved`；
- `preservation_audit.strength` 记录**全文**三层计数；
- 两者都基于 `section_style.strength_counts`，但用途不同：前者看“哪一节语气
  变了”，后者看“全文有没有跨层”。

## 6. 与 checks.py 的关系

- `checks.py audit` 会按当前 `revised_text` **现场重算**审计；如果字段写着
  `pass` 但重算失败，报“与当前文本不一致（可能改文后未更新审计）”；
- `checks.py strength` 独立做全文与逐条记录的强度检查；
- `contract.py validate` 把 audit/strength 的非 pass 视为硬错误。

## 7. 边界

- 审计是 token 级，不判断语义等价；
- `changed_recorded` 只说明“有记录”，不说明“改得对”；
- 正则漏检（化学式、上标、补充材料编号）见 `protected-tokens.md`；
- 空材料时 `status=not_run`，不得自报 pass；
- 示例中的数字仅用于说明结构，不是任何正式案例的结果。
