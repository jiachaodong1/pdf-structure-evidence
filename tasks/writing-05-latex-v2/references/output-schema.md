# 输出字段与状态语义（v2）

## 0. 入口保证

- `scripts/run_case.py` 与 `src/reproduce.py` 在任何输入下都写出 `result.json` 并返回 0；
  失败时依次降级到 `./output`、`/tmp/app-output`、`/tmp`。
- 未预期异常的 traceback 写入 `/app/work/error_trace.txt`，不打印到 stderr。
- 模块导入失败时 `uncertainty` 记录 `import_errors`，结果仍合法。

## 1. `result.json` 顶层

| 字段 | 类型 | 说明 |
|------|------|------|
| `case_id` | string | 与 `case.json` 一致；缺失时用文件名 |
| `status` | string | `success` / `partial` / `undetermined` / `refused` / `failed` |
| `pending_fields` | array | 尚未回答的契约字段；为空表示契约已填满 |
| `evidence` | array | 关键结论的证据，见第 4 节 |
| `uncertainty` | array | 未报告/无法判断/引擎缺失/启发式说明/人工确认项 |
| `sources` | array | 输入文件 `path`、`role`、`bytes`、`sha256` |
| `compile` | object | 编译 provenance，见第 3 节（即使契约未要求也保留） |
| `verification` | object | 引擎/编译/静态检查的自检摘要（含 `draft_from_materials`、`entry_version`） |
| `change_log` | array | 补丁记录（来自 `latex/changes.json`）+ 每次 `run_case` 运行记录 + `apply_patch` |

契约字段按 `case.json` 的 `output_contract` 原名输出，不改名。

## 2. 标准字段与常见别名

| 标准字段 | 常见别名 | 内容 |
|----------|----------|------|
| `latex_source` | `tex_source`、`source_code`、`main_tex`、`源码` | 主 `.tex` 全文（>300KB 截断并在 uncertainty 说明） |
| `source_files` | `files`、`tex_files`、`文件清单` | `[{path, role, lines, bytes, sha256}]` |
| `main_file` | `main_tex_file`、`主文件` | 主 `.tex` 相对路径 |
| `compile_success` | `build_success`、`编译成功` | 布尔；未执行时为 null |
| `error_count` | `num_errors`、`错误数` | 根因错误数（无日志时为静态错误数） |
| `warning_count` | `num_warnings`、`警告数` | 警告数 |
| `pdf_path` | `compiled_pdf`、`pdf_output`、`编译产物` | 预览/PDF 路径（不可用时为空） |
| `structure` | `document_structure`、`outline`、`文档结构` | 文档类、包、章节、对象计数、环境计数 |
| `sections` | `section_hierarchy`、`章节` | `[{level, command, title, line, file, label}]` |
| `equations` | `formulas`、`公式` | `[{id, file, line, env, numbered, label, label_line, text}]` |
| `tables` | `表格` | `[{id, file, line, env, columns, column_spec, rows, row_mismatches, caption, label, booktabs, resized, ...}]` |
| `figures` | `images`、`图` | `[{id, file, line, graphics, caption, label, has_caption, has_label}]` |
| `citations` | `citation_keys`、`引用` | `{cited_keys, bib_keys, thebibliography_keys, missing_keys, uncited_keys, entries, commands, counts}` |
| `references` | `bibliography`、`bib_entries`、`参考文献` | 文献条目（BibTeX 或 `.bbl`），含 key/type/标题/年份/DOI |
| `cross_references` | `labels`、`交叉引用` | `{labels, references, undefined, duplicates, unused}` |
| `compile` | `build`、`编译` | 见第 3 节 |
| `compile_log` | `log`、`编译日志` | 真实日志文本；首行 provenance；无引擎时是明确说明而非日志 |
| `compile_errors` | `errors`、`编译错误` | 编译日志错误（无日志时为静态错误并标 `source=static`） |
| `warnings` | `compile_warnings`、`警告` | 日志警告 + 静态警告 |
| `static_issues` | `issues`、`lint`、`静态检查` | 全部静态问题（含 info） |
| `preview` | `preview_path`、`预览` | `{available, kind, path, png_path, pages, bytes, sha256, rendered_from}` |
| `fix_plan` | `repair_plan`、`修复方案` | 按优先级排序的修复步骤 |
| `changes` | `change_log`、`修改记录` | 补丁文件/行/理由/前后 SHA-256 |
| `verification` | `self_check`、`核验` | 引擎可用、编译执行/成功、PDF、静态错误数、证据数 |
| `evidence` | `证据` | 见第 4 节 |
| `uncertainty` | `limitations`、`不确定性` | 见第 5 节 |
| `sources` | `来源` | 见第 1 节 |

## 3. `compile` 字段

