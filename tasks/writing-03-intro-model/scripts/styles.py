#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
参考文献样式格式化器：APA 7th / GB/T 7714-2015（顺序编码制）/ IEEE。

只做字符串级格式化，不改写作者姓名大小写、不改标题大小写（避免失真）。
规则来源与已实现的子集见 references/style-*.md；缺失字段按各样式规则省略，
并交由 citation_analyzer 生成 incomplete_entry 类 issue 提示。

用法：
  from styles import STYLES, normalize_style, format_reference
  s = format_reference(entry, "apa")
"""

import re

STYLES = {
    "apa": {
        "name": "APA 7th (American Psychological Association)",
        "in_text": "著者-出版年制：(Author, Year)；上标数字常见但非规范",
        "notes": "作者全部著录（≥21 人时著录前 19 人 + … + 末位）；"
                 "页码用连接号；DOI 以 https://doi.org/ 形式给出。",
    },
    "gbt7714": {
        "name": "GB/T 7714-2015 顺序编码制",
        "in_text": "顺序编码制：正文按引用先后用上标或方括号 [n] 编号，文末按序排列",
        "notes": "英文作者姓全大写、名首字母缩写（SMITH J A）；≤3 人全著录，"
                 ">3 人著录前 3 人加 “, et al”；文献类型标识 [J]/[C]/[M]/[D]/[EB/OL]。",
    },
    "ieee": {
        "name": "IEEE Reference Guide",
        "in_text": "顺序编码制：正文方括号 [n]（上标或行内），文末按引用先后编号",
        "notes": "作者名缩写在前、姓在后（F. M. Surname）；"
                 "2 人用 and，3 人及以上用逗号 + and；>6 人 et al.。",
    },
}

STYLE_HINTS = {
    "ieee": [r"\bieee\b", r"顺序编码", r"numbered", r"numeric citation"],
    "gbt7714": [r"gb[\s/]?t\s*7714", r"gbt7714", r"国标", r"参考文献著录规则",
                r"gb 7714"],
    "apa": [r"\bapa\b", r"american psychological association", r"author[\-–—]?date",
            r"著者[\-–—]?出版年", r"著者[\-–—]?年份", r"author[\-–—]?year"],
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


def _initials(init_str):
    """'F. M.' -> ['F', 'M']；全名（如 bibtex 的 'John F.' / 'Na'）取首字母。"""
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
    # 只有姓（如全大写姓）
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
        if re.search(r"[一-鿿]", surname):
            return surname
        return surname
    return "%s, %s." % (surname, ".".join(initials))


def _ieee_author(a):
    p = _split_author(a)
    if not p:
        return a
    surname, initials = p
    if initials is None:
        if re.search(r"[一-鿿]", surname):
            return surname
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
        return "%s %s %s" % (parts[0], sep, parts[1])
    return "%s, %s %s" % (", ".join(parts[:-1]), sep, parts[-1])


def _type_tag(e, style):
    if style != "gbt7714":
        return ""
    t = (e.get("type") or "journal").lower()
    return {"journal": "[J]", "conference": "[C]", "book": "[M]",
            "thesis": "[D]", "preprint": "[EB/OL]", "web": "[EB/OL]",
            "other": "[Z]"}.get(t, "[Z]")


def _doi_suffix(doi):
    if not doi:
        return ""
    d = doi.rstrip(".,;)]")
    return d


def _pages(e):
    return e.get("pages") or ""


def _year(e):
    return str(e.get("year") or "")


def _title(e):
    t = (e.get("title") or "").strip().strip(".\"'“”")
    return t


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
            return ""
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
    doi = _doi_suffix(e.get("doi") or "")
    vip = _vol_issue_pages(e, style)
    t = (e.get("type") or "journal").lower()

    if style == "ieee":
        s = _join_authors(authors, _ieee_author, 6) or ""
        if t == "preprint":
            arx = ""
            if journal.lower().startswith("arxiv") or "arxiv" in journal.lower():
                m = re.search(r"arxiv[:\s]*([\d.]+)", journal, re.I)
                arx = " arXiv:%s" % m.group(1) if m else ""
            core = '"%s"' % title if title else ""
            s = ", ".join(x for x in [s, core, ("arXiv preprint%s" % arx), year] if x)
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
        s = _join_authors(authors, _apa_author, 20, ampersand=True)
        if not s and title:
            s = title  # 无作者：以题名代替（APA 规则），保持原文
        seg = []
        if s:
            seg.append(s)
        if year:
            seg.append("(%s)." % year)
        if title:
            seg.append(title.rstrip(".") + ".")
        if journal:
            seg.append("*%s*" % journal)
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
        tail.append("DOI:%s" % doi)
    out = ". ".join(head).strip()
    if tail:
        out = "%s. %s." % (out.rstrip("."), ", ".join(tail).rstrip("."))
    if out and not out.endswith("."):
        out += "."
    return out


def render_bibliography(entries, style):
    """渲染编号文献表（Markdown）。"""
    lines = ["# 参考文献（%s）" % STYLES.get(normalize_style(style) or "ieee", {}).get(
        "name", style)]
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
