#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口（v2）：读取 /input/case.json 与材料，直接产出完整结果。

与 v1 的关键差异：
- v1：只生成草稿，revised_text / changes 等留给 Agent 补答 → 预算不足即 partial。
- v2：run_case.py 内部调用 baseline.py 的确定性润色，把契约字段一次性填满，
  写出 status=success 的 /app/output/result.json 与可编辑 revised.md；
  Agent 之后可以精修（apply），也可以直接交付。

流程：
1. 定位 case.json / task.md，发现材料（txt/md/tex/docx/pdf）
2. 摄取为段落-句子坐标模型 → /app/work/docs/*.doc.json
3. 规则化 baseline 润色 → revised_text / changes / terminology_table / evidence
4. 按 output_contract 生成 result.json（所有可识别字段自动填充）
5. 运行 validate 与 checks，写出简报、baseline 报告、导出文件
6. 打印摘要；任何一步失败都保留已写出的部分结果，不抛顶层异常

用法：
  python3 run_case.py --input /input --output /app/output --work /app/work
  python3 run_case.py --input ./mock_input --output ./out --work ./work
"""

import argparse
import json
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import baseline as baseline_mod  # noqa: E402
import checks  # noqa: E402
import contract as contract_mod  # noqa: E402
import document  # noqa: E402

RULES_QUICK = """## 润色规则速查（baseline 已执行；精修时继续遵守）

### 必改（改得对）
- 语法硬错误：主谓一致、时态、冠词、介词、单复数、悬垂修饰、标点、拼写、连字符。
- 搭配与用词：动词-名词搭配、学术用词替换口语词。
- 冗余：重复语义词、空泛强调、冗余名词化。
- 学术语气：去口语化/宣传化/绝对化；中文去“我们做了…的研究”类套话。
- 术语：case.json 给了术语约束就遵循；缩写首次出现写全称（缩写），之后统一。

### 不改（没改坏）——出现偏差按“润色事故”处理
- 数字、数值精度、单位、显著性（p 值）、百分比与区间端点。
- 引用编号（[12]、(Smith et al., 2020)）与图表指向（Fig. 2、Table 1、图3、表2）。
- 限定词强度：may/might/suggest/indicate 不得换成 show/demonstrate/prove；
  中文“可能/提示/表明”不得升格为“证明/证实”。
- 因果与相关：associated with 不得改成 caused by。
- 否定范围、条件句、量词原样保留。
- 不新增材料外事实、数据、引用；不删除原文结论与限定条件。

### 逐句最小编辑（讲得清）
- 以 doc.json 的段落/句子为单元，只改需要改的地方；禁止整段重写。
- 每条修改写一条记录：position{file, paragraph, sentence?} + original + revised +
  type + reason + severity；original 从原文对应位置逐字复制。
- type 使用 references/change-types.md 的词汇表。
- 表格、公式、参考文献块默认原样保留；确需改动时逐条记录。
"""


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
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


def write_brief(path, case_path, case, docs, ingest_errors, result,
                base, vreport, creports, task_text):
    view = contract_mod.canonical_result(result, case)
    lines = ["# 案例运行简报（学术语言润色 v3）", ""]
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
        if len(excerpt) > 2500:
            excerpt = excerpt[:2500] + "\n\n...[完整内容见 /input/task.md]"
        lines.append(excerpt)
        lines.append("")

    lines.append("## 契约字段填充情况")
    lines.append("- 运行状态：`%s`；待补答字段：`%s`"
                 % (result.get("status"), result.get("pending_fields")))
    for k, v in result.items():
        if k in ("case_id", "status", "pending_fields", "uncertainty",
                 "tool_log", "_meta", "_case_constraints"):
            continue
        if v is None or v == "" or v == []:
            lines.append("- `%s`：**待补答**" % k)
        else:
            lines.append("- `%s`：已自动填充（%s）"
                         % (k, type(v).__name__))
    lines.append("")

    stats = (base or {}).get("stats") or {}
    if stats:
        lines.append("## Baseline 结果")
        lines.append("- 修改条数：%d；类型分布：%s"
                     % (stats.get("changes"),
                        json.dumps(stats.get("changes_by_type") or {},
                                   ensure_ascii=False)))
        for d in stats.get("documents") or []:
            lines.append("  - `%s`：%d 段 / %d 条修改"
                         % (d.get("file"), d.get("paragraphs"),
                            d.get("changes")))
        sections = (base or {}).get("section_map") or []
        if sections:
            lines.append("- 识别章节：%s"
                         % " / ".join(sorted({s.get("section") for s in sections})))
        audit = (base or {}).get("preservation_audit") or {}
        if audit:
            lines.append("- 守恒审计：status=%s；受保护 token=%s；限定强度=%s"
                         % (audit.get("status"), audit.get("protected_total"),
                            (audit.get("strength") or {}).get("status")))
        items = (base or {}).get("confirm_items") or []
        if items:
            lines.append("- 需要人工/Agent 判断的候选（confirm_items，共 %d 条）："
                         % len(items))
            for it in items[:5]:
                lines.append("  - `%s` par%s：%s（%s）"
                             % (it.get("file"), it.get("paragraph"),
                                it.get("quote", "")[:60], it.get("reason")))
        lines.append("")

    lines.append("## 精修（可选；baseline 已是完整 success 结果）")
    lines.append("result.json 已经包含完整润色文本与逐条修改记录，可直接交付。"
                 "若预算允许，可按下面步骤精修：")
    lines.append("1. 读 `/app/output/result.json` 与 `/app/work/case_brief.md`，"
                 "只用 `query.py` 定位需要语义判断的句子。")
    lines.append("2. 从 result.json 复制需要调整的字段到 "
                 "`/app/work/answers.json`（只放实际修改的字段）。")
    lines.append("3. 运行 `checks.py all` 复核守恒/术语/差异/位置/证据，再 `apply`。")
    lines.append("4. 重新 `validate`；不要为了“更漂亮”而改动数字/引用/限定词。")
    lines.append("")

    if vreport is not None:
        lines.append("## 自检结果")
        lines.append("- validate：ok=%s，errors=%s，warnings=%s"
                     % (vreport.get("ok"), vreport.get("errors"),
                        len(vreport.get("warnings") or [])))
        lines.append("- checks：ok=%s" % (creports.get("ok")
                                          if creports else None))
        for r in (creports or {}).get("reports", []):
            if not r.get("ok"):
                lines.append("  - `%s` 未通过：%s"
                             % (r.get("check"),
                                json.dumps(r, ensure_ascii=False)[:300]))
        lines.append("")

    lines.append(RULES_QUICK)
    lines.append("## 执行命令（精修后）")
    lines.append("```bash")
    lines.append("python3 \"%s/scripts/checks.py\" all --work /app/work "
                 "--answers /app/work/answers.json" % HERE.parent)
    lines.append("python3 \"%s/scripts/contract.py\" apply --result /app/output/result.json "
                 "--patch /app/work/answers.json --case %s"
                 % (HERE.parent, case_path or "/input/case.json"))
    lines.append("python3 \"%s/scripts/contract.py\" validate --result /app/output/result.json "
                 "--case %s --work /app/work"
                 % (HERE.parent, case_path or "/input/case.json"))
    lines.append("```")
    without = []
    for d in docs:
        fname = Path(d["source"]["path"]).name
        if not any(Path(c["position"].get("file") or "").name == fname
                   for c in (view.get("changes") or [])):
            without.append(fname)
    if without:
        lines.append("")
        lines.append("## 无修改材料")
        lines.append("以下材料未发现可安全自动修正的问题，已原样保留：%s"
                     % without)
    write_text(path, "\n".join(lines) + "\n")


def _fallback_result(case, case_path, docs, error, spec, cpath):
    """baseline 失败时的诚实降级：原文 + 空修改记录 + partial。

    仍走一次 contract.build_result，保证契约字段名齐全；只把 status 降为 partial。
    """
    sections, section_texts = [], {}
    for d in docs:
        fname = Path(d["source"]["path"]).name
        body = "\n\n".join(p.get("text") or ""
                           for p in d.get("paragraphs") or [])
        sections.append("## %s\n\n%s" % (fname, body))
        section_texts[fname] = body
    base = {
        "revised_text": "\n\n".join(sections),
        "revised_sections": section_texts,
        "changes": [],
        "terminology_table": [],
        "preservation_audit": {
            "status": "not_run",
            "note": "baseline 运行失败，未执行守恒审计；不伪造 pass。",
            "entries": [],
            "unrecorded_changes": [],
        },
        "section_map": [],
        "evidence": [],
        "confirm_items": [],
        "style_notes": ["baseline 运行失败，已输出原文作为可编辑底稿，未做润色。"],
        "change_summary": "baseline 运行失败，未做润色。",
        "quality_checks": {},
        "input_stats": {
            "documents": len(docs),
            "paragraphs": sum(d.get("stats", {}).get("paragraphs", 0) for d in docs),
            "sentences": sum(d.get("stats", {}).get("sentences", 0) for d in docs),
            "words": sum(d.get("stats", {}).get("words", 0) for d in docs),
            "language": {Path(d["source"]["path"]).name:
                         d.get("stats", {}).get("language") for d in docs},
        },
        "sources": [{
            "path": d.get("source", {}).get("path"),
            "sha256": d.get("source", {}).get("sha256"),
            "kind": d.get("source", {}).get("kind"),
            "chars": d.get("source", {}).get("chars"),
        } for d in docs],
        "uncertainty": [{"note": "baseline 运行失败：%s" % error}],
    }
    result = contract_mod.build_result(case, case_path, docs, spec, cpath, base)
    contract_mod.set_status(result, case, "partial")
    return result


def main():
    ap = argparse.ArgumentParser(description="润色案例入口 v2：材料 → 完整结果")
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
    case = None
    case_warnings = []
    if case_path and case_path.exists():
        try:
            case = load_json(case_path)
        except Exception as exc:
            case_warnings.append("case.json 解析失败：%s" % exc)
            case = {}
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
    docs = []
    ingest_errors = []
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
    baseline_error = None
    try:
        base = baseline_mod.build_baseline(case, docs)
    except Exception as exc:
        baseline_error = "%s: %s" % (type(exc).__name__, exc)
        base = None

    if base is not None:
        result = contract_mod.build_result(case, case_path, docs, spec, cpath,
                                           base)
    else:
        result = _fallback_result(case, case_path, docs, baseline_error,
                                  spec, cpath)

    if case_warnings or ingest_errors:
        for w in case_warnings:
            result.setdefault("uncertainty", []).append({"note": w})
        for e in ingest_errors:
            result.setdefault("uncertainty", []).append(
                {"note": "摄取失败：%s（%s）" % (e["file"], e["error"])})
    if ingest_errors and not docs:
        contract_mod.set_status(result, case, "failed")

    # 先写盘，保证任何后续步骤失败都有部分结果
    result_path = output_dir / "result.json"
    write_json(result_path, result)

    # 自检：validate + checks
    vreport = None
    creports = None
    try:
        vreport = contract_mod.validate(result, case, docs)
        if not vreport.get("ok") and result.get("status") == "success":
            contract_mod.set_status(result, case, "partial")
            result.setdefault("uncertainty", []).append({
                "note": "validate 发现硬错误，状态降级为 partial：%s"
                        % vreport.get("errors")})
            write_json(result_path, result)
    except Exception as exc:
        result.setdefault("uncertainty", []).append(
            {"note": "validate 运行异常：%s: %s" % (type(exc).__name__, exc)})
        write_json(result_path, result)

    view = contract_mod.canonical_result(result, case)
    try:
        if docs:
            creports = checks.run_all(docs, view)
        else:
            creports = {"ok": False, "reports": []}
    except Exception as exc:
        creports = {"ok": False,
                    "error": "%s: %s" % (type(exc).__name__, exc),
                    "reports": []}

    # 导出可编辑稿与辅助文件（使用契约字段的标准视图）
    revised = view.get("revised_text") or ""
    write_text(output_dir / "revised.md", revised)
    write_json(output_dir / "changes.json", view.get("changes") or [])
    write_json(output_dir / "terminology.json",
               view.get("terminology_table") or [])
    write_json(output_dir / "preservation_audit.json",
               view.get("preservation_audit") or {})
    write_json(output_dir / "section_map.json",
               view.get("section_map") or [])
    write_json(work_dir / "baseline_report.json", {
        "ok": base is not None,
        "error": baseline_error,
        "stats": (base or {}).get("stats") or {},
        "validation": vreport,
        "checks": creports,
        "result": str(result_path),
    })

    # 始终写模板：无 pending 时作为“精修补丁”的起点；有 pending 时逐字段补答。
    template_path = work_dir / "answers.template.json"
    template = contract_mod.build_answer_template(case, result)
    template["_status"] = {
        "pending_fields": result.get("pending_fields") or [],
        "note": ("无待补答字段：baseline 已填满契约。模板仅用于可选精修；"
                 "精修必须逐条写入 changes 并通过 checks.py all。"
                 if not result.get("pending_fields") else
                 "请只补 _field_descriptions 中列出的字段，不要重写已完成字段。"),
    }
    write_json(template_path, template)

    brief_path = work_dir / "case_brief.md"
    try:
        write_brief(brief_path, case_path, case, docs, ingest_errors, result,
                    base or {}, vreport, creports, task_text)
    except Exception as exc:
        write_text(brief_path, "# 案例简报生成失败\n\n%s: %s\n"
                   % (type(exc).__name__, exc))

    index = {
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "materials": [str(f) for f in files],
        "ingest_errors": ingest_errors,
        "brief": str(brief_path),
        "result": str(result_path),
        "revised": str(output_dir / "revised.md"),
        "changes": str(output_dir / "changes.json"),
        "preservation_audit": str(output_dir / "preservation_audit.json"),
        "section_map": str(output_dir / "section_map.json"),
        "baseline_report": str(work_dir / "baseline_report.json"),
    }
    write_json(work_dir / "doc_index.json", index)

    summary = {
        "ok": bool(docs) and not ingest_errors,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": result.get("pending_fields"),
        "documents": len(docs),
        "changes": len(view.get("changes") or []),
        "terminology": len(view.get("terminology_table") or []),
        "sections": len(view.get("section_map") or []),
        "preservation_status": (view.get("preservation_audit") or {}).get(
            "status") if isinstance(view.get("preservation_audit"), dict) else None,
        "confirm_items": len(view.get("confirm_items") or []),
        "baseline_error": baseline_error,
        "validation_ok": (vreport or {}).get("ok"),
        "checks_ok": (creports or {}).get("ok") if creports else None,
        "result": str(result_path),
        "revised": str(output_dir / "revised.md"),
        "brief": str(brief_path),
        "errors": ingest_errors + case_warnings,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    # 只要成功摄取至少一份材料并写出 result.json，就返回 0；
    # 部分材料失败通过 uncertainty 如实说明，不伪装成整体成功。
    return 0 if docs else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        # 兜底：顶层异常不静默；打印堆栈便于平台记录，但返回非 0 由平台判定
        traceback.print_exc()
        sys.exit(1)
