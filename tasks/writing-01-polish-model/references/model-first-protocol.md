# model-first 作答协议（v4）

本文件是执行模型的作业手册。核心一句话：

> **脚本不写润色正文。revised_text 与 changes 必须由模型真实撰写；
> 脚本只提供坐标、受保护 token、分节提示，并在 apply 时做守恒审计。**

## 1. 为什么是 model-first

学术润色的“改得对、说得像”依赖语义判断：搭配、语域、主谓一致之外的
信息重心、术语在学科里的惯例、限定词是否该保留。规则替换可以修拼写和
a/an，但无法稳定处理句法重组、直译腔、分节语气，也容易把“有记录的
强度升级”当成合理修改。

因此 v4 把职责分开：

| 角色 | 负责 |
|---|---|
| `run_case.py` / `evidence_pack.py` | 摄取、切段/句、受保护 token、分节统计、术语候选、证据包、空模板 |
| 执行模型 | revised_text、changes、terminology_table、confirm_items、style_notes、change_summary、译文/双语对齐 |
| `contract.py apply` | 合并模型答案；现场重算 preservation_audit / section_map / evidence / quality_checks；判定 status |
| `checks.py all` | 9 项确定性检查：conservation / terminology / strength / audit / diffstat / structure / position / record / evidence |
| `contract.py validate` | 契约字段 + 记录可回查 + 证据落地 + 强度/审计硬错误 |

## 2. 必须执行的顺序

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"

# 1) 准备：证据包 + 空模板（status=partial）
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work

# 2) 读证据，写 /app/work/answers.json（本文件由模型撰写）

# 3) 合并 + 现场重算审计
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json \
  --patch /app/work/answers.json \
  --case /input/case.json --work /app/work

# 4) 确定性检查（9 项）
python3 "$SKILL_DIR/scripts/checks.py" all \
  --work /app/work --answers /app/output/result.json

# 5) 契约校验；ok=true 才算完成
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json \
  --case /input/case.json --work /app/work
```

`run_case.py` 正常输出：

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
`revised_text` 留空是设计约束；不要把它当 success 交付。

## 3. 读证据包

- `/app/work/evidence_pack.md`：案例概览、分节统计、受保护 token 清单、
  术语候选、写作规则、自查清单、逐文件证据索引。
- `/app/work/evidence/<文件名>.md`：逐段/逐句原文、位置、受保护 token、
  客观提示（`space_before_punct`、`fig_ref_format`、`doubled_word` 等）。
- `/app/work/evidence/<文件名>.index.md`：段落索引（先看这个）；长文按索引
  定位段落，再用 `query.py` 读取。
- `/app/work/evidence_pack.json`：同一内容的结构化版本。
- `/app/work/docs/<name>.doc.json`：完整坐标模型；用 `query.py` 按需读取：

```bash
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/paper.md.doc.json --list
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/paper.md.doc.json --para 2
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/paper.md.doc.json --grep "suggest" --limit 8
```

`flags` 只是客观形态提示（空格、缩写、括号、重复词），**不是改法**。
是否修改、怎么改由模型判断。

## 4. 写 answers.json

### 4.1 三种提交方式（选一种）

**A. 全文（推荐，材料较短时）**

```json
{
  "revised_text": "## sample_en.md\n\n完整润色正文……\n\n## sample_zh.md\n\n……"
}
```

- 每个材料以 `## <文件名>` 分节；文件名必须与 `/input` 中的材料名一致。
- 单材料且没写分节标题时，apply 会自动补 `## <文件名>`。

**B. 分文件（中等长度）**

```json
{
  "revised_sections": {
    "sample_en.md": "该文件完整润色正文……",
    "sample_zh.md": "……"
  }
}
```

- 未列出的文件保持原文；最终 `revised_text` 会按材料顺序拼成完整文本。

**C. 逐段（长文分批）**

```json
{
  "revised_paragraphs": [
    {"file": "paper.md", "paragraph": 2, "text": "该段完整改文……"},
    {"file": "paper.md", "paragraph": 3, "text": "……"}
  ]
}
```

- `paragraph` 用 `evidence/<文件名>.md` 里的 `par<n>` 编号。
- 未列出的段落保持原文；最终 `revised_text` 仍是完整文本。
- 适合 16k 输出预算下分批处理长稿。可以分多次 apply：每次只提交新批次的
  `revised_paragraphs` / `revised_sections` 与 `changes`；脚本按
  （文件, 段落）合并段落、按 id 合并 changes，旧批次不会丢。同一份
  answers 重复 apply 是幂等的。

### 4.2 changes：每处修改一条记录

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

规则：

1. `original` **从原文逐字复制**（含原文错误），且必须落在 `position`
   指向的段落/句子中；`validate` 会回查。
2. `revised` 是改后片段，尽量短，只覆盖实际改动；不要贴整段。
3. `type` 用 `references/change-types.md` 的词汇表；`severity` 用
   `error / style / suggestion`。
4. 一条记录只描述一处修改；同一句多处修改拆成多条，id 递增。
5. 不记录“没改”的句子；`changes` 只列实际修改。
6. 如果文本没有任何修改（材料已合规），`changes` 可以是 `[]`；但只要
   `revised_text` 与原文不同，`changes` 就不能为空。

### 4.3 其他字段

- `terminology_table`：模板已给出候选（case 约束、显式定义、拼写漂移）。
  模型确认/补充；`standard_form` 必须在改文中出现，旧变体不得残留。
- `confirm_items`：需要作者确认的语义问题（标题强度、无引用主张、
  术语二选一、材料缺口）。不要编造依据。
