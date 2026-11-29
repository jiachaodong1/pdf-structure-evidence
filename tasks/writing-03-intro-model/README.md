# intro-related-work-model-first（v3）

学术论文「引言 + 相关工作」写作 Skill。**model-first**：脚本只解析材料、抽取证据、
生成字段要求与校验；正文由 Harness 模型在 `answers.json` 中真实写作。
v1 官方评分 62；v3 的目标是让模型写得出、写得实、每条引用可回查，而不是用规则拼草稿。

## 适用

- 写 Introduction / Related Work：背景、具体问题、研究空白、贡献；
- 按方法路线分组比较，点名最接近工作与差异；
- 由已引文献推出研究空白，并对应本文方法/结果/图表；
- 补引用、核对引用元数据、检查论断—引用—证据。
- 输入：论文 PDF、摘要、大纲、事实底稿、笔记、BibTeX/RIS/JSON 文献库。
- 语言：中英文；引用样式：IEEE、APA 7、GB/T 7714-2015（已实现子集）。

## 依赖

- Python 3.8+（标准库即可处理 Markdown/TXT/LaTeX/docx/BibTeX/RIS/JSON）。
- PDF：PyMuPDF（`pip install pymupdf`）优先；缺失时自动用 `pdftotext -layout` 兜底。
- 扫描件 OCR：Tesseract（可选，`--ocr auto`）。
- 不联网、不安装依赖、不读取作者个人文件。

## 安装

把本目录放到 Agent 可访问的位置，例如 `/skills/weekly-skill`：

```bash
export SKILL_DIR=/skills/weekly-skill
python3 "$SKILL_DIR/scripts/run_case.py" --help
```

Skill 资源限制：≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB、无符号链接。

## 五步用法

```bash
# 1. 取证（不写正文）
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work

# 2. 读字段指南
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/evidence_pack.json --summary
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/evidence_pack.json --field introduction

# 3. 模型写作 answers.json（复制 skeleton，把 null 改成成稿）
cp /app/work/answers.skeleton.json /app/work/answers.json

# 4. 合并 + 成稿
python3 "$SKILL_DIR/scripts/contract.py" apply --result /app/output/result.json \
  --patch /app/work/answers.json --case /input/case.json --work /app/work
python3 "$SKILL_DIR/scripts/compose.py" --result /app/output/result.json \
  --case /input/case.json --work /app/work --output /app/output

# 5. 校验（ok=true 才算完成）
python3 "$SKILL_DIR/scripts/contract.py" validate --result /app/output/result.json \
  --case /input/case.json --work /app/work --out /app/output/validation.json
```

## 输入 / 输出

输入：`/input/case.json`（`case_id`、任务、材料、`output_contract`）、`/input/task.md`、
材料文件（PDF/MD/TXT/TeX/DOCX/BIB/RIS/JSON）。

输出：`/app/output/result.json`（契约字段 + claim_ledger + evidence + citations +
bibliography + status/pending/uncertainty/sources/change_log）、
`introduction.md`、`related_work.md`、`references.md`、`manuscript_section.md`、
`writing_report.md`、`validation.json`。

中间产物：`/app/work/evidence_pack.json`（逐字段证据）、
`answers.template.json`（要求/证据/大纲/清单，value=null）、
`answers.skeleton.json`（短骨架）、`writing_pack.json`、`case_brief.md`。

## 字段

必写：契约语义字段 + `claim_ledger` + `evidence`。
建议：`research_gap`、`contributions`、`related_work_groups`、`contribution_map`、
`gap_derivation`。
可选：`background`、`comparison_matrix`、`timeline`。
`citations`/`bibliography` 由 `compose.py` 从正文引用派生。

详细 schema 见 `references/output-schema.md`。

## 示例（示例，不是正式案例结果）

- `examples/example-case.json`：合成案例输入（PageCode 为虚构论文）。
- `examples/example-answers-mock.json`：模拟模型写作的 answers（示例）。
- `examples/example-output.json`：apply/compose/validate 后的 result 节选（示例）。
- `tests/fixtures/mock_case/`：可复现的 mock 输入。
- `tests/fixtures/public_1706_answers.json`：公开 arXiv:1706.03762 的示例 answers。

## 测试

```bash
python3 -B tests/run_local_test.py
python3 -B tests/run_public_paper_test.py --pdf /path/to/1706.03762.pdf
python3 -B tests/check_package.py
```

实际测试记录见 `references/local-test-run.md`。测试不联网；公开 PDF 需自备。

## 文件结构

```
SKILL.md                      技能入口（model-first 流程与硬约束）
README.md                     本文件
scripts/run_case.py           摄取 + 证据包 + pending 草稿 + 模板/骨架
scripts/evidence_pack.py      逐字段证据与写作要求（核心）
scripts/contract.py           契约发现 + apply + validate
scripts/compose.py            引用归一化 + 正文/文献表/核对报告
scripts/query.py              证据包/写作包检索
scripts/ingest.py             材料与文献库解析
scripts/pack_builder.py       事实抽取、分组候选、覆盖统计
scripts/pdf_structure.py      PDF 结构（复用）
scripts/citation_analyzer.py  引用分析（复用）
scripts/styles.py             引用样式（复用）
references/                   方法、协议、字段、限制与测试记录
examples/                     示例输入/示例 answers/示例输出（均标注示例）
tests/                        回归测试、公开 PDF 测试、包自检与 fixtures
```

## 范围与限制

- 不联网；DOI/文献存在性不能在线核验。
- PDF/参考文献解析是启发式，元数据可能不完整；`uncertainty` 会标出。
- 分组候选是启发式，模型必须按材料重新判断。
- validate 只查形式与可追溯性，不判断学术质量。
- 详见 `references/limitations.md`。

## 维护

- 方法规则更新：`references/writing-method.md`（新增公开论文归纳时更新）。
- 字段/校验变更：`scripts/evidence_pack.py`、`scripts/contract.py`，
  同步更新 `references/output-schema.md` 与 `SKILL.md`。
- 测试基线：每次修改后运行 `tests/run_local_test.py` 与 `tests/check_package.py`；
  有公开 PDF 时运行 `tests/run_public_paper_test.py`。
- 版本：`characterization.json` 记录版本、依赖与测试状态。

## License / 来源

本 Skill 的脚本复用自同仓库 v1/v2 的 PDF 结构、引用分析与样式模块；
方法归纳来自 5 篇公开 arXiv 论文（见 `references/writing-method.md`）。
示例中的文献元数据来自公开文献条目，合成案例的论文与数字为虚构测试值。
