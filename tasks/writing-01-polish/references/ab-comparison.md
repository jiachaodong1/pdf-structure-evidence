# A/B 对照：基础 Agent vs 本 Skill（学术语言润色）

**口径声明（重要）**：本对照是**单案例、本地实测 + 题面描述模拟**，不是正式 Benchmark。
- Skill 一侧：本地真实运行本 Skill 管线（`tests/run_local_test.py`），数据为脚本实际输出。
- 基础 Agent 一侧：未接入真实模型；按题面明示的基础 Agent 典型失败模式构造对照输入（整段重写、限定词消失、修改无记录），并验证本 Skill 的确定性检查能否拦截。
- 平台正式对照由组织方白板完成；本文件用于自证"Skill 机制确实能拦住该类失败"。

## 测试材料（公开可复现，位于 tests/mock_case/）

| 材料 | 来源 | 说明 |
|------|------|------|
| sample_en.md | 合成 | 英文段落草稿，植入主谓一致/时态/冠词/术语/冗余错误，含 23.5%、p=0.03、Fig. 2、Table 1、[12]、hedges |
| sample_zh.md | 合成 | 中文摘要草稿，口语化/冗余/强度词，含 45%、图3、表2 |
| arxiv_2301.11270.txt | 公开 | arXiv:2301.11270 摘要（export.arxiv.org 页面），语言已合规，用于验证"不该改的不动" |

## 对照维度 1：典型失败模式是否被拦截（本地实测）

对同一份 answers.json 做三种违规改写，观察本 Skill 的 checks.py：

| 违规改写（模拟基础 Agent 典型行为） | checks.py 结果 |
|------|------|
| 23.5%→25.3%、Fig. 2→Fig. 3、may improve→prove（偷改数字/图表/限定词） | **拦截**：missing=[number 23.5%, fig_ref Fig. 2, hedge may]，added=[number 25.3%, fig_ref Fig. 3, hedge prove] |
| 整句重写且 changes 清空（整段重写不留痕） | **拦截**：record 检查报"文本有改动但 changes 为空" |
| PD-1抑制剂→PD-1 抑制剂（术语变体残留） | **拦截**：terminology 检查报"standard_form 未出现 + 旧变体残留" |

基础 Agent 无此机制时，上述改动会静默进入终稿；本 Skill 强制逐条处理（补记录或撤销）。

## 对照维度 2：修改可回查性（本地实测）

- 5 材料版（md/zh/txt/docx/pdf）：35 条修改记录，`validate` 报 `change_records_unverified: 0`（每条 original 均在对应段落/句子的原文中找到）。
- 3 材料版（tests/）：21 条记录，全部可回查。
- 每条记录含 position（file+paragraph+sentence，PDF 另有 page/block_id）/original/revised/type/reason/severity，第三方可逐条判断"该不该改"。

## 对照维度 3：最小编辑程度（本地实测）

difflib 逐文档相似度（autojunk=False）：

| 文档 | 相似度 | 解读 |
|------|------|------|
| sample_en.md | 0.9598 | 逐句微调，无整段重写 |
| sample_zh.md | 0.8783 | 中文去冗余改动稍多，仍在句子级 |
| arxiv_2301.11270.txt | 1.0 | 已发表合规文本，零改动（并在 style_notes 说明） |

## 对照维度 4：运行成本（本地实测）

- 摄取 + 契约草稿（run_case.py，5 材料含 PDF）：~2 秒内（脚本级，无模型调用）。
- checks.py all：毫秒级，纯确定性。
- 管线全程不联网、不调用外部模型；语言判断部分由执行 Agent 完成，Skill 提供坐标/规则/记录/校验。

## 结论与边界

- 本 Skill 的增益集中在"没改坏、讲得清"：数字/引用/限定词守恒、逐条记录强制、可回查校验，这些是确定性机制，不依赖模型自觉。
- "改得对、说得像"依赖执行 Agent 的语言能力；本 Skill 用规则速查（brief 内置）+ 类型词汇表约束其行为，但不声称自动达到人工润色水平。
- 单案例、无盲评，不构成统计结论；正式质量对比以组织方白板为准。
