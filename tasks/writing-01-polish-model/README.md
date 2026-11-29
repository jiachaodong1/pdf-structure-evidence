# academic-polish-model：model-first 学术语言润色

一个可被 Agent 调用的学术润色 Skill：**脚本负责坐标、证据与守恒审计，
模型负责真正的润色正文与逐条修改记录**。

- 输入：txt / md / tex / docx / PDF，中英文，段落/摘要/章节/稿件。
- 输出：完整润色文本 + 逐条修改记录 + 术语表 + 守恒审计 +
  分节统计 + 证据 + 质量检查。
- 核心保障：数字/单位/引用/图表/公式/限定强度不被改坏；每处修改可回查；
  模型自报的审计不被采信，审计由脚本按最终文本现场重算。

## 为什么是 model-first

规则替换能修拼写、a/an、主谓一致，但很难稳定处理：

- 句子信息重心与语序（中式英语、直译腔）；
- 分节语域（Results 客观、Discussion 限定、Abstract 信息密度）；
- 术语在学科里的惯例与全篇一致性；
- 最小编辑与“不改变作者主张强度”的语义判断。

如果脚本直接生成 `revised_text`，结果很容易变成“规则替换拼出来的文本”，
既不像同行写的，也无法证明每一处改动为什么该改。v4 因此把职责分开：

1. `run_case.py` 只做确定性准备：摄取、切段/句、受保护 token、分节统计、
   术语候选、证据包、空模板；
2. **执行模型**读证据包，写 `answers.json`：完整 `revised_text` + 逐条
   `changes`（original/revised/type/reason/position/severity）；
3. `apply` 合并答案，现场重算 `preservation_audit` / `section_map` /
   `evidence` / `quality_checks`；
4. `checks.py all` 与 `validate` 拦截改数字/单位/引用/图表、限定强度跨层、
   整段重写无记录、坏 original、编造 quote。

## 与 v1 / v2 / v3 的关键差异

| 维度 | v1 | v2 | v3 | v4（本 Skill） |
|---|---|---|---|---|
| revised_text 来源 | Agent 补答 | 规则 baseline 自动生成 | 规则 baseline 自动生成 | **执行模型撰写** |
| changes 来源 | Agent 补答 | 规则自动记录 | 规则自动记录 | **执行模型逐条撰写** |
| 证据 | 部分 | 有 | 有 | **evidence pack（逐句原文/坐标/token/分节）** |
| 守恒审计 | 无 | 无 | 有 | **有；apply 现场重算，忽略模型自报** |
| 分节统计 | 无 | 无 | 有 | **有；apply 按改文重算** |
| 检查 | 基础 | 基础 | 8 项 | **9 项（新增 structure）** |
| 单位守恒 | 无 | 部分 | 文档提到但未单独抽取 | **新增 unit 类（数字后单位）** |
| 失败状态 | 预算不足即 partial | baseline 成功即 success | 审计/强度失败降 partial | **未写正文即 partial；自报 success/audit 被忽略** |
| 定位 | 先跑通契约 | 确定性保底 | 确定性 + 审计 | **模型写正文 + 脚本做证据与审计** |

v1/v2/v3 的平台结果以赛事记录为准；本文件不预测、不复述分数。v4 不把
“规则替换的完整文本”当润色结果，目标是让模型在可核验的约束下真正完成
润色。

## 安装与依赖

- Python 3.8+；txt/md/tex/docx/rst 路径只用标准库。
- PDF 输入需要 PyMuPDF（`pip install pymupdf`）。
- 不联网、不安装其他依赖。

评测环境通常安装在 `/skills/weekly-skill`；本地可用：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR" ] || SKILL_DIR="/app/submission"
```

## 快速开始

```bash
# 1) 准备：证据包 + 空模板（status=partial 是预期）
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work

# 2) 读证据，写 /app/work/answers.json（完整 revised_text + 逐条 changes）

# 3) 合并 + 现场重算审计
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json \
  --patch /app/work/answers.json \
  --case /input/case.json --work /app/work

# 4) 9 项确定性检查
python3 "$SKILL_DIR/scripts/checks.py" all \
  --work /app/work --answers /app/output/result.json

# 5) 契约校验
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

`partial` 表示语义字段还没写；不是失败，也不能当 success 交付。

## 证据包

`/app/work/evidence_pack.md` + `/app/work/evidence/<文件名>.md` +
`/app/work/evidence/<文件名>.index.md` + `/app/work/evidence_pack.json` 提供：

- 每个材料的段落/句子坐标（`par<n>`、`par<n>-s<j>`；PDF 带 page/block_id）；
- 每句的受保护 token（数字/单位/引用/图表/限定/因果/否定/条件/量词）；
- 分节统计（词数、限定词密度、数字密度、强度计数）；
- 术语候选（case 约束、显式定义、拼写漂移）；
- 分节语域规则、限定强度三层、修改类型词汇、自查清单；
- 客观形态提示（空格/缩写/括号/重复词，**不是改法**）。

