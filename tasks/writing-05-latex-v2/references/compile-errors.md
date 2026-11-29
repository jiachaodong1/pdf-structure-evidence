# 编译错误分类、根因与修复

本表由 `latex_analyzer._error_template` 与 `_category_of` 实现；日志解析优先使用 `-file-line-error` 的 `file:line:` 前缀，其次用 TeX 日志的 `l.N` 与文件栈启发式。

## 1. 分级与处置顺序

1. **根因错误（severity=error）**：必须修；按日志顺序或 `fix_plan.md` 优先级处理。
2. **级联错误（is_cascade=true）**：由前一个致命错误/`Emergency stop` 引起；看 `cascade_of`，不要逐条修。
3. **警告（warning）**：不阻断编译，但影响交叉引用/排版质量；逐类确认。
4. **信息（info）**：静态风格建议（未用标签、`$$`、未引用条目等）。

`Emergency stop`、`Fatal error occurred`、`No pages of output` 若前面已有根因错误，会标记为级联，根因计数不计它。

## 2. 错误分类表

| category | 典型日志 | 根因 | 可操作修复 |
|----------|----------|------|------------|
| `missing_package` | `File 'siunitx.sty' not found` | 宏包未安装/模板未附带/路径不对 | `tlmgr install siunitx`（包名可能不同，用 `tlmgr search --global --file siunitx.sty`）；或把模板 .sty 放到工程目录 |
| `missing_class` | `File 'elsarticle.cls' not found` | 文档类缺失/模板版本不符 | 安装模板类或放入 .cls；不要改 `article` 冒充模板 |
| `undefined_control_sequence` | `! Undefined control sequence.` + `l.N \toprule` | 宏包未加载、命令拼写错误、导言区/正文错位 | 查宏表加载宏包（`\toprule`→booktabs、`\mathbb`→amssymb、`\SI`→siunitx、`\citep`→natbib 等）；或定义/改拼写 |
| `math_mode` | `Missing $ inserted` / `Bad math environment delimiter` / `Double superscript` | 数学符号在文本模式或定界符不配对 | 用 `$...$`/`\(...\)`/equation 包裹；`^`/`_` 用 `{}` 分组 |
| `brace_mismatch` | `Missing } inserted` / `Extra }` / `Runaway argument` / `Paragraph ended before ... complete` | 花括号不配对、宏参数未闭合 | 从报错行向上找最近的未闭合 `{`；检查中文标点、未转义 `%`、`\{ \}` |
| `environment_mismatch` | `\begin{table} ... ended by \end{document}` / `Environment ... undefined` | 环境嵌套错、漏 `\end`、环境所需宏包未加载 | 后进先出配对；加载宏包（align→amsmath、tabularx→tabularx、longtable→longtable、algorithm→algorithm） |
| `table_alignment` | `Extra alignment tab has been changed to \cr` / `Misplaced alignment tab` | 行内 `&` 数与列格式不一致，或 `&` 在表格外 | 按列格式增删 `&`；跨列用 `\multicolumn{n}{对齐}{内容}`；文本 `&` 写 `\&` |
| `list_structure` | `Something's wrong--perhaps a missing \item` | 列表环境没有 `\item` | 在 itemize/enumerate 内先写 `\item` |
| `line_break` | `There's no line here to end` | `\\` 出现在不允许换行的位置 | 删除多余 `\\`，用空行分段；标题块按模板要求 |
| `macro_conflict` | `Command \foo already defined` | 命令/环境重复定义 | 用 `\providecommand`/`\renewcommand`；检查重复宏包 |
| `package_option` | `Option clash for package x` / `Unknown option` / `keyval Error` | 同宏包不同选项重复加载；选项版本不支持 | 合并选项到第一次加载；删除无效选项；条件分支中的重复加载不算冲突 |
| `encoding` | `Unicode character ... not set up for use with LaTeX` / `inputenc Error` | 编码/字体不支持该字符 | `\usepackage[utf8]{inputenc}`（新发行版默认）；中文 ctex；复杂 Unicode 用 XeLaTeX/LuaLaTeX + fontspec |
| `font` | `Font \foo not found` / `Font shape ... undefined` | 字体/字体包缺失 | 安装字体包（tlmgr）；改用 lmodern/fontspec 可用字体；不要缩放掩盖 |
| `capacity` | `TeX capacity exceeded` | 递归宏/无限循环/超大表格 | 检查递归与循环；提高 main_memory；分段编译定位 |
| `missing_file` | `I can't find file 'main.tex'` | 文件名/路径/大小写错误 | 修正 `\input`/`\include` 路径；文件放主文件目录或 TEXINPUTS |
| `citation` | `Citation 'k' undefined` | .bib 缺条目、key 不一致、未跑 bibtex/biber | 补条目/修 key；`bibtex`/`biber` 后至少再编译两遍 |
| `reference` | `Reference 'k' undefined` | label 缺失/拼写不一致/编译轮次不足 | 对齐 `\label`/`\ref`；重编译两遍；恢复被注释文件 |
| `bibliography` | `Package biblatex Error` / `Please (re)run Biber` / `natbib Error` | 后端/样式不兼容、.bbl 与 biblatex 不匹配 | biblatex 用 `backend=biber` 并运行 biber；传统 bibtex 用 `\bibliographystyle`+`\bibliography`；不要混用 natbib/biblatex |
| `bibliography_style` | `Bibliography not compatible with author-year citations` | natbib 与数字样式 .bst 不匹配 | 改用 plainnat/unsrtnat/apalike，或设置 numbers 选项 |
| `float` | `Unknown float option` / `Too many unprocessed floats` / `Not in outer par mode` / `\caption outside float` | 浮动体选项/位置/数量/题注位置错误 | `[H]` 需 float 宏包；用 `[htbp]`；`\clearpage` 清队列；caption 放进浮动体；非浮动表格用 `\captionof` |
| `graphics` | `Unknown graphics extension` / `File 'fig.png' not found` | 图片格式/路径/扩展名错误 | pdfLaTeX 用 pdf/png/jpg；EPS 加 epstopdf；检查大小写与 `\graphicspath` |
| `preamble` | `Can be used only in preamble` / `Missing \begin{document}` / `Two \documentclass` | 导言区命令放错位置；正文前有文本；重复文档类 | 宏包/文档类移到 `\begin{document}` 前；只保留一个 `\documentclass` |
| `hyperref_driver` | `Wrong DVI mode driver option 'ps2pdf'` | 引擎与 hyperref 驱动不符（如 XeTeX 下走 ps2pdf 分支） | 优先 pdflatex；或按 iftex 的 `\ifPDFTeX/\ifXeTeX` 分支选驱动；删除 driver 选项 |
| `pdf_output` | `pdfTeX error (font expansion)` / 图片/写入错误 | PDF 输出阶段字体/图片/权限问题 | 检查图片格式、字体扩展、输出目录权限；最小文档排除图片 |
| `include` | `\include cannot be nested` | `\include` 嵌套 | 改为 `\input` 或重构为单层 include |
| `label` | `Multiple \label's: label 'x' will be lost` | 同一对象多个 `\label` | 每个公式/对象只保留一个标签 |
| `terminal` | `Emergency stop` / `Fatal error occurred` / `No pages of output` | 前序致命错误的后果 | 修前一个根因；`-interaction=nonstopmode` 收集完整日志 |
| `other` | 未匹配 | 需人工判断 | 看 `l.N` 上下文与前后 10 行日志，最小片段二分 |

