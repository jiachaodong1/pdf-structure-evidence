# 语义守恒与最小编辑细则（model-first）

本文件把“润色不是内容编辑”拆成可执行的判断规则。数字/单位/引用/图表/
限定强度的 token 级规则见 `protected-tokens.md` 与 `hedging-strength.md`；
这里补充语义层面的守恒与最小编辑。

## 1. 最小编辑

- 以段落/句子为单元，只改需要改的地方；能改一个词就不改整句。
- 不改变句子承载的信息：谁做了什么、对谁、在什么条件下、结论多强。
- 不合并/拆分段落；`structure` 检查要求段落数与原文一致。
- 长句切分、短句合并、语序调整必须有 `sentence_split` /
  `sentence_merge` / `word_order` 记录，并保持语义。
- 整段重写不是润色；如果相似度 <0.7，`diffstat` 会提示，需回退或说明。

## 2. 因果与相关

学术写作里最常见的“改坏”之一是把相关写成因果：

| 原文 | 禁止改成 | 原因 |
|---|---|---|
| X was associated with Y | X caused Y | 相关→因果 |
| X correlated with Y | X leads to Y | 相关→因果 |
| X may contribute to Y | X drives Y | 可能性→因果 |
| X and Y co-occur | X results in Y | 共现→因果 |

允许：同一语义层内的因果词替换（`due to the fact that` → `because`），
但需记录；不得新增/删除因果连接。

## 3. 否定范围

- `not all` ≠ `none`；`no evidence of X` ≠ `evidence of absence`。
- 否定词（not/no/never/without/failed to/不/未/无）不得删除或移动导致
  范围改变。
- 双重否定不得改成肯定，除非原文就是强调且语义等价（需记录）。
- 缩写展开（`don't` → `do not`）允许，否定语义不变。

## 4. 条件句

- `if/unless/when/provided that/若/如果` 不得删除。
- 不把条件句改成事实句（`If X holds, Y` → `Y`）。
- 不改变条件的从属关系（`A because B if C` 的主从结构）。
- 语法/标点修正允许；条件语义不变。

## 5. 量词与范围

- `all/most/some/few/several/所有/大多数/部分` 不得升级或降级。
- `both/either/one of` 的所指数量不得改变。
- `at least/up to/nearly/approximately` 与精确值之间不得互转。

## 6. 术语与缩写

- 首次出现写“全称 (缩写)”；之后统一用缩写或术语表指定形式。
- 同一术语的连字符/空格/大小写写法统一。
- 中英文译名不强制互改；中文材料里的英文缩写（如 PD-1）保留。
- 术语表覆盖不到的近义词（method/approach、result/finding）由模型判断，
  但不得改变技术含义；不确定时写入 `confirm_items`。

## 7. 分节语域

见 `section-register.md`。补充：

- Results 只报告观测与比较；解释性因果留给 Discussion。
- Discussion 的 `may/suggest` 是作者的主张强度，不是“写得不够肯定”；
  不得为了“更有力”升级。
- Abstract 不新增正文没有的数值/结论；不把限定词删掉以节省字数。
- Methods 不写评价性语言（“显著优于”“效果很好”）。
- Conclusion 不扩大范围；`should` 不改成 `will`。

## 8. 中文学术语域

- 去口语化：`这个` → `该/这一`；`我们的研究` → `本研究`；
  `做了…的分析` → `分析了`；`大约在…左右` → `约为`。
- 去冗余：`进行了深入的分析和研究` → `进行了深入分析`；
  `通过一系列的实验验证` → `通过一系列实验验证`。
- 保留限定：`可能/提示/表明/证明` 不升不降；`一定程度上` 不删。
- 保留数字、单位、图表指向：`45%`、`图3`、`表2`。
- 不把中文摘要改成英文；需要译文时用 `translated_text` 字段真实翻译。

## 9. 不确定时怎么办

- 需要学科判断的用词/句式：不改，写 `confirm_items`，说明候选与依据。
- 材料冲突：写 `uncertainty`，不擅自选一个。
- 术语表内部冲突：遵循 case.json 约束；冲突写 `uncertainty` 与
  `confirm_items`。
- 目标文体不明：默认期刊论文、中性学术语气，并在 `uncertainty` 标注。
- 不要为了“看起来完整”编造材料外内容。
