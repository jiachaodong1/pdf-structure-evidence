---
name: intro-related-work-writer
description: 学术论文「引言 + 相关工作」写作 Skill：从论文材料、摘要、大纲、笔记与真实文献库构建证据包，按问题/方法/数据与评价路线分组比较，由已引文献推出研究空白，把贡献逐条对齐到方法/结果/图表，并用 claim-evidence-citation 账本保证每条关键论断可回查。支持 PDF/Markdown/TXT/LaTeX/docx/BibTeX/RIS/JSON 材料，APA 7、GB/T 7714-2015、IEEE 引用样式，契约驱动输出与校验。Use when writing, revising, or auditing an Introduction and Related Work section, organizing literature by method route, deriving a research gap, or binding claims and contributions to citations and page-level evidence.
---

# 引言与相关工作写作（证据驱动、契约交付）

## 什么时候用

任务涉及以下任意一项时使用：

- 为论文写 **Introduction / 引言**：研究背景、具体问题、研究空白、方法与贡献
- 写 **Related Work / 相关工作 / 文献综述**：按问题、方法路线、数据与评价方式分组比较
- 从已引文献的共同限制、未覆盖场景或冲突结论推导 **research gap**
- 把方法、实验与结论压缩为可核对的 **贡献条目**，并对齐图表/结果
- 补引用、核对引用元数据、检查“论断—引用—证据”是否一一对应
- 输入是论文 PDF、摘要、大纲、事实底稿、笔记、BibTeX/RIS/JSON 文献库中的任意组合

不适用：纯文学/营销写作；没有材料却要求“编一段领域综述”；需要联网核验 DOI 真实性的任务（本 Skill 不联网，只做内部一致性与格式检查）。

## 核心方法：四个账本 + 一个引用闭环

本 Skill 不替 Agent 决定学术观点，而是把写作拆成可复核的账本：

| 账本 | 解决的问题 | 产物 |
|------|-----------|------|
| 背景—问题链 | 背景是否指向真实脉络与具体未解决问题，而不是“近年来广受关注” | `source_facts`（background/problem/gap） |
| 分组—比较矩阵 | 相关工作是否按路线分组、在同一维度比较取舍 | `related_work_groups`、`comparison_matrix` |
| 空白推导 | 空白是否由已引文献的缺口推出，本文如何填补 | `gaps`、`gap_derivation` |
| 贡献—证据对照 | 每条贡献能否找到方法/结果/图表锚点 | `contributions`、`contribution_map` |
| 论断—引用—证据 | 每条关键论断是否有引用或证据、是否标注作者判断 | `claim_ledger`、`evidence`、`citations` |

脚本负责确定性部分：材料摄取、块级定位、文献解析、路线聚类、引用对账、数字/quote 校验、成稿导出。Agent 负责需要判断的部分：取舍文献、写出论证链、比较各工作取舍、表述贡献边界。

## 必须执行（否则结果会停在 partial）

1. 先运行 `run_case.py`，不要跳过确定性摄取。
2. 读 `/app/work/case_brief.md` 和 `/app/work/writing_pack.json`。`pending_fields` 非空时，**逐字段回答，不能留空**；模板在 `/app/work/answers.template.json`。
3. 写作时只用文献库中的条目；正文引用用 `[@bibkey]`（推荐）或 `[n]`；compose 会统一为目标样式。
4. 每条关键论断写入 `claim_ledger`，至少给 `citation_keys` 或 `evidence`；作者判断必须显式写“we argue/我们判断”并标 `status=author_judgment`。
5. `apply` 后运行 `compose`，再运行 `validate`；`validate.ok=true` 才算完成。
6. 确实无法判断时，字段写 `null` 或留空，`status` 用 `partial`/`undetermined`，在 `uncertainty` 写明原因；不要编造文献、数字或结果。

## 运行环境

- Python 3.8+；仅标准库即可处理 Markdown/TXT/LaTeX/docx/BibTeX/RIS/JSON。
- PDF 输入需要 PyMuPDF（`import pymupdf`，旧版 `import fitz`）；缺失时自动尝试 `pdftotext -layout` 纯文本兜底，并如实标注版式/表格/图表不可用。
- 扫描页 OCR 需 Tesseract；默认 `--ocr off` 以节省时间，扫描件用 `--ocr auto`。
- 不联网、不安装依赖。

评测环境 Skill 安装在 `/skills/weekly-skill`，用以下方式兼容本地与评测环境：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：`case_id`、任务、材料清单、可选 `language`/`citation_style`/`audience`、`output_contract`
- `/input/task.md`：题面与写作要求
- 材料：PDF、`.md/.txt/.tex/.docx`、`.bib/.ris`、JSON 文献库、大纲/事实底稿/笔记
- 材料可能在 `case.json` 的 `input_files`/`materials` 中声明，也可能直接放在 `/input`

