---
name: academic-polish-baseline
description: 学术语言润色（确定性 baseline + 逐句修改记录 + 语义守恒检查）。输入段落/章节/稿件（txt、md、tex、docx、PDF，中英文），run_case.py 先自动完成可解释的规则化最小编辑，一次性填满输出契约字段（revised_text、changes、terminology_table、evidence、sources、input_stats 等）并写出 status=success 的 result.json；每条修改含 original/revised/type/reason/position，数字/单位/引用编号/图表指向/限定词强度守恒由 checks.py 双通道复核。适用于论文、摘要、基金申请书等学术文本的润色与校对，以及需要“改得对、说得像、没改坏、讲得清”的可核验写作任务。Use when the task asks to polish, proofread, revise or copyedit academic writing in English or Chinese with verifiable edit records and complete contract fields.
---

# 学术语言润色（确定性 baseline + 证据）

## 什么时候用

输入是学术文本（段落、摘要、章节、稿件、基金申请书），任务涉及以下任意一项时使用：

- 语言润色/校对：语法、句法、搭配、时态、冠词、标点、冗余、学术语气
- 中式英语/直译腔修正，或中英互译后的表达质量
- 需要“润色后完整文本 + 逐句修改说明”的写作任务
- 需要证明“没改坏”的修订：数字/单位/引用/限定词强度必须守恒
- 术语治理：同义混用、跨章节漂移、缩写首次出现形式统一

不适用（触发即偏离）：纯内容问答、要求新增科学结论或事实、要求把“提示”改成“证明”这类强度升级、用户明确要求整段重写而非逐句润色（此时仍需逐句交付修改记录）。

## 核心设计：先把契约字段做完整，再谈精修

v1 的失分点是 `revised_text` / `changes` 等语言字段依赖执行 Agent 补答，预算不足时结果停在 `partial`。v2 改为：

1. **确定性 baseline**：`run_case.py` 调用 `baseline.py`，对材料执行可解释的规则化最小编辑（标点/空格、拼写、a/an、主谓一致、情态与完成时、单复数、术语统一、少量冗余与语域），并逐条生成修改记录。
2. **契约字段一次填满**：`revised_text`、`changes`、`terminology_table`、`evidence`、`sources`、`input_stats`、`confirm_items`、`style_notes` 等标准字段由 baseline 直接填充；契约字段名保持 `case.json` 原样（别名自动映射）。字段齐全时 `status=success`。
3. **只把真正未知的字段留 pending**：无法从材料确定性得到的契约字段才写进 `pending_fields`，并在 `uncertainty` 说明。
4. **Agent 精修是可选的增量**：baseline 已可交付；预算允许时，Agent 在 baseline 上做语义级改进（句式重构、学科用词），仍须逐条记录并通过守恒检查。

> 诚实边界：`status=success` 表示“契约字段完整、结果可交付”，不表示 baseline 已达到人工润色水平。baseline 不做语义级改写，候选写入 `confirm_items`，边界写入 `uncertainty` 与 `style_notes`。

## 必须执行（按序）

1. 先运行 `run_case.py`，不要跳过确定性准备，也不要从零手写 `result.json`。
2. 查看脚本摘要：正常情况下 `status=success`、`pending_fields=[]`、`validation_ok=true`、`checks_ok=true`。
3. 若 `pending_fields` 非空（只可能是契约里有无法识别的字段），按 `/app/work/answers.template.json` 逐字段补答，不能留 null。
4. 预算允许时再精修：读 `/app/work/case_brief.md` 与 `/app/output/changes.json`，用 `query.py` 定位句子；每处新改都写入 `answers.json` 的 `changes`（original 从原文逐字复制）。
5. 精修后必须运行 `checks.py all`，再 `contract.py apply` 合并，最后 `validate`；`validate` 返回 `ok: true` 才算完成。
6. 确实无法完成时保持 `status=partial`，在 `uncertainty` 写明原因；不要编造材料外内容。

## 运行环境

- Python 3.8+ 标准库；PDF 输入额外需要 PyMuPDF（`scripts/pdf_structure.py`）
- 不联网、不安装依赖；缺 PyMuPDF 时 PDF 路径明确报错，txt/md/docx/tex 不受影响
- 评测环境 Skill 通常安装在 `/skills/weekly-skill`：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单、`output_contract`（输出字段）、可能的术语表与体裁/受众约束
- `/input/task.md`：题面与任务要求
- 材料文件：`/input/*.txt|md|tex|docx|pdf`，可能在 `case.json` 的 `input_files` / `materials` 中声明

**输出**

