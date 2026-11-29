# 确定性断言抽取规则（extract.py v2.0.0）

目标：不依赖人工补答，从 `parse.json` 的结论性章节生成**可回查**的原子断言。
所有规则都是正则/词表/阈值，可复现；`quality_report` 记录每条候选的命运。

## 1. 章节选择

只从以下章节抽断言（按优先级）：

| 章节类型 | 识别关键词 | 优先级 | 单篇配额 |
|----------|------------|--------|----------|
| abstract | abstract / 摘要 | 1.00 | 4 |
| conclusion | conclusion / concluding remarks / 结论 / 总结 | 0.96 | 5 |
| contributions | contribution / 贡献 | 0.93 | 3 |
| results | result / experiment / evaluation / finding / 结果 / 实验 / 评估 | 0.90 | 6 |
| discussion | discussion / 讨论 | 0.86 | 4 |
| summary | summary / 小结 | 0.84 | 3 |
| introduction | introduction / 引言 / 前言 | 0.72 | 3 |
| other | 其他未被排除章节 | 0.50 | 2 |
| captions | 表格/图题注（最多 2 条） | 0.60 | 2 |

排除：related work、background、references、acknowledg、appendix、
supplementary、ethic、broader impact、output requirement、prompt、
instruction、checklist、模板，以及中文相关工作/背景/参考文献/致谢/附录。
另跳过：脚注块（以 ∗/†/‡ 开头）、致谢/版权/许可/未来工作/代码链接句、
图表引用式主语、纯路线图句（"below, we / in this section"）。

## 2. 原子化切分

1. 句子切分复用 `nanopub.split_sentences`（保护 e.g./et al./小数；
   中文 `。！？；` 后无空格也可断句）。
2. 分句切分（`split_clauses`）：
   - 项目符号 `•` / `·`；
   - 分号 `;` / `；`；
   - 编号列表：`...: 1) ... 2) ...`；
   - 对照/目的从句：`, while` / `, whereas` / `, so that` / `, thereby`；
   - 中文：`，同时` / `，并且` / `，从而` / `，因此` / `，其中` / `，进而`。
3. 每条分句都是原句的**连续子串**，因此 quote 仍可被 C4 校验。
4. 长度门禁：英文 25–450 字符；中文 12–450 字符。过短丢弃，过长拒绝。
5. 句末悬垂分词（highlighting/suggesting/...）与不闭合括号从断言/quote
   末尾裁掉，裁后仍是原文子串。
6. **最小证据收缩**：构建 np 时把 quote 收缩到「subject 起点 → object 终点」
   的最短连续子串（`minimal_quote`）；subject 为 `this paper` 时从最近的
   `we/our` 起算。找不到主体/客体时回退整句。收缩后仍是原文子串，
   仍通过 C4/C5，且更接近最小充分证据。

## 3. 三元组抽取

顺序：**被动态 → 主动态（按出现位置）→ 系动词 → 中文谓词**。
每个候选都做主体/客体合法性检查；不合法则尝试下一个谓词位置，全部失败
则记录缺口。

### 3.1 谓词词表（节选）

| 原文动词 | predicate |
|----------|-----------|
| propose / introduce / present / formalize / release / construct / design / develop | proposes / introduces / presents / formalizes / releases / constructs / designs / develops |
| show / demonstrate / find / observe / report / suggest / indicate / reveal | shows / demonstrates / finds / observes / reports / suggests / indicates / reveals |
| achieve / obtain / reach | achieves |
| improve / enhance / boost | improves |
| reduce / decrease / lower | reduces |
| increase | increases |
| outperform / surpass | outperforms |
| exceed | exceeds |
| enable / allow / facilitate | enables |
| require / remain | requires / remains |
| use / employ / adopt | uses |
| study / filter / select / extend / offer / provide / support | studies / filters / selects / extends / offers / provides / supports |
| is/are/was/were + 过去分词 | is_<participle>（如 is_released / is_evaluated / is_obtained / is_trained） |
| 系动词 is/are/was/were | has_property |
| 中文：提出/表明/达到/优于/提高/降低/采用/包括 等 | proposes/shows/achieves/outperforms/improves/reduces/uses/includes |

完整受控词表见 `relation-vocabulary.md`。

### 3.2 主体规则

- 取谓词前的原文片段，清理篇章连接语、目的/条件状语从句前缀、
  章节编号前缀、尾部副词。
