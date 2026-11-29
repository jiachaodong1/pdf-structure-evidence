---
name: intro-related-work-model-first
description: "学术论文「引言 + 相关工作」写作 Skill（model-first v3）：脚本只解析论文 PDF/摘要/大纲/事实底稿/笔记/真实文献库，构建逐字段 evidence pack 与写作要求，正文由 Harness 模型在 answers.json 中真实写作，再合并、导出并校验。覆盖开篇漏斗、按路线分组比较、由已引文献推出研究空白、贡献逐条锚定方法/结果/图表、claim-citation-evidence 账本。支持 PDF/Markdown/TXT/LaTeX/docx/BibTeX/RIS/JSON，IEEE/APA 7/GB-T 7714-2015。Use when writing, revising, or auditing an Introduction and Related Work section, organizing literature by method route, deriving a research gap, or binding claims and contributions to citations and page-level evidence."
---

# 引言与相关工作写作 v3（model-first：模型写作 + 证据校验）

## 0. 一句话

`run_case.py` 只做取证：解析材料、抽事实/文献/分组候选、为每个语义字段写清
**要求、写作大纲、可用证据、示例结构、自查清单**；所有语义字段保持 pending。
**Harness 模型必须在 `answers.json` 中真实写作**，脚本只负责合并与校验。
v3 不自动生成正文，也不把证据句拼成正文。

## 什么时候用

任务涉及以下任意一项：

- 为论文写 **Introduction / 引言**：背景、具体问题、研究空白、方法、贡献；
- 写 **Related Work / 相关工作**：按问题、方法路线、数据/评价分组比较；
- 从已引文献的共同限制、未覆盖场景或冲突结论推导 **research gap**；
- 把方法、实验与结论压缩为可核对的 **贡献条目**，对齐图表/结果；
- 补引用、核对引用元数据、检查“论断—引用—证据”是否一一对应；
- 输入是论文 PDF、摘要、大纲、事实底稿、笔记、BibTeX/RIS/JSON 文献库的任意组合。

不适用：

- 没有材料却要求“编一段领域综述”；
- 需要联网核验 DOI/文献真实性的任务（本 Skill 不联网）；
- 纯文学/营销写作；
- 需要替代同行评审的质量判断（validate 只查形式与可追溯性）。

## 核心原则：model-first

| 角色 | 做什么 | 不做什么 |
|------|--------|----------|
| `run_case.py` | 摄取材料、抽证据、生成字段要求/大纲/清单、写 pending 草稿 | 不生成正文、不写比较句/贡献句 |
| Harness 模型 | 读证据包，在 `answers.json` 中真实写作全部必写字段 | 不编造文献/数字/结果；不拼接证据句 |
| `contract.py apply` | 合并模型答案、重算 pending | 不替模型补写 |
| `compose.py` | 引用归一化、导出正文/文献表/核对报告 | 不改写语义 |
| `contract.py validate` | 检查字段/引用/quote/贡献/分组/数字 | 不判断学术质量 |

## 运行环境

- Python 3.8+；Markdown/TXT/LaTeX/docx/BibTeX/RIS/JSON 仅用标准库。
- PDF 需要 PyMuPDF（`import pymupdf`，旧版 `import fitz`）；缺失时自动用
  `pdftotext -layout` 纯文本兜底，并如实标注版式/表格/图表不可用。
- 扫描页 OCR 需 Tesseract；默认 `--ocr off`，扫描件用 `--ocr auto`。
- 不联网、不安装依赖。
- 评测环境 Skill 安装在 `/skills/weekly-skill`：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 快速开始（必须按顺序）

```bash
# 1. 摄取 + 证据包 + pending 草稿 + 模板/骨架（不写正文）
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work

# 2. 读简报与字段指南（不要把整个 JSON 塞进上下文）
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/evidence_pack.json --summary
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/evidence_pack.json --fields
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/evidence_pack.json --field introduction

# 3. 模型写作 answers.json（复制短骨架，把 null 改成成稿）
cp /app/work/answers.skeleton.json /app/work/answers.json
#    字段要求/证据见 /app/work/answers.template.json 或 query --field <name>

# 4. 合并模型答案
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json --work /app/work

# 5. 引用归一化 + 导出正文/文献表/核对报告
python3 "$SKILL_DIR/scripts/compose.py" \
  --result /app/output/result.json --case /input/case.json \
  --work /app/work --output /app/output

# 6. 校验（ok=true 才算完成）
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json \
  --work /app/work --out /app/output/validation.json
```

