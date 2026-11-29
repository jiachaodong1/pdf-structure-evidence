# 本地测试记录（v2，2026-11-29）

环境：WSL2，Python 3.14.4，系统 `python3` 无 PyMuPDF；`pdftotext`/`pdfinfo`/`pdftoppm` 可用；
**本机没有 TeX 引擎**（`latexmk/pdflatex/xelatex/lualatex/tectonic` 均未安装）。
Skill 目录：`tasks/writing-05-latex-v2/skill`；测试材料为 v1 mock 与自建文本/PDF
（不随 Skill 提交，与平台正式案例无关）。以下数字全部来自本次实际运行。

## 测试 1：v1 mock（正常 tex + 输入编译日志 + 无引擎）

- 输入：`mock/input/`（`case.json`、`main.tex`、`refs.bib`、`compile-log.txt`）
- 命令：`run_case.py --input ... --output ... --work ...`
- 结果：退出码 0，stderr 0 字节；`status=partial`；
  `compile.available=false`、`executed=false`、`log_source=input`；
  解析输入日志得到 4 个根因错误（undefined_control_sequence / math_mode /
  table_alignment / list_structure）与 3 条警告；`fix_plan.md` 生成；
  `preview.available=false` 且带 reason；`fix_rationale` 自动生成 baseline，
  明确写“尚未经编译验证”；`pending_fields=[]`；`/app/output/latex/main.tex`、
  `logs/compile.txt`、`analysis/analysis.json` 均生成；耗时 0.7s。
- 结论：无引擎时保留源码/静态分析/修复计划，不伪造 PDF/日志。

## 测试 2：空输入 / 无 case.json

- 空目录：退出码 0；`status=failed`；`case_id=unknown-case`；result.json 正常写出。
- `case.json` 为非法 JSON：记录“case.json 解析失败”，继续扫描材料；退出码 0。
- 完全没有材料：`status=failed`，uncertainty 写明“未发现任何材料”，不编造。

## 测试 3：损坏 tex（语法/结构错误）

- 自建 `main.tex`：`\begin{table}` 未闭合、表格列数不一致、文本模式 `x_i`、`\unknowncmd`。
- 结果：退出码 0；`status=partial`；静态/输入日志错误均可定位到 `file:line`；
  `latex_source` 为可编辑源码；`preview.available=false` 且带 reason。

## 测试 4：只有 Markdown（无 .tex）

- 自建 `paper.md`（一级标题 + `##` 章节 + 列表 + `x & y_1 50%`）。
- 结果：退出码 0；`status=partial`；生成 `main.tex` 初稿：
  `\documentclass`、`\title` 取一级标题、`##` → `\subsection*`、列表 → `itemize`、
  `& _ %` 全部转义；`uncertainty` 声明“初稿脚手架，不是正式稿件”；stderr 0 字节。

## 测试 5：只有 PDF（无 .tex）

- 输入：`/usr/share/doc/libtasn1-doc/libtasn1.pdf`（公开系统文档）作为材料。
- 结果：退出码 0；`status=partial`；`pdftotext` 抽取文本并转成 `main.tex` 初稿
  （>2000 字符）；`verification.draft_from_materials=true`；stderr 0 字节。

## 测试 6：无 site-packages / 无 PyMuPDF（`python3 -I -S`）

- 输入同测试 1；`-I -S` 禁用 site-packages。
- 结果：退出码 0；`status=partial`；stderr 0 字节；analysis/契约/日志流程完整。
- 结论：缺少可选依赖不再触发运行时崩溃。

## 测试 7：参数与入口容错

| 场景 | 结果 |
|------|------|
| 未知参数 `--bogus-flag x` + 非法 `--timeout abc` | 退出码 0；stderr 0 字节（argparse usage 被吞掉）；显式 `--input` 被回收 |
| 零参数（cwd 为输入目录，无 `/input`） | 退出码 0；自动使用当前目录；result.json 写到可用输出目录；`case_id` 正确 |
| `--input /nonexistent` | 退出码 0；降级到当前目录扫描；result.json 写出 |
| `--output` 指向一个普通文件 | 退出码 0；降级到 `./output`/`/tmp`；stderr 0 字节 |
| `src/reproduce.py` 显式参数 / 零参数 | 退出码 0；result.json 正常 |
| `--help` | 只打印帮助并返回 0，不触发案例运行 |

