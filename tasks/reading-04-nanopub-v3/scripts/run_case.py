#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口：读取 /input/case.json 与 PDF 材料，生成结构化解析结果草稿。

流程：
1. 定位 case.json / task.md / PDF 材料
2. 解析每个 PDF（文本层、阅读顺序、章节、表格、图注、公式、参考文献）
3. 读取 output_contract，生成 /app/output/result.json 草稿
4. 输出 case_brief.md（给 Agent 的下一步说明）与 parse 索引

Agent 之后只需：依据题面补答内部待补字段，然后用 contract.py apply 合并，
再用 contract.py validate 自检。

用法：
  python run_case.py --input /input --output /app/output --work /app/work
  python run_case.py --input ./case_input --output ./out --work ./work
"""

import argparse
import glob
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pdf_structure  # noqa: E402
import contract as contract_mod  # noqa: E402
import nanopub as nanopub_mod  # noqa: E402

PDF_KEYS = ("input_files", "inputFiles", "files", "materials", "attachments",
            "pdfs", "pdf", "documents", "resources", "data")


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def _collect_pdf_strings(obj, base_dir):
    """从 case.json 中递归收集 PDF 路径。"""
    found = []

    def add(val):
        if not isinstance(val, str):
            return
        low = val.lower()
        if low.endswith(".pdf") or ".pdf" in low:
            p = Path(val)
            if not p.is_absolute():
                p = Path(base_dir) / p
            found.append(p)

    def walk(val, depth=0):
        if depth > 6:
            return
        if isinstance(val, str):
            add(val)
        elif isinstance(val, list):
            for v in val:
                walk(v, depth + 1)
        elif isinstance(val, dict):
            for k, v in val.items():
                if k in PDF_KEYS or isinstance(v, (dict, list)):
                    walk(v, depth + 1)
                elif isinstance(v, str) and v.lower().endswith(".pdf"):
                    add(v)

    walk(obj)
    # 去重
    out = []
    seen = set()
    for p in found:
        key = str(p.resolve()) if p.exists() else str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def discover_pdfs(case, input_dir):
    """优先用 case.json 声明的材料；否则递归扫描输入目录。"""
    pdfs = _collect_pdf_strings(case, input_dir) if case else []
    pdfs = [p for p in pdfs if p.exists()]
    if not pdfs:
        for p in sorted(Path(input_dir).rglob("*.pdf")):
            if any(part in ("work", "output", ".git") for part in p.parts):
                continue
            pdfs.append(p)
    return pdfs


def extract_question_lines(text):
    """从题面中提取可能的问题/编号要求，帮助 Agent 不漏答。"""
    lines = []
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or len(s) > 300:
            continue
        if ("?" in s or "？" in s
                or re.match(r"^(?:[-*]|\d+[\.、)])\s*", s)):
            lines.append(s)
    return lines[:15]


def write_brief(path, case_path, case, docs, parse_paths, result, task_text,
                pending=None, contract_found=True, field_count=0):
    lines = ["# 案例运行简报", ""]
    lines.append("## 输入")
    lines.append("- case.json：`%s`" % case_path)
    lines.append("- 解析文档数：%d" % len(docs))
    for p in parse_paths:
        lines.append("  - `%s`" % p)
    lines.append("")
    if task_text:
        lines.append("## 题面（task.md）")
        lines.append("")
        excerpt = task_text.strip()
        if len(excerpt) > 6000:
            excerpt = excerpt[:6000] + "\n\n...[题面过长，完整内容请直接读取 task.md]"
        lines.append(excerpt)
        lines.append("")
        hints = extract_question_lines(task_text)
        if hints:
            lines.append("### 题面问题线索（可能需要在 answers.json 中回答）")
            for h in hints:
                lines.append("- %s" % h)
            lines.append("")
    lines.append("## 输出契约字段")
    if not contract_found:
        lines.append("")
        lines.append("**注意**：未在 case.json 中发现 `output_contract`，已按默认结构化字段输出。"
                     "请核对 task.md 是否有额外问题或字段要求；有则写入 answers.json 并用 apply 合并。")
    fields = field_count
    lines.append("- 字段数：%s" % fields)
    for key, val in result.items():
        if key in ("case_id", "status", "pending_fields", "evidence", "uncertainty",
                   "sources", "change_log", "_meta"):
            continue
        kind = type(val).__name__
        if val is None or (isinstance(val, (list, dict)) and len(val) == 0):
            lines.append("- `%s`：**待补答**（空）" % key)
        else:
            lines.append("- `%s`：已自动填充（%s）" % (key, kind))
    pending = pending or []
    if pending:
        lines.append("")
        lines.append("## 待补答字段")
        lines.append("以下字段无法只靠版式解析得出，需要 Agent 依据 task.md 与解析结果回答：")
        for p in pending:
            lines.append("- `%s`" % p)
        lines.append("")
        lines.append("已生成补答模板：`/app/work/answers.template.json`（字段已列出）。"
                     "把每个 pending 字段填好（不要留 null），再运行：")
        lines.append("```bash")
        lines.append("python scripts/contract.py apply --result %s --patch answers.json --case %s"
                     % ("<输出 result.json>", case_path))
        lines.append("```")
        if any(p in ("nanopublications", "assertions") for p in pending):
            lines.append("")
            lines.append("### nanopublication 断言填写指引")
            lines.append("1. 骨架已生成：`/app/work/nanopub_template.json`（publication / pubinfo "
                         "已填好，候选句子含拆分提示）。")
            lines.append("2. 规则必读：`references/assertion-rules.md`（拆得细/对得上/追得回/"
                         "读得懂的判定依据）与 `references/relation-vocabulary.md`（谓词受控词表）。")
            lines.append("3. 候选句子检索：")
            lines.append("```bash")
            lines.append("python3 scripts/query.py --parse <parse.json> --sentences --limit 60")
            lines.append("```")
            lines.append("4. 每条断言必须带 evidence（type/quote/page/block_id 或 artifact_id）；"
                         "quote 从对应 block 原文逐字复制。")
            lines.append("5. 合并后必须运行 finalize 与 validate：")
            lines.append("```bash")
            lines.append("python3 scripts/nanopub.py finalize --result <result.json> --parses <work>/parses")
            lines.append("python3 scripts/contract.py validate --result <result.json> --case <case.json> --work <work>")
            lines.append("```")
    lines.append("")
    lines.append("## 解析质量")
    for d in docs:
        cov = d.get("coverage", {})
        lines.append("- `%s`：%s 页，文本页 %s，表格 %s，图 %s，公式 %s，参考文献 %s"
                     % (Path(d.get("source", {}).get("path", "?")).name,
                        cov.get("pages"), cov.get("pages_with_text"),
                        cov.get("tables"), cov.get("figures"), cov.get("formulas"),
                        cov.get("references")))
        for w in (d.get("warnings") or []):
            lines.append("  - 警告：%s" % w)
    lines.append("")
    lines.append("## 下一步")
    lines.append("1. 用 `query.py` 按页/章节/关键词检索 `parse.json`（不要整份读入上下文）。")
    lines.append("2. 把题面要求的答案写入 `/app/work/answers.json`，每条结论带 page + block_id。")
    skill_dir = str(HERE.parent)
    lines.append("3. 合并并校验：")
    lines.append("```bash")
    lines.append("python3 \"%s/scripts/contract.py\" apply "
                 "--result /app/output/result.json --patch /app/work/answers.json "
                 "--case %s" % (skill_dir, case_path or "/input/case.json"))
    lines.append("python3 \"%s/scripts/contract.py\" validate "
                 "--result /app/output/result.json --case %s --work /app/work"
                 % (skill_dir, case_path or "/input/case.json"))
    lines.append("```")
    lines.append("4. 若无法补答：保持 `status=partial`，在 `uncertainty` 写明原因，不要编造。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="案例入口：case.json + PDF → result.json 草稿")
    ap.add_argument("--input", default="/input", help="输入目录（默认 /input）")
    ap.add_argument("--output", default="/app/output", help="输出目录（默认 /app/output）")
    ap.add_argument("--work", default="/app/work", help="工作目录（默认 /app/work）")
    ap.add_argument("--case", default=None, help="case.json 路径（默认自动查找）")
    ap.add_argument("--ocr", choices=["auto", "off"], default="auto")
    ap.add_argument("--max-pages", type=int, default=0)
    args = ap.parse_args()

    input_dir = Path(args.input)
    work_dir = Path(args.work)
    output_dir = Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    parses_dir = work_dir / "parses"
    parses_dir.mkdir(parents=True, exist_ok=True)

    case_path = Path(args.case) if args.case else contract_mod.find_case_file(input_dir)
    case = None
    case_warnings = []
    if case_path and case_path.exists():
        try:
            case = load_json(case_path)
        except Exception as exc:
            case_warnings.append("case.json 解析失败：%s" % exc)
    else:
        case_warnings.append("未找到 case.json；将使用默认结构化字段集")

    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.exists() else ""
    if not task_text:
        for p in sorted(input_dir.glob("*.md")):
            task_text = read_text(p)
            task_path = p
            break

    pdfs = discover_pdfs(case, input_dir)
    docs = []
    parse_paths = []
    parse_errors = []
    for pdf in pdfs:
        try:
            doc, paths = pdf_structure.parse_one(
                str(pdf), str(parses_dir), ocr_mode=args.ocr,
                max_pages=args.max_pages or None)
            docs.append(doc)
            parse_paths.append(paths["parse_json"])
        except Exception as exc:
            parse_errors.append({"input": str(pdf), "error": str(exc)})

    spec, cpath, _ = contract_mod.find_contract(case) if case else (None, None, None)
    try:
        result = contract_mod.build_result(
            case or {}, case_path, docs, spec, cpath,
            default_fields=contract_mod.DEFAULT_NANOPUB_FIELDS)
    except Exception as exc:
        # 异常不崩：落盘 partial result，写明 error_type，返回 0 由下游降级处理。
        # 契约字段以空容器补齐，保证降级结果仍是合规 schema（不写内部 pending）。
        result = {"case_id": (case or {}).get("case_id") or (case or {}).get("caseId"),
                  "status": "undetermined",
                  "uncertainty": [{"note": "契约草稿构建失败：%s" % exc,
                                   "error_type": "build_result_failed"}],
                  "sources": [], "change_log": []}
        for f in contract_mod.contract_fields(spec):
            name = f["name"]
            if name in result or name in ("case_id", "caseId"):
                continue
            std = contract_mod.resolve_field(name)
            if std in ("nanopublications", "assertions", "evidence", "provenance"):
                result[name] = []
            elif std in ("pubinfo", "publication"):
                result[name] = {}
            else:
                result[name] = None
        contract_mod.save_json(output_dir / "result.json", result)
        print(json.dumps({"ok": False, "status": "undetermined",
                          "error_type": "build_result_failed",
                          "error": str(exc)}, ensure_ascii=False, indent=1))
        return 0
    if case_warnings or parse_errors:
        extra = [{"note": w, "error_type": "case_warning"} for w in case_warnings]
        extra += [{"note": "解析失败：%s (%s)" % (e["input"], e["error"]),
                   "error_type": "parse_failed"}
                  for e in parse_errors]
        result.setdefault("uncertainty", [])
        result["uncertainty"].extend(extra)
        if parse_errors and not docs:
            result["status"] = "failed"

    output_result = output_dir / "result.json"
    contract_mod.save_json(output_result, result)

    # pending_fields 属于内部状态：只写入工作目录，不写入 result.json
    pending = contract_mod.pending_of(result, case or {})
    template_path = work_dir / "answers.template.json"
    if pending:
        template = contract_mod.build_answer_template(case or {}, result)
        contract_mod.save_json(template_path, template)

    # nanopub 骨架模板：publication/pubinfo/provenance 已确定，断言留给 Agent
    np_template_path = work_dir / "nanopub_template.json"
    if docs:
        scaffolds = []
        for doc in docs:
            try:
                scaffolds.append(nanopub_mod.scaffold(doc))
            except Exception as exc:
                scaffolds.append({"error": str(exc)})
        contract_mod.save_json(np_template_path, {"documents": scaffolds})

    brief_path = work_dir / "case_brief.md"
    write_brief(brief_path, case_path, case, docs, parse_paths, result, task_text,
                pending=pending, contract_found=bool(spec),
                field_count=len(contract_mod.contract_fields(spec)))

    index = {
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "pdfs": [str(p) for p in pdfs],
        "parses": parse_paths,
        "parse_errors": parse_errors,
        "contract_found": bool(spec),
        "contract_path": cpath,
        "field_count": len(contract_mod.contract_fields(spec)),
        "pending_fields": pending,
        "brief": str(brief_path),
        "result": str(output_result),
        "nanopub_template": str(np_template_path) if docs else None,
    }
    contract_mod.save_json(work_dir / "parse_index.json", index)

    summary = {
        "ok": bool(docs) and not parse_errors,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": pending,
        "documents": len(docs),
        "result": str(output_result),
        "brief": str(brief_path),
        "answers_template": str(template_path) if pending else None,
        "coverage": [{
            "path": d.get("source", {}).get("path"),
            "pages": d.get("coverage", {}).get("pages"),
            "tables": d.get("coverage", {}).get("tables"),
            "figures": d.get("coverage", {}).get("figures"),
            "references": d.get("coverage", {}).get("references"),
            "warnings": d.get("warnings"),
        } for d in docs],
        "errors": parse_errors + case_warnings,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    # 草稿/partial 已落盘即返回 0；失败原因在 status/uncertainty/errors 中，
    # 不由入口用非零退出码抛给判分侧。
    return 0


if __name__ == "__main__":
    sys.exit(main())
