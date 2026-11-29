# citation-reference-manager v2

参考文献与引用管理 Skill：**确定性自动填充**契约字段，保留可回查证据，不联网、不编造。

## v2 与 v1 的关键差异

| 问题 | v1 | v2 |
|---|---|---|
| 契约字段 | `formatted_references` / `citation_issues` / `citation_map` 依赖 Agent 补答，容易 partial | 运行一次 `run_case.py` 即自动填满；只有材料中无法推导的字段才 pending |
| 字段命名 | 固定别名表，题目换个字段名就落空 | 别名 + 关键词模糊映射（`bibliography_formatted`、`claim_source_map`、`doi_check_notes` 等均可） |
| 文献库格式 | BibTeX / RIS / PDF / 文本 | 增加 EndNote(.enw/.xml)、PubMed(.nbib)、RefWorks/CNKI、CSV/TSV、纯文本文献表、case.json 内联稿件/文献库 |
| 去重 | DOI / 标题 / 作者+年+标题相似 | 增加“作者+年+卷+页”与“中英文题名+卷+页”判据；保留条目按字段完整度选择；印刷编号别名映射 |
| 编号 | 首次出现乱序提示 | old→new 提案 + 生成重编号稿件；ACM/字母序列表不被强行重排 |
| 样式 | 题面关键词直接命中（易被系统题面误导） | 结构化字段 > 目标表达 > 唯一关键词 > 材料形态推断 |
| 样式转换 | 无 | 数字制 ↔ 著者-出版年保守转换，生成 `manuscript_converted.md` |
| 离线核验 | 仅提示 | 自动生成 `verification` / `verification_notes` / `deduplication_decision` |
| 证据 | block_id + quote | 增加 `source_file` + 真实 raw；validate 可回查 BibTeX/RIS/EndNote/稿件文件 |

## 快速开始

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"

python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

`validate` 返回 `"ok": true` 即完成。若 `pending_fields` 非空，按 `/app/work/answers.template.json` 补答后 `apply` 再 `validate`。

## 本地自检

```bash
# 不依赖外部材料：合成稿件 + BibTeX，跑通并校验
python3 scripts/selftest.py

# 安装包检查（文件类型/数量/大小/符号链接/frontmatter/GitHub 链接）
python3 ~/.claude/skills/bohrium-competition/scripts/check_skill_package.py .
```

## 目录

```
skill/
├── SKILL.md
├── README.md
├── GITHUB_URL.txt
├── characterization.json
├── scripts/
│   ├── run_case.py            # 入口：材料 -> 分析 -> 产物 -> result.json
│   ├── citation_analyzer.py   # 引用提取/文献库解析/去重/编号/一致性/核验/转换
│   ├── styles.py              # APA 7 / GB/T 7714-2015 / IEEE
│   ├── contract.py            # 契约发现/自动填充/apply/validate
│   ├── pdf_structure.py       # PDF 结构化解析（复用，含上标与印刷编号）
│   ├── query.py               # 解析结果检索
│   └── selftest.py            # 安装自检
├── references/
│   ├── output-schema.md
│   ├── format-mapping.md
│   ├── style-apa.md
│   ├── style-gbt7714.md
│   ├── style-ieee.md
│   ├── limitations.md
│   ├── local-validation.md
│   └── rubric-coverage.md
└── examples/
    ├── example-case.json
    ├── example-manuscript.md
    ├── example-refs.bib.txt
    └── example-output.json
```

## 依赖

- Python 3.8+
- PDF 解析：PyMuPDF（`import pymupdf`，旧版 `import fitz`）；缺失时 PDF 解析失败写入 `data_gaps`，文本/文献库路径继续
- 其余全部标准库；不联网、不安装依赖

## 诚实边界

- 不联网：DOI 真实性、数据库元数据、正文论断与文献主题的语义匹配未核验（`verification_notes` 明确写明）
- 条目字段解析为启发式，`confidence` 标注可信度
- 扫描件/低文本页不猜字
- 示例数据明确标注“示例”，不是正式案例结果

## 版本

- 2.0.0：确定性自动填充、格式扩展、样式转换、离线核验、证据文件回查
