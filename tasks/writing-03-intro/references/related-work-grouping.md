# 相关工作分组与比较方法

## 1. 为什么按路线分组

按时间罗列只能说明“别人做过什么”，不能说明“本文与他们的区别”。分组比较要回答：

- 这些工作共享什么假设/表示/评价方式？
- 在哪个维度上取舍不同？
- 这些取舍留下了什么未覆盖场景？

分组不是目的；分组后在同一维度上的比较才是。

## 2. 分组维度选择

优先选择与本文贡献直接相关的维度：

| 维度 | 适用场景 | 例子 |
|------|----------|------|
| 问题设定 | 任务定义不同（开放域/受控域、单页/跨页） | 单元素识别 vs 整页理解 |
| 方法路线 | 技术机制不同（规则、端到端、代码生成、检索） | Markdown 流水线 vs 可执行代码 |
| 数据与评价 | 标注/指标/协议不同 | 静态指标 vs 回注编译 |
| 表示形式 | 输出类型不同 | 文本、Markdown、LaTeX、Python |
| 监督信号 | 训练数据/弱监督/无监督 | 人工标注 vs 自动抽取 |

不要同时用“时间 + 方法 + 数据”三种维度分组；选一个主维度，其他作为组内比较项。

## 3. 从材料中找分组

`pack_builder.py` 按以下优先级给脚手架：

1. **论文 Related Work 小节**：如果输入 PDF/文本已有 Related Work，直接沿用其子节划分（保留原作者对领域的理解），并把每节引用的文献归入该组。
2. **题名路线词表**：对没有 Related Work 的材料，按题名/来源关键词聚类，生成 2–6 组。
3. **剩余条目**：未匹配的条目放入 “Other related work”，由 Agent 决定合并或删除。

路线词表（节选，完整见 `scripts/pack_builder.py` 的 `ROUTE_LEXICON`）：

| 路线 | 触发词（中英） |
|------|----------------|
| survey | survey, review, overview, taxonomy, 综述 |
| benchmark | benchmark, dataset, corpus, evaluation suite, 基准, 数据集, 评测 |
| parsing | parsing, extraction, OCR, layout, document understanding, 解析, 抽取, 版面 |
| multimodal | multimodal, VLM, MLLM, LLM, 多模态, 大模型 |
| retrieval | retrieval, RAG, search, 检索 |
| generation | generation, synthesis, diffusion, 生成, 合成 |
| graph | graph, knowledge graph, KG, 图谱, 知识图谱 |
| evaluation | metric, evaluation, judge, 评价, 指标 |
| application | clinical, biomedical, medical, robot, 医疗, 临床, 推荐 |

词表只是起点：如果材料显示更合理的路线（如“按输入模态分”“按监督方式分”），以材料为准。

## 4. 组内比较矩阵

对每组至少填以下字段（`related_work_groups`）：

| 字段 | 写什么 | 反例 |
|------|--------|------|
| `dimension` | 本组使用的比较维度 | “相关研究” |
| `what_they_do` | 2–4 条代表工作的机制差异 | 逐篇摘要拼接 |
| `limitations` | 共同限制/适用条件/冲突结论 | “效果还不够好” |
| `relation_to_this_work` | 继承/改变/不比较什么 | “我们的方法更好” |

推荐在 `writing_report.md` 中保留一张矩阵：

| 组 | 代表工作 | 问题设定 | 表示 | 评价 | 局限 | 与本文关系 |
|----|----------|----------|------|------|------|------------|
| G1 | key1, key2 | … | … | … | … | … |

## 5. 组数与顺序

- 2–5 组最易读；超过 6 组通常说明维度不统一。
- 顺序按“与本文问题设定的接近程度”或“本文要对比的维度”，不按时间。
- 最后一组可以是“与本文最接近的工作”，用 1–2 段详细比较差异。
- 综述类工作单独成组或放开头作为领域地图，不与方法工作混排。

## 6. 转述准确性

- 只写材料中可核对的内容：题名、摘要、论文 Related Work 的转述句、结果数字。
- 如果只有题名，不要推断具体机制；用“targets/studies/evaluates”这类题名可支持的动词。
- `member_details.reported_claims` 保存了论文原文的转述句与 page/block；可据此改写，不要整句照抄。
- 对同一工作的结论有冲突时，写清条件（数据/指标/设定），不要选一个当定论。

## 7. 常见失败模式

| 失败 | 表现 | 修正 |
|------|------|------|
| 按时间罗列 | “In 2020, X… In 2021, Y…” | 按路线重组，时间只作为组内顺序 |
| 组内无比较 | 每组只是论文列表 | 补同一维度的取舍与局限 |
| 组间重叠 | 同一工作出现在多组 | 选主归属，其他组引用时说明“另见” |
| 组名过泛 | “Related methods” | 用具体路线名（如“可执行代码生成”） |
| 只引支持本文的工作 | 缺少反例/竞争路线 | 补代表性与近期工作 |
| 把综述当方法 | 综述组与方法组混排 | 综述单独成组，说明其地图作用 |

## 8. 与 `validate` 的对应

- `group_member_unknown`（error）：成员 key 不在文献库
- `group_no_dimension`（warning）：未写比较维度
- `group_not_written`（warning）：仍是脚手架
- `group_not_cited_in_related_work`（warning）：该组成员未在正文出现
- `related_work_no_comparison`（warning）：缺少 however/in contrast/limited 等比较性表述

warning 不阻塞提交，但连续出现通常意味着“分组只是形式”，需要重写。
