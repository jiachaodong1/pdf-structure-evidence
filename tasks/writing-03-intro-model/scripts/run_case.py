#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
案例入口（model-first v3）：
  摄取材料 -> 构建证据包 -> 输出 pending 契约草稿 + 写作简报 + 补答模板。

本脚本不生成任何正文。语义字段全部留空，由 Harness 模型在 answers.json 中写作。

用法：
  python3 run_case.py --input /input --output /app/output --work /app/work
  python3 run_case.py --input ./tests/fixtures/mock_case/input --output ./out --work ./work
"""

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import contract as contract_mod  # noqa: E402
import evidence_pack as ep  # noqa: E402
import ingest  # noqa: E402
import pack_builder  # noqa: E402


def save_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def brief_text(pack, evidence, result, fields, pending, case_path):
    p = pack.get("paper") or {}
    zh = (pack.get("language") or "en") == "zh"
    L = []
    L.append("# 引言与相关工作写作简报（model-first v3）\n")
    L.append("> 本简报只陈述输入材料与证据位置，**不包含正文草稿**。"
             "正文必须由模型在 `answers.json` 中写作。\n")
    L.append("## 1. 案例\n")
    L.append("- case_id：`%s`" % result.get("case_id"))
    L.append("- case.json：`%s`" % (case_path or "未找到"))
    L.append("- 语言 / 引用样式：%s / %s" % (pack.get("language"), pack.get("style")))
    if (pack.get("task") or {}).get("text"):
        task = pack["task"]["text"].strip().replace("\n", " ")
        L.append("- 任务摘录：%s" % task[:500])
    L.append("")

    L.append("## 2. 论文画像（来自材料，未识别处不臆测）\n")
    L.append("- 标题：%s" % (p.get("title") or "**未识别**"))
    L.append("- 作者：%s" % (", ".join(p.get("authors") or []) or "**未识别**"))
    L.append("- 年份 / 来源：%s / %s" % (p.get("year") or "未识别",
                                        p.get("venue") or "未识别"))
    if p.get("abstract"):
        L.append("- 摘要（原文截断）：%s" % p["abstract"][:500])
    L.append("")

    L.append("## 3. 材料与证据统计\n")
    for m in pack.get("materials") or []:
        if m.get("kind") in ("case", "task"):
            continue
        L.append("- `%s`（%s，%s bytes，sha256=%s…）"
                 % (m.get("path"), m.get("kind"), m.get("bytes"),
                    (m.get("sha256") or "")[:12]))
    stats = evidence.get("stats") or {}
    L.append("- 文献库 %s 条；原文事实 %s 条；证据条目 %s 条；分组 %s 个"
             % (stats.get("bibliography"), stats.get("source_facts"),
                stats.get("evidence_items"), stats.get("groups")))
    L.append("")

    L.append("## 4. 契约字段与写作状态\n")
    L.append("| 字段 | 说明 | 状态 |")
    L.append("|------|------|------|")
    pending_names = {x.get("field") for x in pending}
    for f in fields:
        status = ("**待模型写作**" if f["name"] in pending_names else "结构字段/已填")
        std = contract_mod.resolve_standard(f["name"])
        if std in contract_mod.DERIVED_FIELDS:
            status = "由 compose 派生（可留空）"
        L.append("| `%s` | %s | %s |" % (
            f["name"], (f.get("description") or "")[:70], status))
    extra_pending = [x for x in pending if x.get("field") not in
                     [f["name"] for f in fields]]
    if extra_pending:
        L.append("| `%s` | 交付要求的证据链字段 | **待模型写作** |"
                 % "`, `".join(x["field"] for x in extra_pending))
    L.append("")
    L.append("待写字段：%s" % (", ".join(sorted(pending_names)) or "无"))
    L.append("")

    L.append("## 5. 相关工作分组候选（成员来自材料，维度/比较需模型写作）\n")
    for g in evidence.get("groups") or []:
        L.append("- **%s**（来源：%s）" % (g.get("group"), g.get("source")))
        L.append("  - 成员：%s" % ", ".join(g.get("members") or []))
        for d in (g.get("member_details") or [])[:3]:
            claims = (d.get("reported_claims") or [])
            if claims:
                L.append("  - `%s`（%s）原文转述：%s"
                         % (d.get("key"), d.get("year"), claims[0][:220]))
    if not evidence.get("groups"):
        L.append("- 未形成分组候选；模型必须按文献主题自行分组，不得逐篇罗列。")
    L.append("")

    L.append("## 6. 文献库键（正文只能引用这些 key）\n")
    keys = [e.get("bibkey") for e in (pack.get("bibliography") or []) if e.get("bibkey")]
    L.append(", ".join("`%s`" % k for k in keys[:60]) or "（文献库为空）")
    L.append("")

    L.append("## 7. 如何写作（必须执行）\n")
    L.append("1. 读 `evidence_pack.json` 的 `field_guides`，或逐字段查询：")
    L.append("   `python3 \"$SKILL_DIR/scripts/query.py\" --pack /app/work/evidence_pack.json --field introduction`")
    L.append("2. 复制 `answers.skeleton.json` 为 `answers.json`，把每个 `null` 改成真实成稿；")
    L.append("   字段要求与可用证据见 `answers.template.json`。")
    L.append("3. 正文引用用 `[@bibkey]`；只允许第 6 节列出的 key。")
    L.append("4. 每条关键论断写入 `claim_ledger`：有 citation_keys 或逐字 evidence；")
    L.append("   作者判断写 `status=author_judgment`。")
    L.append("5. 运行 apply -> compose -> validate；`validate.json` 的 `ok=true` 才算完成。")
    L.append("")

    L.append("## 8. 硬约束\n")
    L.append("- 不得把 evidence 中的句子直接拼成正文；必须自己组织论证、比较与过渡。")
    L.append("- 不得编造文献、作者、年份、DOI、数字、结果或数据集。")
    L.append("- 不得写材料中没有的事实；材料不足处写 uncertainty 并标 partial。")
    L.append("- 示例与 mock 必须标注“示例”，不得冒充正式案例结果。")
    L.append("")

    L.append("## 9. 命令\n")
    L.append("```bash")
    L.append('SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"')
    L.append('python3 "$SKILL_DIR/scripts/run_case.py" --input /input --output /app/output --work /app/work')
    L.append('# 写 /app/work/answers.json（模型真实写作）')
    L.append('python3 "$SKILL_DIR/scripts/contract.py" apply \\')
    L.append('  --result /app/output/result.json --patch /app/work/answers.json \\')
    L.append('  --case /input/case.json --work /app/work')
    L.append('python3 "$SKILL_DIR/scripts/compose.py" \\')
    L.append('  --result /app/output/result.json --case /input/case.json \\')
    L.append('  --work /app/work --output /app/output')
    L.append('python3 "$SKILL_DIR/scripts/contract.py" validate \\')
    L.append('  --result /app/output/result.json --case /input/case.json \\')
    L.append('  --work /app/work --out /app/output/validation.json')
    L.append("```")
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="引言与相关工作写作：证据包（model-first）")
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

    try:
        pack = ingest.ingest(input_dir, work_dir, ocr_mode=args.ocr,
                             max_pages=args.max_pages or None)
    except Exception as exc:  # 空输入/坏 PDF 不崩：保留可诊断的空包
        pack = {
            "case_id": "unknown", "case": {}, "task": {}, "paper": {},
            "language": "en", "style": "ieee", "materials": [], "docs": {},
            "blocks": [], "bibliography": [], "source_facts": [],
            "related_work_groups": [], "coverage": {},
            "warnings": ["材料摄取失败：%s" % exc],
        }
    try:
        pack = pack_builder.build(pack)
    except Exception as exc:
        pack.setdefault("warnings", []).append("证据抽取失败：%s" % exc)
        pack.setdefault("source_facts", [])
        pack.setdefault("related_work_groups", [])
        pack.setdefault("bibliography", [])

    evidence = ep.build(pack)
    case = pack.get("case") or {}
    case_path = None
    for m in pack.get("materials") or []:
        if m.get("kind") == "case" and m.get("path"):
            case_path = m["path"]
            break
    result, fields, cpath, pending = contract_mod.build_result(
        case, pack, evidence, case_path)
    tpl = ep.build_answers_template(evidence)
    skeleton = ep.build_answers_skeleton(evidence)
    # 标记必写字段：契约语义字段 + 交付要求的证据链字段
    required_stds = set()
    for f in fields:
        std = contract_mod.resolve_standard(f["name"])
        if std and std not in ep.STRUCTURAL_FIELDS:
            required_stds.add(std)
    required_stds.update(contract_mod.MANDATORY_EXTRA)
    for field in ep.SEMANTIC_FIELDS:
        if isinstance(tpl.get(field), dict):
            tpl[field]["_required"] = field in required_stds
    skeleton["_required_fields"] = [f for f in ep.SEMANTIC_FIELDS
                                    if f in required_stds]

    save_json(work_dir / "writing_pack.json", pack)
    save_json(work_dir / "evidence_pack.json", evidence)
    save_json(work_dir / "answers.template.json", tpl)
    save_json(work_dir / "answers.skeleton.json", skeleton)
    save_json(work_dir / "contract_fields.json", fields)
    save_json(work_dir / "parse_index.json", {
        d["doc_id"]: {"kind": d.get("kind"), "path": d.get("path"),
                      "parse_json": d.get("parse_json"),
                      "blocks": len(d.get("blocks") or []),
                      "references": len(d.get("references") or [])}
        for d in (pack.get("docs") or {}).values()})
    (work_dir / "case_brief.md").write_text(
        brief_text(pack, evidence, result, fields, pending, cpath), encoding="utf-8")
    save_json(output_dir / "result.json", result)

    stats = evidence.get("stats") or {}
    summary = {
        "ok": True,
        "mode": "model_first_v3",
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "materials": stats.get("materials"),
        "bibliography": stats.get("bibliography"),
        "source_facts": stats.get("source_facts"),
        "groups": stats.get("groups"),
        "evidence_items": stats.get("evidence_items"),
        "contract_fields": [f["name"] for f in fields],
        "semantic_fields_pending": list(ep.SEMANTIC_FIELDS),
        "pending_fields": result.get("pending_fields"),
        "template": str(work_dir / "answers.template.json"),
        "skeleton": str(work_dir / "answers.skeleton.json"),
        "next_action": "模型必须写 /app/work/answers.json：复制 answers.skeleton.json，"
                       "把 null 改成真实成稿；字段要求/证据用 query.py --field <name> 查看；"
                       "不得留空，不得编造文献/数字/结果。",
        "template_note": "answers.template.json 较大，不要整份读入；用 query --field <name>。",
        "warnings": (pack.get("warnings") or [])[:10],
        "work": str(work_dir),
        "output": str(output_dir),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
