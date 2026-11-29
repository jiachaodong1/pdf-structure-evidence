---
name: citation-reference-manager
description: 参考文献与引用管理 Skill（v2，确定性自动填充）。从 PDF / TXT / Markdown / DOCX 稿件与 BibTeX / RIS / EndNote(.enw/.xml) / PubMed(.nbib) / RefWorks(CNKI) / CSV / 纯文本文献库提取正文引用与条目，按 APA 7、GB/T 7714-2015、IEEE 格式化，按可解释判据去重，检测缺失、重复、编号缺口、首次出现乱序、样式混用、字段缺口与 DOI 格式问题，自动生成 formatted_references / citation_issues / citation_map / in_text_citations / dedup_report / style_used / manuscript / verification_notes / deduplication_decision 等契约字段，并输出带 page+block_id+quote 或 source_file+raw 证据的可编辑稿件与文献表。Use when the task involves citation insertion/consistency, reference numbering and renumbering, bibliography deduplication, format conversion (BibTeX/RIS/EndNote/CNKI/PDF reference lists to APA/GB-T 7714/IEEE), source verification, or manuscript-reference consistency checking.
---

# 参考文献与引用管理（v2：契约字段确定性自动填充）

## 什么时候用

任务涉及以下任意一项时使用本 Skill：

- 从稿件（PDF / .txt / .md / .docx）提取**正文引用**（`[n]` 顺序编码、`(Author, Year)` 著者-出版年、叙述式 `Smith (2020)`、上标数字）与**文献表条目**
- 文献库解析：BibTeX、RIS、EndNote（.enw/.xml）、PubMed（.nbib）、RefWorks/CNKI 标签式导出、CSV/TSV、纯文本文献表、PDF 参考文献区，以及 case.json 内联的稿件/文献库
- 按目标样式格式化：APA 7th、GB/T 7714-2015（顺序编码制）、IEEE
- 文献去重：同 DOI、同标题、预印本与正式版、中英文题名、不同数据库导出的重复条目归并（可解释判据）
- 编号更新：按首次出现顺序重排数字制编号，给出 old→new 映射，并生成更新编号的稿件
- 引用样式转换：数字制 ↔ 著者-出版年（保守替换，无法解析的标记保留并如实计数）
- 一致性检查：缺失引用、未引用条目、编号缺口、首次出现乱序、样式混用、字段缺口、DOI 格式问题
- 需要逐条给出原文依据的引用管理任务（page + block_id + quote，或 source_file + raw）

不适用：无文本层且无 OCR 环境的扫描件（如实标记，不猜字）；需要联网核验 DOI 真实性的任务（本 Skill 不联网，只做格式与内部一致性检查，并在 `verification_notes` 明确说明）。

## 核心保证：契约字段自动填满

v2 与 v1 的关键差异：**不再把格式化文献表、问题清单、引用映射等核心字段留给 Agent 补答**。运行一次 `run_case.py` 即确定性生成：

| 契约字段（含常见别名） | 自动来源 | 是否需要 Agent 补答 |
|---|---|---|
| `formatted_references`（bibliography_formatted / reference_list_formatted / 格式化文献表…） | 解析条目 + 目标样式格式化 | 否 |
| `citation_issues`（consistency_problems / citation_problems / 问题清单…） | 一致性检查器 | 否 |
| `citation_map`（claim_source_map / citation_mapping / 引用映射…） | 正文标记 ↔ 条目双向映射 | 否 |
| `in_text_citations`（intext_markers / citation_markers / 正文引用…） | 正文引用提取器 | 否 |
| `dedup_report`（duplicate_merge_report / merge_report / 去重报告…） | 去重判据与合并依据 | 否 |
| `style_used`（reference_format / citation_style / 目标样式…） | 案例/题面检测 + 形态推断 | 否 |
| `manuscript`（edited_manuscript / revised_manuscript / 可编辑稿件…） | 注释版/转换版/重编号版 Markdown | 否 |
| `verification_notes`（doi_check_notes / 核验说明…） | 离线 DOI/字段完整性检查 | 否（并明确“未联网”） |
| `deduplication_decision`（merge_decision / 去重决策…） | 合并组与人工复核候选的决策说明 | 否 |
| `renumbering_proposal`（numbering_updates / 编号更新…） | old→new 编号映射 | 否（无变化时为空） |
| `sources` / `uncertainty` / `change_log` / `data_gaps` / `manual_review_items` | 输入来源、解析警告、修改记录、缺口与人工复核项 | 否 |
| 真正与材料无关的字段（如 `reviewer_comments`） | 无法从材料推导 | 是（唯一 pending 情形） |

