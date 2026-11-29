# 本地测试记录（v2，可复查）

日期：2026-11-29
环境：WSL2，Python 3.14.4，PyMuPDF 2.2（`import fitz` 兼容），PyYAML 可用
平台限制：Skill 只交付 `.md/.json/.py/.txt`；PDF 不进入仓库，测试时从公开 arXiv
下载到工作目录（arXiv:1706.03762，12 页）。

## 1. 测试材料

- `tests/mock_case/input/paper_methods_excerpt.md`：arXiv:1706.03762
  （Attention Is All You Need）第 3.1、5.1–5.4、6.1 节公开节选
- `tests/mock_case/input/config.json`：合成训练配置
- `tests/mock_case/input/train_log.txt`：合成日志（含 legacy `lr=0.0007`）
- `tests/mock_case/input/dataset_note.md`：合成数据说明
- `tests/mock_case/input/analyze.py`：合成训练入口（只做文本抽取，不执行）
- 公开 PDF：`arxiv_1706.03762.pdf`（不提交；测试时指定路径）

## 2. 无补答全流程

```bash
cd skill
python3 tests/run_local_test.py
```

实际输出摘要：

```text
== 1. run_case.py（确定性 baseline，无需补答）
   materials=5 facts=88 params=25 steps=5 status=success pending=[]
== 2. methods_checks.py all（baseline 直接复核）
   ok=True score=100 unknown=0 evidence=186 limits=6/6
== 3. validate + export（无 Agent 补答）
   ok=True status=success evidence=186 params=25 coverage=100
== 4. 确定性（两次运行核心字段一致）
   identical core fields; methods_chars=4183
== 5. 中文路径（case.language=zh）
   status=success coverage=100
== 6. 负例（单点破坏，检查器应失败）
   neg_fabricated_number: unknown=1
   neg_silent_conflict: learning_rate [0.0001, 0.0007]
   neg_missing_elements: [controls, limitations]
   neg_bad_quote: 1
   neg_placeholder: 1
== 全部测试通过
```

说明：

- `facts=88` 含协议细节（step_time / training_hours / training_days /
  checkpoint_average / length_penalty / max_output_extra），不计入参数表
- `params=25` 行，25/25 带来源；`evidence=186` 条，`evidence_unverified=0`
- `methods_chars=4183`，约 621 词；覆盖数据、模型、训练、评测、对照、冲突、复现、来源
- `coverage=100` 是本地启发式评分，不是官方评分

## 3. 公开 arXiv PDF 路径

```bash
python3 tests/run_local_test.py \
  --pdf /path/to/arxiv_1706.03762.pdf
```

实际输出摘要：

```text
== 7. 公开 arXiv PDF-only 路径
   PDF-only：materials=1 facts=76 params=23 coverage=100
   validate ok=True evidence_unverified=0
```

另用同一 PDF + 合成配置/日志/数据说明/脚本跑 12 页：

```bash
python3 scripts/run_case.py --input <含PDF与合成材料的目录> \
  --output /tmp/pdf-out --work /tmp/pdf-work --max-pages 12
python3 scripts/contract.py validate \
  --result /tmp/pdf-out/result.json --case <case.json> --work /tmp/pdf-work
```

结果：`status=success`、`pending_fields=[]`、`facts=126`、`parameters=31`、
`datasets=3`、`controls=12`、`evidence=239`、`methods_section=4890 字符（约 729 词）`、
`validate ok=true`、`coverage=100`、`evidence_unverified=0`、`parameter_issues=0`。
耗时约 20–30 秒（12 页，含表格抽取）。

PDF 路径验证点：

- 章节/页码/block_id 进入 `evidence`；`validate` 可回查 quote 与 block_id
- 论文中 base 100k / big 300k、En-De / En-Fr、WSJ 解析设置被识别为不同上下文
- 配置声明的主数据集（WMT En-De）优先；PTB 的 hidden_size 1024、beam 21、
  max output +300 不进入正文，只在数据表列出并注明不属于本次配置运行
- 只有配置/日志/代码与其它来源的数值差异（learning_rate）被标记冲突

## 4. 负例细节

对 baseline `result.json` 做单点破坏，直接运行对应检查器：

| 负例 | 命令 | 实际结果 |
|------|------|----------|
| 编造数字（32→64） | `methods_checks.py params` | `ok=False, unknown_count=1` |
| 静默冲突（清空 confirm/uncertainty、压缩正文） | `methods_checks.py params` | `conflicts_uncovered=[learning_rate]` |
| 缺 controls/limitations | `methods_checks.py coverage` | `ok=False, score=80, missing=[controls, limitations]` |
| 证据 quote 不存在 | `methods_checks.py evidence` | `ok=False, unverified_count=1` |
| limitations=TODO | `methods_checks.py placeholders` | `ok=False, hits=1` |

## 5. 与 v1 的同案例差异（人工抽查）

| 项 | v1 run_case | v2 run_case |
|----|-------------|-------------|
| status | partial | success |
| pending | 6 个写作字段 | 0 |
| methods_section | null | 4183 字符 / 约 621 词 |
| coverage | 35 | 100 |
| validate | false（missing 6） | true（missing 0） |
| 证据 | 43 条 | 186 条 |

修复记录：

- `P100 GPUs` 曾被 `\d+ GPUs` 误读为 100 → 加负向前瞻/边界
- `10−9` 曾被读成 10 → 加 10^-n 规则
- `16K tokens` 曾被读成 16 → vocab_size 正则保留 K/M 后缀，parse_value 归一为 16000
- 论文不同实验的 512/1024、16K/32K 曾被误报冲突 → 冲突判定只看
  配置/日志/代码 vs 其它来源，并用 dataset/model 上下文区分变体
- 多数据集论文的 PTB 超参数曾混入翻译方法正文 → 配置声明的主数据集优先
- 数据集缺失字段曾留空 → baseline 统一写 `not reported` + `missing` + confirm_items

## 6. 平台打包检查

```bash
python3 ~/.claude/skills/bohrium-competition/scripts/check_skill_package.py skill
```

要求：≤50 文件、单文件 ≤500KB、总量 ≤2MB、无 `.log`/`__pycache__`/符号链接、
`SKILL.md` frontmatter 有效、`GITHUB_URL.txt` 第一行是 https 链接、第二行路径存在。

本次结果：`ok=true`、33 个文件、总 492,352 bytes、最大单文件 90,673 bytes
（`examples/example-output.json`），无 error/warning。运行测试后需删除
`scripts/__pycache__` 再打包。

## 7. 未覆盖

- 扫描 PDF / 无文字层 OCR（本次未构造扫描件）
- 复杂跨页表格、公式结构
- 真实基础 Agent 模型对照（平台白板负责）
- 字数/文体严格约束下的自动扩写（baseline 只做提示，不凑字数）
