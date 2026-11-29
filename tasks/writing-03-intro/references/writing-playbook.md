# 引言与相关工作写作手册

本手册给执行 Agent 使用，配合 `writing_pack.json` 与 `answers.template.json`。目标不是“写满字数”，而是让四个部分彼此承接、每条关键论断可回查。

## 1. 先建论证链，再写句子

在动笔前用一句话回答四个问题，写进 `case_brief.md` 或草稿：

1. **领域脉络**：这个方向过去解决什么？当前主流表示/方法是什么？
2. **具体问题**：在什么输入、任务或约束下失效？造成什么可观测后果？
3. **为什么现在**：哪些能力/数据/工具变了，使问题可解但仍缺什么？
4. **本文主张**：一句可复述的核心主张 + 三条可核对贡献。

如果第 2 条只能写成“效果还不够好”，说明还没找到具体问题；回到 `source_facts` 的 `problem/gap` 或实验结果中找失败模式。

## 2. 引言结构（4–6 段）

### 段 1：领域事实与主流做法

- 写“谁在用什么表示/方法，达到什么程度”，不写“近年来广受关注”。
- 至少 1–2 条代表工作引用；引用放在具体做法/结论后，不堆段末。
- 示例句式：
  - “Most systems convert pages into Markdown or linearized text, which is lightweight and LLM-friendly [@key1; @key2].”
  - “Recent parsers improve page-level text recovery, but their output remains a linearized surrogate [@key3].”

### 段 2：具体失败模式

- 用可观测后果描述限制：结构坍缩、数据丢失、不可验证、跨页/跨栏错误、成本。
- 按“输入 → 机制 → 后果”写，不泛泛说“仍有挑战”。
- 示例句式：
  - “When a table spans two columns, flat serialization loses cell topology, so downstream editing cannot recover the original structure [@key4].”
  - “Because charts are stored as raster crops, their data and rendering logic are unavailable for execution or verification [@key5].”

### 段 3：为什么现在 / 现有尝试的不足

- 交代新能力（模型、数据、工具）与仍未解决的部分。
- 相关工作若在引言出现，只写与空白直接相关的 1–2 句，细节留给 Related Work。
- 示例句式：
  - “Recent multimodal models make page-level perception feasible, but perceiving pixels is not the same as producing a representation that can be compiled and checked [@key6].”

### 段 4：本文思路

- 一句核心主张；说明“改变了什么表示/假设/评价”，不写“效果更好”。
- 明确边界：只覆盖什么数据/语言/任务。
- 示例句式：
  - “We therefore represent a page as compilable programs: contextual LaTeX for structure and executable Python for chart logic, verified by re-injection.”

### 段 5：贡献清单（3–4 条）

每条贡献包含“动作 + 对象 + 证据锚点”，避免形容词堆叠：

- “We formalize X, a representation that … (Section 3; Figure 2).”
- “We release Y, a benchmark of N pages with … (Table 1).”
- “We show empirically that … on Y (Section 5; Table 4).”

贡献条目要与 `contribution_map` 一一对应；`scope_caveat` 写不适用范围。

## 3. 相关工作结构（2–5 条路线）

### 3.1 分组维度

优先用以下维度之一分组，不要混用：

- **问题设定**：开放域 vs 受控域、单页 vs 跨页、单元素 vs 整页
- **方法路线**：规则/流水线、端到端模型、代码生成、检索增强、多智能体
- **数据与评价**：标注方式、评价指标、是否可回注/可执行
- **表示形式**：纯文本、Markdown、结构化标记、可执行代码

每条路线是一个“比较单元”，不是一组论文列表。

### 3.2 每组写法（四句话）

1. **问题设定**：这类方法解决什么、假设什么。
2. **代表工作**：2–4 条，写机制差异，不逐篇复述摘要；引用落在具体做法后。
3. **结论与适用条件**：在什么数据/指标/约束下有效；哪些条件下失效。
4. **与本文关系**：继承什么、改变什么、不比较什么。

示例：

> **Flat serialization pipelines.** These systems parse full pages into Markdown or linearized text [@a; @b]. They scale to heterogeneous layouts and reduce engineering cost, but merged tables, aligned equations, and chart internals lose their symbolic structure. Their outputs can be read but not recompiled, so fidelity cannot be verified against the source. Our work keeps the full-page scope but changes the output representation to compilable LaTeX and Python.

### 3.3 比较矩阵

用 `comparison_matrix` 或手写表格，在同一维度上比较：

