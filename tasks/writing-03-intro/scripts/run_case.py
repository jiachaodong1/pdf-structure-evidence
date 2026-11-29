#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
案例入口：摄取材料 -> 构建写作证据包 -> 生成契约草稿/简报/补答模板。

用法：
  python3 run_case.py --input /input --output /app/output --work /app/work
  python3 run_case.py --input ./mock_case/input --output ./out --work ./work
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import contract as contract_mod  # noqa: E402
import ingest  # noqa: E402
import pack_builder  # noqa: E402


def save_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def brief_text(pack, result, fields, pending, case_path):
    p = pack.get("paper") or {}
    zh = (pack.get("language") or "en") == "zh"
    L = []
    L.append("# 引言与相关工作写作简报\n")
    L.append("> 本文件由 run_case.py 自动生成，只陈述输入材料中的事实；"
             "引用标记与页码可回到 `writing_pack.json` / `parses/` 复核。\n")
    L.append("## 1. 案例\n")
    L.append("- case_id：`%s`" % result.get("case_id"))
    L.append("- case.json：`%s`" % (case_path or "未找到"))
    L.append("- 语言：%s；引用样式：%s；契约字段：%d 个"
             % (pack.get("language"), pack.get("style"), len(fields)))
    if pack.get("task", {}).get("text"):
        task = pack["task"]["text"].strip().replace("\n", " ")
        L.append("- 任务摘录：%s" % task[:600])
    L.append("")

    L.append("## 2. 论文画像（来自材料）\n")
    L.append("- 标题：%s" % (p.get("title") or "**未识别**"))
    L.append("- 作者：%s" % (", ".join(p.get("authors") or []) or "**未识别**"))
    L.append("- 年份 / 来源：%s / %s" % (p.get("year") or "未识别", p.get("venue") or "未识别"))
    L.append("- DOI：%s" % (p.get("doi") or "未识别"))
    if p.get("abstract"):
        L.append("- 摘要（原文，截断）：%s" % p["abstract"][:900])
    L.append("")

    L.append("## 3. 材料清单\n")
    for m in pack.get("materials") or []:
        if m.get("kind") in ("case", "task"):
            continue
        L.append("- `%s`（%s，%s bytes，sha256=%s…）"
                 % (m.get("path"), m.get("kind"), m.get("bytes"),
                    (m.get("sha256") or "")[:12]))
    L.append("")

    L.append("## 4. 契约字段与补答状态\n")
    L.append("| 字段 | 说明 | 状态 | 自动值摘要 |")
    L.append("|------|------|------|------------|")
    pending_names = {x.get("field") for x in pending}
    for f in fields:
        val = result.get(f["name"])
        if isinstance(val, str):
            summary = val[:80].replace("\n", " ")
        elif isinstance(val, list):
            summary = "%d 项" % len(val)
        elif isinstance(val, dict):
            summary = "%d 键" % len(val)
        else:
            summary = str(val)
        L.append("| `%s` | %s | %s | %s |" % (
            f["name"], (f.get("description") or "")[:80],
            "**待补答**" if f["name"] in pending_names else "自动/已填",
            summary))
    L.append("")
    L.append("待补答：%s" % (", ".join(sorted(pending_names)) or "无"))
    L.append("")

    L.append("## 5. 证据库（按类别）\n")
    facts = pack.get("source_facts") or []
    label = pack_builder.KIND_LABEL.get(pack.get("language") or "en",
                                        pack_builder.KIND_LABEL["en"])
    for kind in ("background", "problem", "gap", "contribution", "method",
                 "result", "limitation"):
        items = [f for f in facts if f["kind"] == kind]
        L.append("### %s（%d 条）" % (label.get(kind, kind), len(items)))
        for f in items[:4]:
            loc = "p%s/%s" % (f.get("page"), f.get("block_id"))
            cites = ", ".join(f.get("citation_keys") or [])
            L.append("- `%s` %s%s" % (f["id"], f["text"][:260],
                                      ("（引用：%s）" % cites) if cites else ""))
            L.append("  - 定位：%s；section=%s" % (loc, f.get("section") or ""))
        L.append("")

    L.append("## 6. 文献库与相关工作分组\n")
    for g in pack.get("related_work_groups") or []:
        L.append("### %s（%s）" % (g.get("group"), g.get("source")))
        L.append("- 成员：%s" % ", ".join(g.get("members") or []))
        for d in (g.get("member_details") or [])[:4]:
            L.append("  - `%s` %s (%s, %s)" % (d.get("key"), d.get("title"),
                                                d.get("year"), d.get("venue") or ""))
            if d.get("reported_claims"):
                L.append("    - 原文转述：%s" % d["reported_claims"][0][:220])
                ev = (d.get("evidence") or [{}])[0]
                L.append("    - 定位：p%s/%s" % (ev.get("page"), ev.get("block_id")))
        L.append("")
    cov = pack.get("coverage") or {}
    L.append("- 文献库 %s 条；有原文上下文 %s 条；已分组 %s 条；元数据缺口 %s 条"
             % (cov.get("library_entries"), cov.get("entries_with_context"),
                cov.get("entries_grouped"), len(cov.get("metadata_incomplete") or [])))
    L.append("")

    L.append("## 7. 写作要求（对应评分四项）\n")
    L.append("1. **立得住**：背景从领域脉络与具体技术约束写到未解决问题；"
             "不要“近年来受到广泛关注”式空转。")
    L.append("2. **分得清**：相关工作按问题/方法/数据与评价分组，在同一维度比较取舍；"
             "每组写“做法—结论—适用条件/局限—与本文关系”。")
    L.append("3. **说得实**：空白必须由已引文献的共同限制/未覆盖场景推出；"
             "每条关键论断在 claim_ledger 里有 citation_keys 或 evidence。")
    L.append("4. **对得上**：贡献逐条对应方法/结果/图表锚点；引用只用文献库条目，"
             "元数据（作者/年份/来源）可回查。")
    L.append("")
    L.append("引用写法：正文用 `[@bibkey]`（推荐）或 `[n]`；compose.py 会统一为 %s。"
             % pack.get("style"))
    L.append("")

    L.append("## 8. 下一步命令\n")
    L.append("```bash")
    L.append('SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"')
    L.append('python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work')
    L.append("# 读本简报 + answers.template.json，填写 /app/work/answers.json")
    L.append('python3 "$SKILL_DIR/scripts/contract.py" apply --result /app/output/result.json \\')
    L.append('  --patch /app/work/answers.json --case /input/case.json --work /app/work')
    L.append('python3 "$SKILL_DIR/scripts/compose.py" --result /app/output/result.json \\')
    L.append('  --case /input/case.json --work /app/work --output /app/output')
    L.append('python3 "$SKILL_DIR/scripts/contract.py" validate --result /app/output/result.json \\')
    L.append('  --case /input/case.json --work /app/work --out /app/output/validation.json')
    L.append("```")
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="引言与相关工作写作：摄取 + 证据包 + 契约草稿")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--ocr", default="off", choices=["auto", "off", "never"],
                    help="PDF 扫描页 OCR 模式；默认 off 以节省时间")
    ap.add_argument("--max-pages", type=int, default=0)
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    work_dir = Path(args.work)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    pack = ingest.ingest(input_dir, work_dir, ocr_mode=args.ocr,
                         max_pages=args.max_pages or None)
    pack = pack_builder.build(pack)
    case = pack.get("case") or {}
    case_path = None
    for m in pack.get("materials") or []:
        if m.get("kind") == "case" and m.get("path"):
            case_path = m["path"]
            break
    result, fields, cpath, pending = contract_mod.build_result(case, pack, case_path)
    tpl = contract_mod.build_answer_template(result, fields, pack, pending)

    save_json(work_dir / "writing_pack.json", pack)
    save_json(work_dir / "answers.template.json", tpl)
    save_json(work_dir / "contract_fields.json", fields)
    save_json(work_dir / "parse_index.json", {
        d["doc_id"]: {"kind": d.get("kind"), "path": d.get("path"),
                      "parse_json": d.get("parse_json"),
                      "blocks": len(d.get("blocks") or []),
                      "references": len(d.get("references") or [])}
        for d in (pack.get("docs") or {}).values()})
    (work_dir / "case_brief.md").write_text(
        brief_text(pack, result, fields, pending, cpath), encoding="utf-8")
    save_json(output_dir / "result.json", result)

    summary = {
        "ok": True,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "materials": len([m for m in pack.get("materials") or []
                          if m.get("kind") not in ("case", "task")]),
        "bibliography": len(pack.get("bibliography") or []),
        "source_facts": len(pack.get("source_facts") or []),
        "groups": len(pack.get("related_work_groups") or []),
        "contract_fields": [f["name"] for f in fields],
        "pending_fields": result.get("pending_fields"),
        "warnings": (pack.get("warnings") or [])[:10],
        "work": str(work_dir),
        "output": str(output_dir),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