- `/app/output/result.json`：最终结果，包含
  - `case_id`
  - `output_contract` 要求的全部字段（字段名以 case.json 为准）
  - `revised_text`（或契约同义字段）：润色后的**完整文本**；多文档按材料顺序，每份以 `## <文件名>` 标题分隔
  - `changes`：逐条修改记录 `[{id, position:{file?, paragraph, sentence?, page?, block_id?}, original, revised, type, reason, severity, rule}]`
  - `terminology_table`：术语表（term / standard_form / variants / first_occurrence / occurrences / source）
  - `evidence`：修改的证据定位（file/paragraph/sentence/page/block_id + quote）
  - `confirm_items`：需要人工/Agent 语义判断的候选（baseline 不改）
  - `style_notes`：baseline 范围与修改统计
  - `status`：`success` / `partial` / `undetermined` / `refused` / `failed`
  - `uncertainty`：材料缺失、无修改文件、baseline 边界等
  - `sources`：输入文件路径、SHA-256、类型、字符数
- `/app/output/revised.md`：润色稿的可编辑导出
- `/app/output/changes.json`、`/app/output/terminology.json`：便于第三方复核的导出
- 中间产物（可复查）：`/app/work/docs/<name>.doc.json`（段落-句子坐标模型）、`/app/work/case_brief.md`、`/app/work/baseline_report.json`

## 工作流程

### 第 1 步：确定性 baseline（必跑，产出完整结果）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：

1. 找 `case.json` 与 `task.md`，读取 `output_contract` 与输入约束
2. 摄取材料，生成段落-句子坐标模型（`par<n>`、`par<n>-s<j>`；PDF 带 page/block_id）
3. 运行 baseline 规则：标点与空格、常见拼写、a/an、主谓一致、情态/完成时、单复数、术语统一、少量冗余与语域；每条编辑写入 `changes`
4. 用 case.json 术语约束 + 原文缩写定义构建 `terminology_table`，并按文件统一首次出现形式
5. 按契约生成 `result.json`，写 `revised.md` / `changes.json` / `terminology.json`，再跑 `validate` 与 `checks.py all`
6. 写 `case_brief.md`（含规则速查、baseline 统计、confirm_items、精修命令）

### 第 2 步：确认 baseline（通常无需补答）

```bash
python3 - <<'PY'
import json
r=json.load(open('/app/output/result.json'))
print(r['status'], r.get('pending_fields'))
print('changes:', len(r.get('changes') or []))
PY
```

正常结果：`success []`。若 `pending_fields` 非空，只补这些字段；不要重写已经完整的 `revised_text`。

> 结果可能较大：不要把整份 `result.json` 粘贴进模型回复或反复读取；文件已在
> `/app/output/result.json`，用脚本摘要或字段计数确认即可。重复运行 `run_case.py`
> 是确定性的，结果一致。

### 第 3 步：可选精修（预算允许时）

先读 `/app/work/case_brief.md` 与 `confirm_items`，只处理真正需要语义判断的句子：

```bash
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --list
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --para 2 --sentence 3
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --grep "suggest" --limit 8
```

把改进写入 `/app/work/answers.json`（只放实际修改的字段）。若改 `revised_text`，必须同步补齐对应 `changes`；每条记录：

```json
{
  "id": "c101",
  "position": {"file": "sample_en.md", "paragraph": 2, "sentence": 3},
  "original": "the batch correction algorithm perform",
  "revised": "the batch correction algorithm performs",
  "type": "agreement",
  "reason": "主语 algorithm 为单数，谓语用第三人称单数 performs",
  "severity": "error"
}
```

`type` 从 `references/change-types.md` 选取；`severity` 用 `error / style / suggestion`。

### 第 4 步：双通道复核与合并

```bash
python3 "$SKILL_DIR/scripts/checks.py" all \
  --work /app/work --answers /app/work/answers.json

python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work

python3 "$SKILL_DIR/scripts/contract.py" export \
  --result /app/output/result.json --field revised_text \
  --out /app/output/revised.md
```

`checks.py` 报告四类问题，逐条处理：

1. `conservation`：数字/单位/引用/图表指向/限定词/因果/否定/条件/量词在原文与改文间消失或新增，且没有修改记录 → 补记录或撤销改动
2. `terminology`：standard_form 未在改文中出现，或旧变体残留 → 统一后重查
3. `diffstat`：相似度 <0.7 说明接近整段重写 → 改回最小编辑或在 `style_notes` 说明理由
4. `position` / `record` / `evidence`：记录字段缺失、original 与原文位置不一致、类型不在词汇表、evidence.quote 无法回查 → 修复记录

`validate` 返回 `ok: true` 才算完成；报字段缺失、修改记录无法回查、evidence.quote 编造时，修复后重跑 apply/validate。

### 第 5 步：保存与降级

