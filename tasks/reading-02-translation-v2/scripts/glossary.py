#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
术语表构建与一致性校验（对应题面「术语稳」）。

两段式工作流：
1. extract：确定性抽取候选术语（不做翻译），生成 glossary.template.json，
   Agent 只需确认候选、填写译名（也可以增删条目）。
2. check：翻译完成后扫描全部译文，检查每个锁定译名是否被真正使用、是否出现
   多个不同写法；术语表不是“写在提示里”，而是被脚本核验的硬约束。

英文源（英译中）候选：Title Case 多词短语、全大写缩写、高频单首字母大写词；
中文源（中译英）候选：高频字 n-gram、引号术语、文中英文术语。
所有候选都是“建议”，置信度分 high/medium/low，Agent 有权删改。

用法：
  python glossary.py extract --parse paper.parse.json --out work/glossary.template.json
  python glossary.py check   --glossary work/glossary.json --result /app/output/result.json \
      --work /app/work
"""

import argparse
import json
import re
import sys
from pathlib import Path

TOOL_VERSION = "2.0.0"

# 不进入候选的常见英文停用词/非术语词
EN_STOP = {
    "the", "and", "for", "with", "that", "this", "these", "those", "from",
    "their", "they", "were", "which", "when", "where", "while", "would",
    "could", "should", "into", "onto", "upon", "such", "each", "both",
    "all", "any", "some", "most", "more", "less", "few", "other",
    "then", "than", "also", "only", "even", "still", "since", "thus",
    "hence", "via", "per", "due", "not", "are", "was", "has", "had",
    "have", "been", "its", "our", "your", "his", "her", "one", "two",
    "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "first", "second", "third", "fourth", "fifth", "figure", "fig",
    "table", "section", "sec", "equation", "eq", "appendix", "chapter",
    "et", "al", "http", "https", "www", "doi", "url", "pdf", "html",
    "csv", "xml", "json", "png", "jpg", "jpeg", "gif", "txt", "github",
    "arxiv", "ieee", "acm", "springer", "elsevier", "wiley", "january",
    "february", "march", "april", "june", "july", "august", "september",
    "october", "november", "december", "mr", "dr", "prof", "university",
    "institute", "department", "school", "college", "laboratory", "lab",
}

# 图注/章节名里的大写词不进入候选（Figure/Table/Abstract 等已含在 EN_STOP）
CN_STOP_CHARS = set("的了和是在中有一个这不我他她它们把被对从到与及或其然而因此如果那么由于但是因为所以可以能够应该没有已经正在着过之以及等等")

TITLE_CASE_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:[A-Z][A-Za-z0-9\-]+"
    r"(?:\s+(?:of|and|for|in|with|on|by|to)\s+[A-Z][A-Za-z0-9\-]+|\s+[A-Z][A-Za-z0-9\-]+)*)")
ACRONYM_RE = re.compile(r"\b[A-Z]{2,7}s?\b")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]*")
SINGLE_CAP_RE = re.compile(r"\b[A-Z][a-z][A-Za-z0-9\-]{1,}\b")
CN_RUN_RE = re.compile(r"[一-鿿]{2,}")
EN_WORD_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9\-]{3,}\b")


def norm_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


def _is_cjk(text):
    cjk = len(re.findall(r"[一-鿿]", text or ""))
    return cjk > max(15, 0.15 * max(1, len(text or "")))


def _iter_body_blocks(doc, include_references=False):
    """正文块（剔除参考文献条目与页眉页脚）；include_references 供术语回查。"""
    ref_ids = {r.get("block_id") for r in (doc.get("document", {}).get("references", []) or [])}
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("id") in ref_ids and not include_references:
                continue
            if b.get("type") in ("figure_label",):
                continue
            yield pg.get("page"), b


def _all_text(doc, include_references=False):
    return "\n".join(norm_ws(b.get("text") or "")
                     for _, b in _iter_body_blocks(doc, include_references))


def _first_occurrence(term, doc):
    """术语首次出现位置（page + block_id + 上下文）。"""
    rx = re.compile(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])",
                    re.IGNORECASE if re.search(r"[A-Za-z]", term) else 0)
    for pg, b in _iter_body_blocks(doc, include_references=True):
        text = norm_ws(b.get("text") or "")
        m = rx.search(text)
        if m:
            start = max(0, m.start() - 30)
            end = min(len(text), m.end() + 30)
            return pg, b.get("id"), text[start:end]
    return None, None, None


def extract_en_candidates(text, doc, limit=80):
    """英文源候选：多词 Title Case、缩写、高频单首字母大写词。"""
    found = {}

    def add(term, kind, confidence):
        term = " ".join(term.split())
        if (kind == "acronym" and term.endswith("s") and term[:-1].isupper()
                and len(term) > 3):
            term = term[:-1]  # GNNs / CNNs → 规范化为单数缩写
        words = [w for w in term.split() if w.lower() not in EN_STOP]
        if len(words) < 1:
            return
        term = " ".join(words)
        if len(term) < 3:
            return
        # 全大写缩写保持 high；其余单词候选降为 low 并走常见词过滤
        if len(words) == 1:
            if kind == "acronym" and term.isupper():
                confidence = "high"
            else:
                kind = "single-word"
                confidence = "low"
        entry = found.setdefault(term, {"count": 0, "kind": kind,
                                        "confidence": confidence})
        entry["count"] += 1

    for m in ACRONYM_RE.finditer(text):
        if m.group(0) in EN_STOP:
            continue
        add(m.group(0), "acronym", "high")
    for m in TITLE_CASE_RE.finditer(text):
        add(m.group(0), "multiword", "high")
    for m in SINGLE_CAP_RE.finditer(text):
        add(m.group(0), "single-word", "low")

    out = []
    # 大小写变体合并：LATEX/LaTeX/latex → 保留出现次数最多的写法
    by_lower = {}
    for term, e in found.items():
        if e["kind"] == "single-word" and e["count"] < 4:
            continue
        if e["kind"] == "multiword" and e["count"] < 2:
            continue
        if e["kind"] == "acronym" and e["count"] < 3:
            continue
        key = term.lower()
        prev = by_lower.get(key)
        if prev is None or e["count"] > prev[1]:
            by_lower[key] = (term, e["count"], e["kind"], e["confidence"])
    for key, (term, count, kind, confidence) in by_lower.items():
        # 单首字母大写词：若小写形式同样常见 → 普通词，不是术语
        if kind == "single-word":
            lower_cnt = len(re.findall(r"(?<![A-Za-z])" + re.escape(key)
                                        + r"(?![A-Za-z])", text))
            if lower_cnt >= count:
                continue
        page, bid, ctx = _first_occurrence(term, doc)
        out.append({
            "term": term,
            "count": count,
            "confidence": confidence,
            "first_page": page,
            "first_block_id": bid,
            "context": ctx,
            "translation": None,
            "note": "候选（%s），请确认并填写译名；可删除非术语条目" % kind,
        })
    # 短文本/纯文本材料：Title Case 候选很少时，补充高频小写词组（低置信度）
    if len(out) < 20:
        for n in (3, 2):
            counts = {}
            words = WORD_RE.findall(text)
            for i in range(max(0, len(words) - n + 1)):
                seq = words[i:i + n]
                lows = [w.lower() for w in seq]
                if any(w in EN_STOP for w in lows) or any(len(w) < 2 for w in lows):
                    continue
                key = " ".join(lows)
                cnt, disp = counts.get(key, (0, " ".join(seq)))
                counts[key] = (cnt + 1, disp)
            existing = {o["term"].lower() for o in out}
            for key, (cnt, disp) in counts.items():
                if cnt < 3 or key in existing:
                    continue
                page, bid, ctx = _first_occurrence(disp, doc)
                out.append({
                    "term": disp,
                    "count": cnt,
                    "confidence": "low",
                    "first_page": page,
                    "first_block_id": bid,
                    "context": ctx,
                    "translation": None,
                    "note": "候选（高频词组），请确认是否为术语并填写译名；非术语请删除",
                })
                existing.add(key)

    out.sort(key=lambda x: (-x["count"], x["term"].lower()))
    return out[:limit]


def extract_zh_candidates(text, doc, limit=80):
    """中文源候选：高频字 n-gram、引号术语、文中英文术语。"""
    found = {}
    cjk_runs = [m.group(0) for m in CN_RUN_RE.finditer(text)]
    for run in cjk_runs:
        for n in (4, 3, 2):
            for i in range(len(run) - n + 1):
                gram = run[i:i + n]
                if all(ch in CN_STOP_CHARS for ch in gram):
                    continue
                found[gram] = found.get(gram, 0) + 1
    out = []
    for gram, cnt in found.items():
        if cnt < 3:
            continue
        # 去掉被更长且同样高频的 n-gram 覆盖的短串
        dominated = any(
            other != gram and gram in other and found.get(other, 0) >= cnt
            for other in found if len(other) > len(gram))
        if dominated:
            continue
        page, bid, ctx = _first_occurrence(gram, doc)
        out.append({"term": gram, "count": cnt, "confidence": "low",
                    "first_page": page, "first_block_id": bid, "context": ctx,
                    "translation": None,
                    "note": "候选（高频字串），请确认是否为术语并填写英文译名"})
    # 引号内的术语
    for m in re.finditer(r"[“「《\"']([^”」》\"']{2,20})[”」》\"']", text):
        t = m.group(1).strip()
        if t and not any(ch in CN_STOP_CHARS for ch in t):
            if not any(o["term"] == t for o in out):
                page, bid, ctx = _first_occurrence(t, doc)
                out.append({"term": t, "count": None, "confidence": "medium",
                            "first_page": page, "first_block_id": bid,
                            "context": ctx, "translation": None,
                            "note": "候选（引号术语）"})
    # 文中英文术语
    en_cnt = {}
    for m in EN_WORD_RE.finditer(text):
        w = m.group(0)
        if w.lower() in EN_STOP:
            continue
        en_cnt[w] = en_cnt.get(w, 0) + 1
    for w, cnt in en_cnt.items():
        if cnt >= 3 and not any(o["term"] == w for o in out):
            page, bid, ctx = _first_occurrence(w, doc)
            out.append({"term": w, "count": cnt, "confidence": "medium",
                        "first_page": page, "first_block_id": bid,
                        "context": ctx, "translation": None,
                        "note": "候选（文中英文术语）"})
    out.sort(key=lambda x: (-(x["count"] or 0), x["term"]))
    return out[:limit]


def build_glossary_template(doc, src_lang="auto"):
    text = _all_text(doc)
    lang = src_lang
    if lang == "auto":
        lang = "zh" if _is_cjk(text) else "en"
    if lang == "zh":
        terms = extract_zh_candidates(text, doc)
    else:
        terms = extract_en_candidates(text, doc)
    return {
        "tool": "glossary",
        "tool_version": TOOL_VERSION,
        "source": doc.get("source", {}).get("path"),
        "source_language": lang,
        "candidate_count": len(terms),
        "terms": terms,
    }


def _regex_term(term, lang):
    """中文词按子串匹配；ASCII 词按词边界匹配（忽略大小写）。
    lang 参数保留兼容：无论翻译方向，含中文的词用子串，英文词用词边界。"""
    if re.search(r"[一-鿿]", term):
        return re.compile(re.escape(term))
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])",
                      re.IGNORECASE)


def check_glossary(glossary, segments, lang="auto"):
    """检查锁定译名在全部译文中是否被真正使用、是否一致。
    返回报告 dict；segments 为 [{source, translation, segment_id}]。"""
    terms = [t for t in (glossary.get("terms") or [])
             if (t.get("translation") or "").strip()]
    sources = [s.get("source") or "" for s in segments]
    translations = [s.get("translation") or "" for s in segments]
    src_all = "\n".join(sources)
    tr_all = "\n".join(translations)
    if lang == "auto":
        lang = "en" if not _is_cjk(src_all) else "zh"

    unused, under_used, left_untranslated, consistent = [], [], [], 0
    for t in terms:
        term = t["term"]
        tr = t["translation"].strip()
        src_cnt = len(_regex_term(term, lang).findall(src_all))
        tr_cnt = len(_regex_term(tr, lang).findall(tr_all))
        kept = tr.lower() == term.lower()  # 专名/缩写保留原文的约定
        if kept:
            # 保留原文：译文中的源术语出现即视为一致使用，不再报“疑似漏译”
            if tr_cnt > 0 or src_cnt == 0:
                consistent += 1
            elif src_cnt > 0:
                unused.append({"term": term, "translation": tr,
                               "source_occurrences": src_cnt,
                               "note": "保留原文的术语未出现在任何译文中"})
            continue
        # 译文中仍保留源术语 = 疑似漏译（人名/引用除外，人工复核）
        left = len(_regex_term(term, lang).findall(tr_all))
        if tr_cnt == 0 and src_cnt > 0:
            unused.append({"term": term, "translation": tr,
                           "source_occurrences": src_cnt})
        elif 0 < tr_cnt < src_cnt:
            under_used.append({"term": term, "translation": tr,
                               "source_occurrences": src_cnt,
                               "used": tr_cnt,
                               "note": "译文出现次数少于原文，可能有词形变化或漏译，需人工核对"})
        elif left > 0:
            left_untranslated.append({"term": term, "translation": tr,
                                      "left_in_target": left,
                                      "note": "译文中仍出现源术语，可能是专名保留或漏译，需人工核对"})
        else:
            consistent += 1
    return {
        "terms_checked": len(terms),
        "consistent": consistent,
        "unused": unused,
        "under_used": under_used,
        "left_untranslated": left_untranslated,
        "ok": not unused,
    }


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def _segments_from_result_or_work(result, work_dir):
    """从 result.json 或 work/*.segments.json 取 {source, translation, segment_id}。"""
    for key, val in (result or {}).items():
        if isinstance(val, list) and val and isinstance(val[0], dict) \
                and "source" in val[0] and "segment_id" in val[0]:
            return val, "result"
    for p in sorted(Path(work_dir).rglob("*.segments.json")):
        data = load_json(p)
        segs = data.get("segments") or []
        if segs and "source" in segs[0]:
            return segs, str(p)
    return [], "none"


def cmd_extract(args):
    doc = load_json(args.parse)
    tpl = build_glossary_template(doc, args.src_lang)
    save_json(args.out, tpl)
    md_path = Path(args.out).with_suffix(".md")
    lines = ["# 术语候选表（示例，请确认后填写译名）", ""]
    for t in tpl["terms"]:
        lines.append("- [%s] `%s` ×%s（p.%s, %s）：%s"
                    % (t["confidence"], t["term"], t["count"],
                       t["first_page"], t["first_block_id"], t["context"] or ""))
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "out": args.out, "source_language": tpl["source_language"],
                      "candidates": len(tpl["terms"])}, ensure_ascii=False, indent=1))
    return 0


def cmd_check(args):
    glossary = load_json(args.glossary)
    result = load_json(args.result)
    segments, seg_src = _segments_from_result_or_work(result, args.work or ".")
    report = check_glossary(glossary, segments)
    report["segments_source"] = seg_src
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser(description="术语表构建与一致性校验")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("extract", help="抽取候选术语生成模板")
    p.add_argument("--parse", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--src-lang", choices=["auto", "en", "zh"], default="auto")

    p = sub.add_parser("check", help="校验锁定译名在译文中的使用一致性")
    p.add_argument("--glossary", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--work", default=None)

    args = ap.parse_args()
    if args.cmd == "extract":
        return cmd_extract(args)
    if args.cmd == "check":
        return cmd_check(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
