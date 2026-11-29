# Baseline 规则清单与安全边界（v3）

本文件对应 `scripts/baseline.py` 的确定性规则。每条命中都会生成一条 `changes`
记录（original / revised / type / reason / position），并参与 `checks.py` 的
守恒/强度复核与 `preservation.py` 的审计。

设计原则：

1. **只做可解释、可逐条回查的编辑**；不做整段重写。
2. **数字/单位/引用编号/图表指向**在编辑前后必须一致；规则命中但会改动这些
   token 的候选一律丢弃（`_hard_tokens` 守卫）。
3. **限定强度**不得跨 weak/moderate/strong 层级；因果/否定/条件的类别计数
   不得变化（`_strength_signature` / `_logic_signature` 守卫）。
4. **规则冲突时**：起点更早、覆盖更长、优先级更高的候选胜出；复合错误用
   复合规则处理（如 `study have indicates` → `study has indicated`），避免
   两条规则各改一半。
5. **每个文件独立**处理术语“首次出现”，同一内容的多格式材料不会互相写成缩写。
6. **分节只用于检查与提示**：章节识别结果写入 `section_map`，不按章节自动
   重写或改变结论强度。

## 英文规则

| 规则 | 原文示例 | 改文示例 | type | severity |
|------|----------|----------|------|----------|
| 标点前空格 | `Table 1 , and` | `Table 1, and` | punctuation | style |
| 标点后空格 | `Table 1,and` | `Table 1, and` | punctuation | style |
| 1,000 / 10:30 保护 | `1,000`、`10:30` | 不变 | — | — |
| 重复标点 | `results,,` | `results,` | punctuation | style |
| 重复功能词 | `the the results` | `the results` | redundancy | error |
| 常见拼写 | `teh`、`occured`、`seperate` | `the`、`occurred`、`separate` | spelling | error |
| 冗余短语 | `in order to`、`due to the fact that` | `to`、`because` | wordiness | style |
| 搭配 | `was consist with` | `was consistent with` | collocation | error |
| be consisted of | `was consisted of` | `consisted of` | grammar | error |
| et al / e.g / i.e 句点 | `et al`、`e.g,` | `et al.`、`e.g.,` | punctuation | style |
| 图表格式 | `Fig.2`、`Fig 2`、`Table.2` | `Fig. 2`、`Table 2` | format | style |
| 中文图表格式 | `图 3`、`表 2` | `图3`、`表2` | format | style |
| 情态 + 动词 | `could provides` | `could provide` | agreement | error |
| 完成时 | `have indicates` | `have indicated` | tense | error |
| 错误过去分词 | `have went` | `have gone` | tense | error |
| 复合完成时 | `study have indicates` | `study has indicated` | agreement | error |
| 复数主语 + 谓语 | `results shows` | `results show` | agreement | error |
| 单数主语 + 谓语 | `conclusion need` | `conclusion needs` | agreement | error |
| 复数主语 + be/have | `results was` | `results were` | agreement | error |
| 单数主语 + be/have | `study have` | `study has` | agreement | error |
| 代词一致 | `we provides`、`it have` | `we provide`、`it has` | agreement | error |
| There be 一致 | `There is many`、`There are a study` | `There are many`、`There is a study` | agreement | error |
| 量词短语 + 单数名词 | `one of the method` | `one of the methods` | singular_plural | error |
| less/fewer | `less samples` | `fewer samples` | grammar | error |
| p 值格式 | `p=0.03` | `p = 0.03` | typography | style |
| 指示词数一致 | `This findings` | `These findings` | agreement | error |
| 冠词 a→an | `a effect` | `an effect` | article | error |
| 冠词 an→a | `an user` | `a user` | article | error |
| 缩写冠词 | `a MRI` | `an MRI` | article | error |
| 数词 + 单数名词 | `three method` | `three methods` | singular_plural | error |
| 不可数名词复数 | `evidences` | `evidence` | singular_plural | error |
| 口语量词 | `a lot of evidence` | `substantial evidence` | tone | style |
| 名词化 | `made an analysis of` | `analyzed` | wordiness | style |
| 段首/句首大写 | `the results show`（段首） | `The results show` | capitalization | error |
| 非段首句首大写 | `... small. the next` | `... small. The next` | capitalization | error |
| 逻辑连接词逗号 | `However the results` | `However, the results` | punctuation | style |
| 独立 i | `i think` | `I think` | capitalization | error |

## v3 新增英文规则