契约字段名不必与上表完全一致：`contract.py` 先做别名匹配，再做关键词模糊映射（例如 `bibliography_formatted`、`claim_source_map`、`doi_check_notes` 都能落到标准字段）。只有确实无法从输入材料推导的字段才会进入 `pending_fields` 并生成补答模板。

**不编造**：解析不到条目时 `formatted_references` 为空列表，并在 `data_gaps`/`uncertainty` 写明缺口；不为了让字段非空而虚构文献、DOI 或元数据。

## 运行环境

- Python 3.8+；解析 PDF 需要 PyMuPDF（`import pymupdf`，旧版 `import fitz`）
- 纯标准库实现 BibTeX/RIS/EndNote/PubMed/文本解析、样式格式化与引用分析
- 不联网、不安装依赖；缺少 PyMuPDF 时 PDF 解析失败会写入 `data_gaps`，其余材料仍继续处理

评测环境 Skill 安装在 `/skills/weekly-skill`。用以下方式兼容本地与评测环境：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单（PDF/.txt/.md/.docx/.bib/.ris/.enw/.nbib/.csv/.xml）、`output_contract`、可选 `citation_style`/`target_style`；也支持在 case.json 内联 `manuscript_text`、`bibliography_bibtex`、`references` 列表
- `/input/task.md`：题面与任务要求

**输出（`/app/output`）**

- `result.json`：`case_id` + 契约全部字段 + `evidence` + `status` + `pending_fields` + `uncertainty` + `sources`（含 SHA-256）+ `change_log`
- `manuscript.md`：主交付可编辑稿件（按优先级为 converted / renumbered / annotated 版本）
- `manuscript_annotated.md`：原文 + 每条引用后的核对注释
- `manuscript_renumbered.md`：数字制编号已更新（存在重编号映射时）
- `manuscript_converted.md`：正文引用样式已转换（数字制 ↔ 著者-出版年时）
- `bibliography.md` / `bibliography.json`：按目标样式格式化的文献表与结构化快照
- `citation_report.md`：问题清单、格式化文献表、重编号提案、离线核验说明
- `verification_report.md`：离线核验与去重决策

**中间产物（可复查）**

- `/app/work/parses/<name>.parse.json`：PDF/文本稿件的块级解析（含 page/block_id）
- `/app/work/citations/<name>.citations.json`：完整引用分析报告
- `/app/work/case_brief.md`：运行简报（自动填充统计、缺口、pending）
- `/app/work/answers.template.json`：仅当存在 pending 字段时生成

## 快速开始（评测环境照做）

### 第 1 步：运行确定性入口

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会完成：材料发现与分类（含 .csv） → PDF/文献库解析 → 正文引用提取 → 样式检测 → 去重 → 编号/排序 → 格式化 → 一致性检查 → 离线核验 → 生成全部产物与 `result.json`。

### 第 2 步：自检（必须）

