---
name: academic-polish-model
description: 学术语言润色（model-first：模型写正文，脚本做坐标/证据/守恒审计）。输入段落、摘要、章节或稿件（txt/md/tex/docx/PDF，中英文），run_case.py 只摄取材料、切段落/句子、标出数字/单位/引用/图表/限定词等受保护 token、识别分节并生成 evidence pack 与空 answers.template.json；revised_text、changes、terminology_table、confirm_items、style_notes 必须由执行模型真实撰写。apply 合并后现场重算 preservation_audit（10 类 token + 三层限定强度）、section_map、evidence 与 quality_checks；checks.py 与 validate 拦截改数字/单位/引用/图表、限定强度跨层、整段重写无记录、坏 original、编造 quote。适用于期刊论文、学位论文、基金申请书、审稿回复、学术摘要的逐句润色与可核验修改记录。Use when the task asks to polish, proofread, revise or copyedit academic writing with model-written revisions, verifiable per-edit records, section-aware register and hedging conservation.
---

# 学术语言润色（model-first v4）

## 什么时候用

输入是学术文本（段落、摘要、章节、稿件、基金申请书、审稿回复），任务涉及
以下任意一项：

- 语言润色/校对：语法、句法、搭配、时态、冠词、标点、冗余、学术语气
- 中式英语/直译腔修正，或中英互译后的表达质量
- 需要“润色后完整文本 + 逐句修改说明”的写作任务
- 需要证明“没改坏”的修订：数字/单位/引用/图表/限定强度必须守恒
- 术语治理：同义混用、跨章节漂移、缩写首次出现形式统一
- 需要分节语气检查（Results 客观、Discussion 限定、Abstract 信息密度）

不适用（触发即偏离）：

- 纯内容问答、要求新增科学结论或事实；
- 要求把“提示”改成“证明”这类强度升级（这是内容修改，不是润色）；
- 要求整段重写而非逐句润色（此时仍应逐句交付修改记录）；
- 文学创作、营销文案、非学术语域的改写。

## 核心原则：model-first

**脚本不生成任何润色正文。** 分工：

| 角色 | 负责 |
|---|---|
| `run_case.py` / `evidence_pack.py` | 摄取、切段/句、受保护 token、分节统计、术语候选、证据包、空模板 |
| **执行模型（你）** | `revised_text`、`changes`、`terminology_table`、`confirm_items`、`style_notes`、`change_summary`、译文/双语对齐 |
| `contract.py apply` | 合并模型答案；现场重算 `preservation_audit` / `section_map` / `evidence` / `quality_checks`；判定 status |
| `checks.py all` | 9 项确定性检查：conservation / terminology / strength / audit / diffstat / structure / position / record / evidence |
| `contract.py validate` | 契约字段 + 记录可回查 + 证据落地 + 强度/审计硬错误 |

三条铁律：

1. **必须写**：`revised_text` 是完整润色文本；`changes` 是逐条修改记录。
2. **不能留空**：`run_case` 输出 `status=partial` 是预期；不写正文就交付
   等于没完成任务。
3. **不能编造**：`original` 必须从原文逐字复制；不新增材料外数据/文献/
   结论；不确定项写 `confirm_items`。

## 必须执行（按序）

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"

# 1) 准备：证据包 + 空语义模板（status=partial，audit=not_run）
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work

# 2) 读 /app/work/evidence_pack.md 与 /app/work/evidence/*.md
# 3) 在 /app/work/answers.json 写完整 revised_text + 逐条 changes

# 4) 合并 + 现场重算审计
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json \
  --patch /app/work/answers.json \
  --case /input/case.json --work /app/work

# 5) 9 项确定性检查
python3 "$SKILL_DIR/scripts/checks.py" all \
  --work /app/work --answers /app/output/result.json

# 6) 契约校验；ok=true 才算完成
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json \
  --case /input/case.json --work /app/work
