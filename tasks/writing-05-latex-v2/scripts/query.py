#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
检索 LaTeX 分析结果与源码语料，避免整份读取大文件。

示例：
  python3 query.py --summary
  python3 query.py --errors --severity error
  python3 query.py --warnings
  python3 query.py --structure
  python3 query.py --section Methods
  python3 query.py --grep "undefined" --limit 8
  python3 query.py --cites
  python3 query.py --refs
  python3 query.py --tables
  python3 query.py --file main.tex --line 42 --context 4
"""

import argparse
import json
from pathlib import Path


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def print_json(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description="检索 LaTeX 分析结果")
    ap.add_argument("--analysis", default="/app/work/analysis/analysis.json")
    ap.add_argument("--corpus", default="/app/work/corpus.json")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--errors", action="store_true")
    ap.add_argument("--warnings", action="store_true")
    ap.add_argument("--structure", action="store_true")
    ap.add_argument("--section", default=None)
    ap.add_argument("--grep", default=None)
    ap.add_argument("--cites", action="store_true")
    ap.add_argument("--refs", action="store_true")
    ap.add_argument("--tables", action="store_true")
    ap.add_argument("--figures", action="store_true")
    ap.add_argument("--file", default=None)
    ap.add_argument("--line", type=int, default=None)
    ap.add_argument("--context", type=int, default=3)
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--severity", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    analysis = load_json(args.analysis, {}) or {}
    corpus = (load_json(args.corpus, {}) or {}).get("texts", {})
    out = {}
    done = False

    if args.summary:
        out["summary"] = {
            "main_file": analysis.get("main_file"),
            "documentclass": analysis.get("documentclass"),
            "counts": analysis.get("counts"),
            "top_issues": [
                {"severity": i.get("severity"), "category": i.get("category"),
                 "file": i.get("file"), "line": i.get("line"),
                 "message": i.get("message")}
                for i in (analysis.get("issues") or [])
                if i.get("severity") == "error"][:10],
        }
        done = True
    if args.errors:
        issues = [i for i in (analysis.get("issues") or [])
                  if i.get("severity") in ("error", "warning")]
        if args.severity:
            issues = [i for i in issues if i.get("severity") == args.severity]
        out["errors"] = issues[:args.limit]
        done = True
    if args.warnings:
        out["warnings"] = [i for i in (analysis.get("issues") or [])
                           if i.get("severity") == "warning"][:args.limit]
        done = True
    if args.structure:
        out["structure"] = {
            "documentclass": analysis.get("documentclass"),
            "counts": analysis.get("counts"),
            "packages": sorted({p.get("name") for p in (analysis.get("packages") or [])
                                if p.get("name")}),
            "sections": [{"level": s.get("level"), "title": s.get("title"),
                          "line": s.get("line"), "file": s.get("file")}
                         for s in (analysis.get("sections") or [])],
        }
        done = True
    if args.section:
        needle = args.section.lower()
        out["sections"] = [s for s in (analysis.get("sections") or [])
                           if needle in (s.get("title") or "").lower()
                           or needle in (s.get("label") or "").lower()][:args.limit]
        done = True
    if args.cites:
        out["citations"] = (analysis.get("citations") or [])[:args.limit]
        out["bib_entries"] = (analysis.get("bib_entries") or [])[:args.limit]
        done = True
    if args.refs:
        out["labels"] = (analysis.get("labels") or [])[:args.limit]
        out["references"] = (analysis.get("references") or [])[:args.limit]
        done = True
    if args.tables:
        out["tables"] = (analysis.get("tables") or [])[:args.limit]
        done = True
    if args.figures:
        out["figures"] = (analysis.get("figures") or [])[:args.limit]
        done = True
    if args.grep:
        hits = []
        needle = args.grep
        for path, text in corpus.items():
            for i, line in enumerate(str(text).splitlines(), 1):
                if needle in line:
                    hits.append({"path": path, "line": i,
                                 "text": line.strip()[:240]})
                    if len(hits) >= args.limit:
                        break
            if len(hits) >= args.limit:
                break
        out["grep"] = {"pattern": needle, "hits": hits}
        done = True
    if args.file:
        text = corpus.get(args.file)
        if text is None:
            for k, v in corpus.items():
                if Path(k).name == Path(args.file).name:
                    text = v
                    break
        if text is None:
            out["file"] = {"error": "未找到文件：%s" % args.file,
                           "available": list(corpus)}
        else:
            lines = str(text).splitlines()
            if args.line:
                start = max(1, args.line - args.context)
                end = min(len(lines), args.line + args.context)
                out["file"] = {"path": args.file, "line": args.line,
                               "snippet": [{"line": i, "text": lines[i - 1]}
                                           for i in range(start, end + 1)]}
            else:
                out["file"] = {"path": args.file, "lines": len(lines),
                               "head": lines[:args.limit]}
        done = True

    if not done:
        out["summary"] = analysis.get("counts") or {}
        out["hint"] = "使用 --summary/--errors/--structure/--grep/--cites/--refs/--file"
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