```bash
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

`validate` 返回 `"ok": true` 才算通过。它会检查：契约字段完整性、占位符、status、引用索引一致性、evidence 的 block_id 是否存在、quote 是否能在 block 原文 / 文献表 / 原始 BibTeX/RIS/稿件文件中回查。

### 第 3 步：只有 pending 非空时才补答

```bash
python3 - <<'PY'
import json
r=json.load(open('/app/output/result.json'))
print('pending:', r.get('pending_fields'))
PY
```

若 `pending_fields` 非空，按 `/app/work/answers.template.json` 填写，然后：

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

确实无法回答时保持 `status=partial`/`undetermined`，在 `uncertainty` 写明原因，不要编造。

## 工作流程与判定规则

### 1) 材料发现与分类

- PDF、`.txt/.md`、`.docx`、`.bib/.ris/.enw/.nbib/.csv/.xml` 自动发现；case.json 内联稿件/文献库也会收集（跳过 `output_contract` 子树）
- `.txt/.md` 按编号行、年份/DOI 密度、正文引用密度区分“稿件”与“文献表”；RefWorks（`RT`/`T1` 行）自动识别；`.csv` 按表头映射（title/authors/journal/year/volume/issue/pages/doi）
- 稿件与 PDF 文本相似度高（≥0.35）时用 PDF 的 page+block 证据；相似度低时 PDF 视为来源文档，**不把来源论文的正文引用混入稿件**
- 无独立文献库时，依次回退到稿件 References 段、PDF 自带文献表

### 2) 样式判定（避免题面泛泛列举导致误判）

优先级：case.json 的结构化样式字段 → 题面“目标样式/转换为/按…”表达 → 题面只出现一种样式 → 正文引用形态 + 文献表特征推断（中文/`[J]`/大写姓 → GB/T；著者-年 → APA；纯数字 → IEEE）。题面同时列举 GB/T 与 APA 时**不**据此判定，交给材料形态推断。

### 3) 去重判据（可解释、保守）

| 判据 | 置信 | 说明 |
|---|---|---|
| `doi_equal` | 1.00 | DOI 归一化后相同 |
| `title_equal` | 0.95 | 标题归一化后相同且长度≥12 |
| `author_year_volume_pages` | 0.90 | 第一作者姓+年+卷+页相同 |
| `cross_language_volume_pages` | 0.85 | 年+卷+页相同且一条中文题名、一条英文题名 |
| `author_year_title_similar` | 0.70 | 第一作者姓+年相同且标题词元 Jaccard≥0.8 |

保留字段最完整的条目；被合并条目的印刷编号会作为别名映射到保留条目（正文 `[36]` 可映射到保留条目 `[25]`）。Jaccard 0.6–0.8 的疑似重复只列入 `review_candidates`，不自动合并。

### 4) 编号与排序

- PDF 印刷编号：保留原编号（权威），仅把被合并编号映射到保留条目；编号缺口单独报告
- 文献库无印刷编号：按正文首次出现顺序重排，未引用条目按原顺序追加，生成 `renumbering_proposal`
- APA：按第一作者字母序；同年同作者按文献表顺序加 a/b 后缀；同姓同年不同作者改用名首字母消歧
- ACL/ACM 字母序数字制文献表：保持字母序，不强行改成首次出现顺序

### 5) 一致性检查（`citation_issues`）

`missing_reference`（错误）、`duplicate_reference`（警告）、`uncited_reference`（警告）、`numbering_gap`（错误）、`first_use_out_of_order`（警告）、`mixed_citation_styles`（警告）、`target_style_mismatch`（警告）、`incomplete_entry`（警告，字段缺口汇总）、`doi_format_invalid`（警告）、`year_suffix_ambiguity` / `year_suffix_required`、`superscript_uncertain`、`citation_at_paragraph_end`、`numbering_after_dedup`。

### 6) 离线核验（诚实边界）

`verification` 与 `verification_notes` 只做：DOI 字符串格式、条目字段完整性、重复 DOI、去重合并统计。**不联网核验 DOI 真实性、数据库元数据或正文论断与文献主题的语义匹配**，并在 `verification_notes` 明确写明。

## 与题目四个问题的对应

| 题目关注 | 本 Skill 的能力 | 输出位置 |
|---|---|---|
| 挂得对 | 每条引用定位到句子（quote）+ page/block_id；标记段落末尾/图表注附近的集中引用 | `in_text_citations[].sentence`、`citation_at_paragraph_end` |
| 编得顺 | 编号缺口、首次出现乱序、样式混用；old→new 重编号提案；直接生成 `manuscript_renumbered.md` | `citation_issues`、`renumbering_proposal` |
| 收得净 | 五级去重判据、合并依据与置信度、人工复核候选；中英文题名/预印本/数据库导出差异 | `dedup_report`、`duplicate_reference` |
| 对得上 | 正文 ↔ 文献表双向映射；缺失、未引用、同名同年歧义；字段缺口与 DOI 格式；离线核验说明 | `citation_map`、`citation_issues`、`verification_notes` |

## 证据与诚实性规则

1. 每条关键结论给 `page` + `block_id` + `quote`；BibTeX/RIS/EndNote 条目给 `source_file` + 真实 `raw` 原文
2. `validate` 会检查 quote 是否真的出现在对应 block、文献表原文或原始文件中
3. 条目字段解析是启发式：`formatted_references[].confidence` 标明作者/标题/期刊可信度；不确定处写入 `uncertainty`
4. 上标数字引用置信度 0.5，必然给出 `superscript_uncertain`
5. 扫描页/低文本页保留标记，不猜文字
6. 示例输出必须标注“示例”，不得冒充正式案例结果
7. `sources` 保留输入文件 SHA-256；不联网核验 DOI，只报告“DOI 存在但未验证真实性”

## 异常处理与降级

| 情况 | 处置 |
|---|---|
| 缺少 PyMuPDF / PDF 解析失败 | 写入 `data_gaps`，继续处理文本/文献库；不中断 |
| 加密/扫描/低文本 PDF | 标记 `low_text_pages`，保留可解析部分，不猜字 |
| 文献库字段缺失 | `incomplete_entry` 汇总缺口；缺失 DOI 不补造 |
| DOI 格式非法 | 保留 `doi_declared` 供核对，不进入格式化 DOI；`doi_format_invalid` 提示 |
| 条目歧义（同名同年） | 文献表加 a/b 后缀；正文用名首字母消歧；报告 `year_suffix_*` |
| 引用标记无法解析 | 转换时保留原文，`conversion.stats.skipped` 计数并写入 `data_gaps` |
| 多份稿件/来源 PDF | 取最长稿件为主；低相似度 PDF 按来源文档处理，不污染引用字段 |
| 契约字段无法推导 | `pending_fields` + `answers.template.json`；`status=partial`，不编造 |

## 样式支持（已实现子集）

- **APA 7th**：`Surname, F. M., …, & Surname, F. M. (Year). Title. *Journal*, *V*(I), P–P. https://doi.org/DOI`；期刊/会议/书/预印本分别处理；同年同作者 a/b 后缀
- **GB/T 7714-2015 顺序编码制**：`SMITH J, DOE J. Title[J]. *Journal*, Year, V(I): P–P. DOI: DOI.`；类型标识 [J]/[C]/[M]/[D]/[R]/[EB/OL]/[Z]；≤3 人全著录，>3 人前 3 人加 `et al`
- **IEEE**：`F. M. Surname, "Title," *Journal*, vol. V, no. I, pp. P–P, Year, doi: DOI.`；书/预印本单独处理

