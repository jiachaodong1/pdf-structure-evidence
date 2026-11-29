---
name: pdf-structure-evidence
description: 科研 PDF 结构化解析与证据回查。把论文 PDF 解析成正文、章节层级、表格、图与题注、公式编号、参考文献，并为每个块保留页码、bbox 与 block_id；适用于文献文档解析、双栏/多栏阅读顺序修正、复杂表格抽取、章节与图表定位、扫描页检测，以及需要“回答并给出原文依据”的科研阅读任务。Use when the task asks to parse, structure, extract from, or answer questions over scientific PDFs with page-level evidence.
---

# PDF 结构化解析（证据优先）

## 什么时候用

输入是科研 PDF，任务涉及以下任意一项时使用：

- 文献文档解析 / 结构化：正文、章节、表格、图注、公式、参考文献
- 双栏、多栏、跨栏、跨页的阅读顺序修正
- 复杂表格（合并单元格、多层表头、跨页续表）抽取
- 扫描版 PDF 的文字识别（环境有 OCR 时）
- 基于原文回答问题，并要求页码 / 段落 / 图表定位
- 核验某个数字、术语或结论是否出现在原文

不适用：纯图片理解（图表科学含义）、需要训练模型的版面识别、无 PDF 的纯文本写作。

## 必须执行（否则结果会停在 partial）

1. 先运行 `run_case.py`，不要跳过确定性解析。
2. 读 `/app/work/case_brief.md`。若 `pending_fields` 非空，**必须逐字段回答，不能留 null**；补答模板已生成在 `/app/work/answers.template.json`。
3. 用 `query.py` 找证据；`evidence.quote` 必须从对应 block 的原文复制（`validate` 会检查 quote 是否真的出现在该 block 中）。
4. `apply` 后必须运行 `validate`；`status=success` 才算完成。
5. 确实无法回答时，保持 `status=partial` 或 `undetermined`，并在 `uncertainty` 写明原因；不要编造。

## 运行环境

- Python 3.8+
- 必需：PyMuPDF（`import pymupdf`，旧版为 `import fitz`）
- 可选：Tesseract（扫描页 OCR，命令 `tesseract`）
- 不联网、不安装依赖；缺少 PyMuPDF 时脚本会明确报错，不伪造结果

评测环境中 Skill 通常安装在 `/skills/weekly-skill`。下面的命令用 `SKILL_DIR` 兼容本地与评测环境：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单、`output_contract`（输出字段）
- `/input/task.md`：题面与任务要求
- PDF 材料：可能是 `/input/*.pdf`，也可能在 `case.json` 的 `input_files` / `materials` 中声明

**输出**

- `/app/output/result.json`：最终结果，必须包含
  - `case_id`
  - `output_contract` 要求的全部字段（字段名以 case.json 为准）
  - `evidence`：`[{field, page, block_id 或 artifact_id, bbox, quote}]`
  - `status`：`success` / `partial` / `undetermined` / `refused` / `failed`
  - `uncertainty`：未报告、无法判断、材料冲突、扫描页等
  - `sources`：输入文件路径、SHA-256、页数
- 中间产物（可复查，不必提交）：
  - `/app/work/parses/<name>.parse.json`：完整结构（块、表格、图、公式、参考文献）
  - `/app/work/parses/<name>.parse.md`：按页渲染的可读全文（含 block 注释）
  - `/app/work/case_brief.md`：本次运行的简报与待补答字段

## 工作流程

### 第 1 步：确定性解析（先跑，不要跳过）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：

1. 找到 `case.json` 与 `task.md`，读取 `output_contract`
2. 递归发现 PDF，调用 `pdf_structure.py` 解析
3. 按契约生成 `/app/output/result.json` 草稿
4. 写出 `/app/work/case_brief.md` 与 `parse_index.json`

若契约字段全部能自动填充，`status` 为 `success`，可直接跳到第 3 步自检。

### 第 2 步：补答契约字段（只有 pending_fields 非空时）

先读 `/app/work/case_brief.md` 和 `/app/work/answers.template.json`（模板里已列出所有待补答字段与字段说明），再按需检索解析结果：

```bash
P=/app/work/parses/<name>.parse.json
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --summary
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --grep "关键术语" --limit 8
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --section "Methods"
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --page 3
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --tables --limit 3
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --block p3-b5
```

把答案写入 `/app/work/answers.json`（可从 `answers.template.json` 复制后填写）。键名必须与 `output_contract` 完全一致；每条结论附证据，`quote` 必须从对应 block 的原文复制：

```json
{
  "main_contribution": "……",
  "benchmark_name": "CADP-Bench",
  "evidence": [
    {"field": "main_contribution", "page": 2, "block_id": "p2-b5",
     "quote": "In summary, the main contributions of this paper are as follows: ..."},
    {"field": "benchmark_name", "page": 1, "block_id": "p1-b27",
     "quote": "we introduce CADP-Bench, an expert-verified benchmark ..."}
  ]
}
```

合并并自检：

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work

# 本地自证：strict 模式下未落地的证据 quote 计入 error，退出码非 0
python3 "$SKILL_DIR/scripts/contract.py" validate --strict \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

`validate` 返回 `ok: true` 才算完成；`evidence_unverified` 必须为 0 才允许 `status: success`。若报字段缺失或占位符，继续补答或把 status 改为 `partial` 并写明原因。

### 第 3 步：保存与降级

- 时间或请求预算不足时，先保留已经写盘的部分结果（`run_case.py` 已提前写入草稿）
- 无法判断时：字段留 `null`，`status` 写 `partial` 或 `undetermined`，在 `uncertainty` 写明原因
- 拒绝作答时：`status` 写 `refused`，写明依据
- 不要为了“看起来完整”编造原文没有的内容

