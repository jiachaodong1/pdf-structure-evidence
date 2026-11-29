---
name: pdf-nanopub-evidence
description: 从科研 PDF 中提取可验证的科学断言并组织为 nanopublication 结构（assertion 主张/三元组、provenance 来源与位置、pubinfo 生成信息、evidence 最小证据片段），每条断言回到原文页码 + block/表格/图并可复核。覆盖断言拆解（拆得细：句子级切分与连接词拆分提示）、证据绑定（对得上：quote 落地校验与主体检查）、来源链路（追得回：文献/作者/年份/版本/DOI）、结构化导出（读得懂：JSON/JSONL 契约驱动输出）；内置断言粒度、谓词受控词表、去重与 11 项可复现质量检查。Use when the task asks to extract verifiable scientific assertions / nanopublications from papers, split conclusions into atomic claims, bind claims to minimal evidence quotes with page/block locations, or produce machine-readable knowledge structures from academic PDFs.
---

# PDF 论文 → Nanopublication 断言（证据优先）

## 什么时候用

输入是科研 PDF，任务涉及以下任意一项时使用：

- 把论文结论拆成**可独立判断真假的原子断言**（而不是把整段摘要塞进一个字段）
- 为每条断言绑定**最小充分证据片段**（quote）与原文位置（页码/block/表格/图/公式）
- 需要完整来源链路：断言 → 证据 → 论文 → 作者 → 年份 → 版本/DOI
- 输出约定字段与序列化形态的机器可读结构（JSON/JSONL）
- 断言质量检查：过宽、主体混淆、谓词方向错误、证据不足、来源缺失、重复

不适用：纯图表科学含义理解、训练模型、无 PDF 的纯文本写作。

## 必须执行（否则结果会停在 partial）

1. 先运行 `run_case.py`，不要跳过确定性解析与骨架构建。
2. 读 `/app/work/case_brief.md`。`pending_fields` 是 run_case 的内部状态
   （写入 `/app/work/parse_index.json`，不写入 result.json）；若非空，**必须逐字段补答**；
   补答模板在 `/app/work/answers.template.json`，nanopub 骨架（publication/
   pubinfo/候选句子）在 `/app/work/nanopub_template.json`。
3. 断言规则必读：`references/assertion-rules.md`（拆得细/对得上/追得回/
   读得懂的判定依据）与 `references/relation-vocabulary.md`（谓词受控词表）。
4. 每条断言必须带 evidence；`quote` 必须从对应 block/表格/图题注的原文
   **逐字复制**（`validate` 会检查落地，编造引用会被标出）。
5. `apply` 合并后必须运行 `finalize` 与 `validate`；`validate` 返回
   `ok: true` 才算完成。
6. 确实无法回答时，保持 `status=partial` 或 `undetermined`，在
   `uncertainty` 写明原因；不要编造。

## 运行环境

- Python 3.8+
- 必需：PyMuPDF（`import pymupdf`，旧版为 `import fitz`）
- 可选：Tesseract（扫描页 OCR，命令 `tesseract`）
- 不联网、不安装依赖；缺少 PyMuPDF 时脚本会明确报错，不伪造结果

评测环境中 Skill 通常安装在 `/skills/weekly-skill`。命令用 `SKILL_DIR` 兼容：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 输入与输出

**输入（评测运行时）**

- `/input/case.json`：案例元信息、材料清单、`output_contract`（输出字段）
- `/input/task.md`：题面与任务要求
- PDF 材料：可能是 `/input/*.pdf`，也可能在 `case.json` 的 `input_files` /
  `materials` 中声明

**输出**

- `/app/output/result.json`：最终结果，必须包含
  - `case_id`
  - `output_contract` 要求的全部字段（字段名以 case.json 为准）
  - `nanopublications`：断言列表（核心交付），每条含
    `assertion`（text/triple/scope/modality）、`provenance`（publication/
    location/method）、`pubinfo`（creator/created）、`evidence`（type/quote/
    page/block_id 或 artifact_id）、`checks`、`confidence`
  - `evidence` / `assertions`：聚合视图（finalize 自动生成）
  - `status`：`success` / `partial` / `undetermined` / `refused` / `failed`
  - `uncertainty`：未报告、无法判断、材料冲突、启发式字段等；finalize 会把
    确定性质量汇总（quote 校验数、去重数、缺口）折叠为一个
    `source=quality_report` 条目，不另开顶层字段
  - `sources`：输入文件路径、SHA-256、页数
- 顶层只输出 `output_contract` 字段 + `case_id` + `status/uncertainty/sources/
  change_log`；不输出 `pending_fields`、`quality_report`、`_meta` 等内部或附加字段
  （若契约明确声明 `quality_report`，则按契约保留）
