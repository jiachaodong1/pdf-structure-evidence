---
name: pdf-nanopub-evidence
description: 从科研 PDF 确定性生成可核验的 nanopublication 断言：自动切分摘要/结论/结果句为原子主张，抽取 subject-predicate-object 三元组，绑定逐字 quote 与 page/block 位置，自动填满 nanopublications、assertions、evidence、provenance、pubinfo、publication 契约字段，并用 C1–C11 质量门禁过滤过宽、主体缺失、谓词方向错误、quote 不落地与重复；低置信度保留并标注复核。Use when the task asks to extract verifiable scientific assertions / nanopublications from papers, split conclusions into atomic claims, bind claims to minimal evidence quotes with page/block locations, run reproducible assertion quality checks, or produce machine-readable knowledge structures from academic PDFs without manual answer filling.
---

# PDF 论文 → Nanopublication 断言（v2：确定性生成，零补答）

## 什么时候用

输入是科研 PDF，任务涉及以下任意一项时使用：

- 把论文摘要/结论/结果拆成**可独立判断真假的原子断言**
- 为每条断言绑定**最小充分证据片段**（逐字 quote）与原文位置（page/block/表格/图）
- 需要完整来源链路：断言 → 证据 → 论文 → 作者 → 年份 → 版本/DOI
- 输出机器可读的 `nanopublications` / `assertions` / `evidence` 结构
- 断言质量检查：过宽、主体缺失、谓词方向、quote 不落地、重复

不适用：纯图表科学含义理解、训练模型、无 PDF 的纯文本写作。

## v2 的核心变化（相对 v1）

| 项目 | v1 | v2 |
|------|----|----|
| `nanopublications` / `assertions` / `evidence` | 留 pending，等 Agent 补答 | `extract.py` 确定性生成并自动填入契约 |
| `status`（标准契约） | 常为 `partial` | 自动 `success`，`pending_fields=[]` |
| 质量检查 | `finalize` 事后标记 | 输出前门禁：硬失败拒绝，软问题降置信度保留 |
| 重复 | 标记 `duplicate_of` 仍输出 | 候选级去重（文本/三元组/同主谓宾相似） |
| 拒绝记录 | 无 | `quality_report.rejected` 可复核 |
| 负例验证 | 无 | `extract.py --selftest` 拦截编造 quote/主体缺失/方向错误/过宽 |

## 运行环境

- Python 3.8+
- 必需：PyMuPDF（`import pymupdf`，旧版 `import fitz`）
- 可选：Tesseract（扫描页 OCR，命令 `tesseract`）
- 不联网、不安装依赖；缺 PyMuPDF 时明确报错，不伪造结果

评测环境 Skill 通常在 `/skills/weekly-skill`：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单、`output_contract`
- `/input/task.md`：题面
- PDF 材料：`/input/*.pdf` 或 case.json 的 `input_files` / `materials` 声明

**输出**

- `/app/output/result.json`：最终结果，包含
  - `case_id`
  - `output_contract` 全部字段（字段名以 case.json 为准，支持中文/别名）
  - `nanopublications`：断言列表，每条含
    `assertion`（text/triple/scope/modality）、`provenance`（publication/
    location/method）、`pubinfo`、`evidence`（type/quote/page/block_id 或
    artifact_id）、`extraction`、`checks`、`confidence`
  - `assertions` / `evidence`：自动聚合视图（含 np_id）
  - `quality_report`：抽取/拒绝/去重/缺口统计与判定规则
  - `status`、`pending_fields`、`uncertainty`、`sources`、`change_log`
- `/app/output/nanopubs.jsonl`：每条 np 一行的机器可读导出
- `/app/work/validation.json`：契约完整性与 quote 回查报告
- `/app/work/case_brief.md`：运行简报（输入、契约、质量、校验、拒绝项）
- `/app/work/parses/*.parse.json`：完整结构（块/表格/图/公式/参考文献）
- `/app/work/answers.template.json`：仅当契约含无法确定性回答的额外字段时生成

## 一条命令完成（默认路径，必须第一步执行）

