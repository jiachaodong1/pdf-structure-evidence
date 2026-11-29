# 文献库格式映射（BibTeX / RIS / EndNote / PubMed / 纯文本）

## 1. 字段映射

| 内部字段 | BibTeX | RIS | EndNote (.enw) | PubMed (.nbib) | 纯文本 |
|---|---|---|---|---|---|
| `authors` | `author`（`and` 分隔） | `AU` / `A1` | `%A` | `AU` | 首个句点前的作者串 |
| `title` | `title` | `TI` / `T1` | `%T` | `TI` | 题名（GB/T 标签前） |
| `journal` | `journal` / `booktitle` / `publisher` | `T2` / `JO` / `JF` / `J2` | `%J` / `%B` / `%I` | `JT` / `TA` | 刊名（年份前） |
| `year` | `year` | `PY` / `Y1` | `%D` | `DP` 中的 4 位年份 | 题名后首个年份 |
| `volume` | `volume` | `VL` | `%V` | `VI` | `卷(期): 页` |
| `issue` | `number` | `IS` | `%N` | `IP` | `卷(期): 页` |
| `pages` | `pages`（`--` → `–`） | `SP`-`EP` | `%P` | `PG` | `卷(期): 页` |
| `doi` | `doi` | `DO` | `%R` | `LID`/`AID` 中的 `[doi]` | `doi:` / `DOI:` 后 |
| `type` | `@article` / `@inproceedings` / `@book` / `@phdthesis` / `@misc` | `TY` | `%0` | `PT` | `[J]/[C]/[M]/[D]/[R]/[EB/OL]/[Z]` |
| `raw` | 条目原始文本（花括号配平） | 记录原文 | 记录原文 | 记录原文 | 条目原文 |

CSV/TSV 按表头映射：`title`/`TI`/题名、`authors`/`AU`/作者、`journal`/`source`/刊名、`year`/`date`/年份、`volume`/卷、`issue`/number/期、`pages`/页码、`doi`、`type`/文献类型；`raw` 保留原始 CSV 行。

## 2. 类型映射

| 内部类型 | BibTeX | RIS | EndNote | PubMed | GB/T 标识 |
|---|---|---|---|---|---|
| `journal` | @article | JOUR / JFULL | Journal Article | Journal Article / Review | [J] |
| `conference` | @inproceedings / @proceedings | CONF / CPAPER | Conference Proceedings / Conference Paper | Conference Paper | [C] |
| `book` | @book / @incollection | BOOK | Book / Book Section | Book | [M] |
| `thesis` | @phdthesis / @mastersthesis | THES | Thesis | Thesis | [D] |
| `report` | @techreport / @report | RPRT | Report | — | [R] |
| `preprint` | @misc + eprint / journal 含 arXiv | UNPB | Preprint | Preprint | [EB/OL] |
| `web` | @online / @www | ELEC / WEB | Web Page | — | [EB/OL] |

## 3. DOI 处理

1. 用 `10.\d{4,9}/...` 正则提取；去掉尾部标点
2. 只有符合 `10.xxxx/suffix` 形态才进入 `doi` 字段；否则保留在 `doi_declared`
3. `doi_format_invalid` 问题类型提示格式异常；**不猜测、不补造 DOI**
4. 不联网查询 Crossref/DataCite，`verification_notes` 明确“DOI 真实性未核验”

## 4. 去重判据

| 判据 | 置信 | 触发条件 |
|---|---|---|
| `doi_equal` | 1.00 | DOI 归一化后相同 |
| `title_equal` | 0.95 | 标题归一化后相同且长度≥12 |
| `author_year_volume_pages` | 0.90 | 第一作者姓 + 年 + 卷 + 页相同 |
| `cross_language_volume_pages` | 0.85 | 年 + 卷 + 页相同，且一条中文题名、一条英文题名 |
| `author_year_title_similar` | 0.70 | 第一作者姓 + 年相同，标题词元 Jaccard≥0.8 |

- 保留字段最完整的条目；同分取输入序最前
- 被合并条目的印刷编号作为 `number_aliases` 映射到保留条目
- Jaccard 0.6–0.8 只进入 `review_candidates`，不自动合并

## 5. 编号映射

| 场景 | `source_number` | 文献表顺序 | 重编号 |
|---|---|---|---|
| PDF 有印刷编号 | 印刷编号 | 印刷编号顺序 | 仅被合并编号→保留条目 |
| 文献库无印刷编号 | 去重后列表位置 | 正文首次出现顺序 | old→new 映射 |
| APA | 不适用 | 第一作者字母序 | 无 |
| ACM 字母序数字制 | 印刷编号/列表位置 | 保持字母序 | 无 |

## 6. CSV/TSV 与 EndNote XML

EndNote XML：解析 `<record>` 下的 `author` / `title` / `secondary-title` / `year` / `volume` / `number` / `pages` / `doi` / `ref-type`；支持带命名空间的标签。

CSV/TSV：

- 用 `csv.Sniffer` 自动识别 `,` / `;` / Tab 分隔
- 表头需含 `title` 或 `doi`（否则视为非文献表并跳过）
- 作者可用 `;`、`and` 或中文逗号分隔
- 证据 quote 使用原始 CSV 行，可通过 `source_file` 回查

## 7. RefWorks / CNKI 标签式导出

- 以 `RT`/`A1`/`A2`/`T1`/`JF`/`YR`/`VO`/`IS`/`SP`/`EP`/`DO` 行表示字段
- `A1`+`A2`+`A3`+`A4` 合并为作者列表（支持 `;` 分隔）
- 记录之间以空行分隔；`raw` 保留原记录

## 8. 纯文本参考文献段

- 编号行 `[1]` / `1.` / `1)` / `1、` 开始新条目，续行并入
- 无编号时按空行分段；仍只有一条时按行拆分
- 稿件内 `References` / `参考文献` 段可自动作为文献库回退来源