`run_case.py` 结束时 `status=partial`、`pending_fields` 非空，是**正常起点**，
不是失败。必须完成第 3–6 步。

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：`case_id`、任务、材料清单、可选 `language`/`citation_style`/`audience`、`output_contract`
- `/input/task.md`：题面与写作要求
- 材料：PDF、`.md/.txt/.tex/.docx`、`.bib/.ris`、JSON 文献库、大纲/事实底稿/笔记

**输出（`/app/output`）**

- `result.json`：`case_id`、`output_contract` 全部字段、`claim_ledger`、`evidence`、
  `citations`、`bibliography`、`evidence_report`、`status`、`pending_fields`、
  `uncertainty`、`sources`（含 SHA-256）、`change_log`
- `introduction.md`、`related_work.md`、`manuscript_section.md`
- `references.md`：按目标样式、只列实际引用
- `writing_report.md`：分组、空白推导、贡献对照、证据账本、复核项
- `validation.json`：完整校验报告

**中间产物（可复查，不必提交）**

- `/app/work/evidence_pack.json`：逐字段证据包（evidence_index + field_guides）
- `/app/work/answers.template.json`：富模板（要求/证据/大纲/示例结构/清单，value=null）
- `/app/work/answers.skeleton.json`：短骨架（字段名 + null，供模型直接填写）
- `/app/work/writing_pack.json`：原始摄取与证据抽取
- `/app/work/case_brief.md`、`contract_fields.json`、`parse_index.json`

## 模型必须写什么

`answers.template.json` 每个字段有 `_required`：

- `_required: true`：契约语义字段 + `claim_ledger` + `evidence`，**必须写，不能留空**；
- `_required: false`：`background`、`comparison_matrix`、`timeline` 等补充字段，
  建议写，空缺不阻塞；一旦写就必须有证据/引用。

最小 answers.json（示例结构，尖括号是说明不是正文）：

```json
{
  "introduction": "<4-6 段目标语言正文，引用用 [@bibkey]>",
  "related_work": "<2-5 组，每组比较维度/做法/条件/局限/与本文关系>",
  "research_gap": "<由已引工作推出的空白 + 本文对应 + 范围>",
  "contributions": [
    {"id": "C1", "text": "<做了什么 + 范围>", "anchor": "<section/block>",
     "anchor_quote": "<逐字>", "status": "verified"}
  ],
  "claim_ledger": [
    {"id": "CL1", "claim": "<关键论断>", "kind": "background",
     "citation_keys": ["<bibkey>"],
     "evidence": [{"block_id": "<id>", "quote": "<逐字>"}],
     "status": "supported", "used_in": "introduction"}
  ],
  "evidence": [
    {"field": "introduction", "block_id": "<id>", "quote": "<逐字>", "supports": "CL1"}
  ],
  "citations": [],
  "bibliography": []
}
```

完整字段与对象结构见 `references/output-schema.md`；模板中的 `_example_shape`
给出类型与字段名。

**硬约束**：

1. 必写字段不能为空；无法判断时写 `null` 并在 `uncertainty` 说明，状态保持 partial。
2. 不得编造文献、作者、年份、DOI、数字、结果、数据集；引用只用文献库 key。
3. 不得把 `evidence` 中的句子直接拼成正文；必须自己组织论证、比较与过渡。
4. 每条关键论断在 `claim_ledger` 中有 `citation_keys` 或逐字 `evidence`；
   作者判断写 `status=author_judgment` 并使用判断措辞。
5. `evidence.quote` 必须逐字来自材料或文献 raw；validate 会回查。
6. 贡献与空白都要写范围边界，不把材料未覆盖的数据/语言/任务写进贡献。
7. `citations`/`bibliography` 可留空，`compose.py` 从正文引用派生。

## 写作规则（对应题目四问）

### 1. 立得住：背景 → 具体问题 → 为什么现在

推荐 4–6 段：

1. 领域事实（1–2 条代表工作，引用紧贴事实）
2. 具体约束/失败模式（可观察后果）
3. 为什么现在可做、仍缺什么
4. 由已引工作推出的空白
5. 本文做法（一句可复述）+ 适用范围
6. 贡献概览（3–4 条，可回到方法/结果/图表）

