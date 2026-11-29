# 限制、失败模式与边界（v2）

## 0. 入口容错边界

| 情况 | 行为 | 是否伪造 |
|------|------|----------|
| 零参数 / 未知参数 / 非法参数值 | 使用默认目录；忽略未知参数；回收显式路径；返回 0 | 不适用 |
| 模块 import 失败 | `_safe_import` 降级；`uncertainty` 记录 import_errors；仍写 result.json | 不伪造分析结果 |
| 顶层未预期异常 | traceback 写 `/app/work/error_trace.txt`；写出最小 failed result.json；返回 0 | 不向 stderr 抛错 |
| 输出目录不可写 | 降级 `./output`、`/tmp/app-output`、`/tmp` | 不适用 |
| 只有 PDF/MD/TXT | 生成 main.tex 初稿脚手架；`status=partial`；声明需改写核对 | 不把初稿说成正式稿件 |

## 1. 环境边界

| 情况 | 行为 | 是否伪造 |
|------|------|----------|
| 无 `latexmk`/`pdflatex`/`xelatex`/`lualatex`/`tectonic` | 只做静态分析，输出可编辑源码与修复计划；`status=partial`，uncertainty 写明“编译不可用” | 不生成 PDF/日志 |
| 有引擎但缺宏包 | 真实编译失败，记录日志与 `missing_package`；给出安装/放置 .sty 的修复 | 不伪造成功 |
| 缺字体/字体包 | 记录 `font` 错误；建议安装或替换字体 | 不用缩放冒充修复 |
| 模板类文件缺失 | `missing_class`；建议放入 .cls 或安装模板 | 不改 `article` 冒充模板 |
| 权限不足/工作目录只读 | 记录编译 stderr/返回码；`status=partial` | 不伪造 PDF |
| 编译超时（默认 120s/条命令） | `timeout=true`；保留已生成日志与部分产物 | 不声称完成 |
| PDF 无文本层/损坏/加密 | 依次尝试 pdftotext/PyMuPDF/pypdf；失败则记录原因 | 不猜测文字 |

## 2. 静态分析启发式与误报

| 模式 | 影响 | 检测/缓解 |
|------|------|-----------|
| `\verb`/`verbatim`/`lstlisting`/`minted` 中的示例命令 | 裸正则会误判结构、重复文档、环境不配对 | 先遮蔽正文，再进行结构解析；内置自测覆盖 |
| `\if...\else` 条件分支 | 同一宏包不同选项会被误报 Option clash | 标记 `conditional=true`，跳过条件分支的重复/冲突检查 |
| 自定义 `.cls/.sty` 宏与环境 | 静态无法知道其语义 | 收集 `\newenvironment`/`\newtheorem` 定义；未知环境只给 warning |
| 复杂表格（合并单元格、多行表头） | 列数统计可能偏差 | 只对顶层 `&` 计数，`\multicolumn` 计入列数；复杂表建议人工复核 |
| 花括号平衡 | 中文标点、`\{ \}`、注释截断可能干扰 | 跳过 comment/verbatim；以编译器 `Runaway argument` 为准 |
| 模板必填项（title/author/abstract） | 模板可能用自定义命令 | 仅对 article/report/elsarticle/IEEEtran/revtex/acmart/llncs/amsart 提示，且为 warning |
| 图片存在性 | `\graphicspath`、宏内路径、生成图可能漏检 | 解析 `\graphicspath`；相对主文件与工程根检查；缺图以编译日志为准 |
| 文献来源 | arXiv 包常只有 `.bbl` 没有 `.bib` | `.bbl` 的 `\bibitem` 计入文献来源；缺 `.bib` 降级为 warning |
| 宏包内部错误 | 日志行号指向 `.sty`（如 `hyperref.sty:4018`） | 向前 300 行查找 `(<pkg>.sty` 归属；根因仍需结合源码 |

## 3. 无法保证的内容正确性

- **公式语义**：只检查环境、编号、标签与编译，不做数学等价证明
- **表格数值**：不核对数字与原文是否一致（除非题面/材料给出对照）
- **引用语境**：只检查 key 是否存在，不判断“引用是否支持该论断”
- **作者/单位/基金**：不从零编造；材料未提供时写入 uncertainty
- **模板合规**：能检查常见必填项与版式命令，但不能替代期刊编辑的格式审查
- **PDF/MD/TXT → LaTeX**：只做确定性转义/分段/标题映射，不还原版式、图表结构或公式语义；
  生成的 `main.tex` 是初稿脚手架，必须按题面改写并核对

## 4. 编译成功 ≠ 任务正确

`status=success` 只表示：
1. 契约字段已填满；
2. 本 Skill 用真实引擎编译成功且 PDF 存在（或输入日志成功+预览存在且已说明）；
3. 没有未解决的根因编译错误。

仍需人工确认：公式含义、表格数值、引用是否恰当、图注是否准确、模板必填项、匿名/伦理声明等。

## 5. 预算与规模

- 平台预算：64 model requests、900 秒、16384 tokens/response（含 reasoning）
- 本 Skill 的确定性脚本通常 1–10 秒完成（取决于工程大小与 TeX 缓存）；
  无 TeX 引擎时通常 <2 秒
- 大型工程（>200 文件、>4MB 源码）会截断单文件读取；当前版本分析全部 `.tex`
- 修复建议最多 3 轮；每轮只改根因错误，避免“越修越坏”

## 6. 安全与隐私

- `patch_tex.py` 拒绝绝对路径、`..`、符号链接与 >8MB 文件；只改 `/app/output/latex` 副本，不改 `/input`
- 不启用 `-shell-escape`；不执行工程内脚本
- 提交轨迹需脱敏：令牌、桌面私有路径、私有论文标题/正文
- Skill 资源只含文本（`.md/.json/.py/.txt`），不含 PDF/图片/日志文件；运行产物中的 PDF/PNG 不进入 Skill 包

## 7. 已知未覆盖

- 需要联网安装宏包/字体的自动化（本 Skill 只报告缺什么，不自动联网）
- 复杂化学式（chemfig/mhchem）语义
- TikZ 图形语义与坐标正确性
- 多语言排版（阿拉伯语/希伯来语 RTL）细节
- 期刊投稿系统特有的元数据字段（如 ORCID、CRediT）
- 扫描 PDF 的 OCR（本 Skill 只尝试文本层；无文本层时如实失败）

