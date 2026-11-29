# methods-experiment-evidence

把配置、日志、代码、数据说明与论文材料整理成**可执行、可回查**的 Methods & Experimental Setup 章节。

- 结构字段自动填：参数表、数据集表、环境、证据、缺口
- 写作字段由 Agent 完成：正文、实验设置、步骤、对照、复现清单、限制
- 每个数字/参数保留材料来源；冲突不静默处理；缺口进入作者确认项
- 本地确定性复核：数字对账、六要素覆盖、复现清单、限制具体性、证据回查

## 快速开始

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"

# 1) 材料摄取 + 事实抽取 + 契约草稿
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /input --output /app/output --work /app/work

# 2) 读简报与补答模板，写 /app/work/answers.json
sed -n '1,160p' /app/work/case_brief.md

# 3) 复核 → 合并 → 校验 → 导出
python3 "$SKILL_DIR/scripts/methods_checks.py" all \
  --work /app/work --answers /app/work/answers.json
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /app/output/result.json --patch /app/work/answers.json --case /input/case.json
python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /app/output/result.json --case /input/case.json --work /app/work
python3 "$SKILL_DIR/scripts/contract.py" export \
  --result /app/output/result.json --out /app/output
```

运行条件：Python 3.8+；PDF 需要 PyMuPDF；不联网、不安装依赖。

## 输入

- `/input/case.json`：`case_id`、材料清单、`output_contract`
- `/input/task.md`：题面
- 材料：PDF、txt/md/tex、json/yaml/toml/ini、log、py/sh/r、csv/tsv、docx
- 材料可在 case.json 声明，也可直接放在 `/input`

## 输出

- `/app/output/result.json`：契约字段 + `parameters` / `datasets` / `evidence` /
  `confirm_items` / `change_records` / `status` / `uncertainty` / `sources`
- `/app/output/methods.md`：可编辑稿件
- `/app/output/review_notes.md`：确认项、不确定性与修改记录
- `/app/work/facts.json`：事实账本（参数、数据集、对照、步骤、环境、冲突、缺口）
- `/app/work/case_brief.md`、`answers.template.json`：写作简报与补答模板

## 目录

```text
SKILL.md                    使用说明与硬规则
README.md                   本文件
scripts/run_case.py         案例入口
scripts/materials.py        多格式材料摄取
scripts/facts.py            事实/参数/数据集/冲突/缺口抽取
scripts/contract.py         契约草稿、合并、校验、导出
scripts/methods_checks.py   数字/六要素/复现/限制/证据复核
scripts/query.py            facts/material 检索
scripts/pdf_structure.py    PDF 结构化解析（PyMuPDF）
references/                 字段说明、检查清单、边界、对照与测试记录
examples/                   示例输入与示意输出（示例数据）
tests/                      本地自测脚本与 mock 案例
```

## 契约

- 字段名以 `output_contract` 为准，不擅自改名
- 结构字段自动填；写作字段留 `pending_fields`，模板给出字段说明与相关事实 id
- 未找到契约时使用默认字段集（见 `references/output-schema.md`）
- `status`：`success / partial / undetermined / refused / failed`；非 success 必须在
  `uncertainty` 或 `confirm_items` 说明原因

## 参数与证据规则

- 参数行：`{name, value, unit, target, context, status, sources[]}`
- 参数冲突：同一参数在配置/日志/代码与其它来源取值不一致时保留双方，正文显式写冲突
- 证据：`{field, material, locator, quote, page?, block_id?}`；quote 必须能在材料原文找到
- 正文数字必须能在 `facts.json` 或材料中找到；`methods_checks.py params` 会报告未知数字
- 材料没给的写 `not reported` 并进入 `confirm_items`，不猜测

## 本地自测

```bash
python3 tests/run_local_test.py
```

测试覆盖：

1. `run_case.py` 全流程（5 个材料：公开论文节选 + 合成配置/日志/数据说明/脚本）
2. `methods_checks.py all` 正向通过（六要素 100 分）
3. `apply` + `validate` 通过（证据 quote 全部可回查、参数来源齐全）
4. 导出 `methods.md` / `review_notes.md`
5. 负例：编造数字、静默冲突、缺要素、证据 quote 不存在、TODO 占位符

PDF 路径可用公开 arXiv PDF 单独测试，详见 `references/local-test-run.md`。

## 测试材料与公开性

- `tests/mock_case/input/paper_methods_excerpt.md`：arXiv:1706.03762（Attention Is All You Need）
  第 3.1、5.1–5.4、6.1 节短节选，公开可复现
- `config.json`、`train_log.txt`、`dataset_note.md`、`analyze.py`：**合成**测试材料，明确标注
- 示例输出均为本地 mock 运行结果，已标注“示例”，不是正式案例答案
- 仓库不包含私有论文、令牌或运行日志

## 适用边界

- 不做真实训练/评测，不生成实验结果
- 参数抽取为规则/正则 + 配置解析，可能漏检；正文数字需逐条回查
- 冲突判定覆盖配置/日志/代码与其它来源的数值差异；同义参数名/单位换算可能漏检
- PDF 表格与扫描页为尽力抽取；无 OCR 时只标记
- 不联网，URL 材料进入确认项

## 维护

- 新增材料格式：在 `materials.py` 的 `detect_kind` / `ingest_one` 增加分支
- 新增参数同义词：在 `facts.py` 的 `PARAM_SYNONYMS` 增加映射
- 新增契约别名：在 `contract.py` 的 `ALIASES` 增加映射
- 新增检查：在 `methods_checks.py` 增加报告函数，并接入 `all`
- 修改后至少运行 `tests/run_local_test.py` 与
  `check_skill_package.py`
