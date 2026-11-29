#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口（v2）：读取 /input/case.json + 材料，确定性生成完整 baseline。

流程：
1. 定位 case.json / task.md；
2. 发现并摄取材料（PDF / 配置 / 日志 / 代码 / 文本 / 表格）；
3. 抽取参数、数据集、对照、步骤、环境、命令，构建 facts.json；
4. 读取 output_contract，用 baseline.py 生成 Methods & Experiments 全部可确定字段；
5. 写出 result.json、methods.md、review_notes.md、case_brief.md、
   answers.template.json（只有未知契约字段需要补答）。

Agent 之后（可选精修）：methods_checks.py all → contract.py apply →
contract.py validate → contract.py export。baseline 本身可直接通过 validate。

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


def _param_preview(rows, limit=25):
    if not rows:
        return "_（未抽取到参数；请检查材料格式或补答）_"
    lines = ["| 参数 | 取值 | 单位 | 作用对象 | 来源 | 状态 |",
             "|------|------|------|----------|------|------|"]
    for r in rows[:limit]:
        src = (r.get("sources") or [r.get("source") or {}])[0]
        lines.append("| %s | %s | %s | %s | %s / %s | %s |" % (
            r.get("name", ""), r.get("value", ""), r.get("unit") or "",
            r.get("target") or "", src.get("material", ""),
            src.get("locator", ""), r.get("status", "")))
    if len(rows) > limit:
        lines.append("| ... | 共 %d 行，完整表见 facts.json | | | | |" % len(rows))
    return "\n".join(lines)


