---
name: methods-experiment-baseline
description: 方法与实验章节写作（确定性 baseline + 参数对账 + 证据回查 + 缺口追问）。从配置、日志、代码、数据说明与论文材料抽取步骤、实验设置、参数、数据集、对照与复现信息，run_case.py 一次性生成可编辑的 Methods & Experiments 完整初稿：methods_section、experimental_setup、steps、parameters、datasets、controls、reproducibility、limitations 全部自动填充，每个数字带 material/locator/quote；材料未报告项写 not reported，冲突保留双方来源，只把未知契约字段留 pending。Use when the task asks to write or revise a Methods/Experimental section from configs, logs, code, data notes or papers with verifiable parameter provenance.
---

# 方法与实验章节写作（确定性 baseline，v2）

## 什么时候用

输入是科研材料（配置、日志、代码、数据说明、论文 PDF/文本），任务涉及以下任意一项时使用：

- 写 Methods / Experimental Setup / 实验方案章节，要求步骤可执行、参数可复现
- 把散落的训练配置、运行日志、脚本默认值和数据说明整理成参数表与训练流程
- 核对正文数字与配置文件/日志/代码是否一致，发现“为了句子顺畅补出的数值”
- 写数据集与划分、基线/对照、复现清单、限制条件
- 需要为每个数字、参数、步骤给出材料来源，并把缺口交给作者确认

不适用：纯语言润色、纯文献综述、需要真实跑实验或生成新结果、没有材料的事实创作。
本 Skill 不联网、不运行训练、不补造材料外事实。

## v2 的核心变化（相对 v1）

v1 的写作字段（`methods_section`、`experimental_setup`、`steps`、`controls`、
`reproducibility`、`limitations`）依赖 Agent 逐字段补答，预算紧张时容易只完成一部分，
官方结果是 `partial`。v2 增加 `scripts/baseline.py`，由事实账本**确定性生成完整初稿**：

| 字段 | v2 自动来源 |
|------|-------------|
| `methods_section` | 数据 → 模型 → 训练 → 评测 → 对照 → 冲突 → 复现 → 来源说明 |
| `experimental_setup` | 训练参数、硬件、软件、环境、种子、重复、验证/测试划分 |
| `steps` | 数据准备、模型配置、训练、评测、对照（输入→操作→输出/判断条件） |
| `parameters` | 参数行聚合；每行至少一条来源 |
| `datasets` | 名称、版本、规模、预处理、划分、用途；缺失字段显式 `not reported` |
| `controls` | 基线对象、版本、同预算、指标、统计方式；无对照时明确说明 |
| `reproducibility` | 七项清单：代码版本、环境、命令、数据获取、种子、重复、硬件 |
| `limitations` | 由实际缺口/冲突生成的具体失效场景，不是套话 |
| `evidence` | 上述字段引用的 material + locator + quote，validate 全量回查 |

`run_case.py` 单独运行即可得到 `status=success`、`pending_fields=[]` 的完整结果，
并直接写出 `methods.md` 与 `review_notes.md`。Agent 的精修是**可选增强**，不是完成前提。

## 必须执行

1. 先运行 `run_case.py`，不要跳过确定性材料摄取、事实抽取与 baseline 生成。
2. 读取 `/app/work/case_brief.md`；确认 `pending_fields`。只有未知契约字段或
   baseline 未覆盖的字段需要补答。
3. 若精修正文：只能使用 `facts.json` 或材料原文中的数字；每个数字保留原有来源；
   不得为了让段落顺畅新增数值、版本或引用。
4. 参数冲突不得静默取一个值：正文写明冲突双方与来源，并保留在 `confirm_items`。
5. 收尾必须运行 `contract.py validate`；`ok: true` 才算完成。若修改了 result，
   重跑 `methods_checks.py all` 与 `contract.py export`。
6. 无法确认的内容写 `not reported`/`未报告` + `uncertainty`，不要编造。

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

**输出（run_case.py 自动产出）**

