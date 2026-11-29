# 方法与实验章节写作 Skill v4（model-first）

## 这是什么

一个可被 Agent 调用的 Skill：读取科研材料（配置、日志、代码、数据说明、论文 PDF/
文本），抽取带 `material + locator + quote` 的事实账本，生成 **evidence pack**；
六个语义字段由 Harness 模型真实写作，再由脚本做数字、参数、冲突、证据与六要素
硬校验，最后导出 `methods.md` / `review_notes.md`。

v4 不再用规则/模板自动生成正文；`baseline.py` 已删除（v2 的核心文件），
`contract.py` 不再 import 它。

## 快速开始

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"

# 1) 摄取材料、构建事实账本与证据包（不生成正文）
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work

# 2) 模型读 /app/work/evidence_pack.md，写 /app/work/answers.json

# 3) 合并、校验、导出
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json --work /app/work
python3 "$SKILL_DIR/scripts/methods_checks.py" all \
  --work /app/work --answers /app/output/result.json
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
python3 "$SKILL_DIR/scripts/contract.py" export \
  --result /app/output/result.json --out /app/output
```

`run_case.py` 会写出：

- `/app/output/result.json`：结构字段 + 参数表 + 数据表 + 证据 + 确认项 + 状态；
- `/app/work/facts.json`、`evidence_pack.json`、`evidence_pack.md`、
  `answers.template.json`、`case_brief.md`、`materials/*.material.json`。

模型写完后，apply/export 会写出：

- `/app/output/methods.md`：可编辑成稿；
- `/app/output/review_notes.md`：作者确认项、不确定性、修改记录。

## 目录

```
skill/
├── SKILL.md
├── README.md
├── GITHUB_URL.txt
├── characterization.json
├── scripts/
│   ├── run_case.py          # 入口：摄取 → facts → evidence pack → 契约草稿
│   ├── evidence_pack.py     # 字段简报、E 编号证据、answers 模板
│   ├── materials.py         # PDF/配置/日志/代码/文本/表格/DOCX 摄取
│   ├── facts.py             # 参数/数据集/对照/步骤/环境/细节/冲突/缺口
│   ├── contract.py          # 契约发现/草稿/合并/校验/双语导出
│   ├── methods_checks.py    # 数字对账/覆盖/复现/限制/证据/占位符
│   ├── query.py             # facts/material 检索
│   └── pdf_structure.py     # PDF 结构化解析（PyMuPDF）
├── references/
│   ├── reporting-checklist.md   # 从 5 篇公开 arXiv 论文归纳的通用报告清单
│   ├── model-writing-brief.md   # 模型写作细则
│   ├── evidence-and-conflicts.md# E 编号/quote/冲突/缺口/数字规则
│   ├── output-schema.md         # result.json / answers.json 字段
│   ├── limitations.md           # 边界与失败模式
│   ├── design-notes.md          # v1 → v2 → v4 设计差异
│   ├── external-review-and-fixes.md # 外部静态评审与加固记录
│   └── local-test-run.md        # 本地测试记录
├── examples/                    # 最小输入、示例 answers、示例输出（标注示例）
└── tests/                       # mock 案例、模拟模型 answers、本地自测
```

## 依赖与安装

- Python 3.8+ 标准库；
- PDF 材料需要 PyMuPDF（`pip install pymupdf`，或平台镜像已预装）；
- 无网络依赖；不自动安装包。

## 测试

```bash
cd skill
python3 tests/run_local_test.py
python3 tests/run_local_test.py --pdf /path/to/public/arxiv.pdf
```

覆盖：run_case pending 语义字段、模拟模型 answers 的 apply/checks/validate/export
全绿、7 类负例（含占位符、缺要素与结果值）、确定性、中文端到端、契约别名、公开 PDF 摄取与证据回查。

另有 `tests/smoke.py` 一键跑语法检查、全量自测与示例输出字段自检。提交前的独立
静态评审与据此完成的加固（多上下文一致性、证据包密度、数字豁免、LICENSE）
记录在 `references/external-review-and-fixes.md`。

## 设计要点

1. **model-first**：脚本只整理事实与要求，正文由模型写作；不拼接模板句子。
2. **证据闭环**：每个参数/数据集/对照/命令都有 material + locator + quote；
   E 编号由 apply 展开，避免手抄错误。
3. **硬校验**：材料外数字、静默冲突、坏 quote、空字段、语义字段缺证据都会让
   validate 失败。
4. **诚实缺口**：未报告项写 not reported，冲突保留双方，不补造数值/版本/引用。
5. **条件一致性**：多数据集/多模型规模/多任务按上下文分写；冲突与变体分开。
6. **中英双语**：`case.language` 优先，否则按题面/材料主体判断。

## 适用边界

- 正文质量取决于模型是否遵守证据包；脚本不能判断科学论证是否充分；
- 参数抽取是规则/正则 + 配置结构解析，可能漏检；正文数字必须逐条回查；
- 冲突判定只覆盖“配置/日志/代码 vs 其它来源”的数值差异；
- 多数据集且无配置时可能任务混排，需要作者确认；
- 扫描件无文字层时不猜文字；不联网下载 URL 材料；不生成真实实验结果；
- 契约字数/文体要求不做自动扩写，不足时由模型用材料内细节补足。

详细规则见 `references/`。
