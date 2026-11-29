# literature-knowledge-graph：文献知识图谱构建 Skill

围绕「文献知识图谱构建」的可复用 Skill：从论文材料（JATS 段落 JSON/XML 或 PDF）
抽取带证据的实体与关系，做跨论文对齐与冲突记录，支持真实查询与 JSON-LD / Turtle /
Markdown 导出。核心保证：**每个节点和每条边都能回到论文的 source_id + 段落 ID +
原文 quote**，`validate` 逐条回查。

对应赛题：玻尔 Playground `product-arena-10-760d1a0b`（阅读15｜文献知识图谱构建）。

## 用途与适用条件

- 输入：`/input/case.json`（含 output_contract）+ 两篇论文材料
  （`corpus-manifest.json` / `material.json` / `primary-material.json` /
  `secondary-material.json`，或 PDF）
- 输出：`/app/output/result.json`（契约字段齐全 + 证据）+ 图谱导出文件
- 适用：需要“抽得准、连得对、对得齐、查得到回得去”的科研文献图谱任务
- 不适用：无证据回查要求的百科概念图；外部知识库实体链接

## 安装与依赖

- Python 3.8+（脚本只用标准库）
- PDF 材料路径需要 PyMuPDF（`pip install pymupdf`；旧版 `import fitz` 亦可）
- 无其他依赖；不联网

## 快速开始（本地）

```bash
SKILL_DIR=/path/to/this/skill
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input mock-input --output mock-output --work mock-work
```

`mock-input` 至少包含 `case.json`（带 `output_contract`）与论文材料文件。
完整流程见 `SKILL.md` 的「工作流程」。

## 关键方法

1. **统一语料索引**（`build_corpus.py`）：把不同形态的材料归一为
   `{source_id, paragraph_id, section, text}` 段落索引，保留每篇 SHA-256；
   同哈希材料告警“不构成跨篇证据”。
2. **证据绑定与回查**（`graph_contract.py validate`）：每个节点/边的 quote
   与语料段落做归一化子串匹配；段落不存在或 quote 对不上即报 error，
   杜绝“编造定位”。
3. **保守规范化 + 显式对齐**：`canon` 做 NFKC（全角/半角、兼容字符）→ 小写/去标点/压空白，
   仅用于提出合并候选；合并/不合并决策由 Agent 依据原文写入 `alignment`，脚本校验记录完整性。
4. **真实查询**（`graph_query.py --run-queries`）：查询按命中的节点/边扩展 1 跳子图，
   自动回填每项证据的 quote 与段落节选；无结果如实记录 `unresolved`。
   `graph_contract.apply` 在 `queries` 为空时自动生成 ≥3 条（中心实体关系、单边关系、
   图谱概览），保证交付物完整；自定义查询仍可用 `queries.json` 覆盖。

## 测试与对照

- 本地功能测试：公开 arXiv 论文 `arxiv-2608.17550.pdf`（单篇拆两半构造双论文 mock，
  仅用于验证脚本路径，非正式案例；详见 references/ab-comparison.md）
- 本地对照记录：同一套自造 mock 在加固前后两版上的确定性检查指标与异常路径行为，
  见 `references/ab-comparison.md`；未做裸 Agent 盲测对照，非正式 Benchmark。
- 平台固定案例与白板由组织方提供，本仓库不包含正式案例答案。

## 目录

```
skill/
├── SKILL.md                  # Skill 本体（触发、流程、schema、示例）
├── README.md                 # 本文件
├── GITHUB_URL.txt            # 作品公开链接
├── characterization.json     # 失败模式与边界记录
├── scripts/                  # 实际运行的脚本（详见 SKILL.md「文件说明」）
├── references/               # schema、证据规则、限制、A/B 对照
└── examples/                 # 最小示例（示例数据，已标注）
```

## 许可与材料说明

- Skill 代码与文档：本仓库公开，供复现与复用。
- 测试材料：公开 arXiv 论文（arXiv:2608.17550），仅作本地功能验证；
  正式测试案例由赛事平台提供。