**不要先手工逐条写断言。** 先运行 `run_case.py`，它会在不补答的情况下
自动解析、抽取、填充契约、做质量门禁与校验；之后只需复核低置信度条目。

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work --max-claims 16
```

脚本按顺序执行：

1. 发现 `case.json` / `task.md` / PDF；
2. `pdf_structure.py` 确定性解析（块/章节/表格/图注/公式/参考文献）；
3. `contract.py` 读取 `output_contract`，生成字段骨架；
4. `extract.py` 从摘要/结论/结果/讨论句抽取原子断言并填入六个契约字段；
5. `nanopub.py finalize`：编号、C1–C11 检查、去重、置信度、状态；
6. `contract.py validate`：契约完整性 + quote 逐条回查；
7. 导出 `nanopubs.jsonl`、`validation.json`、`case_brief.md`。

正常科研论文（有文本层、有摘要或结论）应在**不补答**的情况下得到
`status=success`、`pending_fields=[]`、`validate ok=true`。

## 断言抽取方法（可复现）

详见 `references/extraction-rules.md`。核心规则：

1. **选章节**：摘要、结论、贡献、结果/实验/评估、讨论、总结、引言；
   排除相关工作、背景、参考文献、致谢、附录、输出要求/提示词章节。
2. **拆原子**：先按句切分，再按分号、项目符号、编号列表、
   `while/whereas/so that/thereby` 对照与目的从句拆成单条主张；
   中文按 `。！？；`、`，同时/并且/从而/因此/优于` 拆分。
3. **抽三元组**：谓词词表（主动/被动/系动词/中文）按出现位置匹配；
   subject 取谓词前原文片段，object 取谓词后片段并在修饰/并列边界截断；
   `we/our work` 归一为 `this paper`（检查器按代词跳过主体落地）。
4. **质量门禁**：输出前跑 C1–C11：
   - 硬失败拒绝：quote 不落地（C4）、三元组不完整（C2）、方向错误（C9）、
     重复（C10/C11）、过宽（C1 warn）、主体不在证据中（C5 warn）；
   - 软问题保留：自由谓词（C3 warn）等降为低置信度并标
     `confidence.review_required=true`；
   - 拒绝项写入 `quality_report.rejected`，不静默丢弃。
5. **不虚构**：`assertion.text` 与 `evidence.quote` 都是原文连续子串，
   并尽量收缩到「主体 → 客体」的最短片段（`minimal_quote`）；
   抽不到谓词/主体时记录 `quality_report.gaps`，不硬凑断言。

## 质量检查（C1–C11）

`finalize` 把每条断言的检查写入 `checks`，判定依据见
`references/assertion-rules.md`：

- C1 粒度：连接词 ≥ 2 或 > 600 字符 → 过宽
- C2 三元组：subject/predicate/object 缺一 → 失败（text_only 警告）
- C3 谓词词表：不在受控词表 → 警告
- C4 quote 落地：quote 归一化后不在对应 block/artifact 原文 → 失败
- C5 主体落地：subject 不在证据中（代词跳过）→ 警告
- C6 来源完整：location 或 publication(title+year) 缺失 → 警告
- C7 证据类型：不在受控词表 → 警告
- C8 最小性：quote > 500 字符 → 警告
- C9 方向：非对称谓词主体=对象 → 失败
- C10 id 唯一：重复 → 失败
- C11 去重：相似度 ≥ 0.9 → 标记 duplicate_of

置信度在检查结果之外还记录确定性信号：
`confidence.score`、`confidence.signals`（三元组完整/受控谓词/主体落地/
quote 落地/章节/数值结果）、`confidence.review_required`。

## 可选人工精修（不是完成前提）

```bash
# 1. 负例自检：编造 quote、主体缺失、方向错误、过宽、三元组缺失必须被拦截
python3 "$SKILL_DIR/scripts/extract.py" --selftest

# 2. 独立质量报告
python3 "$SKILL_DIR/scripts/nanopub.py" check \
  --result /app/output/result.json --parses /app/work/parses

# 3. 按页/关键词/表格检索原文，复核低置信度条目
python3 "$SKILL_DIR/scripts/query.py" --parse /app/work/parses/<name>.parse.json \
  --grep "关键术语" --limit 8
