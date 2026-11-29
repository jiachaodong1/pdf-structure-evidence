---
name: paper-translation-evidence
description: 科研论文翻译流水线（v2：术语锁定 + 段落级双语对照 + 译文核验），支持 PDF/.txt/.md/.tex/.docx 材料；先把材料解析成带页码、block/artifact 证据的翻译单元，抽取并锁定术语表，指导 Agent 逐段翻译（英译中或中译英），再确定性核验数字、引用、否定与限定关系及术语一致性，输出可回查的双语对照结果。入口永不崩溃：无材料、无 PyMuPDF、PDF 损坏或材料不可解析时，仍写出 partial/failed 的 result.json 并返回 0。Use when the task asks to translate a scientific paper or text material into another language with verifiable evidence, bilingual alignment, terminology consistency, or translation quality checks.
---

# 论文翻译流水线 v2（证据优先、术语锁定、入口不崩溃）

## 什么时候用

输入是科研论文或科研文本材料，任务涉及以下任意一项时使用：

- 整篇或指定区间（标题/摘要/某章节）的文献翻译（英译中、中译英）
- 段落级双语对照：每段译文要能指回原文页码与段落（block_id / artifact_id）
- 术语表驱动翻译：全篇同一术语使用同一译名，并能用脚本验证
- 长文分段翻译：跨页、跨栏、跨章节不漏段、不重复、不错位
- 译文核验：数字、单位、公式、图表编号、文献引用、否定/限定关系是否被准确保留
- 译不准的部分要明确标注，而不是含混处理

不适用：没有文本层且无 OCR 的扫描件整篇翻译（只能如实标注无法翻译）、
诗歌/文学文本的风格翻译、需要领域专家最终定名的术语审定（本 Skill 只给候选与锁定机制）。

## 运行环境

- Python 3.8+；只用标准库即可解析文本材料（.txt/.md/.tex/.docx）
- **PDF 首选 PyMuPDF**（`import pymupdf`，旧版 `import fitz`）
- **PDF 没有 PyMuPDF 时自动兜底**：依次尝试 `pdftotext` → `mutool` → `pypdf`，抽取纯文本并保留 PDF 分页符
- 可选：Tesseract（扫描页 OCR，命令 `tesseract`）
- 不联网、运行时不安装依赖
- 评测环境中 Skill 安装在 `/skills/weekly-skill`；下面命令用 `SKILL_DIR` 兼容本地与评测环境：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 入口与“永不崩溃”约定

主入口只有一个：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

约定（v2 必须保持）：

1. 无论输入是什么（空目录、没有 case.json、没有材料、损坏 PDF、缺少 PyMuPDF、切分异常），
   `run_case.py` **都会写出 `/app/output/result.json` 并返回 0**，不向 Harbor 抛未捕获异常。
2. 真实失败写入 `status=failed`；部分完成写入 `status=partial`，并把原因写进 `uncertainty`。
3. `src/reproduce.py` 是等价复现入口（按惯例被调用时转交 `run_case.py`），同样始终返回 0。
4. 未译段的 `translation` 用空字符串而不是 `null`；`title`/`language_direction` 缺失时写“未报告”或从材料推断。避免下游对 `null` 调用 `.strip()` 触发 RuntimeError。
5. 结果字段缺失/契约字段无法自动得出时，保留 `pending_fields` 与 `/app/work/answers.template.json`，
   不写占位符、不编造内容。

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单、`output_contract`（输出字段）
- `/input/task.md`：题面与任务要求（翻译方向、范围、格式要求以此为准）
- 材料：`/input/*.pdf`，或 `case.json` 的 `input_files` / `materials` / `files` 等字段声明；
  支持 `.pdf`、`.txt`、`.md`/`.markdown`、`.tex`、`.docx`、`.rst`

材料发现规则：

1. 优先使用 `case.json` 声明的材料路径（相对 `/input` 或 case.json 所在目录，支持绝对路径）；
2. 没有声明或声明文件不存在时，递归扫描 `/input`（排除 `task.md`、`case.json`、work/output 目录）；
3. 没有任何可用材料时：`status=failed` + `uncertainty` 说明，不编造材料。

**输出**

