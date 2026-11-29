# 本地测试记录与复现命令

> 以下为本机实际运行的测试（Python 3.14，WSL，`python3 -B`），
> 结果文件为临时目录，测试结束即删除；示例 answers 明确标注“示例”。

## 1. mock 全流程

```bash
S=/path/to/skill
python3 -B "$S/tests/run_local_test.py"
```

实际输出（2026-11-29）：

```
== mock 全流程 ==
[1/4] run_case：只输出证据与 pending
  status=partial pending=11 证据=25 分组=4
[2/4] query --field 可逐字段读要求与证据
[3/4] 空值模板 apply 后仍 partial（不能留空）
[4/4] 示例模型 answers -> apply/compose/validate 全绿
  ok=True 引用=12 证据=9/9 论断=10 贡献=4 分组=4
== 中文 + GB/T 7714 路径 ==
[zh] run_case（中文材料）
[zh] 中文示例 answers -> apply/compose/validate
  ok=True 引用=3 证据=4/4 中文正文=865 字符
== 契约别名 ==
  ok=True（citation_evidence_map -> claim_ledger，source_trace -> evidence）
== 健壮性 ==
  通过：empty_input, no_contract, missing_library, validate_empty_reports_partial
```

说明：

- mock 材料为合成案例（PageCode 为虚构论文），文献条目为公开元数据；
- 中文路径使用 `tests/fixtures/mock_case_zh/`（合成中文材料 + GB/T 7714），
  验证 CJK 分句、中文 requirements、GB/T 引用编号；
- `examples/example-answers-mock.json` 是模拟模型写作的示例，不是正式案例答案；
- 空值模板 apply 后仍 `partial`，证明“留空不能冒充完成”。

## 2. 公开 arXiv PDF

```bash
python3 -B "$S/tests/run_public_paper_test.py" \
  --pdf /path/to/1706.03762.pdf
```

实际输出（2026-11-29）：

```
[1/4] run_case.py 解析公开 PDF（不得自动写正文）
  status=partial pending=11 bibliography=40 facts=52 groups=3 evidence=80
[2/4] 示例模型 answers -> apply
[3/4] compose.py 导出正文/文献表
[4/4] validate 必须 ok（PDF 元数据缺口只允许 warning）
  ok=True errors=0 warnings=0 evidence=7/7 citations=10
```

说明：

- 公开论文：arXiv:1706.03762（Attention Is All You Need）；
- `tests/fixtures/public_1706_answers.json` 是示例模型写作，仅适配该 PDF 的解析 key；
- 参考文献标题/作者/年份在 v3 增加了句点/引号切分兜底；该 PDF 的 40 条文献
  标题全部可解析，validate 0 warning。其他版式仍可能有元数据缺口，脚本会如实 warning，
  不补造。

## 3. 健壮性场景

| 场景 | 构造 | 实际行为 |
|------|------|----------|
| 空输入 | 空目录 | run_case exit 0；status=partial；证据/文献为 0；validate 返回 ok=false 并列出空字段 |
| 无契约 | case.json 无 output_contract | run_case exit 0；使用标准核心字段；语义字段 pending |
| 缺文献库 | 只有 fact_sheet + case.json | run_case exit 0；bibliography=0；review_flags 标 citations |
| 引用库外 key | 修改 answers 的 citation_keys | validate `claim_citation_unknown` / `unresolved_citation` |
| quote 非逐字 | 改写 evidence quote | validate `quote_not_found` |
| 数字材料外 | 写 99.9% | validate warning `number_not_in_source` |

## 4. 包自检

```bash
python3 -B "$S/tests/check_package.py"
```

检查：扩展名、文件数、单文件/总大小、符号链接、`__pycache__`/`.pyc`/`.log`、
GITHUB_URL 前两行、JSON 解析、Python 语法、本机路径与令牌样式。

## 5. 复现注意

- 使用 `python3 -B` 或设置 `PYTHONDONTWRITEBYTECODE=1`，避免生成 `__pycache__`；
- 测试不联网；公开 PDF 需自备；
- 结果目录为临时目录，不作为正式案例结果提交。
