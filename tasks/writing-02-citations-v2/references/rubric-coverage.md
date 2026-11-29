# 评分维度与能力对照（自检用）

本文件把题面 100 分维度映射到 Skill 的具体能力与可检查证据，便于提交前逐项复核。**不声称官方分数**；官方 A/B、白板与评分由平台生成。

## 1. 实际效果（40）

| 分项 | 本 Skill 的做法 | 可检查位置 |
|---|---|---|
| 任务完成度 15 | `run_case.py` 一次运行自动填满契约中的引用管理字段；`status=success` 且 `pending_fields=[]`（除材料中确实没有的字段） | `result.json` 字段、`case_brief.md` |
| 结果正确性 15 | 三种目标样式的格式化器；五级去重判据；编号/排序规则（印刷编号保留、首次出现重排、APA 字母序）；字段缺口与 DOI 格式检查 | `formatted_references[].formatted`、`dedup_report`、`renumbering_proposal` |
| 结果完整性 5 | 覆盖格式转换、去重、编号更新、正文—列表一致性、离线来源核验、可编辑稿件六类动作；全部条目/引用点/章节 | `bibliography.md`、`citation_report.md`、`manuscript*.md` |
| 结果可核验性 5 | 每条结论带 `page+block_id+quote`；文献库条目带 `source_file+raw`；`sources` 含 SHA-256；`validate` 回查 quote | `evidence`、`sources`、`validate` 输出 |

**诚实边界**：不联网核验 DOI 真实性；启发式字段解析的置信度与人工复核点见 `limitations.md`。

## 2. 使用增益（25）

| 分项 | 本 Skill 的做法 | 可检查位置 |
|---|---|---|
| 质量增益 15 | 相比裸解析：排除图/表/式编号误报、条目去重、编号重排、逐条证据、结构化问题清单；格式转换与样式判定有明确规则 | `references/local-validation.md` 的公开论文对照 |
| 效率增益 5 | 单命令完成解析→分析→产物→result.json；16 页 PDF 约 13.6 秒；不需要逐条手工格式化/对账 | 运行时日志、`parse_index.json` |
| 增益可验证性 5 | 同一输入可重复运行；合成案例与公开论文的运行口径、数量、命令均记录；输出可 diff | `references/local-validation.md`、`test/` 用例 |

**说明**：官方题面要求平台生成白板与 A/B；本 Skill 不伪造对照分数，只提供本地可复现记录。

## 3. 创新增益（15）

| 分项 | 本 Skill 的做法 | 可检查位置 |
|---|---|---|
| 新增能力 5 | 确定性契约字段自动填充；印刷编号别名映射（去重后正文 `[36]`→保留条目 `[25]`）；数字制↔著者-出版年保守转换；离线核验说明自动生成 | `citation_analyzer.py`、`result.json` |
| 方法改进 5 | 五级去重判据（含中英文题名同文献）；样式判定防题面泛化误判；保留字段最完整条目；APA 同年同作者后缀/同姓不同作者名首字母消歧；字母序 ACM 列表不强行重排 | `dedup_report.rules`、`style_reasons`、`citation_issues` |
| 创新证据 5 | 公开论文与 16 组合成案例的真实运行记录；失败模式与边界文档；`validate` 证据回查 0 未验证 | `references/local-validation.md`、`references/limitations.md` |

## 4. 可靠体验（10）

| 分项 | 本 Skill 的做法 | 可检查位置 |
|---|---|---|
| 调用与易用性 3 | `SKILL.md` 写清触发、输入输出、两步命令、pending 处理；`selftest.py` 一键自检 | `SKILL.md`、`README.md` |
| 运行稳定性 4 | 同一输入重复运行结果确定；材料缺失/PDF 缺失时降级继续；无第三方依赖（除 PDF 解析） | `run_case.py` 异常分支、`data_gaps` |
| 异常处理 3 | 扫描/低文本页标记；文献库字段缺失汇总；DOI 格式非法；条目歧义；转换未解析标记；契约未知字段 pending | `uncertainty`、`data_gaps`、`citation_issues` |

## 5. 生态贡献（10）

| 分项 | 本 Skill 的做法 | 可检查位置 |
|---|---|---|
| 文档完整性 3 | 用途、调用、字段、样式规则、格式映射、限制、异常处理、自检、维护信息 | `SKILL.md`、`references/*` |
| 资源可复用性 4 | 脚本纯标准库；支持 BibTeX/RIS/EndNote/PubMed/纯文本/PDF；可单独调用 `citation_analyzer.py`/`contract.py`；示例与测试用例可复现 | `scripts/`、`examples/`、`test/` |
| 分享推广价值 3 | 失败模式、判据表、公开论文实测、A/B 口径说明；不包含私有材料/令牌 | `references/limitations.md`、`references/local-validation.md` |

## 6. 提交前检查

- [ ] `selftest.py` 通过（12 项断言）
- [ ] 公开 PDF + 合成案例 `validate ok=true`、`evidence_unverified=0`
- [ ] `check_skill_package.py` 通过（≤50 文件、≤500KB/文件、≤2MB、无 `.log`/`__pycache__`/符号链接）
- [ ] `GITHUB_URL.txt` 第一行链接、第二行 `SKILL.md`
- [ ] 示例标注“示例”，不冒充正式结果
- [ ] 未写入官方分数、未编造 A/B 白板
