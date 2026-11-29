# 论断—引用—证据规则

本文件定义 `claim_ledger`、`evidence`、`citations` 的填写规范，以及什么算“可回查”。

## 1. 三类论断

| 类型 | 定义 | 必须提供 | 正文措辞 |
|------|------|----------|----------|
| 材料事实 | 输入论文/文献中明确写出的事实、数字、结论 | `citation_keys` 或 `evidence`（page/block_id/quote） | 陈述句 |
| 归纳推断 | 由多条事实归纳出的比较/趋势 | 至少 1 条依据；建议列多条 | “Together, these results suggest…” |
| 作者判断 | 本文立场、假设、价值判断 | 无强制引用；建议给背景依据 | “We argue/we believe/我们判断/我们推测” |

`status` 对应：`supported` / `inferred` / `author_judgment`。不要把作者判断写成 `supported` 再挂一个不相关引用。

## 2. 引用规则

1. **引用必须来自文献库**：`bibkey` 存在于 `writing_pack.json` 的 `bibliography`。
2. **引用落在具体论断上**：一句话一个事实/结论；不要整段末尾堆引用。
3. **多引用**：同一句支持多个工作可用 `[@key1; @key2]`；compose 会格式化为 `[1, 2]` 或 `(A, 2020; B, 2021)`。
4. **不引无关工作**：为凑覆盖引用的文献会被视为噪声。
5. **不引未读内容**：只有题名时，只能写题名可支持的动词（proposes/studies/evaluates），不推断机制或结论。
6. **不伪造元数据**：作者/年份/来源缺失写 `uncertainty`；不补造 DOI 或作者。
7. **数字**：只写材料中的数字；每个数字最好在 `evidence.quote` 中出现。validate 会提示未找到的百分比/小数/3 位以上数字。

## 3. 证据 quote 规则

- **逐字复制**：从 `writing_pack.json` 的 `blocks[].text` 或文献条目 `raw/ref_quote` 复制连续片段。
- **长度**：8–300 字符为宜；太短容易歧义，太长难核对。
- **定位**：优先给 `page` + `block_id`（PDF）或 `block_id`（文本块，page 可为 null）。
- **归一化**：validate 会归一化空白、引号、连字符换行；但不得改写词句。
- **跨块**：引用跨块时，选包含核心断言的单块；不要拼两个不连续片段。
- **文献证据**：可用参考文献条目的 `ref_block_id`/`ref_quote`；条目跨行时选包含作者/年份/题名的片段。
- **找不到时**：删掉该证据或改引能回查的句子；**不能**改 quote 去凑材料。

## 4. 空白推导账本

`gap_derivation` 每条：

```json
{
  "gap": "现有基准无法验证整页重建是否可回注。",
  "supporting_works": ["key1", "key2"],
  "common_limitation": "它们继承扁平文本或孤立元素评价，不要求回注编译。",
  "how_addressed": "CADP-Bench 用回注编译协议评价 1,630 个整页。",
  "evidence": {"block_id": "p2-b7", "quote": "原文句"}
}
```

- `supporting_works` 至少 1 条；没有则 `status=author_judgment`，正文明确写“我们判断”。
- `common_limitation` 要具体到机制/评价，不写“性能不足”。
- `how_addressed` 对应贡献 id 或方法/结果锚点。

## 5. 贡献对照账本

`contribution_map` 每条：

```json
{
  "contribution": "We introduce CADP-Bench, an expert-verified benchmark of 1,630 pages.",
  "method_or_result_anchor": "Section 4.2 / Table 4 / p7-b3",
  "anchor_quote": "CADP-Bench contains 1,630 expert-verified full academic pages…",
  "figure_or_table": [{"id": "p7-t1", "type": "table", "page": 7}],
  "claim_id": "CL6",
  "evidence": [{"page": 4, "block_id": "p4-b7", "quote": "…"}],
  "scope_caveat": "仅覆盖来源语料中的学术页面，不外推到任意文档。",
  "status": "verified"
}
```

- `status=verified`：已核对锚点；`candidate`：候选，validate 会提示。
- 一条贡献可以对应多个图表；至少一个锚点。
- `scope_caveat` 是防夸大条款，必须写具体范围。

## 6. quote 回查机制

`validate` 对每条 evidence：

1. 若给了 `block_id` 且该块存在：在该块文本中做归一化子串匹配。
2. 不匹配：在该 `doc_id` 的全部块中回退匹配；找到则 warning（定位不符）。
3. 仍不匹配：在全部文档块中匹配；找到则 warning。
4. 仍不匹配：在文献库 `raw/ref_quote` 中匹配。
5. 全部失败：error `quote_not_found`。

因此，**quote 可以定位不准（warning），但不能不存在（error）**。

## 7. 引用解析机制

支持：

- `[@bibkey]`、`[@key1; @key2]`（推荐）
- `[n]`、`[n, m]`、`[n–m]`（n 为文献表序号；compose 后为显示编号）
- `\cite{key}`、`\citep{key}`
- `(Author, Year)`、`(Author et al., Year)`、`Author et al. (Year)`

不支持/易错：

- 裸 `[RAG]` 这类非引用方括号会被当作未知 key（error）；如确为缩写，改写为普通括号。
- 作者-年份同名同年多条：无法唯一解析，需改用 `[@key]`。
- 编号超出文献表：error；不要手写编号，优先用 key。

## 8. 诚实性红线

1. 不编造文献、作者、年份、DOI、数据集、指标。
2. 不把“材料未报告”写成“没有研究”。
3. 不把作者判断写成“已有研究表明”。
4. 不把示例/mock 写成正式案例结果。
5. 不删除对本文不利的已引结果来制造空白。
6. 不确定的解析字段（作者/期刊切分）写进 `uncertainty`，不静默修正。
