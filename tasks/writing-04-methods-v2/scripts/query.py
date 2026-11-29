#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
检索助手：按需查看 facts.json 或材料模型，避免把整份 JSON 读进上下文。

示例：
  python query.py --facts /app/work/facts.json --summary
  python query.py --facts /app/work/facts.json --type parameter --limit 30
  python query.py --facts /app/work/facts.json --grep "learning_rate" --context 180
  python query.py --facts /app/work/facts.json --conflicts
  python query.py --facts /app/work/facts.json --gaps
  python query.py --facts /app/work/facts.json --id F0012
  python query.py --material /app/work/materials/paper.material.json --list
  python query.py --material /app/work/materials/paper.material.json --page 7
  python query.py --material /app/work/materials/paper.material.json --unit p7-b10
  python query.py --material /app/work/materials/config.material.json --grep "batch_size"
"""

import argparse
import json
import re
import sys


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def norm(text):
    return re.sub(r"\s+", " ", text or "").strip()


def print_fact(f, context=None):
    src = f.get("source") or {}
    print("[%s] %s %s = %s%s  target=%s context=%s" % (
        f.get("id"), f.get("type"), f.get("name"), f.get("value"),
        (" " + f["unit"]) if f.get("unit") else "", f.get("target"),
        f.get("context") or "-"))
    loc = "%s / %s" % (src.get("material"), src.get("locator"))
    if src.get("page"):
        loc += " / p%s" % src["page"]
    print("   来源：%s" % loc)
    q = norm(src.get("quote"))
    if q:
        if context and len(q) > context:
            q = q[:context] + "..."
        print("   原文：%s" % q)
    print()


def cmd_facts(args):
    data = load(args.facts)
    if args.summary or not any([args.type, args.grep, args.conflicts,
                                args.gaps, args.id, args.parameters]):
        st = data.get("stats", {})
        print("事实总数：%s" % st.get("facts"))
        print("按类型：%s" % json.dumps(st.get("by_type", {}), ensure_ascii=False))
        print("参数 %s / 数据集 %s / 对照 %s / 候选步骤 %s / 冲突 %s / 缺口 %s" % (
            st.get("parameters"), st.get("datasets"), st.get("controls"),
            st.get("steps"), st.get("conflicts"), st.get("gaps")))
        env = data.get("environment", {})
        if any(env.values()):
            print("环境：%s" % json.dumps(env, ensure_ascii=False)[:500])
        return

    if args.conflicts:
        for c in data.get("conflicts", []):
            print("[%s] %s" % (c.get("id"), c.get("name")))
            for v in c.get("values", []):
                print("  = %s（%s）" % (v.get("value"),
                                       "、".join(v.get("contexts") or ["-"])))
                for s in v.get("sources", []):
                    print("    %s / %s ：%s" % (s.get("material"), s.get("locator"),
                                               norm(s.get("quote"))[:160]))
            print("  问题：%s" % c.get("question"))
            print()
        return

    if args.gaps:
        for g in data.get("gaps", []):
            print("[%s] %s (%s)：%s" % (g.get("id"), g.get("category"),
                                        g.get("severity"), g.get("question")))
        return

    if args.parameters:
        rows = data.get("parameters", [])
        for r in rows[:args.limit]:
            src = (r.get("sources") or [{}])[0]
            print("%s %s = %s%s  [%s]  %s / %s" % (
                r.get("id"), r.get("name"), r.get("value"),
                (" " + r["unit"]) if r.get("unit") else "", r.get("status"),
                src.get("material"), src.get("locator")))
        print("共 %d 行" % len(rows))
        return

    if args.id:
        hit = [f for f in data.get("facts", []) if f.get("id") == args.id]
        if not hit:
            print("未找到 %s" % args.id)
            return
        for f in hit:
            print_fact(f, args.context)
        return

    pat = re.compile(args.grep, re.I) if args.grep else None
    shown = 0
    for f in data.get("facts", []):
        if args.type and f.get("type") != args.type:
            continue
        hay = " ".join([str(f.get("name")), str(f.get("value")),
                        str(f.get("target")), str(f.get("context")),
                        (f.get("source") or {}).get("quote", "")])
        if pat and not pat.search(hay):
            continue
        print_fact(f, args.context)
        shown += 1
        if shown >= args.limit:
            break
    if shown == 0:
        print("未找到匹配事实")


def cmd_material(args):
    m = load(args.material)
    src = m.get("source", {})
    if args.list or not any([args.grep, args.page, args.unit]):
        print("材料：%s（%s）" % (src.get("name"), src.get("kind")))
        print("路径：%s" % src.get("path"))
        print("字符：%s 页数：%s" % (src.get("chars"), src.get("pages")))
        print("单元数：%d" % len(m.get("units", [])))
        if m.get("warnings"):
            print("警告：%s" % "；".join(m["warnings"]))
        print("")
        for u in m.get("units", [])[:args.limit]:
            print("[%s] %s (%s)：%s" % (u.get("id"), u.get("kind"),
                                        u.get("locator"),
                                        norm(u.get("text"))[:150]))
        return

    if args.unit:
        hit = [u for u in m.get("units", []) if u.get("id") == args.unit]
        if not hit:
            print("未找到单元 %s" % args.unit)
            return
        for u in hit:
            print("[%s] %s (%s)" % (u.get("id"), u.get("kind"), u.get("locator")))
            print(norm(u.get("text")))
            print()
        return

    if args.page is not None:
        for u in m.get("units", []):
            if u.get("page") == args.page:
                print("[%s] %s (%s)：%s" % (u.get("id"), u.get("kind"),
                                            u.get("locator"),
                                            norm(u.get("text"))[:300]))
        return

    pat = re.compile(args.grep, re.I)
    shown = 0
    for u in m.get("units", []):
        text = norm(u.get("text"))
        if pat.search(text):
            ctx = text
            if args.context and len(ctx) > args.context:
                ctx = ctx[:args.context] + "..."
            print("[%s] %s：%s" % (u.get("id"), u.get("locator"), ctx))
            shown += 1
            if shown >= args.limit:
                break
    if shown == 0:
        print("未找到匹配")


def main():
    ap = argparse.ArgumentParser(description="facts / material 检索")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--facts")
    g.add_argument("--material")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--type")
    ap.add_argument("--grep")
    ap.add_argument("--conflicts", action="store_true")
    ap.add_argument("--gaps", action="store_true")
    ap.add_argument("--parameters", action="store_true")
    ap.add_argument("--id")
    ap.add_argument("--page", type=int)
    ap.add_argument("--unit")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--context", type=int, default=200)
    args = ap.parse_args()
    if args.facts:
        cmd_facts(args)
    else:
        cmd_material(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
