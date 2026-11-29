#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文档模型检索助手：不用把整份材料读进上下文，即可按段落/句子/关键词定位原文与坐标。

示例：
  python3 query.py --doc paper.doc.json --summary
  python3 query.py --doc paper.doc.json --para 2
  python3 query.py --doc paper.doc.json --para 2 --sentence 3
  python3 query.py --doc paper.doc.json --grep "hedge|suggest" --limit 8
  python3 query.py --doc paper.doc.json --kinds heading
  python3 query.py --doc paper.doc.json --list     # 段落目录
"""

import argparse
import json
import re
import sys


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def norm(t):
    return re.sub(r"\s+", " ", t or "").strip()


def main():
    ap = argparse.ArgumentParser(description="按段落/句子/关键词检索 doc 模型")
    ap.add_argument("--doc", required=True, help="*.doc.json 路径")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--list", action="store_true", help="段落目录（编号/类型/首句）")
    ap.add_argument("--para", type=int, help="输出指定段落")
    ap.add_argument("--sentence", type=int, help="与 --para 连用，输出指定句子")
    ap.add_argument("--kinds", help="按类型过滤段落（如 heading,caption，逗号分隔）")
    ap.add_argument("--grep", help="关键词/正则检索")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--context", type=int, default=160)
    args = ap.parse_args()

    doc = load(args.doc)
    src = doc.get("source", {})
    stats = doc.get("stats", {})

    if args.summary or not any([args.list, args.para, args.grep]):
        print("文件：%s" % src.get("path"))
        print("类型：%s，SHA-256：%s" % (src.get("kind"), src.get("sha256")))
        print("统计：%s 段 / %s 句 / %s 词 / 语言=%s"
              % (stats.get("paragraphs"), stats.get("sentences"),
                 stats.get("words"), stats.get("language")))
        print("提示：用 --list 看段落目录；--para <n> --sentence <j> 定位单句。")
        return 0

    kinds = None
    if args.kinds:
        kinds = {k.strip() for k in args.kinds.split(",")}

    paras = doc.get("paragraphs", [])
    if args.list or kinds:
        for p in paras:
            if kinds and p.get("kind") not in kinds:
                continue
            first = (p.get("sentences") or [{}])[0].get("text", "")
            if len(first) > 60:
                first = first[:60] + "..."
            loc = ""
            if p.get("block_id"):
                loc = " p.%s %s" % (p.get("page"), p["block_id"])
            print("par%d [%s%s] %s" % (p.get("index"), p.get("kind"), loc, first))
        return 0

    if args.para is not None:
        for p in paras:
            if p.get("index") != args.para:
                continue
            loc = ""
            if p.get("block_id"):
                loc = "（p.%s, %s）" % (p.get("page"), p["block_id"])
            print("par%d [%s]%s" % (p.get("index"), p.get("kind"), loc))
            if args.sentence is not None:
                for s in p.get("sentences", []):
                    if s.get("index") == args.sentence:
                        print("s%d: %s" % (s["index"], norm(s["text"])))
                        return 0
                print("该段没有句子 s%d（共 %d 句）" % (args.sentence,
                                                        len(p.get("sentences", []))))
                return 1
            print(norm(p["text"]))
            return 0
        print("未找到段落 par%d" % args.para)
        return 1

    if args.grep:
        try:
            rx = re.compile(args.grep, re.I)
        except re.error:
            rx = re.compile(re.escape(args.grep), re.I)
        count = 0
        for p in paras:
            m = rx.search(p.get("text") or "")
            if not m:
                continue
            start = max(0, m.start() - args.context // 2)
            end = min(len(p["text"]), m.end() + args.context // 2)
            loc = ""
            if p.get("block_id"):
                loc = " p.%s %s" % (p.get("page"), p["block_id"])
            print("par%d [%s%s]: ...%s..."
                  % (p.get("index"), p.get("kind"), loc,
                     norm(p["text"][start:end])))
            count += 1
            if count >= args.limit:
                print("...（达到上限 %d 条）" % args.limit)
                return 0
        if count == 0:
            print("未找到匹配：%s" % args.grep)
            return 1
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
