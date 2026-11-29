# 引用、证据与来源规则

## 引用

1. **只用文献库条目**：`bibkey` 必须存在于 `evidence_pack.json` 的 `bibliography`；
   不得凭记忆新增文献。
2. **引用落在论断上**：一句话有具体事实、数字或他人结论时才挂引用；不要整段末尾堆编号。
3. **转述忠实**：把原文的“可能/在 X 设置下”写成“证明/普遍”属于错误转述。
4. **元数据照抄**：作者、年份、标题、来源、DOI 以文献库为准；缺失就留空并在
   `uncertainty` 说明，不补造。
5. **作者判断显式**：无文献支撑的论断写 `status=author_judgment`，正文用
   “we argue / we believe / 我们判断”，不挂虚假引用。
6. **新近性**：只写材料中能确认的年份；不确定就不写“最近/最新”。

## 证据

- `evidence.quote` 必须逐字来自输入材料或文献条目 raw；validate 先查 block，
  再全文回退，最后查文献 raw。
- 有 `block_id`/`page` 就写；定位不符会给 warning。
- quote 不能改写、缩写、拼接；需要短引时用连续子串，不跳词。
- 每条关键论断至少一条证据，或在 `claim_ledger` 中挂 citation_keys。
- 图表作为证据时，用题注/编号与 block_id，不推断图内数值。

## 数字

- 只写材料中出现的数字（百分比、样本量、分数、页数、数据集规模）。
- 数字后给来源（引用、表号、block_id 或 fact id）。
- 不要做二次计算（如把 56.0 与 13.2 算成“4.2 倍”）除非材料明确给出。
- validate 会扫描百分比/小数/三位以上数字；年份与引用编号除外。

## 引用样式

- 正文用 `[@bibkey]`（推荐）或 `[n]`；compose 统一为目标样式。
- 支持 IEEE、APA 7、GB/T 7714-2015 的已实现子集；其他样式按纯文本保留。
- 同一处多篇引用写 `[@a; @b]`。
- 作者-年份叙述式引用 `Author et al. (Year)` 可被解析，但推荐用 `[@key]` 避免歧义。

## 来源映射

- `sources`：输入文件路径、类型、字节数、SHA-256。
- `evidence`：字段、block_id/page、quote、supports。
- `claim_ledger`：论断、类型、引用、证据、状态、used_in。
- `citations`：key、作者、年份、标题、来源、DOI、evidence、cited_in。
- `bibliography`：只列正文实际引用，按目标样式格式化。
- `change_log`：run_case / apply / compose 的动作记录。

## 禁止

- 编造文献、作者、年份、DOI、数据集、实验结果；
- 用文献库外 key；
- 改 quote 去“凑”证据；
- 把示例/mock 写成正式案例结果；
- 把作者判断伪装成文献结论。
