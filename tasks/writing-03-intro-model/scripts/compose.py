#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
成稿与核对报告：
1. 把 Agent 稿中的 [@key] / [n] / (Author, Year) 统一为目标样式；
2. 生成 citations（按首次出现排序）与 references（只列实际引用）；
3. 导出 introduction.md / related_work.md / references.md / manuscript_section.md；
4. 生成 writing_report.md（分组、空白推导、贡献对照、证据与校验摘要）。

不改变原文语义；只做引用标记归一化与可编辑排版。
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import contract as contract_mod
import pack_builder as pb
import styles as styles_mod
import ingest as ingest_mod

PROSE_ORDER = ["introduction", "background", "research_gap", "contributions",
               "related_work", "writing_report"]


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


def _field_names(fields):
    names = {}
    for f in fields:
        std = contract_mod.resolve_standard(f["name"])
        if std and std not in names:
            names[std] = f["name"]
    return names


def _get_prose(result, fields):
    """返回 [(位置描述, 文本, getter, setter)]，顺序决定编号。"""
    names = _field_names(fields)
    out = []
    for std in PROSE_ORDER:
        name = names.get(std, std)
        val = result.get(name)
        if isinstance(val, str) and val.strip():
            out.append((name, val,
                        lambda n=name: result.get(n),
                        lambda v, n=name: result.__setitem__(n, v)))
        elif isinstance(val, list):
            for i, item in enumerate(val):
                if isinstance(item, str):
                    out.append(("%s[%d]" % (name, i), item,
                                lambda a=name, j=i: result[a][j],
                                lambda v, a=name, j=i: result[a].__setitem__(j, v)))
                elif isinstance(item, dict):
                    for key in ("text", "contribution", "content", "gap"):
                        if isinstance(item.get(key), str) and item[key].strip():
                            out.append(("%s[%d].%s" % (name, i, key), item[key],
                                        lambda it=item, k=key: it.get(k),
                                        lambda v, it=item, k=key: it.__setitem__(k, v)))
                            break
    # 契约里的未知长文本字段也做引用归一化
    seen = {x[0] for x in out}
    skip_std = {"bibliography", "paper_metadata", "sources", "evidence",
                "citations", "input_stats", "uncertainty", "status", "outline",
                "evidence_report", "review_flags"}
    for f in fields:
        name = f["name"]
        if name in seen or contract_mod.resolve_standard(name) in skip_std:
            continue
        val = result.get(name)
        if isinstance(val, str) and len(val) > 200:
            out.append((name, val,
                        lambda n=name: result.get(n),
                        lambda v, n=name: result.__setitem__(n, v)))
    return out


def _display_marker(entries, style, narrative=False):
    style = styles_mod.normalize_style(style) or "ieee"
    if style in ("ieee", "gbt7714"):
        nums = sorted({int(e.get("display_index") or e.get("index") or 0)
                       for e in entries if (e.get("display_index") or e.get("index"))})
        return "[%s]" % ", ".join(str(n) for n in nums)
    parts = []
    for e in entries:
        a = pb.short_author(e)
        y = e.get("year") or "n.d."
        parts.append("%s, %s" % (a, y))
    if narrative and len(entries) == 1:
        e = entries[0]
        return "%s (%s)" % (pb.short_author(e), e.get("year") or "n.d.")
    return "(%s)" % "; ".join(parts)


def normalize_text(text, lookup, style, order, cited, field_name):
    """替换引用标记；返回新文本。order 记录首次出现顺序。"""
    if not text:
        return text
    markers = pb.extract_markers(text)
    # 先解析，确定哪些是引用
    replacements = []
    for m in markers:
        entries = []
        if m["kind"] in ("at", "latex", "key"):
            for k in m.get("keys") or []:
                e = lookup["by_key"].get(str(k).lower())
                if e:
                    entries.append(e)
            if not entries:
                continue
        elif m["kind"] == "numeric":
            for n in m.get("numbers") or []:
                e = lookup["by_num"].get(str(n))
                if e:
                    entries.append(e)
            if not entries:
                continue
        elif m["kind"] == "author_year_group":
            ok = True
            for author, year in m.get("pairs") or []:
                cands = lookup["by_author_year"].get((author.lower(), year), [])
                if len(cands) == 1:
                    entries.append(cands[0])
                else:
                    ok = False
            if not ok or not entries:
                continue
        else:
            cands = lookup["by_author_year"].get(
                (str(m.get("author", "")).lower(), str(m.get("year", ""))), [])
            if len(cands) == 1:
                entries = cands
            else:
                continue
        # 去重、登记首次出现
        uniq = []
        for e in entries:
            if e["bibkey"] not in [x["bibkey"] for x in uniq]:
                uniq.append(e)
        for e in uniq:
            if e["bibkey"] not in cited:
                cited[e["bibkey"]] = {"entry": e, "field": field_name,
                                      "order": len(order) + 1}
                order.append(e["bibkey"])
            e = cited[e["bibkey"]]["entry"]
            if not e.get("display_index"):
                e["display_index"] = len(order)
        repl = _display_marker(uniq, style,
                               narrative=(m["kind"] in ("narrative", "author_year")))
        replacements.append((m["start"], m["end"], repl))
    # 从后往前替换
    out = text
    for start, end, repl in sorted(replacements, key=lambda x: -x[0]):
        out = out[:start] + repl + out[end:]
    return out