```

`run_case.py` 正常摘要：

```json
{
  "design": "model-first",
  "status": "partial",
  "pending_fields": ["revised_text"],
  "semantic_fields_pending": ["revised_text", "changes"],
  "audit_status": "not_run"
}
```

看到 `partial` 是**预期状态**，不是失败：它表示语义字段还没写。
不要把它当 success 交付，也不要在 answers.json 里自报 `status=success`。

## 第 2 步：读证据包

- `/app/work/evidence_pack.md`：案例概览、分节统计、受保护 token、术语候选、
  写作规则、自查清单、逐文件索引。
- `/app/work/evidence/<文件名>.md`：逐段/逐句原文、`par<n>` 坐标、受保护
  token、客观提示（空格/缩写/括号/重复词）。
- `/app/work/evidence/<文件名>.index.md`：段落索引（长文先看这个）。
- `/app/work/evidence_pack.json`：结构化版本。
- 长材料用 `query.py` 按需读取，避免一次性塞满上下文：

```bash
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --list
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --para 2
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --grep "suggest" --limit 8
```

`flags` 只是客观提示，**不是改法**；是否修改由你判断。

## 第 3 步：写 answers.json

### 三种提交方式（选一种）

**A. 全文（推荐）**

```json
{
  "revised_text": "## sample_en.md\n\n完整润色正文……\n\n## sample_zh.md\n\n……"
}
```

**B. 分文件**

```json
{
  "revised_sections": {
    "sample_en.md": "该文件完整润色正文……",
    "sample_zh.md": "……"
  }
}
```

未列出的文件保持原文；最终 `revised_text` 会按材料顺序拼成完整文本。

**C. 逐段（长文分批）**

```json
{
  "revised_paragraphs": [
    {"file": "paper.md", "paragraph": 2, "text": "该段完整改文……"},
    {"file": "paper.md", "paragraph": 3, "text": "……"}
  ]
}
```

`paragraph` 用 `evidence/<文件名>.md` 的 `par<n>` 编号；未列出的段落保持
原文。可以分多次 apply：每次只提交新批次的 `revised_paragraphs` /
`revised_sections` 与 `changes`，脚本按（文件, 段落）合并段落、按 id 合并
changes；同一份 answers 重复 apply 是幂等的。

### changes：每处修改一条

```json
{
  "id": "c1",
  "position": {"file": "sample_en.md", "paragraph": 2, "sentence": 1},
  "original": "The results shows",
  "revised": "The results show",
  "type": "agreement",
  "reason": "主语 results 为复数，谓语用 show",
  "severity": "error"
}
```

- `original` 从原文**逐字复制**，必须落在 `position` 指向的段落/句子中。
- `revised` 尽量短，只覆盖实际改动。
- `type` 用 `references/change-types.md`；`severity` 用
  `error / style / suggestion`。
- 一条记录只描述一处修改；同一句多处修改拆多条，id 递增。
- 文本有改动时 `changes` 不能为空；材料已合规时可以是 `[]`。

### 其他语义字段

- `terminology_table`：模板已给候选（case 约束、显式定义、拼写漂移）；
  确认/补充。`standard_form` 必须在改文中出现，旧变体不得残留。
- `confirm_items`：需要作者确认的语义问题（标题强度、无引用主张、
  术语二选一、材料缺口）；不要编造依据。
- `style_notes`：语域、分节、未改项、大改理由。
- `change_summary`：修改摘要（为空时 apply 自动生成统计摘要）。
- 契约要求 `translated_text` / `bilingual_alignment` 时，真实翻译并逐句
  对齐；不得复制原文冒充译文。

### 不要写这些字段

`preservation_audit`、`section_map`、`evidence`、`quality_checks`、
`sources`、`input_stats`、`status`、`pending_fields` 由脚本计算。写了也会
被 `apply` 忽略，并在 `uncertainty` 记录“已忽略模型自报值”。这是为了
防止“自报 audit=pass”。

## 硬约束：没改坏

### 必须原样保留

- 数字、数值精度、百分比、p 值、样本量、统计量；
- 数字后的单位（`3.5 days`、`20 mg/kg`、`45%`、`3.5天`）；
- 引用编号/作者-年份（`[12]`、`(Smith et al., 2020)`）；
- 图表/公式指向（`Fig. 2`、`Table 1`、`图3`、`表2`、`\ref{...}`）；
  只允许 `Fig.2→Fig. 2` 这类空格/句点归一，不要改 `Fig.`/`Figure`/`Table`
  的词形或编号；
- 行内公式/数学符号（`$K$`、`$p < 0.05$`、`\(x_i\)`）与 LaTeX 引用 key；
- 限定强度三层；
- 因果/相关、否定范围、条件句、量词；
- 表格、公式、参考文献块（逐字）；
- 段落结构（逐句最小编辑，不重排段落）。

### 禁止

- 用规则替换/模板批量生成 `revised_text` 后冒充模型润色；
- 改数字/单位/引用/图表指向（即使写了 changes，审计也不接受）；
- `may/suggest/indicate → show/demonstrate/prove` 或反向降级；
- `associated with → caused by`；
- 删除否定、条件、量词、局限表述；
- 新增材料中没有的数据、文献、结论；
- 整段重写、压缩原段、用一句话概括原段；
- 编造 `original` 或 `quote`；
- 自报 `preservation_audit=pass`。

### 限定强度三层

| 层级 | 英文 | 中文 |
|---|---|---|
| weak | may, might, could, possibly, perhaps, potentially | 可能、或许、也许、大概 |
| moderate | suggest, indicate, appear, seem, imply, likely, probably, tend | 提示、表明、暗示、似乎、倾向于、很可能 |
| strong | show, demonstrate, prove, establish, confirm | 证明、证实、确证、显示 |

只允许同层词形变化（suggest→suggests、show→shown）；跨层升降级
**即使有记录也不接受**。中文“表明”同时计入中/强两层，替换前须确认
两层计数都不变。

### 分节语域速查

| 节 | 该做什么 | 不该做什么 |
|---|---|---|
| Abstract | 背景→方法→定量结果→边界结论 | 新增数值/结论、升级强度 |
| Introduction | 归因他人工作、说明空白与贡献 | 升级他人工作、增删文献 |
| Methods | 过程与参数可复现 | 改参数/版本、加评价 |
| Results | 报告观测与比较 | 加因果解释、改数字/图表 |
| Discussion | 解释、边界、局限 | 升降强度、删局限 |
| Conclusion | 收束本文证据 | 扩范围、绝对化 |

详细规则与 5 篇公开 arXiv 论文的观察见 `references/section-register.md`。

## 第 4–6 步：检查与修复

`apply` 之后看摘要：`status`、`pending_fields`、`audit_status`、
`quality_ok`、`alignment`。正常目标：`status=success`、`audit_status=pass`、
`pending_fields=[]`、`quality_ok=true`。

`checks.py all` 报告 9 项；`validate` 返回 `ok: true` 才算完成。失败时按
下表修复，再重跑 apply/checks/validate：

| 报错 | 处理 |
|---|---|
| `conservation` missing/added | 找回被删/新增的受保护 token；数字/单位/引用/图表改动不接受 |
| `strength` 层级变化 | 撤销跨层改写；同层词形变化可保留 |
| `audit` 非 pass | 看 `preservation_audit.entries` 的 `changed_unrecorded` / `changed_prohibited` |
| `terminology` | 统一 `standard_form`，删除旧变体 |
| `structure` | 恢复段落数；表格/公式/参考文献逐字放回 |
| `position` | `original` 改成原文逐字片段；核对 paragraph/sentence |
| `record` | 补 position/original/revised/type/reason；有改动必须有记录 |
| `evidence` | evidence 由 apply 自动派生；不要手写，删掉让 apply 重算 |
| `diffstat` <0.7 | 改动接近整段重写；回退为逐句最小编辑，或在 style_notes 说明 |
| `revised_text` 为空 | 你还没写正文；必须写入完整文本 |

## 输出字段

`/app/output/result.json` 包含：

- `case_id`
- `revised_text`：完整润色文本（多文件 `## 文件名` 分节）
- `changes`：`[{id, position, original, revised, type, reason, severity}]`
- `terminology_table`、`confirm_items`、`style_notes`、`change_summary`
- `preservation_audit`：10 类 token + 三层强度（脚本重算）
- `section_map`：分节统计与 `strength_preserved`
- `evidence`：从 changes 自动派生的 quote（可回查）
- `quality_checks`：9 项检查摘要
- `sources`、`input_stats`
- `status`、`pending_fields`、`uncertainty`
- `tool_log`、`_meta`