- `/app/output/result.json`：`case_id` + 契约全部字段 + `parameters`/`datasets`/`evidence`/`confirm_items`/`change_records`/`status`/`uncertainty`/`sources`
- `/app/output/methods.md`：可编辑稿件（正文 + 实验设置 + 步骤 + 参数表 + 数据表 + 对照 + 复现 + 限制）
- `/app/output/review_notes.md`：作者确认项、不确定性与修改记录（不属于正文）
- `/app/work/facts.json`、`case_brief.md`、`answers.template.json`、`materials/*.material.json`

## 工作流程

### 第 1 步：确定性摄取、事实抽取与 baseline（必跑）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：

1. 发现 `case.json` / `task.md` 与全部材料；
2. 摄取 PDF（页码、block_id、章节、表格）、配置（键值展平）、日志（键值对）、代码（argparse/赋值/seed/命令）、文本与表格；
3. 抽取参数、数据集、对照、候选步骤、环境、命令与协议细节（步时/时长/checkpoint 平均/解码参数），写入 `facts.json`；
4. 用 `baseline.py` 生成方法与实验章节完整初稿；
5. 按 `output_contract` 原样写入字段，导出 `methods.md` / `review_notes.md`。

典型输出（文本 mock）：`status=success`、`pending_fields=[]`、六要素覆盖 100、
参数 25 行全部带来源、证据 186 条全部可回查。

### 第 2 步（可选）：按需检索与精修

```bash
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --summary
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --parameters
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --conflicts
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --gaps
python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --grep "learning_rate"
python3 "$SKILL_DIR/scripts/query.py" --material /app/work/materials/paper.material.json --page 7
python3 "$SKILL_DIR/scripts/query.py" --material /app/work/materials/paper.material.json --unit p7-b10
```

精修时按“数据 → 模型/方法 → 训练设置 → 评测/对照 → 复现 → 限制”的顺序；
只使用 `facts.json`、`parameters`、`datasets` 与材料原文；对每个数字回查 `source.quote`。
把补答写入 `/app/work/answers.json`（从 `answers.template.json` 复制后填写），键名与
`output_contract` 完全一致。

### 第 3 步：复核、合并、校验、导出

```bash
python3 "$SKILL_DIR/scripts/methods_checks.py" all \
  --work /app/work --answers /app/output/result.json

python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json --case /input/case.json

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work

python3 "$SKILL_DIR/scripts/contract.py" export \
  --result /app/output/result.json --out /app/output
```

baseline 直接跑 `methods_checks.py all` 就应返回 `ok: true`、`score=100`（本地启发式，
不是官方评分）；`validate` 应返回 `ok: true`、`evidence_unverified=0`、
`parameter_issues=0`。若精修后低于该基线，回退到 baseline 再重跑。

## 输出契约的处理

- 契约键可能是 `output_contract`、`outputContract`、`output_schema`、`required_outputs`、`outputs` 等；`contract.py` 会递归查找
- 契约可以是字典（字段 → 说明）、列表（字段名或 `{name, description}`）或 JSON 字符串
- 字段名不改写：契约写 `methods` 就输出 `methods`，内部按别名映射到规范字段（`methods_section` 等）
- baseline 自动填充：`methods_section`、`experimental_setup`、`steps`、`parameters`、`datasets`、`controls`、`reproducibility`、`limitations`、`evidence`、`confirm_items`、`environment`、`sources`、`change_records`
- 未知契约字段（无法映射到上述规范字段）才留 pending，并在 `answers.template.json` 给出字段说明、相关事实 id、参数/数据集预览、冲突与缺口
- 无契约时使用默认字段集：见 `references/output-schema.md`

## baseline 写作规则（详见 `references/baseline-rules.md`）

1. **只写事实账本里有来源的内容**：参数、数据集、环境、命令、协议细节均来自 `facts.json`；
   正文数字与参数表同源。
2. **多数据集时聚焦配置声明的数据集**：`config.data.dataset` / 参数 `dataset` 的上下文
   确定主数据集；其它数据集在数据表列出，并用一句话说明“不属于本次配置运行”，
   避免把翻译任务与解析任务的超参数混在一起。
3. **条件不串台**：同一参数存在多个取值时附上下文（`base model`、`big model`、
   `dataset:...`）；单一取值不重复贴通用上下文。
4. **未报告显式标注**：软件版本、代码版本、重复次数、硬件、数据许可、划分等缺失项
   写 `not reported`/`未报告`，并进入 `confirm_items`，不推断。
