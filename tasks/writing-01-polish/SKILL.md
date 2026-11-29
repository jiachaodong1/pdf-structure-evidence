---
name: academic-polish-evidence
description: 学术语言润色（逐句最小编辑 + 修改记录 + 语义守恒检查）。输入段落/章节/稿件（txt、md、docx、tex、PDF，中英文），输出润色后完整文本与逐条修改记录（原文/改文/类型/理由/位置），保证数字、单位、引用编号、图表指向与限定词强度不被改动，术语全篇统一；适用于论文、摘要、基金申请书等学术文本的语言润色与校对，以及需要"改得对、说得像、没改坏、讲得清"的写作任务。Use when the task asks to polish, proofread, revise or copyedit academic writing in English or Chinese with verifiable edit records.
---

# 学术语言润色（证据优先）

## 什么时候用

输入是学术文本（段落、摘要、章节、稿件、基金申请书），任务涉及以下任意一项时使用：

- 语言润色/校对：语法、句法、搭配、时态、冠词、标点、冗余、学术语气
- 中式英语/直译腔修正，或中英互译后的表达质量
- 需要"润色后完整文本 + 逐句修改说明"的写作任务
- 需要证明"没改坏"的修订：数字/单位/引用/限定词强度必须守恒
- 术语治理：同义混用、跨章节漂移、缩写首次出现形式统一

不适用（触发即偏离）：纯内容问答、要求新增科学结论或事实、要求把"提示"改成"证明"这类强度升级、用户明确要求整段重写而非逐句润色（此时仍需逐句交付修改记录）。

## 必须执行（否则结果会停在 partial）

1. 先运行 `run_case.py`，不要跳过确定性准备（摄取、坐标、契约草稿）。
2. 读 `/app/work/case_brief.md`。若 `pending_fields` 非空，**必须逐字段填写，不能留 null**；模板在 `/app/work/answers.template.json`。
3. 逐句润色，**每处修改写一条记录**；`original` 必须从 doc.json 对应位置逐字复制（`validate` 会回查）。
4. 收尾必须跑 `checks.py all`（双通道复核）：未记录的数字/引用/限定词变化、术语漂移、整段重写都会被报告；逐条处理后重新复核。
5. `apply` 后必须运行 `validate`；`status=success` 才算完成。
6. 确实无法完成时保持 `status=partial`，在 `uncertainty` 写明原因，把需要人工确认的改动列进 `confirm_items`；不要编造原文没有的内容。

## 运行环境

- Python 3.8+ 标准库；PDF 输入额外需要 PyMuPDF（`scripts/pdf_structure.py`）
- 不联网、不安装依赖；缺 PyMuPDF 时 PDF 路径明确报错，txt/md/docx 不受影响
- 评测环境 Skill 通常安装在 `/skills/weekly-skill`：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单、`output_contract`（输出字段）、可能携带术语表与体裁/受众约束
- `/input/task.md`：题面与任务要求
- 材料文件：`/input/*.txt|md|tex|docx|pdf`，可能在 `case.json` 的 `input_files` / `materials` 中声明

**输出**

- `/app/output/result.json`：最终结果，必须包含
  - `case_id`
  - `output_contract` 要求的全部字段（字段名以 case.json 为准）
  - `revised_text`（或契约同义字段）：润色后的**完整文本**；多文档时按材料顺序，每份以 `## <文件名>` 标题分隔
  - `changes`：逐条修改记录 `[{id, position:{file?, paragraph, sentence?}, original, revised, type, reason, severity}]`
  - `terminology_table`：术语表（term / standard_form / variants / first_occurrence）
  - `evidence`：关键修改的证据定位
  - `confirm_items`：需要人工确认的条目
  - `status`：`success` / `partial` / `undetermined` / `refused` / `failed`
  - `uncertainty`：材料缺失、目标文体不明、无法判断的改法等
  - `sources`：输入文件路径、SHA-256、类型
- `/app/output/revised.md`：润色稿的可编辑导出（`contract.py export`）
- 中间产物（可复查）：`/app/work/docs/<name>.doc.json`（段落-句子坐标模型）、`/app/work/case_brief.md`、`/app/work/answers.template.json`

