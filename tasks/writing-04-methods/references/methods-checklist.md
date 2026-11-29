# 方法与实验章节检查清单

## 1. 六要素

### 1.1 步骤（Steps）

每条步骤写四件事：

| 字段 | 要写什么 | 示例 |
|------|----------|------|
| 输入 | 数据/配置/上一步输出 | WMT 2014 En-De raw data |
| 操作 | 具体动作与工具 | BPE 编码，按近似句长分批 |
| 输出 | 产物/文件/状态 | batches with ~25k source tokens |
| 判断条件 | 何时走哪条分支 | base 模型 100k 步；big 模型 300k 步 |

避免：

- “我们先预处理数据，然后训练模型”这类多步压一句
- 步骤顺序与材料中的命令/章节不一致
- 把结果（BLEU/准确率）写进步骤

### 1.2 实验设置（Setup）

分开写：

- 训练：数据、batch、优化器、步数/epoch、硬件、混合精度
- 验证：验证集名称/版本、模型选择准则、checkpoint 策略
- 测试：测试集、解码参数、评价指标
- 环境：Python/PyTorch/CUDA 版本、容器/conda、OS
- 随机性：seed、确定性设置、重复次数

材料未报告时写 `not reported`，列入 `confirm_items`。

### 1.3 参数（Parameters）

参数表列：名称、取值、单位、作用对象、来源。

```text
| Parameter | Value | Unit | Target | Context | Source | Status |
| batch_size | 32 | - | training | model:base | config.json / config:training.batch_size | confirmed |
| learning_rate | 0.0001 | - | training | model:base | config.json / config:training.learning_rate | conflict |
| learning_rate | 0.0007 | - | training | stage:legacy_override | train_log.txt / line 6 | conflict |
```

规则：

- 正文数值必须与表一致；表行必须有来源
- 冲突行保留双方，不静默选一个
- 单位不要重复（值已含 `sentence pairs` 时不再单列 `pairs`）
- 不要把论文中不同实验的变体误写成同一参数的冲突（见 SKILL.md 冲突规则）

### 1.4 数据集（Datasets）

| 字段 | 说明 |
|------|------|
| name | 数据集全名 |
| version | 版本/年份（WMT 2014、ImageNet-1K、v2.0） |
| scale | 规模（样本数/句对数/token 数），保留材料写法 |
| preprocessing | 分词/BPE/word-piece、清洗、去重、截断 |
| splits | train/validation/test 的具体名称、比例或文件 |
| usage | 各子集用途（训练、模型选择、最终测试） |

常见失分：只写数据集名；版本含混；把 newstest2013 当测试集；划分比例无来源。

### 1.5 对照（Controls）

至少写：

- 基线对象与版本（论文/模型名/release/年份）
- 是否同预算（参数规模、训练步数、硬件、数据）
- 评价指标与聚合方式
- 统计方式（重复次数、均值/方差、显著性检验）

没有同预算证据时，把结论限定为“在该设置下的点估计”，不要写“显著优于”。

### 1.6 复现与限制

复现清单七项：

1. 代码版本（git commit / release）
2. 环境（Python/PyTorch/CUDA/依赖）
3. 运行命令（数据准备 + 训练 + 评测）
4. 数据获取方式与许可
5. 随机种子
6. 重复次数与统计
7. 硬件（型号/数量）

限制条件模板：

```text
在 <条件：硬件/数据/序列长度/语言> 下，<具体设置> 不再成立/无法外推；
因此 <结论> 只适用于 <范围>，若要 <新场景> 需要 <重跑/补充数据>。
```

反例：“存在一定局限性”“泛化能力有限”“未来工作将进一步研究”。

## 2. 写作顺序模板

```text
1. Data and preprocessing
   - dataset name/version/scale
   - tokenization, filtering, batching
   - splits and usage

2. Model / method
   - architecture components and dimensions
   - objective / loss / regularization

3. Optimization and training
   - optimizer, learning rate schedule, warmup
   - batch size, steps/epochs, hardware, precision, seed

4. Evaluation protocol
   - validation/test split, decoding, metric
   - checkpoint averaging / model selection

5. Baselines and controls
   - objects, versions, budget, statistics

6. Reproducibility and limitations
   - code/env/command/data/seed/repeats
   - specific failure scenarios
```

## 3. 本地覆盖度评分（启发式，不是官方评分）

`methods_checks.py coverage` 权重：

| 要素 | 权重 | 判定 |
|------|------|------|
| steps | 15 | 步骤数；≥4 满分 |
| setup | 15 | hardware/software/seed/repeats/environment/split 六组关键词 |
| parameters | 20 | 行数 + 来源覆盖率 |
| datasets | 15 | 字段完整度（name/version/scale/preprocessing/splits） |
| controls | 10 | baseline/version/same_budget/metric/statistics 五组 |
| reproducibility | 15 | 七项复现清单 |
| limitations | 10 | 每条是否含条件 + 具体对象 + 非套话 |

`ok` 需要七类都存在且分数 ≥ 75。该分数只用于本地自查，不代表平台评分。

## 4. 常见错误对照

| 错误 | 检查器 | 修复 |
|------|--------|------|
| 正文出现材料外数字 | `params unknown_numbers` | 删除/改为材料中的值，或把不确定值列入 confirm_items |
| 参数行无来源 | `params table_issues` | 补 `sources`，quote 从材料复制 |
| 冲突未在正文出现 | `params conflicts_uncovered` | 正文写清双方，confirm_items 提问 |
| 缺步骤/对照/限制 | `coverage missing` | 按模板补写 |
| 复现项缺失 | `repro missing` | 写 `not reported` 并列入 confirm_items |
| 限制是套话 | `limits issues` | 改成“条件 + 对象 + 后果” |
| quote 找不到 | `evidence unverified` | 从材料重新复制，或修正 material/locator |
| TODO/待补 | `placeholders` | 填写或删除 |
