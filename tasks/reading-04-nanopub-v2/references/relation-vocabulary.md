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
| `indicates` | 表明/指示 | 结果 indicates 瓶颈（v2） |
| `presents` | 展示/呈现 | 本文 presents 框架（v2） |
| `formalizes` | 形式化 | 本文 formalizes 任务（v2） |
| `releases` | 发布 | 作者 releases 数据集（v2） |
| `constructs` | 构建 | 本文 constructs 基准（v2） |
| `designs` | 设计 | 作者 designs 方法（v2） |
| `develops` | 开发 | 作者 develops 系统（v2） |
| `studies` | 研究 | 本文 studies 能力边界（v2） |
| `filters` | 筛选 | 本文 filters 页面（v2） |
| `selects` | 选择 | 本文 selects 样本（v2） |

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
| `requires` / `remains` | 需要 / 仍然是（v2） |
| `extends` | 扩展到（v2） |
| `offers` / `provides` / `supports` | 提供 / 支持（v2） |
| `benchmarks` | 用……基准评测（v2，仅动词用法） |

## 被动态（v2 新增，asymmetric）

原文 `X is proposed/introduced/presented/released/evaluated/designed/
optimized/used/adopted/employed/constructed/developed/reported/shown/
reconstructed/obtained/generated/computed/calculated/defined/measured/
verified/compared/trained` 映射为 `is_<过去分词>`，例如：

| 谓词 | 含义 |
|------|------|
| `is_proposed` / `is_introduced` | 被提出 / 被引入 |
| `is_released` / `is_published` | 被发布 |
| `is_evaluated` / `is_measured` | 被评测 / 被度量 |
| `is_obtained` / `is_generated` | 由……得到 / 生成 |
| `is_trained` / `is_optimized` | 被训练 / 被优化 |
| `is_reconstructed` / `is_verified` | 被重建 / 被验证 |

被动态规则：`subject = X`（is 之前），`object = 过去分词之后的片段`，
方向仍为 asymmetric，C9 检查主体≠对象。

## 方向规则（C9 检查）

- asymmetric 谓词：subject ≠ object（归一化后比较）；相等时报方向错误。
- symmetric 谓词：允许主体与对象为同类实体，不做相等检查。

## 中文谓词（v2）

| 中文动词 | 谓词 |
|----------|------|
| 提出 / 引入 | `proposes` |
| 表明 / 显示 / 说明 | `shows` |
| 证明 / 验证 | `demonstrates` |
| 发现 | `finds` |
| 达到 / 取得 / 实现 | `achieves` |
| 优于 / 超过 / 超越 | `outperforms` |
| 提高 / 提升 / 增强 | `improves` |
| 降低 / 减少 / 下降 | `reduces` |
| 增加 / 上升 | `increases` |
| 采用 / 使用 | `uses` |
| 包括 / 包含 | `includes` |
| 需要 / 依赖 | `requires` |

中文没有空格分词：subject 取谓词前的汉字片段，object 取谓词后的片段，
在 `，同时/并且/从而/因此/优于` 等边界截断；C5 仍按归一化子串检查。

## 使用建议

1. 从原文动词出发，先查本词表；找不到语义等价项时用自由谓词并在
   `assertion.scope` 或 evidence 的 note 中说明。
2. 数值类断言优先 `achieves` / `reports` / `contains`。
3. 因果断言必须原文有因果表述（because/lead to/result in 等），
   不得把"相关"写成"导致"；只有原文有因果措辞时才用因果谓词。