证据包不包含任何润色后的句子。长材料用 `query.py` 按段落读取。

## answers.json

三种提交方式：全文 `revised_text`、分文件 `revised_sections`、逐段
`revised_paragraphs`（适合长文分批）。每条 `changes` 记录：

```json
{
  "id": "c1",
  "position": {"file": "paper.md", "paragraph": 2, "sentence": 1},
  "original": "The results shows",
  "revised": "The results show",
  "type": "agreement",
  "reason": "主语 results 为复数，谓语用 show",
  "severity": "error"
}
```

`original` 必须逐字来自原文；文本有改动时 `changes` 不能为空。
详细协议见 `references/model-first-protocol.md`。

## 检查与审计

- `checks.py all` 9 项：conservation、terminology、strength、audit、
  diffstat、structure、position、record、evidence。
- `preservation_audit`：10 类 token（number/unit/citation/fig_ref/formula/hedge/
  causal/negation/conditional/quantifier）+ 三层强度（weak/moderate/strong）。
- `changed_prohibited`：数字/单位/引用/图表指向被改，有记录也不接受。
- `structure`：段落数与非正文块校验；表格/公式/参考文献必须逐字保留。
- `diffstat`：相似度 <0.7 提示整段重写。
- `validate`：`revised_text` 为空、记录不可回查、坏 quote、强度跨层、
  审计非 pass 都是硬错误。

## 本地复现测试

```bash
cd skill
python3 tests/run_local_test.py
```

覆盖：

- **3 材料**：合成英文段落、合成中文摘要、公开 arXiv 摘要
  （arXiv:2301.11270）。run_case 只出证据包；模拟模型答案（标注示例）
  走 apply/checks/validate 全绿。
- **5 材料**：上述 3 份 + 运行时生成的同内容 docx/PDF（不随包分发二进制），
  用 `revised_paragraphs` 分批提交，验证多格式与段落组装。
- **分节 fixture**：Abstract/Intro/Methods/Results/Discussion/Conclusion
  六节识别；证据包含受保护 token。
- **负例 12 类**：改数字/图表/限定词、重写无记录、坏 original、坏 quote、
  术语残留、记录在案的强度升级、旧审计、删除审计、审计自报 fail、
  数字改动有记录、空 revised_text、模型自报 audit=pass 被 apply 忽略。
- **设计守卫**：不存在 baseline.py；run_case 不导入 baseline；模板明确
  “必须写、不能留空、不能编造”。

测试只依赖 Python 标准库；5 材料的 PDF 生成需要 PyMuPDF，缺库时自动用
第 5 份文本替代并打印说明。

## 文件结构

```
skill/
├── SKILL.md                     # 触发/流程/作答协议/规则/异常/示例
├── README.md                    # 本文件
├── characterization.json        # 失败模式、设计边界、检查映射
├── GITHUB_URL.txt
├── scripts/
│   ├── run_case.py              # 材料 → 证据包 + 空语义模板（不写正文）
│   ├── evidence_pack.py         # 受保护 token / 分节提示 / 术语候选
│   ├── document.py              # 摄取与段落-句子坐标模型
│   ├── pdf_structure.py         # PDF 结构化解析
│   ├── section_style.py         # 章节识别与分节语气统计
│   ├── preservation.py          # 守恒审计
│   ├── checks.py                # 9 项确定性检查
│   ├── contract.py              # 契约/合并/重算/校验/导出
│   └── query.py                 # 段落/句子/关键词检索
├── references/                  # 分节/强度/受保护 token/审计/协议/schema/限制/自检
├── examples/                    # 最小示例（标注“示例”）
└── tests/                       # 自测 + fixtures + 模拟模型答案
```

## 适用范围与限制

- 适合：期刊论文、学位论文、基金申请书、审稿回复、学术摘要的逐句润色
  与校对（中英文）。
- 不适合：文学/营销文本；要求改变观点、结论、数据的内容编辑；翻译任务
  （译文是单独字段，必须真实翻译）。
- 润色质量取决于执行模型的语义判断；脚本不替模型写正文，也不保底生成
  一份“规则替换文本”。
- 守恒/强度检查是 token 级确定性核对，不声称语义等价判定；语义层面靠
  逐条记录 + 第三方复核。
- 分节识别是标题启发式；术语一致性只对术语表覆盖的术语生效；审计会
  漏检化学式、上标、复合单位内部等特殊 token。
- 不预测、不编造平台分数；本地测试只证明流程与拦截能力。

## 维护信息

- 版本：4.0.0（2026-11）
- 设计：model-first；脚本与模型职责分离
- 规则文件：`references/section-register.md`（公开论文观察）、
  `references/hedging-strength.md`、`references/protected-tokens.md`、
  `references/style-rules.md`
- 提交前自检：`python3 tests/run_local_test.py`；文件数/大小/后缀/
  无 `.log`/无符号链接/无 `__pycache__`
