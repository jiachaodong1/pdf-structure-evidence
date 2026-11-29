# 论文结构化笔记（证据优先）

把科研 PDF 变成与章节一一对应、字段齐备、可检索、可回查的结构化笔记：论文卡片 + 章节笔记 + 术语表 + 证据锚点。

## 目录结构

```
skill/
├── SKILL.md
├── README.md
├── GITHUB_URL.txt
├── characterization.json
├── scripts/
│   ├── pdf_structure.py     # PDF 版式解析（复用 skill-08）
│   ├── notes.py             # 论文卡片 + 章节笔记 + 检索/比较
│   ├── run_case.py          # 入口：case.json + PDF → result.json + notes
│   ├── contract.py          # 契约适配、补答、证据校验
│   └── query.py             # 按页/章节/关键词检索
├── references/
│   ├── output-schema.md     # notes.json / result.json 字段
│   ├── limitations.md       # 失败模式与边界
│   └── local-test-run.md    # 本地真实运行日志
└── examples/
    ├── example-case.json    # 最小输入示例
    └── example-output.json  # 最小输出示例（示例数据）
```

## 依赖

- Python 3.8+
- PyMuPDF（`pymupdf`；旧版 `fitz`），用于 PDF 解析
- 文本/markdown 输入不依赖 PyMuPDF
- 不联网；运行时不安装包

## 快速开始

```bash
python3 scripts/run_case.py --input /input --output /app/output --work /app/work

# 读 /app/work/parses/<name>.notes.json / .notes.md
# 补 paper_card 空槽（answers.json），然后：
python3 scripts/contract.py apply --result /app/output/result.json \
  --patch /app/work/answers.json --case /input/case.json
python3 scripts/contract.py validate --result /app/output/result.json \
  --case /input/case.json --work /app/work
```

## 设计要点

- **对得上**：`section_notes` 与原文章节一一对应，含 `next_section`
- **留得住**：`paper_card` 覆盖研究问题/背景/方法/数据/关键结果/局限/结论，值来自原文句
- **找得回**：每条笔记带 page + block_id/artifact_id + quote；`validate` 校验 quote 落地
- **不编造**：语义槽无原文时留空并强制 partial，由 Agent 用候选句补答或写“原文未报告”
- **可检索**：`notes.py search/compare` 支持按槽/章节/术语/关键词检索与多篇比较

## 本地测试记录

公开论文 arXiv:2608.17550（16 页，ACM 双栏）：

- 解析：424 块、23 个章节、5 表格、7 图、23 参考文献
- 笔记：23 条 `section_notes`、7 个 `paper_card` 槽（5 个自动填充，2 个空槽由候选/原文补答）
- 补答后 `status=success`、`validate` 0 错误 0 警告、`evidence_unverified=0`
- 空输入降级：`status=failed` + `uncertainty`

完整日志见 `references/local-test-run.md`。

## 限制

见 `references/limitations.md`。重点：笔记是抽取式；语义槽是启发式；不还原公式/不理解图表；无 OCR 不处理扫描件。

## 版本

- 1.0.0（2026-11-29）：首个版本；论文卡片 + 章节笔记 + 术语 + 证据；`notes.py` 修复 `key_results` 信号键；`run_case` 集成 notes 并强制空槽 partial。
