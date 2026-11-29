# 模型写作细则（Methods & Experimental Setup）

本文件写给 Harness 模型：如何把 `evidence_pack.md` 的事实写成可执行的 Methods 章节。
它不提供任何案例答案；所有数值都必须从证据包或材料原文取。

## 1. 写作前先做三件事

1. 读 `evidence_pack.md` 的字段要求、可用事实、证据 ID、冲突与缺口；
2. 确认目标语言（`case.language` / 题面）；中文任务写中文，术语保留英文原词；
3. 建一个“数字清单”：把要写进正文的每个数字与证据 ID 对应起来。没有对应证据的
   数字不写。

## 2. 章节顺序（默认）

```text
1. Data and preprocessing / 数据与预处理
2. Model or method / 模型或方法
3. Training setup / 训练设置
4. Evaluation protocol / 评测协议
5. Baselines and controls / 基线与对照
6. Reproducibility status / 复现状态
7. Limitations / 限制条件
```

每一节建议写成 1–3 段；先写材料报告了什么，再写材料没有报告什么。不要把所有内容
压成一段，也不要把 steps 的细节重复成长段落。

## 3. 各节要写什么

### 3.1 数据与预处理

- 名称、版本、规模（保留材料单位：句子对/样本/患者/细胞等）；
- 预处理：分词/BPE/word-piece、清洗、过滤、归一化、截断；
- 划分：train / validation / test 的具体名称或比例；各子集用途；
- 数据获取与许可（材料有则写，没有则 not reported）；
- 缺版本、缺划分、缺预处理时明确写 not reported，并说明对复现的影响。

常见错误：只写数据集名；把验证集当测试集；把不同数据集的规模混在一起；
把“大规模”当规模。

### 3.2 模型/方法

- 结构：层数、隐藏维度、注意力头数、词表、dropout、初始化；
- 预训练权重/版本（材料有则写）；
- 多模型规模（base/big、small/large）必须分别标注条件，不能把两套参数写成一套；
- 材料只给模型名时，不要补造结构参数；写 not reported 并列入 confirm_items。

### 3.3 训练设置

- 数据、batch（样本数或 token 数）、优化器、学习率、betas/eps、weight decay、
  warmup、步数/epoch、停止条件、混合精度；
- 硬件（GPU/TPU 型号与数量）、训练时长/步时（材料有则写）；
- 随机种子；重复次数（材料没有则 not reported）；
- 学习率调度、checkpoint 选择、early stopping（材料有则写）。

条件一致性：同一参数在不同数据集/模型规模/阶段有不同取值时，必须带上下文
（如“for the base model”“on <dataset name>”），不要合并成一个值。

### 3.4 评测协议

- 验证集与测试集分开；模型选择准则（在哪个验证集上选什么）；
- 解码参数（beam size、length penalty、最大输出长度等，材料有则写）；
- checkpoint 平均策略；
- 评价指标及聚合方式；
- 方法章不写指标数值（BLEU/准确率等）；只写协议与选择依据。

### 3.5 基线与对照

每条对照至少写：

- baseline：基线对象/模型名；
- version：版本、release 或年份；
- same_budget：是否同数据、同算力、同步数；
- metric：指标与聚合；
- statistics：重复次数、均值/方差/置信区间/显著性检验。

没有基线时写一条 not reported 记录，并说明“不能支撑比较性结论”。不要写“显著优于”
而没有统计检验；不要把不同规模实验当成同预算对照。

### 3.6 复现状态

七项：代码版本、环境（Python/框架/CUDA/依赖）、运行命令、数据获取/许可、随机种子、
重复次数、硬件。材料没有的写 not reported；命令必须逐字来自材料。

### 3.7 限制条件

每条限制写成“条件 + 具体对象 + 后果”：

```text
当 <未报告项/冲突/数据范围> 时，<具体指标/硬件/语言/数据集> 不能 <外推/复现/比较>；
因此结论只适用于 <范围>，若要 <新场景> 需要 <重跑/补数据/补版本>。
```

优先由真实缺口生成：无 seed、无重复、无软件版本、无代码版本、无基线版本、
数据划分不完整、参数冲突、单一数据集/语言/领域。禁止套话。

## 4. 句子级规则

1. **数字逐字来自事实**：优先复制 facts 的 `value` 原文（保留材料中的单位、
   千分位与科学计数法写法），不要四舍五入或换算后当作原文值。如必须换算，
   写明“由 X 换算”，并保留原始来源。
2. **不补造**：不写材料没有的版本、引用、数据集、基线、伦理审批、代码 URL。
3. **未报告要显式**：`not reported` / `未报告` / `not applicable` 三选一，不要留空。
4. **冲突写双方**：例如“配置与主日志为 A，日志另记录 legacy 覆盖为 B；实际使用值
   待作者确认”。只写“存在冲突”不够，validate 会要求两个取值都出现。
5. **方法章不写结果**：不写 BLEU/准确率/F1 等结果值；如果材料把某个值定义为选择
   依据（如“在验证集上选择 beam size”），只写选择依据，不写最终分数。
6. **条件不串台**：训练、验证、测试分开；base/big、不同数据集、不同任务分开。
7. **术语保留英文原词**：BPE、BLEU、Adam、beam search、checkpoint 等不必强行翻译。
8. **段落可读**：每段一个主题；不要用项目符号代替完整句子（steps 字段除外）。

## 5. 证据选择策略

- 数字/参数：选参数行对应的 E 编号（同一取值可能有多个来源，选 1–2 条）；
- 数据集名称/规模/划分/预处理：选 datasets 来源；
- 硬件/软件/种子/重复：选 environment / runtime 参数来源；
- 命令：选 command 来源；
- 对照：选 control 来源；
- 冲突：选冲突双方各一条来源；
- 限制：可选 gap/冲突来源；limitations 的 `evidence_min` 为 0，但建议至少引用
  冲突或数据来源。

每个语义字段至少满足 `evidence_min`：methods_section ≥3、experimental_setup ≥2、
steps ≥2、controls ≥1、reproducibility ≥2。validate 会检查。

用 `{"field": "...", "evidence_id": "E012"}` 引用；apply 会展开成完整
material/locator/quote。不要手抄长 quote，除非你确认逐字一致。

## 6. 质量自查（写完前逐条过）

- [ ] 六个字段都写满；没有空串/空列表/空对象
- [ ] 每个数字都能在 facts/evidence/材料中找到
- [ ] 训练/验证/测试没有混写
- [ ] 每个冲突都写出双方取值
- [ ] 每个缺口都写 not reported 并在 confirm_items 中出现
- [ ] steps ≥4，每步含 input/operation/output/condition
- [ ] controls 至少一条（没有基线也写记录）
- [ ] reproducibility 七项齐全
- [ ] limitations ≥2，每条有条件、对象、后果
- [ ] 没有结果值、没有材料外引用、没有 TODO
