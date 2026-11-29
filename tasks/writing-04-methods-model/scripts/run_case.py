#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口（model-first v4）。

流程：
1. 定位 case.json / task.md，发现并摄取材料（PDF / 配置 / 日志 / 代码 / 文本 / 表格）；
2. 抽取参数、数据集、对照、步骤、环境、命令与协议细节，构建 facts.json；
3. 构建 evidence_pack.json / evidence_pack.md：每个语义字段的要求、可用事实、
   可用证据 ID、建议结构、自查清单；
4. 生成 result.json：结构化字段（parameters/datasets/environment/evidence/
   confirm_items）自动填充；六个语义字段保持 pending；
5. 生成 answers.template.json：语义字段留空，等待 Harness 模型真实写作。

本脚本**不生成任何正文句子**。语义字段必须由模型写入 answers.json，然后：
  contract.py apply → methods_checks.py all → contract.py validate → contract.py export

用法：
  python3 run_case.py --input /input --output /app/output --work /app/work
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import materials as materials_mod  # noqa: E402
import facts as facts_mod  # noqa: E402
import contract as contract_mod  # noqa: E402
import evidence_pack as pack_mod  # noqa: E402


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def write_brief(path, pack, result, fields):
    """写出简短的运行简报；详细写作材料在 evidence_pack.md。"""
    lines = ["# 案例运行简报（model-first v4）", ""]
    lines.append("- case_id：`%s`" % result.get("case_id"))
    lines.append("- 语言：`%s`" % pack.get("language"))
    lines.append("- 材料：%d 个" % len(pack.get("materials") or []))
    st = pack.get("stats") or {}
    lines.append("- 事实 %s；参数 %s；数据集 %s；对照 %s；冲突 %s；缺口 %s"
                 % (st.get("facts"), st.get("parameters"), st.get("datasets"),
                    st.get("controls"), st.get("conflicts"), st.get("gaps")))
    lines.append("")
    lines.append("## 待模型写作的语义字段")
    lines.append("")
    for f in fields:
        canon = f.get("canonical")
        if canon not in pack_mod.SEMANTIC_FIELDS:
            continue
        state = "pending（必须写）" if f.get("name") in result.get(
            "pending_fields", []) else "已填"
        lines.append("- `%s`（规范字段 `%s`，类型 %s）：%s" % (
            f.get("name"), canon,
            pack_mod.FIELD_TYPES.get(canon, "string"), state))
    lines.append("")
    lines.append("## 下一步")
    lines.append("")
    lines.append("1. 读 `evidence_pack.md`（写作要求 + 可用事实 + 证据 ID + 冲突/缺口）。")
    lines.append("2. 复制 `answers.template.json` 为 `answers.json`，填写全部语义字段。")
    lines.append("3. 运行：")
    lines.append("")
    lines.append("```bash")
    lines.append('SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"')
    lines.append('python3 "$SKILL_DIR/scripts/contract.py" apply \\')
    lines.append('  --result /app/output/result.json --patch /app/work/answers.json \\')
    lines.append('  --case /input/case.json --work /app/work')
    lines.append('python3 "$SKILL_DIR/scripts/methods_checks.py" all \\')
    lines.append('  --work /app/work --answers /app/output/result.json')
    lines.append('python3 "$SKILL_DIR/scripts/contract.py" validate \\')
    lines.append('  --result /app/output/result.json --case /input/case.json --work /app/work')
    lines.append('python3 "$SKILL_DIR/scripts/contract.py" export \\')
    lines.append('  --result /app/output/result.json --out /app/output')
    lines.append("```")
    lines.append("")
    lines.append("`validate` 返回 `ok: true` 才算完成。硬错误包括：材料外数字、"
                 "静默冲突、坏 quote、语义字段为空、语义字段无证据。")
    lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")