5. **冲突保留双方**：同一参数在配置/日志/代码与其它来源取值不一致时，正文列出两个
   取值及来源，不静默选择。
6. **方法章不写结果**：BLEU/准确率等结果值不进入方法正文；对照对象从材料句子中
   提取名词短语，含结果数字时退回通用表述。
7. **语言跟随材料**：`case.json` 的 `language` 优先；否则按材料主体文字判断中/英文；
   术语保留英文原词（如 BPE、BLEU）。

## 六类要素写作规范

| 要素 | 必须写到 | baseline 对应 |
|------|----------|---------------|
| 步骤 | 有序；每步输入 → 操作 → 输出/判断条件；不把多步压成一句 | `steps`（数据准备/模型配置/训练/评测/对照） |
| 实验设置 | 训练/验证/测试分开；硬件、软件版本、运行环境、随机种子、重复次数 | `experimental_setup` 八个键 |
| 参数 | 名称、取值、单位、作用对象、来源；正文数值与参数表一致 | `parameters` 每行 `sources[]` |
| 数据集 | 名称、版本、规模、预处理、划分比例/方式、各子集用途 | `datasets`；缺失字段 `not reported` |
| 对照 | 基线对象与版本、是否同预算、评价指标与统计方式 | `controls`；无对照时明确说明 |
| 复现与限制 | 代码版本、环境、命令、数据获取；限制落到具体失效场景 | `reproducibility` + `limitations` |

**方法章不写结果**：BLEU/准确率等结果值不进入方法正文，除非材料明确将其定义为方法/协议的一部分。
**不要增加材料外的引用**：引用编号/文献只能来自材料；需要新引用时列入 `confirm_items`。

## 参数对账与冲突规则

`facts.json` 的每条事实有 `source`（材料、定位、原文引文）；参数行按 `(name, value)` 聚合，
`contexts` 记录作用对象（`model:base`、`dataset:wmt14_en_de`、`stage:training` 等）。

冲突判定（确定性规则）：

- 同一参数在**配置/日志/代码**与其它来源取值不一致，且不属于不同数据集/模型规模/实验设置 → 标记 `conflict`
- 论文正文里不同实验的变体（如 base 100k vs big 300k、En-De vs En-Fr、WSJ 解析设置）不算冲突，保留为不同参数行
- 冲突必须在正文与 `confirm_items` 同时出现；`params` 检查会报告“conflict uncovered”
- 不要自行换算或四舍五入后当作原文值；如需换算，在正文注明“由 X 换算”，并保留原始来源

参数表要求：每行 `sources` 至少一条；`quote` 必须能在对应材料中找到；`status=conflict`
的行必须能在正文/确认项中找到同名参数或取值。

## 证据与诚实性规则

1. 每条关键结论给 `material` + `locator` + `quote`；PDF 额外给 `page` + `block_id`；配置给 `config:key`；日志给 `line N`
2. `quote` 必须从材料原文逐字复制（可跨行，`validate` 按空白归一化后回查）
3. 原文未报告、无法判断、材料冲突分别写：`not reported` / `undetermined` / `conflict`；不要把“无法判断”写成事实
4. 扫描 PDF 无文字层时保留 `uncertainty`，不猜文字；OCR 结果标注来源
5. 表格/图引用以材料为准；不虚构 Table/Figure 编号
6. 示例输出必须标注“示例”，不得冒充正式案例结果

## 复现清单（写入 `reproducibility`）

至少覆盖：代码版本（git commit/release）、环境（Python/PyTorch/CUDA 版本）、运行命令、
数据获取方式/许可、随机种子、重复次数、硬件。材料没给的写 `not reported` 并进入
`confirm_items`；不要用“标准环境”“常见配置”等模糊表述替代。

## 限制条件写法

不合格（套话）：

- “该方法存在一定局限性。”
- “泛化能力有限，未来需要进一步研究。”

合格（具体失效场景 + 适用范围）：

