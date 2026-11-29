# intro-related-work-writer：引言与相关工作写作（证据驱动、契约交付）

围绕学术论文 **Introduction + Related Work** 的可复用 Skill：从论文 PDF、摘要、大纲、事实底稿、笔记与真实文献库构建证据包，按方法路线分组比较，由已引文献推出研究空白，把贡献逐条对齐到方法/结果/图表，并用「论断—引用—证据」账本保证可回查。

## 解决什么问题

基础 Agent 写引言与相关工作常见四类失败：

1. **背景空转**：以“近年来受到广泛关注/具有重要意义”开头，没有具体问题与技术约束。
2. **相关工作逐篇罗列**：按时间复述摘要，没有分组、比较维度与取舍。
3. **空白无依据**：直接声称“尚无研究”，却不由已引文献的缺口推出。
4. **贡献与证据脱节**：贡献写成宣传语，找不到对应方法/结果/图表；引用元数据或编号对不上。

本 Skill 的对策：

- 确定性材料摄取 + 块级定位（PDF 页码/block_id，文本行号）
- 文献库规范化与 `bibkey` 稳定化，正文引用 ↔ 文献表双向对账
- 优先复用论文 Related Work 小节的路线划分，不足部分按题名路线聚类
- `claim_ledger` / `gap_derivation` / `contribution_map` 三个可复核账本
- `validate` 校验 quote 可回查、引用可解析、贡献有锚点、数字在材料中

## 安装与依赖

- Python 3.8+；Markdown/TXT/LaTeX/docx/BibTeX/RIS/JSON 路径仅用标准库
- PDF 需要 PyMuPDF（`pip install pymupdf`；评测环境提供 pdf-text-tool）
- PyMuPDF 缺失时自动尝试 `pdftotext -layout` 兜底（丢失版式/表格/图表结构）
- 扫描页 OCR 需 Tesseract；默认关闭，用 `--ocr auto` 开启
- 不联网

## 快速开始

```bash
SKILL_DIR="$(pwd)"

# 1. 摄取 + 证据包 + 契约草稿 + 简报 + 补答模板
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work

# 2. 读简报与写作包，填写 /app/work/answers.json
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/writing_pack.json --summary
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/writing_pack.json --groups

# 3. 合并补答
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json --work /app/work

# 4. 引用归一化 + 导出正文/文献表/核对报告
python3 "$SKILL_DIR/scripts/compose.py" \
  --result /app/output/result.json --case /input/case.json \
  --work /app/work --output /app/output

# 5. 校验（ok=true 才算完成）
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json \
  --work /app/work --out /app/output/validation.json
```

## 本地复现测试

```bash
python3 tests/run_local_test.py
```

测试材料全部公开或合成，位于 `tests/mock_case/`：

- 公开 arXiv:2608.17550 的摘要（逐字）与由正文整理的事实表
- 合成的写作提纲、按路线重组的相关工作笔记
- 12 条来自该论文参考文献表的 BibTeX 条目
- `answers.json`：mock 补答（明确标注示例）
- `baseline.md`：模拟基础 Agent 稿，用于失败模式对照

测试覆盖：摄取 → 契约草稿 → apply → compose → validate → 负例（未知引用、伪造 quote 必须被拦截）→ 自定义契约字段进入 pending 与模板。

真实版式测试（不随包分发 PDF）：用公开 arXiv:2608.17550 的 16 页 PDF 跑 `run_case.py`，本机约 13 秒；本轮记录见 `references/local-test-run.md`。

## 文件结构

```
skill/
├── SKILL.md                  # 用途/触发/流程/规则/限制/最小示例
├── README.md                 # 本文件
├── GITHUB_URL.txt            # 公开仓库链接
├── characterization.json     # 失败模式与边界
├── scripts/
│   ├── run_case.py           # 案例入口
│   ├── ingest.py             # 材料发现 + PDF/文本/文献库解析
│   ├── pack_builder.py       # 事实/引用上下文/分组/空白/贡献/证据种子
│   ├── contract.py           # 契约发现/草稿/apply/validate
│   ├── compose.py            # 引用归一化 + 正文/文献表/报告导出
│   ├── query.py              # 写作包检索
│   ├── pdf_structure.py      # PDF 结构化解析（复用）
│   ├── citation_analyzer.py  # 引用与文献条目分析（复用）
│   └── styles.py             # APA/GB-T 7714/IEEE 格式化（复用）
├── references/               # schema、写作手册、分组、证据规则、限制、A/B、测试记录
├── examples/                 # 最小示例（标注“示例”）
└── tests/                    # 端到端 mock 测试（示例）
```

## 适用范围

- 学科：计算机/信息科学为主，方法迁移到生物医学、工程等有 PDF 论文与文献库的场景
- 语言：英文、中文；可混合
- 引用样式：APA 7、GB/T 7714-2015 顺序编码、IEEE；其他样式按原文保留
- 篇幅：常规期刊/会议论文的引言与相关工作；超长综述只做分组脚手架，不替代系统综述方法
- 输出：可编辑 Markdown 正文 + 结构化 JSON + 核对报告

## 限制

- 文献条目解析是启发式，标题/期刊切分可能出错，需人工核对 `confidence` 与 `uncertainty`
- 路线聚类基于题名/来源词表；跨学科术语可能分错组，Agent 应以材料内容为准调整
- 不联网核验 DOI/文献真实性；只做内部一致性与格式检查
- 扫描件无 OCR 时无文字；`pdftotext` 兜底无版式/表格/图表结构
- 公式不做 LaTeX 还原；图表证据以题注/编号为准
- 写作质量取决于执行 Agent；脚本保证可追溯，不替代同行评审

## 维护信息

- 版本：1.0.0（2026-11）
- 路线词表、别名表、写作模板分别集中在 `scripts/pack_builder.py`、`scripts/contract.py`、`references/`
- 修改后运行 `python3 tests/run_local_test.py` 与平台 `check_skill_package.py`
- 提交限制：≤50 个 UTF-8 文本文件、单文件 ≤500KB、总量 ≤2MB、无符号链接/`.log`
