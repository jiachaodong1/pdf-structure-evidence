# 本地真实运行日志（示例输入，不含正式答案）

输入：公开论文 arXiv:2608.17550（16 页，ACM 双栏）
机器：WSL2 / Python 3.14 / PyMuPDF 1.28.5

```bash
python3 scripts/run_case.py --input mock_input --output mock_out2 --work mock_work2
```

首跑结果（确定性抽取，未走人工 apply）：

- `status: success`，`pending_fields: []`
- 解析：421 块、23 章节、5 表格、7 图、23 参考文献
- 笔记：23 条 `section_notes`；`paper_card` 7 个语义槽全部填满
  - 信号句命中 5 槽；`limitations` / `conclusion` 无同名信号句，按“相关章节首句兜底”取值，
    已在 `uncertainty` 标注“需人工复核”；兜底仍是原文逐字句，不生成摘要
- 术语表 21 条；`key_sentences` 194 条，页码与 block_id 齐备

校验：

```bash
python3 scripts/contract.py validate --case mock_input/case.json \
  --result mock_out2/result.json --work mock_work2
```

```json
{
  "ok": true,
  "errors": [],
  "warnings": [],
  "missing_fields": [],
  "empty_fields": [],
  "evidence_unverified": 0
}
```

自测统计（脚本在包外工作目录留存，不进提交包）：

- `paper_card` 槽位填充 7/7；`section_notes` 必填字段 115/115；契约字段 4/4
- evidence 32 条，quote 命中原文 32/32，无悬空锚点；结果内 null 叶子 0

边界降级（本地实测）：

| 输入 | 行为 | 退出码 |
| --- | ---: | ---: |
| 空输入目录 | 写 `status=failed` 部分结果 + brief，uncertainty 写明无材料 | 0 |
| 损坏 / 非 PDF | 逐文件捕获异常，`status=failed`，错误进 uncertainty | 0 |
| 纯文本 / Markdown | 单页正文块兜底解析，warnings 标注粒度下降 | 0 |

说明：这是本地 mock，不是平台正式案例；兜底槽位为测试用原文句，正式案例由平台提供材料后抽取。
客观 A/B 对照见 `references/ab-test.md` 与 `references/runs/run-summary.json`。
