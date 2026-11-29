# 设计自检映射（不是估分，不是平台白板）

本文件把题面的评分维度映射到本 Skill 的可核验产物。它用于作者自检与第三方
复核，**不声称任何分数**；正式评分以平台固定案例、基础 Agent 对照与评审为准。

## 1. 实际效果（题面 40 分）

| 评分点 | 本 Skill 的对应产物 | 怎么复核 |
|--------|---------------------|----------|
| 任务完成度 | `revised_text` 完整文本 + `changes` 逐条记录；`run_case.py` 一次生成 | 看 `result.json` 字段是否齐全、是否 status=success |
| 结果正确性 | 规则化语法/搭配/术语修正；限定强度守卫；数字/引用/图表 strict 审计 | `checks.py all`；`preservation_audit` |
| 结果完整性 | 术语表、缩写、分节统计、confirm_items、双语文档字段的 pending 机制 | 契约字段非空；`pending_fields` 只含真正模型判断字段 |
| 结果可核验性 | 每条 change 的 position/original/revised/type/reason；evidence.quote；审计 change_ids | `validate` 回查；`evidence` 检查；审计表 |

## 2. 使用增益（题面 25 分）

| 评分点 | 本 Skill 的对应设计 | 边界 |
|--------|---------------------|------|
| 质量增益 | 规则覆盖语法/术语/语气/直译腔；分节提示；强度守恒 | 语义级改写仍靠 Agent；baseline 不冒充人工润色 |
| 效率增益 | 一次运行 <2 秒（脚本级）；契约字段一次填满；无 pending 时无需补答 | 官方运行预算以平台记录为准 |
| 增益可验证性 | `tests/run_local_test.py` 可复现；负例覆盖 10 类违规；`ab-comparison.md` 标注本地口径 | 单组材料、无盲评，不是统计结论 |

## 3. 创新增益（题面 15 分）

| 评分点 | 本 Skill 的新增能力 |
|--------|---------------------|
| 新增能力 | 分节语气坐标（section_map）；限定强度三层守门；逐 token 守恒审计；审计现场重算 |
| 方法改进 | 最小编辑 + 编辑前守卫 + 结果级检查 + 交付级审计；术语表驱动按文件统一；confirm_items 分层 |
| 创新证据 | `references/hedging-strength.md`、`preservation-audit.md`、负例 6.6/6.7/6.9/6.10；与 v2 的机制差异表 |

## 4. 可靠体验（题面 10 分）

| 评分点 | 本 Skill 的对应设计 |
|--------|---------------------|
| 调用与易用性 | SKILL.md 明确触发/不触发；支持 txt/md/tex/docx/PDF；输出可直接编辑 |
| 运行稳定性 | 纯标准库（PDF 可选 PyMuPDF）；规则顺序固定；重复运行结果一致；先写 result.json |
| 异常处理 | 空输入 failed；PDF 缺库仅 PDF 失败；乱码/公式/混排/术语冲突/文体不明逐项处置；审计 not_run |

## 5. 生态贡献（题面 10 分）

| 评分点 | 本 Skill 的对应资源 |
|--------|---------------------|
| 文档完整性 | SKILL.md + README + 12 个 references + 示例（标注示例） |
| 资源可复用性 | 规则表/术语表格式/分节规则/审计 schema/测试 fixtures 可迁移到其他学科 |
| 分享推广价值 | 合成 fixture + 公开 arXiv 摘要；负例可复现；GITHUB_URL.txt |

## 6. 不要做的事（自检红线）

- 不把 `status=success` 当作质量证明；它只表示契约字段完整、审计 pass。
- 不把本地测试数字写成官方分或 Benchmark。
- 不把 `confirm_items` 里的候选悄悄写进 `revised_text` 冒充已定稿。
- 不在没有材料时伪造 `preservation_audit=pass`（应为 `not_run`）。
- 不复制原文冒充译文；翻译字段留 pending 或由 Agent 真实翻译。
