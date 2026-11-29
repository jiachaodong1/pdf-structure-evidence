---
name: latex-writing-compile
description: LaTeX 写作与编译修复 Skill。读取 .tex/.bib/.bbl/模板与真实编译日志，做章节/公式/三线表/图注/交叉引用/参考文献的静态检查，定位编译错误的文件、行号、宏包与根因，给出可操作修复并用 latexmk/pdflatex/tectonic 重新编译验证；输出可编辑 .tex、真实日志/预览和契约化 result.json。Use when the task involves LaTeX source editing, fixing compile errors or warnings, equations/tables/figures/captions, cross-references and BibTeX/biblatex citations, journal template adaptation, three-line tables, overfull boxes, or reproducible PDF builds with real logs/previews.
---

# LaTeX 写作与编译（契约驱动、真实日志、可编辑源码）

## 什么时候用

任务涉及以下任意一项时使用本 Skill：

- 修复 LaTeX 编译错误/警告：缺宏包、未定义命令、数学模式、环境不配对、表格列数、字体/编码、参考文献后端
- 在指定模板（article/elsarticle/IEEEtran/revtex/acmart/学位论文等）下把已有稿件编译通过
- 公式与编号、三线表、图注、`\label`/`\ref`、`\cite`/`.bib`/`.bbl` 的检查与修改
- 交付可继续编辑的 `.tex` 源码，并保留真实编译日志与 PDF/PNG 预览
- 需要说明 TeX 发行版、宏包、编译命令与轮次，让他人可复现构建
- 依据材料改写/补写 LaTeX 内容后，必须验证“能编译且引用收敛”

不适用：需要联网安装宏包/字体且环境禁止联网；需要训练版面模型；无任何源码只有扫描 PDF 的写作任务。

## 必须执行（否则结果会停在 partial）

1. 先运行 `run_case.py`，不要跳过确定性分析与真实编译尝试。
2. 读 `/app/work/case_brief.md`、`/app/output/fix_plan.md` 和 `/app/work/analysis/analysis.json`。
3. 若 `pending_fields` 非空，**逐字段回答，不能留 null**；补答模板在 `/app/work/answers.template.json`。
4. 修编译错误时：**先修根因错误（severity=error）**，忽略 `is_cascade=true` 的级联信息；用 `patch_tex.py` 应用补丁后，以 `--project-dir /app/output/latex --no-copy-source` 重新运行并重新编译。
5. `contract.py apply` 后必须运行 `validate`；`status=success` 只在本 Skill 真实编译成功时成立；输入日志即使显示成功，也只能 `partial` 并注明未本地复现。
6. 没有 TeX 引擎时保持 `status=partial`，如实写“编译不可用”，**不要伪造日志或 PDF**。
7. 不编造材料中没有的作者、数值、引用或结论；模板必填项缺失时写入 uncertainty。

## 运行环境

- Python 3.8+，仅标准库；可选 PyMuPDF / `pdfinfo` / `pdftoppm` 仅用于页数与预览
- TeX 引擎（按优先级自动检测）：`latexmk` → `pdflatex` → `xelatex` → `lualatex` → `tectonic`
- 不联网、不自动安装宏包；缺少引擎或宏包时明确报告，不伪造
- 评测环境 Skill 通常安装在 `/skills/weekly-skill`：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：`case_id`、材料清单、`output_contract`；可能内联 `latex_source`/`compile_log`
- `/input/task.md`：题面、模板要求、需要改写的章节/数据
- 工程材料：`*.tex`、`*.bib`、`*.bbl`、`*.cls`、`*.sty`、图片、输入编译日志、预览 PDF

**输出（/app/output）**

- `result.json`：契约字段 + `case_id` + `status` + `uncertainty` + `sources` + `compile` + `evidence`
- `latex/`：可编辑工程源码（保留目录结构、图片与 .bib/.bbl）
- `logs/compile.txt`：真实编译日志（或输入日志，首行注明 provenance）
- `preview/main.pdf`、`preview/main.png`：真实编译产物的预览；无引擎时明确不生成
- `analysis.json`（工作目录）、`fix_plan.md`、`fix_plan.json`、`fixes.template.json`
- `/app/work/case_brief.md`、`answers.template.json`、`corpus.json`

