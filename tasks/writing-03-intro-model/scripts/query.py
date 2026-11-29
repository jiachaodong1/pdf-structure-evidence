#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
写作包 / 证据包检索：避免整份 JSON 塞进上下文。

model-first v3 新增：
  python3 query.py --pack /app/work/evidence_pack.json --fields
  python3 query.py --pack /app/work/evidence_pack.json --field introduction
  python3 query.py --pack /app/work/evidence_pack.json --group RW1

兼容 v1/v2 写作包查询：
  --summary / --grep / --kind / --block / --page / --section /
  --references / --bibkey / --groups / --contexts / --claim-candidates / --limit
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


def _print_field(ev, field, limit):
    g = (ev.get("field_guides") or {}).get(field)
    if not g:
        print("（证据包中没有字段：%s）" % field)
        return 1
    print("# 字段：%s（%s）" % (field, g.get("label") or ""))
    print("- 状态：%s；类型：%s" % (g.get("status"), g.get("kind")))
    print("\n## 要求")
    for x in g.get("requirements") or []:
        print("- %s" % x)
    print("\n## 写作大纲")
    for x in g.get("outline") or []:
        print("- %s" % x)
    print("\n## 可用证据（locator / quote / citations）")
    items = (g.get("evidence") or [])[:limit]
    if not items and field in ("citations", "bibliography"):
        items = [{"eid": e.get("bibkey"), "locator": "bibliography",
                  "quote": (e.get("title") or "") + " | " + (e.get("raw") or ""),
                  "citation_keys": [e.get("bibkey")]} for e in
                 (ev.get("bibliography") or [])[:limit]]
    for x in items:
        print("- [%s] %s | %s" % (x.get("eid"), x.get("locator"),
                                 (x.get("quote") or x.get("text") or "")[:280]))
        if x.get("citation_keys"):
            print("  引用：%s" % ", ".join(x["citation_keys"]))
    print("\n## 可用引用 key")
    print(", ".join(g.get("citation_keys_available") or []) or "（无）")
    print("\n## 示例结构（不是答案）")
    print(json.dumps(g.get("example_shape") or {}, ensure_ascii=False, indent=1))
    print("\n## 自查清单")
    for x in g.get("checklist") or []:
        print("- [ ] %s" % x)
    print("\n写入 answers.json 时，把该字段的值写成真实的%s；不要留空。"
          % ("列表" if g.get("kind") == "list" else "正文"))
    return 0


