# LaTeX 写作与编译（latex-writing-compile v2）

面向科研稿件的 LaTeX 编译与修复 Skill：从 `.tex/.bib/.bbl/模板` 出发，做结构、公式、三线表、图注、交叉引用与参考文献检查；用 `latexmk`/`pdflatex`/`tectonic` 真实编译，定位错误的文件、行号、宏包与根因；输出可编辑源码、真实日志/预览和契约化 `result.json`。

v2 重点修复评测运行时崩溃：入口 `run_case.py` 与 `src/reproduce.py` 在任何输入下都写出 `result.json` 并返回 0；无 TeX 引擎时保留源码/静态分析/修复计划并标 `partial`；材料发现支持 `.tex/.bib/.bbl/.cls/.sty` + PDF/MD/TXT。

## 目录结构

```
skill/
├── SKILL.md                     # Agent 入口（何时用、流程、契约、诚实性）
├── README.md                    # 本文件
├── GITHUB_URL.txt               # 公开仓库链接
├── characterization.json        # 已知失败模式与边界（含 crash_safety）
├── scripts/
│   ├── latex_analyzer.py        # 工程发现 + 静态分析 + 编译驱动 + 日志诊断
│   ├── run_case.py              # 案例入口：case.json → result.json + 产物（永不崩溃）
│   ├── contract.py              # 契约发现 / 草稿 / 补答 / 校验
│   ├── patch_tex.py             # 安全应用源码补丁（changes.json）
│   ├── query.py                 # 检索分析结果与源码
│   └── selftest.py              # 68 项内置自测
├── src/
│   └── reproduce.py             # 等价复现入口（转交 run_case.py；无产物时补写最小 failed 结果）
├── references/
│   ├── output-schema.md         # result.json 字段与状态语义
│   ├── compile-errors.md        # 错误分类/根因/修复表
│   ├── template-checklist.md    # 模板必填项与人工核对
│   ├── limitations.md           # 失败模式与边界
│   ├── local-test-run.md        # 本地真实运行记录（v2，含 Harbor 布局模拟）
│   └── ab-comparison.md         # 公开 arXiv 源码对照
└── examples/
    ├── example-case.json        # 最小输入（示例）
    ├── example-output.json      # 最小输出（示例）
    └── example-fixes.json       # 补丁格式（示例）
```

## 依赖

- Python 3.8+（仅标准库；不联网、不安装包）
- 可选：`pdfinfo`/`pdftoppm`（页数与 PNG 预览）、`pdftotext`/PyMuPDF/pypdf（PDF 取文本）、
  缺失时自动降级
- TeX 引擎（自动检测，按优先级）：`latexmk`、`pdflatex`、`xelatex`、`lualatex`、`tectonic`
- 缺少 TeX 引擎时：静态分析与可编辑源码照常产出，`status=partial`，**不伪造日志/PDF**

检查环境：

```bash
for t in latexmk pdflatex xelatex lualatex tectonic bibtex biber pdftotext; do
  printf '%-10s ' "$t"; command -v "$t" || echo "-"
done
```

## 快速开始

```bash
export SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || export SKILL_DIR="/app/submission"

# 0. 零参数也可运行（默认 /input、/app/output、/app/work；不可写时自动降级）
python3 "$SKILL_DIR/scripts/run_case.py"

# 1. 分析 + 真实编译 + 生成契约草稿
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work

# 1b. 等价入口
python3 "$SKILL_DIR/src/reproduce.py"

# 2. 读简报与修复计划
sed -n '1,140p' /app/work/case_brief.md
sed -n '1,180p' /app/output/fix_plan.md

# 3. 应用补丁并复编（示例补丁见 examples/example-fixes.json）
python3 "$SKILL_DIR/scripts/patch_tex.py" --project /app/output/latex \
  --patches /app/output/fixes.json --report /app/output/latex/changes.json
python3 "$SKILL_DIR/scripts/run_case.py" --input /input \
  --project-dir /app/output/latex --no-copy-source \
  --output /app/output --work /app/work

# 4. 补答 pending 字段并校验
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

## 产物

| 路径 | 内容 |
|------|------|
| `/app/output/result.json` | 契约字段、`case_id`、`status`、`compile`、`evidence`、`uncertainty`、`sources` |
| `/app/output/latex/` | 可编辑工程源码（保留 `\input` 子文件、图片、`.bib/.bbl`） |
| `/app/output/logs/compile.txt` | 真实编译日志（首行 provenance；或输入日志） |
| `/app/output/preview/` | 真实编译的 PDF/首页 PNG；无引擎时不生成 |
| `/app/output/fix_plan.md` | 按优先级排列的修复步骤与复现命令 |
| `/app/work/case_brief.md` | 本次运行简报、编译状态、待补答字段 |
| `/app/work/analysis/analysis.json` | 完整静态分析（章节/公式/表格/图/引用/问题） |
| `/app/work/corpus.json` | 证据回查语料（源码/日志） |
| `/app/work/error_trace.txt` | 仅入口发生未预期异常时出现（不向 stderr 打印） |

## 能力范围

- **编译**：latexmk → pdflatex（含 bibtex/biber 多遍）→ xelatex/lualatex → tectonic；记录版本、命令、轮次、返回码、耗时
- **错误诊断**：30+ 类错误模板，定位 `file:line`、宏包、根因、修复动作；级联错误标记 `cascade_of`
- **静态检查**：章节层级、公式环境/编号、表格列数/三线表/缩放、图注/图片文件、`\label`/`\ref`、`\cite` 与 `.bib/.bbl`、宏包重复/选项冲突/缺失、环境配对、花括号平衡
- **抗误报**：遮蔽 `verbatim`/`lstlisting`/`minted`/`\verb` 内容；条件分支（`\if...\else`）中的重复宏包不报冲突；`.bbl` 作为合法文献来源
- **修复闭环**：`patch_tex.py` 安全补丁 + `changes.json`（前后 SHA-256/diff）+ 复编验证
- **材料兜底**：只有 PDF/MD/TXT 时生成可编辑 `main.tex` 初稿脚手架（确定性转义/分段/标题映射，明确标注来源）
- **入口容错**：模块导入失败、未知参数、空输入、输出目录不可写、顶层异常都不会让 Harbor 崩溃

## 自测

```bash
python3 "$SKILL_DIR/scripts/selftest.py"
# 68/68 passed
```

自测覆盖：错误分类 22 类、日志定位与级联、verbatim/`\verb` 遮蔽、条件宏包、`.bbl` 引用、表格列数、契约补答/校验、补丁安全匹配，以及 v2 的入口参数容错、契约降级、LaTeX 转义、材料初稿生成、顶层异常兜底。

## 适用范围与限制

- 适合期刊/会议/学位论文模板下的编译修复、引用/交叉引用、三线表与图注检查
- 不适合：需要联网安装宏包/字体、需要训练版面模型、只有扫描 PDF 的任务
- 静态检查是启发式；以真实编译日志为准
- 编译成功只证明“可编译”，公式语义、数值与引用语境仍需人工核对
- PDF/MD/TXT → LaTeX 是确定性的文本转换，不还原版式/图表/公式语义
- 详见 `references/limitations.md`

## 维护与来源

- 版本：2.0.0
- 运行记录：`references/local-test-run.md`（v2 本地测试：Harbor 布局模拟、无引擎、空输入、损坏 tex、模块损坏等）
- 对照实验：`references/ab-comparison.md`
- 公开仓库：见 `GITHUB_URL.txt`