## 工作流程

### 第 1 步：分析 + 编译（先跑）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：

1. 定位 `case.json`/`task.md`，发现主 `.tex`（含 `\documentclass`/`\begin{document}` 优先）、子文件、`.bib`、`.bbl`、`.cls/.sty`、日志与预览
2. 复制到 `/app/work/build`，做静态分析：
   - 章节层级、公式环境与编号、表格列格式/行 `&` 数/三线表、图注与图片文件
   - `\label`/`\ref` 的重复、缺失、未使用；`\cite` 与 `.bib`/`.bbl`/`\bibitem` 的双向映射
   - 宏包重复/选项冲突（跳过 `\if...\else` 分支）、宏包缺失、环境配对、花括号平衡
   - **遮蔽 `verbatim`/`lstlisting`/`minted` 与 `\verb|...|` 内容**，避免把示例命令当真实结构
3. 检测 TeX 引擎并真实编译：优先 `latexmk -pdf -interaction=nonstopmode -file-line-error`，否则 `pdflatex` 多遍 + `bibtex`/`biber`，或 `tectonic`
4. 解析真实日志：错误定位到文件/行/宏包，分类根因并给出修复；标记级联错误
5. 生成契约草稿、`fix_plan.md`、`answers.template.json`、可编辑源码与预览

### 第 2 步：按根因修复

```bash
# 读简报/修复计划（前几条就是优先修复项）
sed -n '1,120p' /app/work/case_brief.md
sed -n '1,160p' /app/output/fix_plan.md
```

把补丁写入 `/app/output/fixes.json`（格式见 `examples/example-fixes.json`）：

```json
{
  "patches": [
    {"file": "main.tex", "line": 8,
     "old": "\\usepackage{amsmath}",
     "new": "\\usepackage{amsmath}\n\\usepackage{booktabs}",
     "rationale": "表格使用 \\toprule，需加载 booktabs"},
    {"file": "sections/method.tex", "line": 25,
     "old": "value x_i", "new": "value $x_i$",
     "rationale": "文本模式下的 _ 触发 Missing $ inserted"}
  ]
}
```

```bash
python3 "$SKILL_DIR/scripts/patch_tex.py" --project /app/output/latex \
  --patches /app/output/fixes.json --report /app/output/latex/changes.json
```

`patch_tex.py` 只改项目内普通文件，`old` 必须唯一匹配（多匹配需 `occurrence` 或 `line`），拒绝 `..`/绝对路径/符号链接；每条修改写入 `changes.json`（含前后 SHA-256 与 diff 预览）。

修复后重检并重新编译（不覆盖已修改源码）：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input \
  --project-dir /app/output/latex --no-copy-source \
  --output /app/output --work /app/work
```

建议最多 3 轮：每轮只修一批根因错误，观察日志是否减少；不要在模板类文件缺失时改 `\documentclass` 冒充模板。

### 第 3 步：补答契约字段

读 `/app/work/case_brief.md` 与 `/app/work/answers.template.json`，按需检索：

```bash
python3 "$SKILL_DIR/scripts/query.py" --analysis /app/work/analysis/analysis.json \
  --corpus /app/work/corpus.json --summary
python3 "$SKILL_DIR/scripts/query.py" --analysis /app/work/analysis/analysis.json \
  --corpus /app/work/corpus.json --errors --severity error
python3 "$SKILL_DIR/scripts/query.py" --analysis /app/work/analysis/analysis.json \
  --corpus /app/work/corpus.json --grep "关键术语" --limit 8
python3 "$SKILL_DIR/scripts/query.py" --analysis /app/work/analysis/analysis.json \
  --corpus /app/work/corpus.json --file main.tex --line 42 --context 4