- 中间产物（可复查，不必提交）：
  - `/app/work/parses/<name>.parse.json`：完整结构（块、表格、图、公式、参考文献）
  - `/app/work/parses/<name>.parse.md`：按页渲染的可读全文（含 block 注释）
  - `/app/work/nanopub_template.json`：骨架与候选句子（含拆分提示）
  - `/app/work/case_brief.md`：简报与待补答字段
  - `/app/output/nanopubs.jsonl`：可选的机器可读导出（每条 np 一行）

## 工作流程

### 第 1 步：确定性解析 + 骨架（先跑，不要跳过）

```bash
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work
```

脚本会：发现 case.json/task.md/PDF → `pdf_structure.py` 确定性解析 →
按契约生成 result.json 草稿（publication/pubinfo/provenance 自动填，
nanopublications/assertions/evidence 留 pending）→ 生成 nanopub 骨架模板
与 `case_brief.md`。

### 第 2 步：抽取断言（存在内部待补答字段时）

先读 `/app/work/case_brief.md` 与 `references/assertion-rules.md`，再看骨架：

```bash
P=/app/work/parses/<name>.parse.json
# 候选句子（带拆分提示的优先拆成多条原子断言）
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --sentences --limit 60
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --grep "关键术语" --limit 8
python3 "$SKILL_DIR/scripts/query.py" --parse "$P" --tables --limit 5
```

把断言写入 `/app/work/answers.json`（可从 `answers.template.json` 复制后填写）。
每条断言结构（示例，非正式案例）：

```json
{
  "nanopublications": [
    {
      "assertion": {
        "text": "……一条可独立判断真假的断言……",
        "triple": {"subject": "主体", "predicate": "achieves", "object": "对象"},
        "scope": "限定范围（无则 null）",
        "modality": "reported"
      },
      "provenance": {
        "publication": {"title": "……", "authors": ["……"], "year": 2026,
                        "arxiv_id": "……", "version": "v1"},
        "location": {"page": 2, "block_id": "p2-b3"},
        "method": "agent 断言抽取 + nanopub 规则"
      },
      "evidence": [
        {"type": "direct_quote", "page": 2, "block_id": "p2-b3",
         "quote": "原文逐字片段（必须能在该 block 中找到）"}
      ]
    }
  ],
  "evidence": [],
  "assertions": []
}
```

- 表格/图/公式证据：`type` 用 `table_data` / `figure_caption` /
  `formula_text`，位置用 `artifact_id`（如 `p3-t1`）。
- 谓词优先用受控词表（`references/relation-vocabulary.md`）；自由谓词
  允许，但会被 C3 警告。
- `publication` 可留空——`finalize` 会自动从解析结果补全。

合并并自检：

```bash
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json \
  --case /input/case.json

python3 "$SKILL_DIR/scripts/nanopub.py" finalize \
  --result /app/output/result.json --parses /app/work/parses \
  --case /input/case.json

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
```

`finalize` 会：分配 np id → 补全 provenance.publication / pubinfo →
跑 C1–C11 质量检查写入 `checks` → 移除近重复断言（在 `uncertainty` 的
`source=quality_report` 汇总条目中留痕）→ 计算 `confidence` → 聚合顶层
`assertions` / `evidence` → 把确定性质量汇总（quote 校验数、去重数、缺口）
折叠进 `uncertainty` → 重算 status。
`validate` 返回 `ok: true` 才算完成。

### 第 3 步：导出与降级

```bash
python3 "$SKILL_DIR/scripts/nanopub.py" export \
  --result /app/output/result.json --out /app/output/nanopubs.jsonl \
  --format jsonl --parses /app/work/parses
```

- 时间或请求预算不足时，先保留已写盘的部分结果（run_case 已提前写草稿）
- 无法判断时：空容器占位（列表 `[]`、对象 `{}`，不留 `null`），`status` 写
  `partial` 或 `undetermined`，`uncertainty` 写明原因；拒绝作答时
  `status=refused` 写明依据
- 不要为了"看起来完整"编造原文没有的内容；**不要为凑断言数量抽取低置信主张**，
  置信不足的条目写 uncertainty 或不产出，精确度优先于覆盖量

## 输出契约的处理

- `case.json` 里的契约键可能是 `output_contract`、`outputContract`、
  `output_schema`、`required_outputs`、`outputs` 等；脚本会递归查找
- 契约可以是字典（字段 → 说明）、列表或 JSON 字符串
- 字段别名自动映射：`nanopublications/nanopubs/knowledge_units/断言集`、
  `assertions/claims/statements/断言`、`provenance/来源`、`pubinfo/生成信息`、
  `publication/paper_info/来源文献`、`evidence/证据` 等
- 找不到契约时使用默认 nanopub 字段集：`nanopublications, assertions,
  provenance, pubinfo, publication, evidence`
- `nanopublications` / `assertions` 属于语义判断字段，脚本只留 pending +
  生成骨架与补答模板，由 Agent 依据原文补答

## 断言规则与质量检查（判定依据可复现）