def compose(result, pack, case, outdir, args_work=None):
    fields = contract_mod.contract_fields(
        contract_mod.find_contract(case or {})[0] or []) if case else []
    if not fields:
        cf = Path(args_work) / "contract_fields.json" if args_work else None
        if cf and cf.exists():
            fields = load_json(str(cf))
    names = _field_names(fields)
    style = (pack.get("style") or result.get("citation_style")
             or (case or {}).get("citation_style") or "ieee")
    style = styles_mod.normalize_style(style) or "ieee"
    lang = pack.get("language") or "en"
    entries = pack.get("bibliography") or []
    lookup = pb.make_lookup(entries)
    order, cited = [], {}
    prose = _get_prose(result, fields)
    for fname, text, getter, setter in prose:
        new = normalize_text(text, lookup, style, order, cited, fname)
        if new != text:
            setter(new)

    # 若正文没有可解析标记但 Agent 已填 citations，则保留其条目并格式化
    if not order and isinstance(result.get("citations"), list):
        for c in result.get("citations") or []:
            if not isinstance(c, dict):
                continue
            k = c.get("key") or c.get("bibkey")
            e = lookup["by_key"].get(str(k).lower()) if k else None
            if e and e["bibkey"] not in cited:
                cited[e["bibkey"]] = {"entry": e, "field": "citations",
                                      "order": len(order) + 1}
                order.append(e["bibkey"])

    # 引用列表
    citations = []
    for key in order:
        e = cited[key]["entry"]
        idx = e.get("display_index") or len(citations) + 1
        e["display_index"] = idx
        citations.append({
            "key": key,
            "bibkey": key,
            "index": idx,
            "authors": e.get("authors") or [],
            "year": e.get("year"),
            "title": e.get("title") or "",
            "venue": e.get("journal") or "",
            "doi": e.get("doi") or "",
            "type": e.get("type") or "journal",
            "raw": e.get("raw") or "",
            "source": e.get("source"),
            "evidence": [{"page": e.get("ref_page"),
                          "block_id": e.get("ref_block_id"),
                          "quote": e.get("ref_quote") or e.get("raw") or ""}],
            "cited_in": [cited[key]["field"]],
            "formatted": styles_mod.format_reference(e, style),
        })
    # 同一条目在多个字段出现时合并 cited_in
    for c in citations:
        seen = []
        for fname, text, _, _ in prose:
            if c["key"] in text and fname not in seen:
                seen.append(fname)
        c["cited_in"] = seen or c["cited_in"]

    cite_field = names.get("citations")
    if cite_field:
        result[cite_field] = citations
    else:
        result["citations"] = citations

    # 文献表：只列实际引用（按样式排序）
    cited_entries = []
    for c in citations:
        e = dict(cited[c["key"]]["entry"])
        e["index"] = c["index"]
        e["formatted"] = c["formatted"]
        cited_entries.append(e)
    if style == "apa":
        cited_entries.sort(key=lambda e: (str((e.get("authors") or [""])[0]).lower(),
                                          str(e.get("year") or "")))
        for i, e in enumerate(cited_entries):
            e["display_index"] = i + 1
    bib_field = names.get("bibliography")
    if bib_field:
        result[bib_field] = cited_entries
    else:
        result["bibliography"] = cited_entries

    # 未引用条目说明
    uncited = [e["bibkey"] for e in entries
               if e["bibkey"] not in [c["key"] for c in citations]]
    if uncited:
        result.setdefault("uncertainty", []).append(
            "文献库中以下条目未被正文引用（保留在文献库，未列入 references）：%s"
            % ", ".join(uncited[:30]))

    # 重新计算 pending（citations 已填）
    result, pending = contract_mod.apply_patch(result, {}, case, pack)
    if result.get("status") == "partial" and not pending:
        result["status"] = "success"
    result.setdefault("output_files", {})
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    # 导出 Markdown
    title = (pack.get("paper") or {}).get("title") or ""
    h_intro = "引言" if lang == "zh" else "Introduction"
    h_rw = "相关工作" if lang == "zh" else "Related Work"
    h_ref = "参考文献" if lang == "zh" else "References"
    intro_name = names.get("introduction", "introduction")
    rw_name = names.get("related_work", "related_work")
    intro_text = _text_of(result.get(intro_name))
    rw_text = _text_of(result.get(rw_name))
    write_text(outdir / "introduction.md", "# %s\n\n%s\n" % (h_intro, intro_text))
    write_text(outdir / "related_work.md", "# %s\n\n%s\n" % (h_rw, rw_text))
    ref_lines = ["# %s（%s）" % (h_ref, styles_mod.STYLES.get(style, {}).get("name", style)), ""]
    for i, e in enumerate(cited_entries):
        prefix = "" if style == "apa" else "[%d] " % (i + 1)
        ref_lines.append("%s%s" % (prefix, e.get("formatted") or e.get("raw") or ""))
    write_text(outdir / "references.md", "\n".join(ref_lines) + "\n")
    combined = "# %s\n\n%s\n\n# %s\n\n%s\n" % (h_intro, intro_text, h_rw, rw_text)
    write_text(outdir / "manuscript_section.md", combined)

    report = render_report(result, pack, citations, cited_entries, uncited, style, lang)
    write_text(outdir / "writing_report.md", report)
    result["output_files"] = {
        "introduction": str(outdir / "introduction.md"),
        "related_work": str(outdir / "related_work.md"),
        "references": str(outdir / "references.md"),
        "manuscript_section": str(outdir / "manuscript_section.md"),
        "writing_report": str(outdir / "writing_report.md"),
    }
    save_json(outdir / "result.json", result)
    return result, citations, pending


