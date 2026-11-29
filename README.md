# PDF 结构化解析（证据优先）

面向科研 PDF 的确定性解析 Skill：把论文拆成正文、章节、表格、图与题注、公式编号、参考文献，并给每个文本块保留页码、bbox 与 block_id，供 Agent 回答问题时回查原文。

## 目录结构

```
skill-08/
├── SKILL.md                    # Agent 读取的技能说明（入口）
├── README.md                   # 本文件
├── scripts/
│   ├── pdf_structure.py        # 核心解析器
│   ├── contract.py             # 输出契约发现 / 草稿 / 补丁 / 校验
│   ├── run_case.py             # 案例入口：case.json + PDF → result.json
│   └── query.py                # 按页 / 章节 / 关键词 / block 检索
├── references/
│   ├── output-schema.md        # parse.json / result.json 字段说明
│   ├── limitations.md          # 失败模式与边界
│   ├── local-test-run.md       # 本地真实运行日志（示例输入）
│   ├── coverage-summary.json   # 本地运行覆盖摘要
│   └── ab-comparison.md        # 裸 PyMuPDF vs 本 Skill 的公开 A/B 对照
├── examples/
│   ├── example-case.json       # 最小输入示例（示例数据）
│   └── example-output.json     # 最小输出示例（示例数据）
├── src/
│   └── reproduce.py            # 复现入口（调用 run_case.py）
└── characterization.json       # 已知失败模式
```

## 依赖

- Python 3.8+
- PyMuPDF（`pymupdf`；旧版本为 `fitz`）
- 可选：Tesseract OCR（扫描页）
- 不依赖网络；运行时不安装任何包

检查环境：

```bash
python3 -c "import pymupdf; print(pymupdf.__version__)"
```

## 快速开始

```bash
# 1. 解析 + 生成 result.json 草稿
python3 scripts/run_case.py --input /input --output /app/output --work /app/work

# 2. 阅读简报，补答 pending_fields 到 answers.json，然后合并
python3 scripts/contract.py apply --result /app/output/result.json \
  --patch /app/work/answers.json --case /input/case.json

# 3. 自检
python3 scripts/contract.py validate --result /app/output/result.json \
  --case /input/case.json --work /app/work
```

单篇 PDF 也可以直接解析：

```bash
python3 scripts/pdf_structure.py paper.pdf --out ./parses
python3 scripts/query.py --parse ./parses/paper.parse.json --summary
```

## 设计要点

1. **阅读顺序**：递归 XY-cut。先找竖向空白分栏（左→右），再找横向空白分段（上→下）；跨栏标题/大图会阻断竖向切分，避免把两栏文字串成一句。
2. **页眉页脚**：跨页重复文本、页码、期刊版权行、版式噪声从正文剔除，原始块保留在 `pages[].margins` 供复核。
3. **章节**：字号、粗体、编号、常见章节名联合判定；首页摘要之前的标题/作者/单位按前置信息处理，不混入章节树。
4. **表格**：PyMuPDF `find_tables` 的 lines 策略优先，文本策略兜底；输出 cells、Markdown、bbox、填充率与置信度。
5. **证据**：每个块有 `p{页}-b{序}`，表格 `p{页}-t{序}`，图 `p{页}-f{序}`，公式 `p{页}-eq{序}`；key 结论可回查。
6. **诚实降级**：扫描页无 OCR 时只标记不猜字；加密 PDF、损坏 PDF、缺失材料分别报告；无法判断的字段留空并写 `uncertainty`。
7. **契约驱动**：`output_contract` 的字段名与层级优先；未知字段留给 Agent 补答，不擅自改名或编造。

## 本地测试记录

以下为开发阶段的真实运行（同一台 WSL 机器，Python 3.14 + PyMuPDF 1.28.5）：

| 输入 | 页数 | 版式 | 耗时 | 表格 | 图 | 参考文献 | 说明 |
|------|------|------|------|------|----|----------|------|
| 英文双栏期刊论文 A | 41 | 双栏 + 大量表格 | ~63 s | 3 | 20 | 95 | 低文本页 8/22（整页图）|
| 中文单栏综述 B | 16 | 单栏中文 | ~15 s | 3 | 3 | 53 | 章节 19 个 |
| 公开 arXiv 论文 C | 16 | ACM 双栏 | ~19 s | 5 | 7 | 23 | 子图标签已从章节剔除 |
| 扫描件 D | 1 | 图片型 | <1 s | 0 | 1 | 0 | 无 OCR 工具，标记低文本页 |

A、B、D 为本地私有测试材料，不在仓库中分发；这里只记录匿名化的运行指标。C 为公开 arXiv 论文。

完整测试日志见 `references/local-test-run.md`，运行覆盖摘要见 `references/coverage-summary.json`，与裸 PyMuPDF 的公开对照见 `references/ab-comparison.md`。

## 已知限制

见 `references/limitations.md`。重点：公式不还原 LaTeX；无框线复杂表格可能漏检；作者/单位仅启发式；扫描件 OCR 依赖 Tesseract。

## 提交轨迹说明

为保护本地私有测试材料，提交用的 Agent 轨迹是**真实会话的脱敏副本**：本地桌面论文的路径、标题与正文片段已替换为脱敏标记，AccessKey 等凭据已移除；比赛相关操作、脚本开发与公开 arXiv 论文测试记录保留。脱敏不改变轨迹中的操作顺序与工具调用。

## 版本

- 1.2.0（2026-11-29）：加固项——abstract 证据 quote 回退块内原文落地；表格/图/公式 artifact 的 quote 纳入落地校验（`validate --strict`）；补答模板附候选证据块（标注待确认，不直接写结果）；入口惰性导入 PyMuPDF 重依赖，顶层异常兜底写 `result.json`；材料缺失判 `undetermined`、全部解析失败判 `failed`，退出码均为 0；`parse_one` 兜底建输出目录。
- 1.1.0（2026-11-29）：新增 evidence quote 落地校验、`answers.template.json` 补答模板、表格题注与跨页续表关联、作者/单位启发式提取；放宽公式编号正则（全角括号 / Eq. (n)）；修复 `query.py --section` 子章节被截断的问题。
- 1.0.0（2026-11-29）：首个版本，覆盖正文、阅读顺序、章节、表格、图注、公式编号、参考文献、扫描页检测。
