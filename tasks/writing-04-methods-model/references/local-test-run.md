# 本地测试记录（model-first v4）

- 日期：2026-11-29
- 环境：Python 3.14.4；PyMuPDF 2.2；Linux（WSL2）
- 定位：本地自测与负例验证，**不是官方评分，也不是正式案例结果**
- 复现命令：

```bash
cd skill
python3 tests/run_local_test.py
# 可选：公开 arXiv PDF（不随包提交）
python3 tests/run_local_test.py --pdf /path/to/arxiv_1706.03762.pdf
```

## 1. 文本 mock（5 个材料）

材料：`paper_methods_excerpt.md`、`config.json`、`train_log.txt`、
`dataset_note.md`、`analyze.py`（后 4 个为合成测试材料；论文节选来自公开
arXiv:1706.03762，仅作本地测试）。

`run_case.py` 观测输出：

| 指标 | 值 |
|------|----|
| 材料数 | 5 |
| 事实 | 88 |
| 参数行 | 25 |
| 数据集 | 1 |
| 对照 | 1 |
| 冲突 | 1（learning_rate） |
| 缺口 | 4（repeats / software_version / baseline_version / code_version） |
| 证据条目 | 56 |
| 语义字段 pending | 6（全部） |
| status | partial（等待模型写作） |

模拟模型 answers（`tests/model_answers.mock.json`，已标注“示例”）走完整流程：

| 指标 | 值 |
|------|----|
| apply | ok；pending_fields=[]；未解析 E 编号=[] |
| methods_checks score | 98（本地启发式） |
| coverage | 98 |
| validate | ok；issue_count=0；pending_fields=[] |
| evidence_checked | 70 |
| evidence_unverified | 0 |
| parameter_rows / issues | 25 / 0 |
| 导出 | `methods.md`、`review_notes.md` |

## 2. 负例（所有都被拦截）

| 负例 | 破坏方式 | 观测结果 |
|------|----------|----------|
| 编造数字 | `batch size of 32` → `batch size of 987654` | `prose_numbers_fabricated`，validate ok=false |
| 静默冲突 | 删除第二个学习率取值与冲突说明 | `conflicts_silent`，validate ok=false |
| 坏 quote | 追加不存在的 evidence quote | `evidence_unverified`，validate ok=false |
| 空字段 | `methods_section=""` | `missing_fields` + `status_success_with_pending` |
| 未解析 E 编号 | answers 引用 `E999` | apply exit 1、`evidence_ids_unresolved: ["E999"]`；validate 报 `evidence_ids_unresolved` |
| 占位符 + 缺要素 | limitations 写 TODO、controls 置空 | `placeholders` 命中；coverage missing=`["controls"]`；limits ok=false |
| 方法章写结果值 | 追加 “achieves 99.9 BLEU” | `results` ok=false（2 处命中） |

## 3. 确定性与中文

- 两次 `run_case.py` 的 `evidence_index` 与 `field_briefs` 完全一致；
- `case.language=zh` 时 `evidence_pack.language=zh`，语义字段仍 pending，
  status=partial；证据包说明为中文。
- 中文模拟 answers（`tests/model_answers.zh.json`，标注示例）走完整流程：
  apply ok、pending=[]、checks score=98、coverage=98、validate ok；导出的
  `methods.md` 含“参数表”“复现清单”等中文标题。

## 4. 契约别名

用 `methods / setup / steps / params / data / controls / repro / limits` 作为
契约字段名重跑 mock：run_case 的 pending 为这些别名；apply 能把规范键映射到别名；
validate ok；export 正常输出 `Methods and Experimental Setup` 与 `Parameter table`。

## 5. 公开 arXiv PDF

- 输入：arXiv:1706.03762（12 页，公开论文；不随 Skill 提交）
- 命令：`python3 scripts/run_case.py --input <pdf-input> --output <out> --work <work> --max-pages 12`
- 观测：材料 1；事实 79；参数 23；数据集 3；对照 12；缺口 14；证据 51；
  全部 51 条 quote 通过 `methods_checks.evidence_report` 回查；PDF 证据带
  page/block_id；语义字段 6 个 pending；validate 因语义字段未写返回
  `missing_fields`（符合预期：PDF 测试只验证摄取与证据，不伪造答案）。
- 运行时间：约 16 秒（本机；含 PDF 解析与表格抽取）。

## 6. 说明

- `methods_checks` 的 score/coverage 是本地启发式，不是官方评分；
- mock 的模型 answers 是**示例**，用于验证 apply/validate 流程，不是平台正式
  案例答案；
- 公开 PDF 只用于本地测试，不复制进 Skill 资源。
