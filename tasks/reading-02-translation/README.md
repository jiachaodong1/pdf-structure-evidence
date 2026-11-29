# paper-translation-evidence：论文翻译流水线（术语锁定 + 双语对照 + 核验）

把科研论文 PDF 变成**可复核的双语对照结果**：确定性解析与段落切分（段号与原文
一一对应）、术语候选抽取与锁定校验（术语表被脚本执行）、Agent 逐段翻译、
数字/引用/否定关系核验 + 证据回查。对应题面四个要求：术语稳、段落全、关系准、可核验。

## 快速开始

```bash
python3 scripts/run_case.py --input /input --output /app/output --work /app/work
```

随后按 `/app/work/case_brief.md` 的指引：确认术语表 → 按 segment_id 逐段翻译 →
`segments.py merge` → `contract.py apply` → `verify.py check` → `contract.py validate`。
完整流程、翻译规则、预算策略与异常处理见 `SKILL.md`。

## 目录

- `SKILL.md`：Skill 本体（触发、流程、翻译规则、限制、最小示例）
- `scripts/`：解析（pdf_structure）、切分（segments）、术语（glossary）、
  核验（verify）、契约（contract）、检索（query）、入口（run_case）
- `references/`：输出字段说明、翻译规则、失败模式与边界、本地 A/B 对照
- `examples/`：最小示例（示例数据）
- `characterization.json`：已知失败模式与处置

## 依赖

- Python 3.8+；PyMuPDF（`import pymupdf` 或 `import fitz`）
- 可选：Tesseract（扫描页 OCR）
- 纯标准库 + PyMuPDF，无网络依赖

## 限制（摘要，详见 references/limitations.md）

- 翻译动作由调用方 Agent 完成；脚本负责切分、术语约束、证据与核验
- 术语候选是启发式，需人工确认；一致性校验是字符串级，不能证明语义正确
- 扫描件无 OCR 时如实标 `未译`，不猜文字

## 本地测试

`test/` 目录（不在 Skill 包内）：mock 案例（公开 arXiv PDF 英译中）、无契约回退、
中译英合成 PDF；测试结果见 `references/ab-comparison.md`。所有 mock 译文均为
本地测试数据，与平台正式案例无关。