避免：“近年来受到广泛关注”式空转；背景段无引用；无对照的“首个/最优/全面”。
详见 `references/introduction-funnel.md` 与 `references/writing-method.md`。

### 2. 分得清：按路线分组、同维度比较

每组写五件事：比较维度 → 代表工作（引全）→ 做法与结论 → 适用条件/共同局限 →
与本文关系（继承/改变/不比较）。组间至少一句同一维度上的取舍，点名最接近工作与具体差异。
禁止按时间逐篇罗列。详见 `references/related-work-grouping.md`。

### 3. 说得实：空白由文献推出

推导链：已引工作的共同限制/未覆盖场景/冲突结论 → 仍未解决的具体问题 →
本文如何对应 → 适用范围。六类缺口与伪缺口见 `references/gap-derivation.md`。
每条空白给 `supporting_works` 与 `how_addressed`，或标 `author_judgment`。

### 4. 对得上：贡献逐条锚定

每条贡献写清：做了什么、证据在哪（章节/表/图/block）、边界在哪。
`contribution_map` 的 id 与 `contributions` 一致；`anchor_quote` 逐字可回查。
详见 `references/contribution-claim-mapping.md`。

## 引用与证据规则

1. **只用文献库条目**：`bibkey` 必须存在于 `evidence_pack.json` 的 `bibliography`。
2. **引用落在论断上**：不整段末尾堆编号。
3. **quote 逐字回查**：validate 先查 block，再全文回退，最后查文献 raw。
4. **数字只写材料里的**：百分比、样本量、分数必须能在材料中找到。
5. **作者判断显式化**：`status=author_judgment`，正文用判断措辞，不挂虚假引用。
6. **元数据诚实**：缺失就留空并在 uncertainty 说明，不补造。
7. **不把示例当结果**：示例与 mock 必须标注“示例”。

详见 `references/citation-evidence-rules.md`。

## 异常处理

| 场景 | 检测 | 处置 |
|------|------|------|
| 扫描 PDF 无文字层 | `coverage` 低；证据少 | `--ocr auto`；否则 partial + uncertainty，不猜字 |
| 无 PyMuPDF | 警告“pdftotext 兜底” | 保留文本与参考文献；版式/表格不可用 |
| 文献库为空 | `review_flags` 标 citations | 不虚构引用；在 uncertainty 说明；可写无引用背景但标判断 |
| 参考文献切分错 | `citation_metadata_incomplete` | 留空 + uncertainty；不补造 |
| 无 Related Work 小节 | `groups.source=title_route` | 模型按主题重新分组，不照搬组名 |
| 组内找不到限制/关系 | 证据不足 | 补写或标作者判断；不得用空字段冒充已比较 |
| 契约自定义字段 | `pending_fields` 含未知字段 | 模板给出说明；按说明写作；无法判断写 null |
| 引用无法解析 | `unresolved_citation` | 改用文献库 key；删除或补条目 |
| quote 找不到 | `quote_not_found` | 改证据为逐字原文或删论断；绝不改 quote 去凑 |
| 数字未在材料中 | `number_not_in_source` warning | 删除或改引含数字原文 |
| 空输入/坏 PDF | run_case 不崩 | 保留空证据包 + warnings；status=partial |

## 最小示例（示例，不是正式案例结果）

输入 `case.json`（示例）：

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
    "contributions": "贡献",
    "claim_ledger": "论断表",
    "evidence": "证据"
  }
}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

示意输出（`result.json` 节选，已标注为示例）：

```json
{
  "case_id": "example-intro-001",
  "introduction": "…… prior systems linearize pages into Markdown [@example2024], but ……",
  "related_work": "**Flat parsing pipelines.** …… [@example2024]; **Element-level code generation.** …… [@example2025].",
  "research_gap": "…… none of the cited benchmarks recompiles the reconstructed page [@example2024; @example2025].",
  "status": "success",
  "pending_fields": []
}
```

完整可运行示例见 `examples/example-answers-mock.json`（合成 mock，明确标注示例）
与 `tests/fixtures/mock_case/`；公开 PDF 示例见 `tests/fixtures/public_1706_answers.json`。

## 自检清单

