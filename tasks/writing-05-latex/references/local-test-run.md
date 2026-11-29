# 本地真实运行记录

> 这些是本地测试记录，不是平台正式评分，也不冒充 3 个固定案例的结果。
> 环境：WSL2 Ubuntu 26.04，Python 3.14，`pdfinfo`/`pdftoppm` 可用。
> 为保持仓库纯文本，本地测试用的合成预览 PDF、编译产物与 Tectonic 二进制未纳入仓库；复现编译测试时需自备 TeX 引擎。
> **本机没有 `latexmk`/`pdflatex`/`xelatex`/`lualatex`/`bibtex`/`biber`**；为验证编译闭环，本地额外下载了 Tectonic 0.17.0 静态二进制（仅测试用，未打包进 Skill，也不是运行依赖）。评测环境若提供 TeX Live，会优先使用 `latexmk`/`pdflatex`。

## 测试 1：mock case，无 TeX 引擎 + 平台提供日志

构造 `/input`：`main.tex`（含 `\toprule` 未加载 booktabs、`x_i`、表格多 `&`、itemize 缺 `\item`、重复 label、缺失 figure label、缺失 cite key）、`refs.bib`、`compile.log`（4 个根因错误 + 3 条警告）、`mock-preview.pdf`、`case.json`（契约含 `latex_source/compile_log/compile_errors/preview/fix_rationale/evidence`）。

```bash
python3 scripts/run_case.py --input mock/input --output mock/out --work mock/work
```

实测结果（约 0.7–1.0s）：

- `status=partial`；`pending_fields=["fix_rationale"]`
- 静态错误 4，静态警告 3
- 从输入日志解析根因错误 4，警告 5；`compile.log_source=input`
- 输入预览被复制并渲染为 `preview/external.pdf` + `preview/main.png`，标注 `rendered_from=provided_input`
- evidence 10 条，`quote` 全部回查成功
- `contract.py validate`：`ok=true`，`evidence_unverified=0`
- uncertainty 明确写“未检测到 TeX 引擎，未执行编译、未生成 PDF”

结论：无引擎路径不会伪造日志/PDF；输入日志只做诊断并标注 provenance。

## 测试 2：mock case，Tectonic 真实编译（修复前 → 修复后）

对测试 1 的工程应用 7 条补丁（加 booktabs、`$x_i$`、删除多余 `&`、补 `\item`、改重复 label、改引用目标、补 smith2024 文献），用 `patch_tex.py` 写入 `changes.json`，再运行：

```bash
python3 scripts/patch_tex.py --project mock/out/latex \
  --patches mock/fixes.json --report mock/out/latex/changes.json
python3 scripts/run_case.py --input mock/input --project-dir mock/out/latex \
  --no-copy-source --output mock/out --work mock/work
```

实测结果（约 4.3–4.7s，其中编译约 3.1–3.6s）：

- 引擎 Tectonic 0.17.0；命令 `tectonic -X compile main.tex --keep-logs`
- `compile.executed=true`、`success=true`、返回码 0
- PDF 1 页，31,011 bytes；`preview/main.pdf` + `preview/main.png` 生成，`rendered_from=compile`
- 真实日志含 `Output written on main.xdv (1 page, 7184 bytes)`；`logs/compile.txt` 首行 provenance
- 静态错误 0，编译根因错误 0，警告 0
- `changes` 7 条（含前后 SHA-256）
- 补答 `fix_rationale` 后：`status=success`，`pending_fields=[]`
- `validate`：`ok=true`，`evidence_checked=6`，`evidence_unverified=0`

结论：真实编译、真实日志、真实预览、契约补答与状态机闭环通过。

## 测试 3：公开 arXiv 源码静态分析（1707.01271）

下载 `https://arxiv.org/e-print/1707.01271`（公开论文 *Compiling LaTeX to computer algebra-enabled HTML5*），源码含 `castex.tex`、`giac.tex`、`castex.bbl`、`.eps`、`hevea.sty`、`mathjax.sty`。

```bash
python3 scripts/latex_analyzer.py analyze \
  --project work/arxiv-src --out work/arxiv-analysis.json
```

实测（0.82s）：

- 主文件 `castex.tex`，文档类 article，2 个 `.tex`、1 个 `.bbl`、18 个宏包
- 章节 13，公式环境 1，标签 1，引用命令 14（唯一 key 11），`.bbl` 条目 11
- 唯一引用 key 11 个，全部被 `.bbl` 的 `\bibitem` 覆盖，`missing_citation_key=0`
- 静态错误 0；警告 1（`\bibliography{latex.bib}` 缺 `.bib`，但工程自带 `castex.bbl`，降级为 warning）；info 3（graphicx 重复加载、`\ref` 指向公式可考虑 `\eqref`、20 处 `$$`）
- 关键抗误报：源码中有 `\verb|\begin{document}|` 与多个 `verbatim` 示例（含 `\begin{equation}`/`\end{giacjshere}`）；裸正则会数出 2 个 `\begin{document}`、3 个 `\label`、3 个 `\ref`、76 对环境；遮蔽后为 1 个 document、1 个真实 label、1 个真实 ref、67 个环境
- 条件分支 `\ifpdf ... \else ... \fi` 中的两个 hyperref 选项没有误报 Option clash

## 测试 4：公开 arXiv 源码真实编译（失败诊断）

同一工程用 Tectonic 编译：

```bash
python3 scripts/run_case.py --input work/arxiv-src \
  --output work/arxiv-compile-out --work work/arxiv-compile-work
```

实测（10.53s）：

- `compile.executed=true`、`success=false`、返回码 1
- 根因错误 1：`hyperref.sty:4018`，`Package hyperref Error: Wrong DVI mode driver option 'ps2pdf', because XeTeX is running`
- 分类 `hyperref_driver`；根因写明“源码在 XeTeX 引擎下走了 ps2pdf 分支”；修复建议“用 pdflatex，或按 iftex 的 `\ifPDFTeX/\ifXeTeX` 分支选驱动”
- 该论文源码面向 HeVeA/HTML5，arXiv 备注也说明不装相关软件无法正常编译 PDF；此失败是**真实失败**，不是 Skill 伪造
- `status=partial`；uncertainty 写明编译失败与根因计数

结论：真实失败能定位到具体宏包文件/行并给出可操作修复；没有把失败写成成功。

## 测试 5：内置自测

```bash
python3 scripts/selftest.py
# 48/48 passed
```

覆盖：22 类错误分类、日志文件/行定位、Emergency stop 级联、verbatim/`\verb` 遮蔽、条件宏包、`.bbl` 引用、表格列数、契约草稿/补答/校验、补丁唯一匹配/越界拒绝/按行插入。

## 未在本地验证的部分（如实说明）

- `latexmk` 与 `pdflatex` 驱动路径：本机未安装，未实际执行；代码按标准命令与 `-file-line-error` 日志格式实现，评测环境有 TeX Live 时应优先命中
- `biber`/`bibtex` 多遍流程：本机无这些命令；逻辑按 `.aux` 的 `\bibdata/\citation` 与 `.bcf` 判断
- 扫描件/多语言/复杂 TikZ：不在本题聚焦范围，见 `limitations.md`
- 平台 3 个固定案例：由评测方提供，本地未接触，不能声称已通过