**输出（`/app/output`）**

- `result.json`：必须含
  - `case_id`
  - `output_contract` 的全部字段（字段名不改）
  - `claim_ledger`、`evidence`、`citations`（通用交付）
  - `status`：`success` / `partial` / `undetermined` / `refused` / `failed`
  - `pending_fields`、`uncertainty`、`sources`（含 SHA-256）、`change_log`
- `introduction.md`、`related_work.md`、`manuscript_section.md`：可编辑正文
- `references.md`：按目标样式格式化、只列实际引用的文献表
- `writing_report.md`：分组、空白推导、贡献对照、证据账本、缺口与复核入口
- `validation.json`：`contract.py validate` 的完整报告

**中间产物（可复查，不必提交）**

- `/app/work/writing_pack.json`：证据包（块、事实、文献、分组、上下文）
- `/app/work/parses/<name>.parse.json`：PDF 完整结构（含 page/block/bbox）
- `/app/work/case_brief.md`、`answers.template.json`、`contract_fields.json`

## 工作流程

### 第 1 步：摄取与证据包（确定性）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
# 扫描件：加 --ocr auto；超长 PDF：加 --max-pages 40
```

脚本会：

1. 发现 `case.json`/`task.md` 与全部材料，按文件名/内容分类（论文、摘要、大纲、笔记、文献库）
2. 解析 PDF（阅读顺序、章节、表格、图注、参考文献、页码/block_id）；文本材料切块并保留 section/行号
3. 解析 BibTeX/RIS/JSON/PDF 参考文献区，规范化作者、年份、标题、来源、DOI，去重并生成稳定 `bibkey`
4. 抽取 source facts：背景、问题、空白、方法、结果、贡献、局限；解析正文引用并映射到条目
5. 生成相关工作分组：优先沿用论文 Related Work 小节（保留原作者的路线划分），不足部分按题名路线聚类
6. 生成 `result.json` 草稿、`case_brief.md`、`answers.template.json`

### 第 2 步：读简报，决定写作方案

```bash
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/writing_pack.json --summary
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/writing_pack.json --kind gap --limit 12
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/writing_pack.json --groups
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/writing_pack.json --bibkey <key>
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/writing_pack.json --grep "关键词" --limit 8
```

写作方案至少回答：

- 领域脉络是什么？为什么这个具体问题现在值得做（技术约束/失败模式，而不是“很重要”）？
- 相关工作分成哪 2–5 条路线？每条路线的比较维度是什么？
- 空白由哪些已引工作的共同限制推出？本文哪一条贡献对应这个空白？
- 每条贡献对应哪个方法/结果/图表锚点？适用范围与不适用范围是什么？

### 第 3 步：填写补答文件

从模板复制后填写 `/app/work/answers.json`，键名与契约完全一致：

```json
{
  "introduction": "…… [@key1] ……",
  "related_work": "…… [@key2] ……",
  "research_gap": "……",
  "gap_derivation": [{"gap": "……", "supporting_works": ["key1"], "common_limitation": "……", "how_addressed": "……"}],
  "contributions": [{"text": "……", "anchor": "result/figure/table id"}],
  "related_work_groups": [{"group": "……", "dimension": "……", "members": ["key1"], "what_they_do": "……", "limitations": "……", "relation_to_this_work": "……"}],
  "contribution_map": [{"contribution": "……", "method_or_result_anchor": "……", "anchor_quote": "……", "status": "verified"}],
  "claim_ledger": [{"claim": "……", "kind": "gap", "citation_keys": ["key1"], "evidence": [{"page": 2, "block_id": "p2-b7", "quote": "原文……"}], "status": "supported"}],
  "evidence": [{"field": "introduction", "page": 2, "block_id": "p2-b7", "quote": "原文……"}]
}
```

只写文献库中存在的 `bibkey`。`quote` 必须从材料原文/文献条目复制；`compose` 会归一化引用标记，`validate` 会检查 quote 是否可回查。

### 第 4 步：合并、成稿、校验

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json --work /app/work

python3 "$SKILL_DIR/scripts/compose.py" \
  --result /app/output/result.json --case /input/case.json \
  --work /app/work --output /app/output

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json \
  --work /app/work --out /app/output/validation.json
```

`validate` 返回 `ok: true` 才算完成。若报 `unresolved_citation`，说明用了文献库外的 key 或编号；若报 `quote_not_found`，说明证据句在材料中找不到——只能改证据或删掉该论断，不能改 quote 去“凑”。

### 第 5 步：降级与保存

- 预算不足时，先保证 `introduction`、`related_work`、`claim_ledger` 三件套，再补 `contribution_map` 与分组细节
- `run_case.py` 已提前写入草稿，任何时刻中断都保留部分结果
- 材料缺失/扫描无 OCR/文献库为空：如实写入 `uncertainty`，`status=partial`，不猜文献或数字

