# 分节语气与句式规则（v3）

本文件把“论文各节该怎么读、怎么改”写成可执行规则。规则来自两类材料：

1. **公开 arXiv 论文的 Abstract / Intro / Methods / Results / Discussion**
   的逐节阅读（2026-11 读取；只读公开 HTML 全文，不下载或再分发论文）；
2. ARS `academic_writing_style.md` 与 `paper_structure_patterns.md` 的
   体裁/时态/限定词规则。

> 观察样本只有 5 篇，**不是期刊规范，也不是统计结论**。它用于校准启发式，
> 不用来断言“所有论文都必须这样写”。遇到学科惯例冲突时，以材料本身和
> case.json 约束为准。

## 1. 观察样本

| arXiv ID | 领域 | 结构特点 | 读取的节 |
|----------|------|----------|----------|
| 2301.11270 | cs.LG（RLHF 理论） | Intro / Main Results / Experiments / Conclusion；理论与证明为主 | Abstract、Intro、Main Results、Experiments、Conclusion |
| 2402.11289 | q-bio.GN（CloudPred） | IMRaD：Intro / Approach / Methods / Results / Discussion / Conclusion | 全部六节 |
| 2001.01006 | q-bio.GN（scRNA-seq 聚类综述） | Intro / 方法学各节 / 实验评估 / Discussions and conclusions | Intro、方法节、结果节、讨论节 |
| 2509.15429 | q-bio/stat（RMT 稀疏 PCA） | Intro / Results / Discussion / Methods（Results 在 Methods 前） | Intro、Results、Discussion、Methods |
| 2002.06391 | q-bio.QM（scEntropy 预印本） | 只有 METHODS 与数据/代码可用性，没有 Intro/Results/Discussion | Abstract、Methods |

两个直接结论：

- **章节顺序不固定**（Results 可以排在 Methods 前），因此 `section_map` 按
  标题识别，不按位置假设 IMRaD。
- **预印本可能缺节**（2002.06391）。缺节时归入 `unspecified` 或只统计已有节，
  不猜测“这里应该是 Introduction”。

### 逐节密度观察（每千词；粗略计数，不是规范）

| 论文 | 节 | 词数 | weak | moderate | strong | 数字 |
|------|----|------|------|----------|--------|------|
| 2402.11289 | Results | 503 | 0.0 | 0.0 | 6.0 | 95.4 |
| 2402.11289 | Discussion | 993 | 4.0 | 1.0 | 2.0 | 36.3 |
| 2001.01006 | Results 4.2 | 220 | 0.0 | 0.0 | 13.6 | 59.1 |
| 2001.01006 | Results 4.3 | 436 | 2.3 | 0.0 | 11.5 | 165.1 |
| 2001.01006 | Discussion | 365 | 11.0 | 0.0 | 2.7 | 8.2 |
| 2509.15429 | Results 2.4 | 737 | 0.0 | 1.4 | 2.7 | 27.1 |
| 2509.15429 | Discussion | 427 | 0.0 | 2.3 | 2.3 | 9.4 |
| 2509.15429 | Methods 2.1 | 1198 | 0.8 | 0.8 | 2.5 | 80.1 |
| 2301.11270 | Main Results | 960 | 0.0 | 1.0 | 4.2 | 80.2 |
| 2301.11270 | Experiments | 502 | 0.0 | 0.0 | 6.0 | 107.6 |
| 2301.11270 | Conclusion | 252 | 4.0 | 0.0 | 0.0 | 19.8 |

读法：Results 的弱限定词低、数字密度高；Discussion 的弱限定词更高、数字
密度更低；但样本小且有例外（2001.01006 的 Results 4.3 弱限定词 2.3、
2509.15429 的 Discussion 弱限定词 0）。因此 v3 只用这些数字做**提示与
异常检查**，不设“必须达到某密度”的硬规则。

## 2. 各节的功能、语气与句式

### Abstract（信息密度最高）

- 功能：背景一句 → 方法/数据一句 → **定量结果** → 有边界的结论。
- 观察：样本摘要 94–198 词；CloudPred 摘要直接给出 `AUC of 1`，RMT 摘要给出
  “seven technologies and four sparse PCA algorithms”的范围限定。
- 句式：`We show that ...`、`Here, we ...`、`Across ..., we show ...`；
  强动词常与范围/条件同句出现，而不是裸结论。
- 润色规则：
  - 不新增摘要没有的数值、比较对象或结论；
  - 不把 `may/might` 改成 `show/demonstrate`；
  - 不在摘要里补“首次”“领先”等材料外主张；
  - 缩写首次出现必须给全称（若摘要独立于正文，摘要内也要给）。

### Introduction（问题—空白—贡献）

- 功能：领域背景 → 已有工作与局限 → 本文问题/贡献。
- 观察：Intro 的限定词密度低，强动词多用于**归因他人工作**（“X et al. show
  that ...”），本文贡献常用 `we provide / we study / we propose`。
- 句式：`However, ...`、`In contrast, ...`、`To address this, we ...`。
- 润色规则：
  - 不把他人工作的 `suggest` 升级为 `prove`；
  - 不把“本文研究/提出”改成“本文证明”（除非原文就是证明）；
  - 文献主张的时态遵循原文/学科惯例，不因“看起来不一致”而全篇改成过去时；
  - 不新增文献、不删除反例或限制条件。