```

把答案写入 `/app/work/answers.json`，结论附证据（`path` + `line` + 原文 `quote`）：

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

`validate` 返回 `ok: true` 且 `pending_fields` 为空才算完成；`status` 由真实编译状态决定，不能手写 success 掩盖失败。

> 注意：`run_case.py` 每次都会重建 `result.json`。**先完成修复/编译循环，再做契约补答**；如果补答后又重跑了 `run_case.py`，需要重新执行一次 `contract.py apply`（`answers.json` 保留，补答不会丢）。

## 写作/改写任务怎么落地

如果 `task.md` 要求的是“写一节/改写/翻译/补图表/迁模板”，而不是单纯修编译错误，按以下方式把内容工作与可编译验证结合：

1. **读题与定位**：从 `task.md` 提取目标章节、受众、文体、格式约束；用 `query.py --structure/--grep` 找到对应文件和现有段落，不要凭空新建与模板冲突的结构。
2. **事实来源**：只使用 `/input` 材料中的事实、数字、术语与引用；每条新增/修改的关键论断保留来源（`path` + `line` + `quote`）。材料没有的数字/结论写入 `uncertainty`，不编造。
3. **模板优先**：沿用模板已有的 `\section`/自定义命令/环境；不要为了“能编译”替换文档类或删模板必填项。自定义命令可先 `query.py --grep` 在 `.cls/.sty` 中查定义。
4. **结构化写作**：公式用 `equation/align` 并加唯一 `\label`；表格用 booktabs 三线表，列格式与 `&` 数一致；图必须有 caption 与 label；引用只用 `.bib/.bbl` 中存在的 key。
5. **编辑方式**：优先把改动写成 `fixes.json` 并用 `patch_tex.py` 应用（自动记录 `changes.json` 的前后哈希/diff）；确需直接编辑时，也要在 `changes` 中说明改了什么。
6. **编译验证**：每次写完一节就重跑 `run_case.py --project-dir /app/output/latex --no-copy-source`，修根因错误，直到编译成功或明确阻塞。
7. **契约补答**：任务要求的“修改说明/人工确认项/未解决问题”写入 `answers.json`，附证据；不要用模板套话代替真实说明。

## 编译引擎与可复现命令

| 引擎 | 本 Skill 使用的命令 | 轮次 |
|------|---------------------|------|
| latexmk | `latexmk -pdf -interaction=nonstopmode -file-line-error -f main.tex` | latexmk 自动多遍 |
| pdflatex | `pdflatex -interaction=nonstopmode -file-line-error main.tex`，按 `.aux` 需要运行 `bibtex`/`biber`，再编译 2 遍 | 1 + 2 |
| tectonic | `tectonic -X compile main.tex --keep-logs`（旧版回退 `tectonic main.tex --keep-logs`） | 1 |
| xelatex/lualatex | 同 pdflatex | 1 + 2 |

- 引擎选择：`case.json` 的 `engine/compiler` 提示 > 源码特征（`fontspec`/`unicode-math`/`ctex` → XeLaTeX；`luacode`/`directlua` → LuaLaTeX），否则 latexmk -pdf
- 记录引擎版本、驱动、完整命令、返回码、耗时、日志路径、PDF SHA-256 与页数；日志中的 TeX/宏包/文档类版本写入 `compile.package_versions`
- 日志 provenance 明确写 `compile`（本 Skill 编译）或 `input`（平台提供），不得混用
- 不启用 `-shell-escape`；需要外部命令的模板在 uncertainty 标注

## 错误分类与修复（节选）

| 日志特征 | 根因 | 修复方向 |
|----------|------|----------|
| `File 'x.sty' not found` | 宏包未安装/未随模板提供 | `tlmgr install x` 或放入模板 .sty；不要删功能代码 |
| `File 'x.cls' not found` | 文档类缺失/模板版本不符 | 安装模板类或放入 .cls；不要改 article 冒充 |
| `Undefined control sequence` + `l.N \foo` | 宏包未加载/拼写/模式错误 | 按宏表加载宏包（`\toprule`→booktabs 等）或修正命令 |
| `Missing $ inserted` | 数学符号在文本模式 | `$...$` 包裹；转义 `_ ^ & #` |
| `Environment ... undefined` | 环境所需宏包未加载 | align→amsmath、tabularx→tabularx、longtable→longtable |
| `\begin{X} ... ended by \end{Y}` | 环境嵌套/漏写 `\end` | 后进先出配对；检查分段/子文件边界 |
| `Extra alignment tab` | 列格式与 `&` 数不一致 | 增删 `&`；跨列用 `\multicolumn` |
| `Missing \item` | 列表环境无 `\item` | 列表内先写 `\item` |
| `Unicode character ... not set up` | 编码/字体不支持 | inputenc/fontspec/ctex，或替换字符 |
| `Option clash for package` | 同宏包不同选项重复加载 | 合并选项到第一次加载（条件分支除外） |
| `Citation 'k' undefined` | .bib 缺条目或未跑 bibtex/biber | 补条目/修 key；bibtex/biber 后重编译两遍 |
| `Reference 'k' undefined` | label 缺失/拼写/轮次不足 | 对齐 label/ref；重编译两遍 |
| `Wrong DVI mode driver option` | 引擎与 hyperref 驱动不符 | 用 pdflatex，或按 iftex 分支选驱动 |
| `Emergency stop` / `Fatal error` | 通常是前一条错误的后果 | 先修前一个根因；看 `cascade_of` |