def write_brief(path, case_path, case, materials, ing_errors, facts, result,
                fields, task_text, missing, urls):
    lines = ["# 案例运行简报（方法与实验章节写作）", ""]
    lines.append("## 1. 输入")
    lines.append("- case.json：`%s`" % case_path)
    lines.append("- case_id：`%s`" % result.get("case_id"))
    lines.append("- 材料数：%d" % len(materials))
    for m in materials:
        s = m["source"]
        extra = "，%s 页" % s.get("pages") if s.get("pages") else ""
        lines.append("  - `%s`：%s，%d 字符%s" % (
            s.get("name"), s.get("kind"), s.get("chars") or 0, extra))
    for e in ing_errors:
        lines.append("  - **摄取失败**：%s（%s）" % (e.get("file"), e.get("error")))
    for m in missing or []:
        lines.append("  - **声明未找到**：%s" % m)
    for u in urls or []:
        lines.append("  - **远程 URL（未读取）**：%s" % u)
    lines.append("")

    if task_text:
        lines.append("## 2. 题面要点（摘自 task.md）")
        excerpt = task_text.strip()
        if len(excerpt) > 3000:
            excerpt = excerpt[:3000] + "\n\n...[完整题面请读 /input/task.md]"
        lines.append(excerpt)
        lines.append("")

    stats = facts.get("stats", {})
    lines.append("## 3. 事实账本（facts.json）")
    lines.append("- 事实 %d 条；参数 %d 行；数据集 %d 个；对照 %d 条；候选步骤 %d 条；冲突 %d；缺口 %d"
                 % (stats.get("facts", 0), stats.get("parameters", 0),
                    stats.get("datasets", 0), stats.get("controls", 0),
                    stats.get("steps", 0), stats.get("conflicts", 0),
                    stats.get("gaps", 0)))
    lines.append("")
    lines.append("### 参数抽取预览")
    lines.append(_param_preview(facts.get("parameters", [])))
    lines.append("")
    if facts.get("conflicts"):
        lines.append("### 参数冲突（必须显式处理，不得静默取值）")
        for c in facts["conflicts"]:
            vals = "；".join("%s（%s）" % (
                v.get("value"), "、".join(v.get("contexts") or ["无上下文"]))
                for v in c.get("values", []))
            lines.append("- **%s**：%s" % (c["name"], vals))
        lines.append("")
    if facts.get("gaps"):
        lines.append("### 材料缺口（进入 confirm_items）")
        for g in facts["gaps"]:
            lines.append("- [%s] %s" % (g["category"], g["question"]))
        lines.append("")
    env = facts.get("environment", {})
    if any(env.values()):
        lines.append("### 环境/硬件")
        for k in ("hardware", "gpus", "gpu_type", "framework",
                  "framework_version", "python_version", "cuda_version",
                  "mixed_precision"):
            if env.get(k):
                lines.append("- %s：%s" % (k, env[k]))
        lines.append("")
    if facts.get("commands"):
        lines.append("### 候选命令")
        for c in facts["commands"][:10]:
            lines.append("- `%s`（%s）" % (c["text"], c["source"].get("locator")))
        lines.append("")

    lines.append("## 4. 输出契约")
    if not result.get("_meta", {}).get("contract_found", False):
        lines.append("**注意**：case.json 未发现 output_contract，已使用默认字段集。")
    lines.append("| 契约字段 | 规范字段 | 状态 |")
    lines.append("|----------|----------|------|")
    for f in fields:
        name = f["name"]
        if name in result.get("pending_fields", []):
            status = "**待补答**"
        elif name in result:
            status = "已自动填充"
        else:
            status = "保留"
        lines.append("| `%s` | %s | %s |" % (name, f["canonical"], status))
    lines.append("")
    baseline = (result.get("_meta", {}) or {}).get("baseline") or {}
    if baseline:
        counts = baseline.get("counts", {})
        lines.append("**确定性 baseline**：已生成 `%s`（语言 %s；步骤 %s；对照 %s；"
                     "限制 %s；证据 %s）。未报告项与冲突已进入 confirm_items。" % (
                         "、".join(baseline.get("auto_filled_fields", [])),
                         baseline.get("language", ""), counts.get("steps", 0),
                         counts.get("controls", 0), counts.get("limitations", 0),
                         counts.get("evidence", 0)))
        lines.append("")
    pending = result.get("pending_fields", [])
    if pending:
        lines.append("**待补答字段**（不能留 null）：%s" % "、".join(
            "`%s`" % p for p in pending))
        lines.append("")
        lines.append("补答模板：`/app/work/answers.template.json`（含字段说明、"
                     "相关事实 id、冲突与缺口）。")
        lines.append("")

    lines.append("## 5. 六要素自检（写作时逐项核对）")
    lines.append("- [ ] **步骤**：有序；每步写输入→操作→输出/判断条件，不把多步压成一句")
    lines.append("- [ ] **实验设置**：训练/验证/测试分开；硬件、软件版本、环境、随机种子、重复次数")
    lines.append("- [ ] **参数**：名称、取值、单位、作用对象、来源；正文数值与参数表一致")
    lines.append("- [ ] **数据集**：名称、版本、规模、预处理、划分比例/方式、各子集用途")
    lines.append("- [ ] **对照**：基线对象与版本、是否同预算、评价指标与统计方式")
    lines.append("- [ ] **复现与限制**：代码版本/环境/命令/数据获取；限制落到具体失效场景")
    lines.append("")

    lines.append("## 6. 写作硬规则")
    lines.append("1. **只写材料里有的事实**：正文每个数字、版本、参数取值都必须能在 "
                 "`facts.json` 或材料原文中找到；不得为了句子顺畅补数值。")
    lines.append("2. **参数冲突不静默处理**：正文写清两个取值及来源，并列入 "
                 "`confirm_items`；例如“配置文件为 A，日志出现 B，待作者确认”。")
    lines.append("3. **材料没写就写“未报告”**：软件版本、重复次数、数据许可等缺失项"
                 "进入 `confirm_items` 与 `uncertainty`，不要猜测。")
    lines.append("4. **方法章不写结果**：不把 BLEU/准确率等结果值写进方法；"
                 "除非材料明确是方法/协议的一部分。")
    lines.append("5. **证据逐条可回查**：`evidence.quote` 必须从材料原文逐字复制；"
                 "PDF 给 page + block_id，配置给 `config:key`，日志给 `line N`。")
    lines.append("6. **语言**：跟随 task.md/材料语言；题目要求中文则正文中文、术语保留英文原词。")
    lines.append("")

    lines.append("## 7. 执行命令（按序）")
    lines.append("```bash")
    lines.append('SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"')
    lines.append('python3 "$SKILL_DIR/scripts/query.py" --facts /app/work/facts.json --grep "关键词"')
    lines.append('python3 "$SKILL_DIR/scripts/methods_checks.py" all --work /app/work --answers /app/work/answers.json')
    lines.append('python3 "$SKILL_DIR/scripts/contract.py" apply --result /app/output/result.json --patch /app/work/answers.json --case %s' % case_path)
    lines.append('python3 "$SKILL_DIR/scripts/contract.py" validate --result /app/output/result.json --case %s --work /app/work' % case_path)
    lines.append('python3 "$SKILL_DIR/scripts/contract.py" export --result /app/output/result.json --out /app/output')
    lines.append("```")
    lines.append("")
    lines.append("`validate` 返回 `ok: true` 才算完成；`methods_checks` 的 coverage "
                 "分数是本地启发式自查，不是官方评分。")
    lines.append("")

    lines.append("## 8. 降级策略")
    lines.append("- 材料读取失败：保留可读材料的结果，`status=partial` 或 `failed`，"
                 "在 `uncertainty` 写明失败文件与原因。")
    lines.append("- 参数/数据集字段无法确认：保留自动抽取结果并标注 `status=conflict` 或缺口，"
                 "不要补造。")
    lines.append("- 时间/预算不足：先写 `methods_section` 与 `parameters`，其余字段保留草稿，"
                 "状态如实写 `partial`。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")


