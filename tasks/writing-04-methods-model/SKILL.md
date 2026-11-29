---
name: methods-experimental-model-first
description: 方法与实验章节写作（model-first v4）。先由 run_case.py 摄取 PDF/配置/日志/代码/数据说明，抽取带 material+locator+quote 的事实账本，并生成 evidence_pack.json/.md 与 answers.template.json；六个语义字段（methods_section、experimental_setup、steps、controls、reproducibility、limitations）保持 pending，必须由 Harness 模型依据证据包真实写作 answers.json，再由 contract.py apply 合并、methods_checks.py 与 validate 做数字/参数/quote/冲突/六要素硬校验，最后 export 成 methods.md 与 review_notes.md。Use when the task asks to write a Methods/Experimental section from configs, logs, code, data notes or papers with verifiable provenance; do not use for pure proofreading or when no source materials exist.
---

# 方法与实验章节写作（model-first v4）

## 这个 Skill 解决什么

把散落的科研材料（配置、日志、代码、数据说明、论文 PDF/文本）整理成：

1. **可回查的事实账本**：每条参数、数据集、环境、命令、对照都有
   `material + locator + quote`；
2. **可写作的证据包**：每个语义字段的要求、可用事实、证据 ID、建议结构、自查清单；
3. **由模型真实写作的 Methods & Experimental Setup**：六个语义字段不允许脚本
   自动填句子；
4. **可复核的成稿与复核记录**：`methods.md` + `review_notes.md`，数字、冲突、
   缺口逐条可追溯。

适用：写或补 Methods / Experimental Setup / 实验方案；核对正文数字与配置/日志/代码；
整理参数表、数据集与划分、基线对照、复现清单、限制条件。

不适用：纯语言润色、纯文献综述、需要真实跑实验或生成新结果、没有任何材料的事实创作。
本 Skill 不联网、不运行训练、不补造材料外事实。

## 核心原则：model-first

**脚本不生成正文。** 规则/模板只能整理事实与要求，不能代替模型写作。因此：

- `run_case.py` 只产出 facts、evidence pack、answers.template、结构化 result；
- `methods_section` / `experimental_setup` / `steps` / `controls` /
  `reproducibility` / `limitations` 在 result.json 中为 `null`，在
  `pending_fields` 中列出；
- 模型必须读 evidence pack，把六个字段写入 `/app/work/answers.json`；
- `contract.py apply` 合并答案，`methods_checks.py` / `validate` 做硬校验。

### 与 v1 / v2 的差异

| 版本 | 正文来源 | 主要问题 |
|------|----------|----------|
| v1 | 每个语义字段留给 Agent 补答 | 预算紧张时只完成一部分，常见 `partial`（官方 66.33，上游记录） |
| v2 | `baseline.py` 用规则/模板自动生成完整初稿 | 齐全但语言模板化，方法叙事不自然（官方 55.67，上游记录） |
| v4（本 Skill） | 模型依据证据包真实写作；脚本只提供事实与校验 | 保留可追溯性，同时让正文由模型组织 |

v4 **删除/旁路了 `baseline.py`**：仓库中不包含该文件，`contract.py` 不再 import 它。
`parameters` / `datasets` / `environment` / `sources` / `evidence` / `confirm_items`
仍由事实账本自动填充。

## 运行环境

- Python 3.8+ 标准库；PDF 材料额外需要 PyMuPDF（`import pymupdf`，兼容旧版 `import fitz`）
- 不联网、不安装依赖；缺少 PyMuPDF 时 PDF 摄取会明确报错并继续处理其他材料
- 平台通常把 Skill 安装在 `/skills/weekly-skill`：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：`case_id`、材料清单、`output_contract`（字段名与说明）、可能的语言/体裁约束
- `/input/task.md`：题面与交付要求
- 材料：PDF、txt/md/tex、json/yaml/toml/ini、log、py/sh/r、csv/tsv、docx；可能在
  `case.json` 的 `materials`/`input_files`/`files` 中声明，也可能直接放在 `/input`

