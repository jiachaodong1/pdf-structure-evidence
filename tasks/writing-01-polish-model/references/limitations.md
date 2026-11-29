# 限制与失败模式（model-first v4）

## 1. 设计边界

- **model-first**：润色质量取决于执行模型的语义判断。脚本只保证：
  坐标可回查、受保护 token 可审计、契约字段完整、失败可暴露。
  脚本不生成润色正文，因此不会替模型“保底”写出一份可交付文本。
- 如果执行模型没有写 `revised_text`，结果停在 `partial`，`validate`
  报“revised_text 为空”；这是设计要求，不是脚本故障。
- 如果执行模型写了整段重写、改数字/引用/图表、升降限定强度，脚本会
  拦截或降级，但不会自动修复；模型必须自己改回。

## 2. 确定性检查的边界

- `conservation` / `audit` 是 token 级核对，不证明语义等价。
- 会漏检：
  - 化学式、上标/下标、补充材料编号、复合单位内部（`mg/kg` 只识别 `mg`）；
  - 图片内文字、扫描件无文本层；
  - 同一 token 在原文/改文位置不同但计数相同的“指向漂移”；
  - 同层近义词替换造成的细微语气变化（may vs might）；
  - `significant / substantial / novel / best` 等统计/评价词不在三层限定
    词表内；模型应保留其原意，第三方需结合上下文复核。
- 会误报：
  - 词形变化（indicate→indicates）在 changes 未覆盖时可能被报为
    missing/added；`_morph` 会缓解，但不完整；
  - 中文“表明”同时计入 moderate/strong 两层；替换会触发强度变化；
  - 中英文混排时，语言检测与句子切分可能不完美。

## 3. 分节识别

- 基于标题启发式：识别 Abstract / Introduction / Methods / Results /
  Discussion / Conclusion / Related work / References / Appendix 等。
- 无标题、标题拆行、标题语言混杂、标题与正文粘在同一行时，可能归入
  `front_matter` / `unspecified`；不猜测。
- 章节顺序不固定（Results 可在 Methods 前），`section_map` 按标题而非
  位置。
- 2509 类“Results”小节（如 “2.4 RMT-guided sparse PCA outperforms
  baselines”）不会被误判为整节标题；这是有意保守。
- `strength_preserved` 只是节内计数相等，不是语义等价。

## 4. 材料与格式

- 支持：txt / md / markdown / tex / rst / docx / pdf。
- 不支持：doc、rtf、xls/xlsx、ppt/pptx、odt、html、epub 等；会在
  `uncertainty` 说明。
- docx 只提取段落文本（不还原格式）；表格内文字标为 table。
- PDF 需要 PyMuPDF；缺库时 PDF 材料摄取失败，其他格式不受影响。
- 扫描件/无文本层 PDF：不猜文字，标 `uncertainty`；有 OCR 时以 OCR
  文本为准，可能含识别错误。
- 表格/公式/参考文献块在 `structure` 检查中要求逐字保留；PDF 提取的
  空白/换行可能使逐字比对失败，需人工复核。
- 超长材料：`query.py` 按需读取；`revised_paragraphs` 可分批提交。仍超
  预算时先交付已完成的 result.json，在 `uncertainty` 说明未覆盖部分。

## 5. 术语

- 术语候选来自：case.json 约束、显式“全称 (缩写)”定义、常见英美拼写
  漂移（tumour/tumor 等）。
- 自动检测只识别显式定义；没有显式定义的术语不会被猜测。
- 中文译名不参与英文术语的变体检查；`PD-1抑制剂` 不会被要求改成
  `PD-1 inhibitor`。
- 术语表覆盖不到的语义近义词由模型判断；不确定时写 `confirm_items`。
- 拼写漂移的标准形式由脚本按出现频率/首次出现选择，可能与目标期刊
  惯例不同；模型可在 answers.json 中修改 terminology_table。

## 6. 长文本与重复运行

- `run_case` 对同一输入是确定性的（坐标、token、分节统计一致）。
- `apply` 对同一份 answers.json 是幂等的；重复 apply 不会漂移。
- 模型每次润色可能有措辞差异；`changes` 必须逐条记录，第三方可复核。
- 不要为了“更快”跳过 `checks.py all` / `validate`；它们会拦截改数字、
  改图表、强度升级、坏 quote、无记录重写。

## 7. 诚实性

- 示例文件统一标注“示例”，不是正式案例结果。
- 不预测、不编造平台分数；本地测试只证明流程与拦截能力。
- 材料缺失、无法判断、运行失败分别写 `uncertainty` / `confirm_items` /
  `status`；不把“无法判断”写成事实。
- 不新增材料外的事实、数据、文献、结论；需要补充的内容交作者。