def main():
    ap = argparse.ArgumentParser(description="写作包 / 证据包检索")
    ap.add_argument("--pack", default="/app/work/evidence_pack.json")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--fields", action="store_true", help="列出证据包的字段指南")
    ap.add_argument("--field", help="查看某个语义字段的要求/证据/大纲/清单")
    ap.add_argument("--group", help="查看某组证据包分组")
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
    ap.add_argument("--draft", action="store_true",
                    help="查看取证报告与字段状态（model-first：无正文草稿）")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not Path(args.pack).exists():
        print(json.dumps({"ok": False, "error": "找不到包：%s" % args.pack},
                         ensure_ascii=False))
        return 1
    pack = load_json(args.pack)
    is_evidence = bool(pack.get("field_guides"))

    if args.fields:
        for name, g in (pack.get("field_guides") or {}).items():
            print("- %-22s %s（%s，%d 条证据）"
                  % (name, g.get("label"), g.get("kind"), len(g.get("evidence") or [])))
        return 0
    if args.field:
        return _print_field(pack, args.field, args.limit)
    if args.group:
        for g in pack.get("groups") or []:
            if str(g.get("id")) == args.group or g.get("group") == args.group:
                print(json.dumps(g, ensure_ascii=False, indent=1)[:12000])
                return 0
        print("（未找到分组：%s）" % args.group)
        return 1

    out = []
    if args.summary:
        if is_evidence:
            p = pack.get("paper") or {}
            st = pack.get("stats") or {}
            out.append("# 证据包摘要（model-first v3）")
            out.append("- case_id: %s" % pack.get("case_id"))
            out.append("- 语言/样式: %s / %s" % (pack.get("language"),
                                                pack.get("citation_style")))
            out.append("- 标题: %s" % (p.get("title") or "未识别"))
            out.append("- 材料 %s；文献库 %s；事实 %s；证据 %s；分组 %s"
                       % (st.get("materials"), st.get("bibliography"),
                          st.get("source_facts"), st.get("evidence_items"),
                          st.get("groups")))
            out.append("- 语义字段（全部 pending）：%s"
                       % ", ".join((st.get("semantic_fields_pending") or [])))
            out.append("- 说明：%s" % (pack.get("instructions") or ""))
            for w in (pack.get("warnings") or [])[:10]:
                out.append("  - 警告: %s" % w)
        else:
            p = pack.get("paper") or {}
            out.append("# 写作包摘要")
            out.append("- case_id: %s" % pack.get("case_id"))
            out.append("- 语言/样式: %s / %s" % (pack.get("language"), pack.get("style")))
            out.append("- 标题: %s" % (p.get("title") or "未识别"))
            out.append("- 文献库: %d 条" % len(pack.get("bibliography") or []))
            out.append("- 事实: %d 条；分组: %d 个；警告: %d 条"
                       % (len(pack.get("source_facts") or []),
                          len(pack.get("related_work_groups") or []),
                          len(pack.get("warnings") or [])))
            for w in (pack.get("warnings") or [])[:10]:
                out.append("  - 警告: %s" % w)

    if args.kind:
        for f in pack.get("source_facts") or []:
            if f["kind"] == args.kind:
                out.append("[%s] %s %s" % (f["id"], f.get("page"), f["text"]))
                if len(out) >= args.limit + (1 if args.summary else 0):
                    break

    if args.grep:
        q = norm(args.grep)
        n = 0
        for f in (pack.get("evidence_index") or pack.get("source_facts") or []):
            if q in norm(f.get("text") or f.get("quote")):
                out.append("[%s] %s %s" % (f.get("eid") or f.get("id"),
                                           f.get("locator") or f.get("page"),
                                           f.get("text") or f.get("quote")))
                n += 1
                if n >= args.limit:
                    break
        if n < args.limit:
            for b in pack.get("blocks") or []:
                if q in norm(b.get("text")):
                    out.append("[BLOCK %s] p%s %s :: %s"
                               % (b.get("id"), b.get("page"), b.get("section"),
                                  b.get("text")[:500]))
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
        entries = pack.get("bibliography") or []
        for e in entries[:args.limit]:
            out.append("[%s] %s (%s). %s. %s. %s"
                       % (e.get("bibkey") or e.get("key"),
                          "; ".join(e.get("authors") or []), e.get("year"),
                          e.get("title"), e.get("journal") or e.get("venue") or "",
                          ("doi:" + e["doi"]) if e.get("doi") else ""))

    if args.bibkey:
        key = args.bibkey.lower()
        for e in pack.get("bibliography") or []:
            if str(e.get("bibkey") or e.get("key")).lower() == key:
                out.append(json.dumps(e, ensure_ascii=False, indent=1)[:4000])

    if args.groups:
        groups = pack.get("groups") or pack.get("related_work_groups") or []
        for g in groups:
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
            if str(e.get("bibkey") or e.get("key")).lower() == key:
                if is_evidence:
                    for c in e.get("contexts") or []:
                        out.append("%s [%s] %s" % (c.get("locator"), c.get("section"),
                                                   c.get("quote")))
                else:
                    for c in e.get("contexts") or []:
                        out.append("p%s/%s [%s] %s"
                                   % (c.get("page"), c.get("block_id"),
                                      c.get("section"), c.get("sentence")))

    if args.claim_candidates:
        for c in (pack.get("claim_candidates") or [])[:args.limit]:
            out.append("[%s/%s] %s | citations=%s"
                       % (c["id"], c["kind"], c["claim"], c.get("citation_keys")))

    if args.draft:
        if is_evidence:
            out.append("# 取证报告（model-first：无正文草稿）")
            out.append(json.dumps(pack.get("stats") or {}, ensure_ascii=False, indent=1))
            out.append("语义字段全部 pending；写作入口 answers.skeleton.json / answers.template.json")
        else:
            out.append("# 写作包状态")
            out.append("- 事实 %d；分组 %d；文献 %d；警告 %d"
                       % (len(pack.get("source_facts") or []),
                          len(pack.get("related_work_groups") or []),
                          len(pack.get("bibliography") or []),
                          len(pack.get("warnings") or [])))

    if args.json:
        print(json.dumps({"ok": True, "pack": args.pack, "results": out},
                         ensure_ascii=False, indent=1))
    else:
        print("\n".join(out) if out else
              "（无结果；用 --summary/--fields/--field/--grep/--groups 指定查询）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
