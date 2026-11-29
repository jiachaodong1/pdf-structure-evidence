# 限制与失败模式（必须如实告知）

## 断言与证据层

| 失败模式 | 影响 | 检测 | 处置 |
|----------|------|------|------|
| 回指（anaphora）主体 | 主语如 "This approach" 不在 quote 原文中 | C5 警告 | 换成 quote 中出现的措辞，或改用代词跳过规则并注明 |
| 跨句/跨段证据 | quote 必须取自单个 block/artifact | C4 fail | 用 `inferred_from` 并给出逐段 quote |
| 断言过宽 | 一条断言含多条主张 | C1 警告（连接词 ≥2） | 按连接词拆分 |
| 近重复断言 | 相似断言未合并 | C11 相似度/包含关系判重 | 保留首条，移除后续并在 uncertainty 的 source=quality_report 汇总条目中留痕 |
| 证据过长 | quote > 500 字符 | C8 警告 | 截取最小充分片段 |
| 自由谓词 | 词表外谓词影响下游合并 | C3 警告 | 尽量映射到受控词表（relation-vocabulary.md） |

## 解析层（继承自 pdf_structure 解析器）

| 失败模式 | 影响 | 检测 | 处置 |
|----------|------|------|------|
| 双栏首页跨栏块（如摘要跨栏） | 阅读顺序局部串栏 | 人工抽查 parse.md | 断言定位按 block_id 仍可回查；不依赖顺序拼接 |
| 扫描页无文字层 | 该页无正文块 | coverage.low_text_pages | 有 Tesseract 才 OCR，否则如实标注，不猜字 |
| 无框线复杂表格 | 表格漏检或行列错位 | tables 为空或 fill_ratio 低 | 表格文本仍在正文块中；用 body 证据引用 |
| 公式上下标/分式 | 提取文本丢排版结构 | 与页面视觉不一致 | 只引用编号与原文文本，不做 LaTeX 还原 |
| 作者-年份制参考文献 | 条目拆分不完整 | reference_count 偏少 | 按 block/page 引用原文，不编造条目 |
| 作者/单位启发式 | 可能缺失或误判 | authors/affiliations 为空 | 写入 uncertainty；断言不依赖作者启发式 |
| 年份众数推断 | 无 arXiv 编号/元数据年份时按正文年份众数推断，可能取错 | publication.year_source=body_year_mode | uncertainty 提示复核；断言不依赖年份字段 |

## 运行时

| 失败模式 | 影响 | 检测 | 处置 |
|----------|------|------|------|
| 无 case.json / 无 output_contract | 契约字段未知 | work/parse_index.json 的 `contract_found=false` | 使用默认 nanopub 字段集，并在 uncertainty 说明 |
| PDF 加密 | 无法解析 | pdf_structure 报错 | 结果 status=failed，写明原因 |
| 输入无 PDF | 无解析文档 | sources 为空 | status=failed，uncertainty 说明 |
| 预算不足（64 请求 / 900 s） | 补答不完整 | 剩余预算 | 先保存部分结果（run_case 已落盘草稿），status=partial 并写明 |

## 诚实性规则（继承并强化）

1. 断言文本可改写原文，但 quote 必须逐字；改写与原文的对应关系靠
   C4/C5 检查保证，检查不过的条目必须修正或降级。
2. 材料冲突（如两个表格同一指标数值不一致）→ 分别记录来源并在
   uncertainty 说明，不选边站。
3. 未报告的信息 → 该条断言不产出，或产出 `inferred_from` 并写明推断链。
