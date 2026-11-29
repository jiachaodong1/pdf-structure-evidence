# 论文翻译流水线 v2（paper-translation-evidence）

面向科研文献翻译的 Skill：把 PDF 或文本材料解析成带页码、block/artifact 证据的翻译单元，
抽取并锁定术语表，指导 Agent 逐段翻译，最后确定性核验数字、引用、否定/限定关系与术语一致性，
输出可回查的段落级双语对照结果。

## v2 的关键变化（相对 v1）

1. **入口永不崩溃**：`run_case.py` 顶层捕获所有异常，任何情况下都写 `/app/output/result.json`
   并返回 0；空输入、无 case.json、损坏 PDF、缺少 PyMuPDF 都只影响 `status` 与 `uncertainty`，
   不再让 Harbor 出现 `Standalone evaluation failed: RuntimeError`。
2. **材料发现支持 PDF + 文本**：`.pdf/.txt/.md/.markdown/.tex/.docx/.rst`；
   非 PDF 材料转为最小伪文档（pages/blocks/sections/references），segments/glossary/verify 继续可用。
3. **PDF 文本兜底**：没有 PyMuPDF 时依次尝试 `pdftotext` → `mutool` → `pypdf`，
   保留 PDF 分页符作为页码，并在 `source.material_type` / `warnings` 标明解析方法。
4. **契约 baseline**：`translated_segments` 逐段列出（未译标 `未译`，公式/参考文献按规则保留原文），
   `glossary` 列出候选术语（译名待填），`verification` 给出核验脚手架；
   `pending_fields` 与 `answers.template.json` 保留，Agent 只需补译。
   若 `case.json` 没有契约，会尝试从 `task.md` 提取 JSON 或“字段: 说明”式契约。
5. **未译不会被误判为成功**：`apply`/`validate` 会统计 translation 为空的段，
   状态保持 partial 并继续留在 pending_fields。
6. 保留 v1 的术语锁定、分段翻译、merge/verify/contract/validate 全流程。

## 目录结构

```
skill/
├── SKILL.md                    # Agent 读取的技能说明（入口）
├── README.md                   # 本文件
├── GITHUB_URL.txt              # 作品公开链接
├── characterization.json       # 已知失败模式与边界
├── scripts/
│   ├── run_case.py             # 案例入口（永不崩溃，材料 → result.json）
│   ├── pdf_structure.py        # PDF 解析器
│   ├── text_structure.py       # 文本/LaTeX/docx 伪文档 + PDF 文本兜底
│   ├── segments.py             # 翻译单元切分 / 浏览 / 合并
│   ├── glossary.py             # 术语候选 / 锁定译名校验
│   ├── verify.py               # 译文核验
│   ├── contract.py             # 契约发现 / 草稿 / 补丁 / 校验
│   └── query.py                # 原文检索
├── src/
│   └── reproduce.py            # 复现入口（转交 run_case.py，始终返回 0）
├── references/
│   ├── output-schema.md        # result.json / parse.json 字段说明
│   ├── translation-rules.md    # 翻译规则与未译标注约定
│   ├── limitations.md          # 失败模式与边界
│   ├── local-test-run.md       # v2 本地真实运行记录
│   └── ab-comparison.md        # 本地 A/B 对照（v1 实测，v2 沿用解析核心）
└── examples/
    ├── example-case.json       # 最小输入示例
    ├── example-paper.txt       # 示例文本材料
    └── example-output.json     # 最小输出示例（示例数据）
```

## 依赖

- Python 3.8+；文本材料解析只用标准库
- PDF 首选 PyMuPDF（`pymupdf`；旧版本为 `fitz`）
- PDF 无 PyMuPDF 时：`pdftotext`（poppler）或 `mutool`（mupdf-tools）或 `pypdf` 任一即可
- 可选：Tesseract OCR（扫描页）
- 不依赖网络；运行时不安装任何包

检查环境：

```bash
python3 -c "import pymupdf; print(pymupdf.__version__)" 2>/dev/null || echo "无 PyMuPDF，将尝试 pdftotext/mutool/pypdf"
which pdftotext mutool tesseract
```

## 快速开始

```bash
# 1. 解析 + 生成 result.json baseline 与分段/术语产物
python3 scripts/run_case.py --input /input --output /app/output --work /app/work

# 2. 读简报与待补答字段
sed -n '1,120p' /app/work/case_brief.md
python3 -c "import json;print(json.load(open('/app/output/result.json'))['pending_fields'])"

# 3. 填写 /app/work/answers.json（每项只需 segment_id/translation/notes/flags），然后：
python3 scripts/segments.py merge --segments /app/work/parses/<name>.segments.json \
  --patch /app/work/answers.json --out /app/work/answers.full.json
python3 scripts/contract.py apply --result /app/output/result.json \
  --patch /app/work/answers.full.json --case /input/case.json
python3 scripts/verify.py check --result /app/output/result.json --work /app/work \
  --case /input/case.json --glossary /app/work/glossary.json
python3 scripts/contract.py validate --result /app/output/result.json \
  --case /input/case.json --work /app/work
```

`src/reproduce.py` 是等价入口：

```bash
python3 src/reproduce.py --input /input --output /app/output --work /app/work
```

## 输出约定

- `result.json` 始终包含 `case_id`、契约字段、`evidence`、`status`、`uncertainty`、`sources`、`change_log`
- `status`：无材料 → `failed`；有材料但译文未完成 → `partial`；全部译完且核验通过 → `success`
- 未译段：`translation=""` + `flags:["未译"]`；公式/参考文献 baseline 保留原文（未译用空字符串，不用 null）
- 页码：PDF 为真实页；文本材料为伪页（约 3200 字符/页），以 `block_id` 为准

## 已知边界

- 扫描件无文本层且无 Tesseract 时无法翻译，只能标 `未译`
- 文本材料没有版面结构：表格/公式按文本行处理，图与表格对象不单独抽取
- 术语候选含噪声（作者名/高频词/高频词组），需要 Agent 确认与删除
- 术语复数/词形变化可能触发“使用不足”提醒，需要人工判断
- 详细的失败模式见 `references/limitations.md`，真实运行记录见 `references/local-test-run.md`
- 空值约定：未译段 `translation` 写空字符串而非 `null`；`title`/`language_direction` 缺失时推断或写“未报告”，避免下游解析器对 `null` 调 `.strip()`。