```

如契约含额外判断字段（例如自定义 `novelty_analysis`），
`pending_fields` 会非空并生成 `answers.template.json`；按模板补答后：

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json
python3 "$SKILL_DIR/scripts/nanopub.py" finalize \
  --result /app/output/result.json --parses /app/work/parses
```

## 最小示例（示例，不是正式案例结果）

输入 `/input/case.json`（见 `examples/example-case.json`，示例）：

```json
{
  "case_id": "example-nanopub-001",
  "input_files": ["paper.pdf"],
  "output_contract": {
    "nanopublications": "按 nanopublication 结构组织的断言列表",
    "assertions": "断言列表",
    "evidence": "证据列表"
  }
}
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

示意输出见 `examples/example-output.json`（已标注"示例"）。

## 本地实测（公开论文，非官方评分）

| 论文 | 页数 | 自动断言 | pending | validate | 耗时 |
|------|------|----------|---------|----------|------|
| arXiv:2608.17550（公开） | 16 | 16 | 0 | ok，0 错误 / 0 警告 | ~17.6 s |
| arXiv:1706.03762（Attention Is All You Need） | 15 | 11 | 0 | ok，0 错误 / 0 警告 | ~11.9 s |

两篇均 `status=success`，全部 evidence quote 回查通过；Attention 论文的
8 位作者由首页启发式补全（元数据无作者），已在 `uncertainty` 标注。
复现命令与对照见 `references/ab-comparison.md`、`examples/example-run.md`。

## 限制（必须如实告知）

- 规则抽取是**保守**的：只能抓到谓词词表覆盖的显式主张；隐含主张、
  复杂指代、跨句推理会漏掉，记录为缺口而不是编造。
- 过宽断言（C1）会被拒绝，可能损失少数长句中的有效信息；可下调
  `--max-claims` 或人工补充。
- 扫描件无文本层时依赖 Tesseract；无 OCR 则只标记低文本页，不产出断言。
- 多 PDF 时 evidence/provenance 带 `document` 路径限定，避免 block_id 串号。
- 作者/年份为确定性解析或首页启发式结果，可能不完整；在 `uncertainty` 标注。
- 该 Skill 不替代专家的科学判断；低置信度条目需人工复核。

## 自检清单

- [ ] `result.json` 可被 `json.load` 解析；`case_id` 与 case.json 一致
- [ ] `python3 scripts/extract.py --selftest` 全部 ok（8/8）
- [ ] 契约字段全部存在且非空（或已写明无法判断）
- [ ] `status=success` 时 `pending_fields=[]`
- [ ] 每条 np 有 assertion.text、完整三元组、evidence quote
- [ ] `validate` 返回 `ok: true`，`evidence_unverified=0`
      （C2/C4/C5/C8/C9/C10 会让 validate 直接失败）
- [ ] `checks` 无 fail；低置信度条目有 `review_required=true`
- [ ] `quality_report` 记录 accepted/rejected/gaps
- [ ] 没有 `__FILL__`、`TODO` 等占位符；示例不冒充正式结果

## 文件说明

- `scripts/extract.py`：确定性候选断言抽取 + 输出前质量门禁 + 负例自检
- `scripts/nanopub.py`：句子切分、骨架、finalize（编号/C1–C11/去重/置信度）、check、export
- `scripts/contract.py`：契约发现、字段别名、自动填充、补丁合并、校验
- `scripts/run_case.py`：一键入口（解析 → 抽取 → finalize → validate → JSONL）
- `scripts/pdf_structure.py`：PDF 确定性解析器（block/章节/表格/图注/公式/参考文献）
- `scripts/query.py`：按页/章节/关键词/block/句子/表格/图检索
- `references/extraction-rules.md`：抽取规则与门禁的可复现说明
- `references/assertion-rules.md`：C1–C11 判定依据
- `references/field-dictionary.md`：字段字典（含 v2 新增字段）
- `references/relation-vocabulary.md`：谓词受控词表
- `references/assertion-samples-20.json`：公开论文上的 20 条真实断言样例
- `references/limitations.md`：失败模式与边界
- `references/ab-comparison.md`：v1/v2/裸解析对照（本地实测，非官方 Benchmark）
- `examples/`：最小示例与运行记录（标注为示例）
