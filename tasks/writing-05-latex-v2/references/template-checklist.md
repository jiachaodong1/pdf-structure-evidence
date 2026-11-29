# 模板适配检查清单

> 本 Skill 只自动检查“可由源码/日志确定”的项目；模板语义、期刊格式细节仍需人工核对。
> 表中「自动」= 静态分析或编译可发现；「人工」= 必须对照模板说明/投稿系统。

## 1. 通用导言区

| 检查项 | 自动 | 说明 |
|--------|------|------|
| `\documentclass` 存在且唯一 | 是 | 缺失/重复会报 missing_documentclass / 多文档类 |
| 文档类文件存在 | 是 | 自定义类需 `.cls` 在工程内；否则 missing_class |
| `inputenc`/`fontspec` 与引擎匹配 | 部分 | pdfLaTeX 用 inputenc；XeLaTeX/LuaLaTeX 用 fontspec；中文 ctex |
| `fontenc`（T1） | 部分 | pdfLaTeX 常见；XeLaTeX 不需要 |
| 宏包重复/选项冲突 | 是 | 条件分支内重复加载会跳过 |
| `hyperref` 靠后加载 | 是（warning） | 建议在大多数宏包之后、`cleveref` 之前 |
| `cleveref` 在 `hyperref` 之后 | 是（error） | 顺序错会导致引用格式失效 |
| `geometry`/页边距符合模板 | 人工 | 模板可能已固定，勿随意改 |
| `\graphicspath` 与图片路径 | 是（部分） | 检查 `\includegraphics` 文件存在性 |
| 禁用 `-shell-escape` | 是 | 本 Skill 不启用 |

## 2. 常见模板必填项

### article / report / amsart
- 自动：`\title`、`\author`、`\maketitle`、`abstract` 环境
- 人工：作者单位/通讯作者/邮箱、基金、日期格式、关键词（部分模板无 keywords）

### elsarticle
- 自动：`\begin{frontmatter}`、`\title`、`\author[...]`、`\affiliation[...]`、`abstract`、`keyword`
- 人工：`\journal{}`、文献样式（`elsarticle-num`/`elsarticle-harv`）、Highlights/Graphical abstract（若投稿要求）

### IEEEtran
- 自动：`\title`、`\author`、`abstract`、`IEEEkeywords`、`\maketitle`
- 人工：`\IEEEauthorblockN`/`\IEEEauthorblockA`、基金脚注、`\begin{IEEEbiography}`、会议/期刊选项（`conference`/`journal`）

### revtex4-1 / revtex4-2
- 自动：`\title`、`\author`、`\affiliation`、`abstract`、`\maketitle`
- 人工：`\keywords`、`\pacs`、`\preprint{}`、作者顺序与通讯标记、`reprint`/`twocolumn` 选项

### acmart
- 自动：`\title`、`\author`、`\affiliation`、`abstract`、`\maketitle`
- 人工：`\email`、CCS Concepts、`\keywords`、`\received`/`\acmDOI` 等元数据、`\begin{CCSXML}`

### llncs
- 自动：`\title`、`\author`、`\institute`、`\maketitle`、abstract、keywords
- 人工：`\bibliographystyle{splncs04}`、作者 ORCID、篇幅限制

### 学位论文模板
- 自动：章节层级、图表编号、目录/参考文献命令是否存在
- 人工：封面、声明页、中英文摘要、关键词、致谢、附录、盲审匿名、页眉页脚、字号行距

## 3. 图表与公式

| 检查项 | 自动 | 建议 |
|--------|------|------|
| 三线表（booktabs） | 是（info） | `\toprule/\midrule/\bottomrule`，避免竖线与 `\hline` |
| 列数与 `&` 一致 | 是（error） | 跨列用 `\multicolumn`；文本 `&` 写 `\&` |
| 宽表溢出 | 部分（warning） | 双栏中 ≥5 列且无 p/m/X 时提示；用 tabularx/longtable/table* |
| `\resizebox` 缩放 | 是（warning） | 缩放会改字号；优先调列宽 |
| 表格题注/标签 | 是（warning） | `\caption` 后接 `\label` |
| 图注/标签 | 是（warning） | 每图有 caption/label；label 在 caption 后 |
| 图片文件存在 | 是（error） | 检查扩展名/大小写/`\graphicspath` |
| 公式编号与标签 | 是（info） | 编号公式建议有 label；避免 `$$` |
| 公式语义/符号 | 人工 | 本 Skill 不做数学等价证明 |

## 4. 引用与参考文献

| 检查项 | 自动 | 建议 |
|--------|------|------|
| `\cite` key 在 `.bib/.bbl` | 是（error） | 缺条目/拼写/大小写 |
| 文献表命令 | 是（warning） | `\bibliography` 或 `\printbibliography` |
| `.bib` 文件存在 | 是 | 缺失但有 `.bbl` 时降级 warning |
| natbib/biblatex 混用 | 是（error） | 二选一 |
| 文献样式匹配 | 部分 | 数字制/作者-年份与 `\bibliographystyle` 一致 |
| 未引用条目 | 是（info） | 不影响编译；投稿前清理 |
| DOI/URL 真实性 | 人工 | 不联网核验 |

## 5. 模板迁移步骤（建议）

1. 保留原稿备份；在新模板工程中先编译模板自带示例，确认环境可用
2. 把正文按 `\section` 拆分迁移，先迁标题/作者/摘要，再迁正文
3. 逐节迁移图表：先图片文件、再 tabular、再 caption/label
4. 迁移参考文献：`.bib` 放工程根，按模板选 `\bibliographystyle` 或 biblatex 选项
5. 每迁完一节编译一次；出现错误先看第一个根因（`fix_plan.md`）
6. 最后对照本清单人工检查模板必填项、页边距、字号、行距、匿名要求

## 6. 本 Skill 的自动检查与人工边界

- 自动：文件/行/宏包级错误、环境配对、引用/标签存在性、表格列数、三线表建议、图片存在性、常见必填项缺失
- 人工：模板审美/版式合规、公式语义、数值正确性、引用语境、伦理/利益冲突声明、作者贡献、投稿系统字段
- 若模板用自定义命令（如 `\myTitle{}`），静态检查可能漏报；以模板说明和编译结果为准
