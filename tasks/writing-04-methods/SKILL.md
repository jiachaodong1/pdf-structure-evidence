---
name: methods-experiment-evidence
description: 方法与实验章节写作（材料要素抽取 + 参数对账 + 证据回查 + 缺口追问）。从配置、日志、代码、数据集说明与论文材料中抽取步骤、实验设置、参数、数据集、对照与复现信息，生成可执行的 Methods & Experiments 章节、参数表与来源映射；正文数字必须可回溯，冲突与缺口显式标注。Use when the task asks to write or revise a Methods/Experimental section from configs, logs, code, data notes or papers with verifiable parameter provenance.
---

# 方法与实验章节写作（证据与参数对账优先）

## 什么时候用

输入是科研材料（配置、日志、代码、数据说明、论文 PDF/文本），任务涉及以下任意一项时使用：

- 写 Methods / Experimental Setup / 实验方案章节，要求步骤可执行、参数可复现
- 把散落的训练配置、运行日志、脚本默认值和数据说明整理成参数表与训练流程
- 核对正文数字与配置文件/日志/代码是否一致，发现“为了句子顺畅补出的数值”
- 写数据集与划分、基线/对照、复现清单、限制条件
- 需要为每个数字、参数、步骤给出材料来源，并把缺口交给作者确认

不适用：纯语言润色、纯文献综述、需要真实跑实验或生成新结果、没有材料的事实创作。
本 Skill 不联网、不运行训练、不补造材料外事实。

## 必须执行（否则结果会停在 partial）

1. 先运行 `run_case.py`，不要跳过确定性材料摄取与事实抽取。
2. 读 `/app/work/case_brief.md` 与 `/app/work/answers.template.json`。`pending_fields` 必须逐字段填写，不能留 null。
3. 正文中的每个数字、版本、参数取值必须能在 `facts.json` 或材料原文中找到；参数表每行必须有 `source`。
4. 参数冲突不得静默取一个值：正文写明冲突双方与来源，并列入 `confirm_items`。
5. 收尾必须运行 `methods_checks.py all`，逐条修复 unknown number / 缺来源 / 六要素缺失 / 证据 quote 不匹配。
6. `apply` 后必须运行 `validate`；`ok: true` 才算完成。无法确认的内容写 `partial` + `uncertainty`，不要编造。

## 运行环境

- Python 3.8+ 标准库；PDF 材料额外需要 PyMuPDF（`import pymupdf`，兼容旧版 `import fitz`）
- 不联网、不安装依赖；缺少 PyMuPDF 时 PDF 摄取会明确报错并继续处理其他材料
- 评测环境 Skill 通常安装在 `/skills/weekly-skill`：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：`case_id`、材料清单、`output_contract`（字段名与说明）、可能的语言/体裁约束
- `/input/task.md`：题面与交付要求
- 材料：PDF、txt/md/tex、json/yaml/toml/ini、log、py/sh/r、csv/tsv、docx；可能在 `case.json` 的 `materials`/`input_files`/`files` 中声明，也可能直接放在 `/input`

**输出**

- `/app/output/result.json`：必须包含
  - `case_id`
  - `output_contract` 要求的全部字段（字段名原样保留）
  - `parameters`：参数行 `{name, value, unit, target, context, status, sources[]}`
  - `datasets`：`{name, version, scale, preprocessing, splits, usage, sources[], missing[]}`
  - `evidence`：`[{field, material, locator, quote, page?, block_id?}]`
  - `confirm_items`：参数冲突、材料缺口、需作者确认的问题
  - `change_records`：补答/修改记录
  - `status`：`success` / `partial` / `undetermined` / `refused` / `failed`
  - `uncertainty`、`sources`
- `/app/output/methods.md`：可编辑稿件（`contract.py export`）
- `/app/output/review_notes.md`：确认项、不确定性与修改记录（不属于正文）
- 中间产物：`/app/work/materials/*.material.json`、`facts.json`、`case_brief.md`、`answers.template.json`

