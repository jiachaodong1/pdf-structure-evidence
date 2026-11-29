#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
翻译段落构建器：把 pdf_structure 的解析结果切成带证据的翻译单元。

设计目标（对应题面「段落全」「可核验」）：
- 每个翻译单元 = 一个正文块（或整表/整条参考文献），保留 page + block_id / artifact_id + bbox；
- segment_id 全篇唯一且按阅读顺序编号，翻译时按 id 顺序推进，不漏段、不重复；
- 跨页/跨栏的段落接续用 continues_from 标记，翻译时合并上下文、但证据仍分两段保留；
- 表格/参考文献的内容块不再单独成段（避免重复翻译），归属关系记录在 covered_blocks；
- coverage 检查保证：每个正文块恰好属于一个翻译单元，全量字符可回查。

用法：
  python segments.py build --parse paper.parse.json --out work/paper.segments.json
  python segments.py view  --segments work/paper.segments.json --from s1 --to s20
  python segments.py view  --segments work/paper.segments.json --limit 15 --offset 30
  python segments.py merge --segments work/paper.segments.json \
      --patch work/answers.json --out work/answers.full.json
  python segments.py coverage --segments work/paper.segments.json
"""

import argparse
import json
import re
import sys
from pathlib import Path

TOOL_VERSION = "1.0.0"

# 句子结束标点（用于跨页接续判断）
ENDS_SENTENCE = re.compile(r"[.!?…:;\"')\]]\s*$")
# 以数字引用结尾也视为句子边界：……[12] 或 ……(3)
ENDS_REF = re.compile(r"(?:\[\d+(?:\s*[,–-]\s*\d+)*\]|\(\d{1,3}[a-z]?\))\s*$", re.I)
STARTS_LOWER = re.compile(r"^[a-z]")

# 表格覆盖判定：块文本过短（<5 字符）不做“被表格覆盖”判定，避免单字母误匹配
MIN_COVER_CHARS = 5


def norm_ws(text):
    """折叠空白，便于比较与渲染。"""
    return re.sub(r"\s+", " ", text or "").strip()


def _covered_by_table(block_text, tables):
    """块文本是否完整出现在某张表格的 Markdown 中（则被表格翻译单元覆盖）。"""
    t = norm_ws(block_text)
    if not t or len(t) < MIN_COVER_CHARS:
        return None
    for tab in tables:
        md = norm_ws(tab.get("markdown") or "")
        if md and t in md:
            return tab
    return None


def build_segments(doc):
    """从解析结果构建翻译单元列表。返回 (segments, stats)。"""
    tables = doc.get("tables", []) or []
    refs = doc.get("document", {}).get("references", []) or []
    formulas = doc.get("formulas", []) or []
    formula_by_text = {norm_ws(f.get("text") or ""): f for f in formulas}

    # 参考文献条目：解析器的 block_id 归属可能偏移一格，这里按文本重定位到真实块；
    # 同一块可含多条参考文献，因此按块分组。
    blocks_by_page = {pg.get("page"): pg.get("blocks", []) for pg in doc.get("pages", [])}
    refs_by_block = {}
    for r in refs:
        bid = r.get("block_id")
        target = norm_ws(r.get("text") or "")[:80]
        for pg, blocks in blocks_by_page.items():
            for b in blocks:
                if target and target in norm_ws(b.get("text") or ""):
                    r = dict(r)
                    r["block_id"] = b.get("id")
                    r["page"] = pg
                    bid = b.get("id")
                    break
            else:
                continue
            break
        if bid:
            refs_by_block.setdefault(bid, []).append(r)

    segs = []
    emitted_tables = set()
    covered_by = {}  # block_id -> table artifact_id
    block_seen = set()

    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            bid = b.get("id")
            btype = b.get("type")
            btext = b.get("text") or ""
            if not bid:
                continue
            block_seen.add(bid)

            # 1) 参考文献块 → 归属参考文献翻译单元（同块多条分别成段）
            if bid in refs_by_block:
                for r in refs_by_block[bid]:
                    segs.append({
                        "type": "reference",
                        "page": r.get("page", pg.get("page")),
                        "block_id": bid,
                        "ref_index": r.get("index"),
                        "source": r.get("text") or btext,
                        "flags": ["保留原文"],
                })
                continue

            # 2) 表格内容块 → 归属整表翻译单元（只在该表首个块位置出现一次）
            tab = _covered_by_table(btext, tables)
            if tab is not None:
                covered_by[bid] = tab.get("id")
                if tab.get("id") not in emitted_tables:
                    emitted_tables.add(tab.get("id"))
                    segs.append({
                        "type": "table",
                        "page": tab.get("page"),
                        "artifact_id": tab.get("id"),
                        "bbox": tab.get("bbox"),
                        "caption": tab.get("caption"),
                        "continued_from_table": tab.get("continued_from"),
                        "source": tab.get("markdown") or "",
                        "covered_blocks": [bid],
                    })
                else:
                    # 已发出的表：把后续覆盖块并入 covered_blocks
                    for s in reversed(segs):
                        if s.get("artifact_id") == tab.get("id"):
                            s["covered_blocks"].append(bid)
                            break
                continue

            # 3) 普通块 → 独立翻译单元
            seg_type = btype if btype in ("heading", "caption", "footnote", "formula") else "para"
            item = {
                "type": seg_type,
                "page": pg.get("page"),
                "block_id": bid,
                "bbox": b.get("bbox"),
                "source": btext,
            }
            if seg_type == "formula":
                item["flags"] = ["保留原式"]
                f = formula_by_text.get(norm_ws(btext))
                if f:
                    item["artifact_id"] = f.get("id")
                    item["formula_number"] = f.get("number")
            if seg_type == "para" and len(norm_ws(btext)) < MIN_COVER_CHARS:
                item["flags"] = ["短块"]
            segs.append(item)

    # 4) 没有正文块落入的表格（纯图片表等）：按页补充
    for tab in tables:
        if tab.get("id") not in emitted_tables:
            segs.append({
                "type": "table",
                "page": tab.get("page"),
                "artifact_id": tab.get("id"),
                "bbox": tab.get("bbox"),
                "caption": tab.get("caption"),
                "continued_from_table": tab.get("continued_from"),
                "source": tab.get("markdown") or "",
                "covered_blocks": [],
            })
            emitted_tables.add(tab.get("id"))

    # 5) 阅读顺序编号 + 跨页/跨栏接续标记
    for i, s in enumerate(segs):
        s["segment_id"] = "s%d" % (i + 1)
        s["char_count"] = len(norm_ws(s.get("source") or ""))
        if s.get("type") in ("para",) and i > 0:
            prev = segs[i - 1]
            prev_src = norm_ws(prev.get("source") or "")
            cur_src = norm_ws(s.get("source") or "")
            if (prev.get("type") in ("para",) and prev_src
                    and not ENDS_SENTENCE.search(prev_src)
                    and not ENDS_REF.search(prev_src)
                    and cur_src and STARTS_LOWER.match(cur_src)):
                s["continues_from"] = prev["segment_id"]

    stats = {
        "segments": len(segs),
        "total_chars": sum(s["char_count"] for s in segs),
        "by_type": {},
        "continuing": sum(1 for s in segs if "continues_from" in s),
        "blocks_covered": len(block_seen),
        "blocks_in_tables": len(covered_by),
    }
    for s in segs:
        stats["by_type"][s["type"]] = stats["by_type"].get(s["type"], 0) + 1
    return segs, stats


def coverage_report(doc, segs):
    """覆盖检查：每个正文块必须恰好属于一个翻译单元（直接或 covered_blocks）。
    表格/参考文献单元按设计覆盖多个块，不计入“重复”。"""
    seg_by_block = {}
    seg_type = {}
    for s in segs:
        if s.get("block_id"):
            seg_by_block[s["block_id"]] = s["segment_id"]
            seg_type[s["segment_id"]] = s["type"]
        for bid in s.get("covered_blocks", []):
            seg_by_block[bid] = s["segment_id"]
            seg_type[s["segment_id"]] = s["type"]
    uncovered = []
    duplicated = set()
    seen = set()
    total = 0
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            total += 1
            bid = b.get("id")
            owner = seg_by_block.get(bid)
            if owner is None:
                uncovered.append(bid)
            elif owner in seen and seg_type.get(owner) not in ("table", "reference"):
                duplicated.add(owner)
            else:
                seen.add(owner)
    return {
        "total_blocks": total,
        "uncovered_blocks": uncovered,
        "duplicated_segments": sorted(duplicated),
        "ok": not uncovered and not duplicated,
    }


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def cmd_build(args):
    doc = load_json(args.parse)
    segs, stats = build_segments(doc)
    cov = coverage_report(doc, segs)
    out = {
        "tool": "segments",
        "tool_version": TOOL_VERSION,
        "source": doc.get("source", {}).get("path"),
        "segments": segs,
        "stats": stats,
        "coverage": cov,
    }
    save_json(args.out, out)
    print(json.dumps({"ok": True, "out": args.out, "stats": stats,
                      "coverage": cov}, ensure_ascii=False, indent=1))
    return 0 if cov["ok"] else 1


def _sid_index(segs, sid, default):
    """段号 → 列表下标：优先精确匹配，其次按末尾 sN 数字（兼容 d2-s5 前缀）。"""
    if sid is None:
        return default
    for i, s in enumerate(segs):
        if str(s.get("segment_id")) == str(sid):
            return i
    m = re.search(r"s(\d+)\s*$", str(sid))
    if m:
        return max(0, int(m.group(1)) - 1)
    return default


def _range_slice(segs, frm, to):
    if not frm and not to:
        return segs
    start = _sid_index(segs, frm, 0)
    end = _sid_index(segs, to, len(segs))
    if to:
        end = min(len(segs), end + 1)
    return segs[start:end]


def cmd_view(args):
    data = load_json(args.segments)
    segs = data.get("segments", [])
    if args.frm or args.to:
        segs = _range_slice(segs, args.frm, args.to)
    elif args.offset or args.limit:
        segs = segs[args.offset: args.offset + args.limit]
    elif args.only_untranslated:
        segs = [s for s in segs if not (s.get("translation") or "").strip()]
    elif args.grep:
        try:
            rx = re.compile(args.grep, re.I)
        except re.error:
            rx = re.compile(re.escape(args.grep), re.I)
        segs = [s for s in segs if rx.search(s.get("source") or "")]
    for s in segs:
        extra = ""
        if s.get("continues_from"):
            extra += " 接续自 %s" % s["continues_from"]
        if s.get("artifact_id"):
            extra += " artifact=%s" % s["artifact_id"]
        if s.get("ref_index") is not None:
            extra += " 文献[%s]" % s["ref_index"]
        flags = (" flags=" + ",".join(s.get("flags", []))) if s.get("flags") else ""
        print("[%s] %s p.%s %s (%d 字符)%s%s"
              % (s["segment_id"], s["type"], s.get("page"),
                 s.get("block_id") or "-", s.get("char_count", 0), extra, flags))
        print("原文: %s" % norm_ws(s.get("source") or ""))
        tr = (s.get("translation") or "").strip()
        print("译文: %s" % (tr if tr else "（未译）"))
        if s.get("notes"):
            print("依据: %s" % s["notes"])
        print()
    return 0


def cmd_export(args):
    """导出待译 JSON 模板：每个 segment 一行，translation 留空，供 Agent 批量填写。"""
    data = load_json(args.segments)
    segs = data.get("segments", [])
    if args.frm or args.to:
        segs = _range_slice(segs, args.frm, args.to)
    items = []
    for s in segs:
        if args.only_untranslated and (s.get("translation") or "").strip():
            continue
        items.append({
            "segment_id": s["segment_id"],
            "type": s.get("type"),
            "page": s.get("page"),
            "block_id": s.get("block_id") or s.get("artifact_id"),
            "source": s.get("source"),
            "translation": "",
            "notes": "",
            "flags": [],
        })
    out = {
        "_instructions": "为每个 segment 填写 translation；notes/flags 可选。"
                         "完成后运行 segments.py merge，再 contract.py apply；"
                         "不要改 segment_id，不要漏段。",
        "translated_segments": items,
        "glossary": [],
        "verification": {},
    }
    save_json(args.out, out)
    print(json.dumps({"ok": True, "out": args.out, "segments": len(items)},
                     ensure_ascii=False, indent=1))
    return 0


def cmd_merge(args):
    """把 Agent 的补丁（segment_id + translation）按 segment_id 并入全量段落，
    生成 answers.json 可直接 apply 的完整 translated_segments。"""
    data = load_json(args.segments)
    patch = load_json(args.patch)
    segs = data.get("segments", [])
    patch_items = []
    for key, val in patch.items():
        if isinstance(val, list) and val and isinstance(val[0], dict) \
                and "segment_id" in val[0]:
            patch_items = val
            patch_key = key
            break
    else:
        print(json.dumps({"ok": False, "error":
                          "patch 中未找到按 segment_id 组织的译文列表"}, ensure_ascii=False))
        return 1
    by_id = {it.get("segment_id"): it for it in patch_items}
    full = []
    translated = 0
    for s in segs:
        sid = s["segment_id"]
        item = dict(s)
        item.pop("covered_blocks", None)
        upd = by_id.get(sid)
        if upd:
            # 空值硬化：补丁显式写 null 时归一为空字符串，避免 null 穿透到结果
            translation = upd.get("translation")
            item["translation"] = "" if translation is None else translation
            if upd.get("notes") is not None:
                item["notes"] = upd["notes"]
            flags = list(s.get("flags") or [])
            for f in (upd.get("flags") or []):
                if f not in flags:
                    flags.append(f)
            item["flags"] = flags
            if (item.get("translation") or "").strip():
                translated += 1
        else:
            item["translation"] = ""
            flags = list(s.get("flags") or [])
            if "未译" not in flags:
                flags.append("未译")
            item["flags"] = flags
        full.append(item)
    out_patch = dict(patch)
    out_patch[patch_key] = full
    out_patch["_merge_stats"] = {
        "segments": len(full), "translated": translated,
        "untranslated": len(full) - translated,
        "coverage": round(translated / len(full), 4) if full else 0,
    }
    save_json(args.out, out_patch)
    print(json.dumps({"ok": True, "out": args.out, "patch_key": patch_key,
                      "merge_stats": out_patch["_merge_stats"]},
                     ensure_ascii=False, indent=1))
    return 0


def cmd_coverage(args):
    data = load_json(args.segments)
    segs = data.get("segments", [])
    cov = data.get("coverage", {})
    # 已译统计
    translated = sum(1 for s in segs if (s.get("translation") or "").strip())
    print(json.dumps({"ok": cov.get("ok"), "coverage": cov,
                      "translated": translated, "total": len(segs)},
                     ensure_ascii=False, indent=1))
    return 0 if cov.get("ok") else 1


def main():
    ap = argparse.ArgumentParser(description="翻译段落构建与浏览")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("build", help="从 parse.json 构建翻译单元")
    p.add_argument("--parse", required=True)
    p.add_argument("--out", required=True)

    p = sub.add_parser("view", help="按范围/关键词查看翻译单元")
    p.add_argument("--segments", required=True)
    p.add_argument("--from", dest="frm", default=None, help="起始 segment_id（含）")
    p.add_argument("--to", default=None, help="结束 segment_id（含）")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--only-untranslated", action="store_true")
    p.add_argument("--grep", default=None)

    p = sub.add_parser("export", help="导出待译 JSON 模板（translation 留空）")
    p.add_argument("--segments", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--from", dest="frm", default=None, help="起始 segment_id（含）")
    p.add_argument("--to", default=None, help="结束 segment_id（含）")
    p.add_argument("--only-untranslated", action="store_true")

    p = sub.add_parser("merge", help="把译文补丁并入全量段落")
    p.add_argument("--segments", required=True)
    p.add_argument("--patch", required=True)
    p.add_argument("--out", required=True)

    p = sub.add_parser("coverage", help="段落覆盖检查")
    p.add_argument("--segments", required=True)

    args = ap.parse_args()
    if args.cmd == "build":
        return cmd_build(args)
    if args.cmd == "view":
        return cmd_view(args)
    if args.cmd == "export":
        return cmd_export(args)
    if args.cmd == "merge":
        return cmd_merge(args)
    if args.cmd == "coverage":
        return cmd_coverage(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
