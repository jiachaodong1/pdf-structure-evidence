# 引用样式支持与规则

本 Skill 复用 `scripts/styles.py` 的格式化器，支持三种样式。样式选择优先级：

1. `case.json` 的 `citation_style` / `style`
2. `task.md` 的样式关键词（GB/T 7714 > APA > IEEE）
3. 正文引用形态推断（数字制 → IEEE；著者-出版年 → APA）
4. 默认 IEEE

## IEEE

- 正文：方括号数字 `[1]`、`[1], [2]`；按首次出现编号
- 文末：`[n] A. Author, B. Author, and C. Author, "Title," *Venue*, vol. V, no. I, pp. P–P, Year, doi: DOI.`
- 作者：名缩写在前、姓在后；>6 人用 et al.
- 本 Skill 行为：`compose.py` 按正文首次出现重排 `[n]`，`references.md` 只列实际引用

## APA 7

- 正文：`(Author, Year)`；多引用 `(A, 2020; B, 2021)`；叙述式 `Author (Year)`
- 文末：`Surname, F. M., & Surname, F. M. (Year). Title. *Journal*, *V*(I), P–P. https://doi.org/DOI`
- 作者：≤20 人全著录，& 连接；>20 人前 19 + … + 末位
- 本 Skill 行为：字母序排列；正文 `[@key]` 转为作者-年份
- 已知限制：BibTeX 中“名 姓”全名（如 `Bin Wang`）的姓名切分是启发式；作者字段不完整时保留原文，不臆造

## GB/T 7714-2015（顺序编码制）

- 正文：方括号数字 `[1]` 或上标；按引用先后编号
- 文末：`[n] 作者. 题名[类型]. 刊名, 年, 卷(期): 页. DOI:...`
- 作者：英文姓全大写、名缩写；≤3 人全著录，>3 人前 3 + `, et al`
- 类型标识：`[J]` 期刊、`[C]` 会议、`[M]` 专著、`[D]` 学位论文、`[EB/OL]` 电子资源、`[Z]` 其他
- 本 Skill 行为：按首次出现编号；类型缺失时按 `journal` 默认 `[J]`，并在 `uncertainty` 提示核对

## 共同限制

- 不做标题大小写改写（避免失真）
- 不做姓名大小写“修正”
- 缺失字段按样式省略，不补造
- DOI 只做字符串提取与格式检查，不联网核验真实性
- 其他样式（Chicago、Nature、Vancouver 等）按原文保留，不强行转换
- 预印本/会议/期刊类型判断是启发式；`references.md` 生成后仍需作者核对

## 与引用对账的关系

- `citations[].formatted` 是格式化结果；`key/authors/year/title/venue/doi` 保留结构化字段，便于复核
- `references.md` 只列正文实际引用；未引用条目在 `writing_report.md` 中列出
- `validate` 检查引用 key 是否在文献库、元数据是否缺作者/年份/标题；不检查样式细节