## 工作流程

### 第 1 步：确定性准备（先跑，不要跳过）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：

1. 找到 `case.json` 与 `task.md`，读取 `output_contract` 与输入约束（体裁/受众/术语表）
2. 摄取材料文件，生成段落-句子坐标模型（位置 id：`par<n>`、`par<n>-s<j>`；PDF 额外带 page/block_id）
3. 自动填充结构字段（`sources`、`input_stats`），按契约生成 `result.json` 草稿
4. 写出 `case_brief.md`（含润色规则速查与执行步骤）与 `answers.template.json`

### 第 2 步：润色（writer 通道）

先读 `/app/work/case_brief.md` 与 `answers.template.json`，再按材料逐句处理：

```bash
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --list
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --para 2
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --para 2 --sentence 3
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --grep "suggest" --limit 8
```

润色原则（详见 brief 内的规则速查与 `references/style-rules.md`）：

- **必改**：主谓一致、时态、语态、冠词、介词、单复数、悬垂修饰、标点、连字符、拼写、搭配、冗余、口语化、绝对化表述、中式英语、直译腔。
- **不改（禁区）**：数字与数值精度、单位、显著性、引用编号 `[12]`/`(Author, 2020)`、图表指向 `Fig. 2`/`Table 1`/`图3`、限定词强度（may→show 属于事故）、因果与相关的区别、否定范围、条件句、量词；不新增材料外事实、不删除结论。
- **最小编辑**：只改需要改的；禁止整段重写；句式不承载错误时保留原句式。
- **术语**：case.json 给了术语约束就遵循；缩写首次出现写全称（缩写）；同义混用必须收敛到术语表 standard_form。
- **中文材料**同样逐句处理：去口语化、去"我们的研究"式套话、去冗余名词化、修正搭配；"证明/证实"与"提示/表明"的强度差别同英文 hedges 一样守恒。

把结果写入 `/app/work/answers.json`（从 `answers.template.json` 复制后填写）。修改记录格式：

```json
{
  "revised_text": "## sample_en.md\n\n...（润色后全文）...\n\n## sample_zh.md\n\n...",
  "changes": [
    {"id": "c1", "position": {"file": "sample_en.md", "paragraph": 2, "sentence": 1},
     "original": "Recent studies have indicates that...",
     "revised": "Recent studies have indicated that...",
     "type": "agreement", "reason": "主语 studies 为复数，助动词 have 后应为过去分词 indicated", "severity": "error"},
    {"id": "c2", "position": {"paragraph": 4},
     "original": "……", "revised": "……",
     "type": "terminology", "reason": "缩写首次出现写全称", "severity": "style"}
  ],
  "terminology_table": [{"term": "scRNA-seq",
    "standard_form": "single-cell RNA sequencing (scRNA-seq)",
    "variants": ["single cell RNA-seq", "scRNA seq"],
    "first_occurrence": {"paragraph": 1}}],
  "evidence": [{"field": "changes", "change_id": "c1", "paragraph": 2, "sentence": 1,
    "quote": "Recent studies have indicates that single cell RNA sequencing"}]
}
```

`type` 从 `references/change-types.md` 的词汇表选取；`severity` 用 `error / style / suggestion`。

### 第 3 步：双通道复核（reviewer 通道，收尾必做）

```bash
python3 "$SKILL_DIR/scripts/checks.py" all --work /app/work --answers /app/work/answers.json
```

报告四类问题，逐条处理：

1. `conservation`：数字/单位/引用/图表指向/限定词/因果/否定/条件/量词在原文与改文间消失或新增，且**没有修改记录** → 要么补记录，要么撤销改动
2. `terminology`：术语表 standard_form 未在改文中出现，或旧变体残留 → 统一后重查
3. `diffstat`：相似度过低（<0.7）说明接近整段重写 → 改回最小编辑或在 `style_notes` 说明理由
4. `position` / `record`：修改记录字段缺失、original 与原文位置不一致、类型不在词汇表 → 修复记录

### 第 4 步：合并与自检

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json --case /input/case.json

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work

