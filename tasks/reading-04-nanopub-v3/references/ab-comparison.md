# A/B 对照：裸 PyMuPDF vs 本 Skill（公开论文）

**口径**：同一台机器、同一个公开 PDF（arXiv:2608.17550，
"Code as Representation: A Compilable Parsing Paradigm for Academic
Documents"，16 页，无网络依赖）、同一 Python 环境。人工判定，
**单篇对照，不是正式 Benchmark**。

## 条件 A：裸 PyMuPDF `page.get_text()`（基础 Agent 的默认手段）

| 指标 | 实测值 |
|------|--------|
| 提取字符数 | 87,668（含页眉页脚与版式噪声） |
| 页眉/页脚（arXiv 编号行）出现 | 1 次混入正文 |
| 粗粒度句子数（按句号切分） | 489（无稳定 id、无拆分提示） |
| 定位能力 | 无 block_id / 无句子 id / 无表格行定位 |
| 耗时 | ~0.24 s |

## 条件 B：本 Skill（pdf_structure 解析 + nanopub 句子切分）

| 指标 | 实测值 |
|------|--------|
| 带 id 的正文块 | 424（每块 page + bbox + block_id） |
| 正文字符数 | 72,680（页眉页脚已剔除） |
| 带稳定 id 的句子 | 649（`<block_id>-s<n>`） |
| 含连接词的句子（拆分提示） | 199 |
| 表格 / 图 / 参考文献 | 5 / 7 / 23（含 artifact_id） |
| 证据 quote 落地率 | 15/15（14 条断言的全部证据可在原文找到；连续子串口径同样 15/15） |
| 耗时 | ~0.03 s（仅句子切分；完整解析 ~数秒） |

## 观察（人工判定）

1. **可回查性**：A 只有连续文本，B 给每条断言 block_id/句子 id/表格行，
   quote 经 `validate` 落地校验，杜绝编造引用。
2. **拆得细**：A 的句号切分无法处理缩写（e.g./et al.）且无拆分提示；
   B 的切分保留缩写，199 个句子带连接词提示，供 Agent 判断是否需再拆。
3. **效率**：B 的确定性部分（解析+切分+骨架+检查）秒级完成，Agent 只做
   语义判断（写断言三元组），人工校对从"逐字找原文"降为"按 id 抽查"。
4. 已知不足：本文第 1 页摘要跨栏，XY-cut 的阅读顺序有局部串栏
   （见 limitations.md），断言定位仍按 block_id 可回查。

## 复现

```bash
python3 scripts/pdf_structure.py arxiv-2608.17550.pdf --out parses
python3 scripts/nanopub.py sentences --parse parses/arxiv-2608.17550.parse.json --limit 20
```

论文为公开 arXiv 材料，任何人均可复现本对照。
