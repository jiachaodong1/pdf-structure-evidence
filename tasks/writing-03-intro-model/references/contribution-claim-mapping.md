# 贡献、方法与证据对齐

## 贡献条目

写 3–4 条；每条包含：

1. **做了什么**：方法、资源、协议、评价框架；
2. **证据锚点**：章节、表、图、定理编号或 `block_id`；
3. **范围边界**：数据、语言、任务、指标、适用条件。

示例结构（不是正文）：

```
C1: <方法/资源> | anchor=<section/table/figure/block_id> | scope=<边界>
```

## 禁止

- 无对照写“首个/最优/全面/通用”；
- 贡献超出正文实际方法、图表或结果；
- 把未来工作写成已完成贡献；
- 贡献条目没有证据锚点；
- 用“显著提升”但不给指标、对照或范围。

## contribution_map

每条贡献对应：

- `contribution_id`：与 `contributions` 的 id 一致；
- `method_or_result_anchor`：方法/结果锚点；
- `anchor_quote`：材料逐字句，validate 会回查；
- `figure_or_table`：可选的图/表 id；
- `scope_caveat`：证据未覆盖的范围。

`status`：`verified` 表示锚点可回查；`candidate` 表示仍需作者确认。
validate 对 `candidate` 给 warning，不阻塞。

## claim_ledger

记录引言/相关工作/空白/贡献中的关键论断：

```json
{"id": "CL1", "claim": "<论断>", "kind": "background|problem|gap|method|result|contribution|comparison",
 "citation_keys": ["<bibkey>"], "evidence": [{"block_id": "<id>", "quote": "<逐字>"}],
 "status": "supported|author_judgment", "used_in": "introduction"}
```

规则：

- 每条论断需 `citation_keys` 或逐字 `evidence`；
- 作者判断写 `status=author_judgment`，正文用判断措辞；
- 数字必须在材料中逐字出现；
- 引用 key 必须在文献库中；
- `used_in` 指出论断出现在哪个字段，便于复核。

## 对齐检查

- 每条贡献是否有方法/结果/图表锚点？
- `contribution_map` 的 id 是否与 `contributions` 一致？
- 每条关键论断是否有引用或证据？
- 作者判断是否显式标注？
- 数字是否都能在材料中找到？
- 范围边界是否准确，是否外推到材料未覆盖的数据/任务？