| 路线 | 代表工作 | 输出表示 | 覆盖范围 | 可验证性 | 主要局限 |
|------|----------|----------|----------|----------|----------|
| 扁平解析 | … | Markdown/文本 | 整页 | 不可回注 | 结构/图表丢失 |
| 元素级代码生成 | … | LaTeX/Python | 孤立元素 | 可编译 | 无页面上下文 |
| 本文 | … | LaTeX+Python | 整页多元素 | 回注编译 | 语料/语言边界 |

表格不必进正文，可作为 `writing_report.md` 的核对材料。

### 3.4 收束段

- 用 2–3 句总结“现有工作留下的具体缺口”，自然过渡到本文。
- 不写“综上所述，相关研究很多，但我们的方法更好”。

## 4. 研究空白推导

空白必须能写成三段论：

```
P1: 已引工作 A/B/C 在维度 D 上有共同限制 L（引 A/B/C）
P2: 该限制导致场景 S 无法解决（解释机制）
P3: 本文通过 M 填补 S，且只在范围 R 内主张（对应贡献 C1）
```

- `supporting_works` 至少 1–3 条真实 key；没有引用的空白标为作者判断。
- 共同限制要具体：不是“性能不足”，而是“输出不可编译，因此无法回注验证”。
- 如果已引工作结论冲突，写清冲突条件（数据/指标/设定不同），不要强行调和。

## 5. 贡献表述

- 用动词开头：formalize / introduce / release / show / demonstrate / characterize。
- 每条贡献最多一个“最”：不要同时声称首个、最优、最全面。
- 给出范围：数据规模、语言、任务、评价指标；不写“适用于所有文档”。
- 贡献与图表/结果对齐：至少一个锚点（section/table/figure/result id）。
- 贡献不是方法复述：写“解决了什么可检验的问题”，不是“我们用了 Transformer”。

## 6. 引用覆盖

- **关键工作**：每个路线 2–4 条代表工作；不要只引自己/同组工作。
- **近期进展**：近 2–3 年至少 1–2 条（若材料中有）。
- **引用密度**：每个具体事实/他人结论至少 1 条；同一句可多引，但不要整段堆在末尾。
- **元数据**：作者、年份、来源至少齐全；缺失写 `uncertainty`，不补造。
- **不引无关工作**：为了凑数量引用与论断无关的文献会被视为噪声。

## 7. 中英文写作要点

### 英文

- 用 “we” 主动语态；避免 “It is well known that”“In recent years, more and more”。
- 限制用 “however/while/in contrast/remains limited”；避免绝对化 “always/never”。
- 引用标记推荐 `[@key]`；compose 统一为 `[n]`（IEEE/GB-T）或 `(Author, Year)`（APA）。

### 中文

- 背景用“具体事实 + 机制”，避免“近年来，随着……的快速发展”。
- 相关工作用“路线名 + 代表工作 + 共同局限 + 与本文关系”。
- 引用标记同样用 `[@key]`；中文标点不影响解析。
- 术语首次出现给英文全称与缩写，后续统一。

## 8. 反模式清单

| 反模式 | 问题 | 修正 |
|--------|------|------|
| “近年来受到广泛关注” | 没有具体脉络 | 换成具体任务/失败模式/技术约束 |
| 逐篇 “X 提出…Y 提出…” | 无分组无比较 | 按路线分组，同维度比较 |
| 空白句无引用 | 空白不成立 | 补 supporting works 或标作者判断 |
| 贡献全是形容词 | 无法核对 | 每条给方法/结果/图表锚点 |
| 引用堆段末 | 论断与引用不对应 | 引用贴到具体句子 |
| 引用库外文献 | 不可回查 | 只用 bibliography 中的 key |
| 数字无来源 | 可能编造 | 只写材料中的数字并给 quote |
| 贡献夸大范围 | 审稿风险 | 写 scope_caveat |
| 相关工作只写“密切相关” | 没有取舍 | 写清相同点/不同点/适用条件 |

## 9. 与脚本的配合

- `writing_pack.json` 的 `source_facts` 是“候选事实”，不是最终句子；要改写、合并、删减。
- `related_work_groups` 是脚手架：组名/成员可沿用，`what_they_do/limitations/relation` 必须自己写。
- `claim_candidates` 可直接作为 `claim_ledger` 起点，但要把 `used_in` 与 `status` 补全。
- `comparison_matrix` 的 `reported_claim` 是论文原文转述，可用于核对，不要整句照抄。
- `validate` 的 warning 是写作检查清单，不是“必须清零”；error 必须清零。