`contract.py export --field revised_text --out /app/output/revised.md` 可导出
可编辑润色稿。

## 异常处理

| 情况 | 处置 |
|---|---|
| 超长输入（>3000 句） | 用 `query.py` 分段读；`revised_paragraphs` 分批写；先交付已完成部分并在 uncertainty 说明 |
| 编码混乱/乱码 | 脚本以 errors=replace 摄取；乱码段标 uncertainty，不猜测 |
| 公式与引用混杂 | 公式/表格/参考文献块原样保留；行内公式与引用标记视为受保护 token |
| 中英日混排 | 按段落语言逐句处理；日文段原样保留并标注；中文规则只作用中文片段 |
| 术语表内部冲突 | 遵循 case.json；冲突写 uncertainty 与 confirm_items |
| 目标文体不明 | 默认期刊论文、中性学术语气，在 uncertainty 标注 |
| PDF 无文本层/扫描件 | 不猜文字；标 uncertainty；有 OCR 时以 OCR 文本为准 |
| 无 case.json / 无 output_contract | 使用默认字段集；在 uncertainty 说明 |
| PDF 依赖缺失 | 仅 PDF 材料失败；txt/md/docx/tex 正常；uncertainty 写明 |
| 空输入 | `status=failed`，仍写 result.json 与 uncertainty；审计 not_run |
| 无法完成 | 保持 `status=partial`，在 uncertainty 写明缺什么；不编造 |

