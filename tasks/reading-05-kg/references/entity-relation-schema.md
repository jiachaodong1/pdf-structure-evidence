# 实体与关系 Schema 定义

本文档是知识图谱构建的字段规范，`scripts/graph_contract.py` 据此校验。Agent 抽取时必须遵循，不能自造类型；确需新增类型时在 `note` 中说明。

## 1. 节点（nodes）

| 字段 | 必需 | 说明 |
|-|-|-|
| `id` | 是 | 节点唯一标识，如 `n1`、`n2`；在全部论文范围内唯一 |
| `name` | 是 | 原文中的表述（优先全称），逐字来自原文，不翻译、不改写 |
| `type` | 是 | 实体类型，见下方枚举 |
| `source_id` | 是 | 来源论文标识（corpus.json 中的 source_id，如 `primary` / `secondary`） |
| `paragraph_id` | 是 | 材料自带的 JATS 段落 ID（PDF 材料为解析器 block id）；不是 PDF 页码 |
| `quote` | 是 | 支撑该实体存在的原文短引，**逐字复制**（validate 回查） |
| `section` | 否 | 所在章节（材料提供时） |
| `aliases` | 否 | 别名列表：`[{"surface": "原文写法", "source_id": ..., "paragraph_id": ..., "quote": ...}]`，记录缩写/全称/大小写变体 |
| `confidence` | 是 | `high` / `medium` / `low`（实体识别把握） |
| `note` | 否 | 备注（转述来源、不确定性、新增类型说明等） |

### 实体类型枚举

| type | 含义 | 示例 |
|-|-|-|
| `researcher` | 论文作者或文中提到的研究者 | "Smith et al." |
| `organization` | 机构/单位 | "Stanford University" |
| `material` | 材料、试剂、化合物、物理样品 | 具体细胞系、化合物、数据集实例 |
| `method` | 方法、算法、流程、模型架构 | 具体方法名 |
| `task` | 任务、问题 | 具体任务名（分类、分割…） |
| `metric` | 评价指标 | 具体指标名 |
| `dataset` | 数据集/基准 | 具体数据集名称（含版本） |
| `model` | 具体的模型实例（训练出的实例） | 具体模型名 |
| `finding` | 结论、发现（原文明确陈述） | 具体结论 |
| `condition` | 实验条件/适用条件 | 温度、剂量、语言、模态 |
| `concept` | 一般科研概念（非上述类型） | 术语 |

**实体边界规则**

1. 实体必须真实出现在段落中；模型凭常识补全的概念（如段落只提“方法”未提方法名）**禁止**创建。
2. 数值必须逐字来自原文；不推断补充材料、图像像素或底层数据中的数值。
3. 缩写定义对（"X (Y)"）应作为同一实体的 `name` + `aliases`，而不是两个节点。
4. 同名不同对象（不同论文、不同条件、不同实例）**必须分成两个节点**，并在 `alignment.not_merged` 记录。

## 2. 边（edges）

| 字段 | 必需 | 说明 |
|-|-|-|
| `id` | 是 | 边唯一标识，如 `e1` |
| `source` | 是 | 起点节点 id（主语） |
| `target` | 是 | 终点节点 id（宾语） |
| `relation` | 是 | 关系类型，见下方枚举 |
| `direction` | 是 | 方向声明，如 `n1->n2`（与 source/target 一致） |
| `condition` | 否 | 适用条件（数据集、设置、对象范围），没有条件时留 `""` |
| `source_id` / `paragraph_id` / `quote` | 是 | 同节点；quote 逐字复制 |
| `evidence_kind` | 是 | `direct`（作者自述）/ `reported`（转述他人结果）/ `citation_context`（引用上下文，非作者结论）/ `inference`（合理推断，须在 note 标注） |
| `confidence` | 是 | `high` / `medium` / `low` |
| `note` | 否 | 备注 |

### 关系类型枚举（方向语义）