完整 30+ 类见 `references/compile-errors.md`。

## 静态检查做了什么（与题目四个问题对应）

| 题目关注 | 本 Skill 的能力 | 输出位置 |
|----------|----------------|---------|
| 编译得通 | 真实编译；日志定位文件/行/宏包；根因分类；级联标记；修复后用同一引擎复编 | `compile`、`compile_log`、`compile_errors` |
| 改得对 | 公式环境/编号/标签、表格列格式与行数、图注/图片、`\ref` 与 `\cite` 双向检查、三线表建议 | `equations`、`tables`、`figures`、`cross_references`、`citations` |
| 交得可用 | 交付完整可编辑工程（含图片/.bib/.bbl）而非 PDF 片段；补丁有 diff 与哈希 | `/app/output/latex`、`changes` |
| 复现得了 | 记录引擎版本、命令、轮次、日志、PDF 哈希；提供一键重跑命令 | `compile`、`fix_plan.md` |

## 输出契约的处理

- 契约键支持 `output_contract`/`outputContract`/`output_schema`/`required_outputs`/`outputs` 等，递归查找
- 字段名不改名；别名映射到 LaTeX 标准字段（`latex_source`/`tex_source`/`源码`、`compile_log`/`编译日志`、`compile_errors`/`errors`、`structure`/`文档结构`、`preview`/`预览`、`fix_plan`/`修复方案`、`changes`/`修改记录` 等）
- 结构字段自动填；题面主观问题（如修复依据、人工确认项）留 `pending_fields` 并生成补答模板
- 契约缺失时使用默认字段：`latex_source, structure, compile, compile_log, compile_errors, preview, evidence`
- 空列表（无表格/无错误）是合法结果，不会误判为待补答

## 证据与诚实性规则

1. 每条关键结论给 `path` + `line`（有则给）+ `quote`；`validate` 会把 quote 与源文件/日志归一化比对
2. 编译日志必须来自真实执行或平台输入，并在 `compile.log_source` 标注；`input` 不等于本 Skill 复现
3. 无 TeX 引擎：不生成 PDF、不伪造日志，`status=partial`，uncertainty 写明“编译不可用”
4. 编译成功只证明可编译；公式语义、表格数值与引用语境仍需人工核对，写入 uncertainty
5. 材料不足/模板必填项缺失/宏包版本不明：明确标注，不编造
6. 示例输出必须标注“示例”，不得冒充正式案例结果
7. `sources` 保留输入文件 SHA-256；`changes` 保留补丁前后哈希与 diff

## 限制（必须如实告知）