## 限制（必须如实告知）

- model-first：润色质量取决于执行模型的语义判断；脚本只保证坐标、证据、
  契约与审计，不替模型写正文。
- 守恒/强度检查是 token 级确定性核对：能发现数字/单位/引用/图表/限定词
  被删改，不能判断语义等价。
- 分节识别是标题启发式；无标题/标题拆行/多语言混排可能归错，不按内容
  猜测。
- 审计会漏检化学式、上标、补充材料编号、复合单位内部；高风险材料需
  人工复核。
- 句子切分是启发式；复杂公式、跨行断句可能使句子边界不完美，位置仍以
  段落为准可回查。
- docx 只提取段落文本；PDF 的表格/公式文本按 pdf_structure.py 的能力提取。
- 术语一致性只对术语表覆盖的术语生效；术语表之外的同义混用需模型自行
  收敛。
- 不联网、不安装依赖；PDF 需要 PyMuPDF。

## 最小示例（示例，不是正式案例结果）

`/input/example.md`：

```markdown
# Abstract

The results shows that a effect may improve the outcome. 23.5% of cells was clustered incorrectly (Fig.2).
```

模型写 `/app/work/answers.json`：

```json
{
  "revised_text": "## example.md\n\n# Abstract\n\nThe results show that an effect may improve the outcome. 23.5% of cells were clustered incorrectly (Fig. 2).",
  "changes": [
    {"id": "c1", "position": {"file": "example.md", "paragraph": 2, "sentence": 1},
     "original": "The results shows", "revised": "The results show",
     "type": "agreement", "reason": "主语 results 为复数，谓语用 show",
     "severity": "error"},
    {"id": "c2", "position": {"file": "example.md", "paragraph": 2, "sentence": 1},
     "original": "a effect", "revised": "an effect",
     "type": "article", "reason": "effect 以元音音素开头，用 an",
     "severity": "error"},
    {"id": "c3", "position": {"file": "example.md", "paragraph": 2, "sentence": 2},
     "original": "cells was", "revised": "cells were",
     "type": "agreement", "reason": "主语 cells 为复数，be 动词用 were",
     "severity": "error"},
    {"id": "c4", "position": {"file": "example.md", "paragraph": 2, "sentence": 2},
     "original": "Fig.2", "revised": "Fig. 2",
     "type": "format", "reason": "图表指向的编号前补空格，编号未变",
     "severity": "style"}
  ],
  "terminology_table": [],
  "confirm_items": [],
  "style_notes": ["逐句最小编辑；数字 23.5% 与限定词 may 未变。"],
  "change_summary": "4 条：主谓一致、冠词、be 动词、图表格式。"
}
```