| relation | 方向语义 | 示例 |
|-|-|-|
| `uses` | 主语使用宾语（方法→材料/数据集，流程→方法） | 方法 A -[uses]-> 数据集 B |
| `evaluates` | 主语评估宾语（论文/方法→任务/数据集/模型） | 论文 -[evaluates]-> 任务 X |
| `compares` | 主语与宾语比较（同类实体间，中性） | 方法 A -[compares]-> 方法 B |
| `outperforms` | 主语优于宾语（原文明确陈述，带条件） | 方法 A -[outperforms]-> 方法 B |
| `supports` | 主语支持宾语（证据→结论） | 实验 -[supports]-> 结论 |
| `contradicts` | 主语与宾语矛盾/冲突 | 结论 A -[contradicts]-> 结论 B |
| `part_of` | 主语是宾语的一部分（模块→方法、步骤→流程） | 模块 -[part_of]-> 方法 |
| `produces` | 主语产出宾语（过程→产物） | 方法 -[produces]-> 指标结果 |
| `reports` | 主语（论文/段落陈述）报告宾语（发现/数值） | 论文 -[reports]-> 发现 |
| `based_on` | 主语基于宾语（方法→理论基础/前作） | 方法 A -[based_on]-> 方法 B |

**边边界规则**

1. 只建立**有直接证据支持**的关系；共现（同一句提到两个实体）不是关系证据。
2. 综述转述（"X 被认为优于 Y"）、引用上下文不得写成 `direct`，用 `reported` / `citation_context`。
3. 推测关系必须标 `inference` 且在 `note` 说明推断依据，置信度不得为 `high`。
4. 不得跨论文合成条件/样本/数值结论：边的 `condition` 只能来自边的 `source_id` 那一篇。

## 3. 对齐记录（alignment）

跨论文“对得齐”的决策必须显式记录，不默认合并、不强迫合并。

### merged（合并）

```json
{"kept_id": "n1", "absorbed_ids": ["n9"], "basis": "唯一标识符一致",
 "source_id": "...", "paragraph_id": "...", "quote": "..."}
```

- `basis`：合并依据，只能是正向身份证据：① 唯一标识符（DOI/注册号/版本号）相同；
  ② 原文显式声明相同（"the same ... as"）；③ 唯一命名实体（专有数据集/方法名）+ 同出处。
- 相同通用术语（"deep learning"、"PBMC"）**不构成**合并依据。

### not_merged（不得合并）

```json
{"node_a": "n3", "node_b": "n9", "reason": "同名不同对象：不同论文、不同样本/条件/实例"}
```

- 候选合并（名称规范化后相同或缩写候选）但决定不合并的，必须记录原因。

### conflicts（冲突处置）

```json
{"edges": ["e1", "e9"], "description": "两篇论文对同一指标报告了不一致的数值",
 "resolution": "kept_both"}
```

- 源内冲突（同一篇内前后不一致）与跨论文冲突都要保留，不掩盖。
- 未报告的内容（材料缺失）在 `uncertainty` 中说明，不写入 conflicts。

## 4. 查询（queries）

至少 3 个**实际执行**的查询，每个查询：

```json
{"id": "q1", "query": "自然语言查询",
 "answer": "一句话答案（依据子图）",
 "subgraph": {"nodes": [...], "edges": [...]},
 "evidence": {"nodes": [...], "edges": [...]},
 "unresolved": ["无法确定的部分"]}
```

- 查询必须真实可执行：`graph_query.py --run-queries` 根据命中的 nodes/edges 生成子图与证据。
- 建议覆盖：① 某方法使用了哪些材料/数据集；② 某概念在哪些论文出现及关系差异；
  ③ 跨论文冲突/不一致；④ 某类关系（如 outperforms）全集。
- 查询无结果时如实记录 `unresolved`，不编造子图。

## 5. 增量更新（新论文加入时）

- 既有节点 `id` 与证据**保持不变**；新论文用新的 `source_id`。
- 新节点与既有节点的对齐走同一 `alignment` 流程（merge / not_merge）。
- 冲突关系以 `conflicts` 记录追加，不删除、不改写既有边。
- 导出文件（JSON-LD / Turtle / graph.md）整体重新生成，编号保持稳定。
