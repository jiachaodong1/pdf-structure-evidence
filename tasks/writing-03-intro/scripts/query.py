#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
写作包检索：避免整份 writing_pack.json 塞进上下文。

用法：
  python3 query.py --pack /app/work/writing_pack.json --summary
  python3 query.py --pack ... --grep "verification" --limit 8
  python3 query.py --pack ... --kind gap --limit 10
  python3 query.py --pack ... --block p2-b7
  python3 query.py --pack ... --page 2
  python3 query.py --pack ... --section "Related Work"
  python3 query.py --pack ... --references --limit 20
  python3 query.py --pack ... --bibkey smith2020
  python3 query.py --pack ... --groups
"""

import argparse
import json
import re
import sys
from pathlib import Path


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def norm(t):
    return re.sub(r"\s+", " ", t or "").strip().lower()


def main():
    ap = argparse.ArgumentParser(description="写作包检索")
    ap.add_argument("--pack", default="/app/work/writing_pack.json")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--grep")
    ap.add_argument("--kind")
    ap.add_argument("--block")
    ap.add_argument("--page", type=int)
    ap.add_argument("--section")
    ap.add_argument("--references", action="store_true")
    ap.add_argument("--bibkey")
    ap.add_argument("--groups", action="store_true")
    ap.add_argument("--contexts")
    ap.add_argument("--claim-candidates", action="store_true")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not Path(args.pack).exists():
        print(json.dumps({"ok": False, "error": "找不到写作包：%s" % args.pack},
                         ensure_ascii=False))
        return 1
    pack = load_json(args.pack)
    out = []

    if args.summary:
        p = pack.get("paper") or {}
        out.append("# 写作包摘要")
        out.append("- case_id: %s" % pack.get("case_id"))
        out.append("- 语言/样式: %s / %s" % (pack.get("language"), pack.get("style")))
        out.append("- 标题: %s" % (p.get("title") or "未识别"))
        out.append("- 作者: %s" % (", ".join(p.get("authors") or []) or "未识别"))
        out.append("- 年份/来源: %s / %s" % (p.get("year"), p.get("venue") or ""))
        out.append("- 材料: %s" % ", ".join(
            "%s(%s)" % (m.get("path"), m.get("kind"))
            for m in pack.get("materials") or [] if m.get("kind") not in ("case", "task")))
        out.append("- 文献库: %d 条" % len(pack.get("bibliography") or []))
        out.append("- 事实: %d 条；分组: %d 个；警告: %d 条"
                   % (len(pack.get("source_facts") or []),
                      len(pack.get("related_work_groups") or []),
                      len(pack.get("warnings") or [])))
        kinds = {}
        for f in pack.get("source_facts") or []:
            kinds[f["kind"]] = kinds.get(f["kind"], 0) + 1
        out.append("- 事实分类: %s" % json.dumps(kinds, ensure_ascii=False))
        out.append("- 覆盖: %s" % json.dumps(pack.get("coverage") or {}, ensure_ascii=False)[:800])
        for w in (pack.get("warnings") or [])[:10]:
            out.append("  - 警告: %s" % w)

    if args.kind:
        for f in pack.get("source_facts") or []:
            if f["kind"] == args.kind:
                out.append("[%s] p%s/%s %s" % (f["id"], f.get("page"),
                                               f.get("block_id"), f["text"]))
                if len(out) >= args.limit + (1 if args.summary else 0):
                    break

    if args.grep:
        q = norm(args.grep)
        n = 0
        for f in pack.get("source_facts") or []:
            if q in norm(f.get("text")):
                out.append("[FACT %s/%s] p%s/%s %s" % (f["id"], f["kind"],
                                                       f.get("page"), f.get("block_id"),
                                                       f["text"]))
                n += 1
                if n >= args.limit:
                    break
        if n < args.limit:
            for b in pack.get("blocks") or []:
                if q in norm(b.get("text")):
                    out.append("[BLOCK %s] p%s %s :: %s" % (b.get("id"), b.get("page"),
                                                           b.get("section"), b.get("text")[:500]))
                    n += 1
                    if n >= args.limit:
                        break
        if n == 0:
            out.append("（未找到：%s）" % args.grep)

    if args.block:
        found = [b for b in pack.get("blocks") or [] if b.get("id") == args.block]
        for b in found:
            out.append(json.dumps(b, ensure_ascii=False, indent=1))
        if not found:
            out.append("（未找到 block：%s）" % args.block)

    if args.page is not None:
        for b in pack.get("blocks") or []:
            if b.get("page") == args.page:
                out.append("[%s] %s :: %s" % (b.get("id"), b.get("section"),
                                              (b.get("text") or "")[:400]))

    if args.section:
        q = norm(args.section)
        for b in pack.get("blocks") or []:
            if q in norm(b.get("section")):
                out.append("[%s] p%s %s :: %s" % (b.get("id"), b.get("page"),
                                                  b.get("section"),
                                                  (b.get("text") or "")[:400]))

    if args.references:
        for e in (pack.get("bibliography") or [])[:args.limit]:
            out.append("[%s] %s (%s). %s. %s. %s"
                       % (e.get("bibkey"), "; ".join(e.get("authors") or []),
                          e.get("year"), e.get("title"), e.get("journal") or "",
                          ("doi:" + e["doi"]) if e.get("doi") else ""))
            if e.get("contexts"):
                out.append("    原文转述: %s" % e["contexts"][0].get("sentence", "")[:300])

    if args.bibkey:
        key = args.bibkey.lower()
        for e in pack.get("bibliography") or []:
            if str(e.get("bibkey")).lower() == key:
                out.append(json.dumps(e, ensure_ascii=False, indent=1)[:4000])

    if args.groups:
        for g in pack.get("related_work_groups") or []:
            out.append("## %s（%s）" % (g.get("group"), g.get("source")))
            out.append("成员: %s" % ", ".join(g.get("members") or []))
            for d in g.get("member_details") or []:
                out.append("- %s (%s): %s" % (d.get("key"), d.get("year"),
                                               d.get("title") or ""))
                for c in (d.get("reported_claims") or [])[:2]:
                    out.append("    转述: %s" % c)
            out.append("")

    if args.contexts:
        key = args.contexts.lower()
        for e in pack.get("bibliography") or []:
            if str(e.get("bibkey")).lower() == key:
                for c in e.get("contexts") or []:
                    out.append("p%s/%s [%s] %s" % (c.get("page"), c.get("block_id"),
                                                   c.get("section"), c.get("sentence")))

    if args.claim_candidates:
        for c in (pack.get("claim_candidates") or [])[:args.limit]:
            out.append("[%s/%s] %s | citations=%s" % (c["id"], c["kind"], c["claim"],
                                                      c.get("citation_keys")))

    if args.json:
        print(json.dumps({"ok": True, "pack": args.pack, "results": out},
                         ensure_ascii=False, indent=1))
    else:
        print("\n".join(out) if out else "（无结果；用 --summary/--grep/--kind/--groups 指定查询）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
