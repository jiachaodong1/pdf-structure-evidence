#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识图谱案例入口：读 /input（case.json + 论文材料）→ 语料索引 + 结果骨架 + 简报。

Agent 之后的步骤（详见 SKILL.md）：
1. 读 work/case_brief.md（语料简报 + 题面 + 待补字段）
2. 按 references/entity-relation-schema.md 抽取实体/关系，写入 work/answers.json
   （quote 用 graph_query.py --grep-paragraphs 找证据后逐字复制）
3. graph_contract.py apply 合并 → validate 校验（quote 回查）
4. 编写 work/queries.json（≥3 个真实查询）→ graph_query.py --run-queries 生成结果
5. 导出 JSON-LD / Turtle / graph.md

用法：
  python run_case.py --input /input --output /app/output --work /app/work
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_corpus  # noqa: E402
import graph_contract  # noqa: E402


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def write_brief(path, case_path, corpus, result, task_text, warnings):
    lines = ["# 案例运行简报（文献知识图谱构建）", ""]
    lines.append("## 输入")
    lines.append("- case.json：`%s`" % case_path)
    lines.append("- 语料：%s" % (Path(path).parent / "corpus.json"))
    if task_text:
        lines.append("")
        lines.append("## 题面（task.md）")
        excerpt = task_text.strip()
        if len(excerpt) > 5000:
            excerpt = excerpt[:5000] + "\n\n...[题面过长，请直接读取 task.md]"
        lines.append(excerpt)
    lines.append("")
    lines.append("## 输出契约字段")
    meta = result.get("_meta", {})
    if not meta.get("contract_path"):
        lines.append("- 未发现 output_contract，按默认图谱结构输出")
    for f in meta.get("contract_fields", []):
        std = meta.get("graph_keys", {}).get(f, "待补答")
        lines.append("- `%s` → %s" % (f, std))
    pending = result.get("pending_fields", [])
    if pending:
        lines.append("")
        lines.append("## 待补答字段")
        lines.append("以下字段无法自动生成，必须依据原文回答：%s" % ", ".join(pending))
        lines.append("补答模板：`work/answers.template.json`；把答案写入 `work/answers.json`。")
    lines.append("")
    lines.append("## 语料概况")
    for p in (corpus or {}).get("papers", []):
        lines.append("- `%s`（%s）：%d 段 / %d 字符"
                     % (p["source_id"], p["kind"], p["stats"]["paragraphs"],
                        p["stats"]["chars"]))
    for w in warnings or []:
        lines.append("- 警告：%s" % w)
    lines.append("")
    lines.append("## 下一步（按顺序执行，控制模型请求数）")
    lines.append("1. 用 `graph_query.py --grep-paragraphs` 检索术语定位，不要整份读语料。")
    lines.append("2. 抽取节点/边写入 `work/answers.json`（模板：`work/answers.template.json`；"
                 "schema 见 references/entity-relation-schema.md）。")
    lines.append("3. 记录跨论文对齐决策（merged / not_merged / conflicts）。")
    lines.append("4. 合并与校验：")
    lines.append("```bash")
    lines.append('python3 "%s/scripts/graph_contract.py" apply --result /app/output/result.json '
                 "--patch /app/work/answers.json --case %s --work /app/work"
                 % (HERE.parent, case_path or "/input/case.json"))
    lines.append('python3 "%s/scripts/graph_contract.py" validate --result /app/output/result.json '
                 "--case %s --work /app/work" % (HERE.parent, case_path or "/input/case.json"))
    lines.append("```")
    lines.append("5. 编写 `work/queries.json`（≥3 个查询），执行：")
    lines.append("```bash")
    lines.append('python3 "%s/scripts/graph_query.py" --graph /app/output/result.json '
                 "--corpus /app/work/corpus.json --run-queries /app/work/queries.json "
                 "--out /app/work/query-results.json" % HERE.parent)
    lines.append("```")
    lines.append("6. 预算不足时：先保证 nodes/edges 与证据落地（status=partial），"
                 "再补查询与对齐。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="知识图谱案例入口")
    ap.add_argument("--input", default="/input", help="输入目录（默认 /input）")
    ap.add_argument("--output", default="/app/output", help="输出目录（默认 /app/output）")
    ap.add_argument("--work", default="/app/work", help="工作目录（默认 /app/work）")
    ap.add_argument("--case", default=None, help="case.json 路径（默认自动查找）")
    args = ap.parse_args()
    try:
        return _run(args)
    except Exception as exc:
        # 顶层兜底：任何未预期异常都写 partial/failed 结果并以 0 退出，不抛 traceback。
        try:
            work_dir = Path(args.work)
            output_dir = Path(args.output)
            work_dir.mkdir(parents=True, exist_ok=True)
            output_dir.mkdir(parents=True, exist_ok=True)
            result = graph_contract.build_skeleton({}, None, work_dir)
            result["status"] = "failed"
            result["uncertainty"].append({"note": "入口异常：%s" % exc})
            graph_contract.save_json(output_dir / "result.json", result)
        except Exception:
            pass
        print(json.dumps({"ok": False, "errors": ["入口异常：%s" % exc]},
                         ensure_ascii=False, indent=1))
        return 0


def _run(args):

    input_dir = Path(args.input)
    work_dir = Path(args.work)
    output_dir = Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = Path(args.case) if args.case else graph_contract.find_case_file(input_dir)
    case = {}
    case_warnings = []
    if case_path and case_path.exists():
        try:
            case = graph_contract.load_json(case_path)
        except Exception as exc:
            case_warnings.append("case.json 解析失败：%s" % exc)
    else:
        case_warnings.append("未找到 case.json；按默认图谱结构输出")

    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.exists() else ""
    if not task_text:
        for p in sorted(input_dir.glob("*.md")):
            task_text = read_text(p)
            task_path = p
            break

    corpus, corpus_warnings = build_corpus.build_corpus(input_dir, work_dir)
    warnings = list(corpus_warnings or []) + case_warnings
    if corpus is None:
        # 没有材料也要产出契约骨架（诚实失败路径）；入口仍以 0 退出，partial/failed 落盘。
        result = graph_contract.build_skeleton(case, case_path, work_dir)
        result["status"] = "failed"
        result["uncertainty"].append({"note": "未发现论文材料：" + "; ".join(warnings)})
        graph_contract.save_json(output_dir / "result.json", result)
        graph_contract.save_json(work_dir / "answers.template.json",
                                 graph_contract.build_template(case, result))
        try:
            write_brief(work_dir / "case_brief.md", case_path, corpus, result,
                        task_text, warnings)
        except Exception:
            pass
        print(json.dumps({"ok": False, "errors": warnings}, ensure_ascii=False, indent=1))
        return 0

    result = graph_contract.build_skeleton(case, case_path, work_dir)
    if warnings:
        result["uncertainty"].extend([{"note": w} for w in warnings])
    graph_contract.save_json(output_dir / "result.json", result)
    graph_contract.save_json(work_dir / "answers.template.json",
                             graph_contract.build_template(case, result))
    try:
        write_brief(work_dir / "case_brief.md", case_path, corpus, result,
                    task_text, warnings)
    except Exception:
        pass

    print(json.dumps({
        "ok": True,
        "case_id": result.get("case_id"),
        "papers": [(p["source_id"], p["kind"], p["stats"]["paragraphs"])
                   for p in corpus["papers"]],
        "pending_fields": result["pending_fields"],
        "contract_found": bool(result.get("_meta", {}).get("contract_path")),
        "result": str(output_dir / "result.json"),
        "brief": str(work_dir / "case_brief.md"),
        "template": str(work_dir / "answers.template.json"),
        "warnings": warnings,
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
