# 中式英语/直译腔规则（v3）

目标不是“把中文思维全部改成英文”，而是消除**可确定的直译腔、冗余名词化、
搭配错误**，同时不改变作者主张。规则分三档：

- **A 自动改**：语义不变、搭配固定、可逐条解释；
- **B 只提示**：是否改写取决于上下文/学科惯例，进 `confirm_items`；
- **C 绝不改**：涉及事实、术语选择、论证结构，交给作者。

## 1. A 档：自动改（有 changes 记录）

| 原文 | 改文 | type | 理由 |
|------|------|------|------|
| `In the aspect of X` | `Regarding X` | chinglish | 直译“在……方面”，学术英语更常用 Regarding/In terms of |
| `It is worth being pointed out that` | `It is worth noting that` | chinglish | 直译被动结构，固定表达为 worth noting |
| `In our knowledge` | `To our knowledge` | chinglish | 固定表达 |
| `more and more + 形容词` | `increasingly + 形容词` | chinglish | 避免直译堆叠 |
| `more and more + 可数复数` | `an increasing number of + 名词` | chinglish | 数量表达规范化 |
| `the reason is because` | `the reason is that` | grammar | because 与 the reason is 结构重复 |
| `can be able to` | `can` | redundancy | 情态重复 |
| `as compared to` | `compared with` | wordiness | 冗余 |
| `in comparison to` | `compared with` | preposition | 固定搭配 |
| `different than` | `different from` | preposition | 学术书面语搭配 |
| `have/has an affect on` | `have/has an effect on` | word_choice | affect 是动词，effect 是名词 |
| `the affect of` | `the effect of` | word_choice | 同上 |
| `most of studies` | `most studies` | grammar | 缺定冠词时不用 of |
| `in despite of` / `despite of` | `despite` | preposition | 冗余 |
| `amount of + 可数复数` | `number of + 可数复数` | word_choice | 可数/不可数区分 |
| `much + 可数复数` | `many + 可数复数` | grammar | 同上 |
| `many + 不可数` | `much + 不可数` | grammar | 同上 |
| `a/this criteria` | `a/this criterion` | singular_plural | criteria 是复数 |
| `a/this phenomena` | `a/this phenomenon` | singular_plural | phenomena 是复数 |
| `these phenomenon` | `these phenomena` | singular_plural | 数一致 |
| `is/are depend on` | `depends/depend on` | grammar | depend 是动词 |
| `is/are rely on` | `relies/rely on` | grammar | rely 是动词 |
| `don't / it's / can't ...` | `do not / it is / cannot ...` | tone | 学术正式语体不用缩写（引号内不改） |

## 2. B 档：只提示（confirm_items）

| 模式 | 为什么只提示 |
|------|--------------|
| `pay attention to` | 可能真是“注意（注意力）”，也可能是“关注/重视”；需上下文 |
| `with the development of` | 可改成 `as X develops`，但可能改变时间/因果含义 |
| `in the field of` | 有时是必要限定（“在……领域内”），有时纯冗余 |
| `This is because` | 语法可接受；ARS 建议 `The reason is that`，但不是硬错误 |
| `It is important to note that` | 可删可留；删掉可能改变强调 |
| `may possibly` / `could potentially` | 双重限定词冗余，但删一个是否改变语气需判断 |
| `plays an important role in` | 可能是实质主张，改写会弱化 |
| `more and more`（其他搭配） | 上下文决定用 increasingly / a growing number of / 其他 |
| `in recent years` | 模糊时间；补具体年份是内容修改，不是润色 |
| `tumour/tumor`、`analyse/analyze` 等混用 | 需要按目标期刊选边；v3 只提示 `spelling_variant_drift` |
| 缩写首次使用早于全称定义 | 只提示 `abbreviation_order`；补全称需确认写法 |

## 3. C 档：不改

- 论证结构、段落顺序、信息重心重排；
- 术语选择（diagnosis accuracy → diagnostic accuracy 需要学科判断）；
- 统计口径（significant 是统计显著还是重要性）；
- 因果/相关关系的重新表述；
- 补充材料外的事实、数据、引用、机制解释；
- 把中文长句整句拆分成多个英文短句（需要重新组织信息，属于改写）。

## 4. 中文规则（A 档）

| 原文 | 改文 | 理由 |
|------|------|------|
| `大约在45%左右` | `约为45%` | “大约”与“左右”语义重复；数字不变 |
| `存在一定的关系` | `存在一定关联` | “一定的关系”冗余 |
| `一系列的实验` / `大量的研究` | `一系列实验` / `大量研究` | “的”字冗余 |
| `这个现象/结果/结论` | `该现象/结果/结论` | 口语指示词→书面语 |
| `可能和X` | `可能与X` | 学术书面语用“与” |
| `我们的研究结果` | `本研究结果` | 学术书面语；不误改“我们的研究团队” |
| `进行了……分析/研究` | 只提示 | 名词化，改成动词需重组句子（B 档） |

中文润色同样受限定强度守恒约束：`可能` 不得改成 `证明`，`表明` 不得改成
`证实`；`45%` 不得改成 `45.0%` 或 `百分之四十五`。

## 5. 判定边界

- A 档规则必须满足：改后不改变否定/条件/量词/因果/强度，不触碰数字/引用/
  图表；否则不自动改。
- 固定搭配存在学科差异（`comprised of` 在部分期刊可接受），v3 不收；
- 英式/美式拼写（analyse/analyze、colour/color）不在本项目自动统一，除非
  case.json 指定；
- 同一段重复运行结果一致：规则顺序固定，不做随机选择。