def _text_of(val):
    if isinstance(val, str):
        return val
    if isinstance(val, list):
        return "\n".join(_text_of(x) for x in val)
    if isinstance(val, dict):
        for k in ("text", "contribution", "content", "gap"):
            if isinstance(val.get(k), str):
                return val[k]
    return ""


def render_report(result, pack, citations, cited_entries, uncited, style, lang):
    zh = lang == "zh"
    L = []
    L.append("# 写作核对报告（自动生成）\n")
    L.append("> 本报告由 compose.py 依据输入材料、文献库与 result.json 生成；"
             "数字与转述仍需作者最终核对。\n")
    p = pack.get("paper") or {}
    L.append("## 1. 论文与任务\n")
    L.append("- 标题：%s" % (p.get("title") or "未识别"))
    L.append("- 年份/来源：%s / %s" % (p.get("year") or "未识别", p.get("venue") or "未识别"))
    L.append("- 语言/引用样式：%s / %s" % (pack.get("language"), styles_mod.STYLES.get(style, {}).get("name", style)))
    L.append("- 输入文献库：%d 条；正文引用：%d 条；未引用：%d 条"
             % (len(pack.get("bibliography") or []), len(citations), len(uncited)))
    L.append("")

    L.append("## 2. 契约字段状态\n")
    for name, val in result.items():
        if name in ("pending_details", "change_log", "sources", "evidence",
                    "claim_ledger", "bibliography", "citations", "output_files"):
            continue
        n = len(val) if isinstance(val, (list, dict, str)) else (1 if val else 0)
        L.append("- `%s`：%s（%s）" % (name, "已填" if val else "空",
                                       "%d 项/字符" % n))
    L.append("- status：%s；pending：%s" % (result.get("status"),
                                            ", ".join(result.get("pending_fields") or []) or "无"))
    ev = result.get("evidence_report") or {}
    if ev:
        L.append("- 取证：文献库 %s 条；事实 %s 条；证据 %s 条；分组 %s；模式 %s"
                 % (ev.get("library_entries"), ev.get("source_facts"),
                    ev.get("evidence_items"), ev.get("groups"), ev.get("mode")))
    L.append("")

    L.append("## 3. 相关工作分组与比较维度\n")
    for g in result.get("related_work_groups") or []:
        if not isinstance(g, dict):
            continue
        L.append("### %s" % (g.get("group") or g.get("name") or "未命名分组"))
        L.append("- 比较维度：%s" % (g.get("dimension") or "（未填）"))
        L.append("- 成员：%s" % (", ".join(g.get("members") or []) or "（无）"))
        if g.get("what_they_do"):
            L.append("- 做法：%s" % g["what_they_do"])
        if g.get("limitations"):
            L.append("- 局限/适用条件：%s" % g["limitations"])
        elif g.get("conditions_or_limits"):
            L.append("- 局限/适用条件：%s" % g["conditions_or_limits"])
        if g.get("relation_to_this_work"):
            L.append("- 与本文关系：%s" % g["relation_to_this_work"])
        if g.get("timeline"):
            L.append("- 时间线：%s" % ", ".join(
                "%s(%s)" % (t.get("year"), t.get("key")) for t in g["timeline"]))
        if g.get("reported_strengths"):
            L.append("- 原文报告的优势：%s" % "；".join(g["reported_strengths"][:2]))
        L.append("")
    if result.get("timeline"):
        L.append("### 全局时间线\n")
        for t in result["timeline"][:40]:
            L.append("- %s：%s（%s）" % (t.get("year"), t.get("title") or t.get("key"),
                                        t.get("group")))
        L.append("")
    L.append("## 4. 研究空白推导\n")
    gaps = result.get("gap_derivation") or []
    if isinstance(gaps, list) and gaps:
        for g in gaps:
            L.append("- 空白：%s" % (g.get("gap") if isinstance(g, dict) else g))
            if isinstance(g, dict):
                L.append("  - 已引工作：%s" % (", ".join(g.get("supporting_works") or []) or "（未给）"))
                L.append("  - 本文如何填补：%s" % (", ".join(g.get("how_addressed") or []) or "（未给）"))
    elif isinstance(result.get("research_gap"), str):
        L.append(result["research_gap"])
    else:
        L.append("（未提供 gap_derivation）")
    L.append("")

    L.append("## 5. 贡献与证据对照\n")
    for cm in result.get("contribution_map") or []:
        if not isinstance(cm, dict):
            continue
        L.append("- 贡献：%s" % (cm.get("contribution") or cm.get("text") or ""))
        L.append("  - 方法/结果锚点：%s %s" % (cm.get("method_or_result_anchor") or "",
                                              cm.get("anchor_quote") or ""))
        if cm.get("figure_or_table"):
            L.append("  - 图表锚点：%s" % json.dumps(cm["figure_or_table"], ensure_ascii=False))
        L.append("  - 适用范围：%s" % (cm.get("scope_caveat") or "（未填）"))
    L.append("")

    L.append("## 6. 论断-引用-证据账本\n")
    for cl in result.get("claim_ledger") or []:
        if not isinstance(cl, dict):
            continue
        L.append("- [%s] %s" % (cl.get("status") or "supported",
                                cl.get("claim") or cl.get("text") or ""))
        if cl.get("citation_keys"):
            L.append("  - 引用：%s" % ", ".join(cl["citation_keys"]))
        for ev in cl.get("evidence") or []:
            if isinstance(ev, dict):
                L.append("  - 证据：p%s/%s “%s”" % (ev.get("page"), ev.get("block_id"),
                                                  (ev.get("quote") or "")[:140]))
    L.append("")

    L.append("## 7. 引用与元数据\n")
    L.append("| # | key | 作者 | 年份 | 标题 | 来源 |")
    L.append("|---|-----|------|------|------|------|")
    for c in citations:
        L.append("| %s | %s | %s | %s | %s | %s |" % (
            c.get("index"), c.get("key"),
            ", ".join((c.get("authors") or [])[:2]) + (" et al." if len(c.get("authors") or []) > 2 else ""),
            c.get("year"), (c.get("title") or "")[:80], c.get("venue") or ""))
    L.append("")
    if uncited:
        L.append("未被正文引用、因此未列入参考文献的条目：%s" % ", ".join(uncited))
        L.append("")

    L.append("## 8. 材料缺口与不确定项\n")
    for u in result.get("uncertainty") or []:
        L.append("- %s" % u)
    if not result.get("uncertainty"):
        L.append("- 无记录；仍需作者核对引用元数据与数字。")
    L.append("")
    L.append("### 自动标记的复核项\n")
    for fl in result.get("review_flags") or []:
        if isinstance(fl, dict):
            L.append("- [`%s`][%s] %s → %s" % (fl.get("field"), fl.get("severity"),
                                               fl.get("reason"), fl.get("action")))
    if not result.get("review_flags"):
        L.append("- 无自动标记；作者终审仍不可省略。")
    L.append("")

    L.append("## 9. 复核入口\n")
    L.append("- `result.json`：契约字段、citations、evidence、claim_ledger")
    L.append("- `introduction.md` / `related_work.md`：可编辑正文")
    L.append("- `references.md`：按 %s 格式化" % style)
    L.append("- `validation.json`：contract.py validate 的检查结果")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description="引用归一化、导出正文与核对报告")
    ap.add_argument("--result", required=True)
    ap.add_argument("--case")
    ap.add_argument("--work")
    ap.add_argument("--pack")
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    result = load_json(args.result)
    case = load_json(args.case) if args.case else {}
    pack_path = args.pack or (str(Path(args.work) / "writing_pack.json") if args.work else "")
    pack = load_json(pack_path) if pack_path and Path(pack_path).exists() else {}
    result, citations, pending = compose(result, pack, case, args.output, args.work)
    print(json.dumps({"ok": True, "status": result.get("status"),
                      "citations": len(citations),
                      "pending_fields": pending,
                      "output_files": result.get("output_files")},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