## 工作流程

### 第 1 步：确定性摄取与事实抽取（先跑）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：

1. 发现 `case.json` / `task.md` 与全部材料；
2. 摄取 PDF（页码、block_id、章节、表格）、配置（键值展平）、日志（键值对）、代码（argparse/赋值/seed/命令）、文本与表格；
3. 抽取参数、数据集、对照、候选步骤、环境与命令，写入 `facts.json`；
4. 按 `output_contract` 生成 `result.json` 草稿（结构字段自动填、写作字段留 pending）；
5. 写出 `case_brief.md`（含参数预览、冲突、缺口、六要素清单）与 `answers.template.json`。

### 第 2 步：依据事实账本写作（writer 通道）

```bash
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --summary
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --parameters
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --conflicts
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --gaps
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --grep "learning_rate"
python3 "$SKILL_DIR/scripts/query.py" --material /app/work/materials/paper.material.json --page 7
python3 "$SKILL_DIR/scripts/query.py" --material /app/work/materials/paper.material.json --unit p7-b10
```

写作顺序建议：数据 → 模型/方法 → 训练设置 → 评测/对照 → 复现 → 限制。
写作时只使用 `facts.json`、`parameters`、`datasets` 与材料原文；对每个数字回查 `source.quote`。
把补答写入 `/app/work/answers.json`（从 `answers.template.json` 复制后填写），键名与 `output_contract` 完全一致。

### 第 3 步：复核、合并、校验、导出

```bash
python3 "$SKILL_DIR/scripts/methods_checks.py" all \
  --work /app/work --answers /app/work/answers.json

python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json --case /input/case.json

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work

python3 "$SKILL_DIR/scripts/contract.py" export \
  --result /app/output/result.json --out /app/output
```

`methods_checks.py all` 返回 `ok: true` 且 `coverage.score >= 75` 才算通过（分数是本地启发式自查，不是官方评分）。
`validate` 返回 `ok: true` 才算完成；否则按 `issues` 修复后重跑。

## 输出契约的处理

- 契约键可能是 `output_contract`、`outputContract`、`output_schema`、`required_outputs`、`outputs` 等；`contract.py` 会递归查找
- 契约可以是字典（字段 → 说明）、列表（字段名或 `{name, description}`）或 JSON 字符串
- 字段名不改写：契约写 `methods` 就输出 `methods`，但内部按别名映射到规范字段（`methods_section` 等）
- 可自动填充：`parameters`、`datasets`、`environment`、`sources`、`evidence`、`confirm_items`、`change_records`、`facts_summary`
- 需要 Agent 写作：`methods_section`、`experimental_setup`、`steps`、`controls`、`reproducibility`、`limitations`；未知契约字段同样留 pending
- 无契约时使用默认字段集：见 `references/output-schema.md`
- `answers.template.json` 含字段说明、相关事实 id、参数/数据集预览、冲突与缺口；不要留空或写 `TODO`

## 六类要素写作规范

| 要素 | 必须写到 | 常见失分 |
|------|----------|----------|
| 步骤 | 有序；每步输入 → 操作 → 输出/判断条件；不把多步压成一句 | 只有“我们训练了模型”一句；顺序与材料不符 |
| 实验设置 | 训练/验证/测试分开；硬件、软件版本、运行环境、随机种子、重复次数 | 条件串台；把验证集当测试集；版本/种子缺失不说明 |
| 参数 | 名称、取值、单位、作用对象、来源；正文数值与参数表一致 | 参数表与正文冲突；单位缺失；为顺畅补数值 |
| 数据集 | 名称、版本、规模、预处理、划分比例/方式、各子集用途 | 版本含混；只写数据集名；划分不可复现 |
| 对照 | 基线对象与版本、是否同预算、评价指标与统计方式 | 只说“优于基线”，不给版本/预算/统计 |
| 复现与限制 | 代码版本、环境、命令、数据获取；限制落到具体失效场景 | “泛化能力有限”式套话；缺命令/版本 |

