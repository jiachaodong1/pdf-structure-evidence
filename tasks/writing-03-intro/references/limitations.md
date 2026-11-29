# 限制、失败模式与边界

本文件如实说明脚本能做什么、不能做什么，以及失败时如何降级。所有限制都应在 `uncertainty` 中体现，不静默修正。

## 1. 输入与解析

| 场景 | 影响 | 检测 | 处置 |
|------|------|------|------|
| 扫描 PDF、无文字层 | 无正文/文献可提取 | `coverage.low_text_pages`；`pages_with_text` 低 | `--ocr auto`（需 Tesseract）；否则 `status=partial`，写 uncertainty，不猜字 |
| 无 PyMuPDF | 退回 `pdftotext -layout` | 警告“PDF 使用 pdftotext 纯文本兜底” | 保留文本与参考文献；版式/表格/图表结构不可用 |
| 复杂双栏/跨栏 | 阅读顺序可能错乱 | 摘要/正文出现不连续句子；block 顺序异常 | 用 `query.py --page/--block` 核对；关键证据选可读块；不强行拼接 |
| 复杂表格 | 单元格/行列可能错位 | `tables[].fill_ratio/confidence` 低 | 表格证据用题注或原文句；不补空单元格 |
| 公式 | 只保留文本与编号，无 LaTeX 还原 | `formulas` 字段 | 引用编号与原文；不声称结构化还原 |
| 作者/单位 | 只能元数据或启发式 | `authors` 为空或 `authors_confidence` 低 | 写 uncertainty；不臆测 |
| 超长 PDF | 解析耗时/超预算 | 页数 > 200 | `--max-pages 40`；写“仅解析前 N 页” |
| 加密 PDF | 无法读取 | 异常信息 | 空密码可解则解；否则 failed/partial，写原因 |

## 2. 文献库

| 场景 | 影响 | 检测 | 处置 |
|------|------|------|------|
| PDF 参考文献区切分错误 | 作者/标题/期刊错位 | `confidence` 低；条目不完整 | 用 `query.py --references` 查看原文；必要时以 `raw` 为准，写 uncertainty |
| 纯作者-年份文献表 | 条目粘连/漏切 | `bibliography` 数量明显偏少 | 改用 BibTeX/RIS；或手工补条目；不编造 |
| 无编号文献表 | 只能整体切分 | `ref_block_id` 为空/条目少 | 同上 |
| 重复条目 | 同一文献多版本 | `dedup_report` | 三级判据合并；0.6–0.8 只提示 |
| 元数据缺失 | 作者/年份/来源为空 | `coverage.metadata_incomplete` | 保留原文；写 uncertainty；不补造 |
| 文献库为空 | 相关工作无法落到真实条目 | 警告“未发现文献库条目” | `status=partial`；只写作者判断并标注；不虚构引用 |

## 3. 分组与写作

| 场景 | 影响 | 检测 | 处置 |
|------|------|------|------|
| 论文无 Related Work 小节 | 只能按题名路线聚类 | `groups[].source=title_route` | 组名/成员是脚手架；Agent 按内容重组 |
| 题名术语跨学科 | 分组可能不合理 | 组内成员题名差异大 | 以材料内容为准调整；不迷信词表 |
| 只有题名、无摘要 | 转述只能到题名粒度 | `member_details.reported_claims` 为空 | 用题名可支持的动词；不推断机制 |
| 论文 Related Work 与本文路线不同 | 沿用原划分可能不贴合 | 组名与贡献不匹配 | Agent 可改组分名，但保留成员覆盖 |
| 文献库很大（>100 条） | 写作包/上下文过大 | `bibliography` 数量 | 按组取代表工作；`--limit` 控制查询；未引用条目在报告中列出 |

## 4. 引用与证据

| 场景 | 影响 | 检测 | 处置 |
|------|------|------|------|
| 未知 key/编号 | 引用无法回查 | `unresolved_citation` error | 改用文献库 key；删除或补条目 |
| 同名同年多条 | 作者-年份无法唯一解析 | `unresolved_citation`（同名同年） | 改用 `[@key]` |
| 非引用方括号 `[RAG]` | 被当作未知 key | `unresolved_citation` | 改为普通括号或去掉方括号 |
| quote 跨块/改写 | 回查失败 | `quote_not_found` error | 选连续原文片段；不改写 |
| 定位 block 错 | 可回查但 warning | `block_locator_incorrect` | 修正 page/block_id |
| 数字材料中没有 | 可能编造 | `number_not_in_source` warning | 删除或改引有数字的原文 |
| 引用元数据缺失 | 审稿风险 | `citation_metadata_incomplete` warning | 补文献库或写 uncertainty |

## 5. 语言与样式

- 支持中英文材料与写作；其他语言可提取但分类词表/句子切分可能退化。
- 支持 APA 7、GB/T 7714-2015 顺序编码、IEEE；其他样式按原文保留，不强行改写。
- 中文文献条目解析是启发式：作者/期刊切分需核对。
- 不做标题大小写“修正”、不做姓名大小写“修正”，避免失真。

## 6. 不联网

- 不验证 DOI/文献是否真实存在、作者机构、发表状态。
- 不检索新文献；只用输入文献库。
- 不做查重、不做引用影响力评价。
- 需要外部核验时，在 `uncertainty` 写明“未联网核验”，由作者完成。

## 7. 生成文本的边界

- 脚本不生成学术观点；Agent 负责论证与取舍。
- 自动提取的 `source_facts` 是候选句，可能包含噪声/重复；必须改写与筛选。
- 自动分组是脚手架，不保证学术上最优。
- `validate` 是确定性一致性检查，不判断论证质量、创新性、期刊适配。
- 生成稿必须经作者/同行评审后投稿；本 Skill 不替代学术判断。

## 8. 失败时的降级顺序

1. 保留 `result.json` 草稿与 `writing_pack.json`（run_case 已写盘）
2. 先完成 `introduction`、`related_work`、`claim_ledger`
3. 再补 `research_gap`、`related_work_groups`、`contribution_map`
4. 最后补 `citations`/`bibliography`（compose 可自动）
5. 无法完成的字段写 null/空，`status=partial`，在 `uncertainty` 逐条说明
6. 不为了“看起来完整”编造文献、数字或结果
