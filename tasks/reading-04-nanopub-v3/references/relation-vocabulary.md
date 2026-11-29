# 关系类型受控词表（谓词）

断言三元组的 `predicate` 优先从本词表选择；词表外的自由谓词允许使用，
但 `finalize` 会给出 C3 警告并记录（下游合并/检索可能失效）。
归一化规则：小写、空格与连字符转下划线（如 `leads to` → `leads_to`）。

## 报告/主张类（direction = asymmetric）

| 谓词 | 含义 | 示例（示例，非正式案例） |
|------|------|--------------------------|
| `reports` | 报告（某结果/数值） | 模型 X reports 精度 0.92 |
| `claims` | 主张 | 作者 claims 该方法有效 |
| `proposes` | 提出 | 论文 proposes 新范式 |
| `introduces` | 引入 | 本文 introduces CADP-Bench |
| `demonstrates` | 证明/演示 | 实验 demonstrates 有效性 |
| `shows` | 表明 | 结果 shows 明显下降 |
| `finds` | 发现 | 研究 finds 相关性 |
| `observes` | 观察到 | 我们 observes 反直觉效应 |
| `states` | 陈述 | 原文 states 该限制 |
| `suggests` | 提示 | 曲线 suggests 瓶颈 |

## 比较类（asymmetric）

| 谓词 | 含义 |
|------|------|
| `outperforms` | 优于 |
| `underperforms` | 劣于 |
| `achieves` | 达到（分数/指标） |
| `exceeds` | 超过 |
| `compared_to` | 与……比较 |
| `is_better_than` | 好于 |

## 因果/影响类（asymmetric）

| 谓词 | 含义 |
|------|------|
| `causes` | 导致 |
| `increases` / `decreases` | 增加 / 减少 |
| `improves` / `reduces` | 改善 / 降低 |
| `leads_to` / `results_in` | 导致 / 结果是 |
| `affects` | 影响 |
| `enables` | 使能 |
| `contributes_to` | 贡献于 |
| `reconstructs` | 重建（表示） |
| `reveals` | 揭示 |

## 关联类（symmetric：主体与对象可互换）

| 谓词 | 含义 |
|------|------|
| `correlates_with` | 相关 |
| `associated_with` | 关联 |

## 结构/属性类（asymmetric）

| 谓词 | 含义 |
|------|------|
| `is_a` | 是（类别/定位） |
| `has_property` | 具有性质 |
| `contains` / `includes` | 包含 |
| `consists_of` | 由……组成 |
| `uses` | 使用 |
| `evaluated_on` | 在……上评测 |
| `measured_by` | 以……度量 |
| `located_in` | 位于 |
| `part_of` | 是……的一部分 |
| `published_as` | 以……发表（版本/载体） |
| `released_in` | 发布于 |

## 方向规则（C9 检查）

- asymmetric 谓词：subject ≠ object（归一化后比较）；相等时报方向错误。
- symmetric 谓词：允许主体与对象为同类实体，不做相等检查。

## 使用建议

1. 从原文动词出发，先查本词表；找不到语义等价项时用自由谓词并在
   `assertion.scope` 或 evidence 的 note 中说明。
2. 数值类断言优先 `achieves` / `reports` / `contains`。
3. 因果断言必须原文有因果表述（because/lead to/result in 等），
   不得把"相关"写成"导致"；只有原文有因果措辞时才用因果谓词。