## 3. 常见宏 → 宏包映射（静态检查与日志修复共用）

| 宏/环境 | 宏包 |
|---------|------|
| `\toprule` `\midrule` `\bottomrule` `\cmidrule` | booktabs |
| `\mathbb` `\mathfrak` | amssymb / amsfonts |
| `\text` `\dfrac` `align` `gather` `equation*` | amsmath |
| `\SI` `\si` `\num` `\qty` | siunitx |
| `\multirow` | multirow |
| `\href` `\url` `\autoref` | hyperref |
| `\cref` `\Cref` | cleveref（必须在 hyperref 之后） |
| `\includegraphics` `\resizebox` `\scalebox` | graphicx |
| `\citep` `\citet` | natbib |
| `\parencite` `\textcite` `\printbibliography` | biblatex |
| `\bm` | bm |
| `\FloatBarrier` | placeins |
| `\rowcolor` `\cellcolor` | colortbl（或 xcolor 的 table 选项） |
| `\thead` `\makecell` | makecell |
| `Verbatim` 环境 | fancyvrb |
| `longtable` 环境 | longtable |
| `tabularx` 环境 | tabularx |

## 4. 多遍编译与收敛

- 交叉引用/目录：至少 2 遍；出现 `Rerun to get cross-references right` 或 `Label(s) may have changed` 时再跑一遍
- BibTeX：`pdflatex → bibtex → pdflatex → pdflatex`
- Biber：`pdflatex → biber → pdflatex → pdflatex`
- `rerunfilecheck` 的 “File .out has not changed” 是信息，不是必须重跑；若持续提示文件变化，检查 `.out/.toc` 写入权限
- latexmk 自动处理轮次；仍失败时用 `-f` 强制收集完整日志，再按第一个根因修

## 5. 日志 provenance 与诚实性

- `compile.log_source=compile`：本 Skill 在本次运行中执行了命令，`commands`/`passes`/`duration_s` 可复核
- `compile.log_source=input`：日志来自平台材料；只能用于诊断，不能声称“本 Skill 编译通过”
- `compile.log_source=none`：没有日志；`compile_log` 字段写明原因，不伪造
- 日志中的绝对路径/用户名可在提交轨迹中脱敏，但 Skill 运行产物保留原始 provenance

## 6. 修复闭环建议

1. 只修第一批根因错误（通常 1–3 个），不要一次改十几处
2. 每次修改用 `patch_tex.py`，保留 `changes.json`（前后 SHA-256、diff）
3. 用同一引擎复编，比较 `root_error_count` 是否下降
4. 3 轮仍失败：回到最小可编译片段，或在 `uncertainty` 写明阻塞点（缺宏包/模板/字体/权限）
5. 编译成功后仍需人工核对：公式语义、表格数值、引用语境、模板必填项