**输出**

- `/app/output/result.json`：`case_id` + 契约全部字段 + 参数表 + 数据表 + 证据 +
  确认项 + 状态 + 不确定性（apply 后语义字段由模型内容填充）
- `/app/output/methods.md`：可编辑成稿（正文 + 实验设置 + 步骤 + 参数表 + 数据表 +
  对照 + 复现 + 限制）
- `/app/output/review_notes.md`：作者确认项、不确定性、修改记录（不属于正文）
- `/app/work/`：`facts.json`、`evidence_pack.json/.md`、`answers.template.json`、
  `case_brief.md`、`materials/*.material.json`

## 工作流程（必须按顺序）

### 第 1 步：准备事实与证据包（必跑）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

它做四件事：

1. 发现并摄取材料：PDF（页码、block_id、章节、表格）、配置（键值展平）、日志
   （键值对）、代码（argparse/赋值/seed/命令）、文本、表格、DOCX；
2. 抽取参数、数据集、对照、候选步骤、环境、命令、协议细节、冲突与缺口，写
   `facts.json`；
3. 生成 `evidence_pack.json` / `evidence_pack.md`：字段要求、可用事实、E 编号证据、
   冲突、缺口、写作规则；
4. 生成 `result.json`（结构字段已填、六个语义字段 pending）与
   `answers.template.json`。

输出里会看到：

```json
{
  "mode": "model-first-v4",
  "semantic_fields_pending": ["methods_section", "experimental_setup", "steps",
                              "controls", "reproducibility", "limitations"],
  "status": "partial",
  "note": "语义字段由模型写入 answers.json；run_case.py 不生成正文。"
}
```

### 第 2 步：读证据包，写 answers.json（模型的核心工作）

先读 `/app/work/evidence_pack.md`。它包含：

- 每个字段的**要求 / 必须包含 / 避免 / 建议结构 / 自查清单**；
- 可用参数、数据集、环境、命令、对照、协议细节、冲突、缺口；
- `E001…` 证据编号与按字段的可用 ID（完整 material + locator + quote 在
  `evidence_pack.json` 的 `evidence_index`，apply 会自动展开）；
- 写作硬规则。

`/app/work/answers.template.json` 只用于确认字段名与类型；详细要求以
`evidence_pack.md` 为准。不要直接 `cat` 巨大的 `evidence_pack.json` / `facts.json`；
需要额外细节时用：

```bash
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --grep "关键词"
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --conflicts
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --gaps
python3 "$SKILL_DIR/scripts/query.py" --material /app/work/materials/paper.material.json --page 7
```

把结果写到 `/app/work/answers.json`。字段类型：

```json
{
  "methods_section": "Markdown 正文（必写，不能为空）",
  "experimental_setup": {
    "training": "...", "validation": "...", "test": "...",
    "hardware": "...", "software": "...", "environment": "...",
    "seed": "...", "repeats": "..."
  },
  "steps": [
    {"step": "...", "input": "...", "operation": "...", "output": "...",
     "condition": "...", "evidence_ids": ["E001", "E002"]}
  ],
  "controls": [
    {"baseline": "...", "version": "...", "same_budget": "...",
     "metric": "...", "statistics": "...", "status": "...",
     "evidence_ids": ["E003"]}
  ],
  "reproducibility": {
    "code_version": "...", "environment": "...", "command": "...",
    "data_access": "...", "seed": "...", "repeats": "...", "hardware": "..."
  },
  "limitations": ["条件 + 具体对象 + 后果", "..."],
  "evidence": [
    {"field": "methods_section", "evidence_id": "E001"},
    {"field": "steps", "evidence_id": "E012"}
  ],
  "status": "success"
}
```

#### 必须写、不能留空

- 六个语义字段**全部必填**。`methods_section` 不能是空串或只有标题；
  `steps` / `controls` / `limitations` 不能是空列表；`reproducibility` 八个
  （或七个）键都要有值。