def main():
    ap = argparse.ArgumentParser(description="方法与实验章节写作案例入口")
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
    result, fields = contract_mod.build_result(
        case, work_dir, case_path, materials, facts,
        materials_meta=materials_meta, ing_errors=ing_errors,
        missing=missing, urls=urls, task_text=task_text)

    if case_error:
        result["uncertainty"].append(case_error)
        if result.get("status") == "success":
            result["status"] = "partial"
    if not materials:
        result["status"] = "undetermined"
        result["uncertainty"].append("未找到可读取的材料文件。")
    elif ing_errors and not facts.get("facts"):
        result["status"] = "failed"
        result["uncertainty"].append("所有材料解析失败，未生成事实账本。")

    save_json(output_dir / "result.json", result)
    template = contract_mod.build_answer_template(result, facts, task_text)
    save_json(work_dir / "answers.template.json", template)
    write_brief(work_dir / "case_brief.md", case_path, case, materials,
                ing_errors, facts, result, fields, task_text, missing, urls)
    # v2：baseline 完成后直接导出可编辑稿件与复核记录
    try:
        export_info = contract_mod.export_result(result, output_dir)
    except Exception as exc:
        export_info = {"error": "%s: %s" % (type(exc).__name__, exc)}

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
    })

    print(json.dumps({
        "ok": True,
        "case_id": result.get("case_id"),
        "materials": len(materials),
        "kind_counts": _kind_counts(materials),
        "facts": facts.get("stats", {}),
        "contract_fields": [f["name"] for f in fields],
        "pending_fields": result.get("pending_fields", []),
        "auto_filled_fields": (result.get("_meta", {}) or {}).get(
            "auto_filled_fields", []),
        "status": result.get("status"),
        "conflicts": len(facts.get("conflicts", [])),
        "gaps": len(facts.get("gaps", [])),
        "baseline": (result.get("_meta", {}) or {}).get("baseline"),
        "export": export_info,
        "paths": {
            "result": str(output_dir / "result.json"),
            "methods": str(output_dir / "methods.md"),
            "review_notes": str(output_dir / "review_notes.md"),
            "brief": str(work_dir / "case_brief.md"),
            "template": str(work_dir / "answers.template.json"),
            "facts": str(work_dir / "facts.json"),
        },
    }, ensure_ascii=False, indent=1))
    return 0


def _kind_counts(materials):
    out = {}
    for m in materials:
        k = m["source"]["kind"]
        out[k] = out.get(k, 0) + 1
    return out


if __name__ == "__main__":
    sys.exit(main())
