# APA 7th（已实现子集）

## 文献表

```
Surname, F. M., Surname, F. M., & Surname, F. M. (Year). Title. *Journal*, *Volume*(Issue), Pages. https://doi.org/DOI
```

- 作者：`Surname, F. M.`；≤20 人全著录，>20 人前 19 人 + … + 末位（当前实现按 20 人上限截断并加 `et al.`）
- 2 人用 `, &`；3 人及以上 `A, B, & C`
- 年份括号后句点；题名保持原大小写（不改写）
- 期刊名与卷号斜体；页码用 en dash
- DOI 输出为 `https://doi.org/...`
- 会议：`Title. In *Proceedings* (pp. P–P). DOI`
- 书：`*Title*. Publisher. DOI`
- 同年同作者：按文献表顺序加 `2020a` / `2020b`；同姓同年不同作者：正文用名首字母（如 `Z. Li et al., 2025`）

## 正文引用

- `(Author, Year)`；2 人 `(A & B, Year)`；≥3 人 `(A et al., Year)`
- 多个来源 `(A, 2020; B & C, 2021)`
- 叙述式 `Smith et al. (2020)`

## 已实现的正文转换

数字制 → APA：按 `citation_map` 把可完全解析的 `[n]`/上标替换为著者-出版年标记；未解析标记保留原文并计数。

## 已知边界

- 作者姓名解析是启发式：`Surname, F. M.`、`F. M. Surname`、`Given Family` 三种形态；机构作者保留全名
- 题名/期刊切分依赖期刊提示词与卷期页锚点；非标准版式可能切错，`confidence` 可辅助判断
- 不联网核验 DOI，不保证 DOI 真实存在
- 不强制改写题名/作者大小写（避免引入事实错误）

## 参考

- APA Publication Manual, 7th ed.（作者、日期、题名、来源四要素与 DOI 形式）
- 本 Skill 只实现题目要求的常见文献类型：期刊、会议、书、预印本、学位论文、网页
