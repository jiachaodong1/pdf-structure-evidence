# A/B 对照：裸 PyMuPDF 文本 vs 本 Skill

目的：用**公开可复现**的输入，记录本 Skill 相对“裸 PyMuPDF `page.get_text("text")`”的差异。不是官方白板，也不是完整 Benchmark；只代表这一篇论文、这一台机器上的一次对照。

## 输入与方法

- 输入：arXiv:2608.17550（公开论文，16 页，ACM 双栏）
- 条件 A：`page.get_text("text")` 逐页拼接，保留原始顺序与页眉
- 条件 B：`python scripts/pdf_structure.py paper.pdf --out parses`
- 机器：WSL2 / Python 3.14 / PyMuPDF 1.28.5
- 判定口径：字符数、页眉出现次数、表格对象数、章节数、块数、参考文献数；阅读顺序采用人工抽查（第 2 页前 3 段、第 3 页图表区）

## 指标

| 指标 | A：裸 PyMuPDF | B：本 Skill | 说明 |
|------|---------------|-------------|------|
| 文本字符数 | 87,683 | 73,103 | B 剔除页眉/版权等版式噪声 |
| 运行页眉出现次数 | 15 | 0 | A 每页重复期刊名/日期；B 写入 `pages[].margins` 并从正文移除 |
| 论文标题重复次数 | 7 | 1 | B 只在标题处保留一次；A 在页眉中重复 |
| 行/块数量 | 2,725 行 | 424 块 | B 把断行合并成段落，减少碎块 |
| 结构化表格 | 1 个 `tabular` 源码 | 5 个表格对象（cells + Markdown + bbox） | A 只有 LaTeX 源码文本；B 输出可继续处理的行列 |
| 章节 | 无层级 | 23 个带 level/page/block_id 的章节 | B 可定位到页与块 |
| 图与题注 | 无 | 7 个 | B 记录 bbox 与题注配对 |
| 参考文献 | 无拆分 | 23 条（页面 + block_id） | B 可按条目引用 |
| 证据定位 | 无 | `p{页}-b{序}` + bbox | B 的每条正文/表格/图可回查 |
| 页眉/页脚记录 | 混在正文 | 15 条，保留在 margins | 便于人工复核是否误删 |

## 具体例子

**第 2 页开头（A）**

```text
MM ’26, November 10–14, 2026, Rio de Janeiro, Brazil
Rihui Jin et al.
we collectively term Structured Academic Elements (SAEs). Recov-
ering such pages at full fidelity is therefore not only a perception
problem, but fundamentally a representation problem.
```

**第 2 页开头（B）**

```text
[p2-b0] we collectively term Structured Academic Elements (SAEs). Recovering such
pages at full fidelity is therefore not only a perception problem...
```

B 去掉了页眉，并把断行合并成段落；A 需要下游自行识别页眉与断行。

**第 3 页（B 的局限）**

第 3 页是整页图 + LaTeX 表格源码 + 算法块。B 仍会把图内的 “Markdown / Python / LaTex” 等子图标签当作正文块，且无法把 LaTeX 源码还原成表格结构。这是本 Skill 的明确边界，不作为增益宣称。

## 结论与边界

- 可验证的增益：页眉/页脚剔除、段落合并、表格对象化、章节/图/参考文献结构、block 级证据定位。
- 在本样本上，PyMuPDF 原生块顺序已基本按栏；XY-cut 的主要收益是**页眉剔除与结构分离**，而不是“修正了严重串栏”。不夸大为通用阅读顺序优势。
- 单一公开论文、人工抽查，不构成统计显著的 Benchmark；正式评测以平台 3 个固定案例为准。
- 复现命令：

```bash
python3 -c "import pymupdf; d=pymupdf.open('paper.pdf'); print('\n'.join(p.get_text('text') for p in d))"
python3 scripts/pdf_structure.py paper.pdf --out parses
```
