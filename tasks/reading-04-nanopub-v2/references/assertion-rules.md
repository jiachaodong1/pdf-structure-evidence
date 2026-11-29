# 断言抽取与质量检查规则（C1–C11，可复现判定依据）

v2 在 `extract.py` 输出每条断言的**前**执行本页检查作为门禁；
`nanopub.py finalize` 再对最终结果复跑一遍，把结果写入每条 np 的
`checks`。判定依据全部是正则/词表/阈值，可复现。

## 拆得细：断言粒度判据

1. **一条断言 = 一个可判断真假的主张**。复合句按连接词拆分：
   - 并列/转折：`and, as well as, in addition, moreover, furthermore,
     but, however, whereas, while, although, though, despite, in contrast,
     on the other hand, ;`
   - 因果/目的：`because, due to, thus, therefore, hence, consequently,
     leading to, resulting in, causing, driven by, indicating, suggesting,
     so that, thereby, which leads to`
   - 中文：`，同时 / ，并且 / ，从而 / ，因此 / ，优于 / ；/ 。`
2. 脚本支持：`nanopub.py sentences` / `query.py --sentences` 把正文块切成
   带稳定 id（`p3-b5-s2`）的句子，并给含连接词的句子打 `split_hint`。
3. **C1 检查**：断言文本含 ≥ 2 个连接词，或长度 > 600 字符 → `warn`
   （v2 输出前直接拒绝，避免过宽断言进入结果）。
4. 限定范围：数据集/任务/条件能从句中确定时写入 `assertion.scope`；
   抽不到写 `null`，不猜测。
5. 情态：`reported`（原文报告）/ `hypothesized`（may/might/could）/
   `possible`（can）/ `claimed` / `observed`，写入 `assertion.modality`。

## 对得上：证据绑定与最小充分性判据

1. 每条断言至少 1 条 evidence；`quote` 必须从对应 block / 表格 /
   图题注 / 公式的原文**逐字复制**。v2 的 quote 直接取原句/分句连续子串。
2. **C4 检查（quote 落地）**：quote 归一化（去空白/标点、小写）后必须
   出现在对应 block 原文或 artifact（表格 markdown/题注、图题注、公式文本）
   中；找不到 → `fail`。多文档时按 evidence.document 限定来源。
3. 最小充分性：
   - v2 用 `minimal_quote` 把 quote 收缩到"主体起点 → 客体终点"的最短
     连续子串（仍为原文子串），优先满足"恰好包含主体与谓词证据"；
   - **C8 检查**：quote > 500 字符 → `warn`（v2 输出前拒绝）；
   - 多条证据支撑同一断言时用 `multiple_sources`，逐条列出。
4. 直接证据与间接推论分开：原文直接陈述 → `direct_quote` /
   `table_data` / `figure_caption` / `formula_text`；需要跨句拼合或推理 →
   `inferred_from`，并写明推断路径。
5. **C5 检查（主体落地）**：subject 归一化后应出现在至少一条 evidence
   quote 中；代词/泛指主语（it/they/we/this 等 ≤2 词）跳过；
   缺失 → `warn`（v2 输出前拒绝，除非主体是 `this paper` 这类归一化主语）。
6. **C2 检查（三元组完整性）**：subject/predicate/object 三者齐全；
   纯文本断言允许但 `warn`（下游检索受限）。

## 追得回：来源链路

1. 每条 np 的 `provenance` 必须包含：
   - `publication`：标题、作者、年份（版本/arXiv/DOI 有则必填）；
   - `location`：page + block_id（表格/图/公式用 artifact_id）；
     多文档时附加 `document` 源路径，附加 `section` 便于复核；
   - `method`：抽取方法。
   **C6 检查**：location 与 publication（title+year）缺一 → `warn`。
2. 版本链：arXiv 版本、DOI、发布时间写入 publication（脚本从原文/元数据提取）。
3. 源文件 SHA-256 保留在顶层 `sources` 与 provenance.source_file。
4. 作者为空时用首页启发式，并在 `publication.authors_source` 与
   `uncertainty` 标注，不冒充元数据。

## 质量检查判定依据汇总（C1–C11）

| 检查 | 判据 | 结果 | v2 输出前 |
|------|------|------|-----------|
| C1 粒度 | 连接词 ≥ 2 或长度 > 600 | warn | 拒绝 |
| C2 三元组 | subject/predicate/object 缺一 | fail（text_only warn） | 拒绝 |
| C3 谓词词表 | predicate 归一化后不在受控词表 | warn | 保留，降置信度 |
| C4 quote 落地 | quote 归一化后不在对应原文/artifact | fail | 拒绝 |
| C5 主体落地 | subject 不在任一证据 quote 中（代词跳过） | warn | 拒绝 |
| C6 来源完整 | location 或 publication(title+year) 缺失 | warn | 保留，降置信度 |
| C7 证据类型 | type 不在受控词表 | warn | 保留，降置信度 |
| C8 最小性 | quote > 500 字符 | warn | 拒绝 |
| C9 方向 | asymmetric 谓词且 subject=object | fail | 拒绝 |
| C10 id | id 重复 | fail | 拒绝 |
| C11 去重 | 归一化文本相似度 ≥ 0.9 或包含关系 | 标记 duplicate_of | 候选级已去重 |

**validate 的硬失败**：`contract.py validate` 除字段完整性外，还把 np 的
C2/C4/C9/C10 失败与 C5/C8 警告计为 errors（`ok=false`，非零退出），
因此"编造 quote / 主体缺失 / 方向错误 / 证据过长"在最终校验层也会被拦截。

## 去重与合并规则

1. 候选级（输出前）：
   - 三元组归一化完全相同 → 丢弃后者；
   - 断言文本相似度 ≥ 0.82 → 丢弃后者；
   - 同 subject + 同 predicate，object 相同/包含/相似度 ≥ 0.60 → 丢弃后者；
   - 跨文档文本相似度 ≥ 0.90 或三元组相同 → 丢弃，计入
     `quality_report.totals.cross_document_duplicates`。
2. 最终 `finalize` 仍跑 C11：相似度 ≥ 0.9 或包含关系（均 >20 字符）
   → 标记 `duplicate_of`；正常情况不应再出现。
3. 不自动合并不同主体的断言；去重记录写入 `quality_report.rejected`。

## 置信度

`extract.py` 写入确定性置信度，`finalize` 保留：

- `score`：0.45 + 三元组完整 0.15 + 受控谓词 0.12 + 主体落地 0.12 +
  quote 落地 0.10 + 高优先章节 0.05 + 数值结果 0.05 − 0.08/警告 − 0.20/失败。
- `level`：≥0.80 high；≥0.60 medium；否则 low。
- `signals`：触发项列表（triple_complete / controlled_predicate /
  subject_grounded / quote_grounded / section:<kind> / numeric_result）。
- `review_required=true`：low 条目必须人工复核；**低置信度保留，不丢弃**。
- `basis`：可复核的文字依据（警告/失败数 + 信号）。

## 不能编造与边界诚实

1. quote 找不到、数值对不上 → 保留原文措辞，拒绝该断言或降级，
   在 `uncertainty` / `quality_report.gaps` 写明；不得改写原文凑数。
2. 表格/图内数据只以 artifact 证据引用，不在 quote 中"翻译"成正文。
3. 扫描页无文字层、材料冲突、字段缺失分别写入 `uncertainty`。
4. 抽取是保守规则：漏掉的隐含主张记录为缺口，不补造。