- `we / our paper / our work / this paper / the authors` → 归一为
  `this paper`（C5 按代词跳过，避免编造具体主体）。
- 拒绝：空主体、裸代词（it/they/this/...）、纯停用词、超长
  （>120 字符或 >14 词）、含第二个谓语、含逗号/分号、图表引用、
  "to/given/compared" 目的从句碎片。
- 主体必须能出现在 evidence quote 中（C5），否则拒绝。

### 3.3 客体规则

- 取谓词后的原文片段，在第一个修饰/并列/从句边界截断：
  `which/who/and/so/thereby/enabling/...`、`that`、`based`、`containing`、
  `improving`、`yielding`、中文 `，同时/并且/从而/因此/优于`。
- 同位语处理：`, a/an + 小写普通名词` 截断（"CADP, a paradigm" → "CADP"）；
  `, the + 大写专名` 保留（"architecture, the Transformer" 保留全名）。
- 去掉尾部引用编号 `[12]`、中文动词后缀"了/着/过"、介词 for。
- 拒绝：空客体、无字母/汉字、以"的"开头的定语从句残留、
  纯图表引用（"Table 3" / "these results in Table 3"）。

### 3.4 方向

subject 在谓词前、object 在谓词后，方向由构造保证；C9 再做
"非对称谓词 subject=object" 的失败检查。

## 4. 去重

候选级去重（输出前）：

1. 三元组归一化完全相同 → 丢弃后者；
2. 断言文本归一化相似度 ≥ 0.82 → 丢弃后者；
3. 同 subject + 同 predicate，object 相同/包含/相似度 ≥ 0.60 →
   视为重复（摘要与引言的同义复述）。

跨文档再做一次：文本相似度 ≥ 0.90 或三元组相同 → 去重，
计入 `quality_report.totals.cross_document_duplicates`。

## 5. 输出前质量门禁

对每条候选构建完整 np 后跑 `nanopub.check_one_np`：

| 检查 | 处理 |
|------|------|
| C1 过宽（连接词 ≥2 或 >600 字符） | **拒绝**（too_broad） |
| C2 三元组不完整 | **拒绝**（incomplete_triple） |
| C3 自由谓词 | 保留，降置信度 |
| C4 quote 未落地 | **拒绝**（quote_not_grounded） |
| C5 主体不在证据中（非代词） | **拒绝**（subject_missing_from_evidence） |
| C6 来源不完整 | 保留，降置信度（正常已自动补齐） |
| C7 证据类型非法 | 保留，降置信度（正常只用 direct_quote/table_data/figure_caption） |
| C8 quote >500 字符 | **拒绝**（quote_not_minimal） |
| C9 方向错误 | **拒绝**（predicate_direction） |
| C10 id 重复 | **拒绝**（duplicate_id） |
| C11 重复 | 候选级已去重；仍出现则拒绝 |

拒绝项写入 `quality_report.documents[].rejected`（原因、page、block_id、
原句片段），最多 40 条/文档。**低置信度不等于丢弃**：C3/C6/C7 等软问题
保留并写 `confidence.review_required=true`。

## 6. 置信度

`confidence.score` 从 0.45 起：

- +0.15 三元组完整
- +0.12 谓词在受控词表
- +0.12 主体落地
- +0.10 quote 落地
- +0.05 章节优先级 ≥ 0.9（摘要/结论/结果等）
- +0.05 含数值结果
- −0.08/警告，−0.20/失败

`level`：≥0.80 high，≥0.60 medium，否则 low（low 标 `review_required`）。
`signals` 记录触发项，`basis` 给出可复核的说明。

## 7. 缺口与失败处理

- 目标章节无可匹配谓词 → `quality_report.gaps` 写明原因，**不产出断言**；
- 无摘要/无结论章节 → 分别记录缺口；
- 扫描件无文本层 → 只标记低文本页，不猜文字；
- 抽取异常（单篇）→ 该篇记 gap，其他文档继续；
- 0 条断言时 `status` 降为 `partial`，`pending_fields` 列出空契约字段。

## 8. 复现

```bash
# 仅抽取（不写契约）
python3 scripts/extract.py --parse work/parses/paper.parse.json --max-claims 16

# 负例自检（不依赖 PDF）
python3 scripts/extract.py --selftest

# 完整管线
python3 scripts/run_case.py --input /input --output /app/output --work /app/work
```

`quality_report.rules` 会随结果落盘，明确写出上述阈值，便于第三方复核。
