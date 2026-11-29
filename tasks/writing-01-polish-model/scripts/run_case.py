#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口（model-first v4）：材料 → 证据包 + 空语义模板。

与 v3 的关键差异：
- v3：baseline.py 规则自动生成 revised_text/changes，run_case 直接 success。
- v4：run_case **不生成任何润色正文**。它只做：
  1) 摄取 txt/md/tex/docx/PDF，切段落/句子，标受保护 token；
  2) 识别章节，统计分节语气；
  3) 构建 evidence pack（原文坐标 + token + 规则 + 自查清单）；
  4) 填结构字段（sources/input_stats/section_map/terminology_table），
     把 revised_text/changes 等语义字段留空；
  5) 生成 answers.template.json，明确“必须写、不能留空、不能编造”。
- 之后由执行模型写 /app/work/answers.json，再 apply/checks/validate。

用法：
  python3 run_case.py --input /input --output /app/output --work /app/work
"""

import argparse
import datetime
import json
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import checks  # noqa: E402
import contract as contract_mod  # noqa: E402
import document  # noqa: E402
import evidence_pack  # noqa: E402
import section_style  # noqa: E402

STYLE_NOTE = ("model-first v4：脚本只提供原文坐标、受保护 token、分节提示、"
              "术语候选与守恒审计；修订文本与逐条修改记录由执行模型写入 "
              "answers.json，脚本不生成润色正文。")


def load_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def read_text(path):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _pdf_notes(docs):
    notes = []
    for d in docs:
        info = d.get("pdf_info") or {}
        fname = Path(d["source"]["path"]).name
        for w in info.get("warnings") or []:
            notes.append({"note": "PDF %s：%s" % (fname, w)})
        low = info.get("low_text_pages") or []
        if low:
            notes.append({"note": "PDF %s 的第 %s 页文本层较少；"
                                  "无法 OCR 时不猜文字，请人工复核。"
                                  % (fname, low[:10])})
    return notes


def build_brief(path, case_path, case, docs, pack, result, template,
                ingest_errors, task_text):
    lines = ["# 案例运行简报（model-first v4）", ""]
    lines.append("## 状态")
    lines.append("- run_case：`%s`" % result.get("status"))
    lines.append("- 待模型写入的语义字段：`%s`"
                 % result.get("_meta", {}).get("semantic_fields_pending"))
    lines.append("- 契约字段：`%s`"
                 % (result.get("pending_fields") or []))
    lines.append("- 证据包：`/app/work/evidence_pack.md`")
    lines.append("- 作答模板：`/app/work/answers.template.json`")
    lines.append("")
    lines.append("## 输入")
    lines.append("- case.json：`%s`" % case_path)
    lines.append("- 材料数：%d" % len(docs))
    for d in docs:
        s = d.get("source", {})
        st = d.get("stats", {})
        lines.append("  - `%s`（%s）：%d 段 / %d 句 / %d 词 / 语言=%s"
                     % (Path(s.get("path", "?")).name, s.get("kind"),
                        st.get("paragraphs"), st.get("sentences"),
                        st.get("words"), st.get("language")))
    for e in ingest_errors:
        lines.append("  - 摄取失败：%s（%s）" % (e.get("file"), e.get("error")))
    lines.append("")
    constraints = contract_mod._case_constraints(case or {})
    if constraints:
        lines.append("## 案例输入约束")
        for k, v in constraints.items():
            lines.append("- %s：%s" % (k, json.dumps(v, ensure_ascii=False)[:300]))
        lines.append("")
    if task_text:
        lines.append("## 题面（task.md 摘录）")
        excerpt = task_text.strip()
        if len(excerpt) > 2000:
            excerpt = excerpt[:2000] + "\n\n...[完整内容见 /input/task.md]"
        lines.append(excerpt)
        lines.append("")
    lines.append("## 证据摘要")
    audit = result.get("preservation_audit") or {}
    lines.append("- 受保护 token 类别：%s"
                 % json.dumps(sorted((audit.get("classes") or {}).keys()),
                              ensure_ascii=False))
    lines.append("- 原文分节：%s"
                 % " / ".join(sorted({s.get("section") for s in
                                      (result.get("section_map") or [])})))
    lines.append("- 术语候选：%d 条" % len(result.get("terminology_table") or []))
    lines.append("")
    lines.append("## 下一步（必须由模型完成）")
    lines.append("1. 读 `/app/work/evidence_pack.md` 与 `/app/work/evidence/` 下的逐句证据。")
    lines.append("2. 写 `/app/work/answers.json`：revised_text（完整文本，"
                 "或 revised_sections / revised_paragraphs 分批）+ 逐条 changes。")
    lines.append("3. `contract.py apply --result /app/output/result.json "
                 "--patch /app/work/answers.json --case %s --work /app/work`"
                 % case_path)
    lines.append("4. `checks.py all --work /app/work --answers /app/output/result.json`")
    lines.append("5. `contract.py validate --result /app/output/result.json "
                 "--case %s --work /app/work`" % case_path)
    lines.append("")
    lines.append("## 禁止")
    lines.append("- 不能把规则替换/模板批量生成的文本当作 revised_text。")
    lines.append("- 不能改数字/单位/引用/图表指向/限定强度。")
    lines.append("- 不能编造 original/quote；不能整段重写。")
    lines.append("- 不能自报 preservation_audit=pass（apply 会现场重算并忽略）。")
    write_text(path, "\n".join(lines) + "\n")


def _fallback(case, case_path, docs, error, spec, cpath):
    """摄取失败时的诚实降级：原文 + partial，不伪造审计。"""
    body = "\n\n".join(
        "## %s\n\n%s" % (Path(d["source"]["path"]).name,
                         "\n\n".join(p.get("text") or ""
                                     for p in d.get("paragraphs") or []))
        for d in docs)
    seed = {
        "revised_text": "",
        "changes": [],
        "terminology_table": [],
        "preservation_audit": {"status": "not_run", "entries": [],
                               "note": "run_case 准备阶段失败，未运行审计。"},
        "section_map": [],
        "evidence": [],
        "style_notes": [STYLE_NOTE],
        "confirm_items": [],
        "change_summary": "",
        "quality_checks": {},
        "uncertainty": [{"note": "run_case 准备阶段失败：%s" % error}],
    }
    result = contract_mod.build_result(case, case_path, docs, spec, cpath, seed)
    contract_mod.set_status(result, case, "partial" if docs else "failed")
    return result


def main():
    ap = argparse.ArgumentParser(description="润色案例入口 v4：材料 → 证据包（不写正文）")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--case", default=None)
    args = ap.parse_args()

    input_dir = Path(args.input)
    work_dir = Path(args.work)
    output_dir = Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = Path(args.case) if args.case else contract_mod.find_case_file(input_dir)
    case, case_warnings = {}, []
    if case_path and case_path.exists():
        try:
            case = load_json(case_path)
        except Exception as exc:
            case_warnings.append("case.json 解析失败：%s" % exc)
    else:
        case_warnings.append("未找到 case.json；将使用默认润色字段集")
        case = {}

    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.exists() else ""
    if not task_text:
        for p in sorted(input_dir.glob("*.md")):
            task_text = read_text(p)
            task_path = p
            break

    try:
        files = document.discover_materials(case, input_dir)
    except Exception as exc:
        files = []
        case_warnings.append("输入目录无法读取：%s: %s"
                             % (type(exc).__name__, exc))
    try:
        issues = document.material_issues(case, input_dir)
    except Exception:
        issues = {"missing": [], "unsupported": []}
    for m in issues.get("missing", []):
        case_warnings.append("case.json 声明但未找到材料：%s" % m)
    for u in issues.get("unsupported", []):
        case_warnings.append("材料类型未支持（未摄取）：%s" % u)

    docs, ingest_errors = [], []
    for f in files:
        try:
            doc = document.ingest_one(f, work_dir)
            out = work_dir / "docs" / (Path(f).stem + Path(f).suffix + ".doc.json")
            out.parent.mkdir(parents=True, exist_ok=True)
            write_json(out, doc)
            docs.append(doc)
        except Exception as exc:
            ingest_errors.append({"file": str(f), "error": str(exc)})

    spec, cpath, _ = contract_mod.find_contract(case)
    try:
        section_map = section_style.build_section_map(docs)
        terms, term_notes = evidence_pack.build_terminology_candidates(case, docs)
        constraints = contract_mod._case_constraints(case)
        pack = evidence_pack.build_evidence_pack(
            case, case_path, docs, spec, cpath, task_text, constraints)
        pack["terminology_notes"] = list(pack.get("terminology_notes") or []) \
            + term_notes
        paths = evidence_pack.write_evidence_pack(work_dir, pack)
    except Exception as exc:
        pack, paths, terms, section_map = {}, {}, [], []
        case_warnings.append("证据包构建失败：%s: %s" % (type(exc).__name__, exc))

    uncertainty = [{"note": w} for w in case_warnings]
    uncertainty.extend({"note": "摄取失败：%s（%s）" % (e.get("file"),
                                                    e.get("error"))}
                       for e in ingest_errors)
    uncertainty.extend(_pdf_notes(docs))
    seed = {
        "sources": contract_mod.derive_value("sources", docs, case),
        "input_stats": contract_mod.derive_value("input_stats", docs, case),
        "section_map": section_map,
        "terminology_table": terms,
        "style_notes": [STYLE_NOTE],
        "confirm_items": [],
        "preservation_audit": {
            "status": "not_run",
            "method": "checks.extract_protected + section_style.strength_counts",
            "note": "尚未收到模型修订文本；run_case 只输出原文 token 清单。",
            "protected_inventory": (pack or {}).get("protected_inventory") or {},
            "entries": [],
            "unrecorded_changes": [],
        },
        "evidence": [],
        "quality_checks": {},
        "change_summary": "",
        "revised_text": "",
        "changes": [],
        "uncertainty": uncertainty,
    }
    try:
        result = contract_mod.build_result(case, case_path, docs, spec, cpath, seed)
    except Exception as exc:
        result = _fallback(case, case_path, docs,
                           "%s: %s" % (type(exc).__name__, exc), spec, cpath)

    if ingest_errors and not docs:
        contract_mod.set_status(result, case, "failed")

    result_path = output_dir / "result.json"
    write_json(result_path, result)

    # 作答模板（语义字段留空 + 规则 + 示例）
    template_path = work_dir / "answers.template.json"
    template = contract_mod.build_answer_template(
        case, result, (paths or {}).get("pack_md"))
    write_json(template_path, template)

    # 结构字段的独立导出（供复核；不是最终改文）
    write_json(work_dir / "section_map_original.json", section_map)
    write_json(work_dir / "terminology_candidates.json", terms)

    brief_path = work_dir / "case_brief.md"
    try:
        build_brief(brief_path, case_path, case, docs, pack, result, template,
                    ingest_errors, task_text)
    except Exception as exc:
        write_text(brief_path, "# 简报生成失败\n\n%s: %s\n"
                   % (type(exc).__name__, exc))

    index = {
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "materials": [str(f) for f in files],
        "ingest_errors": ingest_errors,
        "evidence_pack": (paths or {}).get("pack_json"),
        "evidence_pack_md": (paths or {}).get("pack_md"),
        "evidence_dir": (paths or {}).get("evidence_dir"),
        "answers_template": str(template_path),
        "brief": str(brief_path),
        "result": str(result_path),
    }
    write_json(work_dir / "doc_index.json", index)

    audit = result.get("preservation_audit") or {}
    protected_total = 0
    for items in (audit.get("protected_inventory") or {}).values():
        protected_total += sum(x.get("count", 0) for x in items)
    summary = {
        "ok": bool(docs) and not ingest_errors,
        "design": "model-first",
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": result.get("pending_fields"),
        "semantic_fields_pending": (result.get("_meta") or {}).get(
            "semantic_fields_pending"),
        "documents": len(docs),
        "changes": 0,
        "terminology_candidates": len(terms),
        "sections": len(section_map),
        "protected_total": protected_total,
        "audit_status": audit.get("status"),
        "evidence_pack": (paths or {}).get("pack_json"),
        "answers_template": str(template_path),
        "result": str(result_path),
        "brief": str(brief_path),
        "errors": ingest_errors + case_warnings,
        "next": "模型写 /app/work/answers.json 后运行 contract.py apply → "
                "checks.py all → contract.py validate",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if docs else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
