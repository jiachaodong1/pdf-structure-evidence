---
name: paper-notes-evidence
description: 论文结构化笔记 Skill。把科研 PDF 解析成与章节一一对应、字段齐备、可检索、可回查的结构化笔记：论文卡片（研究问题/背景/方法/数据/关键结果/局限/结论）+ 章节笔记（purpose/key_sentences/next_section）+ 术语表；每条关键笔记带 page + block_id/artifact_id + 原文 quote，空槽用候选句提示由 Agent 补答，不编造。Use when the task asks to turn a paper into structured notes, section-by-section summaries, a paper card, literature notes, or evidence-backed reading notes.
---

# 论文结构化笔记（证据优先）

## 什么时候用

输入是科研 PDF/文本，任务涉及以下任意一项时使用：

- 把一篇论文变成**与章节对应**的笔记，而不是一段压缩摘要
- 论文卡片：研究问题、背景、方法、数据、关键结果、局限、结论
- 章节笔记：每节的 purpose、关键句、下一节衔接
- 多条论文并排比较、按主题/章节/术语检索笔记
- 关键笔记要能回到原文页码/段落/图表

不适用：无文本层且无 OCR 的扫描件整篇笔记（只能如实标注不可读）、需要领域专家判断的深层科学结论、纯写作/润色任务。

## 必须执行（否则结果会停在 partial）

1. 先运行 `run_case.py`，不要跳过解析与 notes 构建。
2. 读 `/app/work/parses/<name>.notes.json` 与 `.notes.md`；脚本已对 `paper_card` 槽位做确定性兜底（相关章节首句），兜底槽位会在 `uncertainty` 标注“需人工复核”；仍为空时生成 `answers.template.json`。
3. 用 `paper_card_candidates` 的候选句、或 `query.py` 检索原文，**逐槽复核/补答，不能留 null**；补不到就写“原文未报告”并在 `uncertainty` 说明，不能编造。
4. `apply` 后必须 `validate`；`status=success` 且 `evidence_unverified=0` 才算完成。
5. 每条关键笔记给 `page` + `block_id`/`artifact_id` + 原文 `quote`。

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单、`output_contract`
- `/input/task.md`：题面与任务要求
- 论文 PDF/文本

**输出**

- `/app/output/result.json`：
  - `case_id`
  - `output_contract` 字段（常见：`paper_card`、`section_notes`、`terms`、`evidence`）
  - `evidence`：`[{field, slot, page, block_id/artifact_id, bbox, quote}]`
  - `status`、`uncertainty`、`sources`、`change_log`
- 中间产物：
  - `/app/work/parses/<name>.parse.json` / `.parse.md`：版式解析
  - `/app/work/parses/<name>.notes.json` / `.notes.md`：论文卡片 + 章节笔记 + 术语 + 证据来源
  - `/app/work/case_brief.md`：本次运行简报
  - `/app/work/answers.template.json`：待补答模板（paper_card 空槽时）

## 工作流程

### 第 1 步：解析 + 生成笔记

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：

1. 解析 PDF 的正文/章节/表格/图/公式/参考文献，带 page/block_id/bbox
2. 用 `notes.py build_notes` 生成：
   - `paper_card`：title/authors/affiliations/venue/year/doi/arxiv_id + 7 个语义槽
   - `section_notes`：与原文章节一一对应（order/section_title/level/page/block_id/next_section/section_kind/purpose/purpose_block/key_sentences/note）
   - `terms`、`key_sentences`、`card_slot_sources`、`coverage`、`warnings`
3. 生成 `result.json` 草稿：结构字段自动填；`paper_card` 槽位确定性兜底，仍为空时强制 partial + `answers.template.json`

### 第 2 步：补论文卡片空槽

```bash
N=/app/work/parses/<name>.notes.json
python3 "$SKILL_DIR/scripts/notes.py" search --notes "$N" --kind key_results
python3 "$SKILL_DIR/scripts/notes.py" search --notes "$N" --grep "limitation"
python3 "$SKILL_DIR/scripts/query.py" --parse /app/work/parses/<name>.parse.json --grep "关键词"
```

- 优先用 `paper_card_candidates[slot]` 的候选句（来自原文）
- 候选不足时用 `query.py` 在对应章节检索；仍找不到就写 `"原文未报告"` + `uncertainty`，不要编造
- 补答写入 `/app/work/answers.json`：

