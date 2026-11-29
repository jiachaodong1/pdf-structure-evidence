# 本地测试记录（v2，2026-11-29）

环境：WSL2，Python 3.14.4，PyMuPDF 2.2.0，`pdftotext` 可用，无 Tesseract。
Skill 目录：`tasks/reading-02-translation-v2/skill`；测试材料均为本地 mock
（不随 Skill 提交，与平台正式案例无关）。以下数字全部来自本次实际运行。

## 测试 1：PDF mock（默认入口，契约齐全）

- 输入：`tasks/reading-02-translation/test/mock-input/`（case.json 含 output_contract：
  title/language_direction/translated_segments/glossary/verification；paper.pdf；
  task.md）。该 PDF 与 v1 本地测试使用同一份 mock。
- 命令：`run_case.py --input ... --output ... --work ...`
- 结果：
  - 解析：16 页、5 表、7 图、23 条参考文献；翻译单元 416 个；
  - `result.json`：`status=partial`，`pending_fields=["translated_segments","glossary"]`；
    `translated_segments` 416 条（37 条为公式/参考文献保留原文，379 条 `未译`），
    `glossary` 80 条候选，`evidence` 416 条，result.json 约 420KB；
  - 耗时：19.8s，maxrss 约 429MB（含 PyMuPDF 解析）。
- 补答链路（复用 v1 mock 答案）：`segments.py merge`（11/416）→ `contract.py apply`
  → `verify.py check`（coverage 0.0264，problems_total=2）→ `contract.py validate`
  （`ok=true`；1 条 quote 未回查告警：术语 CADP-Bench 的 first_block_id 指向的块中未找到该串，
  已在核验清单中保留，供人工复核）。apply 后状态仍为 `partial`，
  `pending_fields` 保留 `translated_segments`（405 段未译）。
- 结论：主流程闭环；baseline 不会把未译草稿误标为 success。

## 测试 2：纯文本 .txt（英译中）

- 输入：自建 `case.json`（input_files=["paper.txt"]，output_contract 同测试 1）+ 1.2KB 英文
  论文片段（标题/摘要/关键词/4 个章节/2 条参考文献）。
- 结果：解析为 1 个伪页；15 个翻译单元（2 条参考文献保留原文）；标题
  "Graph Neural Networks for Molecular Property Prediction" 正确识别；
  方向 `en→zh`；术语候选 GNN、MAE 与高频词组；
  `status=partial`，`pending_fields=["translated_segments","glossary"]`。
- 结论：无 PDF 时 segments/glossary/verify/contract 仍可工作。

## 测试 3：Markdown / LaTeX / docx

- `.md`（# 标题、## 章节、参考文献）：9 个单元，标题为文档标题，术语候选 RAG。
- `.tex`（\title、abstract、section、\cite、\%）：10 个单元，标题正确，
  公式/引用标记保留原文。
- `.docx`（标准库生成的 Title/Heading1/Body 样式）：8 个单元，标题正确，术语候选 EHR。
- 三者的 `status` 均为 `partial`，`import_errors={}`。

## 测试 4：空输入 / 无 case.json

- 空目录：`status=failed`，`case_id=unknown-case`，`pending_fields` 含默认字段，
  result.json 正常写出，退出码 0。
- 只有 `task.md`、没有材料：同样 `status=failed`，没有把题面当翻译材料。
- `case.json` 为非法 JSON：记录“case.json 解析失败”，仍扫描目录中的文本材料并解析，
  `status=partial`，退出码 0。

## 测试 5：无 PyMuPDF（`python3 -I -S`）

- 输入同测试 1（PDF）；环境禁用 site-packages，PyMuPDF 不可导入。
- 结果：自动用 `pdftotext` 兜底，保留 16 个 PDF 分页；121 个翻译单元；
  `status=partial`；`uncertainty` 标明 `pdf-text-pdftotext` 与“表格/图片/公式结构未解析”；
  stderr 0 字节，退出码 0。
- 结论：缺依赖不再触发 Harbor 运行时崩溃。

## 测试 6：损坏 / 加密 PDF

- 随机字节 `.pdf`：PyMuPDF 报 `FileDataError`，`pdftotext` 兜底也失败；
  `status=failed`，`uncertainty` 记录两层错误，退出码 0。
- AES-256 加密 PDF（user password 非空）：PyMuPDF 报“PDF 已加密”，
  `status=failed`，退出码 0。

## 测试 7：Harbor 布局模拟（bwrap 挂载绝对路径）

用 `bwrap --tmpfs /` 重建根文件系统，并绑定：
`/app/submission`（Skill 副本）、`/input`（案例输入）、`/app/output`、`/app/work`，
使用 `run_case.py` 的默认参数运行：

| 场景 | 退出码 | 结果 |
|------|--------|------|
| PDF 默认路径 | 0 | partial，416 段，sources 含 material_type=pdf |
| 纯文本默认路径 | 0 | partial，15 段 |
| 空 /input | 0 | failed，仍写 result.json |
| 无 PyMuPDF（`-I -S`） | 0 | partial，121 段（pdftotext） |
| `src/reproduce.py` 入口 | 0 | partial，416 段 |
| cwd=/ 直接运行脚本 | 0 | 写出 /app/output/result.json |

## 测试 8：长文本与中文编码

- 561KB 英文长文本：1600 个翻译单元，耗时 22.8s，result.json 约 1.6MB；
  `status=partial`，没有崩溃。
- GB18030 编码中文文本（5 段）：正确解码，7 个单元，中文术语候选（分子性质/性质预测/神经网络等），
  `status=partial`。
- 未知参数（`--bogus-flag`）：`parse_known_args` 忽略未知参数，正常产出结果，退出码 0。
- 输出目录不可创建（路径是文件）：降级写到 `./output/result.json`，退出码 0。

## 测试 9：包格式预检与最终回归

- `check_skill_package.py`：`ok=true`，21 个文件，约 302KB（301,551 bytes），
  单文件最大 52,639 bytes，无错误/警告（提交前再次清理 `__pycache__`）。
- 最终回归脚本（bwrap 重建 `/app`、`/input`、`/app/output`、`/app/work`）共 39 项检查全部通过，
  覆盖：包检查、Python 3.8 语法、PDF/文本/空输入、无 PyMuPDF、损坏/加密 PDF、
  多材料段号唯一、模块损坏降级、顶层异常兜底、reproduce 入口、未知参数、示例与 GB18030。

## 已知未解决（如实记录）

- 参考文献条目文本是解析器的重组文本（与块原文有行连接差异），quote 校验按条目文本兜底。
- 术语候选仍含作者名/高频词组（confidence=low，需 Agent 确认）。
- 复数/词形变化会触发“使用不足”提醒（设计行为，人工确认）。
- 文本材料的伪页页码不代表原论文页码；跨页接续标记只在同一块序列内启发式判断。
- baseline 中公式/参考文献保留原文会被 verify 计入 coverage；判断完成度以
  `untranslated_segments` 为准（verify 报告与 validate 都会给出）。
