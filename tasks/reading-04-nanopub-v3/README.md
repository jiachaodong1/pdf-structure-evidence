# PDF → Nanopublication 断言（证据优先）

把科研论文 PDF 拆成**可独立判断真假的原子断言**，按 nanopublication 结构组织
（assertion / provenance / pubinfo / evidence），每条断言回到原文
页码 + block/表格/图，quote 逐字可回查。

围绕四个问题设计：

- **拆得细**：段落 → 句子（稳定 id `p3-b5-s2`）+ 连接词拆分提示 → 原子断言
- **对得上**：每条断言绑定最小充分证据片段，quote 落地校验（C4）与主体检查（C5）
- **追得回**：断言 → 证据 → 论文 → 作者 → 年份 → 版本/DOI 链路完整（C6）
- **读得懂**：契约驱动输出，JSON/JSONL 可直接被下游程序解析

## 目录结构

```
skill/
├── SKILL.md                    # Agent 读取的技能说明（入口）
├── README.md                   # 本文件
├── GITHUB_URL.txt              # 作品链接（提交要求）
├── characterization.json       # 已知失败模式
├── scripts/
│   ├── pdf_structure.py        # PDF 确定性解析器（复用自 pdf-structure-evidence）
│   ├── nanopub.py              # 句子切分 / 骨架 / finalize / check / export
│   ├── contract.py             # 输出契约发现 / 草稿 / 补丁 / 校验
│   ├── run_case.py             # 案例入口
│   └── query.py                # 按页/章节/关键词/block/句子/表格检索
├── references/
│   ├── field-dictionary.md     # 字段字典
│   ├── assertion-rules.md      # 断言规则与 C1–C11 质量检查判定依据
│   ├── relation-vocabulary.md  # 谓词受控词表
│   ├── assertion-samples-20.json  # 20 条真实断言样例（公开论文）
│   ├── ab-comparison.md        # 公开论文 A/B 对照
│   └── limitations.md          # 失败模式与边界
└── examples/
    ├── example-case.json       # 最小输入示例（示例）
    └── example-output.json     # 最小输出示例（示例）
```

## 依赖

- Python 3.8+
- PyMuPDF（`pymupdf`；旧版本为 `fitz`）
- 可选：Tesseract OCR（扫描页）
- 不依赖网络；运行时不安装任何包

```bash
python3 -c "import pymupdf; print(pymupdf.__version__)"
```

## 快速开始

```bash
# 1. 解析 + 生成 result.json 草稿与 nanopub 骨架
python3 scripts/run_case.py --input /input --output /app/output --work /app/work

# 2. 阅读简报，把断言写入 answers.json，然后合并
python3 scripts/contract.py apply --result /app/output/result.json \
  --patch /app/work/answers.json --case /input/case.json

# 3. 后处理：编号 / 质量检查 / 去重 / 聚合
python3 scripts/nanopub.py finalize --result /app/output/result.json \
  --parses /app/work/parses --case /input/case.json

# 4. 自检 + 导出
python3 scripts/contract.py validate --result /app/output/result.json \
  --case /input/case.json --work /app/work
python3 scripts/nanopub.py export --result /app/output/result.json \
  --out /app/output/nanopubs.jsonl --parses /app/work/parses
```

单篇 PDF 直接解析/切句：

```bash
python3 scripts/pdf_structure.py paper.pdf --out parses
python3 scripts/nanopub.py sentences --parse parses/paper.parse.json --limit 40
python3 scripts/nanopub.py scaffold --parse parses/paper.parse.json --out np_template.json
```

## 本地自测（已跑通）

公开论文 `arXiv:2608.17550`（CADP-Bench，16 页）：
14 条真实断言 → apply → finalize → validate 全绿（0 错误 / 0 警告 /
15/15 证据落地，严格连续子串口径同样 15/15）；无契约与缺材料两种形态
也已验证（空容器占位、不留 null、入口返回 0）。
测试材料公开可复现，无私有论文。

## 维护信息

- 作者：玻尔郑大分站赛参赛作品（阅读04｜Nanopublication）
- 版本：1.1.0（脚本内 `TOOL_VERSION`）
- 复用来源：`pdf_structure.py` 解析器复用自同仓库 `pdf-structure-evidence`
  skill（skill-08），保证解析口径一致
