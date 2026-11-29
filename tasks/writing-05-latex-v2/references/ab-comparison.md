# 对照实验：裸正则/人工 grep vs 本 Skill

> **口径**：单篇公开 arXiv 源码，静态分析，同一台机器、同一份材料；不是平台正式 Benchmark，也不是 3 个固定案例的评分。数字可复现，但样本量为 1，不能外推为普遍准确率。
>
> **v2 说明**：下表是 v1 时的实测记录，v2 的静态分析与编译驱动代码（`latex_analyzer.py`）
> 未改语义，只增加入口容错与材料兜底；v2 本地环境（2026-11-29）没有 TeX 引擎，
> 因此未重复 Tectonic 真实编译实验。表中 Tectonic 结果属于 v1 历史记录，不是 v2 新测数据。

## 1. 材料与方法

- 论文：arXiv:1707.01271，*Compiling LaTeX to computer algebra-enabled HTML5*（公开源码包）
- 源码：`castex.tex`、`giac.tex`、`castex.bbl`、`.eps`、`hevea.sty`、`mathjax.sty`
- 基线（模拟基础 Agent/人工 grep）：对 `.tex` 文件直接正则计数，不遮蔽 `verbatim`/`\verb`，不解析 `.bbl`
- 本 Skill：`python3 scripts/latex_analyzer.py analyze --project work/arxiv-src ...`
- 运行时间：本 Skill 0.82s（2 个 `.tex`，约 56KB）

## 2. 结果

| 指标 | 裸正则/人工 grep | 本 Skill | 差异原因 |
|------|------------------|----------|----------|
| `\begin{document}` 计数 | 2 | 1 | 1 个出现在 `\verb|\begin{document}|` 示例中；本 Skill 遮蔽 `\verb` |
| `\end{document}` 计数 | 2 | 1 | 同上 |
| `\label{}` 计数 | 3 | 1 | 2 个在 `verbatim` 示例中；本 Skill 遮蔽 env 正文 |
| `\ref/\eqref/\autoref` 计数 | 3 | 1 | 2 个在 `verbatim` 示例中 |
| `\begin` / `\end` 环境计数 | 76 / 76 | 67 / 67 | 9 对环境来自示例代码 |
| 章节命令计数 | 13 | 13 | 本例章节不在 verbatim 中，二者一致 |
| 唯一引用 key | 11 | 11 | 一致 |
| 文献来源 | 未解析 `.bbl` → 误报 11 个 missing | `.bbl` 11 条 → missing=0 | 本 Skill 把 `.bbl` 的 `\bibitem` 计入来源 |
| 缺失 `.bib` | 只知 `\bibliography{latex.bib}` 指向不存在 | 降级为 warning，并说明“工程自带 .bbl 可先编译” | 区分“不能编译”和“不能更新文献” |
| 条件分支宏包冲突 | 看到 2 次 hyperref 不同选项 → 误报 Option clash | 跳过 `\ifpdf...\else...\fi`，不误报 | 标记 conditional |
| 静态错误分类/根因/修复 | 无 | 0 error / 1 warning / 3 info，每条含 category/root_cause/fix | 结构化诊断 |
| 编译失败定位 | 通常停在第一条 `!` | 真实 Tectonic 编译失败定位到 `hyperref.sty:4018`，根因“XeTeX 下走 ps2pdf 分支” | 文件/行/宏包/根因 |

## 3. 典型误报对照

裸正则会把下面两段当成真实结构：

```tex
just after \verb|\begin{document}| and ...
\begin{verbatim}
\begin{giacjshere}
\tableofcontents
\end{verbatim}
```

- 裸正则：2 个 `\begin{document}`、未闭合 `giacjshere`、环境不配对
- 本 Skill：`\verb` 与 `verbatim` 正文被遮蔽，只保留真实的 `\begin{document}`（第 46 行）与真实环境栈

## 4. 效率对照（非正式 Benchmark）

| 操作 | 时间 |
|------|------|
| 本 Skill 静态分析（2 tex，56KB） | 0.82s |
| 本 Skill 端到端（无引擎，含源码复制/结果/简报/预览复制） | 0.82s |
| 本 Skill 端到端（v1 记录：Tectonic 真实编译，含引擎启动） | 10.53s（其中编译失败于 hyperref 驱动） |
| 本 Skill 端到端（v1 记录：mock 工程，Tectonic 成功） | 4.68s（编译 3.58s） |

人工 grep 的耗时未计时；本表只说明本 Skill 的确定性开销在 900 秒预算内可忽略。

## 5. 边界与不可比之处

- 单篇论文、特定宏包组合（hevea/fancyvrb/自定义环境），不代表所有模板
- 本 Skill 的 0 error 不代表论文内容正确；只说明在它的规则下未发现结构性错误
- 基线没有实现完整编译流程，不能据此声称“基础 Agent 一定更差”；平台会用固定白板做正式对照
- 编译成功/失败受 TeX 发行版与宏包版本影响；本机无 latexmk/pdflatex，用 Tectonic 做本地验证
- 该论文源码面向 HeVeA/HTML5，PDF 编译失败是材料本身的设计结果，不是本 Skill 的修复失败

## 6. 可复现命令

```bash
# 下载公开源码（仅测试用，不进入 Skill 包）
curl -L -o src.tar.gz https://arxiv.org/e-print/1707.01271
mkdir -p arxiv-src && tar xzf src.tar.gz -C arxiv-src

# 静态分析
python3 scripts/latex_analyzer.py analyze --project arxiv-src --out arxiv-analysis.json

# 端到端（无引擎 / 有引擎）
python3 scripts/run_case.py --input arxiv-src --output out --work work
python3 scripts/run_case.py --input arxiv-src --output out2 --work work2
```

## 7. 结论

在本篇公开源码上，本 Skill 相对裸正则的主要增益是：
1. 不把示例代码当真实结构（document/label/ref/env 计数正确）；
2. 认识 `.bbl`，避免把“缺 .bib”误判为 11 个缺失引用；
3. 条件分支不误报宏包冲突；
4. 真实编译失败能定位到宏包文件/行并给出根因与修复。

这些是**可复核的观测事实**，不是平台评分预测。