## 写作规则（对应题目四问）

### 1. 立得住：背景 → 具体问题 → 为什么现在

推荐结构（4–6 段）：

1. **领域事实**：谁在用什么、做到什么程度（引 1–2 条代表工作）
2. **具体失败模式**：在什么输入/任务/约束下失效，造成什么可观测后果
3. **为什么现在**：新模型/新数据/新工具让这个问题可解，但还缺什么
4. **本文思路**：一句可复述的核心主张，不夸大适用范围
5. **贡献清单**：3–4 条，每条可回到方法/结果/图表

避免：

- “近年来，X 受到广泛关注/具有重要意义”式空转
- 用“首个/最优/全面”但没有对照或范围限定
- 背景段没有引用，或引用只挂在段末不与具体论断对应

### 2. 分得清：按路线分组、同维度比较

每条路线写成一个“比较单元”：

- **问题设定**：这类方法解决什么、假设什么
- **方法路线**：代表工作与关键机制（2–4 条，引全）
- **结论/适用条件**：在什么数据、评价方式、约束下有效
- **局限**：共同限制或相互冲突之处（这是空白的来源）
- **与本文关系**：本文继承什么、改变什么、不比较什么

禁止按时间逐篇罗列“X 提出…Y 提出…”。同一维度上的取舍要写出来（如“精度 vs 可验证性”“整页覆盖 vs 元素保真”）。

### 3. 说得实：空白由文献推出

空白推导链：

```
已引工作的共同限制/未覆盖场景/冲突结论
  → 仍未解决的具体问题
  → 本文的表示/方法/数据/评价如何对应
  → 适用范围与不适用范围
```

`gap_derivation` 每条至少给 `supporting_works`（真实 key）与 `how_addressed`（对应贡献 id）。没有文献支撑的空白必须标为作者判断，不能伪装成“已有研究证明”。

### 4. 对得上：贡献逐条锚定

每条贡献写清：

- 做了什么（方法/资源/协议）
- 证据在哪（结果段/表/图/定理编号或 `block_id`）
- 边界在哪（数据、语言、任务、评价指标）

`contribution_map` 的 `status` 用 `verified`（已核对）或 `candidate`（待确认）；`candidate` 会在 validate 中提示。

## 引用与证据规则

1. **只用文献库条目**：`bibkey` 必须存在于 `writing_pack.json` 的 `bibliography`；不得凭记忆新增文献。
2. **引用落在论断上**：一句话有具体事实/数字/他人结论时才挂引用；不要整段末尾堆一串编号。
3. **quote 逐字回查**：`evidence.quote` 从对应 `block_id`/文献条目复制；validate 先查指定 block，再全文回退；定位不符会给 warning。
4. **数字只写材料里的**：百分比、样本量、分数必须能在材料或证据 quote 中找到；validate 会提示未找到的数字。
5. **作者判断显式化**：`status=author_judgment`，正文用“we argue/we believe/我们判断/我们推测”，不挂虚假引用。
6. **元数据诚实**：作者/年份/来源缺失就留空并在 `uncertainty` 说明，不补造；`Unknown Author` 等原样保留。
7. **不把示例当结果**：示例与 mock 必须标注“示例”，不得写成正式案例结论。

## 输出契约的处理

- 契约键支持 `output_contract` / `outputContract` / `output_schema` / `required_outputs` / `outputs` 等；递归查找，跳过 `task` 文本
- 契约可以是字典、列表（字段名或 `{name, description}`）或 JSON 字符串
- 常见字段别名自动映射，例如 `intro`/`intro_text`/`introduction_text` → 引言，`related_literature`/`lit_review` → 相关工作，`claims` → 论断表，`references_used` → 引用列表
- 结构字段自动填（文献库、元数据、来源、统计、证据种子）；写作/判断字段留空并列入 `pending_fields`，同时生成 `answers.template.json`
- 契约自定义字段若不认识，原样保留为 pending，并在模板中给出字段说明；Agent 必须按说明补答
- 若契约要求段落数组或对象，按契约类型写（字符串/`[{text: ...}]` 均可）；compose 会按段落导出，validate 会扫描每个段落的引用
- `compose` 会把契约字段中的引用标记统一为目标样式，并回填 `citations` 与 `bibliography`

## 限制（必须如实告知）