- 材料没有的内容写 `not reported` / `未报告` / `not applicable`，并保留在
  `confirm_items`；**不要用空值代替**。
- 没有基线时也要写一条 `controls` 记录，说明基线未报告、无法支撑比较性结论。

#### 不能编造

- 正文每个数字、参数取值、版本、数据集、划分都必须来自 evidence pack 的 facts、
  evidence quote 或材料原文。
- 不得为了句子顺畅新增数值、版本、引用、数据集、基线或伦理审批。
- 方法章不写结果值（BLEU/准确率等）；除非材料明确把该值定义为协议/选择依据。
- `evidence.quote` 必须逐字来自材料；推荐直接用 `evidence_id`，由 apply 展开，
  避免手抄错误。

#### 冲突与缺口

- 每个参数冲突必须写出**双方取值**（只写“有冲突/待确认”不够），并保留在
  `confirm_items`；不得静默选择一个值。
- 每个缺口（种子、重复次数、软件版本、代码版本、基线版本、数据许可等）要在正文或
  限制条件中写 `not reported`，并在 `confirm_items` 中提出确认问题。
- 限制条件必须由真实缺口/冲突生成：条件 + 具体对象 + 后果，禁止
  “存在一定局限性”“泛化能力有限”等套话。

#### 语言

- 跟随 `case.language` / `task.md`：中文任务写中文正文，术语保留英文原词
  （BPE、BLEU、Adam 等）。
- evidence pack 的字段说明是中文，不影响正文语言。

### 第 3 步：合并、校验、导出

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json --work /app/work

python3 "$SKILL_DIR/scripts/methods_checks.py" all \
  --work /app/work --answers /app/output/result.json

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work

python3 "$SKILL_DIR/scripts/contract.py" export \
  --result /app/output/result.json --out /app/output
