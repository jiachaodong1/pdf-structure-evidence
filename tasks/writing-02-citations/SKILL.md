---
name: citation-reference-manager
description: 参考文献与引用管理 Skill。从 PDF/纯文本稿件/BibTeX/RIS 提取正文引用与参考文献条目，解析作者/年份/标题/期刊/卷期页/DOI，按 APA 7、GB/T 7714-2015、IEEE 格式化，按可解释判据去重，检测正文引用与文献表的缺失、重复、编号缺口、首次出现乱序、样式混用与格式不统一，输出带 page+block_id+quote 证据的 bibliography/issues/evidence 与可编辑稿件。Use when the task involves citation insertion and placement, reference numbering and cross-references, deduplication and merging of bibliography entries, format conversion (BibTeX/RIS/PDF reference lists to APA/GB-T 7714/IEEE), or citation-list consistency verification for scientific manuscripts.
---

# 参考文献与引用管理（契约驱动、证据可回查）

## 什么时候用

任务涉及以下任意一项时使用本 Skill：

- 从稿件（PDF / .txt / .md / .docx）提取**正文引用**（`[n]` 顺序编码、`(Author, Year)` 著者-出版年、叙述式 `Smith (2020)`、上标数字）与**文献表条目**
- 文献库解析：BibTeX（.bib）、RIS（.ris）、PDF 参考文献区、纯文本 References 段
- 条目字段解析与补齐：作者、年份、标题、期刊、卷期页、DOI、文献类型
- 格式转换：目标样式为 APA 7 / GB/T 7714-2015 / IEEE 之一
- 文献去重：同一文献的中英文题名、预印本与正式版、不同数据库导出的重复条目归并（可解释判据）
- 一致性检查：正文引用与文献表的缺失、重复、未引用、编号缺口、首次出现乱序、样式混用、格式不统一
- 需要"回答并给出原文依据"的引用管理任务（每条结论给 page + block_id + quote）

不适用：无任何文本层且无 OCR 环境的扫描件（会如实标记不猜字）、需要联网核验 DOI 真实性的任务（本 Skill 不联网，只做 DOI 字符串提取与格式检查）。

## 必须执行（否则结果会停在 partial）

1. 先运行 `run_case.py`，不要跳过确定性分析（PDF 解析 + 引用分析都在其中）。
2. 读 `/app/work/case_brief.md`。若 `/app/work/pending_fields.json` 中 `pending_fields` 非空，**必须逐字段回答，不能留 null**；补答模板已生成在 `/app/work/answers.template.json`。
3. 用 `query.py --citations` 查看引用分析报告；`evidence.quote` 必须从对应 block 的原文复制（`validate` 会校验）。
4. `apply` 后必须运行 `validate`；`status=success` 才算完成。
5. 确实无法回答时，保持 `status=partial` 或 `undetermined`，并在 `uncertainty` 写明原因；不要编造条目或引用。

## 运行环境

- Python 3.8+；必需：PyMuPDF（`import pymupdf`，旧版 `import fitz`），仅 PDF 输入时需要
- 纯标准库实现 BibTeX/RIS/.docx/文本解析与样式格式化，无第三方依赖
- 不联网、不安装依赖；缺少 PyMuPDF 时脚本明确报错，不伪造结果

评测环境中 Skill 安装在 `/skills/weekly-skill`。用以下方式兼容本地与评测环境：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单（PDF/.bib/.ris/.txt/.md/.docx）、`output_contract`（输出字段）、可选 `citation_style`
- `/input/task.md`：题面与任务要求（含目标样式线索时优先于自动推断）

**输出（/app/output）**

- `result.json`：最终结果，必须包含
  - `case_id`
  - `output_contract` 要求的全部字段（字段名以 case.json 为准）
  - `formatted_references` / `citation_issues` / `citation_map` / `in_text_citations` / `dedup_report` / `style_used` / `manuscript` 等引用字段（按契约别名自动映射，见 `references/output-schema.md`）
  - `evidence`：`[{field, page, block_id 或 artifact_id, quote}]`
  - `status`：`success` / `partial` / `undetermined` / `refused` / `failed`
  - `uncertainty`、`sources`（含 SHA-256）、`change_log`
