# baseline 生成规则（v2）

`scripts/baseline.py` 把 `facts.json` 映射成 Methods & Experiments 初稿。规则是确定性的：
同样的材料与 facts 必然得到同样的核心字段（时间戳除外）。本文件说明映射与边界。

## 1. 输入 → 字段

| 输入 | 生成的字段/段落 |
|------|-----------------|
| `datasets[]`、`dataset_preprocess/usage`、数据准备命令 | Data and preprocessing；`datasets` |
| 参数 `num_layers/hidden_size/num_heads/vocab_size/dropout` | Model |
| 参数 `optimizer/learning_rate/batch_size/max_steps/warmup_steps/beta1/beta2/epsilon/label_smoothing/batch_tokens/mixed_precision` | Training setup |
| `environment`（硬件/框架/版本/精度）、`seed` | Training setup、`experimental_setup` |
| `details[]`（step_time/training_hours/training_days/checkpoint_average/length_penalty/max_output_extra） | Training / Evaluation 的协议细节 |
| `datasets[].splits`、`metric`、`beam_size`、解码细节 | Evaluation protocol |
| `controls[]` | Baselines and controls；`controls` |
| `conflicts[]` | Parameter conflicts；正文 + `confirm_items` |
| `commands[]` | Reproducibility status；`reproducibility.command` |
| `gaps[]` + `conflicts[]` + 数据集范围 | `limitations` |
| 参数/数据集/对照/步骤/环境来源 | `evidence` |

## 2. 数据集与条件一致性

1. **主数据集**：参数 `dataset` 的 `contexts` 中出现 `dataset:<slug>`（通常来自
   `config.data.dataset`）时，该 slug 是本次配置运行的主数据集。
2. 正文的数据、模型、训练、评测、步骤与限制只使用主数据集相关的行；只作用于其它
   数据集/任务的参数行（如 PTB 解析设置的 hidden_size、beam_size）不进入正文。
3. 其它数据集仍在 `datasets` 表中列出，并用一句话说明“不属于本次配置运行”，
   避免把不同任务的超参数混在同一段。
4. 无配置数据集时（例如只有论文 PDF），所有数据集并列展示；同一参数有多个取值时
   附上下文（`base model`/`big model`/`dataset:...`），但任务混排需作者确认。

## 3. 上下文显示规则

- 同一参数只有一个取值：不贴 `model:architecture`、`stage:training` 等通用上下文。
- 同一参数有多个不同取值：每个取值附上下文（如 `training steps = 100,000 steps (base model)`
  与 `= 300,000 steps (big model)`）。
- 协议细节（步时、时长、checkpoint 平均、解码参数）同值合并；不同值且上下文不同时
  分别标注；优先使用 `model:base`/`model:big` 上下文。

## 4. 未报告与冲突

- 软件版本、代码版本、重复次数、硬件、数据许可、数据划分等缺失项，在字段里写
  `not reported`/`未报告`，并写入 `confirm_items`；baseline 不猜值。
- 数据表缺失字段统一写 `not reported`，并保留 `missing` 清单与 `status`。
- 参数冲突保留全部取值与来源；正文列出双方（material + locator），不静默选择。
- 结果值（BLEU/准确率）不进入方法正文；对照对象从材料句子里提取名词短语，
  含数字时退回“材料中描述的比较条件”等通用表述。

## 5. 限制条件生成

`limitations` 由实际缺口与冲突驱动，每条尽量包含“条件 + 具体对象 + 后果”：

| 缺口/冲突 | 限制主题 |
|-----------|----------|
| 参数冲突 | 作者确认前无法判断实际运行值 |
| seed 缺失 | 重跑初始化/数据顺序不可复现 |
| repeats 缺失 | 无方差/置信区间，比较是单次点估计 |
| software_version 缺失 | 不同环境可能不同内核/数值 |
| code_version 缺失 | 流程与产生结果的版本可能漂移 |
| hardware 缺失 | 步数预算无法换算为墙钟时间 |
| dataset_version/splits 缺失 | 第三方无法重建相同子集 |
| control/baseline_version 缺失 | 无法支撑“优于基线”的比较结论 |
| evaluation_metric 缺失 | 比较无法复现或做显著性检验 |
| command 缺失 | 读者无法重建入口与参数 |
| data_access 缺失 | 第三方无法获得相同数据版本 |
| 数据集范围 | 其它数据集/领域需要重新调参与计时 |

没有缺口时，至少给出一条“超出当前配置需重新验证”的范围限制。

## 6. 语言

- `case.json` 的 `language`/`target_language`/`lang`/`locale` 优先；
- 否则按材料主体文字判断：CJK 字符占字母+CJK 的比例 ≥ 20% 用中文，否则英文；
- 术语（BPE、BLEU、beam size、checkpoint）保留英文原词；
- 中文导出使用中文标题与表头。

## 7. 证据

- baseline 为 methods_section、experimental_setup、steps、controls、
  reproducibility、parameters、datasets 生成 evidence；
- 每条 evidence 使用 facts 中已有的 material/locator/quote，不新造引文；
- PDF 来源保留 page + block_id；`contract.py validate` 全量回查 quote、page、block_id；
- 同一 (field, material, locator, quote) 去重。

## 8. 已知边界

- 模板化初稿的可读性低于人工写作；精修必须保留数字与来源。
- 规则抽取可能漏参数或误收叙述性数字；参数表噪声需人工抽查。
- 无配置数据集时多任务论文可能混排；baseline 会附上下文，但仍需作者确认。
- 无 OCR 的扫描 PDF 不产出文字。
- 契约的字数/文体要求不做自动扩写；不足时在 `uncertainty` 标注。
