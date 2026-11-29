# 修改类型词汇表与判定规则

修改记录（changes）的 `type` 字段使用下表词汇。severity 分三档：`error`（硬错误：语法/拼写/数据不一致）、`style`（表达与规范：冗余/语气/术语/格式）、`suggestion`（可改可不改的建议）。

> v3：baseline 自动生成的记录同样使用本词汇表，并附 `rule` 字段标明规则 id；
> Agent 精修新增的记录可省略 `rule`。`checks.py record` 会拒绝词汇表外的 type；跨层改变限定强度的记录不会被接受（见 `hedging-strength.md`）。

## 词汇表（checks.py 的 record 检查用同一张表）

| type | 含义 | 示例（原文 → 改文） |
|------|------|---------------------|
| grammar | 无法细分或跨类的语法错误 | — |
| agreement | 主谓一致、数一致 | The results shows → The results show |
| tense | 时态 | We find that the method need... → needed |
| voice | 语态（主动/被动） | It can be seen that → We observed |
| article | 冠词增删改 | the single cell data → single-cell data |
| preposition | 介词 | consist of → consist in（依搭配） |
| singular_plural | 单复数 | three method → three methods |
| punctuation | 标点 | 逗号粘连、分号误用、全半角统一 |
| hyphenation | 连字符 | single cell RNA seq → single-cell RNA-seq |
| capitalization | 大小写 | Figure 2 标题大小写、缩略词 |
| spelling | 拼写 | teh → the |
| collocation | 搭配 | do a comparison → make/draw a comparison |
| word_choice | 用词不当（语义不变） | important factor → key factor |
| redundancy | 冗余/重复语义 | advance planning → planning；大约 45% 左右 → 约 45% |
| wordiness | 名词化/空洞表述 | perform an analysis of → analyze |
| tone | 学术语气/语域 | a lot of → substantial；我们发现这个现象很有意思 → 值得关注 |
| register | 文体语域（口语/宣传/绝对化） | prove（证据不足时）→ suggest |
| terminology | 术语统一/全称缩写 | scRNA seq → scRNA-seq（首次出现加全称） |
| abbreviation | 缩写形式 | 首次出现写全称（缩写），之后只用缩写 |
| sentence_split | 长句切分 | 一句拆两句（不改变语义） |
| sentence_merge | 短句合并 | 两句并一句（不改变语义） |
| word_order | 语序/信息重心 | 中式英语主语后置 → 前置 |
| chinglish | 中式英语/直译腔 | We make an analysis on → We analyze |
| noun_phrase | 名词短语修饰顺序 | gene expression profiles analysis → analysis of gene expression profiles |
| logic_link | 逻辑连接词 | On the other hand 滥用 → However |
| parallelism | 平行结构 | 列表项词性/结构一致 |
| dangling_modifier | 悬垂修饰 | After centrifugation, the cells were... |
| format | 格式（标题层级、列表、空行） | — |
| typography | 排版（空格、单位与数字间距） | 23.5 % → 23.5% |
| other | 其他（reason 中说明） | — |

## 判定规则

1. **一条记录只描述一处修改**；同一句多处修改拆成多条（id 递增），position 相同。
2. `original` 从 doc.json 对应位置逐字复制（含原文错误）；`revised` 是修改后的片段，尽量短，只覆盖实际改动。
3. 类型按"主要问题"归类；一个修改涉及多个问题（如同时改时态和冠词）时，拆条或选主要类型并在 reason 中说明。
4. **不记录"没改"的句子**；changes 只列实际修改。
5. 整段重排/重写需要 sentence_merge/sentence_split/word_order 逐条支撑；如果无法逐条记录，说明这不是最小编辑，应回退。
6. severity 的划分：硬错误→error；表达规范（术语/缩写/语气/冗余）→style；可选优化→suggestion。
7. 修改类型词汇表对脚本是开放集合：自定义类型会被 validate 列为 warning（提醒人工复核），不会直接判错。

## 判断"该不该改"的第三方视角

每条记录让第三方只看 original/revised/type/reason 就能判断：

- original 是否真的存在且确实有该问题（type 是否贴切）；
- revised 是否只解决了该问题、没有夹带其他改动；
- reason 是否具体（"提升表达"这种空话不合格，要写"主语复数主谓一致"这种可核对的理由）。
