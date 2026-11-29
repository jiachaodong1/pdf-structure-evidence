# PDF 结构化解析 Skill — 本地真实运行日志（v1.1）
# 生成时间：2026-11-29T15:55:37+08:00
# Python: Python 3.14.6
# PyMuPDF: 2.0

# 命令 1：python scripts/run_case.py --input ../work/mock-q --output ../work/v11log-out --work ../work/v11log-work
{
 "ok": true,
 "case_id": "mock-q-001",
 "status": "partial",
 "pending_fields": [
  "main_contribution",
  "benchmark_name"
 ],
 "documents": 1,
 "result": "../work/v11log-out/result.json",
 "brief": "../work/v11log-work/case_brief.md",
 "answers_template": "../work/v11log-work/answers.template.json",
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

# 自动生成补答模板：../work/v11log-work/answers.template.json

# 命令 2：python scripts/contract.py apply --result ../work/v11log-out/result.json --patch ../work/mock-q-out/answers.json --case ../work/mock-q/case.json
{
 "ok": true,
 "status": "success",
 "pending_fields": []
}

# 命令 3：python scripts/contract.py validate --case ../work/mock-q/case.json --result ../work/v11log-out/result.json --work ../work/v11log-work
{
 "ok": true,
 "errors": [],
 "warnings": [],
 "missing_fields": [],
 "empty_fields": [],
 "evidence_unverified": 0,
 "coverage": {
  "documents": 1,
  "pages": 16,
  "tables": 5,
  "figures": 7,
  "references": 23,
  "low_text_pages": []
 }
}
