# 限制、失败模式与人工复核点

本 Skill 的目标是“确定性可复核的引用管理基线”，不是替代人工的文献学审校。以下边界必须在交付说明与 `uncertainty`/`data_gaps` 中如实告知。

## 1. 不联网

- DOI 真实性、Crossref/PubMed 元数据一致性、正文论断与文献主题的语义匹配**未核验**
- 只做 DOI 字符串格式、字段完整性、内部一致性与去重统计
- `verification_notes` 固定写明“离线核验（未联网）”

## 2. 条目字段解析是启发式

| 失败模式 | 影响 | 检测 | 处置 |
|---|---|---|---|
| 标题/期刊切分错误（标题含期刊词、会议无卷期页） | `formatted` 字段错位 | `confidence.title/journal` 偏低 | 卷期页锚点优先；`uncertainty` 提示人工核对 |
| 作者全名 `Given Family` | 姓/名可能拆错 | `confidence.authors` 偏低 | 尝试末词为姓；机构作者保留全名 |
| 机构作者（`IDP Authors`） | 可能被拆成缩写 | 作者串含 Authors/Group | 保留完整机构名；APA 按首词排序 |
| 纯作者-年份文献表（年份无括号） | 条目拆分不完整 | `entry_count` 异常或条目含多个年份 | 按 block/page 引用原文，不编造 |
| 中文条目无 `[J]` 标识 | 题名/刊名切分不稳 | `confidence` 低 | 保留 raw，`incomplete_entry` 提示 |
| 同名同年多条 | a/b 后缀歧义 | `year_suffix_ambiguity` / `year_suffix_required` | 文献表加后缀；正文用名首字母消歧 |

## 3. PDF 解析

- 需要 PyMuPDF；缺失时 PDF 解析失败写入 `data_gaps`，文本/文献库路径继续
- 扫描页/低文本页：`low_text_pages` 标记，不猜文字；有 Tesseract 时可选 OCR（默认 auto）
- 上标数字引用依赖排版位，置信度 0.5，必然给出 `superscript_uncertain`
- 参考文献行级拆分依赖印刷编号或“年份括号+题名”锚点；无编号连续文献表可能只切出少量条目
- 超长 PDF 可用 `--max-pages` 限制

## 4. 编号与转换

- 数字制稿件与文献库的编号对应关系：无印刷编号时按**去重后列表顺序**解析；若稿件编号基于未去重列表，可能错位，`numbering_after_dedup` 与 `renumbering_proposal` 提示同步
- PDF 印刷编号是权威编号：保留原编号，只把被合并编号映射到保留条目；不整体挪位
- 样式转换保守：只有标记的全部目标条目可解析才替换；未解析标记保留原文并计入 `conversion.stats.skipped`
- APA 同年同作者后缀按文献表顺序分配；同姓不同作者用名首字母，不强行加 a/b
- 转换后的正文是 Markdown 文本，不保证保留原 Word/LaTeX 的域代码、交叉引用或上标排版

## 5. 材料与契约

- 多份稿件取最长的一份；其余在 `data_gaps` 说明
- PDF 与稿件文本相似度低时按“来源文档”处理，不把来源论文的引用混入稿件；若判断错误，需人工确认
- 契约字段名通过别名+关键词模糊映射；仍无法推导的字段进入 `pending_fields`，`status=partial`，不编造
- 结构性空列表（无重复、无编号变化）是合法结果，不是 pending

## 6. 人工复核清单（交付给用户时建议附上）

1. `citation_issues` 中 `severity=error` 的条目（缺失引用、编号缺口）
2. `dedup_report.review_candidates`（Jaccard 0.6–0.8 的疑似重复）
3. `year_suffix_required` / `year_suffix_ambiguity`
4. `conversion.stats.skipped > 0` 的未解析标记
5. `formatted_references[].confidence` 偏低的条目
6. `data_gaps` 与 `uncertainty` 中的材料/解析缺口
7. DOI 真实性（需联网或数据库检索）
