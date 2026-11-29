# A/B 与版本对照（本地实测；不是正式 Benchmark）

**口径声明（重要）**：

- 本文件是**单组公开/合成材料上的本地实测**，不是平台正式白板或盲评。
- 没有接入真实基础 Agent 的在线结果；基础 Agent 一侧按题面明示的典型失败模式
  构造负例，用来验证本 Skill 的确定性检查能否拦截。
- v1 的官方分 66 来自平台（写作01，partial）；v2 **尚未提交/未出分**，本文件
  不预测 v2 官方分。

## 1. v1 vs v2 的机制差异

| 维度 | v1（官方 66，partial） | v2 |
|------|------------------------|----|
| `revised_text` | 留给 Agent 补答 | baseline 自动生成完整文本 |
| `changes` | 留给 Agent 补答 | 每条编辑自动生成记录 |
| `terminology_table` | 约束预填，首次出现靠 Agent | 约束 + 显式定义自动检测 + 按文件统一 |
| `evidence` | Agent 补 | 每条修改自动生成 quote |
| 运行后状态 | 有 pending → partial | 字段齐全 → success |
| Agent 依赖 | 必须补答，预算不足即失败 | 可直接交付；精修为可选增量 |

## 2. 本地实测：v2 baseline 运行结果

测试材料位于 `tests/mock_case/input/`（3 份文本）与可选的 5 材料目录
（`sample_en.md`、`sample_zh.md`、`arxiv_2301.11270.txt`、`.docx`、`sample_en.pdf`）。
`sample_en.md` / `sample_zh.md` 为合成测试段落；arXiv 摘要为公开材料
（arXiv:2301.11270）。

| 指标 | 3 材料 | 5 材料（另含同内容 docx/pdf） |
|------|--------|------------------------------|
| 摄取文档数 | 3 | 5 |
| baseline 修改条数 | 18 | 30 |
| `status` / `pending_fields` | success / [] | success / [] |
| `validate` | ok，0 error | ok，0 error |
| `checks.py all` | 全部通过 | 全部通过 |
| 修改记录可回查 | 18/18 | 30/30 |
| 运行耗时（脚本级，无模型调用） | <1 秒 | 约 1.4 秒 |

diffstat 相似度（autojunk=False）：

| 文档 | 3 材料 | 5 材料 |
|------|--------|--------|
| sample_en.md | 0.961 | 0.961 |
| sample_en.pdf | — | 0.9621 |
| sample_zh.md | 0.9408 | 0.9408 |
| arxiv_2301.11270.txt | 1.0（已合规，零改动） | 1.0 |
| arxiv_2301.11270.docx | — | 1.0 |
| 平均 | 0.9673 | 0.9728 |

说明：相似度 1.0 的公开摘要说明 baseline 在“不该改”的文本上不动；同内容的
docx/pdf 不会因为文件顺序而互相改写成缩写（术语“首次出现”按文件独立计算）。

## 3. 典型失败模式是否被拦截（本地实测）

对 baseline 结果做违规改写，观察 `checks.py`：

| 违规改写 | 检查结果 |
|----------|----------|
| `23.5%→25.3%`、`Fig. 2→Fig. 3`、`may improve→prove` | **conservation 拦截**：missing=[number, fig_ref, hedge] |
| 整句重写且 `changes=[]` | **record 拦截**：“文本有改动但 changes 为空” |
| 修改记录的 `original` 改成原文没有的句子 | **position 拦截**：“original 与对应位置原文不一致” |
| 编造 `evidence.quote` | **evidence 拦截 + validate error** |
| 全文把 `scRNA-seq` 写成 `scRNA seq` | **terminology 拦截**：“standard_form 未出现 / 旧变体残留” |

规则守卫负例：

- `Fig.2 → Fig. 2` 允许（图表指向 token 归一化后一致）
- `Table.1 → Table 1` 允许
- `23.5% → 25.3%` 拒绝
- `Fig. 2 → Fig. 3` 拒绝
- `The number of samples was` 不误改为 `were`
- `a unilateral`、`a university`、`an hour` 不误改
- `an analysis of variance` 不误改

## 4. 质量增益的边界

- 本 Skill 的确定性增益集中在“任务完成度 + 没改坏 + 讲得清”：契约字段完整、
  逐条记录、守恒检查、quote 回查。
- “改得对、说得像”的上限取决于 baseline 规则覆盖与执行 Agent 的精修；baseline
  不替代人工润色，语义候选写入 `confirm_items`。
- 单组材料、无盲评，不构成统计结论；正式质量对比以组织方白板为准。