详见 `references/assertion-rules.md`。脚本内置 11 项检查（`finalize` 写入
每条 np 的 `checks`）：

- C1 粒度：连接词 ≥ 2 或 > 600 字符 → 过宽警告
- C2 三元组：subject/predicate/object 缺一 → 失败（纯文本断言警告）
- C3 谓词词表：不在受控词表 → 警告
- C4 quote 落地：quote 先按连续子串（仅折叠空白、保留标点）匹配，未命中再按
  去标点归一化匹配；必须在对应 block/表格/图题注原文中找到 → 否则失败
- C5 主体落地：subject 应出现在证据中（代词跳过）→ 否则警告
- C6 来源完整：location + publication(title+year) 缺一 → 警告
- C7 证据类型：type 不在受控词表 → 警告
- C8 最小性：quote > 500 字符 → 警告
- C9 方向：非对称谓词主体=对象 → 失败
- C10 id 唯一：重复 → 失败
- C11 去重：相似度 ≥ 0.9 或包含关系 → 保留首条，移除后续并在
  `uncertainty` 的 `source=quality_report` 汇总条目中留痕；重复不计入失败检查

## 证据与诚实性规则

1. quote 必须逐字来自原文；改写断言文本可以，但改写与原文的对应靠
   C4/C5 保证，检查不过必须修正或降级
2. 因果断言只在原文有因果措辞时使用因果谓词；"相关"不得写成"导致"
3. 原文未报告、无法判断、材料冲突分别写明，不能把"无法判断"写成事实
4. 扫描页没有 OCR 时保留 `low_text_pages` 与 `uncertainty`，不猜文字
5. 表格单元格为空就留空；跨页续表只建立 `continued_from` 关联
6. 示例输出必须标注"示例"，不得冒充正式案例结果
7. `sources` 保留输入 PDF 的 SHA-256，便于复核

## 限制（必须如实告知）

- 断言抽取本身是语义判断，由 Agent 完成；脚本负责结构、切分、
  证据定位、校验与去重，不替代 Agent 的阅读理解
- 回指主语（"This approach"）可能不在 quote 中，需换用原文措辞
- 首页跨栏、复杂版式可能造成局部阅读顺序串栏（见 references/limitations.md）
- 扫描件 OCR 依赖 Tesseract 与语言包；没有时只标记，不产出文字
- 超长 PDF（>200 页）建议 `--max-pages` 限制，或分册处理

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
# 按 case_brief.md 补答 answers.json 后：
python3 "$SKILL_DIR/scripts/contract.py" apply --result /app/output/result.json \
  --patch /app/work/answers.json --case /input/case.json
python3 "$SKILL_DIR/scripts/nanopub.py" finalize --result /app/output/result.json \
  --parses /app/work/parses --case /input/case.json
```

示意输出见 `examples/example-output.json`（已标注为示例）。

## 自检清单

- [ ] `result.json` 能被 `json.load` 解析；`case_id` 与 case.json 一致
- [ ] `output_contract` 字段全部存在且非空（或已写明无法判断）
- [ ] 每条 np 有 assertion.text 与三元组（或注明 text_only）
- [ ] 每条 np 的 evidence quote 能在对应 block/artifact 原文中找到（validate 0 unverified）
- [ ] `checks` 无 fail（有 fail 时 status 不为 success）
- [ ] `status` 与契约字段填充情况一致（无空字段或已在 uncertainty 写明原因）；
  `uncertainty` 包含所有解析警告
- [ ] 没有 `__FILL__`、`TODO` 等占位符；没有把示例写成正式结果

## 文件说明

- `scripts/pdf_structure.py`：PDF 确定性解析器（正文块/章节/表格/图注/公式/参考文献 + page/bbox/block_id；复用自 pdf-structure-evidence skill）
- `scripts/nanopub.py`：句子切分、nanopub 骨架、finalize（编号/检查/去重/聚合）、check、export
- `scripts/contract.py`：契约发现、结果草稿、补丁合并、校验（含 nanopub 专项校验）
- `scripts/run_case.py`：案例入口（解析 + 草稿 + 骨架 + 简报）
- `scripts/query.py`：按页/章节/关键词/block/句子/表格/图检索
- `references/field-dictionary.md`：字段字典（顶层与单条 np 结构）
- `references/assertion-rules.md`：断言粒度/证据最小充分性/质量检查判定依据
- `references/relation-vocabulary.md`：谓词受控词表
- `references/assertion-samples-20.json`：20 条真实断言样例（公开论文，可复用）
- `references/limitations.md`：失败模式与边界
- `references/ab-comparison.md`：公开论文上的 A/B 对照（裸 PyMuPDF vs 本 Skill）
- `references/ab-comparison.json`：v1/v2/v3 本地回放精度对照（分子分母可复核，非官方判分）
- `examples/`：最小示例（标注为示例）