def main():
    ap = argparse.ArgumentParser(description="方法与实验章节写作（model-first v4）")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--max-pages", type=int, default=0)
    args = ap.parse_args()

    input_path = Path(args.input).resolve()
    input_dir = input_path.parent if input_path.is_file() else input_path
    output_dir = Path(args.output)
    work_dir = Path(args.work)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_path if input_path.is_file() else contract_mod.find_case_file(input_dir)
    case, case_error = {}, None
    if case_path:
        try:
            case = load_json(case_path)
        except Exception as exc:
            case_error = "case.json 解析失败：%s: %s" % (type(exc).__name__, exc)
    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.is_file() else ""

    paths, missing, urls, notes = materials_mod.discover_materials(case, input_dir)
    materials, ing_errors = [], []
    for p in paths:
        try:
            m = materials_mod.ingest_one(p, work_dir,
                                         max_pages=args.max_pages or None)
            m["material_json"] = str(materials_mod.write_material(m, work_dir))
            materials.append(m)
        except Exception as exc:
            ing_errors.append({"file": str(p), "error": str(exc)})

    facts = facts_mod.build_facts(materials, work_dir)
    materials_meta = [m["source"] for m in materials]
    fields, _ = contract_mod.contract_fields(case)
    lang = pack_mod.detect_language(case, materials, task_text)

    pack = pack_mod.build_pack(
        case=case, facts=facts, materials=materials, task_text=task_text,
        contract_fields=fields, missing=missing, urls=urls,
        ing_errors=ing_errors, case_path=case_path)
    pack_path = work_dir / "evidence_pack.json"
    save_json(pack_path, pack)
    (work_dir / "evidence_pack.md").write_text(
        pack_mod.render_markdown(pack), encoding="utf-8")

    result, fields = contract_mod.build_result(
        case, work_dir, case_path, materials, facts,
        materials_meta=materials_meta, ing_errors=ing_errors,
        missing=missing, urls=urls, task_text=task_text,
        language=lang, evidence_pack_path=str(pack_path))

    if case_error:
        result["uncertainty"].append(case_error)
        if result.get("status") == "success":
            result["status"] = "partial"
    if not materials:
        result["status"] = "undetermined"
        result["uncertainty"].append("未找到可读取的材料文件；语义字段仍需模型"
                                     "基于题面与缺口写作，但不能编造材料。")
    elif ing_errors and not facts.get("facts"):
        result["status"] = "failed"
        result["uncertainty"].append("所有材料解析失败，未生成事实账本。")
    # status/uncertainty 可能被上面的降级逻辑改写，同步到契约别名
    contract_mod._sync_contract_meta(result, case)

    # 没有任何数据集信息时，数据表放一条 not_reported 记录（不编造名称/来源）
    if not result.get("datasets"):
        result["datasets"] = [{
            "id": "D01",
            "name": "not reported",
            "slug": "not_reported",
            "version": "not reported",
            "scale": "not reported",
            "preprocessing": "not reported",
            "splits": {"status": "not reported"},
            "usage": "not reported",
            "sources": [],
            "missing": ["name", "version", "scale", "preprocessing", "splits",
                        "usage"],
            "status": "not_reported",
        }]

    save_json(output_dir / "result.json", result)
    template = pack_mod.build_answers_template(pack, result)
    save_json(work_dir / "answers.template.json", template)
    write_brief(work_dir / "case_brief.md", pack, result, fields)

    parse_index = []
    for m in materials:
        parse_index.append({
            "name": m["source"]["name"],
            "path": m["source"]["path"],
            "kind": m["source"]["kind"],
            "sha256": m["source"].get("sha256"),
            "chars": m["source"].get("chars"),
            "pages": m["source"].get("pages"),
            "material_json": m.get("material_json"),
            "parse_json": m.get("parse_json"),
            "warnings": m.get("warnings", []),
        })
    save_json(work_dir / "parse_index.json", {
        "case_id": result.get("case_id"),
        "materials": parse_index,
        "missing": missing,
        "urls": urls,
        "ingest_errors": ing_errors,
        "notes": notes,
        "facts_json": str(work_dir / "facts.json"),
        "evidence_pack": str(pack_path),
    })

    print(json.dumps({
        "ok": True,
        "mode": "model-first-v4",
        "case_id": result.get("case_id"),
        "language": lang,
        "materials": len(materials),
        "facts": facts.get("stats", {}),
        "conflicts": len(facts.get("conflicts", [])),
        "gaps": len(facts.get("gaps", [])),
        "semantic_fields_pending": result.get("pending_fields", []),
        "auto_filled_fields": (result.get("_meta", {}) or {}).get(
            "auto_filled_fields", []),
        "evidence_entries": len(pack.get("evidence_index") or {}),
        "status": result.get("status"),
        "note": "语义字段由模型写入 answers.json；run_case.py 不生成正文。",
        "paths": {
            "result": str(output_dir / "result.json"),
            "evidence_pack_json": str(pack_path),
            "evidence_pack_md": str(work_dir / "evidence_pack.md"),
            "answers_template": str(work_dir / "answers.template.json"),
            "brief": str(work_dir / "case_brief.md"),
            "facts": str(work_dir / "facts.json"),
        },
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
