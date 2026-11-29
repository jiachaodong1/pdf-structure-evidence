# academic-polish-v3：分节语气 + 限定强度守恒 + 逐句记录 + 守恒审计

围绕“学术语言润色”的可复用 Skill：输入段落/章节/稿件（txt、md、tex、docx、
PDF，中英文），一次运行即产出**完整润色文本 + 逐条修改记录 + 术语表 +
preservation_audit 守恒审计 + section_map 分节统计 + 证据**，并导出
`revised.md` / `changes.json` / `terminology.json` / `preservation_audit.json` /
`section_map.json`，并用确定性检查
守住“没改坏”（数字、单位、引用编号、图表指向、限定词强度守恒）与“讲得清”
（每条修改可回查）。

## v3 相对 v2 的关键差异

| 维度 | v2 | v3 |
|------|----|----|
| 契约字段 | baseline 自动填满 | 同 v2，并新增 `preservation_audit`、`section_map` |
| 限定强度 | 只在 checks.conservation 中作为 token 检查 | **编辑前 strength 守卫 + 结果级 strength 检查 + 审计三层计数；跨层即使有记录也判错** |
| 分节语气 | 无 | **识别六节，统计各节限定词/数字密度；不按章节自动改写，绝对化/无数字“显著”进 confirm_items** |
| 守恒证据 | `changes` + `evidence` + conservation 报告 | 增加逐 token 的 `preservation_audit`（8 类，含 status/change_ids） |
| 直译腔/可数性 | 少量冗余/语域规则 | 增加 `In the aspect of`、`more and more`、`amount of studies`、`criteria/phenomena`、缩写展开等 |
| 审计一致性 | 无 | `checks.py audit` 按当前 `revised_text` 现场重算，防止“改文后不更新审计” |
| 测试 | 3 材料 + 可选 5 材料 + 负例 | 3 材料 + 运行时生成 docx/PDF 的 5 材料 + 分节 fixture + 新规则守卫 + 强度/审计负例 |

## 解决什么问题

- 基础 Agent 常见失败：整段重写导致限定词消失（suggest→show）、数字单位被
  顺手改掉、修改无从回查、Results 写成 Discussion。
- 本 Skill 的对策：段落-句子坐标模型 + **规则化最小编辑 baseline** + 结构化
  修改记录 + 双通道复核（writer/baseline 改写，checks.py 审校）+ 分节检查 +
  守恒审计 + 契约驱动交付。
- baseline 只做可解释的安全编辑；需要语义判断的候选写入 `confirm_items`，
  不冒充人工润色。

## 安装与依赖

- Python 3.8+（标准库即可跑 txt/md/docx/tex 路径）
- PDF 输入需要 PyMuPDF（`pip install pymupdf`；评测环境提供 pdf-text-tool）
- 无其他依赖；不联网

## 快速开始

```bash
SKILL_DIR="$(pwd)"
# 1. 一次运行：摄取 + baseline + 完整 result.json + 审计 + 自检 + 导出
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
# 正常输出：status=success, pending_fields=[], validation_ok=true,
#           checks_ok=true, preservation_status=pass

# 2.（可选）预算允许时精修：读 case_brief.md / confirm_items / section_map
python3 "$SKILL_DIR/scripts/query.py" --doc /app/work/docs/<name>.doc.json --list
python3 "$SKILL_DIR/scripts/checks.py" all --work /app/work --answers /app/work/answers.json
python3 "$SKILL_DIR/scripts/contract.py" apply --result /app/output/result.json \
  --patch /app/work/answers.json --case /input/case.json
python3 "$SKILL_DIR/scripts/contract.py" validate --result /app/output/result.json \
  --case /input/case.json --work /app/work
```

## 本地复现测试

测试材料全部公开或合成，随仓库分发在 `tests/`，一条命令跑通全流程（含负例）：

```bash
python3 tests/run_local_test.py
```

覆盖：

- 3 材料：合成英文段落（主谓一致/时态/冠词/术语/冗余，含 23.5%、
  p = 0.03、Fig. 2、Table 1、[12]、hedges）、合成中文摘要（45%、图3、表2）、
  公开 arXiv 摘要（arXiv:2301.11270，语言已合规，用于验证“不该改的不动”）
- 5 材料：上述 3 份 + **运行时生成**的同内容 docx/PDF（不随包分发二进制）
- 分节 fixture：六节结构、分节强度保持、Discussion 绝对化/无数字“显著”
  进入 confirm_items
- 直译腔/可数性 fixture：新规则命中，受保护 token 不动
- 无 output_contract 的降级 case、空输入 failed case（审计 `not_run`）
- 负例：改数字/图表/限定词、整段重写无记录、记录无法回查、编造
  evidence.quote、术语变体残留、**记录在案的 may→prove**、**旧审计与当前
  文本不一致**、审计自报 fail
- 规则守卫：`Fig.2`/`Fig. 2` 允许格式统一，`23.5%→25.3%`、`Fig. 2→Fig. 3`
  被拒绝；`may improve`/`could reduce`/`suggest` 不被改写；引号内缩写不展开

## 文件结构

```
skill/
├── SKILL.md                  # 用途/触发/流程/规则/异常/最小示例
├── README.md                 # 本文件
├── characterization.json     # 失败模式与检查边界
├── GITHUB_URL.txt
├── scripts/
│   ├── run_case.py           # 案例入口（baseline + 契约 + 自检 + 导出）
│   ├── baseline.py           # 确定性规则润色器（含强度/逻辑守卫）
│   ├── section_style.py      # 章节识别与分节语气统计
│   ├── preservation.py       # 守恒审计 preservation_audit
│   ├── document.py           # 摄取与段落-句子坐标模型
│   ├── pdf_structure.py      # PDF 结构化解析
│   ├── checks.py             # 守恒/术语/强度/审计/差异/位置/记录/证据
│   ├── contract.py           # 契约发现/别名映射/组装/合并/导出/校验
│   └── query.py              # 段落/句子/关键词检索
├── references/               # 分节/强度/受保护 token/直译腔/审计/schema/限制/对照/自检映射
├── examples/                 # 最小示例（标注“示例”）
└── tests/                    # 自测 + fixtures（合成文本，不是平台案例）
```

## 适用范围与限制

- 适合：期刊论文、学位论文、基金申请书、审稿回复、学术摘要的逐句润色与校对
  （中英文）。
- 不适合：文学/营销文本；要求改变观点、结论或数据的内容编辑；翻译任务。
- baseline 是规则化最小编辑，不代替人工/模型的语言判断；语义级改进需 Agent
  精修。
- 守恒/强度检查是 token 级确定性核对，不声称语义等价性判定；语义层面靠逐句
  记录 + 第三方复核。
- 分节识别是标题启发式；无标题材料归入 `front_matter`/`unspecified`，不猜测。
- 术语一致性只对术语表覆盖的术语生效；自动检测只识别“全称 (缩写)”显式定义。
- 审计会漏检化学式、上标、补充材料编号等特殊 token；高风险材料需人工复核。

## 维护信息

- 版本：3.0.0（2026-11）
- 规则表在 `scripts/baseline.py`，说明在 `references/baseline-rules.md`；
  分节/强度/审计规则分别在 `references/section-style-rules.md`、
  `references/hedging-strength.md`、`references/preservation-audit.md`
- 修改类型词汇表与守恒规则集中在 `references/`
- 提交前自检：`check_skill_package.py`（文件数 ≤50、单文件 ≤500KB、
  总量 ≤2MB、无 .log/符号链接/__pycache__）
