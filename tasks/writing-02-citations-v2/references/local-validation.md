# 本地实测记录（非官方 Benchmark）

> 以下是本 Skill 在本地环境的真实运行记录，用于证明可运行性与可核验性；**不是官方评测分数，也不是平台白板**。测试材料为公开 arXiv 论文与合成数据，未使用私有论文。

## 环境

- WSL2 Linux，Python 3.14.4
- PyMuPDF 2.2（MuPDF 1.28.6）
- 运行命令：`python3 skill/scripts/run_case.py --input <case> --output <out> --work <work>`
- 校验命令：`python3 skill/scripts/contract.py validate --result <out>/result.json --case <case>/case.json --work <work>`

## 1. 公开 arXiv 论文（PDF 输入）

材料：公开 arXiv 论文 `arXiv:2608.17550`（16 页；本 Skill 包内不包含该 PDF）。

| 指标 | 裸 PyMuPDF `get_text` + 简单正则 | 本 Skill v2 |
|---|---|---|
| 文本量 | 87,683 字符 | 16 页块级解析（page + block_id） |
| 方括号数字匹配 | 58 处（未排除图/表/式/节编号） | 25 处正文引用（排除图/表/式后） |
| 参考文献 | 文献区 458 行（含换行/栏间噪声），无字段解析 | 38 条条目 → 去重后 37 条 |
| 去重 | 无 | 1 组（title_equal，38→37） |
| 问题检测 | 无 | 7 个问题（0 error / 3 warning / 4 info） |
| 证据 | 无 | 105 条 evidence，`evidence_unverified=0` |
| 校验 | 无 | `validate ok=true`，0 error / 0 warning |
| 耗时 | 未计 | 约 13.6 秒（16 页，含表格/图注解析） |

同一论文指定 APA 目标样式时：37 条 APA 文献表、9 个问题、107 条 evidence、`validate ok=true`，并生成数字制→著者-出版年的 `manuscript_converted.md`（25 处标记中可完全解析者全部转换，未解析者保留并计数）。

**口径说明**：单篇公开论文、单机、人工执行；不是正式 A/B，也不能外推为官方分数。裸 PyMuPDF 对照只统计字符与正则命中，不具备字段解析/去重/编号/证据能力。

## 2. 合成案例矩阵

| 案例 | 输入 | 目标样式 | 结果 | 条目 | 正文引用 | 问题 | 证据 | validate |
|---|---|---|---|---|---|---|---|---|
| case-apa | 作者-年稿件 + BibTeX（重复/缺 DOI/缺引用） | APA 7th | success | 6 | 7 | 6 | 36 | ok，0 error / 0 warning |
| case-gbt | 作者-年稿件 + RIS（重复） | GB/T 7714-2015 | success | 4 | 6 | 8 | 33 | ok（1 条结构性空字段提示） |
| case-num | 数字制稿件 + BibTeX（乱序/缺失/未引用） | IEEE | success | 4 | 4 | 3 | 23 | ok，0 error / 0 warning |
| case-refsection | 稿件内含 References 段 | IEEE | success | 2 | 3 | 3 | 17 | ok，0 error / 0 warning |
| case-docx | .docx 稿件 + EndNote(.enw) | APA | success | 2 | 3 | 1 | 15 | ok，0 error / 0 warning |
| case-inline | case.json 内联稿件 + BibTeX | APA | success | 2 | 3 | 2 | 17 | ok，0 error / 0 warning |
| case-alias | 稿件 + BibTeX，契约字段用非标准名 | APA | success | 6 | 7 | 6 | 28 | ok（1 条结构性空字段提示） |
| case-meta | 契约含 uncertainty/sources/change_log/data_gaps/manual_review_items | APA | success | 6 | 7 | 6 | 36 | ok（data_gaps 为空提示） |
| case-pending | 契约含材料中不存在的 reviewer_comments | APA | partial（唯一 pending） | 6 | 7 | 6 | — | ok，pending 正确 |
| case-ms-pdf | 稿件 + 无关来源 PDF | APA | success | 6 | 7 | 6 | 36 | ok，来源 PDF 未污染引用字段 |
| case-csv | 稿件 + CSV 文献库 | IEEE | success | 2 | 2 | 2 | 11 | ok，CSV 行可回查 |
| case-xml | 稿件 + EndNote XML 文献库 | IEEE | success | 2 | 2 | 2 | 11 | ok，XML 记录可回查 |
| case-cn | 中文稿件 + 中文 GB/T 文献表 | GB/T 7714-2015 | success | 2 | 3 | 3 | 17 | ok，中文条目正确著录 |
| case-refworks | 中文稿件 + RefWorks/CNKI 标签式库 | GB/T 7714-2015 | success | 2 | 2 | 2 | 10 | ok，标签式导出可解析 |
| case-generic | 契约字段名 output1–output5（描述指向引用管理） | APA | success | 6 | 7 | 6 | 20 | ok，描述兜底映射 |
| case-zh | 中文契约字段名 | APA | success | 6 | 7 | 6 | 28 | ok，中文字段全部自动填充 |
| case-taskcontract | 契约只写在 task.md（JSON 代码块） | APA | success | 6 | 7 | 6 | 26 | ok，契约兜底提取 |
| case-empty | 无任何材料 | — | failed | 0 | 0 | 0 | 0 | ok（如实 failed，不编造） |

所有案例的共同结果：

- `pending_fields` 为空（除 case-pending 的 `reviewer_comments`，以及 case-empty 无材料时如实 pending 的 `formatted_references`/`manuscript`）
- `formatted_references` / `citation_issues` / `citation_map` / `in_text_citations` / `dedup_report` / `style_used` / `manuscript` / `verification_notes` / `deduplication_decision` 全部自动填充
- `evidence_unverified = 0`：quote 可在稿件块、PDF 块、文献表原文或原始 BibTeX/RIS/EndNote 文件中回查

## 3. 安装自检

```bash
python3 scripts/selftest.py
```

合成案例（稿件 + BibTeX，含重复与缺失引用）自动跑通，断言 12 项全部通过：

```
status=success, pending 为空, formatted_references ≥3,
检出 missing_reference, 检出 duplicate_reference,
citation_map 非空, dedup 合并 1 组, evidence ≥5,
稿件文件存在, style_used 含 APA, validate ok, 证据全部可回查
```

## 4. 可复现性

- 合成案例的输入/输出保存在本题 `test/` 目录（不在 Skill 包内），可按上表重跑
- 公开论文只记录 arXiv ID 与统计口径，不随 Skill 分发；读者可自行下载后复跑
- 所有时间/数量均为本机观测值；不同机器、不同 PyMuPDF 版本可能有差异
