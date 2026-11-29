# model-first 协议（v3 核心）

## 1. 分工

| 角色 | 做什么 | 不做什么 |
|------|--------|----------|
| 脚本 `run_case.py` | 解析材料、抽取证据、生成字段要求/大纲/清单、写 pending 草稿 | 不生成正文、不写贡献/空白/比较句 |
| 脚本 `contract.py` | 合并 `answers.json`、检查字段/引用/证据/结构 | 不判断学术质量、不替模型补写 |
| 脚本 `compose.py` | 引用归一化、导出正文/文献表/核对报告 | 不改写语义、不新增事实 |
| Harness 模型 | 读证据包，在 `answers.json` 中真实写作全部必写字段 | 不编造文献/数字/结果；不把证据句拼成正文 |

v3 与 v1/v2 的根本差异：v1 留空等模型写但缺写作支撑；v2 用规则自动拼草稿，
正文句来自材料逐字选取。v3 **不自动写正文**，脚本只提供证据、要求与校验，
写作判断完全交给模型。

## 2. 运行顺序

```bash
# 1. 摄取 + 证据包 + pending 草稿 + 模板/骨架
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work

# 2. 读简报与字段指南（不要一次把整个 JSON 塞进上下文）
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/evidence_pack.json --summary
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/evidence_pack.json --fields
python3 "$SKILL_DIR/scripts/query.py" --pack /app/work/evidence_pack.json --field introduction

# 3. 模型写作 answers.json（复制 skeleton，填值）
cp /app/work/answers.skeleton.json /app/work/answers.json

# 4. 合并 + 成稿 + 校验
python3 "$SKILL_DIR/scripts/contract.py" apply --result /app/output/result.json \
  --patch /app/work/answers.json --case /input/case.json --work /app/work
python3 "$SKILL_DIR/scripts/compose.py" --result /app/output/result.json \
  --case /input/case.json --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/contract.py" validate --result /app/output/result.json \
  --case /input/case.json --work /app/work --out /app/output/validation.json
```

`validate` 返回 `ok: true` 才算完成。`pending_fields` 非空时 `status=partial`。

## 3. answers.json 格式

键名与 `output_contract` 一致；标准别名（如 `intro`、`related_literature`）会被映射。
推荐直接使用字段名。示例结构（尖括号是说明，不是正文）：

```json
{
  "introduction": "<4-6 段目标语言正文，引用用 [@bibkey]>",
  "related_work": "<2-5 组，每组比较维度/做法/条件/局限/与本文关系>",
  "research_gap": "<由已引工作推出的空白 + 本文对应 + 范围>",
  "gap_derivation": [
    {"id": "G1", "gap": "<空白>", "gap_type": "shared_limitation",
     "supporting_works": ["<bibkey>"], "common_limitation": "<共同限制>",
     "how_addressed": ["C1"], "evidence": [{"block_id": "<id>", "quote": "<逐字>"}],
     "status": "supported"}
  ],
  "contributions": [
    {"id": "C1", "text": "<做了什么 + 范围>", "anchor": "<section/block>",
     "anchor_quote": "<逐字>", "status": "verified"}
  ],
  "related_work_groups": [
    {"id": "RW1", "group": "<路线>", "dimension": "<比较维度>",
     "members": ["<bibkey>"], "what_they_do": "<准确转述，带引用>",
     "conditions_or_limits": "<条件 + 共同局限>",
     "relation_to_this_work": "<继承/改变/不比较>"}
  ],
  "contribution_map": [
    {"id": "CM1", "contribution_id": "C1", "contribution": "<贡献句>",
     "method_or_result_anchor": "<block/section>", "anchor_quote": "<逐字>",
     "figure_or_table": [], "scope_caveat": "<适用边界>"}
  ],
  "claim_ledger": [
    {"id": "CL1", "claim": "<关键论断>", "kind": "background",
     "citation_keys": ["<bibkey>"],
     "evidence": [{"block_id": "<id>", "quote": "<逐字>"}],
     "status": "supported", "used_in": "introduction"}
  ],
  "citations": [],
  "evidence": [
    {"field": "introduction", "block_id": "<id>", "quote": "<逐字>", "supports": "CL1"}
  ],
  "bibliography": []
}
```

- `citations` 与 `bibliography` 可留空（`[]` 或 `null`）：`compose.py` 从正文引用派生。
  若模型自己写，必须与正文一致，compose 会以正文为准重建。
