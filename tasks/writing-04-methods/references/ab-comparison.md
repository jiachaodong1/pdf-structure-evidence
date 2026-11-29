# 本地对照：基础条件 vs 本 Skill（不是官方 Benchmark）

**口径声明（重要）**：本文件是**单案例、本地实测 + 典型失败模式构造**，不是正式 A/B，
也不是平台评分。平台会用固定案例、基础 Agent/白板做官方对照；本文件只证明“本 Skill 的
确定性检查确实能拦住该类方法章节写作中的常见错误”。

## 1. 测试材料

| 材料 | 来源 | 说明 |
|------|------|------|
| `paper_methods_excerpt.md` | 公开 | arXiv:1706.03762（Attention Is All You Need）第 3.1、5.1–5.4、6.1 节短节选 |
| `config.json` | 合成 | 训练配置：batch 32、lr 0.0001、warmup 4000、100k steps、seed 42、8×P100 |
| `train_log.txt` | 合成 | 含正常行与一条 legacy override `lr=0.0007`，用于测试冲突检测 |
| `dataset_note.md` | 合成 | WMT 2014 En-De 名称/版本/规模/BPE/划分/许可/准备命令 |
| `analyze.py` | 合成 | argparse 默认值 + 训练命令；只做文本抽取，不执行 |

材料在 `tests/mock_case/input/` 与 `examples/materials/` 各有一份（后者为示例）。

## 2. 基础条件的典型失败模式（构造，非真实模型运行）

基础 Agent 在没有本 Skill 时常见：

1. 只看 PDF 正文，不读 config/log/code，参数表缺 batch_size、lr、seed
2. 把论文里的 base 100k 与 big 300k 混成“100k 或 300k”，条件串台
3. 日志里的 legacy `lr=0.0007` 被忽略，或与配置 `1e-4` 冲突时静默选一个
4. 为段落顺畅补出“PyTorch 1.13 / CUDA 11.7”等材料没有的版本
5. 限制条件写成“泛化能力有限”，不给失效场景
6. 证据只给“见论文”，quote 无法回查

上述失败模式在本 Skill 中均有确定性检查对应（见第 4 节）。

## 3. 本 Skill 在 mock 上的实测

命令（在 `skill/` 目录）：

```bash
python3 scripts/run_case.py --input tests/mock_case/input \
  --output /tmp/out --work /tmp/work
python3 scripts/methods_checks.py all --work /tmp/work \
  --answers tests/mock_case/answers.json
python3 scripts/contract.py apply --result /tmp/out/result.json \
  --patch tests/mock_case/answers.json --case tests/mock_case/input/case.json
python3 scripts/contract.py validate --result /tmp/out/result.json \
  --case tests/mock_case/input/case.json --work /tmp/work
```

实测结果：

| 指标 | 数值 |
|------|------|
| 材料数 | 5（2 文本 + 配置 + 日志 + 代码） |
| 抽取事实 | 76 条 |
| 参数行 | 25 行；25/25 带来源 |
| 数据集 | 1 个（WMT 2014 En-De；名称/版本/规模/预处理/三分 split 齐全） |
| 对照 | 1 条（含基线、版本状态、同预算状态、指标、统计状态） |
| 冲突 | 1 个（learning_rate 0.0001 vs 0.0007），正文与 confirm_items 均显式出现 |
| 缺口 | 4 个（repeats / software_version / baseline_version / code_version） |
| 证据 | 58 条全部可回查（`validate.evidence_unverified = 0`） |
| 参数来源 | 25 行全部可回查（`validate.parameter_issues = 0`） |
| 数字对账 | 未知数字 0（`params.unknown_count = 0`） |
| 六要素覆盖 | 100（steps/setup/parameters/datasets/controls/repro/limitations 全存在） |
| 本地耗时 | 文本 mock：run_case 0.46 s，checks 0.22 s；12 页 PDF：约 17–23 s |

## 4. 负例：检查器是否真的拦住

对同一份 `answers.json` 做单点破坏，运行对应检查：

| 负例 | 破坏方式 | 检查器输出 |
|------|----------|------------|
| 编造数字 | `batch size 32` → `batch size 64` | `params.ok=False`，unknown=2（64 不在材料） |
| 静默冲突 | 正文改成一句话，confirm_items/uncertainty 清空 | `params.conflicts_uncovered=[learning_rate]` |
| 缺要素 | 删除 controls 与 limitations | `coverage.score=80`，missing=[controls, limitations] |
| 证据编造 | quote 改成材料中不存在的句子 | `evidence.unverified_count=1` |
| 占位符 | limitations = `TODO: ...` | `placeholders.ok=False` |

这些负例是本地构造，不代表官方 judge 的分档；它们证明检查器的**行为边界**，而不是
证明模型能力。

## 5. 与基础条件的差异（可核验点）

| 维度 | 基础条件典型结果 | 本 Skill |
|------|------------------|----------|
| 参数来源 | 只有正文叙述，无逐行来源 | 25 行参数表，每行 material/locator/quote |
| 材料覆盖 | 仅读论文节选：16/25 参数行有论文来源，9 行依赖 config/log/code/数据说明 | 读取全部材料：25/25 行有来源，且能发现 lr 冲突 |
| 条件串台 | base/big 步数易混 | contexts 区分 model:base / model:big |
| 配置冲突 | 静默选一个或忽略日志 | 保留双方 + confirm_items + 正文说明 |
| 材料缺口 | 不写或猜版本 | 4 个 gap 显式列出，正文写 not reported |
| 证据 | “见论文” | 58 条 quote 全部可回查 |
| 六要素 | 通常缺对照/复现/限制 | 覆盖度 100（本地启发式） |
| 耗时 | 取决于模型多次读取 | 确定性抽取 <1 s（文本）/ 17–23 s（12 页 PDF），写作仍由 Agent 完成 |

## 6. 不可比/未验证部分

- 没有运行真实基础 Agent 模型；“基础条件”是按题面常见失败模式构造的对照
- 没有多论文、多领域、多语言的大规模测试；单案例结果不能外推
- coverage 100 是本地规则评分，不是平台评分
- PDF 路径只测了 1 篇公开 arXiv 论文（12 页），扫描件/复杂表格未覆盖
- 正式 A/B、白板与统计口径由平台提供

## 7. 复现方式

```bash
cd skill
python3 tests/run_local_test.py
# 可选：真实 PDF
python3 scripts/run_case.py --input <含PDF与合成材料的目录> \
  --output /tmp/pdf-out --work /tmp/pdf-work --max-pages 12
```

测试记录与命令输出摘要见 `references/local-test-run.md`。
