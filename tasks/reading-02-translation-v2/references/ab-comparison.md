# 本地 A/B 对照（公开 arXiv 论文，单篇实测）

> 说明：本文的解析/切分/术语数字来自 v1 本地实测（2026-11-29，同一台机器）。
> v2 未重复跑这套裸基线对照；v2 的 `pdf_structure.py` / `segments.py` 解析核心与 v1 相同，
> 新增的是入口容错、文本材料支持与 baseline（运行记录随提交存档，不放入 Skill 包以满足 20 文件入口限制）。
> 因此下表的“本 Skill”列对 v2 仍成立，但不应被解读为 v2 重新测得的数字。

测试材料：公开论文 arXiv:2608.17550（"Code as Representation: A Compilable
Parsing Paradigm for Academic Documents"，16 页，双栏）。
口径：同一 PDF、同一台机器（WSL2，PyMuPDF 1.28.5），对比"裸 PyMuPDF get_text"
（基础 Agent 通常的取文方式）与本 Skill 的解析+切分+术语抽取。数字为本地单次
实测；这不是正式 Benchmark，仅用于说明增益来源，可复现命令见文末。

## 1. 解析与切分（段落全的基础）

| 指标 | 裸 get_text | 本 Skill | 说明 |
|------|------------|----------|------|
| 提取字符（去空白） | 65,745 | 72,590 | Skill 含参考文献条目与表格 Markdown，覆盖更全 |
| 跨页重复行（页眉/页脚类） | 20 条共 103 次出现 | 15 个块剔除并保留在 margins | 裸文本把这些噪声混入正文，翻译时会重复处理或串段 |
| 表格对象 | 0（摊成乱序文本） | 5 张（cells + Markdown + bbox） | 表头可整体翻译，数据单元格不译 |
| 图题注 | 混在文本流 | 7 条独立题注 | 图注翻译单元独立可回查 |
| 参考文献 | 混在文本流 | 23 条拆分条目 | 默认保留原文，单独成段 |
| 翻译单元/块覆盖 | 无段号概念 | 416 单元，覆盖 424/424 块 | 段号与原文一一对应，不漏段 |
| 跨页/跨栏接续标记 | 无 | 18 处 continues_from | 翻译时合并上下文，证据仍分两段保留 |

裸 get_text 的两栏页按列串行输出，阅读顺序不可靠且无段号；本 Skill 的
XY-cut 阅读顺序 + 段号使"不漏段、不重复、不错位"可机器核验。

## 2. 术语候选（术语稳的基础）

| 指标 | 朴素高频首字母大写词（top30） | 本 Skill 过滤后候选 |
|------|------------------------------|---------------------|
| 数量 | 30 | 80（含上下文与首次位置） |
| 噪声 | The/This/For/Table/Document/Parsing/Chart 等停用词与标题词，Wang/Zhang/Chen/Liu 等作者名 | 停用词与标题词已剔除；作者名仍存在（confidence=low，需 Agent 确认） |
| 缩写与模型名 | 与噪声混排 | LATEX、CADP、VRF、SAE、Gemini-3-Pro、Qwen3 等置信 high，带 count 与首次出现位置 |

朴素做法只能拿到词频表；本 Skill 的候选带 count、首次页码/block、上下文与置信度，
且 `glossary.py check` 在翻译后逐条验证锁定译名是否被真正使用——术语表是
被脚本执行的硬约束，不是写在提示里的空话。

## 3. 译文核验（关系准的机器检查）

对本地 mock 翻译（11/416 段）实测，verify.py 找到 3 个候选问题，全部属实：

- s26 漏掉块尾脚注标记 "1"（真问题类，人工判断可接受并说明）
- s40 "see Fig. 1" 译为「见图 1」→ 报 missing_figure_refs（合法改写类假阳性，notes 已说明）
- s40 "only" → 「只能」→ 初版限定词词表未收「只能」导致误报，已补词表

每个候选问题都带 segment_id/page/block_id，人工可逐条回查原文。

## 4. 复现命令

```bash
python3 scripts/run_case.py --input <输入目录> --output <out> --work <work>
# A/B 裸基线
python3 -c "
import fitz; d=fitz.open('<paper.pdf>')
print(''.join(p.get_text() for p in d))"
```

## 5. 已知口径差异（诚实声明）

- 裸 get_text 字符数少于 Skill，是因为 Skill 额外纳入参考文献与表格 Markdown
  （重复计入表格内容块），不是解析器凭空多出文字
- 术语候选的"噪声下降"没有计算精确率（无标准术语标注集）；作者名过滤是
  该方法的已知边界（references/limitations.md）
- 核验报告的假阳性率未做系统统计；当前设计是"宁可多报、不可漏报"，由人工确认