- `/app/output/result.json`：最终结果，必须包含
  - `case_id`
  - `output_contract` 要求的全部字段（字段名以 case.json 为准，不改写）
  - `translated_segments`（或契约别名）：可编辑 baseline 列表，字段
    `{segment_id, type, page, block_id/artifact_id, source, translation, notes, flags}`
  - `glossary`（或契约别名）：术语候选列表，`translation` 待 Agent 填写
  - `verification`（或契约别名）：核验脚手架；运行 `verify.py check` 后回写正式报告
  - `evidence`：逐段证据 `{field, page, block_id/artifact_id, segment_id, quote}`
  - `status`：`success / partial / undetermined / refused / failed`
  - `uncertainty`、`sources`（路径、SHA-256、页数、material_type）、`change_log`
- 中间产物（可复查）：
  - `/app/work/parses/<name>.parse.json` / `.parse.md` / `.report.json`
  - `/app/work/parses/<name>.segments.json`：翻译单元（段号与原文一一对应）
  - `/app/work/parses/<name>.glossary.template.json`：术语候选表
  - `/app/work/case_brief.md`：本次运行简报与下一步命令
  - `/app/work/answers.template.json`：待补答字段模板
  - `/app/work/verification_report.md`：需要人工确认的核验清单（verify 后生成）

### 文本材料的“伪文档”

非 PDF 材料会被转换成与 PDF 解析器对齐的最小结构：`pages`（伪页）、`blocks`、
`document.sections`、`document.references`。规则：

- 伪页按段落顺序生成，约 3200 字符一页；**页码不是原论文页码**，已在 `warnings` 与
  `uncertainty` 中声明。引用时以 `block_id` 与原文为准。
- `.md` 的 `#` 标题、`.tex` 的 `\section/\subsection`、`.docx` 的 Heading 样式会转成章节；
  纯文本按常见章节名与编号标题识别。
- 表格/公式没有版面对象时按文本行保留，不伪造表格结构或公式编号。
- PDF 无 PyMuPDF 的兜底模式保留 PDF 分页符作为页码，`source.material_type` 记录解析方法。

## 工作流程

### 第 1 步：确定性解析与切分（先跑，不要跳过）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：

1. 找到 `case.json` 与 `task.md`，读取 `output_contract`；
2. 发现并解析材料（PDF 或文本），按阅读顺序构建翻译单元：
   正文段落/标题/图注/表格/公式/参考文献，每个单元带 `segment_id`（s1..sn）、
   `page`、`block_id`/`artifact_id`、原文；
3. 跨页/跨栏的段落接续标 `continues_from`；表格与参考文献的内容块归入对应单元，不重复翻译；
4. 抽取术语候选表（英文 Title Case/缩写/高频词组，中文高频 n-gram/引号术语）；
5. 生成 `/app/output/result.json` 草稿（含 baseline）+ `/app/work/case_brief.md`
   + `answers.template.json` + 逐文档的 parse/segments/glossary 产物。

### 第 2 步：锁定术语表（翻译前必须完成）

```bash
P=/app/work/parses/<name>.glossary.template.json
python3 "$SKILL_DIR/scripts/query.py" --parse /app/work/parses/<name>.parse.json --summary
# 按需核对候选术语的上下文
python3 "$SKILL_DIR/scripts/query.py" --parse /app/work/parses/<name>.parse.json --grep "候选术语"
```

把候选表复制为 `/app/work/glossary.json`，逐条：

- 确认是术语的保留，填写 `translation`（译名）；非术语的删除；
- 补充候选表漏掉的重要术语（用 `query.py --grep` 确认拼写与出现次数）；
- 同一术语只填一个译名；存在多个惯用译名时选一个并写 `note` 说明弃用别名；
- 标题、摘要、正文、图注、结论中的同一术语**必须使用同一译名**。

`glossary.json` 是硬约束：之后每批翻译都要携带它，`glossary.py check` 会验证译名是否被真正使用。

### 第 3 步：逐段翻译（按 segment_id 顺序，分批推进）

```bash
S=/app/work/parses/<name>.segments.json
python3 "$SKILL_DIR/scripts/segments.py" view --segments "$S" --from s1 --to s20
# 推荐先导出待译模板，再逐段填 translation，避免手写 JSON 漏段/键名错
python3 "$SKILL_DIR/scripts/segments.py" export --segments "$S" \
  --out /app/work/answers.segments.json
```

- 按 `segment_id` 升序翻译，**不漏段、不重复、不错位**；每批记录最后已译的 segment_id；
- 推荐直接编辑 `answers.segments.json` 的 `translation` 字段；完成后交给 `segments.py merge`，
  它会按 segment_id 校验覆盖并标出未译段；
- 带 `continues_from` 的段要连同前段一起看上下文，但两段各自独立出译文；
- 译文写入 `/app/work/answers.json`，每项只需：