- `manuscript.md`：**可编辑稿件**——原文 + 每条引用后插入 HTML 注释 `<!--引用 [n] → 文献[n] 作者 (年) | ok/missing-->`，可直接据此逐条核对
- `manuscript_renumbered.md`：仅当数字制引用需要按首次出现顺序重排时生成（字母序文献表不生成）
- `bibliography.md` / `bibliography.json`：按目标样式格式化的文献表（含 DOI 注释与合并记录）
- `citation_report.md`：问题清单 + 重编号提案的人类可读报告

**中间产物（可复查）**

- `/app/work/parses/<name>.parse.json`：PDF 完整结构（块、参考文献，含印刷编号）
- `/app/work/citations/<name>.citations.json`：完整引用分析报告
- `/app/work/case_brief.md`：本次运行简报与待补答字段

## 工作流程

### 第 1 步：确定性解析（先跑，不要跳过）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：

1. 找到 `case.json` 与 `task.md`，读取 `output_contract`，检测目标样式（task.md/case.json 关键词 → GB/T > APA > IEEE 优先级；无关键词时按正文引用形态推断：数字制 → ieee，著者-出版年 → apa）
2. 发现 PDF 与稿件/文献库材料（.bib/.ris/.txt/.md/.docx）
3. 解析 PDF（文本层、阅读顺序、参考文献行级拆分、印刷编号保留），运行引用分析：
   - 提取正文引用（数字制/著者-出版年/叙述式/上标，排除图/表/式编号与 `[0,100]` 取值区间）
   - 解析条目字段（作者/年份/标题/期刊/卷期页/DOI；支持 ACM 卷(年),页 版式与中文条目）
   - 去重（DOI 相同 → 标题相同 → 第一作者姓+年+标题 Jaccard≥0.8，三级判据，0.6–0.8 仅提示人工复核）
   - 一致性检查（缺失/未引用/编号缺口/首次出现乱序/样式混用/格式不统一/段落末尾集中引用）
4. 生成 `result.json` 草稿、可编辑稿件、文献表与报告
5. 写出 `case_brief.md`、`answers.template.json` 与 `parse_index.json`

### 第 2 步：补答契约字段（只有 `/app/work/pending_fields.json` 非空时）

读 `/app/work/case_brief.md` 与 `/app/work/answers.template.json`，按需检索：

```bash
P=/app/work/parses/<name>.parse.json
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --citations
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --references --limit 10
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --grep "关键术语" --limit 8
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --block p3-b5
```

把答案写入 `/app/work/answers.json`（从模板复制后填写），键名与 `output_contract` 完全一致，结论附证据：

```json
{
  "verification_notes": "……",
  "evidence": [
    {"field": "verification_notes", "page": 10, "block_id": "p10-b3",
     "quote": "Hadi Amini, Md Jueal Mia, Yasaman Saadati"}
  ]
}
```

合并并自检：

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json --work /app/work

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

`validate` 返回 `ok: true` 才算完成。

### 第 3 步：保存与降级

- 时间或请求预算不足时，先保留已写盘的部分结果（`run_case.py` 已提前写入草稿）
- 无法判断：字段留 `null`，`status=partial`/`undetermined`，`uncertainty` 写明原因
- 拒绝作答：`status=refused`；不要为"看起来完整"编造文献条目或元数据

## 引用分析做什么（与题目四个问题的对应）

