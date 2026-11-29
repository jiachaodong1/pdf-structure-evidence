# 研究空白：由已引文献推出

## 六类空白

| 类型 | 判据 | 写作要点 |
|------|------|----------|
| 共同限制 shared_limitation | 一组工作都受同一约束 | 点名至少两篇工作，写清约束与后果 |
| 未覆盖场景 uncovered_setting | 方法只覆盖某任务/数据/语言/条件 | 写清覆盖范围与未覆盖范围 |
| 冲突结论 conflicting_evidence | 已引工作对同一现象结论不一致 | 写清在什么设置下冲突，不写“存在争议” |
| 评价盲点 evaluation_blind_spot | 现有基准不测目标能力 | 说明基准任务/指标范围与目标能力的差距 |
| 成本/可行性 practicality_gap | 方法有效但标注/计算/人工成本高 | 给成本来源与受影响场景 |
| 能力不足 capability_gap | 规模/方法不足以完成目标 | 给失败模式或上限证据，不泛泛说“不够强” |

## 推导链

```
已引工作 X 在条件 C 下做 A
  → X 的输出/假设在 D 下失效（引用或逐字证据）
  → 已引工作中没有工作处理 D
  → 本文用 E 处理 D
  → E 的适用范围与不适用范围
```

`gap_derivation` 每条至少给：

- `supporting_works`：真实 bibkey（至少一条，除非标 author_judgment）；
- `common_limitation`：能回到已引工作的共同限制；
- `how_addressed`：对应贡献 id；
- `evidence`：逐字 quote 与 block_id；
- `status`：`supported` 或 `author_judgment`。

## 伪缺口（禁止）

- “few studies have investigated…” 但不说是哪些研究、共同限制是什么；
- “no one has studied…” 但没有引用或检索依据；
- 把作者偏好包装成文献结论；
- 空白过宽（“现有方法都不能处理真实世界”）；
- 用“首个/首次”代替与最接近工作的具体差异；
- 空白与研究问题不是同一个问题。

## 与本文的对应

- 空白 → 本文表示/方法/数据/评价如何对应；
- 对应关系要具体到贡献 id，不写“本文解决了上述问题”；
- 同时写不适用范围，避免过度外推；
- 若空白只有部分被填补，明确写剩余部分。

## 检查

- 每条空白是否有 supporting works 或明确标为作者判断？
- supporting works 是否都在文献库中？
- quote 是否逐字可回查？
- `how_addressed` 是否对应真实贡献 id？
- 是否夸大适用范围？