apply 后（示例结构，实际数值由材料决定）：

```json
{
  "status": "success",
  "pending_fields": [],
  "preservation_audit": {"status": "pass", "strength": {"status": "preserved"}},
  "quality_checks": {"ok": true},
  "evidence": [{"field": "changes", "change_id": "c1", "file": "example.md",
                "paragraph": 2, "sentence": 1, "quote": "The results shows"}]
}
```

注意：示例中 `23.5%`、`Fig. 2` 与 `may improve` 的限定强度未变；
`Fig.2 → Fig. 2` 是允许的格式变化，编号未变。

## 自检清单

- [ ] `run_case.py` 已运行；`status=partial`、`semantic_fields_pending`
      非空、`audit_status=not_run` 是预期
- [ ] `revised_text` 是完整润色文本，不是建议/摘要/修改清单
- [ ] 每个材料有 `## <文件名>` 分节（或用了 revised_sections/paragraphs）
- [ ] 每条 change 有 position/original/revised/type/reason/severity；
      original 逐字来自原文
- [ ] 数字、单位、引用、图表、限定强度、因果/否定/条件/量词未变
- [ ] 表格/公式/参考文献块逐字保留；段落数与原文一致
- [ ] 术语 `standard_form` 出现，旧变体不残留
- [ ] `preservation_audit.status=pass`，且与当前 `revised_text` 一致
- [ ] `checks.py all` 9 项通过；`validate` 返回 `ok: true`
- [ ] 没有 `__FILL__`、`TODO`、`待填写` 占位符
- [ ] 没有把示例或预置答案写成正式案例结果

## 文件说明

- `scripts/run_case.py`：案例入口（摄取 + 证据包 + 空语义模板；不写正文）
- `scripts/evidence_pack.py`：证据包、受保护 token、术语候选、分节提示
- `scripts/document.py`：材料摄取与段落-句子坐标模型（txt/md/tex/docx/PDF）
- `scripts/pdf_structure.py`：PDF 结构化解析（页/块坐标、低文本页告警）
- `scripts/section_style.py`：章节识别与分节语气统计（section_map）
- `scripts/preservation.py`：守恒审计（preservation_audit）
- `scripts/checks.py`：9 项确定性检查（守恒/术语/强度/审计/差异/结构/位置/
  记录/证据）
- `scripts/contract.py`：契约发现、答案合并、审计重算、校验、导出
- `scripts/query.py`：按段落/句子/关键词检索 doc 模型
- `references/section-register.md`：5 篇公开 arXiv 论文观察 + 分节语域 +
  守恒规则
- `references/model-first-protocol.md`：作答协议、三种提交方式、检查修复
- `references/change-types.md`：修改类型词汇表
- `references/hedging-strength.md`：限定强度三层与禁止变换
- `references/protected-tokens.md`：10 类受保护 token 与审计算法
- `references/preservation-audit.md`：审计字段结构与读法
- `references/output-schema.md`：result.json 字段与填充来源
- `references/style-rules.md`：语义守恒与最小编辑细则
- `references/limitations.md`：失败模式与边界
- `references/evaluation-checklist.md`：评分维度映射（设计自检）
- `examples/`：最小示例（标注“示例”）
- `tests/run_local_test.py`：可复现自测（3/5 材料 + 分节 fixture + 12 个
  负例 + 设计守卫）