| 题目关注 | 本 Skill 的能力 | 输出位置 |
|---------|----------------|---------|
| 挂得对 | 每条引用定位到句子（quote）+ page + block_id；标记段落末尾/图表注附近的集中引用，提示逐句核对 | `in_text_citations[].sentence`、`citation_at_paragraph_end` issue |
| 编得顺 | 编号缺口（印刷编号不连续）、首次出现乱序、样式混用检测；按首次出现顺序给出重编号提案并可直接生成 `manuscript_renumbered.md`；字母序文献表（ACM/APA 常见）自动识别并禁用重编号 | `citation_issues`、`renumbering_proposal` |
| 收得净 | DOI 相同 → 标题相同 → 第一作者姓+年+标题相似度三级合并判据，每条合并给依据与置信度；0.6≤Jaccard<0.8 只提示不合并（避免误合并同名作者不同文献） | `dedup_report`、`duplicate_reference` issue |
| 对得上 | 正文引用 ↔ 文献表双向映射（数字制/著者-出版年），缺失、未引用、同名同年 a/b 后缀歧义逐条报告；DOI 存在性格式检查（不联网验证真实性） | `citation_map`、`missing_reference`/`uncited_reference` issue |

## 样式支持

- **IEEE**：`[n] F. M. Surname, …, "Title," *Journal*, vol. V, no. I, pp. P–P, Year, doi: DOI.`（>6 人 et al.；预印本 `arXiv preprint arXiv:xxxx.xxxxx`）
- **APA 7**：`Surname, F. M., …, & Surname, F. M. (Year). Title. *Journal*, *V*(I), P–P. https://doi.org/DOI`（≤20 人全著录，& 连接）
- **GB/T 7714-2015 顺序编码制**：`SMITH J, DOE J. Title[J]. *Journal*, 2020, 12(3): 100–110. DOI:10.xxxx.`（英文作者姓全大写、名缩写；≤3 人全著录，>3 人前 3 人加 ", et al"；类型标识 [J]/[C]/[M]/[D]/[EB/OL]/[Z]）

样式选择优先级：`case.json` 的 `citation_style` 或 `task.md` 关键词（GB/T > APA > IEEE，注意"顺序编码"是 GB/T 与 IEEE 的共享词）→ 正文引用形态推断。规则细节与已实现子集见 `references/style-*.md`；不做标题大小写改写与姓名大小写"修正"，缺失字段按样式省略并在 issue 中提示。

## 输出契约的处理

- 契约键可以是 `output_contract` / `outputContract` / `output_schema` 等，脚本递归查找
- 契约字段名不做改名；`contract.py` 把常见别名映射到解析器标准字段（如 `formatted_references`、`citation_issues`、`citation_map`、`in_text_citations`、`dedup_report`、`style_used`、`manuscript`、`references`、`title` 等）
- 结构字段自动填；题目问题字段（如 `verification_notes`、`deduplication_decision`）留空并记录到 `/app/work/pending_fields.json`（不写入 `result.json`），生成补答模板
- `citation_issues` / `in_text_citations` / `citation_map` / `dedup_report` 为空是合法结果（没有问题/没有引用），不会误判为待补答

## 证据与诚实性规则

1. 每条关键结论给 `page` + `block_id` + `quote`；`validate` 会检查 quote 是否真的出现在对应 block 原文中（参考文献条目允许跨块，回退到全文搜索）
2. 条目字段解析是启发式：`confidence` 字段标明作者/标题/期刊的可信度；不确定处写进 `uncertainty`，不臆测
3. 上标数字引用置信度 0.5（PDF 排版位推断），必然给出 `superscript_uncertain` 提示
4. 扫描页/低文本页保留标记，不猜文字
5. 示例输出必须标注"示例"，不得冒充正式案例结果
6. `sources` 保留输入文件 SHA-256；不联网核验 DOI，只报告"DOI 存在但未验证真实性"

## 限制（必须如实告知）

- 标题/期刊切分是启发式：期刊提示词表 + 卷期页锚点优先；标题含期刊词或非标准版式可能切错，`confidence` 可辅助判断
- 作者解析支持 `Surname, F. M.`、全大写 GB/T、`F. M. Surname` 与"名 姓"（bibtex 常见）四种形态；机构作者（"IDP Authors"）保留原文
- 著者-出版年条目拆分要求"年份括号后接标题"；纯作者-年份文献表（无括号年份）可能拆分不完整
- 编号制文献表要求印刷编号可见（`[n]` 或 `n.` 行首）；无编号的连续文献表只能整体切分
- 不联网：DOI 真实性、标题/作者与数据库的核对不在本 Skill 范围内（"来源核验"只做格式与内部一致性）
- 超长 PDF（>200 页）用 `--max-pages` 限制；纯稿件输入（无 PDF）按段落生成稳定块 ID `p1-b{n}`（n 为段落序号），引用与证据均回查到段落
- 样式格式化只覆盖题面要求的三种样式与常见文献类型（期刊/会议/预印本/书/学位论文/网页）