- 脚本始终先写 `/app/output/result.json`，任何后续步骤失败都保留部分结果
- baseline 失败时输出原文 + `status=partial` + `uncertainty` 说明，不抛顶层异常
- 材料缺失、目标文体不明：`status=partial`，在 `uncertainty` 写明；默认按“期刊论文、中性学术语气”处理并标注
- 拒绝作答时 `status=refused`，写明依据；不要为了“看起来完整”编造材料外内容

## Baseline 规则与边界

完整规则清单见 `references/baseline-rules.md`。核心类别：

| 类别 | 示例 | type |
|------|------|------|
| 标点/空格 | `Table 1,and` → `Table 1, and`；`Fig.2` → `Fig. 2` | punctuation / format |
| 拼写 | `teh` → `the`；`occured` → `occurred` | spelling |
| 冠词 | `a effect` → `an effect`；`an user` → `a user` | article |
| 主谓一致 | `results shows` → `results show`；`conclusion need` → `conclusion needs` | agreement |
| 时态 | `have indicates` → `have indicated`；`could provides` → `could provide` | tense / agreement |
| 单复数 | `three method` → `three methods`；`evidences` → `evidence` | singular_plural |
| 术语 | `scRNA seq` → `scRNA-seq`；首次出现补全称 | terminology |
| 冗余/语域 | `in order to` → `to`；`a lot of evidence` → `substantial evidence`；`大约在45%左右` → `约为45%` | wordiness / tone / redundancy |
| 名词化 | `made an analysis of` → `analyzed` | wordiness |

**baseline 不做**：

- 不整段重写、不重组句子、不改变结论强度（may/suggest 不升级为 show/prove）
- 不改数字、单位、引用编号、图表指向；规则命中但会改动这些 token 的候选一律丢弃
- 不做需要学科判断的用词选择与句式优化；此类候选写入 `confirm_items`
- 表格、公式、参考文献块原样保留（PDF 的 reference/equation/table 块不参与编辑）

## 输出契约的处理

- 契约键可能是 `output_contract`、`outputContract`、`output_schema`、`required_outputs`、`outputs` 等；脚本递归查找
- 契约可以是字典、列表或 JSON 字符串；字段名保持原样，不擅自改名
- 标准字段通过“名称别名 + 描述关键词”双通道映射：`revised_manuscript`→revised_text、`edit_records`→changes、`glossary`→terminology_table、`source_map`→evidence、`revision_summary`→change_summary 等
- `sources`、`input_stats`、`quality_checks`、`revised_sections`、`change_summary` 同样可确定性填充
- 找不到契约时使用默认字段集：`revised_text, changes, terminology_table, evidence, sources, input_stats, confirm_items, style_notes`
- 无法识别的契约字段才留 pending；`status` 字段按最终填充情况写入

## 证据与诚实性规则

1. 每条修改记录给 `position`（`file` + 段落/句子 id，PDF 附 page + block_id）；`original` 从原文逐字复制，`validate` 回查
2. `revised_text` 必须包含全部材料的完整润色文本，不是写作建议或修改清单
3. 数字、单位、引用、限定词被有意修改时必须有记录并在 reason 写明依据；无依据不改
4. `evidence.quote` 必须能在对应段落/块原文中回查到；编造 quote 在 v2 中视为 error
5. 原文未报告、材料冲突、无法判断分别写明；不能把“无法判断”写成事实
6. 表格、公式、参考文献块默认原样保留；确需改动时逐条记录
7. 示例输出必须标注“示例”，不得冒充正式案例结果
8. `sources` 保留输入文件 SHA-256；baseline 的规则统计在 `style_notes` 与 `/app/work/baseline_report.json`

## 异常处理

| 情况 | 处置 |
|------|------|
| 超长输入（>3000 句） | 脚本按材料/段落线性处理；仍超预算时先交付已生成的 result.json，在 uncertainty 说明 |
| 编码混乱/乱码 | 用 errors=replace 摄取并保留可读部分；乱码段标 uncertainty，不猜测内容 |
| 公式与引用混杂 | 公式/表格/参考文献块原样保留；行内公式与引用标记视为受保护 token |
| 中英日混排 | 按段落语言逐句处理；日文段原样保留并标注；中文规则只作用于中文片段 |
| 术语表内部冲突 | 遵循 case.json 约束；冲突写 uncertainty 与 confirm_items |
| 目标文体不明 | 默认期刊论文、中性学术语气，在 uncertainty 标注；不臆测 |
| 同一段落重复润色结论漂移 | baseline 规则确定、顺序固定；同一输入重复运行结果一致 |
| PDF 无文本层/扫描件 | pdf_structure.py 如实标注低文本页；无 OCR 时不猜文字，uncertainty 说明 |
| 无 case.json / 无 output_contract | 使用默认字段集；在 uncertainty 说明 |
| PDF 依赖缺失 | 仅 PDF 材料失败；txt/md/docx/tex 正常，uncertainty 写明 |
| 空输入 | `status=failed`，仍写 result.json 与 uncertainty |