- `style_notes`：语域、分节、未改项、大改理由。
- `change_summary`：修改摘要；apply 也会在为空时自动生成统计摘要。
- 契约要求 `translated_text` / `bilingual_alignment` 时，必须真实翻译并
  逐句对齐；不得复制原文冒充译文。

### 4.4 不要写这些字段

`preservation_audit`、`section_map`、`evidence`、`quality_checks`、
`sources`、`input_stats`、`status`、`pending_fields` 由脚本计算。
模型写了也会被 `apply` 忽略，并在 uncertainty 记录“已忽略模型自报值”。
这是为了防止“自报 audit=pass”。

## 5. 修改的硬约束

### 5.1 必须保留

- 数字、数值精度、百分比、p 值、样本量、统计量；
- 数字后的单位（`3.5 days`、`20 mg/kg`、`45%`）；
- 引用编号/作者-年份；
- 图表/公式指向（`Fig. 2`、`Table 1`、`图3`、`表2`）；
- 限定强度三层（见 `hedging-strength.md`）；
- 因果/相关、否定范围、条件句、量词；
- 表格、公式、参考文献块（逐字）；
- 段落结构（逐句最小编辑，不重排段落）。

### 5.2 禁止

- 用规则替换/模板批量生成 `revised_text` 后冒充模型润色；
- 改数字/单位/引用/图表指向（即使写了 changes，审计也不接受）；
- `may/suggest/indicate → show/demonstrate/prove` 或反向降级；
- `associated with → caused by`；
- 删除否定、条件、量词、局限表述；
- 新增材料中没有的数据、文献、结论；
- 整段重写、压缩原段、用一句话概括原段；
- 编造 `original` 或 `quote`；
- 自报 `preservation_audit=pass`。

### 5.3 分节提示

见 `section-register.md`。速记：

| 节 | 该做什么 | 不该做什么 |
|---|---|---|
| Abstract | 保持背景→方法→定量结果→边界结论 | 新增数值/结论、升级强度 |
| Introduction | 归因他人工作、说明空白与贡献 | 升级他人工作、增删文献 |
| Methods | 过程与参数可复现 | 改参数/版本、加评价 |
| Results | 报告观测与比较 | 加因果解释、改数字/图表 |
| Discussion | 解释、边界、局限 | 升降强度、删局限 |
| Conclusion | 收束本文证据 | 扩范围、绝对化 |

## 6. 检查失败时怎么修

`checks.py all` / `validate` 报错后，按下表处理，然后重新 apply/checks/
validate：

| 报错 | 处理 |
|---|---|
| `conservation` missing/added | 找回被删/新增的受保护 token；确需改动则补 changes（数字/单位/引用/图表仍不接受） |
| `strength` 层级变化 | 撤销跨层改写；同层词形变化可以保留 |
| `audit` 非 pass | 看 `preservation_audit.entries` 的 `changed_unrecorded` / `changed_prohibited`；修复文本或补记录 |
| `terminology` | 统一 standard_form，删除旧变体 |
| `structure` | 恢复段落数；表格/公式/参考文献逐字放回 |
| `position` | 把 `original` 改成原文逐字片段；核对 paragraph/sentence |
| `record` | 补 position/original/revised/type/reason；文本有改动必须有记录 |
| `evidence` | evidence 由 apply 自动派生；若手动改过，删掉让 apply 重算 |
| `diffstat` 相似度 <0.7 | 说明改动接近整段重写；回退为逐句最小编辑，或在 style_notes 说明理由并人工复核 |
| `revised_text` 为空 | 模型尚未作答；必须写入完整文本 |

## 7. 状态与降级

- `run_case`：`partial`（语义字段待写）；无材料 `failed`。
- `apply`：`success` 需要 `revised_text` 非空、契约字段齐、审计 pass、
  强度未跨层；否则 `partial`。
- `checks.py`：9 项全过返回 0；否则返回 2（非零）。
- `validate`：`ok=true` 返回 0；有硬错误返回 1。
- 无法完成时保持 `partial`，在 `uncertainty` 写明缺什么；不要编造
  材料外内容，也不要把空字段写成 success。
- 材料缺失、PDF 无文本层、术语表冲突、目标文体不明：分别写入
  `uncertainty` / `confirm_items`。

## 8. apply 之后 result.json 里有什么

- `revised_text`：完整润色文本（由模型答案组装，脚本不改写内容）。
- `changes`：模型写入的逐条记录。
- `preservation_audit`：脚本按当前文本重算的 10 类 token 审计 + 三层强度。
- `section_map`：原文/改文分节统计与 `strength_preserved`。
- `evidence`：从 changes 的 `original` 自动派生，保证 quote 可回查。
- `quality_checks`：9 项检查的摘要。
- `sources` / `input_stats`：脚本填。
- `status` / `pending_fields` / `uncertainty`：按最终状态写。

## 9. 提交前自查

- [ ] `revised_text` 是完整文本，不是建议/摘要/修改清单。
- [ ] 每个材料有 `## <文件名>` 分节（或用了 revised_sections/paragraphs）。
- [ ] 每处修改都有 changes；original 逐字来自原文。
- [ ] 数字、单位、引用、图表、限定强度、因果/否定/条件/量词未变。
- [ ] 表格/公式/参考文献块逐字保留；段落数与原文一致。
- [ ] 术语表 standard_form 出现，旧变体不残留。
- [ ] 没有 `__FILL__` / `TODO` / `待填写` 占位符。
- [ ] `checks.py all` 与 `validate` 均通过；`status=success` 不是自报。