## 最小示例（示例，不是正式案例结果）

输入 `/input/case.json`（示例）：

```json
{
  "case_id": "example-001",
  "input_files": ["manuscript.txt", "refs.bib"],
  "citation_style": "GB/T 7714",
  "output_contract": {
    "formatted_references": "按目标样式格式化的文献表",
    "citation_issues": "正文引用与文献表的一致性问题",
    "evidence": "证据列表"
  }
}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

示意输出（`/app/output/result.json` 节选，已标注为示例）：

```json
{
  "case_id": "example-001",
  "style_used": "gbt7714",
  "formatted_references": [
    {"index": 1, "style": "gbt7714",
     "formatted": "SMITH J, DOE J. A Study of Citation Networks[J]. *Journal of Citation Science*, 2020, 12(3): 100–110. DOI:10.1000/xyz123.",
     "doi": "10.1000/xyz123", "page": 1, "block_id": null, "source": "bibtex"}
  ],
  "citation_issues": [
    {"id": "iss-01", "type": "missing_reference", "severity": "error",
     "page": 1, "block_id": "p1-b3",
     "quote": "A nonexistent reference [5] illustrates the missing-reference failure mode.",
     "detail": "正文引用 [5]，但文献表只有 3 条，找不到对应条目",
     "suggestion": "补入对应文献并重排编号，或修正正文编号。"}
  ],
  "evidence": [{"field": "citation_issues", "page": 1, "block_id": "p1-b3",
                "quote": "A nonexistent reference [5] illustrates the missing-reference failure mode."}],
  "status": "success",
  "uncertainty": []
}
```

## 自检清单

- [ ] `result.json` 能被 `json.load` 解析，`case_id` 与 `case.json` 一致
- [ ] `output_contract` 字段全部存在且非空（或已写明无法判断）
- [ ] `evidence` 的 `block_id` 能在 `parse.json` 中找到（纯文本稿件为段落 ID `p1-b{n}`），quote 可回查
- [ ] `status` 与 `/app/work/pending_fields.json` 一致；`result.json` 不含 `pending_fields`（契约声明时除外）；无 `__FILL__`/`TODO` 占位符
- [ ] 样式与 task.md/case.json 声明一致；字母序文献表没有重编号提案
- [ ] `uncertainty` 包含解析警告、低文本页、上标推断与启发式字段说明
- [ ] 没有把示例或预置答案写成正式案例结果

## 文件说明

- `scripts/pdf_structure.py`：PDF 结构化解析（块/阅读顺序/参考文献行级拆分/印刷编号/上标 span；复用自 pdf-structure-evidence，新增 superscripts 与 printed_number）
- `scripts/citation_analyzer.py`：核心引用分析（正文引用提取、条目解析、去重、一致性检查、映射、稿件注释）
- `scripts/styles.py`：APA 7 / GB/T 7714-2015 / IEEE 格式化器
- `scripts/contract.py`：契约发现、结果草稿、补丁合并、校验（含引用字段别名）
- `scripts/run_case.py`：案例入口（解析 + 引用分析 + 产物生成）
- `scripts/query.py`：按页/章节/关键词/block/引用报告检索
- `references/output-schema.md`：结果与引用报告字段说明
- `references/style-*.md`：三种样式的规则来源与已实现子集
- `references/limitations.md`：失败模式与边界
- `references/ab-comparison.md`：公开 arXiv 论文上的 A/B 对照（裸 PyMuPDF vs 本 Skill）
- `examples/example-case.json`、`examples/example-output.json`：最小示例（示例数据）
