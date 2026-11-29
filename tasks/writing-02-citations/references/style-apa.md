# APA 第 7 版样式（已实现子集）

依据：Publication Manual of the American Psychological Association, 7th ed.（公开样式指南）。

## 实现规则

- 作者：`Surname, F. M.`；1 人直排；2 人 `A & B`；≥3 人 `A, B, & C`；≤20 人全著录，>20 人前 19 人 + `…` + 末位（实际按 20 人截断 + et al. 近似）
- 年份：`(YYYY).` 紧跟作者
- 标题：句点结尾，保持原文大小写（不做 sentence case 改写，避免失真；与 APA 官方 sentence case 有偏差，已在 SKILL.md 限制中说明）
- 期刊：斜体 `*Journal*`，卷号斜体 `*V*`，期号 `(I)`，页码 `P–P`
- DOI：`https://doi.org/DOI`
- 预印本：期刊位置写 `arXiv preprint arXiv:xxxx.xxxxx` 或 preprint 库名
- 缺失字段按顺序省略并提示

## 已知偏差

- APA 要求文章标题 sentence case 与期刊标题 title case；本实现保持原文，不做大小写变换（大小写变换易引入失真）
- >20 人作者的省略规则做了近似
- 网页/报告/书籍等类型字段映射从简（title + source + DOI）

## 本地验证

样式交叉验证（同一条目三样式输出对比）见 `references/local-test-run.md`。
