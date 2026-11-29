# 本地测试记录（可复查）

日期：2026-11-29
环境：WSL2，Python 3.14.4，PyMuPDF 2.2（`import fitz` 兼容），PyYAML 可用
平台限制：Skill 只交付 `.md/.json/.py/.txt`；PDF 不进入仓库，测试时从公开 arXiv 下载到工作目录。

## 1. 测试材料

- `tests/mock_case/input/paper_methods_excerpt.md`：arXiv:1706.03762
  （Attention Is All You Need）第 3.1、5.1–5.4、6.1 节公开节选
- `tests/mock_case/input/config.json`：合成训练配置
- `tests/mock_case/input/train_log.txt`：合成日志（含 legacy `lr=0.0007`）
- `tests/mock_case/input/dataset_note.md`：合成数据说明
- `tests/mock_case/input/analyze.py`：合成训练入口（只做文本抽取，不执行）
- `tests/mock_case/answers.json`：模拟 Agent 补答（测试数据，不是正式答案）

## 2. 文本 mock 全流程

```bash
cd skill
python3 tests/run_local_test.py
```

实际输出摘要：

```text
== 1. run_case.py（摄取 + 事实抽取 + 契约草稿）
   materials=5 facts=76 params=25 conflicts=1 gaps=4 status=partial
== 2. methods_checks.py all（正向）
   ok=True score=100 unknown=0 evidence=16
== 3. apply + validate
   ok=True status=success evidence=58 params=25 coverage=100
== 4. export
   methods.md / review_notes.md 已生成
== 5. 负例
   neg_fabricated_number: unknown=2
   neg_silent_conflict: learning_rate [0.0001, 0.0007]
   neg_missing_elements: [controls, limitations]
   neg_bad_quote: 1
   neg_placeholder: 1
== 全部测试通过
```

说明：

- `facts=76` 包含 48 条参数事实（聚合为 25 行参数表）、数据集 1 个、对照 1 条、
  候选步骤 4 条、冲突 1 个、缺口 4 个（repeats / software_version /
  baseline_version / code_version）
- `evidence=58` 是自动证据 + 手工证据合并后的数量，`evidence_unverified=0`
- `coverage=100` 是本地启发式评分，不是官方评分

## 3. PDF 路径测试

从公开 arXiv 下载（不提交仓库）：

```bash
curl -L -o work/pdf/arxiv_1706.03762.pdf https://arxiv.org/pdf/1706.03762
cd skill
python3 tests/run_local_test.py --pdf ../work/pdf/arxiv_1706.03762.pdf
```

实际输出摘要：

```text
pdf_case: materials=5 facts=61 params=23 conflicts=1
```

另用同一 PDF + 合成配置/日志/数据说明跑 12 页：

```bash
python3 scripts/run_case.py --input ../work/pdf-case/input \
  --output /tmp/pdf-out --work /tmp/pdf-work --max-pages 12
```

结果：`materials=5`、`facts=111`、`params=32`、`datasets=3`
（WMT En-De / WMT En-Fr / Penn Treebank）、`controls=12`、`conflicts=1`
（learning_rate 0.0001 vs 0.0007）、`gaps=7`。
耗时约 17–23 s（12 页，含表格抽取；不同机器有波动）；文本 mock 的 `run_case.py` 约 0.46 s，
`methods_checks.py all` 约 0.22 s。

PDF 路径验证点：

- 章节/页码/block_id 进入 `evidence`；`validate` 可回查 quote 与 block_id
- 论文中 base 100k / big 300k、En-De / En-Fr、WSJ 解析设置被识别为不同上下文，
  未误报为冲突
- 只有配置/日志/代码与其它来源的数值差异（learning_rate）被标记冲突

## 4. 负例细节

对 `answers.json` 做单点破坏，直接运行对应检查器：

| 负例 | 命令 | 实际结果 |
|------|------|----------|
| 编造数字（32→64） | `methods_checks.py params` | `ok=False, unknown_count=2` |
| 静默冲突（清空 confirm/uncertainty） | `methods_checks.py params` | `conflicts_uncovered=[learning_rate]` |
| 缺 controls/limitations | `methods_checks.py coverage` | `ok=False, score=80, missing=[controls, limitations]` |
| 证据 quote 不存在 | `methods_checks.py evidence` | `ok=False, unverified_count=1` |
| limitations=TODO | `methods_checks.py placeholders` | `ok=False, hits=1` |

## 5. 与草稿的差异（人工抽查）

- 草稿 `parameters` 25 行，`datasets` 1 个，`confirm_items` 5 条（1 冲突 + 4 缺口）；
  补答后 `validate` 要求正文显式提到冲突，测试答案已写“1e-4 / 7e-4 冲突，待确认”
- 自动抽取把 `4.5 million sentence pairs` 归一为 `4500000` 并保留展示值；
  数据表显示原文写法，不丢单位
- 自动抽取的 `metric=BLEU` 只取配置 eval 字段；论文正文里的 accuracy/perplexity
  作为 `metric` 事实保留，不混入参数表
- 修复记录：
  - `P100 GPUs` 曾被 `\d+ GPUs` 误读为 100 → 加负向前瞻/边界
  - `10−9` 曾被读成 10 → 加 10^-n 规则
  - 论文不同实验的 512/1024、16K/32K 曾被误报冲突 → 冲突判定只看
    配置/日志/代码 vs 其它来源，并用 dataset/model 上下文区分变体

## 6. 平台打包检查

```bash
python3 ~/.claude/skills/bohrium-competition/scripts/check_skill_package.py skill
```

结果见最终提交报告；要求：≤50 文件、单文件 ≤500KB、总量 ≤2MB、无 `.log`/符号链接、
`SKILL.md` frontmatter 有效、`GITHUB_URL.txt` 第一行是 https 链接。

## 7. 未覆盖

- 扫描 PDF / 无文字层 OCR（本机有 Tesseract 才测；本次未构造扫描件）
- 复杂跨页表格、公式结构
- 多语言材料（本次仅英文论文 + 中文说明）
- 真实基础 Agent 模型对照（平台白板负责）