规则细节与已知边界见 `references/style-*.md`、`references/limitations.md`。

## 最小示例（示例，不是正式案例结果）

输入（节选，完整见 `examples/`）：

```json
{
  "case_id": "example-001",
  "input_files": ["example-manuscript.md", "example-refs.bib"],
  "citation_style": "GB/T 7714-2015",
  "output_contract": {
    "formatted_references": "按目标样式格式化的文献表",
    "citation_issues": "一致性问题",
    "citation_map": "引用映射",
    "manuscript": "可编辑稿件"
  }
}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input examples/example-input --output /tmp/out --work /tmp/work
```

示意输出（`result.json` 节选，已标注为示例）：

```json
{
  "case_id": "example-001",
  "style_used": "GB/T 7714-2015 顺序编码制",
  "formatted_references": [
    {"index": 1, "style": "gbt7714",
     "formatted": "SMITH J, DOE J. A Study of Citation Networks[J]. *Journal of Citation Science*, 2020, 12(3): 100–110. DOI: 10.1000/xyz123.",
     "doi": "10.1000/xyz123", "page": null, "block_id": null,
     "source": "bibtex", "source_file": "example-refs.bib", "status": "ok"}
  ],
  "citation_issues": [
    {"id": "iss-01", "type": "missing_reference", "severity": "error",
     "page": 1, "block_id": "ms-p1-b3",
     "quote": "A missing reference [5] illustrates the failure mode.",
     "detail": "正文引用 [5]，但文献表中找不到对应条目（共 3 条）"}
  ],
  "status": "success",
  "pending_fields": []
}
```

示例文件故意包含重复条目、缺失引用与缺 DOI 条目，用于展示判据与问题类型；不要把它当作正式案例答案。

## 自检清单

- [ ] `result.json` 能被 `json.load` 解析，`case_id` 与 `case.json` 一致
- [ ] `output_contract` 字段全部存在且非空（或已写明无法判断）
- [ ] `evidence` 的 `block_id` 能在 parse.json 中找到，quote 可回查
- [ ] `status` 与 `pending_fields` 一致；无 `__FILL__`/`TODO` 占位符
- [ ] 样式与 task.md/case.json 声明一致；字母序文献表没有重编号提案
- [ ] `uncertainty` 包含解析警告、低文本页、上标推断与“DOI 未联网核验”
- [ ] 没有把示例或预置答案写成正式案例结果

## 文件说明

- `scripts/run_case.py`：运行时入口（材料发现 + 解析 + 分析 + 产物 + result.json）
- `scripts/citation_analyzer.py`：引用提取、文献库解析、去重、编号、一致性、离线核验、样式转换
- `scripts/styles.py`：APA 7 / GB/T 7714-2015 / IEEE 格式化器
- `scripts/contract.py`：契约发现、别名/模糊映射、自动填充、补丁合并、校验
- `scripts/pdf_structure.py`：PDF 结构化解析（块/阅读顺序/表格/图注/参考文献/上标/印刷编号）
- `scripts/query.py`：按页/章节/关键词/block/引用报告检索
- `scripts/selftest.py`：安装自检（合成稿件 + BibTeX，跑通并校验）
- `references/output-schema.md`：字段与输出说明
- `references/style-*.md`：三种样式的规则与已实现子集
- `references/format-mapping.md`：文献库格式 → 内部字段 → 目标样式映射
- `references/limitations.md`：失败模式、边界与人工复核点
- `references/local-validation.md`：公开材料上的本地实测记录（非官方 Benchmark）
- `references/rubric-coverage.md`：评分维度与能力/证据对照
- `examples/`：最小示例（示例数据）