- “When the random seed is not reported, reruns can differ in initialization and data order; the documented configuration alone cannot guarantee bitwise or statistical reproducibility.”
- “当独立重复次数未报告时，无法计算方差或置信区间；模型的比较只能视为单次运行的点估计。”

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
| baseline 生成异常 | 结构化字段仍保留；`uncertainty` 记录异常；写作字段回到补答模式，`status=partial` |
| 预算不足 | baseline 已落盘，直接提交；精修不是必需项 |

## 最小示例（示例，不是正式案例结果）

输入 `/input/case.json`：

```json
{
  "case_id": "example-001",
  "language": "en",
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

示意输出（节选，标注“示例”）：`status=success`、`pending_fields=[]`，
`methods_section` 含数据/模型/训练/评测/对照/冲突/复现/来源说明，
`parameters` 每行有 `sources`，`evidence` 可回查。完整运行示例见
`examples/example-output.json`（由 `run_case.py` 在示例材料上实际生成，已标注“示例”）。

## 自检清单

- [ ] `run_case.py` 已运行；`result.json` 有 `case_id` 与全部契约字段
- [ ] `pending_fields` 为空，或仅剩真正需要判断的未知契约字段（`status=partial` 且写明原因）
- [ ] 参数表每行有来源；`quote` 能在材料中找到
- [ ] 正文数字全部能在材料/facts 中找到；无 `TODO`/`待补`
- [ ] 冲突在正文与 `confirm_items` 中显式出现
- [ ] 六要素齐全：步骤、设置、参数、数据集、对照、复现与限制
- [ ] 复现清单覆盖代码版本/环境/命令/数据/种子/重复/硬件
- [ ] 限制条件是具体失效场景，不是套话
- [ ] `validate` 返回 `ok: true`、`evidence_unverified=0`、`parameter_issues=0`
- [ ] 示例标注“示例”；未把示例写成正式结果

## 文件说明

- `scripts/run_case.py`：案例入口（材料发现 → 摄取 → 事实抽取 → baseline → 契约草稿 → 自动导出）
- `scripts/baseline.py`：确定性写作器（Methods/Setup/Steps/Controls/Repro/Limitations/Evidence）
- `scripts/materials.py`：多格式材料摄取（PDF/配置/日志/代码/文本/表格/DOCX）
- `scripts/facts.py`：参数、数据集、对照、步骤、环境、协议细节、冲突与缺口抽取
- `scripts/contract.py`：契约发现、草稿、补答合并、校验、双语导出
- `scripts/methods_checks.py`：数字对账、六要素覆盖、复现、限制、证据、占位符检查
- `scripts/query.py`：facts/material 按需检索
- `scripts/pdf_structure.py`：PDF 结构化解析（PyMuPDF；复用自同系列 PDF Skill）
- `references/output-schema.md`：字段与证据格式说明
- `references/baseline-rules.md`：baseline 生成规则与条件一致性约定
- `references/methods-checklist.md`：六要素、参数表、复现、限制模板
- `references/limitations.md`：解析与抽取边界、失败模式
- `references/ab-comparison.md`：v1 → v2 同案例本地对照与负例
- `references/local-test-run.md`：本地测试记录（可复查）
- `examples/`：最小输入与示意输出（示例数据）

## 方法边界（必须如实告知）

- baseline 是**规则/模板 + 事实账本**生成的初稿，语言自然度不如人工写作；
  复杂论文需要 Agent 在不变数字与来源的前提下精修
- 参数抽取是规则/正则 + 配置结构解析，可能漏检或把叙述性数字识别为参数；
  正文数字必须逐条回查，不能只信自动表
- 冲突判定只覆盖“配置/日志/代码 vs 其它来源”的数值差异；同义参数名、单位换算、
  跨文件继承可能漏检
- 多数据集时按配置声明的数据集聚焦正文；无配置时所有数据集并列展示并附上下文，
  可能出现任务混排，需要作者确认
- PDF 表格只做 `find_tables` 尽力抽取；无框线/跨页表格可能错位
- 扫描件依赖 Tesseract；无 OCR 时只标记，不产出文字
- 不联网：URL 材料不会被下载，会进入 `confirm_items`
- 不生成真实实验结果；方法章不写材料外的结果值
- 契约若要求特定字数/文体，baseline 不保证完全满足；字数不足时在 `uncertainty`
  标注，由 Agent 用材料内细节精修
