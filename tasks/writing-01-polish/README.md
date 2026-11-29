# academic-polish-evidence：学术语言润色（逐句最小编辑 + 修改记录 + 语义守恒检查）

围绕"学术语言润色"的可复用 Skill：输入段落/章节/稿件（txt、md、docx、tex、PDF，中英文），输出**润色后完整文本 + 逐条修改记录（原文/改文/类型/理由/位置）+ 证据**，并用确定性检查守住"没改坏"（数字、单位、引用编号、图表指向、限定词强度守恒）与"讲得清"（每条修改可回查、可第三方判断）。

## 解决什么问题

- 基础 Agent 常见失败：整段重写导致限定词消失（suggest→show）、数字单位被顺手改掉、修改无从回查。
- 本 Skill 的对策：段落-句子坐标模型 + 逐句最小编辑 + 结构化修改记录 + 双通道复核（writer 改写 / checks.py 审校）+ 契约驱动的结果交付。

## 安装与依赖

- Python 3.8+（标准库即可跑 txt/md/docx/tex 路径）
- PDF 输入需要 PyMuPDF（`pip install pymupdf`；评测环境提供 pdf-text-tool）
- 无其他依赖；不联网

## 快速开始

```bash
SKILL_DIR="$(pwd)"
# 1. 确定性准备（摄取 + 坐标 + 契约草稿 + 简报 + 补答模板）
python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work
# 2. 读 /app/work/case_brief.md，按规则逐句润色，填写 /app/work/answers.json
# 3. 双通道复核
python3 "$SKILL_DIR/scripts/checks.py" all --work /app/work --answers /app/work/answers.json
# 4. 合并与自检
python3 "$SKILL_DIR/scripts/contract.py" apply --result /app/output/result.json \
  --patch /app/work/answers.json --case /input/case.json
python3 "$SKILL_DIR/scripts/contract.py" validate --result /app/output/result.json \
  --case /input/case.json --work /app/work
# 5. 导出可编辑润色稿
python3 "$SKILL_DIR/scripts/contract.py" export --result /app/output/result.json \
  --field revised_text --out /app/output/revised.md
```

## 本地复现测试

测试材料全部公开或合成，随仓库分发在 `tests/`，一条命令跑通全流程（含三个负例）：

```bash
python3 tests/run_local_test.py
```

- 合成英文段落（刻意植入主谓一致/冠词/时态/术语错误，含 23.5%、p = 0.03、Fig. 2、Table 1、hedges）
- 合成中文摘要段落（口语化/冗余/强度词，含 45%、图3、表2）
- 公开 arXiv 摘要（arXiv:2301.11270，`export.arxiv.org/abs/2301.11270` 页面摘要）
- 负例验证：改数字/图表指向/限定词、整段重写无记录、术语变体残留，均被 checks.py 拦截
- docx（pandoc 生成）与 PDF（PyMuPDF 生成）路径的完整 5 材料测试见 `references/ab-comparison.md`；PDF 测试需 `pip install pymupdf`

## 文件结构

```
skill/
├── SKILL.md                  # 用途/触发/流程/规则/异常/最小示例
├── README.md                 # 本文件
├── characterization.json     # 失败模式与检查边界
├── scripts/
│   ├── run_case.py           # 案例入口
│   ├── document.py           # 摄取与段落-句子坐标模型
│   ├── pdf_structure.py      # PDF 结构化解析（沿用 pdf-structure-evidence）
│   ├── checks.py             # 双通道确定性检查（守恒/术语/差异/回查）
│   ├── contract.py           # 契约发现/草稿/合并/导出/校验
│   └── query.py              # 段落/句子/关键词检索
├── references/               # 类型词汇表、守恒细则、schema、限制、A/B 对照
└── examples/                 # 最小示例（标注“示例”）
```

## 适用范围与限制

- 适合：期刊论文、学位论文、基金申请书、审稿回复、学术摘要的逐句润色与校对（中英文）。
- 不适合：文学/营销文本；要求改变观点、结论或数据的内容编辑。
- 润色质量依赖执行 Agent 的语言能力；本 Skill 提供坐标、规则、记录与守恒检查，不代替模型判断。
- 守恒检查是 token 级确定性核对，不声称语义等价性判定；语义层面靠逐句记录 + 第三方复核。

## 维护信息

- 版本：1.0.0（2026-11）
- 修改类型词汇表与守恒规则集中在 `references/`，按学科需要可增补
- 提交前自检：`check_skill_package.py`（文件数 ≤50、单文件 ≤500KB、总量 ≤2MB、无 .log/符号链接）
