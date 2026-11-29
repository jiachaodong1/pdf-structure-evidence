# A/B 对照：v1 / v2 / 裸 PyMuPDF（公开论文，本地实测）

**口径**：同一台机器（WSL2，Python 3.14，PyMuPDF 2.2）、同一批公开 PDF、
无网络依赖。以下是本地实际运行记录，**不是官方评分，也不是正式 Benchmark**。
复现命令见文末。

测试材料：

- 论文 A：arXiv:2608.17550，*Code as Representation: A Compilable Parsing
  Paradigm for Academic Documents*，16 页（公开）。
- 论文 B：arXiv:1706.03762，*Attention Is All You Need*，15 页（公开）。

## 1. 裸 PyMuPDF（无 Skill / 基础手段）

| 指标 | 论文 A | 论文 B |
|------|--------|--------|
| 提取字符数 | 87,683 | 39,512 |
| 粗切句子数（句号切分，>25 字符） | 572 | 345 |
| block_id / 句子 id | 0 | 0 |
| 三元组 / 落地 quote | 0 / 0 | 0 / 0 |
| 耗时 | ~0.09 s | ~0.05 s |

裸文本没有稳定定位，无法直接支撑"每条断言回到原文"的要求。

## 2. v1（`run_case.py`，未补答）

用 v1 Skill 对论文 A 的同一 `case.json` 运行（不加载 Agent 补答）：

| 指标 | 实测值 |
|------|--------|
| `status` | `partial` |
| `pending_fields` | `nanopublications`, `assertions`, `evidence` |
| 自动生成的断言 | 0 |
| 契约完整性 | 3 个核心字段待补答 |

这正是 v1 官方 68.33 分的主要风险：语义字段依赖 Harness 补答，
64 请求 / 900 秒预算下容易只完成一部分。

## 3. v2（一条命令，零补答）

### 论文 A（arXiv:2608.17550）

| 指标 | 实测值 |
|------|--------|
| `status` / `pending_fields` | `success` / `[]` |
| nanopublications / assertions / evidence | 16 / 16 / 16 |
| 质量门禁 | 扫描 240 句 → 候选 75 → 入选 16 → 接受 16；拒绝 5（均为重复） |
| `validate` | `ok=true`，0 错误 / 0 警告，`evidence_unverified=0` |
| 全部 checks | 0 fail / 0 warn |
| 来源元数据 | 标题、14 位作者、2026、arXiv:2608.17550v1、DOI |
| 端到端耗时 | ~17.6 s（含 PDF 解析，远低于 900 s 预算） |

### 论文 B（arXiv:1706.03762）

| 指标 | 实测值 |
|------|--------|
| `status` / `pending_fields` | `success` / `[]` |
| nanopublications / assertions / evidence | 11 / 11 / 11 |
| 质量门禁 | 接受 11；拒绝 2（重复） |
| `validate` | `ok=true`，0 错误 / 0 警告，`evidence_unverified=0` |
| 作者 | 8 位，由首页启发式补全（PDF 元数据无作者，已在 uncertainty 标注） |
| 端到端耗时 | ~11.9 s |

### 其他本地场景

| 场景 | 结果 |
|------|------|
| 中文构造样例（摘要/结果/结论） | 4 条断言，0 pending，术语如 `achieves/improves/outperforms/shows` |
| 中文契约字段（断言集/证据/来源/生成信息/来源文献） | 全部自动填充，0 pending，validate ok |
| 双 PDF 同日运行 | 27 条断言，validate ok，`evidence_unverified=0`（按 document 隔离 block_id） |
| 无 output_contract | 默认六字段自动填充，11 条断言，validate ok |
| 输入 PDF 不存在 | `status=failed`，不编造断言 |
| 无文本层空文档 | 0 条断言，`quality_report.gaps` 3 条说明 |
| `extract.py --selftest` | 8 项测试全部通过；编造 quote / 主体缺失 / 方向错误 / 过宽 / 三元组缺失 / 重复候选均被拒绝 |

## 4. 观察（人工判定）

1. **完成度**：v1 在标准契约上停在 `partial`（3 个 pending）；v2 同一输入
   `success` + 0 pending + 16 条可回查断言。
2. **可回查性**：v2 每条 evidence 都有 page + block_id + 逐字 quote；
   `validate` 对 quote 做归一化落地校验，编造引用会被 C4 拒绝。
3. **质量门禁**：v2 在输出前拒绝过宽/主体缺失/方向错误/重复，
   拒绝项写入 `quality_report`，不是静默丢弃；低置信度保留并标注复核。
4. **效率**：v2 端到端 12–18 秒（含解析与校验），无需 Agent 逐字段补答；
   人工工作从"逐条写断言 + 找 quote"降为"按 id 抽查低置信度条目"。
5. **边界**：规则抽取偏保守，隐含主张与复杂指代会漏；两篇论文的
   断言数量（16 / 11）受谓词覆盖与章节配额影响。详见 `limitations.md`。

## 5. 复现

```bash
# 裸文本
python3 - <<'PY'
import pymupdf, re
doc = pymupdf.open("paper.pdf")
raw = "\n".join(p.get_text() for p in doc)
print(len(raw), len([s for s in re.split(r'(?<=[.!?])\s+', raw) if len(s.strip()) > 25]))
PY

# v1（未补答）
python3 /path/to/v1/scripts/run_case.py --input case-input --output out --work work

# v2（一条命令）
python3 scripts/run_case.py --input case-input --output out --work work --max-claims 16

# 负例自检
python3 scripts/extract.py --selftest
```

论文 A/B 均为公开 arXiv 材料，任何人均可复现本对照。