python3 "$SKILL_DIR/scripts/contract.py" export \
  --result /app/output/result.json --field revised_text --out /app/output/revised.md
```

`validate` 返回 `ok: true` 才算完成；报字段缺失、修改记录无法回查原文或占位符时，修复后重跑 apply/validate。

### 第 5 步：保存与降级

- 时间或请求预算不足时，先 apply 已经写盘的部分结果（草稿始终在 `/app/output/result.json`）
- 无法判断的改法：不改，列进 `confirm_items` 并说明；不擅自把"可能"改成"确认"
- 材料缺失、目标文体不明：`status=partial`，在 `uncertainty` 写明；默认按"期刊论文、中性学术语气"处理并标注
- 拒绝作答时 `status=refused`，写明依据；不要为了"看起来完整"编造材料外内容

## 输出契约的处理

- 契约键可能是 `output_contract`、`outputContract`、`output_schema`、`required_outputs`、`outputs` 等；脚本会递归查找
- 契约可以是字典（字段→说明）、列表（字段名或 `{name, description}`）或 JSON 字符串
- 结构字段（`sources`、`input_stats`）自动填；语言判断类字段（`revised_text`、`changes`、`terminology_table` 等）留 pending 并在 `answers.template.json` 中给说明与预填（case.json 提供的术语约束会预填进模板）
- 契约字段名不做改名；常见别名会映射到标准字段（如 `polished_text`→revised_text、`change_records`→changes、`术语表`→terminology_table）
- 找不到契约时使用默认字段集：`revised_text, changes, terminology_table, evidence, sources, input_stats, confirm_items, style_notes`

## 证据与诚实性规则

1. 每条修改记录给 `position`（`file` + 段落/句子 id，多文档时必须带 file；PDF 材料附 page + block_id）；`original` 从原文逐字复制，`validate` 会回查是否真的在对应位置出现
2. `revised_text` 必须包含全部材料的完整润色文本，不是写作建议或修改清单
3. 数字、单位、引用、限定词被有意修改时（如原文明显笔误 23.5%→32.5%），必须有记录且在 reason 写明依据；无依据不改
4. 原文未报告、材料冲突、无法判断分别写明，不能把"无法判断"写成事实
5. 表格、公式、参考文献块默认原样保留；确需改动时逐条记录
6. 示例输出必须标注"示例"，不得冒充正式案例结果
7. `sources` 保留输入文件 SHA-256，便于复核

## 异常处理

| 情况 | 处置 |
|------|------|
| 超长输入（>3000 句） | 分材料/分章节处理，先 apply 已完成部分；在 uncertainty 说明分块方式 |
| 编码混乱/乱码 | `run_case.py` 用 errors=replace 摄取并保留可读部分；乱码段标 uncertainty，不猜测内容 |
| 公式与引用混杂 | 公式块（equation/table/reference 类型）原样保留；行内公式与引用标记视为受保护 token |
| 中英日混排 | 按段落语言逐句处理，中文句按中文规则、英文句按英文规则；日文段原样保留并标注 |
| 术语表内部冲突（case 术语与领域惯例不一致） | 遵循 case.json 约束，冲突写进 uncertainty 与 confirm_items |
| 目标文体不明 | 默认期刊论文、中性学术语气，在 uncertainty 标注；不臆测 |
| 同一段落重复润色结论漂移 | 每次润色基于同一 doc.json 坐标与同一术语表；checks.py 守恒项固定，结论差异会在 evidence 中可查 |
| PDF 无文本层/扫描件 | pdf_structure.py 如实标注低文本页；无 OCR 时不猜文字，段落模型只含可提取文本 |

## 限制（必须如实告知）

- 润色质量依赖执行 Agent 的语言能力；本 Skill 提供的是坐标、规则、记录与守恒检查，不代替模型判断
- 守恒检查是 token 级的确定性核对：能发现数字/引用/限定词被删改，不能判断语义等价性；语义层面靠逐句记录与第三方复核
- 句子切分是启发式的；复杂公式、跨行断句可能使句子边界不完美，位置仍以段落为准可回查
- docx 只提取段落文本（不还原格式）；PDF 的表格/公式文本按 pdf_structure.py 的能力提取
- 术语一致性只对术语表覆盖的术语生效；术语表之外的同义混用需 Agent 自行收敛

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
The results shows that scRNA seq data may improve diagnosis accuracy. 23.5% of cells was clustered incorrectly (Fig. 2).
```

