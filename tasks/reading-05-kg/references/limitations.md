# 限制与失败模式

## 已知限制（如实告知）

1. **实体/关系抽取由 Agent 完成**：脚本只做 schema 约束、去重候选、证据回查、导出。
   抽取质量取决于 Agent 对原文的读取；本 Skill 用「确定性语料索引 + 证据回查 + 对齐记录」
   把可复核性提升到可验证，但不能保证抽取无遗漏（召回率依赖 Agent 通读质量）。
2. **JSON 材料形态启发式**：`build_corpus.py` 对材料 JSON 用文本键/ID 键启发式找段落；
   组织方结构如果与此不同（如段落嵌套在非标准键下），可能漏段——会在 corpus_brief 中告警，
   Agent 应人工核对段落数与材料实际段数。
3. **公式线性化**：JSON 材料中行内公式/上下标已线性化；本 Skill 照抄线性化文本，
   不做 LaTeX 还原；需要核对原排版时查 `secondary-publisher.xml`。
4. **PDF 路径依赖 PyMuPDF**：环境缺 PyMuPDF 或 PDF 解析失败时，该篇降级为空段落并写警告，
   不伪造正文、不中断其余材料；JATS 材料路径不需要 PyMuPDF；扫描页无 OCR 时只标记不猜字。
5. **命名规范化是保守的**：`canon` 做 NFKC（全角/半角、兼容字符）+ 小写/去标点/压空白，
   不展开缩写、不翻译；因此“同义词合并”不会被自动发现，需 Agent 主动判断
   （`suggest` 会给出缩写候选）。
6. **无实体链接到外部知识库**：本 Skill 不做 Wikidata/MeSH 等外部对齐，
   对齐只在语料内部、以原文证据为准。

## 失败模式与处置

| 模式 | 检测 | 处置 |
|-|-|-|
| 材料文件缺失/空 | corpus.json 生成失败或段落数为 0 | run_case 输出 `failed` + uncertainty，不伪造语料 |
| 材料 JSON 结构不识别 | corpus_brief 告警“未发现段落记录” | Agent 核对材料结构；仍无法解析时 status=partial 并写明 |
| 两篇材料同哈希（同内容多格式） | build_corpus 告警 | 不构成跨篇证据；对齐记录只认唯一标识符 |
| quote 与段落不符 | validate error | 用 --grep-paragraphs 重新定位并逐字复制 |
| 节点/边缺失证据字段 | validate error | 补 source_id/paragraph_id/quote；无法定位的条目删除 |
| 未记录对齐决策（同名候选） | validate warning | 依据原文补 merged 或 not_merged |
| merged 记录缺出处 | validate warning | 补 source_id/paragraph_id/quote，或改为 not_merged |
| 损坏的 result/answers/queries JSON | 加载处 try/except，输出 JSON 错误报告 | 检查补丁文件格式后重跑；不抛 traceback |
| 入口未预期异常 | run_case 顶层兜底，写 failed 骨架 | uncertainty 记录异常；partial 落盘，退出码 0 |
| 查询 < 3 个 | validate warning，status 不能 success | 补查询并 --run-queries 执行 |
| 预算（64 请求/900 秒）不足 | Agent 自检剩余时间 | 先保证 nodes/edges + 证据落地（partial），查询与导出后补 |
| 超大语料 | corpus 段落数很大 | 用 --grep-paragraphs 定位，不要整份读入上下文；先抽标题/摘要/方法段 |

## 维护信息

- 版本：1.1.0（随本目录 characterization.json 同步）
- 依赖：Python 3.8+（仅标准库）；PDF 路径另需 PyMuPDF
- 更新方式：schema 枚举变化时同步修改 `scripts/graph_contract.py` 顶部枚举
  与 `references/entity-relation-schema.md`，并在 characterization.json 记录。
