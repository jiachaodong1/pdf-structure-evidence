# academic-polish-baseline：学术语言润色（确定性 baseline + 逐句记录 + 守恒检查）

围绕“学术语言润色”的可复用 Skill：输入段落/章节/稿件（txt、md、tex、docx、PDF，中英文），
一次运行即产出**完整润色文本 + 逐条修改记录 + 术语表 + 证据**，并用确定性检查守住
“没改坏”（数字、单位、引用编号、图表指向、限定词强度守恒）与“讲得清”（每条修改可回查）。

## v2 相对 v1 的关键差异

| 维度 | v1（官方 66，partial） | v2 |
|------|------------------------|----|
| 契约字段 | `revised_text` / `changes` 等留给 Agent 补答 | `run_case.py` 调用 baseline 自动填满，`status=success` |
| 结果形态 | 草稿 + 补答模板 | 可直接交付的 `result.json` + `revised.md` |
| Agent 角色 | 必须逐字段补答，预算不足即 partial | 可选精修（增量改进，不阻塞交付） |
| 术语表 | case.json 约束 + Agent 补全 | case.json 约束 + 原文“全称 (缩写)”自动检测 + 按文件统一 |
| 证据 | `evidence` 由 Agent 补 | 每条修改自动生成 quote，`validate` 校验落地 |
| 检查 | 守恒/术语/差异/位置/记录 | 增加 `evidence` quote 检查与契约别名视图 |

## 解决什么问题

- 基础 Agent 常见失败：整段重写导致限定词消失（suggest→show）、数字单位被顺手改掉、修改无从回查。
- 本 Skill 的对策：段落-句子坐标模型 + **规则化最小编辑 baseline** + 结构化修改记录 +
  双通道复核（writer/baseline 改写，checks.py 审校）+ 契约驱动交付。
- baseline 只做可解释的安全编辑；需要语义判断的候选写入 `confirm_items`，不冒充人工润色。

## 安装与依赖

- Python 3.8+（标准库即可跑 txt/md/docx/tex 路径）
- PDF 输入需要 PyMuPDF（`pip install pymupdf`；评测环境提供 pdf-text-tool）
- 无其他依赖；不联网

## 快速开始

```bash
SKILL_DIR="$(pwd)"
# 1. 一次运行：摄取 + baseline + 完整 result.json + 自检 + 导出
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
# 正常输出：status=success, pending_fields=[], validation_ok=true, checks_ok=true

# 2.（可选）预算允许时精修：读 case_brief.md / confirm_items，写 answers.json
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
# 可选：5 材料（含 docx/PDF）回归
python3 tests/run_local_test.py --extra-materials-dir /path/to/5-material-input
```

覆盖：

- 合成英文段落（主谓一致/时态/冠词/术语/冗余，含 23.5%、p = 0.03、Fig. 2、Table 1、[12]、hedges）
- 合成中文摘要（口语化/冗余/强度词，含 45%、图3、表2）
- 公开 arXiv 摘要（arXiv:2301.11270，语言已合规，用于验证“不该改的不动”）
- 无 output_contract 的降级 case、空输入 failed case
- 负例：改数字/图表/限定词、整段重写无记录、记录无法回查、编造 evidence.quote、术语变体残留
- 规则守卫：Fig.2/Fig. 2 允许格式统一，23.5%→25.3%、Fig. 2→Fig. 3 被拒绝

## 文件结构

```
skill/
├── SKILL.md                  # 用途/触发/流程/规则/异常/最小示例
├── README.md                 # 本文件
├── characterization.json     # 失败模式与检查边界
├── GITHUB_URL.txt
├── scripts/
│   ├── run_case.py           # 案例入口（baseline + 契约 + 自检 + 导出）
│   ├── baseline.py           # 确定性规则润色器
│   ├── document.py           # 摄取与段落-句子坐标模型
│   ├── pdf_structure.py      # PDF 结构化解析
│   ├── checks.py             # 双通道确定性检查（守恒/术语/差异/位置/记录/证据）
│   ├── contract.py           # 契约发现/别名映射/组装/合并/导出/校验
│   └── query.py              # 段落/句子/关键词检索
├── references/               # 规则清单、类型词汇表、守恒细则、schema、限制、对照
├── examples/                 # 最小示例（标注“示例”）
└── tests/                    # 公开可复现的本地自测（合成 + 公开 arXiv 摘要）
```

## 适用范围与限制

- 适合：期刊论文、学位论文、基金申请书、审稿回复、学术摘要的逐句润色与校对（中英文）。
- 不适合：文学/营销文本；要求改变观点、结论或数据的内容编辑。
- baseline 是规则化最小编辑，不代替人工/模型的语言判断；语义级改进需 Agent 精修。
- 守恒检查是 token 级确定性核对，不声称语义等价性判定；语义层面靠逐句记录 + 第三方复核。
- 术语一致性只对术语表覆盖的术语生效；自动检测只识别“全称 (缩写)”显式定义。

## 维护信息

- 版本：2.0.0（2026-11）
- 规则表在 `scripts/baseline.py`，说明在 `references/baseline-rules.md`；
  修改类型词汇表与守恒规则集中在 `references/`
- 提交前自检：`check_skill_package.py`（文件数 ≤50、单文件 ≤500KB、总量 ≤2MB、无 .log/符号链接）