- 文献库解析是启发式：PDF 参考文献区的作者/标题/期刊切分可能出错；`confidence` 与 `uncertainty` 会标出，需人工核对
- 路线聚类基于题名/来源词表与论文 Related Work 小节：跨学科术语可能分错组；以 Agent 的判断为准，脚本只给脚手架
- 不联网：DOI 真实性、文献是否存在、作者机构等不能在线核验；只做字符串/内部一致性检查
- 扫描件无 OCR 时无文字可提取；`pdftotext` 兜底丢失版式/表格/图表结构
- 公式只保留文本与编号，不做 LaTeX 还原；图表以题注与编号为证据，不推断图内数值
- 引用解析依赖标记形态：`[@key]`、`[n]`、`(Author, Year)`、`Author et al. (Year)`；其他自定义标记可能无法解析，需改用推荐写法
- 支持中英文材料与 APA 7 / GB/T 7714-2015 / IEEE；其他样式按纯文本保留，不强行改写
- 生成文本的学术质量取决于执行 Agent 的判断；脚本保证可追溯与一致性，不替代同行评审

## 最小示例（示例，不是正式案例结果）

输入 `/input/case.json`（示例）：

```json
{
  "case_id": "example-intro-001",
  "task": "Write Introduction and Related Work.",
  "input_files": ["paper.pdf", "outline.md", "library.bib"],
  "citation_style": "ieee",
  "output_contract": {
    "introduction": "引言",
    "related_work": "相关工作",
    "research_gap": "研究空白",
    "citations": "引用列表",
    "evidence": "证据",
    "claim_ledger": "论断表"
  }
}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

示意输出（`/app/output/result.json` 节选，已标注为示例）：

```json
{
  "case_id": "example-intro-001",
  "introduction": "…… prior systems linearize pages into Markdown [1], but …… [2].",
  "related_work": "…… **Flat parsing pipelines.** …… [1]; …… **Element-level code generation.** …… [3].",
  "research_gap": "…… none of the cited benchmarks recompiles the reconstructed page [2, 4].",
  "claim_ledger": [
    {"id": "CL1", "claim": "Flat pipelines lose table structure.", "kind": "gap",
     "citation_keys": ["example2024"], "status": "supported",
     "evidence": [{"page": 2, "block_id": "p2-b7", "quote": "示例原文句"}]}
  ],
  "citations": [{"key": "example2024", "index": 1, "authors": ["A. Example"],
                 "year": "2024", "title": "Example title", "venue": "Example venue"}],
  "status": "success",
  "uncertainty": []
}
```

完整可运行示例见 `tests/mock_case/`（合成案例，明确标注 mock）与 `examples/example-output.json`。

## 自检清单

- [ ] `result.json` 可 `json.load`，`case_id` 与 `case.json` 一致
- [ ] `output_contract` 字段全部存在且非空（确实无法判断的写 null 并在 uncertainty 说明）
- [ ] `pending_fields` 为空，或 `status` 为 partial/undetermined 且原因明确
- [ ] 引言含背景、具体问题、空白、方法、贡献五类信号，且引用落在论断上
- [ ] 相关工作按 2–5 条路线分组，每组有比较维度、做法、局限、与本文关系
- [ ] 每条空白有 supporting works；每条贡献有方法/结果/图表锚点
- [ ] `claim_ledger` 每条有引用或证据；作者判断已显式标注
- [ ] `citations` 的 key 全部在文献库；元数据（作者/年份/标题）齐全或已说明
- [ ] `evidence` quote 可回查；数字能在材料中找到
- [ ] `validation.json` 的 `ok=true`，无 unresolved_citation / quote_not_found
- [ ] 没有 `TODO`/`__FILL__` 占位符；示例已标注“示例”

## 文件说明

- `scripts/run_case.py`：案例入口（摄取 + 证据包 + 契约草稿 + 简报 + 模板）
- `scripts/ingest.py`：材料发现、PDF/文本/文献库解析、统一块与文献条目
- `scripts/pack_builder.py`：事实抽取、引用上下文、路线分组、空白/贡献候选、证据种子
- `scripts/contract.py`：契约发现、草稿、apply、validate（引用/证据/贡献/数字检查）
- `scripts/compose.py`：引用归一化、正文/文献表/核对报告导出
- `scripts/query.py`：按类型/关键词/页码/block/文献键检索写作包
- `scripts/pdf_structure.py`、`citation_analyzer.py`、`styles.py`：复用自 pdf-structure-evidence / citation-reference-manager（PDF 结构、引用分析、样式格式化）
- `references/output-schema.md`：输出字段与校验规则
- `references/writing-playbook.md`：引言与相关工作的写作模板与反模式
- `references/related-work-grouping.md`：分组维度、比较矩阵、路线词表
- `references/claim-evidence-rules.md`：论断/证据/引用规则
- `references/citation-styles.md`：APA/GB-T 7714/IEEE 规则与已实现子集
- `references/limitations.md`：失败模式与边界
- `references/ab-comparison.md`：本地单案例对照（基线稿 vs 本 Skill）
- `references/local-test-run.md`：本地测试记录与复现命令
- `tests/run_local_test.py`、`tests/mock_case/`：可复现的 mock 测试（示例）
