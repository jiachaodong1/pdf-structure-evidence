# 本地测试记录（2026-11-29）

环境：WSL2，Python 3.14 + PyMuPDF 2.2（本地 user site 安装，仅测试用；平台运行时自带 scientific-python）。

## 测试 1：公开 arXiv 论文（PDF 全流程）

- 输入：`arxiv-2608.17550.pdf`（16 页，ACM 双栏）+ mock case.json（IEEE 样式）
- `run_case.py` 全流程 18s：38 条印刷编号文献 → 37 条输出（1 条栏目断裂重复按 title_equal 归并）
- 25 处正文引用，5 个 issue（0 错误）：uncited [30]、duplicate_reference（OmniDocBench 双栏断裂）、superscript_uncertain、citation_at_paragraph_end、format_inconsistent
- 字母序文献表正确识别（`reference_list_order=alphabetical`），无重编号提案
- `apply` + `validate` → `ok:true`，0 未验证证据

## 测试 2：合成稿件 + BibTeX 文献库（无 PDF）

- 输入：`manuscript.txt`（数字制+著者-出版年混用、缺引 [4][5]、段落末尾引用）+ `refs.bib`（5 条，含 DOI 重复对）
- 样式：case.json 指定 GB/T 7714 → `style_used=gbt7714` ✓
- 检出：mixed_citation_styles、missing_reference [4][5]、uncited [3]、duplicate_reference（doi_equal）、format_inconsistent（缺 DOI）、citation_at_paragraph_end ✓
- GB/T 格式化：`SMITH J, DOE J. A Study of Citation Networks[J]. *Journal of Citation Science*, 2020, 12(3): 100–110, DOI:10.1000/xyz123.` ✓
- 三样式同条目输出对比（IEEE/APA/GB-T）人工核对通过
- `manuscript.md`（带注释）生成；无重编号需求时不生成 `manuscript_renumbered.md` ✓
- 契约问题字段 `deduplication_decision` 正确进入 pending → 补答 → apply → validate `ok:true`

## 测试 3：无 output_contract 兜底

- case.json 无契约 → 默认结构化字段集，status success，无异常

## 测试 4：命令行直用

- `citation_analyzer.py --parse … --auto-style` 与 `--bib … --manuscript …` 均可独立运行
- `query.py --citations` 输出样式/摘要/问题/格式化文献表

## 遗留观察（已写入 limitations.md）

- 上标引用推断 4 处（置信 0.5，多为脚注/上标数字）
- 条目 7 期刊字段含 SemanticScholar 导出 URL（已修复剥除，重跑后不再出现）
