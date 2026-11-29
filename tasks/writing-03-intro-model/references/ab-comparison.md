# v1 / v2 / v3 对照

> v1 官方评分 62（已知事实）。v2/v3 没有平台正式分数；本表只比较设计与可验证行为，
> 不编造任何评分或运行时长。

| 维度 | v1 | v2 | v3（model-first） |
|------|----|----|-------------------|
| 语义字段 | 空字段 + pending，Agent 自己写 | `autowrite.py` 用规则自动拼完整草稿 | 保持 pending；脚本不生成正文 |
| 正文来源 | Agent | 材料原文句逐字 + 模板连接句 | Harness 模型真实写作 |
| 证据支撑 | 有 pack，但写作无强制入口 | 自动句带引用/证据，但可能生硬 | `evidence_pack.json` 逐字段给证据/要求/大纲/清单 |
| 写作入口 | 无模板 | `answers.template.json` 偏“自动值摘要” | 富模板 + 短骨架 + `query --field` |
| 核心风险 | Agent 不写就 partial | 规则句生硬、分组/关系可能不准 | 模型不写/写空 → apply 仍 partial；形式校验兜底 |
| 引用校验 | validate 引用/quote/数字 | 同 v1 | 同 v1，另查 gap 支持文献、贡献 id、分组覆盖 |
| 通过标准 | `validate.ok` | `validate.ok` + 自动填充报告 | `validate.ok` + 语义字段非空 + 证据链完整 |
| 测试 | mock 人工补答 | mock 自动稿 + 公开 PDF | mock/公开 PDF 的示例模型 answers + 空输入/无契约/缺库 |
| 适用场景 | 有 Agent 兜底 | 快速出可核对底稿 | 需要真实写作质量、同时保留来源与校验 |

## v3 的关键变化

1. **写作与取证分离**：`run_case.py` 只解析材料、抽证据、写要求；正文完全由模型写。
2. **富证据包**：每个语义字段有 requirements / outline / evidence / example_shape / checklist，
   证据带 `block_id/page/quote/citation_keys`，可逐条回查。
3. **模板不冒充答案**：所有 `value` 为 null；`_status=PENDING_MODEL_WRITE`；
   `_required` 标明必写字段；空值 apply 后仍 partial。
4. **校验更贴近任务四问**：除引用/quote 外，新增 gap 支持文献、贡献 id 对应、
   分组成员覆盖、作者判断措辞、数字一致性、语义字段数量。
5. **健壮性**：空输入、无契约、缺文献库、坏 PDF 均不崩；缺口写入 review_flags/uncertainty。

## v2 仍然有用的部分

- PDF/文本/文献库解析、块级定位、引用分析、样式格式化；
- 相关工作分组候选、事实分类、覆盖统计；
- `compose.py` 的引用归一化与正文/文献表导出。

v3 复用这些确定性能力，但把 `autowrite.py` 及所有“规则拼正文”的逻辑移除。

## 不比较的部分

- 不声称 v3 的平台分数高于 v1/v2；正式分数由平台固定案例与评审决定。
- 不声称 v3 在所有学科/语言上优于 v2；v3 的收益依赖模型是否按协议真实写作。
- 示例与 mock 结果不作为正式案例结果。