调用：

```bash
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
# 填写 /app/work/answers.json 后：
python3 "$SKILL_DIR/scripts/checks.py" all --work /app/work --answers /app/work/answers.json
python3 "$SKILL_DIR/scripts/contract.py" apply --result /app/output/result.json --patch /app/work/answers.json --case /input/case.json
python3 "$SKILL_DIR/scripts/contract.py" validate --result /app/output/result.json --case /input/case.json --work /app/work
```

示意输出（`result.json` 节选，已标注为示例）：

```json
{
  "case_id": "example-001",
  "revised_text": "## abstract.md\n\nThe results show that scRNA-seq data may improve diagnostic accuracy; 23.5% of cells were clustered incorrectly (Fig. 2).",
  "changes": [
    {"id": "c1", "position": {"paragraph": 1, "sentence": 1},
     "original": "The results shows that scRNA seq data may improve diagnosis accuracy.",
     "revised": "The results show that scRNA-seq data may improve diagnostic accuracy;",
     "type": "agreement", "reason": "主语 results 为复数，谓语应为 show", "severity": "error"},
    {"id": "c2", "position": {"paragraph": 1, "sentence": 1},
     "original": "scRNA seq", "revised": "scRNA-seq",
     "type": "terminology", "reason": "术语统一为连字符形式", "severity": "style"}
  ],
  "evidence": [{"field": "changes", "change_id": "c1", "paragraph": 1, "sentence": 1,
                "quote": "The results shows that scRNA seq data"}],
  "status": "success",
  "uncertainty": [],
  "sources": [{"path": "/input/abstract.md", "sha256": "...", "kind": "md", "chars": 100}]
}
```

注意：示例中 23.5% 与 (Fig. 2) 原样保留；"may improve" 的限定强度未变。

## 自检清单

- [ ] `result.json` 能被 `json.load` 解析，`case_id` 与 case.json 一致
- [ ] `output_contract` 的字段全部存在且非空（或已写明无法判断）
- [ ] `revised_text` 是完整润色文本，不是建议或清单
- [ ] 每条 change 有 position/original/revised/type/reason；original 能在 doc.json 对应位置找到
- [ ] `checks.py all` 通过（或报告项已全部处理并记录）
- [ ] 数字、单位、引用编号、图表指向在原文与改文中守恒
- [ ] `status` 与 `pending_fields` 一致；`uncertainty` 写明全部保留项
- [ ] 没有 `__FILL__`、`TODO` 等占位符
- [ ] 没有把示例或预置答案写成正式案例结果

## 文件说明

- `scripts/run_case.py`：案例入口（摄取 + 契约草稿 + 简报 + 补答模板）
- `scripts/document.py`：材料摄取与段落-句子坐标模型（txt/md/tex/docx/PDF）
- `scripts/pdf_structure.py`：PDF 结构化解析（沿用 pdf-structure-evidence，含页/块坐标）
- `scripts/checks.py`：双通道确定性检查（语义守恒/术语/差异统计/记录回查）
- `scripts/contract.py`：契约发现、结果草稿、补丁合并、导出、校验
- `scripts/query.py`：按段落/句子/关键词检索 doc 模型
- `references/change-types.md`：修改类型词汇表与判定规则
- `references/style-rules.md`：语义守恒细则（限定词/因果/否定/量词，中英对照）
- `references/output-schema.md`：result.json 字段说明
- `references/limitations.md`：失败模式与边界
- `references/ab-comparison.md`：A/B 对照（合成测试段落，基础 Agent vs 本 Skill）
- `examples/example-case.json`、`examples/example-output.json`：最小示例（示例数据）
- `tests/`：公开可复现的本地自测（合成中英段落 + arXiv 摘要 + `run_local_test.py`，含三个负例）