- 模板形态 `{ "_status": ..., "value": ... }` 也支持：apply 会取 `value`。
- 任何字段都不要写 `TODO`、`__FILL__`、`待补答` 等占位符；写不出就留 `null` 并说明。

## 4. 必写字段与可选字段

`answers.template.json` 每个字段有 `_required`：

- `_required: true`：契约语义字段 + `claim_ledger` + `evidence`，**必须写**；
- `_required: false`：`background`、`comparison_matrix`、`timeline` 等补充字段，
  建议写，空缺不阻塞；一旦写就必须有证据/引用。

任务四要素（背景、相关工作、研究空白、贡献）必须齐全；可以写在 `introduction` 内，
但独立字段（`research_gap`、`contributions`）更容易被逐条复核。

## 5. pending 语义

- `run_case.py` 后：所有语义字段 pending，`status=partial`，这是正常起点。
- `apply` 后：仍空/占位/脚手架 → pending；`citations`/`bibliography` 若正文已有
  可解析引用标记，则由 compose 派生，不阻塞。
- `compose` 后：引用与文献表填入；pending 重新计算。
- `validate`：契约字段空、引用不可解析、quote 找不到、claim 无支撑、分组成员未知
  → error；长度/比较词/元数据缺口/数字未核对 → warning。

## 6. 写作纪律（硬约束）

1. **必须写**：必写字段不能留空；无法判断时写 `null` 并在 `uncertainty` 说明，
   状态保持 partial，不能假装完成。
2. **不能编造**：不得新增文献库外引用；不得写材料中没有的数字、结果、数据集、作者、年份、DOI。
3. **不能拼接**：evidence 里的句子是证据，不是正文素材；正文必须自己组织论证、比较与过渡，
   逐字复制证据句会触发 quote/风格问题。
4. **引用落在论断上**：每个具体事实/他人结论/数字后写 `[@bibkey]`；不要段末堆引用。
5. **作者判断显式**：无文献支撑的空白/比较写 `status=author_judgment`，正文用
   “we argue / we believe / 我们判断”，不挂虚假引用。
6. **证据逐字**：`evidence.quote` 从材料或文献 raw 复制；validate 会回查。
7. **范围限定**：贡献与空白都写适用范围；不把材料未覆盖的数据/语言/任务写进贡献。

## 7. 预算与降级

执行预算：64 次模型请求、900 秒、单次 16384 tokens。建议：

1. 先跑 `run_case.py`，读 `case_brief.md` + `query --summary`（约 1–2k tokens）；
2. 按字段读 `query --field`，每字段只取 5–8 条证据；
3. 先写 `introduction`、`related_work`、`research_gap`、`contributions`、
   `claim_ledger`、`evidence`（核心交付）；
4. 再补 `related_work_groups`、`contribution_map`、`gap_derivation`；
5. 最后按需补 `comparison_matrix`、`timeline`；
6. 每次 apply/compose/validate 后只读错误与 warning，不重读全文。

预算不足时：保留 `introduction`、`related_work`、`claim_ledger`、`evidence` 四件套，
其余字段留空并 `status=partial`，在 uncertainty 说明未完成部分；不得用空字段冒充完成。

## 8. 异常处理

| 场景 | 脚本行为 | 模型应做 |
|------|----------|----------|
| 空输入/坏 PDF | 不崩，warnings + 空证据包 | 说明材料不可用，status=partial，不编造 |
| 无 output_contract | 使用标准核心字段 | 写 introduction/related_work/gap/contributions/ledger/evidence |
| 文献库为空 | bibliography=0，review_flags 警告 | 不引用；在 uncertainty 说明；可写无引用背景但需标判断 |
| 引用 key 不存在 | validate `unresolved_citation` | 改用文献库 key 或删除该引用；不能造条目 |
| quote 找不到 | validate `quote_not_found` | 改证据为逐字原文或删论断；绝不改 quote 去凑 |
| 数字不在材料 | warning `number_not_in_source` | 删除数字或改引含该数字的原文 |
| PDF 元数据不全 | warning `citation_metadata_incomplete` | 留空并在 uncertainty 说明，不补造 |
| 分组缺维度/关系 | warning | 补写维度、条件、与本文关系 |
| 契约自定义字段 | pending + 模板说明 | 按字段说明写作；无法判断写 null 并说明 |