```

- `apply` 会用 `evidence_pack.json` 展开 `evidence_id`；未解析的 E 编号会让 apply
  返回 `ok: false` 并以 exit 1 退出，必须先修正。
- `methods_checks.py all` 返回 `ok: true` 且 `score >= 75` 才继续；分数是本地
  启发式自查，不是官方评分。
- `all` 结果里的 `context` 段是 **warning 级**多上下文检查：同一参数有多个
  上下文（base/big、训练/测试）或多个取值时，正文必须分别写出；缺哪个会列入
  `context.issues`，但不会让 `ok` 变为 false。按提示补齐即可。
- `validate` 返回 `ok: true`、`pending_fields: []`、`evidence_unverified: 0`、
  `parameter_issues: 0`、`issue_count: 0` 才算完成。
- 若校验失败，按错误码修正 answers.json，再重跑 apply/validate；不要手改
  result.json 里的数字或证据。

### 第 4 步：确认输出

- `/app/output/methods.md` 含正文、实验设置、步骤、参数表、数据表、对照、复现清单、
  限制条件；
- `/app/output/review_notes.md` 含作者确认项、不确定性、修改记录；
- `result.json` 的 `status` 为 `success`（或如实的 `partial` + 原因）。

## 校验错误码与处理

| 错误码 | 含义 | 处理 |
|--------|------|------|
| `missing_fields` | 语义字段为空 | 补写；材料没有写 not reported |
| `placeholders` | 残留 TODO/TBD/待补答 | 改成真实内容或 not reported |
| `prose_numbers_fabricated` | 正文数字在材料中不存在 | 删除/改为材料中的值；不确定则列入 confirm_items |
| `conflicts_silent` | 冲突未写出双方取值 | 正文写出两个取值与来源 |
| `evidence_unverified` | quote 在材料中找不到 | 用 E 编号引用，或从材料逐字复制 |
| `evidence_ids_unresolved` | E 编号不存在 | 改用 pack 中存在的 ID |
| `semantic_evidence_missing` | 语义字段没有足够证据 | 为 methods/setup/steps/controls/repro 选 E 编号 |
| `parameter_sources_unverified` | 参数行来源 quote 对不上 | 检查 facts/材料；不要改参数表来源 |
| `status_success_with_pending` | 声称 success 但仍有空字段 | 补全或改 partial 并说明 |
| `results_in_methods`（warning） | 方法章出现指标结果值 | 删除结果值，只保留协议与选择依据 |
| `coverage_below_75`（warning） | 六要素覆盖不足 | 按 coverage.notes 补步骤/设置/对照/限制 |
| `context.issues`（warning） | 多上下文参数的某个上下文/取值未写进正文 | 按提示把各上下文分开写；确实未报告则写 not reported 并入 confirm_items |

## 输出契约处理

- 契约键可能是 `output_contract`、`outputContract`、`output_schema`、
  `required_outputs`、`outputs` 等；`contract.py` 递归查找。
- 契约可以是字典（字段 → 说明）、列表（字段名或 `{name, description}`）或 JSON 字符串。
- 字段名不改写：契约写 `methods` 就输出 `methods`，内部按别名映射到规范字段。
- 六个语义字段按契约名原样写入；未知契约字段保留原名，模板给出通用写作要求。
- 无契约时使用默认字段集：见 `references/output-schema.md`。

## 六类要素最低要求

| 要素 | 必须写到 | 对应字段 |
|------|----------|----------|
| 步骤 | 有序；每步输入 → 操作 → 输出/判断条件；不把多步压成一句 | `steps` |
| 实验设置 | 训练/验证/测试分开；硬件、软件版本、运行环境、种子、重复次数 | `experimental_setup` |
| 参数 | 名称、取值、单位、作用对象、来源；正文数值与参数表一致 | `parameters`（自动）+ 正文 |
| 数据集 | 名称、版本、规模、预处理、划分比例/方式、各子集用途 | `datasets`（自动）+ 正文 |
| 对照 | 基线对象与版本、是否同预算、评价指标与统计方式 | `controls` |
| 复现与限制 | 代码版本、环境、命令、数据获取；限制落到具体失效场景 | `reproducibility` + `limitations` |

## 异常处理与降级

| 情况 | 处理 |
|------|------|
| 材料未找到/路径失效 | `uncertainty` 写明缺失文件；保留其他材料；`status=partial` |
| PDF 加密/无文字层/PyMuPDF 缺失 | 记录错误；不猜文字；有 OCR 时标注 OCR 来源 |
| 配置解析失败 | 按纯文本保留原文，抽取降级；`uncertainty` 说明 |
| 参数冲突 | 正文写出双方取值；`confirm_items` 提问；不静默取值 |
| 数据集版本/划分缺失 | 正文与数据表写 not reported；`confirm_items` 提问 |
| 契约字段未知 | 字段名原样输出；模板给通用要求；不能留空 |
| 模型预算不足 | 先写 `methods_section` + `steps` + `limitations`，其余用 not reported 占位并如实标 `partial`；仍需 apply/validate/export |
| 所有材料解析失败 | `status=failed` 或 `undetermined`；写明原因，不编造 |

## 最小示例（示例，不是正式案例结果）

输入（`examples/example-case.json`，材料在 `examples/materials/`）：

```json
{
  "case_id": "example-methods-001",
  "language": "en",
  "materials": ["paper_methods_excerpt.md", "config.json", "train_log.txt",
                "dataset_note.md", "analyze.py"],
  "output_contract": {"methods_section": "...", "steps": "...", "evidence": "..."}
}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input examples --output /tmp/example-out --work /tmp/example-work
# 模型读 /tmp/example-work/evidence_pack.md，写 /tmp/example-work/answers.json
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /tmp/example-out/result.json --patch /tmp/example-work/answers.json \
  --case examples/example-case.json --work /tmp/example-work
python3 "$SKILL_DIR/scripts/methods_checks.py" all \
  --work /tmp/example-work --answers /tmp/example-out/result.json
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /tmp/example-out/result.json --case examples/example-case.json \
  --work /tmp/example-work
python3 "$SKILL_DIR/scripts/contract.py" export \
  --result /tmp/example-out/result.json --out /tmp/example-out
