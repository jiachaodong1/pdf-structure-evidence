# IEEE Reference Guide（已实现子集）

## 文献表

```
F. M. Surname, "Title," *Journal*, vol. V, no. I, pp. P–P, Year, doi: 10.xxxx/xxxx.
```

- 作者：名缩写在前、姓在后（`F. M. Surname`）；2 人 `A and B`；3 人及以上 `A, B, and C`；>6 人 `et al.`
- 题名加双引号；期刊名斜体；`vol.` / `no.` / `pp.`
- 预印本：`arXiv preprint arXiv:xxxx.xxxxx`
- 书：`F. M. Surname, *Title*. Publisher, Year.`
- DOI：`doi: ...`

## 正文引用

- 方括号数字 `[n]`（行内或上标）；多篇 `[1], [3]–[5]`
- 编号按首次出现顺序；文献表按编号排列

## 编号与排序

- 无印刷编号：按正文首次出现顺序重排并生成 old→new 提案
- 有印刷编号：保留原编号；去重别名映射到保留条目
- ACM 字母序数字制列表：保持字母序（不强制按首次出现重排）

## 已知边界

- 作者全名（`Given Family`）会尝试拆成 `Family, G.`；机构作者保留全名
- 会议论文的 `booktitle` 统一作为期刊名输出，未实现 `in *Proc.*` 的完整 IEEE 会议格式
- 不联网核验 DOI
- 不实现 IEEE 的专利/标准/技术报告细分类

## 参考

- IEEE Reference Guide（期刊、会议、书、预印本、网页的常见格式）
