#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口：读取 /input/case.json 与材料文件，生成润色任务的确定性准备。

流程：
1. 定位 case.json / task.md，发现材料文件（txt/md/tex/docx/pdf）
2. 摄取每个材料 → /app/work/docs/<name>.doc.json（段落-句子坐标模型）
3. 读取 output_contract，生成 /app/output/result.json 草稿（结构字段自动填）
4. 生成 /app/work/case_brief.md（含润色规则速查）与 answers.template.json

Agent 之后只需：按 brief 逐句润色并写 answers.json → 跑 checks.py 复核 →
contract.py apply 合并 → contract.py validate 自检。

用法：
  python3 run_case.py --input /input --output /app/output --work /app/work
  python3 run_case.py --input ./mock_input --output ./out --work ./work
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import contract as contract_mod  # noqa: E402
import document  # noqa: E402

RULES_QUICK = """## 润色规则速查（执行前必读）

### 必改（改得对）
- 语法硬错误：主谓一致、时态（方法用过去时、结论/图表现状用一般现在时）、冠词、
  介词、单复数、悬垂修饰、标点、拼写、连字符。
- 搭配与用词：动词-名词搭配、学术用词替换口语词（如 a lot of → substantial）。
- 冗余：重复语义词、空泛强调（very important）、冗余名词化。
- 学术语气：去除口语化/宣传化/绝对化（prove → demonstrate/suggest 视证据强度）；
  中文本去除“我们做了…的研究”类套话、口语语气词、口号式表达。
- 中式英语/直译腔：调整主语与信息重心，去除冗余“the”，补充冠词，拆分过长流水句。

### 不改（没改坏）——出现偏差按“润色事故”处理
- 数字、数值精度、单位、显著性（p 值）、百分比与区间端点。
- 引用编号（[12]、[3-5]、(Smith et al., 2020)）与图表指向（Fig. 2、Table 1、图3）。
- 限定词强度：may/might/suggest/indicate 不得换成 show/demonstrate/prove；
  中文“可能/提示/表明”不得升格为“证明/证实”。
- 因果与相关：associated with 不得改成 caused by；相关≠因果。
- 否定范围、条件句、量词（all/some/most/few）原样保留。
- 不新增材料外事实、数据、引用；不删除原文结论与限定条件。

### 逐句最小编辑（讲得清）
- 以 doc.json 的段落/句子为单元，只改需要改的地方；禁止整段重写。
- 每条修改写一条记录：position{file, paragraph, sentence?} + original + revised +
  type + reason + severity；original 从原文对应位置逐字复制；多文档时 position 带
  file（文件名）归属。
- type 使用 references/change-types.md 的词汇表。
- 表格、公式、参考文献块默认原样保留；确需改动时逐条记录。
- 术语表：case.json 给了术语约束就遵循；缩写首次出现写全称（缩写），
  之后全篇统一；不得在同义词间漂移。
- 中文材料同样逐句处理；中英混排时两种语言的句子分别按各自规则润色。

### 双通道复核（收尾必做）
1. 先完成润色（writer 通道）。
2. 运行 checks.py all：未记录的数字/引用/限定词变化、术语漂移、整段重写都会报出。
3. 对每一条报告：要么补修改记录，要么撤销该处改动；复查通过再 apply。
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


def write_brief(path, case_path, case, docs, ingest_errors, result, task_text):
    lines = ["# 案例运行简报（学术语言润色）", ""]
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

    constraints = result.get("_case_constraints") or {}
    if constraints:
        lines.append("## 案例输入约束")
        for k, v in constraints.items():
            lines.append("- %s：%s" % (k, json.dumps(v, ensure_ascii=False)[:300]))
        lines.append("")

    if task_text:
        lines.append("## 题面（task.md）")
        excerpt = task_text.strip()
        if len(excerpt) > 4000:
            excerpt = excerpt[:4000] + "\n\n...[题面过长，完整内容请直接读取 /input/task.md]"
        lines.append(excerpt)
        lines.append("")

    lines.append("## 输出契约字段")
    if not result.get("_meta", {}).get("contract_found", True):
        lines.append("**注意**：未在 case.json 中发现 output_contract，已按默认润色字段输出。")
    for key, val in result.items():
        if key in ("case_id", "status", "pending_fields", "uncertainty",
                   "change_log", "_meta", "_case_constraints"):
            continue
        if val is None or val == "" or val == []:
            lines.append("- `%s`：**待补答**" % key)
        else:
            lines.append("- `%s`：已自动填充（%s）" % (key, type(val).__name__))
    pending = result.get("pending_fields") or []
    if pending:
        lines.append("")
        lines.append("## 待补答字段")
        lines.append("以下字段需要 Agent 依据题面与材料完成，不要留 null：")
        for p in pending:
            lines.append("- `%s`" % p)
        lines.append("")
        lines.append("已生成补答模板：`/app/work/answers.template.json`。")
    lines.append("")
    lines.append(RULES_QUICK)
    lines.append("## 执行步骤（按序）")
    lines.append("1. 读 `/app/work/answers.template.json`，把待补答字段填进 "
                 "`/app/work/answers.json`。")
    lines.append("2. 用 `query.py --doc <doc.json> --list / --para n` 定位原文，逐句润色；"
                 "每处修改写 changes 记录（original 从原文逐字复制）。")
    lines.append("3. revised_text 输出全部材料润色后的完整文本；多文档时按材料顺序，"
                 "每个文件以 `## <文件名>` 标题分隔。")
    lines.append("4. 复核：")
    lines.append("```bash")
    lines.append("python3 \"%s/scripts/checks.py\" all --work /app/work --answers /app/work/answers.json"
                 % HERE.parent)
    lines.append("python3 \"%s/scripts/contract.py\" apply --result /app/output/result.json --patch /app/work/answers.json --case %s"
                 % (HERE.parent, case_path or "/input/case.json"))
    lines.append("python3 \"%s/scripts/contract.py\" validate --result /app/output/result.json --case %s --work /app/work"
                 % (HERE.parent, case_path or "/input/case.json"))
    lines.append("```")
    lines.append("5. validate 返回 ok: true 才算完成；否则修复后重跑 4。")
    lines.append("6. 确实无法完成的字段：保留 status=partial，在 uncertainty 写明原因；"
                 "需要人工确认的改动列进 confirm_items。不要编造原文没有的内容。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="润色案例入口：case.json + 材料 → 结果草稿")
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
    else:
        case_warnings.append("未找到 case.json；将使用默认润色字段集")

    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.exists() else ""
    if not task_text:
        for p in sorted(input_dir.glob("*.md")):
            task_text = read_text(p)
            task_path = p
            break

    files = document.discover_materials(case, input_dir) if case else [
        p for p in sorted(input_dir.iterdir())
        if p.is_file() and p.suffix.lower() in (
            document.TEXT_EXTS | document.DOCX_EXTS | document.PDF_EXTS)
        and p.name not in ("case.json", "task.md")]
    docs = []
    ingest_errors = []
    for f in files:
        try:
            doc = document.ingest_one(f, work_dir)
            out = work_dir / "docs" / (Path(f).stem + Path(f).suffix + ".doc.json")
            out.parent.mkdir(parents=True, exist_ok=True)
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
            docs.append(doc)
        except Exception as exc:
            ingest_errors.append({"file": str(f), "error": str(exc)})

    spec, cpath, _ = contract_mod.find_contract(case) if case else (None, None, None)
    result = contract_mod.build_result(case or {}, case_path, docs, spec, cpath)
    result["_case_constraints"] = contract_mod._case_constraints(case or {})

    if case_warnings or ingest_errors:
        for w in case_warnings:
            (result.setdefault("uncertainty", [])).append({"note": w})
        for e in ingest_errors:
            (result.setdefault("uncertainty", [])).append(
                {"note": "摄取失败：%s（%s）" % (e["file"], e["error"])})
        if ingest_errors and not docs:
            result["status"] = "failed"

    output_result = output_dir / "result.json"
    contract_mod.save_json(output_result, result)

    template_path = work_dir / "answers.template.json"
    if result.get("pending_fields"):
        template = contract_mod.build_answer_template(case or {}, result)
        contract_mod.save_json(template_path, template)

    brief_path = work_dir / "case_brief.md"
    write_brief(brief_path, case_path, case, docs, ingest_errors, result, task_text)

    index = {
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "materials": [str(f) for f in files],
        "docs": [str(work_dir / "docs" / (Path(f).stem + ".doc.json")) for f in files],
        "ingest_errors": ingest_errors,
        "brief": str(brief_path),
        "result": str(output_result),
    }
    contract_mod.save_json(work_dir / "doc_index.json", index)

    summary = {
        "ok": bool(docs) and not ingest_errors,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": result.get("pending_fields"),
        "documents": len(docs),
        "result": str(output_result),
        "brief": str(brief_path),
        "answers_template": str(template_path) if result.get("pending_fields") else None,
        "coverage": [{
            "path": d.get("source", {}).get("path"),
            "stats": d.get("stats"),
        } for d in docs],
        "errors": ingest_errors + case_warnings,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if summary["ok"] or docs else 1


if __name__ == "__main__":
    sys.exit(main())