**语言**：跟随 `task.md` 或材料语言；题目要求中文则正文中文，术语保留英文原词（如 BPE、BLEU）。
**方法章不写结果**：BLEU/准确率等结果值不进入方法正文，除非材料明确将其定义为方法/协议的一部分。
**不要增加材料外的引用**：引用编号/文献只能来自材料；需要新引用时列入 `confirm_items`。

## 参数对账与冲突规则

`facts.json` 的每条事实有 `source`（材料、定位、原文引文）；参数行按 `(name, value)` 聚合，`contexts` 记录作用对象（`model:base`、`dataset:wmt14_en_de`、`stage:training` 等）。

冲突判定（确定性规则）：

- 同一参数在**配置/日志/代码**与其它来源取值不一致，且不属于不同数据集/模型规模/实验设置 → 标记 `conflict`
- 论文正文里不同实验的变体（如 base 100k vs big 300k、En-De vs En-Fr、WSJ 解析设置）不算冲突，保留为不同参数行
- 冲突必须在正文与 `confirm_items` 同时出现；`params` 检查会报告“conflict uncovered”
- 不要自行换算或四舍五入后当作原文值；如需换算，在正文注明“由 X 换算”，并保留原始来源

参数表要求：每行 `sources` 至少一条；`quote` 必须能在对应材料中找到；`status=conflict` 的行必须能在正文/确认项中找到同名参数或取值。

## 证据与诚实性规则

1. 每条关键结论给 `material` + `locator` + `quote`；PDF 额外给 `page` + `block_id`；配置给 `config:key`；日志给 `line N`
2. `quote` 必须从材料原文逐字复制（可跨行，`validate` 按空白归一化后回查）
3. 原文未报告、无法判断、材料冲突分别写：`not reported` / `undetermined` / `conflict`；不要把“无法判断”写成事实
4. 扫描 PDF 无文字层时保留 `uncertainty`，不猜文字；OCR 结果标注来源
5. 表格/图引用以材料为准；不虚构 Table/Figure 编号
6. 示例输出必须标注“示例”，不得冒充正式案例结果

## 复现清单（写入 `reproducibility`）

至少覆盖：代码版本（git commit/release）、环境（Python/PyTorch/CUDA 版本）、运行命令、数据获取方式/许可、随机种子、重复次数、硬件。
材料没给的写 `not reported` 并进入 `confirm_items`；不要用“标准环境”“常见配置”等模糊表述替代。

## 限制条件写法

不合格（套话）：

- “该方法存在一定局限性。”
- “泛化能力有限，未来需要进一步研究。”

合格（具体失效场景 + 适用范围）：

- “100,000 步与 12 小时的预算绑定 8×P100；在更少或更慢的 GPU 上，0.4 秒/步不再成立，需要重新计时。”
- “材料只报告 seed 42 且没有重复运行，因此无法给出方差或置信区间；与基线的比较只是单次点估计。”

每条限制尽量包含：条件（when/if/在…下）+ 具体对象（数据集/指标/硬件/语言/序列长度）+ 后果（不能外推/需要重跑）。

## 异常处理与降级

| 情况 | 处理 |
|------|------|
| 材料未找到/路径失效 | `uncertainty` 写明缺失文件；保留其他材料结果；`status=partial` |
| PDF 加密/无文字层/PyMuPDF 缺失 | 记录错误；不猜文字；有 OCR 时标注 OCR 来源 |
| 配置解析失败 | 按纯文本保留原文，参数抽取降级；`uncertainty` 说明 |
| 参数冲突 | 保留双方来源；正文显式写冲突；`confirm_items` 提问 |
| 数据集版本/划分缺失 | 写 `not reported`；列入 `confirm_items`；不要推断 |
| 契约字段未知 | 字段名原样输出；留 pending 并生成补答说明 |
| 预算不足 | 先写 `methods_section` + `parameters`，其余保留草稿，状态如实标 `partial` |

