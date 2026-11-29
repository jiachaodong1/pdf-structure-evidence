#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
参考文献样式格式化器（v2）：APA 7th / GB/T 7714-2015（顺序编码制）/ IEEE。

v2 相对 v1 的变化：
- 增加样式显示名（display），供 style_used 字段直接使用；
- 增加 APA 正文著者-出版年标记的渲染（用于引用样式转换）；
- 增加条目排序键（APA 按第一作者字母序；数字制按引用顺序）；
- GB/T 7714 的 DOI 按 “. DOI: xxx.” 输出，类型标识覆盖预印本/网页。

只做字符串级格式化，不改写作者姓名大小写、不改标题大小写（避免失真）。
缺失字段按各样式规则省略，由 citation_analyzer 生成 incomplete_entry 提示。
"""

import re

STYLES = {
    "apa": {
        "name": "APA 7th (American Psychological Association)",
        "display": "APA 7th",
        "in_text": "著者-出版年制：(Author, Year)；上标数字常见但非规范",
        "notes": "作者全部著录（≥21 人时著录前 19 人 + … + 末位）；"
                 "页码用连接号；DOI 以 https://doi.org/ 形式给出；文献表按第一作者字母序。",
    },
    "gbt7714": {
        "name": "GB/T 7714-2015 顺序编码制",
        "display": "GB/T 7714-2015 顺序编码制",
        "in_text": "顺序编码制：正文按引用先后用上标或方括号 [n] 编号，文末按序排列",
        "notes": "英文作者姓全大写、名首字母缩写（SMITH J A）；≤3 人全著录，"
                 ">3 人著录前 3 人加 “, et al”；文献类型标识 [J]/[C]/[M]/[D]/[EB/OL]。",
    },
    "ieee": {
        "name": "IEEE Reference Guide",
        "display": "IEEE Reference Guide (numeric)",
        "in_text": "顺序编码制：正文方括号 [n]（上标或行内），文末按引用先后编号",
        "notes": "作者名缩写在前、姓在后（F. M. Surname）；"
                 "2 人用 and，3 人及以上用逗号 + and；>6 人 et al.；文献表按引用先后编号。",
    },
}

STYLE_HINTS = {
    "ieee": [r"\bieee\b", r"顺序编码", r"numbered", r"numeric citation",
             r"numeric style"],
    "gbt7714": [r"gb[\s/]?t\s*7714", r"gbt7714", r"国标", r"参考文献著录规则",
                r"gb 7714"],
    "apa": [r"\bapa\b", r"american psychological association",
            r"author[\-–—]?date", r"著者[\-–—]?出版年", r"著者[\-–—]?年份",
            r"author[\-–—]?year"],
}


def normalize_style(name):
    """把任意样式名归一化到 apa/gbt7714/ieee；未知时返回 None。"""
    if not name:
        return None
    s = str(name).strip().lower()
    if re.search(r"apa\b", s) or "american psychological" in s or "著者" in s:
        return "apa"
    if re.search(r"gb[\s/]?t", s) or "7714" in s or "国标" in s or "顺序编码" in s:
        return "gbt7714"
    if re.search(r"ieee", s) or "numeric" in s or "numbered" in s:
        return "ieee"
    return None


def display_name(style):
    """样式显示名（用于 style_used 字段）。"""
    key = normalize_style(style)
    return STYLES.get(key, {}).get("display", str(style))


def is_numeric_style(style):
    return normalize_style(style) in ("ieee", "gbt7714")


def _initials(init_str):
    """'F. M.' -> ['F', 'M']；全名取首字母。"""
    out = []
    for p in re.split(r"[.\s]+", init_str or ""):
        p = p.strip().strip(".")
        if not p:
            continue
        out.append(p[:1])
    return out


def _split_author(a):
    """作者串 -> (姓, 名缩写) 或 (全名, None)；中文名原样返回。"""
    a = (a or "").strip()
    if not a:
        return None
    if re.search(r"[一-鿿]", a):
        return (a, None)
    m = re.match(r"^([A-Z][A-Za-z'’\-]+),\s*(.+)$", a)
    if m:
        return (m.group(1), _initials(m.group(2)))
    # "F. M. Surname" 顺序
    m = re.match(r"^((?:[A-Z]\.\s*)+)\s*([A-Z][A-Za-z'’\-]+)$", a)
    if m:
        return (m.group(2), _initials(m.group(1)))
    # 机构作者（末词为 Authors/Group 等）整体保留
    if a.split() and a.split()[-1].lower() in (
            "authors", "author", "consortium", "group", "team",
            "collaboration"):
        return (a, None)
    # "Given Family" 顺序（PDF/ACM 文献表常见）：末词为姓，其余为首字母
    m = re.match(r"^([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\s+"
                 r"([A-Z][A-Za-z'’\-]+)$", a)
    if m:
        return (m.group(2), _initials(m.group(1)))
    if re.match(r"^[A-Z][A-Za-z'’\-]+$", a):
        return (a, None)
    return (a, None)


def _authors_list(entry):
    return [x for x in (entry or {}).get("authors") or [] if x]


def _apa_author(a):
    p = _split_author(a)
    if not p:
        return a
    surname, initials = p
    if initials is None:
        return surname
    return "%s, %s." % (surname, ".".join(initials))


def _ieee_author(a):
    p = _split_author(a)
    if not p:
        return a
    surname, initials = p
    if initials is None:
        return surname
    return "%s %s" % (" ".join("%s." % i for i in initials), surname)


def _gbt_author(a):
    p = _split_author(a)
    if not p:
        return a
    surname, initials = p
    if re.search(r"[一-鿿]", surname):
        return surname
    if initials is None:
        return surname.upper()
    return "%s %s" % (surname.upper(), " ".join(initials))


def _join_authors(authors, fmt, max_authors=6, et_al_suffix="et al.",
                  ampersand=False):
    """按样式规则拼接作者列表（IEEE 6 / APA 20 上限；APA 用 &，其余用 and）。"""
    if not authors:
        return ""
    parts = [fmt(a) for a in authors if fmt(a)]
    if not parts:
        return ""
    sep = "&" if ampersand else "and"
    if len(parts) > max_authors:
        return "%s %s" % (", ".join(parts[:max_authors]), et_al_suffix)
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        if ampersand:
            return "%s, %s %s" % (parts[0], sep, parts[1])
        return "%s %s %s" % (parts[0], sep, parts[1])
    return "%s, %s %s" % (", ".join(parts[:-1]), sep, parts[-1])


def _type_tag(e, style):
    if style != "gbt7714":
        return ""
    t = (e.get("type") or "journal").lower()
    return {"journal": "[J]", "conference": "[C]", "book": "[M]",
            "thesis": "[D]", "preprint": "[EB/OL]", "web": "[EB/OL]",
            "report": "[R]", "other": "[Z]"}.get(t, "[Z]")


def _doi_suffix(doi):
    if not doi:
        return ""
    return str(doi).rstrip(".,;)]")


def _pages(e):
    return e.get("pages") or ""


def _year(e):
    y = str(e.get("year") or "")
    return y + str(e.get("year_suffix") or "")


def _title(e):
    return (e.get("title") or "").strip().strip(".\"'“”")


def _journal(e):
    return (e.get("journal") or "").strip().strip("., ")


def _vol_issue_pages(e, style):
    v = e.get("volume") or ""
    i = e.get("issue") or ""
    p = _pages(e)
    if style == "ieee":
        out = []
        if v:
            out.append("vol. %s" % v)
        if i:
            out.append("no. %s" % i)
        if p:
            out.append("pp. %s" % p)
        return ", ".join(out)
    if style == "apa":
        if not v:
            return p.replace("-", "–") if p else ""
        s = "*%s*" % v
        if i:
            s += "(%s)" % i
        if p:
            s += ", %s" % p.replace("-", "–")
        return s
    # gbt7714
    if not v:
        return ""
    s = "%s" % v
    if i:
        s += "(%s)" % i
    if p:
        s += ": %s" % p
    return s


def format_reference(entry, style):
    """把条目格式化成目标样式字符串。缺失字段按样式省略（不回填猜测值）。"""
    style = normalize_style(style) or "ieee"
    e = entry or {}
    authors = _authors_list(e)
    year = _year(e)
    title = _title(e)
    journal = _journal(e)
    pages = _pages(e)
    doi = _doi_suffix(e.get("doi") or "")
    vip = _vol_issue_pages(e, style)
    t = (e.get("type") or "journal").lower()

    if style == "ieee":
        if len(authors) > 6:
            s = "%s et al." % _ieee_author(authors[0])
        else:
            s = _join_authors(authors, _ieee_author, 6) or ""
        if t == "book":
            seg = [x for x in [s, ("*%s*." % title if title else ""),
                               (journal + "." if journal else ""), year,
                               ("doi: %s" % doi if doi else "")] if x]
            return " ".join(seg).rstrip(".") + "."
        if t == "preprint":
            arx = ""
            if "arxiv" in journal.lower():
                m = re.search(r"arxiv[:\s]*([\d.]+)", journal, re.I)
                arx = " arXiv:%s" % m.group(1) if m else ""
            core = '"%s"' % title if title else ""
            s = ", ".join(x for x in [s, core, ("arXiv preprint%s" % arx), year]
                          if x)
        else:
            seg = []
            if s:
                seg.append(s)
            if title:
                seg.append('"%s"' % title)
            if journal:
                seg.append("*%s*" % journal)
            if vip:
                seg.append(vip)
            if year:
                seg.append(year)
            if doi:
                seg.append("doi: %s" % doi)
            s = ", ".join(seg)
        return "%s." % s.rstrip(", ")

    if style == "apa":
        if len(authors) > 20:
            s = "%s, … %s" % (", ".join(_apa_author(a)
                                        for a in authors[:19]),
                              _apa_author(authors[-1]))
        else:
            s = _join_authors(authors, _apa_author, 20, ampersand=True)
        if not s and title:
            s = title  # 无作者：以题名代替（APA 规则），保持原文
        seg = []
        if s:
            seg.append(s)
        if year:
            seg.append("(%s)." % year)
        if t == "book":
            if title:
                seg.append("*%s*." % title.rstrip("."))
            if journal:
                seg.append(journal.rstrip(".") + ".")
        elif t == "conference":
            if title:
                seg.append(title.rstrip(".") + ".")
            if journal:
                inpart = "In *%s*" % journal
                if pages:
                    inpart += " (pp. %s)" % pages.replace("-", "–")
                seg.append(inpart + ".")
        else:
            if title:
                seg.append(title.rstrip(".") + ".")
            if journal:
                seg.append("*%s*%s" % (journal,
                                       "," if (vip or doi) else ""))
            if vip:
                seg.append(vip.rstrip(",") + ("." if vip else ""))
        if doi:
            seg.append("https://doi.org/%s" % doi)
        out = " ".join(seg).strip()
        if out and not out.endswith("."):
            out += "."
        return out

    # gbt7714：作者用逗号连接（不用 and）；刊名, 年, 卷(期): 页 用逗号连接
    tag = _type_tag(e, style)
    parts = [p for p in (_gbt_author(a) for a in authors) if p]
    if len(parts) > 3:
        author_str = "%s, et al" % ", ".join(parts[:3])
    else:
        author_str = ", ".join(parts)
    head = []
    if author_str:
        head.append(author_str)
    if title:
        head.append("%s%s" % (title, tag))
    tail = []
    if journal:
        tail.append("*%s*" % journal)
    if year:
        tail.append(year)
    if vip:
        tail.append(vip)
    if doi:
        tail.append("DOI: %s" % doi)
    out = ". ".join(head).strip()
    if tail:
        out = "%s. %s." % (out.rstrip("."), ", ".join(tail).rstrip("."))
    if out and not out.endswith("."):
        out += "."
    return out


def citation_author_year(entry):
    """渲染 APA 正文引用标记的著者部分：1 人姓；2 人 A & B；≥3 人 A et al.。

    needs_initials=True 时（同姓同年不同作者），首位作者前加名首字母。
    """
    authors = _authors_list(entry)
    if not authors:
        return (entry.get("title") or "?").split()[0]
    surnames = []
    initials = []
    for a in authors:
        p = _split_author(a)
        surnames.append(p[0] if p else a)
        initials.append("".join(p[1] or []) if p else "")
    first = surnames[0]
    if entry.get("needs_initials") and initials[0]:
        first = "%s. %s" % (".".join(initials[0]), surnames[0])
    if len(surnames) == 1:
        return first
    if len(surnames) == 2:
        return "%s & %s" % (first, surnames[1])
    return "%s et al." % first


def apa_intext_marker(entries):
    """把多个条目渲染成 (A, 2020; B & C, 2021) 形式的正文标记。"""
    parts = []
    for e in entries:
        parts.append("%s, %s" % (citation_author_year(e), _year(e) or "n.d."))
    return "(%s)" % "; ".join(parts)


def first_surname(entry):
    """条目的第一作者姓（小写）；用于 APA 字母序排序与去重。"""
    authors = _authors_list(entry)
    if not authors:
        return ""
    p = _split_author(authors[0])
    if not p:
        return authors[0].lower()
    surname = (p[0] or "").strip()
    low = surname.lower()
    if low.endswith(("authors", "author", "consortium", "group", "team",
                     "collaboration")):
        # 机构作者按首个实词排序，而不是按末尾的 Authors/Group
        words = [w for w in re.split(r"\s+", surname)
                 if w.lower() not in ("the", "of", "and")]
        return (words[0] if words else surname).lower()
    if " " in surname:  # 未识别出姓时取末词，避免按名排序
        surname = surname.split()[-1]
    return surname.lower()


def _first_initials(entry):
    authors = _authors_list(entry)
    if not authors:
        return ""
    p = _split_author(authors[0])
    return "".join(p[1] or []) if p else ""


def sort_key_apa(entry):
    return (first_surname(entry), _year(entry), _first_initials(entry),
            _title(entry).lower())


def render_bibliography(entries, style):
    """渲染编号文献表（Markdown）。"""
    lines = ["# 参考文献（%s）" % STYLES.get(
        normalize_style(style) or "ieee", {}).get("name", style)]
    for e in entries:
        num = e.get("index", "?")
        line = "[%s] %s" % (num, e.get("formatted", ""))
        if e.get("doi"):
            line += "  <!-- doi: %s -->" % e["doi"]
        if e.get("status") == "merged":
            line += "  <!-- 由条目 %s 归并 -->" % ",".join(
                str(x) for x in e.get("merged_from", []))
        lines.append(line)
    return "\n".join(lines) + "\n"
