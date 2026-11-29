# 本地对照：v1（补答式）vs v2（确定性 baseline）

**口径声明（重要）**：本文件是**单案例、本地实测**，不是正式 A/B，也不是平台评分。
平台会用固定案例、基础 Agent/白板做官方对照；本文件只证明 v2 的 baseline 在同一输入上
确实把 v1 留 pending 的写作字段一次性填满，并且检查器能拦住常见错误。

## 1. 测试材料

| 材料 | 来源 | 说明 |
|------|------|------|
| `paper_methods_excerpt.md` | 公开 | arXiv:1706.03762（Attention Is All You Need）第 3.1、5.1–5.4、6.1 节短节选 |
| `config.json` | 合成 | 训练配置：batch 32、lr 0.0001、warmup 4000、100k steps、seed 42、8×P100 |
| `train_log.txt` | 合成 | 含正常行与一条 legacy override `lr=0.0007`，用于测试冲突检测 |
| `dataset_note.md` | 合成 | WMT 2014 En-De 名称/版本/规模/BPE/划分/许可/准备命令 |
| `analyze.py` | 合成 | argparse 默认值 + 训练命令；只做文本抽取，不执行 |

材料在 `tests/mock_case/input/` 与 `examples/materials/` 各有一份（后者为示例）。
公开 PDF 路径另测 arXiv:1706.03762（12 页），PDF 本身不进入 Skill 包。

## 2. 同案例实测：run_case 单独运行（无 Agent 补答）

命令（各自 skill 目录）：

```bash
# v1
python3 scripts/run_case.py --input tests/mock_case/input \
  --output /tmp/v1/out --work /tmp/v1/work
python3 scripts/contract.py validate --result /tmp/v1/out/result.json \
  --case tests/mock_case/input/case.json --work /tmp/v1/work

# v2
python3 scripts/run_case.py --input tests/mock_case/input \
  --output /tmp/v2/out --work /tmp/v2/work
python3 scripts/contract.py validate --result /tmp/v2/out/result.json \
  --case tests/mock_case/input/case.json --work /tmp/v2/work
```

实测结果（文本 mock，5 材料）：

| 指标 | v1（补答式） | v2（确定性 baseline） |
|------|--------------|------------------------|
| `status` | `partial` | `success` |
| `pending_fields` | 6 个：methods_section / experimental_setup / steps / controls / reproducibility / limitations | 0 |
| `methods_section` 长度 | 0 字符（null） | 4183 字符 / 约 621 词 |
| 六要素覆盖（本地启发式） | 35 | 100 |
| 参数行 / 有来源 | 25 / 25 | 25 / 25 |
| 证据条数 / 不可回查 | 43 / 0（仅自动参数/数据集/对照） | 186 / 0（含正文/步骤/设置/复现） |
| `validate` | `ok=false`，missing 6 字段 | `ok=true`，missing 0 |
| 冲突处理 | 仅参数表 + confirm_items | 正文“Parameter conflicts”段 + confirm_items + limitations |
| limitations | 空 | 6 条具体失效场景（本地检查 6/6 specific） |

v2 的 186 条证据覆盖 methods_section、experimental_setup、steps、controls、
reproducibility、parameters、datasets；`validate` 全部 quote 回查通过。

## 3. 公开 arXiv PDF 路径（v2）

同一 Skill 在 12 页公开 PDF + 合成配置/日志/数据说明/脚本上运行：

| 指标 | 数值 |
|------|------|
| 材料数 | 5（PDF + config + log + note + code） |
| 抽取事实 | 126 条（参数 58 条，聚合为 31 行；数据集 3 个；对照 12 条） |
| `methods_section` | 4890 字符 / 约 729 词 |
| `steps` | 5 |
| 证据 | 239 条，`evidence_unverified=0` |
| 参数来源 | 31 行，`parameter_issues=0` |
| `validate` | `ok=true`，`status=success`，coverage 100 |
| 耗时 | 约 20–30 秒（12 页，含表格抽取） |

条件一致性检查：base 100k / big 300k 步、0.4 s / 1.0 s、last 5 / last 20 checkpoints
分别带上下文；配置未声明的 Penn Treebank 解析设置（hidden_size 1024、beam 21、
max output +300）不进入正文，只在数据集表列出并注明“不属于本次配置运行”。

纯 PDF（无配置）路径也测过：`status=success`、coverage 100、证据 132 条全部可回查；
多任务论文的上下文会保留在字段中，但正文混排风险需作者确认。

## 4. 负例：检查器是否真的拦住

对 v2 baseline 的 `result.json` 做单点破坏，运行对应检查：

| 负例 | 破坏方式 | 检查器输出 |
|------|----------|------------|
| 编造数字 | 正文 `batch size = 32` → `batch size = 64` | `params.ok=False`，unknown=1 |
| 静默冲突 | 正文改成一句话，清空 confirm_items/uncertainty | `params.conflicts_uncovered=[learning_rate]` |
| 缺要素 | 删除 controls 与 limitations | `coverage.ok=False`，missing=[controls, limitations] |
| 证据编造 | quote 改成材料中不存在的句子 | `evidence.unverified_count=1` |
| 占位符 | limitations = `TODO: ...` | `placeholders.ok=False`，hits=1 |

这些负例是本地构造，不代表官方 judge 的分档；它们证明检查器的**行为边界**。

## 5. v1 → v2 的关键差异（可核验点）

| 维度 | v1 | v2 |
|------|----|----|
| 写作字段 | 留 pending，依赖 Agent 逐字段补答 | baseline 一次性生成，无需补答 |
| 完成状态 | 预算不足时容易 partial | `run_case` 单独运行即 success（契约可映射时） |
| 证据 | 自动参数/数据集/对照为主 | 正文/步骤/设置/复现/对照全覆盖 |
| 冲突 | 参数表 + confirm_items | 正文专段 + confirm_items + limitations |
| 限制条件 | 依赖 Agent 写作 | 由实际缺口/冲突确定性生成 |
| 数据集缺口 | 留空/None | 显式 `not reported` + `missing` + confirm_items |
| 多数据集 | 全部混排 | 配置声明的数据集优先；其它数据集表 + 一句话说明 |
| 语言 | 跟随材料 | case.language 优先；中英双语模板与导出 |
| 回归测试 | 依赖手工 answers.json | 无 answers 即可正向通过；负例仍可拦截 |

## 6. 不可比/未验证部分

- 没有运行真实基础 Agent 模型；“v1 补答式”是本仓库 v1 的实际 `run_case` 行为
- 没有多论文、多领域、多语言的大规模测试；单案例结果不能外推
- coverage 100 是本地规则评分，不是平台评分
- PDF 路径只测了 1 篇公开 arXiv 论文（12 页），扫描件/复杂表格未覆盖
- 正式 A/B、白板与统计口径由平台提供

## 7. 复现方式

```bash
cd skill
python3 tests/run_local_test.py
# 可选：公开 PDF
python3 tests/run_local_test.py --pdf <公开 arXiv PDF 路径>
```

测试记录与命令输出摘要见 `references/local-test-run.md`。