### Methods（可复现，过程口吻）

- 功能：数据、材料、算法、参数、评价指标；目标是他人可复现。
- 观察：Methods 用现在时描述算法/假设（“CloudPred assumes ...”“We assume
  that A and B are diagonal ...”），用过去时描述已执行的数据操作（“we used
  only the RNA-seq modality”“Cells were filtered ...”）；限定词少，数字/版本/
  参数密度高。
- 句式：`We used ...`、`X was performed with ...`、`The pipeline consists of ...`。
- 润色规则：
  - 数字、单位、软件版本、参数、试剂、数据集编号原样保留；
  - 不把 Methods 改成 Results 口吻（不加“显著提高”“优于”等评价）；
  - 不补材料未写的步骤/参数；缺失写 `confirm_items` 或 `uncertainty`；
  - 被动/主动按原文与学科惯例，不做全篇语态转换。

### Results（客观报告，数字密度最高）

- 功能：报告观测、比较、统计量；解释留给 Discussion。
- 观察（每千词）：
  - 弱限定词 0–2.3，强动词 0–13.6，数字密度 27–165；
  - 常见句式 `The results show that X exhibits the best ARI (=0.813) ...`、
    `X achieved ... while Y ...`、`..., respectively`；
  - 图表指向与统计量同句出现（`Fig. 3`、`Table 1`、`p = ...`）。
- 润色规则：
  - **不改数字、单位、统计量、图表编号、比较对象**；
  - 不新增因果解释（`because/due to/leads to`）——相关结果不能润色成因果；
  - 不新增限定词（`may/suggest`）也不删除原有保留；
  - 不改 `respectively` 的对应顺序；
  - 时态可在现在时/过去时之间按原文；不要为了“统一”把结果句全改成过去时。

### Discussion（解释与边界，限定词最集中）

- 功能：解释结果、与文献比较、局限性、启示。
- 观察（每千词）：
  - 弱限定词 0–11，中/强动词 0–2.7；CloudPred 的 Discussion 弱限定词 4.0，
    Review 的讨论节弱限定词 11.0；
  - 常见句式 `These findings suggest that ... may ...`、
    `The main limitation of our methodology is ...`、`However, ...`；
  - 强动词出现时通常带范围/条件（`we showed that ... is consistent with ...`）。
- 润色规则：
  - `may/might/could/suggest/indicate` 只能同层换词或做语法修正，**不得升级**；
  - `however/limitation/only/under ... assumptions` 等边界标记不得删除；
  - 不把“可能”改成“证明”，也不把“证明”降成“可能”（双向都是改坏）；
  - 不新增材料外的机制解释或临床/政策建议。

### Conclusion（收束，不扩范围）

- 功能：只总结本文证据支持的结论；常给出未来工作。
- 观察：RLHF 结论 252 词，弱限定词 4.0、强动词 0；CloudPred 结论 114 词，
  `may` 2 次、`we demonstrate` 1 次，但都绑定具体任务/数据。
- 润色规则：
  - 不把结论扩大到材料未覆盖的人群/数据/场景；
  - 不新增“首次”“最佳”“通用”等绝对化措辞；
  - `Future work should ...` 保留原情态，不改 `should` 为 `will`。

## 3. 分节语气速查

| 节 | 主要功能 | 限定词 | 数字密度 | 润色禁区 |
|----|----------|--------|----------|----------|
| Abstract | 背景→方法→定量结果→边界结论 | 中 | 高 | 新增数值/结论、升级强度 |
| Introduction | 问题—空白—贡献 | 低 | 低-中 | 升级他人工作、增删文献 |
| Methods | 可复现的过程 | 低 | 高 | 改参数/版本/步骤、加评价 |
| Results | 观测与比较 | 低 | 最高 | 改数字/图表/比较对象、加因果 |
| Discussion | 解释、边界、启示 | 最高 | 低-中 | 升降限定强度、删局限 |
| Conclusion | 收束本文证据 | 中 | 低 | 扩范围、绝对化 |

## 4. v3 的实现方式

- `section_map`：逐文件识别章节，记录段落范围、词数、限定词三层密度、数字/
  引用/图表密度、第一人称/被动密度、原文与改文的强度计数、`strength_preserved`。
- `confirm_items` 的分节候选：
  - `claim_strength`：Discussion/Conclusion 中的 `definitively/always/never/
    proves that/...`，只提示，不改写；
  - `quantify_claim`：无数字支撑的“显著/大幅”表述，提示补数值或保留原文。
- **不做**：按章节自动重写、自动补解释、自动删局限、自动转换语态/时态。
  章节信息用于“检查与提示”，不用于“替作者做语义决定”。

## 5. 边界

- 章节识别是标题启发式：无标题、标题语言混杂、标题被 PDF 拆行时可能归入
  `unspecified`/`front_matter`；以 `section_map` 为准人工复核。
- 观察样本小、学科偏 q-bio/ML；人文、社科、医学临床的时态/人称惯例可能不同，
  以材料与 case.json 为准。
- “同层换词”仍可能改变细微语气（may vs might）；v3 默认不做这类替换。