```json
{
  "paper_card": {
    "key_results": "原文逐字句……",
    "limitations": "原文逐字句……"
  },
  "evidence": [
    {"field": "paper_card", "slot": "key_results", "page": 1,
     "block_id": "p1-b23", "quote": "原文逐字句……"}
  ]
}
```

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

### 第 3 步：检索与比较（可选）

```bash
python3 "$SKILL_DIR/scripts/notes.py" search --notes "$N" --kind result --grep "关键词"
python3 "$SKILL_DIR/scripts/notes.py" compare --notes a.notes.json b.notes.json
```

### 第 4 步：降级

- 时间/预算不足：保留已生成的 notes 与 result 草稿；paper_card 未补槽保持 `partial`，写明未补项
- 扫描页/无文本层：标记 `low_text_pages`，不猜内容
- 章节识别缺失：在 `uncertainty` 说明，按可识别章节出笔记

## 输出契约

- 字段名以 `case.json` 的 `output_contract` 为准；`contract.py` 支持别名：
  - `paper_card` / `papercard` / 论文卡片
  - `section_notes` / `sectionnotes` / 章节笔记
  - `structured_notes` / `notes` / 结构化笔记
  - `terms` / 术语表
- 结构字段自动填；语义槽由 Agent 补答
- 找不到契约时使用默认结构化字段，并在 `uncertainty` 说明

## 证据规则

- `paper_card` 每个槽的证据来自 `card_slot_sources`（page/block_id/bbox/quote）；quote 不匹配时回退到锚点 block 原文
- `section_notes` 证据用 `purpose_block`（不是章节标题块）
- `validate` 会检查 quote 是否真的在对应 block 中；不一致会 warning
- 原文未报告/无法判断/冲突要分别写明；不要把“无法判断”写成事实

## 异常处理

| 情况 | 处理 |
|------|------|
| 扫描件/无文字层 | 标记 low_text_pages，不猜文字；可指出需 OCR |
| 章节识别缺失/标题层级混乱 | 按可识别章节出笔记，uncertainty 说明 |
| 双栏/多栏错序 | 解析器 XY-cut；若仍异常，按 page/block 复核 |
| 表格/公式为图片 | 记录位置，不声称理解内容 |
| 论文卡片某槽无原文 | 写“原文未报告”，加 `uncertainty`，不编造 |
| 加密/损坏 PDF | `status=failed/partial`，写原因与可人工接管位置 |

## 限制

- 笔记是**抽取式**：purpose/key_sentences 来自原文句，语义槽用信号句；不是生成式综述
- 章节切分、语义槽信号、术语候选都是启发式，换版式/学科可能漏；需 Agent 复核
- 不还原公式 LaTeX、不理解图表科学含义
- 参考文献默认保留原文，不翻译
- 无 OCR 时不处理扫描件

## 最小示例（示例，不是正式案例结果）

输入 `case.json`：

```json
{
  "case_id": "example-001",
  "input_files": ["paper.pdf"],
  "output_contract": {
    "paper_card": "论文卡片（研究问题/背景/方法/数据/关键结果/局限/结论）",
    "section_notes": "章节笔记（title/page/block_id/purpose）",
    "terms": "术语表"
  }
}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
python3 "$SKILL_DIR/scripts/contract.py" validate --result /app/output/result.json \
  --case /input/case.json --work /app/work
```

示意输出（已标注示例）：

```json
{
  "case_id": "example-001",
  "paper_card": {
    "title": "示例论文标题",
    "research_question": "示例原文句……",
    "methods": "示例原文句……",
    "key_results": "示例原文句……",
    "limitations": "原文未报告"
  },
  "section_notes": [
    {"section_title": "1 Introduction", "page": 2, "block_id": "p2-b3",
     "purpose": "示例原文句……", "next_section": "2 Methods"}
  ],
  "evidence": [
    {"field": "paper_card", "slot": "research_question", "page": 1,
     "block_id": "p1-b5", "quote": "示例原文句……"}
  ],
  "status": "success",
  "uncertainty": [],
  "sources": [{"path": "/input/paper.pdf", "sha256": "示例", "pages": 12}]
}
```

## 自检清单

- [ ] `result.json` 可被 `json.load`
- [ ] `case_id` 正确
- [ ] `paper_card` 的 7 个语义槽非空（或写明“原文未报告”）
- [ ] `section_notes` 与原文章节对应，带 page/block_id
- [ ] 每条 evidence 的 quote 能在对应 block 中找到
- [ ] `status` 与 pending/uncertainty 一致
- [ ] 没有 `__FILL__`/`TODO` 占位符
- [ ] 没有编造原文没有的结论/数字
