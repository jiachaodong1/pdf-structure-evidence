# 方法与实验章节写作 Skill v2（确定性 baseline）

## 这是什么

一个可被 Agent 调用的 Skill：读取科研材料（配置、日志、代码、数据说明、论文 PDF/文本），
抽取参数、数据集、对照、步骤、环境、命令与协议细节，**一次性确定性生成**可编辑的
Methods & Experimental Setup 初稿，并为每个数字保留 `material + locator + quote` 来源。

v2 的重点是解决 v1 的官方短板：v1 把 `methods_section`、`experimental_setup`、`steps`、
`controls`、`reproducibility`、`limitations` 留作 Agent 补答，预算紧张时容易停在
`partial`。v2 的 `scripts/baseline.py` 在 `run_case.py` 内自动填满这些字段，Agent 的
精修变成可选增强。

## 快速开始

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"

python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

`run_case.py` 会写出：

- `/app/output/result.json`：契约字段 + 参数表 + 数据表 + 证据 + 确认项 + 状态
- `/app/output/methods.md`：可编辑稿件
- `/app/output/review_notes.md`：作者确认项、不确定性、修改记录
- `/app/work/facts.json`、`case_brief.md`、`answers.template.json`、`materials/*.material.json`

文本 mock 的典型结果：`status=success`、`pending_fields=[]`、参数 25 行全部带来源、
证据 186 条全部可回查、六要素覆盖 100（本地启发式）、`validate ok=true`。

## 目录

```
skill/
├── SKILL.md
├── README.md
├── GITHUB_URL.txt
├── characterization.json
├── scripts/
│   ├── run_case.py          # 入口：摄取 → facts → baseline → 契约 → 导出
│   ├── baseline.py          # 确定性写作器（v2 核心）
│   ├── materials.py         # PDF/配置/日志/代码/文本/表格/DOCX 摄取
│   ├── facts.py             # 参数/数据集/对照/步骤/环境/细节/冲突/缺口
│   ├── contract.py          # 契约发现/草稿/补答/校验/双语导出
│   ├── methods_checks.py    # 数字对账/覆盖/复现/限制/证据/占位符
│   ├── query.py             # facts/material 检索
│   └── pdf_structure.py     # PDF 结构化解析（PyMuPDF）
├── references/
│   ├── output-schema.md     # 字段与证据格式
│   ├── baseline-rules.md    # baseline 映射与条件一致性规则
│   ├── methods-checklist.md # 六要素清单
│   ├── limitations.md       # 边界与失败模式
│   ├── ab-comparison.md     # v1 → v2 同案例本地对照
│   └── local-test-run.md    # 测试记录
├── examples/                # 示例输入/输出（明确标注“示例”）
└── tests/                   # mock 案例 + 本地自测脚本
```

## 设计要点

1. **确定性优先**：同样的材料与 facts 必然得到同样的核心字段；不依赖随机数或网络。
2. **契约驱动**：字段名以 `output_contract` 为准；只对无法映射的未知字段留 pending。
3. **证据闭环**：正文/步骤/设置/对照/复现/参数/数据集都有 evidence；`validate` 逐条回查。
4. **诚实缺口**：未报告项写 `not reported`，冲突保留双方，不补造数值/版本/引用。
5. **条件一致性**：多数据集时以配置声明的数据集为主；base/big、En-De/En-Fr 等变体附上下文。
6. **中英双语**：`case.language` 优先，否则按材料主体语言判断。

## 测试

```bash
cd skill
python3 tests/run_local_test.py
# 可选：公开 arXiv PDF（不随包提交）
python3 tests/run_local_test.py --pdf /path/to/arxiv_1706.03762.pdf
```

覆盖：baseline 正向全流程、`validate`、确定性、中文路径、5 个负例、公开 PDF-only 路径。

## 适用边界

- baseline 是规则/模板初稿，自然度不如人工写作；复杂论文需在不改数字/来源的前提下精修
- 参数抽取是规则/正则 + 配置结构解析，可能漏检或收噪声；正文数字必须逐条回查
- 多数据集且无配置时可能任务混排；baseline 会附上下文并提示作者确认
- 扫描件无文字层时不猜文字；不联网下载 URL 材料；不生成真实实验结果
- 契约字数/文体要求不做自动扩写；不足时在 `uncertainty` 标注

详细规则见 `references/baseline-rules.md`、`references/limitations.md`。