- 静态分析是启发式：宏包来源、模板必填项、表格列数、花括号平衡可能有误报；以编译器日志为准
- 宏包内部错误只能定位到宏包文件与行（如 `hyperref.sty:4018`），根因仍需结合源码判断
- 自定义 `.cls/.sty` 的语义无法完全理解；条件编译（`\if...`）只做保守跳过
- 复杂表格（合并单元格、多行表头、跨页续表）只检查列数/三线表/缩放，不重排内容
- 复杂公式不做语义等价证明；只检查环境、编号、标签与编译
- 无引擎/宏包缺失/字体缺失时无法产出真实 PDF；需要用户或平台补齐环境
- 超长工程（>200 文件）建议限制范围；900 秒预算内优先修复根因错误

## 最小示例（示例，不是正式案例结果）

输入 `/input/case.json`（示例，`latex_source` 内联）：

```json
{
  "case_id": "example-latex-001",
  "output_contract": {
    "latex_source": "主 .tex 源码",
    "compile_errors": "编译错误定位与修复建议",
    "preview": "预览文件信息",
    "fix_rationale": "修复依据与未解决问题",
    "evidence": "证据"
  },
  "latex_source": "\\documentclass{article}\n\\begin{document}\nText x_i \\end{document}\n",
  "compile_log": "! Missing $ inserted.\nl.3 Text x_i\n"
}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

示意输出（`/app/output/result.json` 节选，已标注为示例）：

```json
{
  "case_id": "example-latex-001",
  "latex_source": "\\documentclass{article}\n\\begin{document}\nText x_i \\end{document}\n",
  "compile_errors": [
    {"id": "err-001", "severity": "error", "category": "math_mode",
     "file": "main.tex", "line": 3, "message": "Missing $ inserted.",
     "root_cause": "数学符号/上下标出现在文本模式（未用 $...$ 包裹）",
     "fix": "给数学内容加 $...$ 或 \\(...\\)；正文中的 _ ^ & # 需转义。",
     "is_cascade": false}
  ],
  "preview": {"available": false, "reason": "本机未检测到 TeX 引擎，未生成 PDF"},
  "evidence": [{"field": "compile_errors", "path": "main.tex", "line": 3,
                "quote": "Text x_i"}],
  "status": "partial",
  "uncertainty": [{"note": "本机未检测到 TeX 引擎，未执行编译；这是静态分析结果，不是编译通过的证据。"}]
}
```

## 自检清单

- [ ] `result.json` 可 `json.load`，`case_id` 与 `case.json` 一致
- [ ] 契约字段全部存在且非空（或已写明无法判断）
- [ ] `status` 与真实编译状态一致；无引擎/失败没有写成 success
- [ ] `compile.log_source` 为 `compile`/`input`/`none`，与日志首行一致
- [ ] 每条 evidence 的 quote 能在对应源文件/日志中找到（`validate` 通过）
- [ ] `uncertainty` 包含引擎不可用、编译失败、启发式字段、人工确认项
- [ ] `/app/output/latex` 是可继续编辑的完整工程，不是截图/片段
- [ ] 没有 `__FILL__`/`TODO` 占位符；没有编造引用/数值
- [ ] 修复轮次与命令已记录（`compile.commands`、`changes`）

## 文件说明

- `scripts/latex_analyzer.py`：工程发现、静态分析（verbatim 遮蔽、公式/表格/图/引用/标签/宏包）、编译驱动、日志诊断
- `scripts/run_case.py`：案例入口（分析 + 编译 + 契约结果 + 修复计划 + 预览）
- `scripts/contract.py`：契约发现、结果草稿、补答合并、证据校验
- `scripts/patch_tex.py`：安全应用补丁，写 `changes.json`
- `scripts/query.py`：按摘要/错误/结构/关键词/文件行号检索
- `scripts/selftest.py`：48 项内置自测（不联网、不编译）
- `references/output-schema.md`：结果字段与状态语义
- `references/compile-errors.md`：错误分类、根因与修复表
- `references/template-checklist.md`：常见模板必填项与人工核对清单
- `references/limitations.md`：失败模式与边界
- `references/local-test-run.md`：本地真实运行记录（含真实编译）
- `references/ab-comparison.md`：公开 arXiv 源码上的对照实验
- `examples/example-case.json`、`example-output.json`、`example-fixes.json`：最小示例（示例数据）