| 规则 | 原文示例 | 改文示例 | type | rule id |
|------|----------|----------|------|---------|
| 直译腔（方面） | `In the aspect of data quality` | `Regarding data quality` | chinglish | in_aspect_of |
| 直译腔（worth） | `It is worth being pointed out that` | `It is worth noting that` | chinglish | worth_being_pointed |
| 固定表达 | `In our knowledge` | `To our knowledge` | chinglish | in_our_knowledge |
| 原因结构 | `the reason is because` | `the reason is that` | grammar | reason_is_because |
| 冗余名词化 | `provide a description of` | `describe` | wordiness | provide_description |
| 冗余名词化 | `make a contribution to` | `contribute to` | wordiness | make_contribution |
| 冗余比较 | `as compared to` / `in comparison to` | `compared with` | wordiness / preposition | as_compared_to / in_comparison_to |
| 搭配 | `different than` | `different from` | preposition | different_than |
| affect/effect | `have an affect on` / `the affect of` | `have an effect on` / `the effect of` | word_choice | affect_noun / affect_of |
| 情态重复 | `can be able to` | `can` | redundancy | can_be_able |
| most of | `most of studies` | `most studies` | grammar | most_of_plural |
| despite | `in despite of` / `despite of` | `despite` | preposition | in_despite_of / despite_of |
| more and more | `more and more important` | `increasingly important` | chinglish | more_and_more_adj |
| more and more | `more and more studies` | `an increasing number of studies` | chinglish | more_and_more_noun |
| 可数/不可数 | `amount of studies` | `number of studies` | word_choice | amount_count |
| 可数/不可数 | `much studies` | `many studies` | grammar | much_count |
| 可数/不可数 | `many evidence` | `much evidence` | grammar | many_uncount |
| 不规则复数 | `a/this criteria`、`a/this phenomena` | `a/this criterion`、`a/this phenomenon` | singular_plural | irregular_plural |
| be + 动词 | `is depend on` / `is rely on` | `depends on` / `relies on` | grammar | be_verb_on |
| 口语缩写 | `don't`、`it's`、`can't` | `do not`、`it is`、`cannot` | tone | contraction |
| 单数主语 + 谓语（扩充） | `evidence support`、`study evaluate` | `evidence supports`、`study evaluates` | agreement | singular_subject |

缩写展开（contraction）会跳过双引号/中文引号内的直接引语，避免改到引文。

## 中文规则

| 规则 | 原文示例 | 改文示例 | type | severity |
|------|----------|----------|------|----------|
| 重复标点 | `结果，，` | `结果，` | punctuation | style |
| 标点前后空格 | `结果 ，` | `结果，` | punctuation | style |
| 大约…左右 | `大约在45%左右` | `约为45%` | redundancy | style |
| 一定的关系 | `存在一定的关系` | `存在一定关联` | redundancy | style |
| “的”字冗余 | `一系列的实验` | `一系列实验` | redundancy | style |
| 口语指示词 | `这个现象` | `该现象` | register | style |
| 和 → 与 | `可能和免疫逃逸` | `可能与免疫逃逸` | register | style |
| 我们的研究 | `我们的研究结果` | `本研究结果` | register | style |

中文规则注意保留数字与限定强度：`大约在45%左右 → 约为45%` 不改变 45%，
也不把“可能”升级为“证明”。

## 术语规则

1. **case.json 术语约束**：读取 `terminology` / `term_table` / `glossary` 等键；
   每个术语在每个文件内首次出现写 `standard_form`（全称（缩写）），后续出现
   统一为短形式 `term`。
2. **自动检测**：从正文的“全称 (缩写)”模式补充术语表（如
   `Reinforcement Learning with Human Feedback (RLHF)`）；只检测显式定义，
   不猜测。
3. **写法级统一**：`scRNA seq`、`scRNAseq`、`scRNA-Seq` 等写法统一到规范形式；
   `scRNA-seq` 与 `scRNA seq` 不会被归一化误判为相同。
4. **无术语约束**：术语表只收录原文显式定义；在 uncertainty 说明未做术语改写。

## 明确不自动处理的内容

- 语义级句式重构、主动/被动转换、信息重心调整
- 结论强度（may/suggest/indicate → show/demonstrate/prove）与因果/相关改写
- 学科用词选择（如 diagnosis accuracy → diagnostic accuracy 需要判断时）
- 长句拆分、短句合并、段落重组
- 表格、公式、参考文献块的文本
- 扫描件/图片中的文字（无 OCR 不猜）

这些内容以 `confirm_items` 候选形式输出，或由执行 Agent 在 baseline 上精修
（仍需逐条记录并通过守恒检查）。

## 规则守卫与已知误报防护

- `Fig.2 → Fig. 2`、`Table.1 → Table 1` 允许（图表指向 token 归一化后一致）
- `23.5% → 25.3%`、`Fig. 2 → Fig. 3` 被拒绝
- `The number of samples was` 不改 `samples was → samples were`（head noun 是 number）
- `We performed an analysis of variance` 不改（ANOVA 固定搭配）
- `a unilateral approach`、`a university`、`an hour` 不误改
- `The data shows` 不改（data 作集合名词的用法存在争议）
- `Our research team` 不改（不是“我们的研究结果”）
- 段首 `e.g.`、`i.e.`、`scRNA-seq` 等不误大写
- `The results may improve outcomes.`、`The treatment could reduce mortality.`
  、`The data suggest a trend.` 不改（限定强度守卫）
- `The method may possibly work.` 不改（双重限定词只提示）
- 引号内 `"we don't know"` 不展开缩写（直接引语）
- `the reason is because` → `the reason is that` 允许（因果类别计数不变，
  同义结构规范化）
