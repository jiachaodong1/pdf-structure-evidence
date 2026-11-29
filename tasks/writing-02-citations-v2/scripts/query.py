#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
解析结果检索助手：不用把整份 parse.json 读进上下文，即可按页/章节/关键词定位证据。

示例：
  python query.py --parse paper.parse.json --summary
  python query.py --parse paper.parse.json --page 3
  python query.py --parse paper.parse.json --section "Methods"
  python query.py --parse paper.parse.json --grep "CXCL12" --context 120
  python query.py --parse paper.parse.json --block p3-b5
  python query.py --parse paper.parse.json --tables
"""

import argparse
import json
import re
import sys


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def norm(t):
    return re.sub(r"\s+", " ", t or "").strip()


def print_block(b, page, context=None):
    text = norm(b.get("text"))
    if context and len(text) > context:
        text = text[:context] + "..."
    print("[%s] p.%s %s bbox=%s" % (b.get("id"), page, b.get("type"), b.get("bbox")))
    print(text)
    print()


def find_block(doc, block_id):
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("id") == block_id:
                return pg.get("page"), b
    return None, None


def main():
    ap = argparse.ArgumentParser(description="按页/章节/关键词检索解析结果")
    ap.add_argument("--parse", required=True, help="*.parse.json 路径")
    ap.add_argument("--summary", action="store_true", help="输出文档摘要")
    ap.add_argument("--page", type=int, help="输出指定页的块")
    ap.add_argument("--section", help="按章节标题（子串）输出该节内容")
    ap.add_argument("--grep", help="关键词/正则检索")
    ap.add_argument("--block", help="按 block id 输出")
    ap.add_argument("--tables", action="store_true", help="列出表格")
    ap.add_argument("--figures", action="store_true", help="列出图与题注")
    ap.add_argument("--formulas", action="store_true", help="列出公式")
    ap.add_argument("--references", action="store_true", help="列出参考文献")
    ap.add_argument("--citations", action="store_true",
                    help="列出引用分析报告（样式/正文引用/问题/格式化文献表/核验）")
    ap.add_argument("--verify", action="store_true",
                    help="只输出离线核验与去重决策")
    ap.add_argument("--limit", type=int, default=20, help="最多输出条数")
    ap.add_argument("--context", type=int, default=200, help="grep 片段长度")
    args = ap.parse_args()

    doc = load(args.parse)
    src = doc.get("source", {})
    meta = src.get("metadata", {})
    cov = doc.get("coverage", {})
    docinfo = doc.get("document", {})

    if args.summary or not any([args.page, args.section, args.grep, args.block,
                                args.tables, args.figures, args.formulas,
                                args.references, args.citations, args.verify]):
        print("文件：%s" % src.get("path"))
        print("标题：%s" % docinfo.get("title"))
        print("页数：%s（已解析 %s）" % (src.get("pages"), src.get("pages_parsed")))
        print("作者（元数据）：%s" % meta.get("author", ""))
        print("覆盖：文本页 %s / 表格 %s / 图 %s / 公式 %s / 参考文献 %s"
              % (cov.get("pages_with_text"), cov.get("tables"), cov.get("figures"),
                 cov.get("formulas"), cov.get("references")))
        if cov.get("low_text_pages"):
            print("低文本页：%s" % cov["low_text_pages"])
        print("\n章节：")
        for s in docinfo.get("sections", []):
            print("  %s[L%s] %s（p.%s, %s）"
                  % ("  " * max(0, s.get("level", 1) - 1), s.get("level"),
                     s.get("title"), s.get("page"), s.get("block_id")))
        return 0

    if args.block:
        page, b = find_block(doc, args.block)
        if not b:
            print("未找到 block：%s" % args.block)
            return 1
        print_block(b, page)
        return 0

    if args.page:
        for pg in doc.get("pages", []):
            if pg.get("page") == args.page:
                for b in pg.get("blocks", []):
                    print_block(b, pg.get("page"))
                return 0
        print("未找到页：%s" % args.page)
        return 1

    if args.section:
        needle = args.section.lower()
        target = None
        for s in docinfo.get("sections", []):
            if needle in norm(s.get("title", "")).lower():
                target = s
                break
        if not target:
            print("未找到章节：%s" % args.section)
            return 1
        start_id = target.get("block_id")
        page_start = target.get("page")
        started = False
        level = target.get("level", 1)
        levels = {s.get("block_id"): s.get("level", 1)
                  for s in docinfo.get("sections", [])}
        for pg in doc.get("pages", []):
            if pg.get("page", 0) < page_start:
                continue
            for b in pg.get("blocks", []):
                if not started:
                    if b.get("id") == start_id:
                        started = True
                    else:
                        continue
                elif b.get("type") == "heading" and b.get("id") != start_id:
                    # 只在下级标题处继续；遇到同级或更高级标题才停止
                    next_level = levels.get(b.get("id"))
                    if next_level is None or next_level <= level:
                        print("\n（下一节：%s，p.%s）"
                              % (norm(b.get("text")), pg.get("page")))
                        print("\n--- 本节结束 ---")
                        return 0
                print_block(b, pg.get("page"))
        return 0

    if args.grep:
        try:
            rx = re.compile(args.grep, re.I)
        except re.error:
            rx = re.compile(re.escape(args.grep), re.I)
        count = 0
        for pg in doc.get("pages", []):
            for b in pg.get("blocks", []):
                text = b.get("text") or ""
                m = rx.search(text)
                if not m:
                    continue
                start = max(0, m.start() - args.context // 2)
                end = min(len(text), m.end() + args.context // 2)
                snippet = norm(text[start:end])
                print("[%s] p.%s %s: ...%s..."
                      % (b.get("id"), pg.get("page"), b.get("type"), snippet))
                count += 1
                if count >= args.limit:
                    print("...（达到上限 %d 条）" % args.limit)
                    return 0
        if count == 0:
            print("未找到匹配：%s" % args.grep)
            return 1
        return 0

    if args.tables:
        for i, t in enumerate(doc.get("tables", [])):
            if i >= args.limit:
                print("...（达到上限 %d 条）" % args.limit)
                break
            print("### %s（p.%s, %sx%s, %s）"
                  % (t.get("id"), t.get("page"), t.get("rows"), t.get("cols"),
                     t.get("method")))
            if t.get("caption"):
                print("题注：%s" % t["caption"])
            if t.get("continued_from"):
                print("续表：接 %s" % t["continued_from"])
            print(t.get("markdown", ""))
            print()
        return 0

    if args.figures:
        for i, f in enumerate(doc.get("figures", [])):
            if i >= args.limit:
                break
            print("%s（p.%s, bbox=%s）：%s"
                  % (f.get("id"), f.get("page"), f.get("bbox"),
                     norm(f.get("caption")) or "（无题注）"))
        return 0

    if args.formulas:
        for i, f in enumerate(doc.get("formulas", [])):
            if i >= args.limit:
                break
            print("%s 公式(%s) p.%s：%s"
                  % (f.get("id"), f.get("number"), f.get("page"), norm(f.get("text"))))
        return 0

    if args.references:
        for i, r in enumerate(docinfo.get("references", [])):
            if i >= args.limit:
                break
            print("%s. p.%s [%s] %s"
                  % (r.get("index"), r.get("page"), r.get("block_id"),
                     norm(r.get("text"))))
        return 0

    if args.verify:
        rep = doc.get("citations") or {}
        if not rep:
            print("本解析结果没有引用分析报告（citation_analyzer 未运行）")
            return 1
        print("核验说明：%s" % (rep.get("verification_notes") or "（无）"))
        print("\n去重决策：%s" % (rep.get("deduplication_decision") or "（无）"))
        print("\n结构化核验：")
        print(json.dumps(rep.get("verification") or {}, ensure_ascii=False,
                         indent=1))
        return 0

    if args.citations:
        rep = doc.get("citations") or {}
        if not rep:
            print("本解析结果没有引用分析报告（citation_analyzer 未运行）")
            return 1
        s = rep.get("summary") or {}
        print("样式：%s（%s / %s）" % (rep.get("style_display"),
                                      rep.get("style_name"), rep.get("style")))
        print("依据：%s" % "；".join(rep.get("style_reasons") or []))
        print("正文引用 %d 处（数字制 %d / 著者-出版年 %d）；文献表 %d 条"
              % (s.get("in_text_citation_count"), s.get("numeric_markers"),
                 s.get("author_year_markers"), s.get("entry_count")))
        print("问题：共 %d（错误 %d / 警告 %d）" % (s.get("issue_count"),
                                                     s.get("error_count"),
                                                     s.get("warning_count")))
        print("\n问题清单：")
        for i in rep.get("citation_issues") or []:
            print("  [%s] %s p.%s：%s" % (i.get("severity"), i.get("type"),
                                          i.get("page"), i.get("detail")))
        print("\n格式化文献表：")
        for e in rep.get("formatted_references") or []:
            if e.get("index", 0) > args.limit:
                print("...（达到上限 %d 条）" % args.limit)
                break
            print("  [%s] %s" % (e.get("index"), e.get("formatted")))
        if rep.get("renumbering_proposal"):
            print("\n重编号提案：%s" % rep["renumbering_proposal"])
        conv = rep.get("conversion") or {}
        if (conv.get("stats") or {}).get("converted"):
            print("\n样式转换：%s" % conv["stats"])
        print("\n核验说明：%s" % (rep.get("verification_notes") or "（无）"))
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