- [ ] `run_case.py` 已运行，`status=partial` 是正常起点
- [ ] 必写字段全部写作，`pending_fields` 为空或已说明
- [ ] 引言含背景/问题/空白/方法/贡献信号，引用落在论断上
- [ ] 相关工作 2–5 组，每组有维度、做法、条件、局限、与本文关系
- [ ] 每条空白有 supporting works 或标 author_judgment
- [ ] 每条贡献有方法/结果/图表锚点
- [ ] `claim_ledger` 每条有引用或证据
- [ ] `citations` 的 key 全部在文献库；元数据齐全或已说明
- [ ] `evidence` quote 可回查；数字能在材料中找到
- [ ] `validation.json` 的 `ok=true`，无 unresolved_citation / quote_not_found
- [ ] 没有 TODO/__FILL__ 占位符；示例已标注“示例”
- [ ] 正文不是 evidence 句子的拼接；有比较、取舍与过渡

## 文件说明

- `scripts/run_case.py`：案例入口（摄取 + 证据包 + pending 草稿 + 模板/骨架 + 简报）
- `scripts/evidence_pack.py`：逐字段证据包与写作要求/大纲/清单（v3 核心）
- `scripts/contract.py`：契约发现、结构字段填充、apply、validate
- `scripts/compose.py`：引用归一化、正文/文献表/核对报告导出
- `scripts/query.py`：按字段/类型/关键词/block/文献键/分组检索
- `scripts/ingest.py`：材料发现、PDF/文本/文献库解析、统一块与文献条目
- `scripts/pack_builder.py`：事实抽取、引用上下文、路线分组候选、覆盖统计
- `scripts/pdf_structure.py`、`citation_analyzer.py`、`styles.py`：PDF 结构、引用分析、样式
- `references/writing-method.md`：5 篇公开 arXiv 论文的引言/相关工作写法归纳
- `references/model-first-protocol.md`：v3 分工、answers 格式、pending 语义、预算降级
- `references/introduction-funnel.md`：引言五段漏斗与开篇模式
- `references/related-work-grouping.md`：分组维度、比较单元、组间收束
- `references/gap-derivation.md`：六类缺口、推导链、伪缺口
- `references/contribution-claim-mapping.md`：贡献/论断/证据对齐
- `references/citation-evidence-rules.md`：引用、quote、数字、元数据规则
- `references/output-schema.md`：输出字段与 validate 错误/警告
- `references/citation-styles.md`：APA/GB-T 7714/IEEE 规则与已实现子集
- `references/limitations.md`：能力边界、失败模式
- `references/local-test-run.md`：本地测试记录与复现命令
- `references/ab-comparison.md`：v1/v2/v3 对照
- `tests/run_local_test.py`、`tests/run_public_paper_test.py`、`tests/check_package.py`
- `tests/fixtures/mock_case/`：合成 mock 材料（PageCode 为虚构论文）
- `examples/example-answers-mock.json`：示例模型 answers（不是正式案例答案）

## 限制（必须如实告知）

- 不联网：DOI 真实性、文献存在性、作者机构不能在线核验。
- PDF/参考文献解析是启发式：标题/作者/年份切分可能不完整，`uncertainty` 会标出。
- 分组候选是启发式：模型必须按材料重新判断，不得直接照搬组名。
- validate 只查形式与可追溯性，不判断学术质量、不保证新颖性。
- 公式只保留文本与编号；图表以题注/编号为证据，不推断图内数值。
- 引用样式支持 IEEE/APA 7/GB-T 7714-2015 的已实现子集。
- v3 的写作质量取决于模型是否按协议真实写作；脚本保证取证与校验，不替代作者终审。

## v1 → v2 → v3 关键差异

| 维度 | v1（官方 62） | v2 | v3 |
|------|---------------|----|----|
| 语义字段 | 空 + pending | 规则自动拼完整草稿 | pending；模型真实写作 |
| 正文来源 | Agent | 材料逐字句 + 模板连接句 | Harness 模型 |
| 写作支撑 | 无 | 自动值摘要 | evidence pack + 富模板 + query --field |
| 核心风险 | Agent 不写就 partial | 规则句生硬 | 模型不写/写空 → 仍 partial |
| 校验 | 引用/quote/数字 | 同 v1 | 另查 gap 支持、贡献 id、分组覆盖、语义字段数 |
| 测试 | mock 人工补答 | mock 自动稿 + 公开 PDF | mock/公开 PDF 示例 answers + 空输入/无契约/缺库 |
