# 断言抽取与质量检查规则（可复现判定依据）

四个目标对应的硬规则与脚本检查项。`nanopub.py finalize` / `check` 会按
C1–C11 逐条判定，结果写入每条 nanopublication 的 `checks` 字段；
判定依据全部可复现（正则/词表/阈值如下）。

## 拆得细：断言粒度判据

1. **一条断言 = 一个可判断真假的主张**。复合句按连接词拆分：
   - 并列/转折连接词：`and, as well as, in addition, moreover, furthermore,
     but, however, whereas, while, although, though, despite, in contrast, on
     the other hand, ;`
   - 因果连接词：`because, due to, thus, therefore, hence, consequently,
     leading to, resulting in, causing, driven by, indicating, suggesting,
     which leads to`
   - 因果句至少拆成"主张"与"理由"两条（理由可并入 evidence 而不单列断言）。
2. 脚本支持：`nanopub.py sentences` / `query.py --sentences` 把正文块切成
   带稳定 id（`p3-b5-s2`）的句子，并给含连接词的句子打 `split_hint`。
3. **C1 检查**：断言文本含 ≥ 2 个连接词，或长度 > 600 字符 → `warn`
   （可能过宽，建议再拆）。
4. 保留条件与限定范围：数量/时期/条件/适用对象写入 `assertion.scope`；
   无范围时写 `null`，不得省略成无条件的绝对化表述。
5. 情态区分：`reported`（原文报告）/ `claimed`（作者主张）/ `hypothesized`
   （假设）/ `observed`（观察），写入 `assertion.modality`。

## 对得上：证据绑定与最小充分性判据

1. 每条断言至少 1 条 evidence；`quote` 必须从对应 block / 表格 / 图题注 /
   公式的原文**逐字复制**。
2. **C4 检查（quote 落地）**：quote 先按**连续子串**口径匹配（仅折叠空白、
   保留标点、小写），未命中再按去标点空白归一化（小写）匹配；两种口径都找不到
   → `fail`。匹配范围限定在该 `block_id`/`artifact_id` 对应的原文；多文档时
   按 `evidence.document` 限定来源，避免不同 PDF 的同号块串号。判定可复现。
3. 最小充分性：
   - 优先引用"恰好包含主体与谓词证据"的最短片段；
   - **C8 检查**：quote > 500 字符 → `warn`（可能不是最小片段）；
   - 多条证据支撑同一断言时用 `multiple_sources`，各条分别列出。
4. 直接证据与间接推论分开：
   - 原文直接陈述 → `direct_quote` / `table_data` / `figure_caption` /
     `formula_text`；
   - 需要跨句拼合或推理 → `inferred_from`，并在 quote 之外写明推断路径。
5. **C5 检查（主体落地）**：三元组 subject 归一化后应出现在至少一条
   evidence quote 中；代词/泛指主语（it/they/we/this 等 ≤ 2 词）跳过；
   缺失 → `warn`（可能主体混淆或证据不匹配）。
6. **C2 检查（三元组完整性）**：subject/predicate/object 三者齐全；
   纯文本断言（无三元组）允许但 `warn`（下游检索受限）。

## 追得回：来源链路

1. 每条 np 的 `provenance` 必须包含：
   - `publication`：标题、作者、年份（版本/arXiv/DOI 有则必填）；
   - `location`：page + block_id（表格/图/公式用 artifact_id）；
   - `method`：抽取方法。
   **C6 检查**：location 与 publication（title+year）缺一 → `warn`。
2. 版本链：arXiv 版本、DOI、发布时间写入 publication（脚本自动从原文提取）。
3. 源文件 SHA-256 保留在顶层 `sources` 与 provenance.source_file，便于复核。

## 质量检查判定依据汇总（C1–C11）

| 检查 | 判据 | 结果 |
|------|------|------|
| C1 粒度 | 连接词 ≥ 2 或长度 > 600 | warn |
| C2 三元组 | subject/predicate/object 缺一 | fail（纯文本断言 warn） |
| C3 谓词词表 | predicate 归一化后不在受控词表 | warn |
| C4 quote 落地 | quote 归一化后不在对应原文/artifact 中 | fail |
| C5 主体落地 | subject 不在任一证据 quote 中（代词跳过） | warn |
| C6 来源完整 | location 或 publication(title+year) 缺失 | warn |
| C7 证据类型 | type 不在受控词表 | warn |
| C8 最小性 | quote > 500 字符 | warn |
| C9 方向 | asymmetric 谓词且 subject=object | fail |
| C10 id | id 重复 | fail |
| C11 去重 | 归一化文本相似度 ≥ 0.9 或包含关系（>20 字符） | 保留首条，移除后续；在 `uncertainty` 的 `source=quality_report` 汇总条目中留痕 |

置信度：0 失败且警告 ≤1 → high；0 失败且警告 ≥2 → medium；有失败 → low。
`basis` 写明判定依据，见每条 np 的 `checks`。

## 去重与合并规则

1. 归一化断言文本（去空白/标点、小写）两两比较：
   - SequenceMatcher 相似度 ≥ 0.9，或较长文本包含较短文本（均 > 20 字符）
     → 视为重复。
2. 重复条目**从交付列表移除**：保留先出现的第一条，后出现的记入
   `uncertainty` 的 `source=quality_report` 汇总条目
   （`duplicates_removed`：`id` + `duplicate_of`）留痕，
   可回溯；重复不计入失败检查，也不把先出现条目判为 fail。
3. 不自动合并不同主体的断言；只有同主体同谓词同对象的完全重复才判重。

## 质量汇总（折叠进 uncertainty）

`finalize` 默认不另开顶层字段，而是向 `uncertainty` 追加一条
`source=quality_report` 的条目；若 `output_contract` 明确声明
`quality_report`，则按契约保留顶层字段。汇总全部由确定性检查得出，
不新增抽取：

- `quality.accepted`：保留的断言数；`warnings`/`errors`：全部 np 的警告/失败数；
  `duplicates_removed`：被去重移除的条目数；`gaps`：未产出断言等缺口数；
  `quotes_checked` / `quotes_verified`：evidence quote 校验数与命中数。
- `duplicates_removed`（条目级）：被移除条目的 `id` 与指向的 `duplicate_of`。
- `gaps`（条目级）：有材料但未产出断言等无法自动弥补的缺口说明。
- `note`：上述计数的可读摘要；判定口径即本节 C1–C11。

## 不能编造与边界诚实

1. quote 找不到、数值对不上 → 保留原文措辞，`status` 降为 `partial`，
   在 `uncertainty` 写明；不得改写原文凑数。
2. 表格/图内数据只以 artifact 证据引用，不在 quote 中"翻译"成正文。
3. 扫描页无文字层、材料冲突、字段缺失分别写入 `uncertainty`。