## 最小示例（示例，不是正式案例结果）

输入 `/input/case.json`：

```json
{
  "case_id": "example-001",
  "materials": ["config.json", "train_log.txt", "paper.pdf"],
  "output_contract": {
    "methods_section": "方法与实验章节",
    "parameters": "参数表（名称/取值/单位/作用对象/来源）",
    "evidence": "来源映射"
  }
}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

示意输出（节选，标注“示例”）：

```json
{
  "case_id": "example-001",
  "methods_section": "We train on ... (示例正文) ...",
  "parameters": [
    {"id": "P001", "name": "batch_size", "value": "32", "unit": null,
     "target": "training", "status": "confirmed",
     "sources": [{"material": "config.json", "locator": "config:training.batch_size",
                  "quote": "\"batch_size\": 32"}]}
  ],
  "evidence": [
    {"field": "parameters", "material": "config.json",
     "locator": "config:training.batch_size", "quote": "\"batch_size\": 32"}
  ],
  "status": "success",
  "uncertainty": ["软件版本未报告，已列入 confirm_items。"]
}
```

完整可运行示例见 `examples/`（公开论文节选 + 合成配置/日志，已标注“示例”）。

## 自检清单

- [ ] `result.json` 有 `case_id`，契约字段齐全且非空（或已写明 `not reported`）
- [ ] `pending_fields` 为空，或 `status=partial` 且 `uncertainty` 说明原因
- [ ] 参数表每行有来源；`quote` 能在材料中找到
- [ ] 正文数字全部能在材料/facts 中找到；无 `TODO`/`待补`
- [ ] 冲突在正文与 `confirm_items` 中显式出现
- [ ] 六要素齐全：步骤、设置、参数、数据集、对照、复现与限制
- [ ] 复现清单覆盖代码版本/环境/命令/数据/种子/重复/硬件
- [ ] 限制条件是具体失效场景，不是套话
- [ ] 示例标注“示例”；未把示例写成正式结果

## 文件说明

- `scripts/run_case.py`：案例入口（材料发现 → 摄取 → 事实抽取 → 契约草稿 → 简报/模板）
- `scripts/materials.py`：多格式材料摄取（PDF/配置/日志/代码/文本/表格/DOCX）
- `scripts/facts.py`：参数、数据集、对照、步骤、环境、冲突与缺口抽取
- `scripts/contract.py`：契约发现、草稿、补答合并、校验、导出
- `scripts/methods_checks.py`：数字对账、六要素覆盖、复现、限制、证据、占位符检查
- `scripts/query.py`：facts/material 按需检索
- `scripts/pdf_structure.py`：PDF 结构化解析（PyMuPDF；复用自同系列 PDF Skill）
- `references/output-schema.md`：字段与证据格式说明
- `references/methods-checklist.md`：六要素、参数表、复现、限制模板
- `references/limitations.md`：解析与抽取边界、失败模式
- `references/ab-comparison.md`：公开材料上的本地对照与负例
- `references/local-test-run.md`：本地测试记录（可复查）
- `examples/`：最小输入与示意输出（示例数据）

## 方法边界（必须如实告知）

- 参数抽取是规则/正则 + 配置结构解析，可能漏检或把叙述性数字识别为参数；正文数字必须逐条回查，不能只信自动表
- 冲突判定只覆盖“配置/日志/代码 vs 其它来源”的数值差异；同义参数名、单位换算、跨文件继承可能漏检
- PDF 表格只做 `find_tables` 尽力抽取；无框线/跨页表格可能错位
- 扫描件依赖 Tesseract；无 OCR 时只标记，不产出文字
- 不联网：URL 材料不会被下载，会进入 `confirm_items`
- 不生成真实实验结果；方法章不写材料外的结果值
