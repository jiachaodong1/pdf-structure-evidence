# 本地真实运行日志（示例输入，不含正式答案）

```text
# PDF 结构化解析 Skill — 本地真实运行日志
# 生成时间：2026-11-29T14:04:31+08:00
# Python: Python 3.14.6
# PyMuPDF: 2.0

# 命令 1：python scripts/run_case.py --input ../work/mock-q --output ../work/exec-out --work ../work/exec-work
{
 "ok": true,
 "case_id": "mock-q-001",
 "status": "partial",
 "pending_fields": [
  "main_contribution",
  "benchmark_name"
 ],
 "documents": 1,
 "result": "../work/exec-out/result.json",
 "brief": "../work/exec-work/case_brief.md",
 "coverage": [
  {
   "path": "/home/jbio/Bio-A/bohrium-zzu/work/mock-q/paper.pdf",
   "pages": 16,
   "tables": 5,
   "figures": 7,
   "references": 23,
   "warnings": []
  }
 ],
 "errors": []
}

# 命令 2：python scripts/contract.py apply --result ../work/exec-out/result.json --patch ../work/exec-answers.json --case ../work/mock-q/case.json
{
 "ok": true,
 "status": "success",
 "pending_fields": []
}

# 命令 3：python scripts/contract.py validate --case ../work/mock-q/case.json --result ../work/exec-out/result.json --work ../work/exec-work
{
 "ok": true,
 "errors": [],
 "warnings": [],
 "missing_fields": [],
 "empty_fields": [],
 "coverage": {
  "documents": 1,
  "pages": 16,
  "tables": 5,
  "figures": 7,
  "references": 23,
  "low_text_pages": []
 }
}
```
