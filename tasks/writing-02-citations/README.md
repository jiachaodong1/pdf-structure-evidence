# citation-reference-manager：参考文献与引用管理 Skill

围绕"参考文献与引用管理"四类问题（挂得对 / 编得顺 / 收得净 / 对得上）的可复用 Skill：从 PDF、纯文本稿件、BibTeX、RIS 出发，提取正文引用与文献条目，解析字段，按 APA 7 / GB/T 7714-2015 / IEEE 格式化，按可解释判据去重，输出带证据的一致性检查报告与可编辑稿件。

## 安装与依赖

- Python 3.8+；仅 PDF 输入需要 PyMuPDF（`pip install pymupdf`；平台运行时自带 scientific-python）
- BibTeX/RIS/.docx/文本解析与样式格式化为纯标准库实现
- 无需联网、无需额外服务

## 快速开始

```bash
SKILL_DIR=/path/to/citation-reference-manager
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

然后读 `/app/work/case_brief.md`；若 `/app/work/pending_fields.json` 中有待补答字段，按 `answers.template.json` 补答并：

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json --work /app/work
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

单独使用引用分析器（不经过 run_case）：

```bash
python3 "$SKILL_DIR/scripts/citation_analyzer.py" \
  --parse paper.parse.json --style apa --out report.json
python3 "$SKILL_DIR/scripts/citation_analyzer.py" \
  --bib refs.bib --manuscript manuscript.txt --auto-style --out report.json
```

## 关键方法

| 模块 | 方法 |
|------|------|
| 正文引用提取 | 方括号数字（含 `[1,3-5]` 区间解析，排除图/表/式编号与取值区间）、括号著者-出版年（多引分号拆分）、叙述式 `Smith (2020)`（排除常见干扰词）、上标数字（PDF 排版位，置信 0.5） |
| 文献条目拆分 | 行级拆分 + 印刷编号保留：双栏 ACM 版式（`[n]` 嵌块中）也能拆；作者-年份新条目要求"年份括号后接标题"，避免把卷期行误拆 |
| 字段解析 | 作者四种形态（`Surname, F. M.` / 全大写 / `F. M. Surname` / 名 姓）、年份、标题/期刊切分（卷期页锚点优先 + 期刊提示词兜底，支持 ACM `卷(年),页`）、DOI、文献类型、中文条目（GB/T 常见形态） |
| 去重 | 三级判据：DOI 归一化相同（1.0）→ 标题归一化相同（0.95）→ 第一作者姓+年+标题词元 Jaccard≥0.8（0.7）；0.6–0.8 列入 review_candidates 只提示不合并 |
| 一致性检查 | 缺失（正文引用了列表没有的编号/作者-年）、未引用、编号缺口（印刷编号不连续）、首次出现乱序（字母序文献表自动跳过）、样式混用、同名同年 a/b 后缀歧义、DOI 缺失、结尾标点不统一、段落末尾集中引用 |
| 编号重排 | 按首次出现顺序生成 old→new 提案；只替换可干净映射的标记（保留 `[1, 3-5]` 原格式）；字母序文献表禁用 |
| 样式格式化 | IEEE / APA 7 / GB/T 7714-2015 三种；不修改标题大小写与姓名大小写，缺失字段按样式省略并提示 |

## 输入材料

- 稿件：`.txt` / `.md` / `.docx`（docx 用 zipfile+XML 标准库抽取）；无稿件文件时按 PDF 阅读顺序渲染
- 文献库：`.bib` / `.ris` / PDF 参考文献区 / 稿件尾部 References 段（依次优先）
- `case.json` 的 `citation_style` 与 `task.md` 关键词决定目标样式（GB/T > APA > IEEE > 形态推断）

## 测试与验证

- 本地回归：公开 arXiv 论文（16 页，38 条印刷编号文献）与合成稿件+文献库两个 mock 案例，`apply`+`validate` 通过；详见 `references/local-test-run.md`
- A/B 对照（裸 PyMuPDF vs 本 Skill）见 `references/ab-comparison.md`
- 提交前跑 `python3 ~/.claude/skills/bohrium-competition/scripts/check_skill_package.py <skill-dir>`

## 适用范围与限制

见 `SKILL.md`「限制」与 `references/limitations.md`。要点：字段解析与切分是启发式（带 confidence）；不联网核验 DOI 真实性；扫描件无 OCR 时如实标记。

## 维护信息

- 版本：1.0.0（脚本内 `TOOL_VERSION`）
- 失败模式清单：`characterization.json`
- 维护方式：新增样式在 `scripts/styles.py` 中实现并在 `references/` 补样式说明；新增检查项在 `citation_analyzer.check_consistency` 中添加并保持 evidence 字段完整
