# 失败模式与边界

## 输入层

| 失败模式 | 检测/表现 | 处置 |
|----------|-----------|------|
| 扫描件无文字层 | `low_text_pages` | 标记，不猜文字；不处理 OCR |
| 加密/损坏 PDF | 解析异常 | `status=failed/partial`，写原因与可人工接管位置 |
| 非 PDF/纯文本 | 文本摄取 | 章节/锚点粒度下降，`uncertainty` 说明 |
| 超长文 | 耗时增加 | 用 `--max-pages`，保留已生成部分 |

## 结构层

| 失败模式 | 检测/表现 | 处置 |
|----------|-----------|------|
| 章节识别缺失/层级混乱 | `section_notes` 少或 level 异常 | 按可识别章节出笔记，`uncertainty` 说明 |
| 双栏/多栏错序 | 阅读顺序异常 | XY-cut + page/block 复核；仍异常标注 |
| 标题被当成正文/正文被当成标题 | section_title 异常 | 用 block_id 回查；必要时人工修正 |
| 章节跨页 | purpose_block 在下一页 | `next_section` 衔接；证据按实际 block |

## 笔记层

| 失败模式 | 检测/表现 | 处置 |
|----------|-----------|------|
| `paper_card` 语义槽为空 | `paper_card_candidates` 有/无候选 | 强制 partial；Agent 用候选/原文补答 |
| 信号句误命中 | purpose 不是该节主旨 | Agent 复核；可换 `key_sentences` 或原文句 |
| 术语候选含作者名/标题词 | `terms` 噪声 | 需 Agent 确认；`confidence` 标注 |
| 原文确实没有某槽 | 候选为空 | 写“原文未报告”+ `uncertainty`，不编造 |
| 表格/公式为图片 | 仅位置 | 记录位置，不声称理解内容 |

## 证据层

| 失败模式 | 检测/表现 | 处置 |
|----------|-----------|------|
| quote 跨块/跨句 | `evidence_unverified` | 回退到锚点 block 原文；或拆成多条证据 |
| block_id 不存在 | validate warning | 修正 evidence；不要保留假 id |
| 页码错乱 | page 与 block 不一致 | 以 parse.json 的 page/bbox 为准 |

## 不应声称的能力

- 不声称笔记是生成式综述；值来自原文句
- 不声称理解公式/图表科学含义
- 不声称章节切分/语义槽 100% 准确
- 不声称无 OCR 能处理扫描件
- 不声称术语表自动完整/正确
