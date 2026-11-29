# IEEE 样式（已实现子集）

依据：IEEE Reference Guide（IEEE Editorial Style Manual，公开指南）。

## 实现规则

- 作者：`F. M. Surname`（名缩写在前、姓在后）；1 人直排；2 人 `A and B`；3–6 人 `A, B, and C`；>6 人前 6 人 + `et al.`
- 标题：双引号内，保持原文大小写（不做大小写改写，避免失真）
- 期刊：斜体（Markdown `*...*`）
- 卷期页：`vol. V, no. I, pp. P–P`
- 年份：`YYYY`
- DOI：`doi: 10.xxxx/xxxx`（原文大小写保留）
- 预印本：`F. M. Surname, "Title," arXiv preprint arXiv:xxxx.xxxxx, Year.`（arXiv/bioRxiv/medRxiv 与 preprint 类型）
- 缺失字段按顺序省略，并在 `citation_issues` 给 `incomplete_entry`/`format_inconsistent` 提示（不回填猜测值）

## 已知偏差

- IEEE 官方对 `et al.` 后是否加句点、作者超过 6 人写法有版本差异；本实现采用 "前 6 人 + et al."
- 会议条目标题后接 `in *Proceedings of ...*` 的写法简化为 `"Title," *Proceedings of ...*`
- 不处理 ISBN/ISSN、页码前的 `pp.` 缺失回填（IEEE 要求 `pp.`，缺页时不补）

## 本地验证

公开 arXiv 论文 38 条文献按 IEEE 格式化输出见 `references/local-test-run.md`。