## 输出契约的处理

- `case.json` 里的契约键可能是 `output_contract`、`outputContract`、`output_schema`、`required_outputs`、`outputs` 等；脚本会递归查找
- 契约可以是字典（字段 → 说明）、列表（字段名或 `{name, description}`）或 JSON 字符串
- 找不到契约时，使用默认结构字段：`title, abstract, sections, tables, figures, formulas, references, full_text, page_count`
- 契约字段名不做改名；`contract.py` 会把常见别名映射到解析器的标准字段（如 `paper_title` → title、`section_hierarchy` → sections）
- 若契约字段是题目问题（如 `main_contribution`），脚本会留空并列入 `pending_fields`；`answers.template.json` 的 `_candidates` 只放按关键词检索到的候选证据块，需 Agent 核对后引用，不得直接当作答案

## 证据与诚实性规则

1. 每条关键结论给 `page` + `block_id`；表格/图给 `artifact_id`；引用原文片段放 `quote`。`validate` 会检查 `quote` 是否真的出现在对应 block 或 artifact（题注/原文文本）中，不一致会给出 warning；`--strict` 下计为 error
2. 原文未报告、无法判断、材料冲突要分别写明，不能把“无法判断”写成事实
3. 扫描页没有 OCR 时，保留 `low_text_pages` 与 `uncertainty`，不猜文字
4. 表格单元格为空就留空，不补数字；跨页续表只建立 `continued_from` 关联，不强行合并
5. 公式只提取带编号的行；不做符号识别或 LaTeX 还原，避免失真
6. 示例输出必须标注“示例”，不得冒充正式案例结果
7. `sources` 中保留输入 PDF 的 SHA-256，便于复核

## 解析器做了什么

- **阅读顺序**：递归 XY-cut，先按竖向空隙分栏（左→右），再按横向空隙分段（上→下）；跨栏的标题/图片会阻断竖向切分，避免串栏
- **页眉页脚**：跨页重复文本、页码、期刊版权行、版式噪声从正文剔除，保留在 `pages[].margins`
- **章节**：字号 + 粗体 + 编号 + 常见章节名；识别 Abstract、Introduction、Methods、Results、Discussion、References 等
- **作者与单位**：优先 PDF 元数据作者；首页/次页摘要前按人名行与机构关键词启发式提取，置信度低时写入 `uncertainty`
- **表格**：PyMuPDF `find_tables` 先线条策略、再文本策略；输出 `cells`、Markdown、bbox、填充率
- **图**：图片 bbox 与最近题注配对；没有图片但有题注时也记录位置
- **公式**：行尾 `(n)` + 数学符号判定，按编号输出原文
- **参考文献**：数字编号优先拆分；作者-年份尽力而为，并提取 DOI
- **扫描页**：文本量 < 30 且存在图片时标记；有 Tesseract 才 OCR，否则如实标注

## 限制（必须如实告知）

- 复杂公式的上下标、分式、矩阵不会被还原成 LaTeX；只保留提取到的文本与编号
- 无框线且无对齐特征的表格可能漏检或行列错位；`confidence` 与 `fill_ratio` 可辅助判断
- 作者与单位只做元数据/启发式提取；不确定时返回 `null`，不臆测
- 扫描件 OCR 依赖 Tesseract 与语言包；没有时只标记，不产出文字
- 页眉页脚阈值按常见论文版式设定；特殊版式可能误删或漏删，`margins` 保留原始块供复核
- 超长 PDF（>200 页）建议用 `--max-pages` 限制，或分册处理

## 最小示例（示例，不是正式案例结果）

输入 `/input/case.json`：

```json
{
  "case_id": "example-001",
  "input_files": ["paper.pdf"],
  "output_contract": {
    "title": "论文标题",
    "sections": "章节层级（含页码）",
    "tables": "表格 Markdown 与页码"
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
  "case_id": "example-001",
  "title": "示例论文标题",
  "sections": [{"title": "1 Introduction", "level": 1, "page": 2, "block_id": "p2-b3"}],
  "tables": [{"id": "p5-t1", "page": 5, "rows": 4, "cols": 3,
              "markdown": "| A | B | C |\n| --- | --- | --- |\n| 1 | 2 | 3 |"}],
  "evidence": [{"field": "title", "page": 1, "block_id": "p1-b0", "quote": "示例论文标题"}],
  "status": "success",
  "uncertainty": [],
  "sources": [{"path": "/input/paper.pdf", "sha256": "...", "pages": 12}]
}
```

## 自检清单

- [ ] `result.json` 能被 `json.load` 解析
- [ ] `case_id` 与 `case.json` 一致
- [ ] `output_contract` 的字段全部存在且非空（或已写明无法判断）
- [ ] `evidence` 中的 `block_id` / `artifact_id` 能在 `parse.json` 中找到
- [ ] `status` 与 `pending_fields` 一致
- [ ] `uncertainty` 包含所有解析警告与低文本页
- [ ] 没有 `__FILL__`、`TODO` 等占位符
- [ ] 没有把示例或预置答案写成正式案例结果

## 文件说明

- `scripts/pdf_structure.py`：核心解析器（文本层、阅读顺序、章节、表格、图、公式、参考文献、OCR 检测）
- `scripts/contract.py`：契约发现、结果草稿、补丁合并、校验
- `scripts/run_case.py`：案例入口（一步完成解析 + 草稿 + 简报）
- `scripts/query.py`：按页/章节/关键词/block 检索，避免整份读取
- `references/output-schema.md`：结果字段说明
- `references/limitations.md`：失败模式与边界
- `references/ab-comparison.md`：公开 arXiv 论文上的 A/B 对照（裸 PyMuPDF vs 本 Skill）
- `examples/example-case.json`、`examples/example-output.json`：最小示例（示例数据）
