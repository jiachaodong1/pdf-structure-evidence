# pdf-nanopub-evidence v2

从科研 PDF **确定性生成可核验的 nanopublication 断言**，并自动填满契约字段。
v2 的目标是消除 v1 中 `nanopublications` / `assertions` / `evidence` 依赖
Agent 补答导致的 `partial`。

## 快速开始

```bash
# 评测环境
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"

python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work --max-claims 16
```

标准 nanopub 契约下输出：

- `status=success`、`pending_fields=[]`
- `nanopublications` / `assertions` / `evidence` 全部自动生成
- `quality_report` 记录接受/拒绝/去重/缺口
- `validate` 返回 `ok: true`，`evidence_unverified=0`

## 包内容

| 路径 | 作用 |
|------|------|
| `SKILL.md` | 触发条件、输入输出、流程、限制、自检清单 |
| `scripts/run_case.py` | 一键入口：解析 → 抽取 → finalize → validate → JSONL |
| `scripts/extract.py` | 确定性断言抽取器 + 输出前质量门禁 + `--selftest` 负例测试 |
| `scripts/nanopub.py` | 句子切分、finalize、C1–C11 检查、去重、置信度、导出 |
| `scripts/contract.py` | 契约发现/别名映射/自动填充/校验 |
| `scripts/pdf_structure.py` | PDF 确定性解析（块/章节/表格/图注/公式/参考文献） |
| `scripts/query.py` | 原文检索（页/章节/关键词/句子/表格/图） |
| `references/` | 抽取规则、C1–C11、字段字典、谓词词表、20 条样例、限制、A/B |
| `examples/` | 最小输入、示意输出、真实运行记录（均标注为示例） |

## 依赖

- Python 3.8+
- PyMuPDF（`import pymupdf`；旧版 `import fitz`）
- 可选 Tesseract（扫描页 OCR）
- 不联网；未安装 PyMuPDF 时明确报错，不伪造结果

## 最小示例（示例，不是正式案例结果）

```bash
python3 scripts/run_case.py --input /input --output /app/output --work /app/work
python3 scripts/extract.py --selftest
```

`examples/example-output.json` 是公开论文上的实际运行片段，仅用于说明接口，
不是平台固定案例的正式结果。

## 公开测试材料与本地实测

| 材料 | 结果 |
|------|------|
| arXiv:2608.17550（16 页） | 16 条断言，0 pending，validate 0 错误 / 0 警告 |
| arXiv:1706.03762 Attention Is All You Need（15 页） | 11 条断言，0 pending，validate 0 错误 / 0 警告 |
| 中文示例（构造的 1 页 parse.json） | 4 条断言，0 pending |
| 无文本层空文档 | 0 断言，3 条缺口说明，不编造 |
| 负例（编造 quote/主体缺失/方向错误/过宽/三元组缺失） | 全部被门禁拦截 |

详细对照见 `references/ab-comparison.md` 与 `examples/example-run.md`。
这些是本地公开材料实测，**不是官方评分或正式 Benchmark**。

## 版本

- v2.0.0：确定性断言抽取、零补答、输出前质量门禁、负例自检、多文档隔离、
  中文谓词/章节支持、作者首页启发式。
