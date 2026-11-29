# A/B 与本地运行对照记录（阅读15｜文献知识图谱构建）

> 口径声明：以下数字来自**本地自造 mock 案例**（`work-test/jats-input` 等），**不是**官方盲测案例，**不是**正式 Benchmark；未做"裸 Agent 单遍抽取"的盲测对照。表中"加固前/加固后"指同一套本地 mock 分别跑本 Skill 的 v1.0.0 备份包与 v1.1.0 加固包，用于核验确定性检查项是否回归，不作为真实案例得分承诺。

## 1. 本地 mock 端到端（JATS 双论文，canned answers）

| 指标 | 加固前 v1.0.0 | 加固后 v1.1.0 | 说明 |
| --- | --- | --- | --- |
| 节点数 | 30 | 30 | mock 答案固定，加固不改变抽取内容 |
| 边数 | 19 | 19 | 同上 |
| 查询数 | 5 | 5 | ≥3 条，满足题面下限 |
| 扁平 evidence 条数 | 52 | 52 | nodes/edges/alignment/queries 展开 |
| 节点带出处占比 | 100% | 100% | source_id + paragraph_id + quote 齐全 |
| 边带出处占比 | 100% | 100% | 同上 |
| 节点 quote 回查命中率 | 100% | 100% | NFKC+空白归一后子串命中 paragraphs.jsonl |
| 边 quote 回查命中率 | 100% | 100% | 同上 |
| 实体类型枚举合规率 | 100% | 100% | 11 类枚举内 |
| 关系类型枚举合规率 | 100% | 100% | 10 类枚举内 |
| evidence_kind 合规率 | 100% | 100% | direct/reported/citation_context/inference |
| 边方向一致率 | 100% | 100% | direction == source->target |
| 悬空端点 | 0 | 0 | 边端点均为已定义节点 |
| 孤立节点 | 11 | 11 | 加固后 validate 显式列出孤立节点供复核（仅告警） |
| status / pending 一致性 | 一致 | 一致 | success 时 pending 为空 |

## 2. 异常路径对照（同一坏输入，加固前 vs 加固后）

| 场景 | 加固前 v1.0.0 | 加固后 v1.1.0 |
| --- | --- | --- |
| 损坏的 result.json 走 validate | `json.decoder.JSONDecodeError` traceback，退出码 1 | 输出 JSON 错误报告 `{"ok": false, "errors": [...]}`，退出码 0，不抛 traceback |
| manifest authors 为 dict 列表 | `TypeError: sequence item 0: expected str instance, dict found`，入口退出 1 | `_coerce_authors` 归一为字符串列表，正常落盘 result.json，退出码 0 |
| 无任何材料 | 写 failed 骨架，退出码 1 | 同样写 failed 骨架，退出码 0（partial/failed 落盘，不崩溃） |
| 顶层 list 补丁 | 静默按 queries 合并，无提示 | 按 queries 合并，但变更记录显式标注"若本应是 nodes/edges 请改为 dict" |
| 缺 PyMuPDF 的 PDF 材料 | `pdf_structure` 导入/解析异常可能上抛 | 捕获后返回空段落 + 警告，该篇降级跳过，不伪造正文 |
| 单篇材料解析异常 | 异常上抛，整份语料中断 | 该篇降级为空段落 + 警告，其余论文照常建语料 |

## 3. 加固后新增的确定性检查（validate，仅告警不阻断合法结果）

- 对齐 `merged` 缺 source_id/paragraph_id/quote → 告警；存在出处时逐条回查 quote。
- `not_merged` 引用的节点必须存在。
- 别名（aliases）条目出处完整性检查。
- 边 `direction` 与端点一致性检查。
- 实体类型 / 关系类型覆盖率提示（未覆盖的枚举类型列出，不强行凑类）。
- 孤立节点清单。
- 查询证据引用的节点/边必须存在（证据元素兼容 id 字符串与对象两种形态）。
- `success` 状态要求 `queries ≥ 3`（原为非空即 success）。

## 4. 未覆盖 / 已知边界

- 未在官方 3 个盲测案例上实测；上述本地指标不代表官方得分。
- 未做裸 Agent 对照盲测；"使用增益"的量化对照需在评测环境由 harness 跑同输入两版。
- `evidence_kind: direct` 的语义正确性（作者自述 vs 共现/转述）脚本无法判定，仍依赖 Agent 按 `evidence-rules.md` 标注。
- 启发式实体召回（候选术语表）本轮未实现，抽取覆盖度仍主要由 Agent 按 schema 完成。