## 测试 8：模块损坏降级

- 把 Skill 复制到临时目录，将 `latex_analyzer.py` 替换为 `raise RuntimeError`：
  退出码 0；result.json 写出；uncertainty 记录 import_errors；`compile.executed=false`；
  stderr 0 字节。
- 将 `contract.py` 替换为 `raise RuntimeError`：退出码 0；`manual_result` 输出
  `case_id`、`latex_source`、`compile_errors`、`preview`、`fix_rationale` 等字段；
  `status=partial`；stderr 0 字节。

## 测试 9：补丁闭环（mock）

- `patch_tex.py` 应用 7 条补丁全部成功（唯一匹配/按行插入/越界拒绝）；
  重跑 `run_case.py --project-dir /app/output/latex --no-copy-source`：
  `change_log` 携带 7 条补丁记录，`latex_source` 含 `\usepackage{booktabs}`；
  无引擎仍 `status=partial`，不伪造编译成功。
- `contract.py apply` + `validate`：`ok=true`；`pending_fields=[]`；stderr 0 字节。

## 测试 10：编译路径（**假引擎，不是真实 TeX**）

本机没有 TeX 引擎，因此用 shell 脚本冒充 `pdflatex` 验证代码路径（**不声称真实 TeX 编译**）：

- 成功路径：假引擎生成 `main.aux/main.log/main.pdf`（PDF 用系统公开 PDF 占位）并返回 0。
  结果：`compile.executed=true`、`success=true`、`engine=pdflatex`、
  `log_source=compile`、`logs/compile.txt` 首行 provenance=compile、
  `preview.available=true`（`rendered_from=compile`）、`status=success`、
  `pending_fields=[]`；stderr 0 字节。
- 失败路径：假引擎写含 `! Undefined control sequence` / `! Missing $ inserted` 的日志并返回 1。
  结果：`executed=true`、`success=false`；解析出 `undefined_control_sequence` 等根因；
  `status=partial`；`preview.available=false`；uncertainty 写明编译未成功。
- `--no-compile`：`executed=false`、`available=true`、`status=partial`。

> 说明：以上只验证本 Skill 的编译驱动、日志解析、预览与状态判定代码路径；
> 真实 TeX 发行版下的编译成功/失败需在评测镜像或用户环境复验。

## 测试 11：Harbor 布局模拟（bwrap）

用 `bwrap --tmpfs /` 重建根文件系统（绑定 `/usr`、`/etc`、`/home`），并挂载：
`/skills/weekly-skill`（Skill 副本）、`/input`（案例输入）、`/app/output`、`/app/work`。
使用默认参数运行：

| 场景 | 退出码 | 结果 |
|------|--------|------|
| 正常 tex（默认参数） | 0 | partial；`/app/output/latex/main.tex`、`/app/work/analysis/analysis.json` 生成；stderr 0 |
| 空 `/input` | 0 | failed；result.json 写出；stderr 0 |
| `src/reproduce.py` 默认入口 | 0 | partial；stderr 0 |
| 不挂载 `/input` | 0 | failed；result.json 写到 `/app/output` |
| `/app/submission` 旧路径入口 | 0 | result.json 写出 |

bwrap 内 Skill 目录只读，运行后 Skill 内无 `__pycache__`。

## 测试 12：内置自测

- `python3 scripts/selftest.py`：**68/68 passed**，不联网、不编译。
- 覆盖：22 类日志错误分类、日志定位/级联、verbatim/`\verb` 遮蔽、条件宏包、
  `.bbl` 文献来源、表格列数、契约补答/校验、补丁安全匹配，以及 v2 的
  入口参数容错、契约降级、LaTeX 转义、材料初稿生成、顶层异常兜底。

## 已知未解决（如实记录）

- 本机无 TeX 引擎，未能在真实 TeX Live/Tectonic 下复验成功编译；评测镜像若有
  `latex-compiler`，成功路径应按测试 10 的代码路径工作，但仍需以真实日志为准。
- PDF 取文本依赖 `pdftotext`/PyMuPDF/pypdf；扫描件无文本层时如实 failed，不做 OCR。
- PDF/MD/TXT → LaTeX 是确定性文本转换，不还原版式、图表结构与公式语义。
- 静态检查是启发式，复杂模板/宏包语义需人工核对或真实编译确认。