```json
{
  "translated_segments": [
    {"segment_id": "s1", "translation": "……",
     "notes": "「X」按术语表译为「Y」；本段长句按语义拆成两句。",
     "flags": []},
    {"segment_id": "s99", "translation": "",
     "notes": "扫描页无文字层，无法翻译。", "flags": ["未译"]}
  ],
  "glossary": [
    {"term": "benchmark", "translation": "基准测试", "confidence": "high", "count": 12,
     "first_page": 1, "first_block_id": "p1-b20", "note": "全篇统一译名"}
  ]
}
```

- 未译段（含无法翻译）的 `translation` 一律写空字符串 `""`，不要写 `null`；空字符串在 verify/contract 的未译统计中等价于 null，且不会触发下游 `.strip()` 崩溃。
- `flags` 语义：`未译`（未产出译文）、`保留原文`（参考文献条目/专名，按规则不译）、
  `保留原式`（公式）、`待核`（译不准的部分，必须配 notes 说明依据与不确定点）；
- **每完成一批就写盘** `answers.json`，不要到最后一次性写（预算保护）；
- 公式与参考文献的 baseline 已按规则保留原文；如果你翻译了它们，请在 notes 写明依据。

### 第 4 步：合并、回写、核验、校验

```bash
python3 "$SKILL_DIR/scripts/segments.py" merge --segments "$S" \
  --patch /app/work/answers.json --out /app/work/answers.full.json
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.full.json \
  --case /input/case.json
python3 "$SKILL_DIR/scripts/verify.py" check \
  --result /app/output/result.json --work /app/work \
  --case /input/case.json --glossary /app/work/glossary.json
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

- `segments.py merge`：把补丁按 segment_id 并入全量单元，未译的自动标 `未译`，产出可直接 apply 的全量列表；
- `apply`：合并 + 自动为每段生成 evidence（quote=该段原文片段）；**仍有 translation 为空的段时，
  状态保持 partial 并继续留在 pending_fields**，不会把未完成草稿标 success；
- `verify.py check`：核验数字/单位、引用与编号标记、否定与限定词、术语一致性、段落覆盖，
  报告回写 result.json 的核验字段，并生成 `verification_report.md`（需要人工确认清单）；
- `validate` 返回 `ok: true` 且 `untranslated_segments=0`、`untranslated_terms=0` 才算完成；
  报字段缺失或占位符就继续补答。

核验报告里的每一条都是**候选问题**（如“原文有数字 3.2，译文未检出”），需要逐条判断：
真问题 → 改译文重跑；假阳性（如数字改写为汉字“三点二”）→ 在 notes 说明，不必改。

### 第 5 步：保存与降级

- 时间或请求预算不足时，先保留已经写盘的部分结果（每批写盘保证有 partial 交付）；
- 无法判断/无法翻译：`translation` 留空字符串 `""`、`flags: ["未译"]`、`status=partial`，`uncertainty` 写明原因；
- 拒绝作答：`status=refused`，写明依据；
- 不要为了“看起来完整”编造原文没有的内容。

## 翻译规则（质量红线）

### 术语稳

- 译名只从 `glossary.json` 取；术语表没有的术语先加条目再翻译；
- 标题/摘要/正文/图注/结论的同一术语必须同一译名；`glossary.py check` 会逐条验证；
- 专名（人名、机构、模型名如 GPT/ResNet、数据集名）保留原文不译，`flags: ["保留原文"]`。

### 段落全

- 段号与 `segments.json` 的 segment_id 一一对应；顺序必须与原文阅读顺序一致；
- 跨页/跨栏接续段（`continues_from`）必须翻译，且译文与前后段衔接自然；
- 表格：翻译表头与题注，数据单元格保留原样；公式：`保留原式`，只翻译公式周围的说明文字；
- 参考文献条目：默认保留原文（题面明确要求翻译标题时除外），`flags: ["保留原文"]`；
- 文本材料：以 block_id 定位；伪页页码只作阅读顺序参考。

### 关系准

- 数字、单位、百分号、科学计数法原样保留（目标语言习惯需要改写时在 notes 说明）；
- 文献引用标记 `[12]`、`[3,4]`、作者-年份、`Eq.(2)`、`Fig. 3`、`Table 1`、`Section 2` 原样保留；
- 否定（not/never/without/不/非/无）、限定（only/unless/at most/仅/除非/至多）、
  因果与让步（because/although/由于/虽然）语义必须保留，不得弱化或丢失；
- 指代对象（it/they/this/该/其）翻译后指代必须仍然清晰；必要时在译文括号内补出指代对象并写 notes。

### 可核验

- 每段译文自动带 `segment_id` + `page` + `block_id`，quote 可回原文核对；
- 译不准的地方必须 `flags: ["待核"]` + notes 写清“哪里不准、为什么、建议人工如何处理”；
- 禁止静默跳段：跳过任何段都要在 notes 写原因。

## 输出契约的处理

- `case.json` 里的契约键可能是 `output_contract`、`outputContract`、`output_schema`、
  `required_outputs` 等；脚本递归查找；契约可以是字典、列表或 JSON 字符串；
- `case.json` 没有契约时，`run_case.py` 会尝试从 `task.md` 中提取 JSON 形式或
  “字段: 说明”式的输出契约（包括其中的 case_id / 翻译方向）；
- 仍找不到契约时，默认字段：`title, language_direction, translated_segments, glossary, verification`；
- 字段名不改写；`contract.py` 把常见别名映射到标准字段（如 `bilingual_segments` →
  translated_segments、`terminology_table` → glossary、`译文核验` → verification）；
- 翻译方向 `language_direction`：优先取 case.json 显式字段，其次 task.md 中的“中译英/英译中”，
  都没有才留 pending；
- 翻译类字段永远由脚本/Agent 产出，不做启发式“假装翻译”。

## 证据与诚实性规则

1. baseline 的每段自动带 evidence：quote = 该段原文前 200 字符；`validate` 校验 quote
   真的在对应 block（表格/图注/公式按 artifact_id 校验）；
2. 未译、待核、保留原文/原式都要在 flags 中标明，不许含混；
3. 扫描页没有 OCR 时：整页段标 `未译`，`uncertainty` 注明 low_text_pages；不猜文字；
4. 公式不还原 LaTeX，不翻译符号；表格空单元格保持为空；
5. **baseline 不是译文**：`translation=""` + `flags:["未译"]` 表示尚未翻译；
   禁止把 baseline 说成已完成；
6. 示例输出必须标注“示例”，不得冒充正式案例结果；
7. `sources` 保留输入材料的 SHA-256、页数与 material_type。

## 预算策略（64 请求 / 900 秒）

- 段落总量 N 大时，每批 8–12 段合并翻译；总批数 ≈ N/10，优先保证翻译批次数 < 50；
- 优先级：标题与摘要 > 契约指定的章节/区间 > 其余正文 > 图表题注 > 参考文献；
- 每批结束后立即写 `answers.json` 并（每 3–5 批）执行 apply 落盘；
- 剩余预算不足全译时：**保证已译部分的证据与术语完整**，未译段落标 `未译` 并说明，
  `status=partial` 优于超时后的空结果；
- 不要为“润色措辞”反复重译同一段；一次译准，核验报告只处理真问题。

## 异常处理

| 情况 | 处置 |
|------|------|
| 没有 case.json | 使用默认翻译字段集，`uncertainty` 说明；仍写 result.json 并返回 0 |
| 没有任何材料 | `status=failed`，`uncertainty` 写明“未解析出可用材料”；不编造 |
| 声明了不支持的材料（.doc/.html 等） | 记录不确定性；如目录中另有 PDF/文本则继续解析 |
| 文本材料（.txt/.md/.tex/.docx） | 转最小伪文档；页码为伪页并在 warnings/uncertainty 声明 |
| PDF 无文本层 / 扫描件 | 解析器标记 low_text_pages；无 OCR 时对应段 `未译` + 原因；有 Tesseract 时先 OCR 再译 |
| 缺少 PyMuPDF | 自动尝试 pdftotext / mutool / pypdf；成功则 partial + 说明，失败则 failed + 原因，均不崩溃 |
| PDF 损坏 / 加密 | 记录错误；尝试文本兜底；仍失败则 `status=failed`，不崩溃 |
| 表格/公式为图片 | 表格段保留 bbox 位置说明，`未译`；公式图片同样处理，不猜内容 |
| 参考文献无法解析 | 按 block 原文保留，不编造条目 |
| 原文残缺/语言混杂 | 逐段判断；混杂段按主要语言翻译，混杂部分 `保留原文` 并在 notes 说明 |
| 页码错乱/重复段号 | 以 segments.json 的 segment_id 为准；发现错位在 notes 报告 |
| 切分/术语步骤异常 | 单文档 try/except，降级到最小切分；错误写入 uncertainty，不中断其它文档 |
| 超长 PDF（>200 页） | 用 `--max-pages` 限制或分册，uncertainty 说明仅翻译了部分页 |

## 最小示例（示例数据，不是正式案例结果）

输入 `/input/case.json`（材料是文本时同样适用）：

```json
{
  "case_id": "example-tr-001",
  "input_files": ["example-paper.txt"],
  "source_language": "english",
  "target_language": "chinese",
  "output_contract": {
    "title": "论文标题",
    "language_direction": "翻译方向（如 en→zh）",
    "translated_segments": "段落级双语对照（segment_id/page/block_id/原文/译文/依据/标注）",
    "glossary": "术语表（术语/译名/出现次数/首次位置）",
    "verification": "译文核验报告（数字/引用/否定/术语一致性）"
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
  "case_id": "example-tr-001",
  "title": "示例论文标题",
  "language_direction": "en→zh",
  "translated_segments": [
    {"segment_id": "s1", "type": "para", "page": 1, "block_id": "p1-b0",
     "source": "This paper introduces a benchmark for document parsing.",
     "translation": "本文介绍了一个用于文档解析的基准测试。",
     "notes": "benchmark 按术语表译为「基准测试」。", "flags": []}
  ],
  "glossary": [
    {"term": "benchmark", "translation": "基准测试", "count": 12,
     "first_page": 1, "first_block_id": "p1-b20", "confidence": "high"}
  ],
  "verification": {"coverage": 1.0, "problems_total": 0},
  "evidence": [
    {"field": "translated_segments", "page": 1, "block_id": "p1-b0",
     "segment_id": "s1",
     "quote": "This paper introduces a benchmark for document parsing."}
  ],
  "status": "success",
  "uncertainty": [],
  "sources": [{"path": "/input/example-paper.txt", "sha256": "...", "pages": 1,
               "material_type": "txt"}]
}
```

实际运行时，`run_case.py` 先给出 `status=partial` 的 baseline：`translation` 为空字符串 `""`
且 `flags` 含 `未译`；Agent 逐段补译并执行 merge/apply/verify 后才会变成 success。

## 自检清单

- [ ] `result.json` 能被 `json.load` 解析
- [ ] `case_id` 与 `case.json` 一致
- [ ] `output_contract` 的字段全部存在且非空（或已在 uncertainty 说明无法判断）
- [ ] 每个翻译单元有 page + block_id/artifact_id，段号与 segments.json 一一对应
- [ ] 术语表已锁定，`glossary.py check` 无“未使用”译名
- [ ] `verify.py check` 已运行，真问题已改译文或已写 notes 说明
- [ ] `validate` 的 `untranslated_segments` 与 `untranslated_terms` 为 0
- [ ] `status` 与 `pending_fields`、未译段数量一致
- [ ] 没有 `__FILL__`、`TODO` 等占位符
- [ ] 没有把示例或预置答案写成正式案例结果

## 文件说明

- `scripts/run_case.py`：案例入口（材料发现 + 解析 + 切分 + 术语候选 + baseline + 简报；
  顶层兜底，始终写 result.json 并返回 0）
- `scripts/pdf_structure.py`：PDF 解析器（文本层、阅读顺序、章节、表格、图、公式、参考文献、OCR 检测）
- `scripts/text_structure.py`：文本/LaTeX/docx 最小伪文档解析 + PDF 文本兜底（pdftotext/mutool/pypdf）
- `scripts/segments.py`：翻译单元构建（段号、接续标记、表格/参考文献归属）、分批浏览、补丁合并
- `scripts/glossary.py`：术语候选抽取（en/zh）与锁定译名一致性校验
- `scripts/verify.py`：译文核验（数字/单位/引用标记/否定限定/术语/段落覆盖）+ 人工确认清单
- `scripts/contract.py`：契约发现、结果草稿、补丁合并（含自动证据）、校验
- `scripts/query.py`：按页/章节/关键词/block 检索原文，避免整份读入
- `src/reproduce.py`：复现入口（转交 run_case.py，始终返回 0）
- `references/output-schema.md`：结果字段说明
- `references/translation-rules.md`：翻译规则与未译标注约定
- `references/limitations.md`：失败模式与边界
- `references/local-test-run.md`：v2 本地真实运行记录
- `references/ab-comparison.md`：公开论文上的本地 A/B 对照（v1 实测，v2 沿用解析核心）
- `examples/example-case.json`、`examples/example-output.json`、`examples/example-paper.txt`：最小示例
