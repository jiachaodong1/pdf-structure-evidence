# 限制与失败模式（必须如实告知）

## 断言抽取层（v2 规则）

| 失败模式 | 影响 | 检测 | 处置 |
|----------|------|------|------|
| 谓词词表未覆盖 | 有效主张漏抽 | `quality_report` 中候选少/缺口 | 记录 gap，不编造；可扩展 `extract.py` 词表后重跑 |
| 隐含/跨句主张 | 规则无法推理 | 缺口记录 | 人工补答或 `inferred_from`（需写明推断链） |
| 复杂指代（This approach / 该方法） | 主体无法落地 | C5 警告 | 拒绝该条；不猜前文主体 |
| 断言过宽（复合长句） | 一条含多条主张 | C1 警告（连接词 ≥2 或 >600 字符） | 输出前拒绝；按分号/对照从句拆分后再试 |
| 主体缺失/从句碎片 | 三元组方向或主语错误 | 主体门禁（空/代词/停用词/含第二谓语/图表引用） | 拒绝并记入 `quality_report.rejected` |
| 客体截断过度 | 丢失限定范围 | 人工抽查 | `object` 是原文子串；必要时人工补充 scope |
| 近重复断言 | 断言集冗余 | 文本相似度/三元组/同主谓宾相似 | 候选级去重；跨文档再查一次 |
| 自由谓词 | 下游合并/检索可能失效 | C3 警告 | 保留但降置信度；尽量扩展受控词表 |
| 低置信度 | 需要人工确认 | `confidence.review_required=true` | 保留不丢弃，按 evidence 回查 |
| 中文支持有限 | 分词、指代、复合句 | 中文规则 + 长度阈值（12 字符） | 已支持摘要/结果/结论常见句式；复杂中文仍可能漏 |

## 解析层（继承自 pdf_structure）

| 失败模式 | 影响 | 检测 | 处置 |
|----------|------|------|------|
| 双栏首页跨栏块 | 阅读顺序局部串栏 | 人工抽查 parse.md | 断言定位按 block_id 仍可回查；不依赖顺序拼接 |
| 扫描页无文字层 | 该页无正文块 | `coverage.low_text_pages` | 有 Tesseract 才 OCR，否则如实标注，不猜字 |
| 无框线复杂表格 | 表格漏检或行列错位 | tables 为空/fill_ratio 低 | 表格文本仍在正文块；用 body 证据引用 |
| 公式上下标/分式 | 提取文本丢排版结构 | 与页面视觉不一致 | 只引用编号与原文文本，不做 LaTeX 还原 |
| 作者/单位启发式 | 可能缺失或误判 | `publication.authors_source` / uncertainty | 标注来源；断言不依赖作者字段 |
| 多 PDF 的 block_id 重名 | 证据串号 | evidence/provenance 的 `document` 字段 | 按 document 限定来源；validate 已按此回查 |
| 脚注/许可/致谢混入正文块 | 非科研主张被当断言 | 句式过滤 + 章节排除 | 跳过；不产出 |

## 运行时

| 失败模式 | 影响 | 检测 | 处置 |
|----------|------|------|------|
| 无 case.json / 无 output_contract | 契约字段未知 | `_meta.contract_found=false` | 使用默认六字段，uncertainty 说明 |
| 契约含额外判断字段 | 无法确定性回答 | `pending_fields` 非空 | 生成 `answers.template.json`，补答后 apply/finalize |
| PDF 加密 | 无法解析 | pdf_structure 报错 | `status=failed`，写明原因 |
| 输入无 PDF | 无解析文档 | sources 为空 | `status=failed`，不编造 |
| 0 条可抽断言 | 空结果 | `quality_report.gaps` | `status=partial`，列出空字段，不硬凑 |
| 预算不足（64 请求 / 900 s） | 人工精修未完成 | 剩余预算 | 主结果已由 run_case 落盘；低置信度条目标注，不影响主交付 |

## 诚实性规则

1. 断言文本与 quote 均为原文连续子串；不得改写原文凑数。
2. 材料冲突（如两个表格同一指标数值不一致）→ 分别记录来源并在
   uncertainty 说明，不选边站。
3. 未报告的信息 → 不产出该断言；缺口写入 `quality_report.gaps`。
4. 低置信度不等于正确：`review_required=true` 的条目必须人工复核。
5. 本地 A/B 数字是公开材料实测，不是官方评分或正式 Benchmark。
