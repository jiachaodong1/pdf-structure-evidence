# 设计说明：为什么 model-first v4

## 1. 三个版本的差异

| 维度 | v1 | v2 | v4（本 Skill） |
|------|----|----|----------------|
| 正文来源 | Agent 逐字段补答 | `baseline.py` 规则/模板自动生成 | 模型依据 evidence pack 真实写作 |
| 主要风险 | 预算紧张只完成部分字段，`partial` | 齐全但模板化、语言不自然 | 依赖模型遵守证据与校验 |
| 脚本职责 | 抽取 + 契约 | 抽取 + 自动写作 | 抽取 + 证据包 + 硬校验 |
| 校验重点 | 字段是否存在 | 覆盖度 + 证据 | 材料外数字、静默冲突、坏 quote、空字段、语义字段缺证据 |
| 上游记录（本地未复现） | 66.33 | 55.67 | 目标 ≥75（本地未提交） |

v2 的核心问题不是“字段不全”，而是“字段由规则拼出来”：句子可读但方法叙事不自然，
参数条件容易串台，评审判定写作质量时吃亏。v4 保留 v2 的事实抽取、冲突判定、证据
回查与契约适配，但**删除 `baseline.py`**，把写作交还给模型。

## 2. 脚本做什么、不做什么

脚本做：

- 材料摄取与定位（PDF page/block、配置键、日志行、代码行、文本行）；
- 参数、数据集、对照、步骤候选、环境、命令、协议细节抽取；
- 冲突判定与缺口清单；
- evidence pack：字段要求、可用事实、E 编号证据、建议结构、自查清单；
- 契约字段适配、answers 合并、E 编号展开；
- 硬校验：数字、参数来源、冲突双方、quote、语义字段证据、占位符、六要素覆盖；
- 导出 methods.md / review_notes.md。

脚本不做：

- 不生成 `methods_section` / `experimental_setup` / `steps` / `controls` /
  `reproducibility` / `limitations` 的正文；
- 不把规则句子填进答案；
- 不为凑字数扩写，不补造数值/版本/引用；
- 不自动选择冲突中的一个值。

## 3. 为什么结构化字段仍自动填充

`parameters` / `datasets` / `environment` / `sources` / `evidence` /
`confirm_items` 是“事实的表格化”，可以由脚本确定性生成，且每行带来源。让模型重复
抄写这些表格既浪费预算又容易抄错。模型只需要在正文中引用这些事实，并用 E 编号补充
证据。

## 4. 校验设计

validate 的硬错误：

1. `missing_fields`：语义字段为空；
2. `placeholders`：TODO/TBD/待补；
3. `prose_numbers_fabricated`：正文数字在材料中不存在；
4. `conflicts_silent`：冲突未写出全部取值；
5. `evidence_unverified`：quote 找不到；
6. `evidence_ids_unresolved`：E 编号不存在；
7. `semantic_evidence_missing`：语义字段证据不足；
8. `parameter_sources_unverified`：参数行来源对不上；
9. `status_success_with_pending`：声称 success 但仍有空字段。

coverage 分数只做 warning：它是启发式权重（steps 15 / setup 15 / parameters 20 /
datasets 15 / controls 10 / repro 15 / limitations 10），不是官方评分。

## 5. 公平对照与边界

- 同一材料、同一模型、同一预算下，v4 的增益来自“证据包 + 模型写作 + 硬校验”；
  本地测试只能证明流程可运行、校验能拦截负例，不能替代官方白板评分。
- v4 不声称比 v2 在所有案例上更好：材料极稀疏时，模型可能写得比规则模板更短；
  此时应以 `partial` + `confirm_items` 如实交付，而不是补造。
- 示例与测试均标注“示例/测试”，不是正式案例结果。

## 6. 公平对照设计（尚未在官方白板上执行）

若要在同一案例上比较“基础 Agent”与“加载本 Skill 的 Agent”，应固定：

- 相同 case.json / task.md / 材料 / 模型 / 请求预算；
- 基础 Agent：直接读原始材料写六个字段；
- Skill Agent：run_case → evidence pack → answers → apply → checks → validate；
- 评价项：六要素覆盖、正文数字与材料一致率、冲突双方披露率、缺口披露率、
  证据 quote 可回查率、限制条件具体率、人工可读性；
- 记录每次运行的 result.json、methods.md、review_notes.md 与校验输出。

本仓库的本地测试只验证 Skill 路径可运行、负例可拦截，**不声称相对基础 Agent
的提升幅度**；官方对照由平台生成。设计这一节是为了让第三方能按同样口径复核，
而不是用文字自述替代实际运行证据。
