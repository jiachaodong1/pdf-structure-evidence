# 本地真实运行日志（示例输入，不含正式答案）

输入：公开论文 arXiv:2608.17550（16 页，ACM 双栏）
机器：WSL2 / Python 3.14 / PyMuPDF 1.28.5

```bash
python3 scripts/run_case.py --input mock_input --output mock_out --work mock_work
```

结果摘要：

- `status: partial`，`pending_fields: ["paper_card"]`
- 解析：424 块、23 章节、5 表格、7 图、23 参考文献
- 笔记：23 条 `section_notes`；`paper_card` 7 个语义槽中 5 个自动填充，
  `key_results` / `limitations` 为空 → 强制 partial + `answers.template.json`
- 空槽候选：`paper_card_candidates.key_results` / `.limitations` 均为空（该论文无同名信号句）

补答（使用论文真实原文）：

- `key_results` ← `p1-b23`：`Results show that even frontier models still struggle to produce high-fidelity executable reconstructions...`
- `limitations` ← `p9-b3`：`...high-fidelity executable reconstruction remains challenging...`（结论中的 remaining challenge，非独立 Limitations 节；已在 notes 中说明）

```bash
python3 scripts/contract.py apply --result mock_out/result.json --patch answers.json --case mock_input/case.json
python3 scripts/contract.py validate --case mock_input/case.json --result mock_out/result.json --work mock_work
```

最终：

```json
{
  "ok": true,
  "status": "success",
  "pending_fields": [],
  "errors": [],
  "warnings": [],
  "evidence_unverified": 0
}
```

说明：这是本地 mock，不是平台正式案例；`key_results`/`limitations` 的补答为测试用真实原文句，正式案例由平台提供。
