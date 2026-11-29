# 真实运行记录（示例，非官方评分）

以下命令与输出是本地实际运行的**摘要**。测试材料均为公开论文；
完整 `result.json` / `parse.json` / `cases_brief.md` 不随包提交（运行时生成）。

## 1. 负例自检（不依赖 PDF）

```bash
python3 scripts/extract.py --selftest
```

实际结果（节选）：

```json
{
 "ok": true,
 "tests": [
  {"name": "valid_assertion", "ok": true, "keep": true},
  {"name": "fabricated_quote", "ok": true, "keep": false,
   "reasons": ["quote_not_grounded", "subject_missing_from_evidence"]},
  {"name": "missing_subject", "ok": true, "keep": false,
   "reasons": ["subject_missing_from_evidence"]},
  {"name": "predicate_direction", "ok": true, "keep": false,
   "reasons": ["predicate_direction"]},
  {"name": "too_broad", "ok": true, "keep": false, "reasons": ["too_broad"]},
  {"name": "incomplete_triple", "ok": true, "keep": false,
   "reasons": ["incomplete_triple"]},
  {"name": "extract_from_text", "ok": true, "accepted": 2},
  {"name": "duplicate_candidate", "ok": true, "kept": 1, "dropped": 1}
 ]
}
```

8 项全部通过：正例保留，编造 quote / 主体缺失 / 方向错误 / 过宽 /
三元组缺失 / 重复候选均被拦截。

## 2. 公开论文 A（arXiv:2608.17550，16 页）

```bash
python3 scripts/run_case.py \
  --input work/mock-input --output work/mock-output --work work/mock-work \
  --max-claims 16
```

实际摘要：

```json
{
 "ok": true,
 "case_id": "mock-nanopub-001",
 "status": "success",
 "pending_fields": [],
 "documents": 1,
 "nanopublications": 16,
 "assertions": 16,
 "evidence": 16,
 "quality": {"accepted": 16, "rejected": 5,
             "cross_document_duplicates": 0, "gaps": 0},
 "validation": {"ok": true, "errors": [], "warnings": 0,
                "evidence_unverified": 0}
}
```

## 3. 公开论文 B（arXiv:1706.03762，Attention Is All You Need）

实际摘要：

```json
{
 "ok": true,
 "case_id": "local-attn-001",
 "status": "success",
 "pending_fields": [],
 "nanopublications": 11,
 "assertions": 11,
 "evidence": 11,
 "quality": {"accepted": 11, "rejected": 2,
             "cross_document_duplicates": 0, "gaps": 0},
 "validation": {"ok": true, "errors": [], "warnings": 0,
                "evidence_unverified": 0}
}
```

作者由首页启发式补全为 8 位（PDF 元数据无作者），并在 `uncertainty`
标注 `authors_source=front_page_heuristic`。

## 4. 其他场景

| 场景 | 实际结果 |
|------|----------|
| 中文构造样例（1 页） | 4 条断言，0 pending |
| 中文契约字段（断言集/证据/来源/生成信息/来源文献） | 全部自动填充，validate ok |
| 双 PDF 同案 | 27 条断言，validate ok，0 unverified |
| 无 output_contract | 默认六字段，11 条断言，success |
| 输入 PDF 缺失 | `status=failed`，不编造 |
| 无文本层空文档 | 0 条断言，3 条 gap 说明 |

## 5. 复现说明

- 论文 A/B 为公开 arXiv PDF；中文样例是构造的 `parse.json`，不含真实论文内容。
- 以上是本地单机实测，**不是官方评分或正式 Benchmark**；官方固定案例的结果
  以平台实际运行为准。
- 运行耗时（含 PDF 解析与校验）：论文 A ~17.6 s，论文 B ~11.9 s。