```json
{
  "available": true,
  "executed": true,
  "engine": "latexmk",
  "driver": "pdf",
  "version": "Latexmk, John Collins, 2024...",
  "tex_version": "pdfTeX 3.141592653-2.6-1.40.25",
  "document_class_log": {"name": "article", "date": "2023/05/17", "version": "v1.4n"},
  "package_versions": {"amsmath": {"date": "2023/05/13", "version": "v2.17z"}},
  "engines": {"latexmk": true, "pdflatex": true, "tectonic": false},
  "commands": ["latexmk -pdf -interaction=nonstopmode -file-line-error -f main.tex"],
  "passes": [{"command": "...", "returncode": 0, "duration_s": 2.1, "timeout": false}],
  "pass_count": 1,
  "returncode": 0,
  "success": true,
  "duration_s": 2.3,
  "timeout": false,
  "log_source": "compile",
  "log_path": "/app/output/logs/compile.txt",
  "pdf_path": "/app/work/build/main.pdf",
  "pdf_sha256": "...",
  "pdf_bytes": 31011,
  "pdf_pages": 1,
  "provided_log_present": false,
  "provided_success": null,
  "preview_verified": true
}
```

- `log_source`：`compile`（本 Skill 真实编译）、`input`（平台材料提供）、`none`
- `available=false` 时必须有 `reason`，且不得有 `pdf_path`
- `executed=true` 且 `success=true` 时必须有 `log_path` 与 `pdf_path`
- 输入日志只用于诊断；`provided_success` 不代表本 Skill 复现

## 4. `evidence` 格式

```json
{
  "field": "compile_errors",
  "path": "main.tex",
  "file": "main.tex",
  "line": 25,
  "block_id": "main.tex:25",
  "quote": "\\toprule"
}
```

- `path`/`file`：相对工程根的源文件，或 `logs/compile.txt`
- `line`：1-based；日志证据可为 null
- `quote`：必须能在对应文件中找到（去注释后仍保留原文行）；`validate` 归一化空白后比对，失败给 warning
- 每条结论优先引用源码行；日志错误在源码行不可用时引用日志上下文

## 5. `uncertainty` 条目

```json
{"note": "本机未检测到 TeX 引擎，未执行编译、未生成 PDF；已交付可编辑源码与静态分析。"}
```

必须覆盖：
- 引擎不可用或编译失败
- 输入日志而非本地复现
- 编译成功但语义/数值仍需人工核对
- 级联错误数量
- 静态启发式问题数量
- 源码截断、模板必填项缺失、材料冲突

## 6. `status` 判定

| 条件 | status |
|------|--------|
| 没有任何材料（无 `.tex/.bib/.bbl/.cls/.sty`、无 PDF/MD/TXT） | `failed`，uncertainty 说明未发现材料 |
| 材料存在但抽取不到文本、也没有 `.tex` 工程 | `failed`，不生成空壳源码 |
| 只有 PDF/MD/TXT，已生成 main.tex 初稿脚手架 | `partial`，uncertainty 声明初稿需改写核对 |
| 有主源码但无 TeX 引擎/未编译 | `partial`，并注明未本地复现 |
| 有 pending 字段 | `partial` |
| 契约已填满 + 本 Skill 编译成功 | `success` |
| 编译失败/引擎不可用/未编译（即使输入日志显示成功） | `partial`，并注明未本地复现 |
| 主动拒绝（材料越界/安全） | `refused` |
| 入口未预期异常（已写出最小结果） | `failed`，返回 0 |

`status` 不会被 `apply_patch` 强行改成 success；`recompute_status` 依据 `compile` 与 pending 重算。

## 7. 运行产物路径

| 路径 | 说明 |
|------|------|
| `/app/output/result.json` | 最终结果 |
| `/app/output/latex/` | 可编辑工程（保留子目录、图片、`.bib/.bbl`） |
| `/app/output/logs/compile.txt` | 日志（provenance + 原文） |
| `/app/output/preview/main.pdf` / `main.png` | 真实编译产物或输入预览（`rendered_from` 区分） |
| `/app/output/fix_plan.md` / `fix_plan.json` | 修复计划 |
| `/app/output/fixes.template.json` | 补丁模板 |
| `/app/work/case_brief.md` | 给 Agent 的简报 |
| `/app/work/analysis/analysis.json` | 完整分析 |
| `/app/work/answers.template.json` | 待补答模板 |
| `/app/work/corpus.json` | 证据回查语料 |
| `/app/work/error_trace.txt` | 仅入口未预期异常时出现（排查用） |

## 8. 空值规则

- `tables/figures/equations/sections/citations/references/cross_references/static_issues/warnings/changes/compile_errors/evidence` 为空列表 = 材料中确实没有该类对象，**不是**待补答
- `preview.available=false` 必须带 `reason`
- 契约字段无法自动得出且不属于上述类型时，置 `null` 并列入 `pending_fields`
- 只有 PDF/MD/TXT 时 `latex_source` 是确定性初稿（不是原文），`verification.draft_from_materials=true`，
  且 `uncertainty` 必须声明“初稿需按题面改写与核对”
- `compile.available=false` 时 `reason` 必须说明缺少哪些引擎；不得出现 `pdf_path`
- 入口异常时 `_meta` 记录 input/output/work，`status=failed`，`uncertainty` 写明异常摘要