```

示意输出（标注“示例”）：`status=success`、`pending_fields=[]`、参数 25 行全部带
来源、证据 70 条全部可回查、六要素覆盖 98（本地启发式）。完整示例见
`examples/example-output.json`（由本 Skill 在示例材料 + 示例 answers 上实际生成，
已标注“示例”）。

## 自检清单

- [ ] `run_case.py` 已运行；`evidence_pack.md` 与 `answers.template.json` 存在
- [ ] 六个语义字段全部由模型写入，无空串/空列表/空对象
- [ ] 正文数字全部能在 facts/evidence/材料中找到；无 `TODO`/`待补`
- [ ] 每个冲突参数都写出双方取值与来源
- [ ] 未报告项写 `not reported` 并进入 `confirm_items`
- [ ] `evidence` 中 E 编号全部可解析，quote 全部可回查
- [ ] 步骤 ≥ 4 且每步含 input/operation/output/condition
- [ ] `controls` 至少一条（没有基线也要写记录）
- [ ] `reproducibility` 七项齐全（可以是 not reported）
- [ ] 限制条件是具体失效场景，不是套话
- [ ] `methods_checks.py all` 与 `validate` 均 `ok: true`
- [ ] `methods.md` / `review_notes.md` 已导出；示例标注“示例”

## 文件说明

- `scripts/run_case.py`：入口（材料发现 → 摄取 → facts → evidence pack → 契约草稿）
- `scripts/evidence_pack.py`：证据包、字段简报、E 编号索引、answers 模板
- `scripts/materials.py`：多格式材料摄取（PDF/配置/日志/代码/文本/表格/DOCX）
- `scripts/facts.py`：参数、数据集、对照、步骤、环境、协议细节、冲突与缺口抽取
- `scripts/contract.py`：契约发现、草稿、答案合并（E 编号展开）、校验、双语导出
- `scripts/methods_checks.py`：数字对账、六要素覆盖、复现、限制、证据、占位符检查
- `scripts/query.py`：facts / material 按需检索
- `scripts/pdf_structure.py`：PDF 结构化解析（PyMuPDF）
- `references/reporting-checklist.md`：从 5 篇公开 arXiv 论文归纳的通用报告清单
- `references/model-writing-brief.md`：模型写作细则（结构、句子、证据选择）
- `references/evidence-and-conflicts.md`：E 编号、quote、冲突、缺口、数字规则
- `references/output-schema.md`：result.json / answers.json 字段说明
- `references/limitations.md`：解析与抽取边界、失败模式
- `references/design-notes.md`：v1 → v2 → v4 的设计差异与验证目标
- `references/local-test-run.md`：本地测试记录
- `examples/`：最小输入、示例 answers、示例输出（均标注“示例”）
- `tests/`：mock 案例、模拟模型 answers、本地自测脚本

## 方法边界（必须如实告知）

- 本 Skill 的正文由模型写作，质量取决于模型是否遵守证据包与校验；脚本只能拦截
  可确定检查的问题（数字、来源、冲突、空字段、占位符），不能自动判断科学论证是否
  充分。
- 参数抽取是规则/正则 + 配置结构解析，可能漏检或把叙述性数字识别为参数；正文数字
  必须逐条回查，不能只信自动表。
- 冲突判定只覆盖“配置/日志/代码 vs 其它来源”的数值差异；同义参数名、单位换算、
  跨文件继承可能漏检。
- 多数据集时按配置声明的数据集聚焦正文；无配置时所有数据集并列展示并附上下文，
  可能出现任务混排，需要作者确认。
- PDF 表格只做 `find_tables` 尽力抽取；无框线/跨页表格可能错位。
- 扫描件依赖 Tesseract；无 OCR 时只标记，不产出文字。
- 不联网：URL 材料不会被下载，会进入 `confirm_items`。
- 不生成真实实验结果；方法章不写材料外的结果值。
- 契约字数/文体要求不做自动扩写；不足时在 `uncertainty` 标注，由模型用材料内细节
  补足，不得编造。