## 限制（必须如实告知）

- baseline 是规则化最小编辑，不代替人工/模型的语言判断；语义级改进需要 Agent 精修，候选见 `confirm_items`
- 守恒检查是 token 级确定性核对：能发现数字/引用/限定词被删改，不能判断语义等价性
- 句子切分是启发式的；复杂公式、跨行断句可能使句子边界不完美，位置仍以段落为准可回查
- docx 只提取段落文本（不还原格式）；PDF 的表格/公式文本按 pdf_structure.py 的能力提取
- 术语一致性只对术语表覆盖的术语生效；术语表之外的同义混用需 Agent 自行收敛
- 自动检测的缩写定义来自“全称 (缩写)”模式；没有显式定义的术语不会被猜测

## 最小示例（示例，不是正式案例结果）

输入 `/input/case.json`：

```json
{
  "case_id": "example-001",
  "input_files": ["abstract.md"],
  "output_contract": {
    "revised_text": "润色后的完整文本",
    "changes": "逐条修改记录",
    "evidence": "关键修改的证据定位"
  }
}
```

`abstract.md`（示例材料）：

```markdown
The results shows that a effect may improve the outcome. 23.5% of cells was clustered incorrectly (Fig.2).
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
```

baseline 自动生成的 `result.json` 节选（示例）：

```json
{
  "case_id": "example-001",
  "revised_text": "## abstract.md\n\nThe results show that an effect may improve the outcome. 23.5% of cells were clustered incorrectly (Fig. 2).",
  "changes": [
    {"id": "c1", "position": {"file": "abstract.md", "paragraph": 1, "sentence": 1},
     "original": "results shows", "revised": "results show",
     "type": "agreement", "reason": "主语 results 为复数，谓语应为 show", "severity": "error"},
    {"id": "c2", "position": {"file": "abstract.md", "paragraph": 1, "sentence": 1},
     "original": "a effect", "revised": "an effect",
     "type": "article", "reason": "冠词应与后接词首音一致：a effect → an effect", "severity": "error"}
  ],
  "evidence": [
    {"field": "changes", "change_id": "c1", "file": "abstract.md",
     "paragraph": 1, "sentence": 1, "quote": "results shows"}
  ],
  "status": "success",
  "pending_fields": [],
  "uncertainty": [
    {"note": "baseline 不覆盖语义级改写；此类候选列入 confirm_items。"}
  ]
}
```

注意：示例中 23.5%、Fig. 2 与 "may improve" 的限定强度未变。

## 自检清单

- [ ] `run_case.py` 已运行；`result.json` 的 `status=success`、`pending_fields=[]`
- [ ] `output_contract` 的字段全部存在且非空（或已写明无法判断）
- [ ] `revised_text` 是完整润色文本，不是建议或清单；多文档有 `## 文件名` 分节
- [ ] 每条 change 有 position/original/revised/type/reason；original 能在 doc.json 对应位置找到
- [ ] `checks.py all` 通过（或报告项已全部处理并记录）
- [ ] 数字、单位、引用编号、图表指向、限定词在原文与改文中守恒
- [ ] `evidence.quote` 全部能在原文回查
- [ ] `status` 与 `pending_fields` 一致；`uncertainty` 写明全部保留项
- [ ] 没有 `__FILL__`、`TODO` 等占位符
- [ ] 没有把示例或预置答案写成正式案例结果

## 文件说明

- `scripts/run_case.py`：案例入口（摄取 + baseline + 契约结果 + 自检 + 导出）
- `scripts/baseline.py`：确定性规则润色器（规则表、术语统一、修改记录、证据、confirm_items）
- `scripts/document.py`：材料摄取与段落-句子坐标模型（txt/md/tex/docx/PDF）
- `scripts/pdf_structure.py`：PDF 结构化解析（页/块坐标、低文本页告警）
- `scripts/checks.py`：双通道确定性检查（守恒/术语/差异/位置/记录/证据）
- `scripts/contract.py`：契约发现、别名映射、结果组装、补丁合并、导出、校验
- `scripts/query.py`：按段落/句子/关键词检索 doc 模型
- `references/baseline-rules.md`：baseline 规则清单与安全边界
- `references/change-types.md`：修改类型词汇表与判定规则
- `references/style-rules.md`：语义守恒细则（限定词/因果/否定/量词）
- `references/output-schema.md`：result.json 字段说明与填充方式
- `references/limitations.md`：失败模式与边界
- `references/ab-comparison.md`：v1/v2 与本地实测对照（明确标注非正式 Benchmark）
- `examples/`：最小示例（标注“示例”）
- `tests/`：公开可复现的本地自测（合成中英段落 + arXiv 摘要 + 负例）
