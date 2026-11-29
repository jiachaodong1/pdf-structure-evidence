#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LaTeX 工程分析、编译驱动与日志诊断核心。

职责：
1. 发现工程结构（主 .tex、子文件、.bib、.cls/.sty、编译日志、预览）
2. 静态分析：章节、公式、表格、图、标签/交叉引用、引用/文献表、宏包、环境配对
3. 编译：优先 latexmk -pdf，其次 pdflatex 多遍 + bibtex/biber，可选 tectonic
4. 日志诊断：错误定位到文件/行/宏包，分类根因并给出可操作修复建议
5. 诚实性：没有 TeX 引擎时只做静态分析，不伪造编译日志或 PDF

不联网、不安装依赖；所有路径均可通过参数指定。
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

TEXT_EXTS = {".tex", ".ltx", ".bib", ".cls", ".sty", ".bst", ".cfg", ".def",
             ".txt", ".md", ".json", ".yaml", ".yml"}
GRAPHIC_EXTS = [".pdf", ".png", ".jpg", ".jpeg", ".eps", ".ps", ".svg"]
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv",
             "work", "output", "out", "build", ".ipynb_checkpoints"}
MATH_ENVS = {"equation", "equation*", "align", "align*", "gather", "gather*",
             "multline", "multline*", "eqnarray", "eqnarray*", "flalign",
             "flalign*", "alignat", "alignat*", "split", "aligned", "gathered",
             "cases", "matrix", "pmatrix", "bmatrix", "vmatrix", "Vmatrix",
             "smallmatrix", "subequations"}
TABLE_ENVS = {"table", "table*", "longtable", "tabbing"}
FIGURE_ENVS = {"figure", "figure*", "wrapfigure", "subfigure", "sidewaysfigure"}
VERBATIM_ENVS = {"verbatim", "Verbatim", "lstlisting", "minted", "alltt"}

ENV_PACKAGES = {
    "align": "amsmath", "align*": "amsmath", "gather": "amsmath",
    "gather*": "amsmath", "multline": "amsmath", "multline*": "amsmath",
    "flalign": "amsmath", "flalign*": "amsmath", "alignat": "amsmath",
    "alignat*": "amsmath", "equation*": "amsmath", "split": "amsmath",
    "aligned": "amsmath", "gathered": "amsmath", "subequations": "amsmath",
    "cases": "amsmath", "matrix": "amsmath", "pmatrix": "amsmath",
    "bmatrix": "amsmath", "vmatrix": "amsmath", "Vmatrix": "amsmath",
    "smallmatrix": "amsmath", "tabularx": "tabularx", "longtable": "longtable",
    "tblr": "tabularray", "talltblr": "tabularray",
    "tikzpicture": "tikz", "axis": "pgfplots",
    "algorithm": "algorithm", "algorithmic": "algorithmic",
    "algorithm2e": "algorithm2e", "lstlisting": "listings",
    "minted": "minted", "theorem": "amsthm", "lemma": "amsthm",
    "proof": "amsthm", "definition": "amsthm", "corollary": "amsthm",
    "remark": "amsthm", "example": "amsthm",
    "subfigure": "subcaption", "subtable": "subcaption",
    "threeparttable": "threeparttable", "tablenotes": "threeparttable",
    "adjustbox": "adjustbox", "landscape": "lscape",
    "sidewaystable": "rotating", "sidewaysfigure": "rotating",
    "wrapfigure": "wrapfig", "multicols": "multicol",
    "verbatim": "verbatim", "comment": "verbatim",
    "Verbatim": "fancyvrb", "BVerbatim": "fancyvrb", "LVerbatim": "fancyvrb",
    "rawhtml": "hevea", "rawlatex": "hevea",
    "center": None, "flushleft": None, "flushright": None,
    "itemize": None, "enumerate": None, "description": None,
    "abstract": None, "document": None, "figure": None, "figure*": None,
    "table": None, "table*": None, "minipage": None, "quote": None,
    "quotation": None, "verse": None, "titlepage": None,
    "thebibliography": None, "appendix": None,
}

MACRO_PACKAGES = {
    "toprule": "booktabs", "midrule": "booktabs", "bottomrule": "booktabs",
    "cmidrule": "booktabs", "addlinespace": "booktabs",
    "mathbb": "amssymb", "mathcal": "amsfonts", "mathfrak": "amsfonts",
    "text": "amsmath", "operatorname": "amsmath", "dfrac": "amsmath",
    "tfrac": "amsmath", "eqref": "amsmath", "tag": "amsmath",
    "SI": "siunitx", "si": "siunitx", "num": "siunitx", "qty": "siunitx",
    "unit": "siunitx", "ang": "siunitx",
    "multirow": "multirow", "multicolumn": None,
    "href": "hyperref", "url": "hyperref", "autoref": "hyperref",
    "cref": "cleveref", "Cref": "cleveref",
    "includegraphics": "graphicx", "rotatebox": "graphicx",
    "resizebox": "graphicx", "scalebox": "graphicx",
    "citep": "natbib", "citet": "natbib", "citealt": "natbib",
    "citealp": "natbib", "citeauthor": "natbib", "citeyear": "natbib",
    "citeyearpar": "natbib",
    "parencite": "biblatex", "textcite": "biblatex", "autocite": "biblatex",
    "footcite": "biblatex", "printbibliography": "biblatex",
    "bm": "bm", "boldsymbol": "amsmath",
    "checkmark": "amssymb", "textendash": None, "textemdash": None,
    "FloatBarrier": "placeins", "rowcolor": "colortbl", "cellcolor": "colortbl",
    "thead": "makecell", "makecell": "makecell", "diagbox": "diagbox",
    "todo": "todonotes", "missingfigure": "todonotes",
    "micro": "textcomp", "textmu": "textcomp",
    "nicefrac": "nicefrac", "xspace": "xspace",
    "setlength": None, "addtolength": None, "newcolumntype": "array",
    "raggedright": None, "centering": None,
}

CORE_CLASSES = {"article", "report", "book", "letter", "slides", "standalone",
                "minimal", "proc", "amsart", "amsbook", "amsproc", "beamer"}

# 文档类/LaTeX 内核自带的环境：不需要额外宏包
CORE_ENVS = {"document", "abstract", "figure", "figure*", "table", "table*",
             "tabular", "tabular*", "minipage", "center", "flushleft",
             "flushright", "itemize", "enumerate", "description", "quote",
             "quotation", "verse", "titlepage", "thebibliography", "appendix",
             "equation", "displaymath", "math", "list", "trivlist",
             "verbatim", "verbatim*", "array", "eqnarray"}

# ---------------------------------------------------------------------------
# 文件与文本工具
# ---------------------------------------------------------------------------


def read_text(path, limit=4_000_000):
    """读取文本文件；超限截断并显式标记。"""
    try:
        data = Path(path).read_bytes()
    except Exception:
        return ""
    if len(data) > limit:
        return data[:limit].decode("utf-8", errors="replace") + "\n% [TRUNCATED BY SKILL]"
    return data.decode("utf-8", errors="replace")


def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def strip_comment(line):
    """去掉未转义 % 之后的注释，保留行内其余字符。"""
    out = []
    backslashes = 0
    for ch in line:
        if ch == "%" and backslashes % 2 == 0:
            break
        out.append(ch)
        if ch == "\\":
            backslashes += 1
        else:
            backslashes = 0
    return "".join(out)


def code_of(text):
    """逐行去注释后拼接；行号与原文件一致。"""
    return "\n".join(strip_comment(l) for l in text.splitlines())


def _blank_keep_newlines(s):
    return "".join("\n" if ch == "\n" else " " for ch in s)


def mask_inline_verb(code):
    """把 \\verb|...| / \\lstinline|...| 的内容替换为空格，避免把示例命令当真实结构。"""
    out_lines = []
    for line in code.splitlines():
        out, i = [], 0
        while i < len(line):
            m = re.match(r"\\(?:verb|lstinline)\*?(?:\[[^\]]*\])?", line[i:])
            if m:
                j = i + m.end()
                if j < len(line) and not line[j].isalpha():
                    delim = line[j]
                    k = j + 1
                    while k < len(line) and line[k] != delim:
                        k += 1
                    if k < len(line):
                        out.append(line[i:j + 1])
                        out.append(" " * (k - j - 1))
                        out.append(delim)
                        i = k + 1
                        continue
            out.append(line[i])
            i += 1
        out_lines.append("".join(out))
    return "\n".join(out_lines)


def mask_verbatim_blocks(code):
    """遮蔽 verbatim/lstlisting/minted/comment 环境正文，保留 begin/end 行。"""
    pattern = re.compile(
        r"\\begin\s*\{(verbatim\*?|Verbatim|lstlisting|minted|comment)\}"
        r"(.*?)\\end\s*\{\1\}", re.S)

    def repl(m):
        body = m.group(2)
        start = m.start(2) - m.start(0)
        end = m.end(2) - m.start(0)
        whole = m.group(0)
        return whole[:start] + _blank_keep_newlines(body) + whole[end:]

    return pattern.sub(repl, code)


def conditional_ranges(code):
    """返回 \\if...\\fi 区间，用于避免把条件分支里的重复宏包当成冲突。"""
    ranges = []
    stack = []
    for m in re.finditer(r"\\(if[A-Za-z@]*|else|fi)\b", code):
        kw = m.group(1)
        if kw.startswith("if"):
            stack.append(m.start())
        elif kw == "fi" and stack:
            ranges.append((stack.pop(), m.end()))
    return ranges


def _in_ranges(pos, ranges):
    return any(a <= pos <= b for a, b in ranges)


def line_of(text, pos):
    if pos <= 0:
        return 1
    return text.count("\n", 0, pos) + 1


def iter_lines(text):
    return text.splitlines()


def match_brace(text, open_pos):
    """text[open_pos] 应为 {；返回 (内容, 结束位置)；失败返回 (None, -1)。"""
    if open_pos >= len(text) or text[open_pos] != "{":
        return None, -1
    depth = 0
    i = open_pos
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_pos + 1:i], i + 1
        i += 1
    return None, -1


def split_csv(value):
    return [v.strip() for v in str(value).split(",") if v.strip()]


def _norm_ws(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def rel_posix(path, root):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except Exception:
        return Path(path).as_posix()


# ---------------------------------------------------------------------------
# 工程发现
# ---------------------------------------------------------------------------


def _walk_case_strings(obj, depth=0):
    """递归收集 case.json 中的字符串值。"""
    out = []
    if depth > 6:
        return out
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_walk_case_strings(v, depth + 1))
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_walk_case_strings(v, depth + 1))
    return out


def _inline_sources_from_case(case):
    """从 case.json 提取内联 LaTeX/BibTeX 源码（评测可能与文件混合）。"""
    inline = {}
    if not isinstance(case, dict):
        return inline
    main_text = None
    bib_text = None
    candidates = []
    for key in ("latex_source", "tex_source", "main_tex_source", "manuscript_tex",
                "source", "latex", "tex"):
        val = case.get(key)
        if isinstance(val, str) and "\\documentclass" in val:
            candidates.append(val)
        elif isinstance(val, dict):
            if isinstance(val.get("content") or val.get("text"), str) and \
                    "\\documentclass" in (val.get("content") or val.get("text")):
                candidates.append(val.get("content") or val.get("text"))
            else:
                for p, c in val.items():
                    if isinstance(c, str) and str(p).endswith((".tex", ".ltx")):
                        inline[str(p)] = c
    if candidates:
        main_text = max(candidates, key=len)
    if main_text is None:
        # 允许片段式 latex_source（无 \documentclass）：仍作为主源码分析，编译会明确报缺文档类
        for key in ("latex_source", "tex_source", "source", "latex", "tex"):
            val = case.get(key)
            if isinstance(val, str) and val.strip() and "\\" in val \
                    and not val.strip().endswith((".tex", ".ltx")):
                main_text = val
                break
    for key in ("bib_source", "bibtex", "bibliography_source"):
        val = case.get(key)
        if isinstance(val, str) and "@" in val:
            bib_text = val
    if main_text:
        inline["main.tex"] = main_text
    if bib_text:
        inline["refs.bib"] = bib_text
    return inline


def discover_project(root, case=None):
    """发现 LaTeX 工程；返回 dict（main、files、inline、logs、preview 等）。"""
    root = Path(root)
    case = case if isinstance(case, dict) else {}
    files = []
    if root.exists() and root.is_dir():
        for p in sorted(root.rglob("*")):
            if p.is_dir():
                continue
            rel_parts = p.relative_to(root).parts
            if any(part in SKIP_DIRS for part in rel_parts):
                continue
            files.append(p)

    tex_files = [p for p in files if p.suffix.lower() in (".tex", ".ltx")]
    bib_files = [p for p in files if p.suffix.lower() == ".bib"]
    support_files = [p for p in files if p.suffix.lower() in
                     (".cls", ".sty", ".bst", ".cfg", ".def")]
    log_files = [p for p in files if p.suffix.lower() in (".log", ".blg")]
    bbl_files = [p for p in files if p.suffix.lower() == ".bbl"]
    pdf_files = [p for p in files if p.suffix.lower() == ".pdf"]

    inline = _inline_sources_from_case(case)
    inline_tex = {k: v for k, v in inline.items() if k.endswith((".tex", ".ltx"))}
    inline_bib = {k: v for k, v in inline.items() if k.endswith(".bib")}

    # 主文件：case 显式指定 > 含 documentclass+begin{document} > 含 documentclass > 最大 tex
    hint = None
    for key in ("main_file", "main_tex", "main", "entry", "entrypoint",
                "latex_main", "main_document"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            hint = val.strip()
            break
    main_path = None
    if hint:
        cand = root / hint
        if cand.exists() and cand.is_file():
            main_path = cand
        else:
            for p in tex_files:
                if p.name == Path(hint).name:
                    main_path = p
                    break
    if main_path is None and tex_files:
        scored = []
        for p in tex_files:
            text = read_text(p, limit=1_000_000)
            score = 0
            if "\\documentclass" in text:
                score += 4
            if "\\begin{document}" in text:
                score += 3
            depth = len(p.relative_to(root).parts)
            score += max(0, 3 - depth)
            scored.append((score, p.stat().st_size, p))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        main_path = scored[0][2]
    main_text = read_text(main_path) if main_path else ""
    main_rel = rel_posix(main_path, root) if main_path else "main.tex"
    if not main_text and inline_tex:
        main_rel = sorted(inline_tex)[0]
        main_text = inline_tex[main_rel]

    provided_log = None
    for key in ("compile_log", "latex_log", "build_log"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            provided_log = val
            break
    provided_log_path = None
    for key in ("compile_log_path", "log_path"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            cand = Path(val)
            if not cand.is_absolute():
                cand = root / cand
            if cand.exists():
                provided_log_path = cand
                break
    if provided_log is None and provided_log_path:
        provided_log = read_text(provided_log_path, limit=2_000_000)

    preview_path = None
    for key in ("preview", "preview_path", "compiled_pdf", "pdf", "output_pdf"):
        val = case.get(key)
        if isinstance(val, dict):
            val = val.get("path")
        if isinstance(val, str) and val.strip():
            cand = Path(val)
            if not cand.is_absolute():
                cand = root / cand
            if cand.exists():
                preview_path = cand
                break
    if preview_path is None and pdf_files:
        named = [p for p in pdf_files if "preview" in p.name.lower()]
        preview_path = (named or sorted(pdf_files, key=lambda p: p.stat().st_size))[0]

    return {
        "root": str(root),
        "main_path": str(main_path) if main_path else None,
        "main_rel": main_rel,
        "main_text": main_text,
        "tex_files": [str(p) for p in tex_files],
        "bib_files": [str(p) for p in bib_files],
        "bbl_files": [str(p) for p in bbl_files],
        "support_files": [str(p) for p in support_files],
        "log_files": [str(p) for p in log_files],
        "pdf_files": [str(p) for p in pdf_files],
        "inline_tex": inline_tex,
        "inline_bib": inline_bib,
        "provided_log": provided_log,
        "provided_log_path": str(provided_log_path) if provided_log_path else None,
        "preview_path": str(preview_path) if preview_path else None,
    }


def materialize_project(project, dest):
    """把发现的工程复制/写入 dest，返回 (dest, main_rel, copied_files)。"""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    copied = []

    def ignore(dirpath, names):
        return [n for n in names if n in SKIP_DIRS or n.endswith((".aux", ".toc",
                                                                   ".synctex.gz", ".fls",
                                                                   ".fdb_latexmk"))]

    src_root = Path(project["root"])
    if src_root.exists() and any(Path(p).is_file() for p in project["tex_files"]):
        for p in sorted(src_root.rglob("*")):
            if p.is_dir():
                continue
            rel = p.relative_to(src_root)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            if p.stat().st_size > 50 * 1024 * 1024:
                continue
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(p, target)
                copied.append(rel.as_posix())
            except Exception:
                continue
    for rel, content in (project.get("inline_tex") or {}).items():
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        copied.append(rel)
    for rel, content in (project.get("inline_bib") or {}).items():
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        copied.append(rel)
    main_rel = project.get("main_rel") or "main.tex"
    if not (dest / main_rel).exists() and project.get("main_text"):
        (dest / main_rel).write_text(project["main_text"], encoding="utf-8")
        copied.append(main_rel)
    return dest, main_rel, sorted(set(copied))


# ---------------------------------------------------------------------------
# 静态分析
# ---------------------------------------------------------------------------


def _package_map(packages):
    return {p["name"]: p for p in packages if p.get("name")}


def parse_tex_file(rel, text):
    """解析单个 .tex 文件的结构与对象（启发式，保留行号）。"""
    lines = text.splitlines()
    # 先遮蔽行内 \verb（其中可能有 %），再去注释，最后遮蔽 verbatim 类环境正文
    code = mask_verbatim_blocks(code_of(mask_inline_verb(text)))
    cond_ranges = conditional_ranges(code)

    def pos_line(pos):
        # code 与原文行数一致，直接用 code 中的换行数定位（注释被剥离后行号不变）
        return line_of(code, pos)

    out = {
        "file": rel, "lines": len(lines), "sections": [], "labels": [], "refs": [],
        "cites": [], "packages": [], "documentclass": None, "inputs": [],
        "bibs": [], "bibstyles": [], "envs": [], "tables": [], "figures": [],
        "equations": [], "macros_defined": set(), "defined_envs": set(),
        "begin_document": [],
        "end_document": [], "display_dollar": [], "brace_issue": None,
        "title": None, "author": None, "maketitle": False, "abstract": False,
        "documentclass_line": None,
    }

    m = re.search(r"\\documentclass\s*(?:\[([^\]]*)\])?\s*\{([^}]+)\}", code)
    if m:
        out["documentclass"] = {"name": m.group(2).strip(),
                                "options": split_csv(m.group(1) or ""),
                                "line": pos_line(m.start())}
        out["documentclass_line"] = pos_line(m.start())

    for m in re.finditer(r"\\(?:usepackage|RequirePackage)\s*(?:\[([^\]]*)\])?\s*\{([^}]+)\}", code):
        for name in split_csv(m.group(2)):
            if "\\" in name:
                continue
            out["packages"].append({
                "name": name, "options": split_csv(m.group(1) or ""),
                "line": pos_line(m.start()), "file": rel,
                "conditional": _in_ranges(m.start(), cond_ranges)})

    for m in re.finditer(r"\\(part|chapter|section|subsection|subsubsection|paragraph)(\*?)\s*(?:\[[^\]]*\])?\s*\{([^{}]*)\}", code):
        out["sections"].append({
            "level": {"part": 0, "chapter": 1, "section": 1, "subsection": 2,
                      "subsubsection": 3, "paragraph": 4}[m.group(1)],
            "command": m.group(1), "title": _norm_ws(m.group(3)),
            "numbered": m.group(2) != "*",
            "line": pos_line(m.start()), "file": rel, "label": None})

    for m in re.finditer(r"\\label\s*\{([^}]+)\}", code):
        out["labels"].append({"key": m.group(1).strip(), "line": pos_line(m.start()),
                              "file": rel, "context": lines[pos_line(m.start()) - 1][:160]
                              if 0 < pos_line(m.start()) <= len(lines) else ""})

    for m in re.finditer(r"\\(ref|eqref|autoref|cref|Cref|pageref|nameref|vref|Vref)\*?\s*\{([^}]*)\}", code):
        out["refs"].append({"command": "\\" + m.group(1), "key": m.group(2).strip(),
                            "line": pos_line(m.start()), "file": rel,
                            "context": lines[pos_line(m.start()) - 1][:160]
                            if 0 < pos_line(m.start()) <= len(lines) else ""})

    cite_re = re.compile(r"\\([A-Za-z]*cite[A-Za-z]*|nocite)\*?(?:\[[^\]]*\]\s*){0,3}\{([^}]*)\}")
    for m in cite_re.finditer(code):
        if m.group(1) in ("citestyle", "citetext"):
            continue
        keys = split_csv(m.group(2))
        out["cites"].append({"command": "\\" + m.group(1), "keys": keys,
                             "line": pos_line(m.start()), "file": rel,
                             "context": lines[pos_line(m.start()) - 1][:160]
                             if 0 < pos_line(m.start()) <= len(lines) else ""})

    for m in re.finditer(r"\\(?:input|include|subfile)\s*\{([^}]+)\}", code):
        out["inputs"].append({"path": m.group(1).strip(), "line": pos_line(m.start()),
                              "file": rel})
    for m in re.finditer(r"\\bibliography\s*\{([^}]+)\}", code):
        out["bibs"].append({"kind": "bibliography", "value": m.group(1).strip(),
                            "line": pos_line(m.start()), "file": rel})
    for m in re.finditer(r"\\addbibresource\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", code):
        out["bibs"].append({"kind": "addbibresource", "value": m.group(1).strip(),
                            "line": pos_line(m.start()), "file": rel})
    for m in re.finditer(r"\\bibliographystyle\s*\{([^}]+)\}", code):
        out["bibstyles"].append({"value": m.group(1).strip(), "line": pos_line(m.start()),
                                 "file": rel})
    for m in re.finditer(r"\\(?:newcommand|renewcommand|providecommand|DeclareMathOperator)\*?\s*\{?\s*\\([A-Za-z@]+)", code):
        out["macros_defined"].add(m.group(1))
    for m in re.finditer(r"\\def\s*\\([A-Za-z@]+)", code):
        out["macros_defined"].add(m.group(1))
    for m in re.finditer(r"\\(?:newenvironment|renewenvironment|DeclareDocumentEnvironment)\s*\{([^}]+)\}", code):
        out["defined_envs"].add(m.group(1).strip())
    for m in re.finditer(r"\\newtheorem\*?\s*\{([^}]+)\}", code):
        out["defined_envs"].add(m.group(1).strip())

    m = re.search(r"\\title\s*\{", code)
    if m:
        content, _ = match_brace(code, code.index("{", m.start()))
        out["title"] = _norm_ws(content or "")[:200]
    m = re.search(r"\\author\s*\{", code)
    if m:
        content, _ = match_brace(code, code.index("{", m.start()))
        out["author"] = _norm_ws(content or "")[:200]
    out["maketitle"] = bool(re.search(r"\\maketitle\b", code))
    out["abstract"] = bool(re.search(r"\\begin\s*\{abstract\}", code))

    # 环境配对
    stack = []
    env_records = []
    for m in re.finditer(r"\\(begin|end)\s*\{([^}]+)\}", code):
        kind, name = m.group(1), m.group(2).strip()
        ln = pos_line(m.start())
        if kind == "begin":
            stack.append({"name": name, "line": ln, "pos": m.start(),
                          "file": rel})
            if name == "document":
                out["begin_document"].append(ln)
        else:
            if stack and stack[-1]["name"] == name:
                b = stack.pop()
                env_records.append({"name": name, "begin_line": b["line"],
                                    "end_line": ln, "file": rel,
                                    "begin_pos": b["pos"], "end_pos": m.start()})
            elif any(b["name"] == name for b in stack):
                while stack and stack[-1]["name"] != name:
                    b = stack.pop()
                    env_records.append({"name": b["name"], "begin_line": b["line"],
                                        "end_line": None, "file": rel,
                                        "begin_pos": b["pos"], "end_pos": None,
                                        "unclosed": True})
                if stack:
                    b = stack.pop()
                    env_records.append({"name": name, "begin_line": b["line"],
                                        "end_line": ln, "file": rel,
                                        "begin_pos": b["pos"], "end_pos": m.start(),
                                        "mismatch": True})
            else:
                out.setdefault("stray_end", []).append({"name": name, "line": ln})
                env_records.append({"name": name, "begin_line": None,
                                    "end_line": ln, "file": rel,
                                    "begin_pos": None, "end_pos": m.start(),
                                    "stray_end": True})
            if name == "document":
                out["end_document"].append(ln)
    for b in stack:
        env_records.append({"name": b["name"], "begin_line": b["line"],
                            "end_line": None, "file": rel,
                            "begin_pos": b["pos"], "end_pos": None,
                            "unclosed": True})
    out["envs"] = env_records

    # 表格 / 图 / 公式
    table_records = [e for e in env_records if e["name"] in ("table", "table*")
                     and e.get("begin_line") and e.get("end_line")]
    for env in table_records:
        block = "\n".join(lines[env["begin_line"] - 1:env["end_line"]])
        caption_text, caption_off = extract_command_content(block, "caption")
        label = re.search(r"\\label\s*\{([^}]+)\}", block)
        caption_line = env["begin_line"] + block[:caption_off].count("\n") if caption_off is not None else None
        label_line = env["begin_line"] + block[:label.start()].count("\n") if label else None
        tabs = [e for e in env_records if e["name"] in
                ("tabular", "tabular*", "tabularx", "longtable", "tblr")
                and e.get("begin_pos") is not None and e.get("end_pos") is not None
                and env["begin_pos"] < e["begin_pos"] < env["end_pos"]]
        for tab in tabs:
            tblock = text[tab["begin_pos"]:tab["end_pos"]]
            spec, cols = parse_tabular_spec(text, tab["begin_pos"], tab["name"])
            rows = parse_table_rows(text, tab["begin_pos"], tab["end_pos"])
            bad_rows = [r for r in rows if r["expected"] != cols]
            out["tables"].append({
                "id": "%s-t%d" % (rel, len(out["tables"]) + 1),
                "file": rel, "line": tab["begin_line"], "env": tab["name"],
                "columns": cols, "column_spec": spec, "rows": len(rows),
                "row_mismatches": bad_rows[:20],
                "caption": caption_text,
                "caption_line": caption_line, "label": label.group(1).strip() if label else None,
                "label_line": label_line,
                "booktabs": any(k in tblock for k in ("\\toprule", "\\midrule", "\\bottomrule")),
                "hline": "\\hline" in tblock,
                "vertical_rules": bool(re.search(r"\|", spec or "")),
                "resized": bool(re.search(r"\\(?:resizebox|scalebox|adjustbox)\b", block)),
                "longtable": tab["name"] == "longtable",
                "multicaption": len(re.findall(r"\\caption", block)) > 1,
            })
        if not tabs:
            out["tables"].append({
                "id": "%s-t%d" % (rel, len(out["tables"]) + 1),
                "file": rel, "line": env["begin_line"], "env": env["name"],
                "columns": None, "column_spec": None, "rows": 0,
                "row_mismatches": [], "caption": None, "caption_line": caption_line,
                "label": label.group(1).strip() if label else None,
                "label_line": label_line, "booktabs": False, "hline": False,
                "vertical_rules": False, "resized": False, "longtable": False,
                "multicaption": False, "no_tabular": True})

    figure_records = [e for e in env_records if e["name"] in ("figure", "figure*")
                      and e.get("begin_line") and e.get("end_line")]
    for env in figure_records:
        block = "\n".join(lines[env["begin_line"] - 1:env["end_line"]])
        caption_text, caption_off = extract_command_content(block, "caption")
        label = re.search(r"\\label\s*\{([^}]+)\}", block)
        graphics = []
        for gm in re.finditer(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", block):
            graphics.append(gm.group(1).strip())
        out["figures"].append({
            "id": "%s-f%d" % (rel, len(out["figures"]) + 1),
            "file": rel, "line": env["begin_line"], "env": env["name"],
            "graphics": graphics,
            "caption": caption_text,
            "caption_line": env["begin_line"] + block[:caption_off].count("\n") if caption_off is not None else None,
            "label": label.group(1).strip() if label else None,
            "label_line": env["begin_line"] + block[:label.start()].count("\n") if label else None,
            "has_caption": caption_off is not None, "has_label": bool(label),
        })

    math_records = [e for e in env_records if e["name"] in MATH_ENVS
                    and e.get("begin_line") and e.get("end_line")]
    for env in math_records:
        block = "\n".join(lines[env["begin_line"] - 1:env["end_line"]])
        label = re.search(r"\\label\s*\{([^}]+)\}", block)
        out["equations"].append({
            "id": "%s-eq%d" % (rel, len(out["equations"]) + 1),
            "file": rel, "line": env["begin_line"], "end_line": env["end_line"],
            "env": env["name"], "numbered": not env["name"].endswith("*"),
            "label": label.group(1).strip() if label else None,
            "label_line": env["begin_line"] + block[:label.start()].count("\n") if label else None,
            "text": _norm_ws(block)[:500],
        })

    # 显示数学 $$ 与无标签公式提醒（使用遮蔽后的代码，避免 \\verb 中的示例）
    for i, l in enumerate(code.splitlines(), 1):
        if "$$" in l:
            out["display_dollar"].append(i)

    # 花括号平衡（跳过 verbatim 类环境内容）
    masked = list(code)
    for e in env_records:
        if e["name"] in VERBATIM_ENVS and e.get("begin_pos") is not None and e.get("end_pos"):
            for k in range(e["begin_pos"], min(e["end_pos"], len(masked))):
                if masked[k] != "\n":
                    masked[k] = " "
    depth = 0
    first_negative = None
    i = 0
    while i < len(masked):
        ch = masked[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0 and first_negative is None:
                first_negative = pos_line(i)
        i += 1
    if depth != 0 or first_negative is not None:
        out["brace_issue"] = {"balance": depth, "first_negative_line": first_negative}

    return out


def extract_command_content(block, name):
    """提取 \\name[opt]{...} 的完整花括号内容；返回 (内容, 起始偏移)。"""
    m = re.search(r"\\%s\s*(?:\[[^\]]*\])?\s*\{" % re.escape(name), block)
    if not m:
        return None, None
    brace = block.find("{", m.end() - 1)
    content, _ = match_brace(block, brace)
    return _norm_ws(content or ""), m.start()


def parse_tabular_spec(text, begin_pos, env_name):
    """解析 tabular 列格式；返回 (spec, 列数)。"""
    m = re.compile(r"\\begin\s*\{%s\}" % re.escape(env_name)).match(text, begin_pos)
    if not m:
        return None, None
    pos = m.end()
    while pos < len(text) and text[pos] in " \t\n":
        pos += 1
    if pos < len(text) and text[pos] == "[":
        end = text.find("]", pos)
        if end > 0:
            pos = end + 1
    specs = []
    for _ in range(2 if env_name in ("tabularx", "tabular*") else 1):
        while pos < len(text) and text[pos] in " \t\n":
            pos += 1
        if pos < len(text) and text[pos] == "{":
            content, end = match_brace(text, pos)
            if content is None:
                break
            specs.append(content)
            pos = end
        else:
            break
    spec = specs[-1] if specs else None
    if spec is None:
        return None, None
    return spec, count_columns(spec)


def count_columns(spec):
    """统计列格式中的列数，展开 *{n}{...}，忽略 @{} / >{} / |。"""
    if not spec:
        return None
    total = 0
    i = 0
    while i < len(spec):
        ch = spec[i]
        if ch in " \t\n|":
            i += 1
            continue
        if ch == "@" or ch == "!" or ch == ">":
            if i + 1 < len(spec) and spec[i + 1] == "{":
                _, end = match_brace(spec, i + 1)
                i = end if end > 0 else i + 1
            else:
                i += 1
            continue
        if ch == "<":
            if i + 1 < len(spec) and spec[i + 1] == "{":
                _, end = match_brace(spec, i + 1)
                i = end if end > 0 else i + 1
            else:
                i += 1
            continue
        if ch == "*":
            j = i + 1
            while j < len(spec) and spec[j] in " \t":
                j += 1
            num = ""
            while j < len(spec) and spec[j].isdigit():
                num += spec[j]
                j += 1
            while j < len(spec) and spec[j] in " \t":
                j += 1
            if j < len(spec) and spec[j] == "{":
                inner, end = match_brace(spec, j)
                if inner is not None:
                    sub = count_columns(inner) or 0
                    total += int(num or "0") * sub
                    i = end
                    continue
            i += 1
            continue
        if ch in "lcrXpmbwW":
            total += 1
            i += 1
            if ch in "pmb" and i < len(spec) and spec[i] == "{":
                _, end = match_brace(spec, i)
                i = end if end > 0 else i + 1
            continue
        if ch == "S":
            total += 1
            i += 1
            continue
        i += 1
    return total


def parse_table_rows(text, begin_pos, end_pos):
    """按顶层 \\\\ 切分行，统计每行顶层 & 数；\\multicolumn{n} 计入 n 列。"""
    m = re.search(r"\\begin\s*\{(?:tabular\*?|tabularx|longtable|tblr)\}", text[begin_pos:end_pos])
    if not m:
        return []
    body_start = begin_pos + m.end()
    # 跳过列格式
    pos = body_start
    while pos < end_pos and text[pos] in " \t\n":
        pos += 1
    if pos < end_pos and text[pos] == "[":
        e = text.find("]", pos)
        pos = e + 1 if e > 0 else pos
    groups = 2 if re.match(r"\\begin\s*\{(?:tabularx|tabular\*)\}", text[begin_pos:]) else 1
    for _ in range(groups):
        while pos < end_pos and text[pos] in " \t\n":
            pos += 1
        if pos < end_pos and text[pos] == "{":
            _, e = match_brace(text, pos)
            pos = e if e > 0 else pos
    body = text[pos:end_pos]
    # 去掉 cap/label/rule 与注释
    rows = []
    buf = []
    depth = 0
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "%":
            j = body.find("\n", i)
            i = j if j >= 0 else len(body)
            continue
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            if nxt == "\\" and depth == 0:
                rows.append("".join(buf))
                buf = []
                i += 2
                continue
            buf.append(ch)
            buf.append(nxt)
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        buf.append(ch)
        i += 1
    if "".join(buf).strip():
        rows.append("".join(buf))

    out = []
    for raw in rows:
        clean = raw
        clean = re.sub(r"\\(?:toprule|midrule|bottomrule|hline|endhead|endfirsthead|endfoot|endlastfoot|addlinespace)\b", "", clean)
        clean = re.sub(r"\\cmidrule(?:\([^)]*\))?\s*\{[^}]*\}", "", clean)
        clean = re.sub(r"\\cline\s*\{[^}]*\}", "", clean)
        clean = re.sub(r"\\specialrule\s*\{[^}]*\}\s*\{[^}]*\}\s*\{[^}]*\}", "", clean)
        clean = re.sub(r"\\caption\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}", "", clean)
        clean = re.sub(r"\\label\s*\{[^}]*\}", "", clean)
        if not clean.strip():
            continue
        # 去掉 \multicolumn{n}{spec}{content} 的 n 之后的内容，只留下列数影响
        multicols = [int(x) for x in re.findall(r"\\multicolumn\s*\{\s*(\d+)\s*\}", clean)]
        depth = 0
        amps = 0
        i = 0
        while i < len(clean):
            c = clean[i]
            if c == "\\":
                i += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth = max(0, depth - 1)
            elif c == "&" and depth == 0:
                amps += 1
            i += 1
        cols = amps + 1 + sum(max(0, n - 1) for n in multicols)
        out.append({"raw": _norm_ws(clean)[:160], "expected": cols})
    return out


def parse_bib_text(text, rel):
    """解析 BibTeX 条目（key/type/标题/年份/DOI），保留行号。"""
    entries = []
    i = 0
    n = len(text)
    while i < n:
        at = text.find("@", i)
        if at < 0:
            break
        m = re.match(r"@([A-Za-z]+)\s*([{(])", text[at:])
        if not m:
            i = at + 1
            continue
        etype = m.group(1).lower()
        opener = m.group(2)
        pos = at + m.end() - 1
        if etype in ("comment", "string", "preamble"):
            i = at + m.end()
            continue
        if opener == "{":
            body, end = match_brace(text, pos)
            if body is None:
                break
	    # 第一段是 key
            km = re.match(r"\s*([^,\s]+)\s*,", body)

            key = km.group(1).strip() if km else None
            fields = {}
            for fm in re.finditer(r"([A-Za-z][A-Za-z0-9_-]*)\s*=\s*", body):
                fpos = pos + 1 + fm.end()
                while fpos < n and text[fpos] in " \t\n":
                    fpos += 1
                if fpos < n and text[fpos] == "{":
                    val, _ = match_brace(text, fpos)
                elif fpos < n and text[fpos] == '"':
                    qend = text.find('"', fpos + 1)
                    val = text[fpos + 1:qend] if qend > 0 else None
                else:
                    vm = re.match(r"[^,\n}]+", text[fpos:])
                    val = vm.group(0).strip() if vm else None
                fields[fm.group(1).lower()] = _norm_ws(val or "")[:300]
            entries.append({"key": key, "type": etype, "file": rel,
                            "line": line_of(text, at),
                            "title": fields.get("title"),
                            "author": fields.get("author"),
                            "year": fields.get("year") or fields.get("date"),
                            "doi": fields.get("doi"),
                            "journal": fields.get("journal") or fields.get("booktitle"),
                            "fields": fields})
            i = end
        else:
            i = at + m.end()
    return entries


def analyze_project(project, max_issues=400):
    """对工程做完整静态分析；返回 dict。"""
    root = Path(project["root"])
    main_rel = project["main_rel"]
    files_info = []
    texts = {}
    parses = []
    bib_entries = []
    bib_file_info = []

    tex_items = []
    for p in project.get("tex_files") or []:
        path = Path(p)
        rel = rel_posix(path, root)
        text = read_text(path)
        texts[rel] = text
        tex_items.append((rel, text))
    for rel, text in (project.get("inline_tex") or {}).items():
        if rel not in texts:
            texts[rel] = text
            tex_items.append((rel, text))

    if not tex_items:
        return {
            "main_file": main_rel, "documentclass": None, "packages": [],
            "sections": [], "labels": [], "references": [], "citations": [],
            "bib_entries": [], "bib_files": [], "bbl_files": [],
            "thebibliography_keys": [], "tables": [], "figures": [],
            "equations": [], "environments": [], "inputs": [],
            "bibliography_commands": [], "bibliographystyles": [],
            "display_dollar": [], "brace_issues": [], "issues": [],
            "counts": {"tex_files": 0, "bib_files": 0, "bbl_files": 0,
                       "bib_entries": 0, "sections": 0, "labels": 0,
                       "references": 0, "citations": 0, "tables": 0,
                       "figures": 0, "equations": 0, "packages": 0,
                       "environments": 0, "errors": 0, "warnings": 0, "info": 0},
            "files": [],
        }

    for rel, text in tex_items:
        parse = parse_tex_file(rel, text)
        parses.append(parse)
        files_info.append({"path": rel, "role": "tex", "lines": parse["lines"],
                           "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                           "bytes": len(text.encode("utf-8"))})

    for p in project.get("bib_files") or []:
        path = Path(p)
        rel = rel_posix(path, root)
        text = read_text(path)
        texts[rel] = text
        entries = parse_bib_text(text, rel)
        bib_entries.extend(entries)
        bib_file_info.append({"path": rel, "entries": len(entries),
                              "sha256": sha256_file(path)})
        files_info.append({"path": rel, "role": "bib", "lines": text.count("\n") + 1,
                           "sha256": sha256_file(path),
                           "bytes": path.stat().st_size})
    for rel, text in (project.get("inline_bib") or {}).items():
        if rel in texts:
            continue
        texts[rel] = text
        entries = parse_bib_text(text, rel)
        bib_entries.extend(entries)
        bib_file_info.append({"path": rel, "entries": len(entries),
                              "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
        files_info.append({"path": rel, "role": "bib", "lines": text.count("\n") + 1,
                           "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                           "bytes": len(text.encode("utf-8"))})

    # .bbl：arXiv/投稿包常只带 .bbl，没有 .bib；\bibitem 是可用的文献来源
    for p in project.get("bbl_files") or []:
        path = Path(p)
        rel = rel_posix(path, root)
        text = read_text(path)
        texts[rel] = text
        for m in re.finditer(r"\\bibitem\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", text):
            key = m.group(1).strip()
            bib_entries.append({"key": key, "type": "bbl", "file": rel,
                                "line": line_of(text, m.start()), "title": None,
                                "author": None, "year": None, "doi": None,
                                "journal": None, "fields": {}})
        files_info.append({"path": rel, "role": "bbl", "lines": text.count("\n") + 1,
                           "bytes": path.stat().st_size,
                           "sha256": sha256_file(path)})

    # 合并非 tex 支撑文件信息
    for p in project.get("support_files") or []:
        path = Path(p)
        rel = rel_posix(path, root)
        files_info.append({"path": rel, "role": path.suffix.lower().lstrip("."),
                           "bytes": path.stat().st_size,
                           "sha256": sha256_file(path)})

    sections, labels, refs, cites = [], [], [], []
    tables, figures, equations, envs, packages = [], [], [], [], []
    inputs, bibs, bibstyles, documentclass = [], [], [], None
    display_dollar = []
    brace_issues = []
    begin_docs, end_docs = [], []
    titles, authors = [], []
    macros_defined = set()
    defined_envs = set()
    stray_ends = []
    for parse in parses:
        sections.extend(parse["sections"])
        labels.extend(parse["labels"])
        refs.extend(parse["refs"])
        cites.extend(parse["cites"])
        tables.extend(parse["tables"])
        figures.extend(parse["figures"])
        equations.extend(parse["equations"])
        envs.extend(parse["envs"])
        packages.extend(parse["packages"])
        inputs.extend(parse["inputs"])
        bibs.extend(parse["bibs"])
        bibstyles.extend(parse["bibstyles"])
        display_dollar.extend([{"file": parse["file"], "line": l} for l in parse["display_dollar"]])
        if parse["brace_issue"]:
            brace_issues.append({"file": parse["file"], **parse["brace_issue"]})
        begin_docs.extend([{"file": parse["file"], "line": l} for l in parse["begin_document"]])
        end_docs.extend([{"file": parse["file"], "line": l} for l in parse["end_document"]])
        if parse["documentclass"]:
            documentclass = dict(parse["documentclass"], file=parse["file"])
        if parse["title"]:
            titles.append({"file": parse["file"], "title": parse["title"]})
        if parse["author"]:
            authors.append({"file": parse["file"], "author": parse["author"]})
        macros_defined |= parse["macros_defined"]
        defined_envs |= parse["defined_envs"]
        stray_ends.extend(parse.get("stray_end") or [])

    # 把 section 与紧随其后的 label 关联
    for sec in sections:
        following = [l for l in labels if l["file"] == sec["file"]
                     and l["line"] in (sec["line"], sec["line"] + 1, sec["line"] + 2)]
        if following:
            sec["label"] = following[0]["key"]

    issues = []

    def add_issue(severity, category, message, file=None, line=None,
                  root_cause=None, fix=None, auto_fixable=False,
                  patch_hint=None):
        issues.append({
            "id": None, "severity": severity, "category": category,
            "file": file, "line": line, "message": message,
            "root_cause": root_cause or message, "fix": fix,
            "auto_fixable": bool(auto_fixable), "patch_hint": patch_hint,
            "source": "static"})

    pkg_names = {p["name"] for p in packages}
    pkg_map = _package_map(packages)
    defined_macros = macros_defined | {"documentclass", "usepackage", "begin", "end",
                                       "section", "label", "ref", "cite", "item",
                                       "caption", "centering", "maketitle", "title",
                                       "author", "date", "textbf", "textit", "emph",
                                       "frac", "sqrt", "left", "right", "hline",
                                       "newline", "par", "noindent", "vspace", "hspace"}
    tex_rel_set = set(texts)

    # --- 文档结构 ---
    if not documentclass:
        add_issue("error", "missing_documentclass",
                  "主文件未发现 \\documentclass", main_rel, 1,
                  "LaTeX 文档缺少文档类声明，无法编译",
                  "在首行加入 \\documentclass{article} 或模板要求的文档类（如 elsarticle/IEEEtran），再重新编译。")
    elif documentclass["name"] not in CORE_CLASSES:
        cls_rel = documentclass["name"] + ".cls"
        if cls_rel not in tex_rel_set and not any(
                Path(f).name == cls_rel for f in project.get("support_files") or []):
            add_issue("error", "missing_document_class",
                      "文档类 %s 未在工程中找到（%s.cls）" % (documentclass["name"], documentclass["name"]),
                      documentclass.get("file"), documentclass.get("line"),
                      "模板类文件缺失；编译会在读取 .cls 时失败",
                      "把模板提供的 %s.cls（以及依赖 .sty）放到主文件同目录，或安装对应文档类宏包；不要改成 article 冒充模板。" % documentclass["name"])
    if not begin_docs:
        add_issue("error", "missing_begin_document", "未发现 \\begin{document}", main_rel, None,
                  "缺少正文开始标记", "在导言区之后加入 \\begin{document}；确保导言区命令都放在它之前。")
    if len(begin_docs) > 1:
        add_issue("error", "multiple_begin_document", "发现 %d 个 \\begin{document}" % len(begin_docs),
                  begin_docs[1]["file"], begin_docs[1]["line"],
                  "文档被重复开始", "删除多余的 \\begin{document}；子文件不应包含文档级结构。")
    if not end_docs:
        add_issue("error", "missing_end_document", "未发现 \\end{document}", main_rel, None,
                  "缺少正文结束标记", "在文件末尾加入 \\end{document}；检查是否漏写或花括号截断了结尾。")
    for sec in sections:
        if not sec.get("numbered") and not sec.get("title"):
            add_issue("warning", "empty_section_title", "章节标题为空", sec["file"], sec["line"],
                      "\\section{} 参数为空", "补全章节标题或删除该命令。")

    # --- 宏包 ---
    seen_pkg = {}
    for p in packages:
        name = p["name"]
        if name in seen_pkg:
            prev = seen_pkg[name]
            if prev.get("conditional") or p.get("conditional"):
                # \ifpdf / \ifx 等互斥分支中的重复加载不是真实冲突
                continue
            if set(prev["options"]) == set(p["options"]):
                add_issue("info", "duplicate_package",
                          "宏包 %s 重复加载（%s）" % (name, p["file"]),
                          p["file"], p["line"],
                          "同一宏包以相同选项重复加载",
                          "删除后一次 \\usepackage{%s}；保留第一次加载即可。" % name)
            else:
                add_issue("error", "package_option_clash",
                          "宏包 %s 以不同选项重复加载：%s vs %s"
                          % (name, prev["options"], p["options"]),
                          p["file"], p["line"],
                          "LaTeX 会报 Option clash 或后加载选项不生效",
                          "把选项合并到第一次 \\usepackage[%s]{%s}，删除重复加载。"
                          % (",".join(sorted(set(prev["options"]) | set(p["options"]))) or "", name))
        else:
            seen_pkg[name] = p
    if begin_docs:
        bd_line = begin_docs[0]["line"]
        for p in packages:
            if p["file"] == begin_docs[0]["file"] and p["line"] > bd_line:
                add_issue("error", "package_after_document",
                          "\\usepackage{%s} 出现在 \\begin{document} 之后" % p["name"],
                          p["file"], p["line"],
                          "宏包必须在导言区加载；正文中加载会报 Can be used only in preamble",
                          "把该 \\usepackage 移到 \\begin{document} 之前；若依赖正文内容，改用 \\RequirePackage 或重构。")
    if "hyperref" in pkg_names:
        hash_positions = [i for i, p in enumerate(packages) if p["name"] == "hyperref"]
        if hash_positions and len(packages) - hash_positions[0] > 8:
            hp = packages[hash_positions[0]]
            add_issue("warning", "hyperref_order",
                      "hyperref 加载较早（其后还有 %d 个宏包）" % (len(packages) - hash_positions[0] - 1),
                      hp["file"], hp["line"],
                      "hyperref 通常应最后加载，过早加载易与其他宏包冲突",
                      "把 \\usepackage{hyperref} 移到导言区末尾（cleveref 之前）；若模板已固定顺序则保留模板。")
    if "cleveref" in pkg_names and "hyperref" in pkg_names:
        cpos = [i for i, p in enumerate(packages) if p["name"] == "cleveref"][0]
        hpos = [i for i, p in enumerate(packages) if p["name"] == "hyperref"][0]
        if cpos < hpos:
            cp = packages[cpos]
            add_issue("error", "package_order",
                      "cleveref 在 hyperref 之前加载", cp["file"], cp["line"],
                      "cleveref 必须在 hyperref 之后加载，否则引用格式失效或报错",
                      "调整导言区顺序：... \\usepackage{hyperref} \\usepackage{cleveref}。")
    if "natbib" in pkg_names and "biblatex" in pkg_names:
        add_issue("error", "bibliography_conflict", "同时加载 natbib 与 biblatex",
                  None, None, "两套参考文献系统冲突", "二选一：传统 bibtex+natbib，或 biblatex+biber；删除另一套加载与命令。")

    # --- 环境 ---
    for env in envs:
        name = env["name"]
        if env.get("unclosed"):
            add_issue("error", "unclosed_environment",
                      "环境 %s 在文件结束时仍未关闭" % name,
                      env["file"], env["begin_line"],
                      "\\begin{%s} 缺少对应 \\end{%s}" % (name, name),
                      "在环境内容末尾补 \\end{%s}；检查是否被注释或条件编译截断。" % name)
        if env.get("mismatch"):
            add_issue("error", "environment_mismatch",
                      "环境 %s 的 \\begin/\\end 不配对" % name,
                      env["file"], env["begin_line"],
                      "嵌套顺序错误：内层环境未关闭就关闭外层",
                      "按后进先出配对：先 \\end{内层} 再 \\end{外层}；逐个检查该环境块。")
        if env.get("stray_end"):
            add_issue("error", "stray_end",
                      "发现孤立的 \\end{%s}" % name, env["file"], env["end_line"],
                      "没有对应的 \\begin{%s}" % name,
                      "删除该 \\end 或补上缺失的 \\begin{%s}。" % name)
        pkg = ENV_PACKAGES.get(name)
        if name in CORE_ENVS:
            continue
        if pkg and pkg not in pkg_names:
            add_issue("error", "environment_undefined",
                      "环境 %s 需要宏包 %s，但导言区未加载" % (name, pkg),
                      env["file"], env["begin_line"],
                      "环境未定义，编译会报 Environment %s undefined" % name,
                      "在导言区加入 \\usepackage{%s}；若模板已提供同名环境，检查是否拼写错误。" % pkg)
        elif pkg is None and name not in ENV_PACKAGES and name not in defined_envs \
                and not name.startswith("tikz"):
            add_issue("warning", "unknown_environment",
                      "未知环境 %s（可能由模板/宏包定义）" % name,
                      env["file"], env["begin_line"],
                      "静态分析无法确认该环境来源",
                      "确认模板类或已加载宏包定义了 %s；若编译报 undefined，加载对应宏包。" % name)

    # --- 花括号 ---
    for b in brace_issues:
        add_issue("error", "brace_imbalance",
                  "花括号不平衡（余额 %d，首个多余 } 在第 %s 行）"
                  % (b["balance"], b.get("first_negative_line")),
                  b["file"], b.get("first_negative_line"),
                  "花括号不配对，常导致 Runaway argument / Paragraph ended before ... complete",
                  "从报错行向上查找最近的未闭合 {；检查宏参数中的中文标点、未转义 % 与 \\{ \\}。")

    # --- 标签与交叉引用 ---
    label_map = {}
    for lab in labels:
        if lab["key"] in label_map:
            add_issue("error", "duplicate_label",
                      "重复标签 %s（另见 %s:%d）"
                      % (lab["key"], label_map[lab["key"]]["file"], label_map[lab["key"]]["line"]),
                      lab["file"], lab["line"],
                      "同一 \\label 键被定义多次，\\ref 会指向最后一次，编号可能错误",
                      "为每个对象使用唯一键（如 eq:model、tab:main、fig:pipeline），并同步修改引用处。")
        else:
            label_map[lab["key"]] = lab
    # 标签类型：用于发现 \eqref 指向表格、\ref 指向公式等语义错配
    label_kinds = {}
    for eq in equations:
        if eq.get("label"):
            label_kinds[eq["label"]] = "equation"
    for t in tables:
        if t.get("label"):
            label_kinds[t["label"]] = "table"
    for f in figures:
        if f.get("label"):
            label_kinds[f["label"]] = "figure"
    for sec in sections:
        if sec.get("label"):
            label_kinds[sec["label"]] = "section"
    referenced = set()
    for ref in refs:
        referenced.add(ref["key"])
        kind = label_kinds.get(ref["key"])
        if ref["key"] not in label_map:
            add_issue("error", "undefined_reference",
                      "引用未定义标签 %s（%s）" % (ref["key"], ref["command"]),
                      ref["file"], ref["line"],
                      "\\ref 的目标标签不存在或拼写不一致",
                      "检查 \\label{%s} 是否存在/拼写一致；跨文件时确认该文件已被 \\input/\\include；"
                      "编译两遍让交叉引用收敛。" % ref["key"])
        elif ref["command"] == "\\eqref" and kind and kind != "equation":
            add_issue("warning", "reference_kind_mismatch",
                      "\\eqref{%s} 指向 %s 标签，不是公式" % (ref["key"], kind),
                      ref["file"], ref["line"],
                      "eqref 只适用于公式编号；对表格/图使用 \\ref 或 \\autoref",
                      "改为 \\ref{%s}（或 \\autoref），并确认编号显示正确。" % ref["key"])
        elif ref["command"] in ("\\ref", "\\autoref") and kind == "equation":
            add_issue("info", "reference_kind_hint",
                      "公式 %s 使用 %s，可考虑 \\eqref" % (ref["key"], ref["command"]),
                      ref["file"], ref["line"],
                      "公式引用通常加括号，\\eqref 更符合习惯",
                      "若模板要求括号编号，改为 \\eqref{%s}；否则保留。" % ref["key"])
    for lab in labels:
        if lab["key"] not in referenced:
            add_issue("info", "unused_label",
                      "标签 %s 未被任何 \\ref 引用" % lab["key"],
                      lab["file"], lab["line"],
                      "标签定义后未使用（不影响编译）",
                      "若该对象无需引用可删除标签；否则在正文补 \\ref{%s}。" % lab["key"])

    # --- 引用与文献表 ---
    thebib_keys = set()
    for rel, text in texts.items():
        if rel.endswith((".tex", ".ltx", ".bbl")):
            for m in re.finditer(r"\\bibitem\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", text):
                thebib_keys.add(m.group(1).strip())
    bib_keys = {}
    for e in bib_entries:
        if not e["key"]:
            continue
        if e["key"] in bib_keys:
            prev = bib_keys[e["key"]]
            # 同一文献同时存在 .bib 与 .bbl 是正常的，不算重复
            if e.get("type") == "bbl" or prev.get("type") == "bbl":
                if e.get("type") != "bbl":
                    bib_keys[e["key"]] = e
                continue
            add_issue("error", "duplicate_bib_key",
                      "BibTeX 键重复：%s" % e["key"], e["file"], e["line"],
                      "同一 key 出现多次，bibtex 只保留一条/报错",
                      "合并或重命名重复条目，并同步修改正文 \\cite。")
            bib_keys[e["key"]] = e
        else:
            bib_keys[e["key"]] = e
    all_keys = set(bib_keys) | thebib_keys
    cited_keys = set()
    nocite_all = False
    for c in cites:
        for k in c["keys"]:
            if k == "*":
                nocite_all = True
            else:
                cited_keys.add(k)
    has_bib_source = bool(bib_entries or thebib_keys)
    if cited_keys and not has_bib_source:
        add_issue("error", "missing_bibliography_source",
                  "正文有 \\cite 但工程中没有 .bib 条目、.bbl 或 \\bibitem",
                  cites[0]["file"], cites[0]["line"],
                  "参考文献数据源缺失，编译后引用显示 [?]",
                  "添加 .bib 文件并写 \\bibliography{文件名}（或 \\addbibresource），"
                  "或提供已有 .bbl，或把条目改为 \\bibitem；运行 bibtex/biber 后至少再编译两遍。")
    for c in cites:
        for k in c["keys"]:
            if k == "*":
                continue
            if has_bib_source and k not in all_keys:
                add_issue("error", "missing_citation_key",
                          "引用键 %s 不存在于 .bib/\\bibitem" % k,
                          c["file"], c["line"],
                          "正文 \\cite 的 key 与文献库不一致",
                          "在 .bib 中添加 %s 条目或修正 key；检查大小写、下划线与短横线；运行 bibtex/biber。" % k)
    if nocite_all:
        cited_keys |= set(bib_keys)
    for k, e in bib_keys.items():
        if k not in cited_keys and e.get("type") != "bbl":
            add_issue("info", "uncited_bib_entry",
                      "文献条目 %s 未被正文引用" % k, e["file"], e["line"],
                      "条目未使用（不影响编译，但可能被审稿人质疑）",
                      "在正文合适位置引用 \\cite{%s}，或从 .bib 删除未用条目。" % k)
    for b in bibs:
        vals = split_csv(b["value"])
        if b["kind"] == "bibliography":
            for v in vals:
                if not v.endswith(".bib"):
                    v = v + ".bib"
                if not any(Path(f).name == v for f in project.get("bib_files") or []) \
                        and v not in (project.get("inline_bib") or {}):
                    bbl_present = any(Path(f).name == Path(main_rel).stem + ".bbl"
                                      for f in project.get("bbl_files") or [])
                    sev = "warning" if bbl_present else "error"
                    add_issue(sev, "missing_bib_file",
                              "\\bibliography 指向的 %s 不存在%s"
                              % (v, "（工程自带 .bbl，可先用现有文献表编译）"
                                 if bbl_present else ""),
                              b["file"], b["line"],
                              "文献库文件缺失或路径错误；若已有 .bbl 仍可编译，但无法更新文献",
                              "把 %s 放到主文件目录，或修正 \\bibliography 路径；"
                              "若要更新文献，必须找回源 .bib 并重新运行 bibtex/biber。"
                              % v)
    if bib_entries and not any(b["kind"] in ("bibliography",) for b in bibs) and \
            not re.search(r"\\printbibliography", "\n".join(texts.values())):
        add_issue("warning", "no_bibliography_command",
                  "有 .bib 条目但没有 \\bibliography/\\printbibliography",
                  None, None, "文献库不会被排版",
                  "在正文末尾加入 \\bibliography{...}（bibtex）或 \\printbibliography（biblatex）。")

    # --- 图表 ---
    for t in tables:
        if t.get("no_tabular"):
            add_issue("warning", "table_no_tabular",
                      "table 环境中没有 tabular/longtable", t["file"], t["line"],
                      "浮动体为空或表格内容缺失",
                      "把 tabular 放入 table 环境，或确认该浮动体是否多余。")
        for r in t.get("row_mismatches") or []:
            add_issue("error", "table_column_mismatch",
                      "表格行列数不一致：列格式 %s 列，该行 %d 列"
                      % (t.get("columns"), r["expected"]),
                      t["file"], t["line"],
                      "行内 & 数量与列格式不匹配（Extra alignment tab 的常见根因）",
                      "按列格式增删 &；跨列用 \\multicolumn{n}{对齐}{内容}；"
                      "文本中的 & 必须写成 \\&。行内容：%s" % r["raw"][:80],
                      patch_hint="检查该表格每行 & 数量，必要时补 \\multicolumn。")
        if t.get("columns") and t["columns"] >= 5 and not t.get("longtable") \
                and "twocolumn" in (documentclass or {}).get("options", []) \
                and not re.search(r"[pmbX]", t.get("column_spec") or ""):
            add_issue("warning", "table_width_risk",
                      "双栏文档中 %d 列表格无弹性列（p/m/b/X）" % t["columns"],
                      t["file"], t["line"],
                      "固定列宽易溢出栏宽或页面",
                      "改用 tabularx 的 X 列、p{宽度}，或使用 table* 跨栏；"
                      "不要只用 \\resizebox 缩小掩盖溢出。")
        if t.get("resized"):
            add_issue("warning", "table_scaled",
                      "表格使用 resizebox/scalebox 缩放", t["file"], t["line"],
                      "缩放会改变字号，破坏模板一致性，可能掩盖列宽问题",
                      "优先调整列格式（p/m/X）与列数；确需缩放时在 uncertainty 说明并检查最终字号。")
        if t.get("vertical_rules") or (t.get("hline") and not t.get("booktabs")):
            add_issue("info", "table_style",
                      "表格未使用 booktabs 三线表样式", t["file"], t["line"],
                      "竖线/\\hline 不符合多数期刊三线表要求",
                      "导言区加 \\usepackage{booktabs}，用 \\toprule/\\midrule/\\bottomrule 替代 \\hline 与竖线。")
        if not t.get("label"):
            add_issue("warning", "table_missing_label",
                      "表格缺少 \\label", t["file"], t["line"],
                      "无法用 \\ref 交叉引用",
                      "在 \\caption 之后加 \\label{tab:唯一键}，并在正文引用。")
        if not t.get("caption"):
            add_issue("warning", "table_missing_caption",
                      "表格缺少 \\caption", t["file"], t["line"],
                      "浮动体题注缺失，不符合投稿要求",
                      "在 table 环境内、tabular 之前加 \\caption{...}，其后加 \\label。")
        if t.get("label_line") and t.get("caption_line") and t["label_line"] < t["caption_line"]:
            add_issue("info", "label_before_caption",
                      "表格 \\label 出现在 \\caption 之前", t["file"], t["label_line"],
                      "标签可能绑定到错误编号",
                      "把 \\label 移到 \\caption 之后同一浮动体内。")
    for f in figures:
        if not f.get("has_caption"):
            add_issue("warning", "figure_missing_caption",
                      "图缺少 \\caption", f["file"], f["line"],
                      "图注缺失，不符合投稿要求",
                      "在 figure 环境内加 \\caption{...}，其后加 \\label。")
        if not f.get("has_label"):
            add_issue("warning", "figure_missing_label",
                      "图缺少 \\label", f["file"], f["line"],
                      "无法用 \\ref 交叉引用",
                      "在 \\caption 之后加 \\label{fig:唯一键}。")
        for g in f.get("graphics") or []:
            found = resolve_graphic(g, f["file"], project)
            if not found:
                add_issue("error", "figure_missing_file",
                          "图片文件不存在：%s" % g, f["file"], f["line"],
                          "\\includegraphics 路径/扩展名/大小写错误",
                          "把图片放到主文件目录或 \\graphicspath 声明的目录；"
                          "pdfLaTeX 使用 pdf/png/jpg，EPS 需 epstopdf；检查文件名大小写。")
    if display_dollar:
        add_issue("info", "display_dollar",
                  "发现 %d 处 $$...$$ 显示公式" % len(display_dollar),
                  display_dollar[0]["file"], display_dollar[0]["line"],
                  "$$ 不是 LaTeX 推荐写法，部分模板/宏包会报错",
                  "改用 \\[ ... \\] 或 equation/align 环境；需要编号时用 equation。")
    for eq in equations:
        if eq["numbered"] and not eq["label"]:
            add_issue("info", "equation_no_label",
                      "编号公式缺少 \\label", eq["file"], eq["line"],
                      "无法交叉引用该公式",
                      "若正文需要引用，在公式内加 \\label{eq:唯一键}。")

    # --- 宏包与宏 ---
    for macro, pkg in MACRO_PACKAGES.items():
        if not pkg or pkg in pkg_names or macro in defined_macros:
            continue
        pattern = re.compile(r"\\%s\b" % re.escape(macro))
        hit = None
        for rel, text in texts.items():
            if not rel.endswith((".tex", ".ltx")):
                continue
            m = pattern.search(code_of(text))
            if m:
                hit = (rel, line_of(text, m.start()))
                break
        if hit:
            add_issue("warning", "missing_package_for_macro",
                      "使用 \\%s 但导言区未见宏包 %s" % (macro, pkg),
                      hit[0], hit[1],
                      "宏未定义时编译报 Undefined control sequence",
                      "在导言区加入 \\usepackage{%s}；若模板已定义该命令则忽略本提示。" % pkg)
    if any(ch.isalpha() and ord(ch) > 127 for ch in project.get("main_text") or ""):
        if not ({"inputenc", "fontspec", "ctex", "xeCJK"} & pkg_names):
            add_issue("info", "encoding_charset",
                      "非 ASCII 字符但未见 inputenc/fontspec/ctex",
                      main_rel, None,
                      "现代 LaTeX 默认 UTF-8；旧模板或特殊字符可能报 inputenc 错误",
                      "pdfLaTeX 可加 \\usepackage[utf8]{inputenc}（新发行版通常默认）；"
                      "中文用 ctex，或改用 XeLaTeX/LuaLaTeX + fontspec。")

    # --- 模板必填项（启发式，仅提示） ---
    main_parse = next((p for p in parses if p["file"] == main_rel), parses[0] if parses else None)
    if main_parse and documentclass and documentclass["name"] in {
            "article", "report", "elsarticle", "IEEEtran", "revtex4-1", "revtex4-2",
            "acmart", "llncs", "amsart"}:
        if not main_parse.get("title"):
            add_issue("warning", "missing_title", "未发现 \\title", main_rel, None,
                      "模板必填项缺失（若模板用自定义命令则忽略）",
                      "按模板要求填写 \\title{...}；不要编造标题，使用材料中的真实题目。")
        if not main_parse.get("author"):
            add_issue("warning", "missing_author", "未发现 \\author", main_rel, None,
                      "模板必填项缺失（若模板用自定义命令则忽略）",
                      "填写真实作者与单位；材料未提供时在 uncertainty 标注，不编造。")
        if not main_parse.get("maketitle") and documentclass["name"] in {
                "article", "report", "amsart"}:
            add_issue("info", "missing_maketitle", "有 title 但未发现 \\maketitle",
                      main_rel, None, "标题不会显示",
                      "在 \\begin{document} 后加入 \\maketitle（按模板要求）。")

    # --- 去重、编号、排序 ---
    dedup = []
    seen = set()
    for iss in issues:
        key = (iss["category"], iss["file"], iss["line"], _norm_ws(iss["message"]))
        if key in seen:
            continue
        seen.add(key)
        dedup.append(iss)
    order = {"error": 0, "warning": 1, "info": 2}
    dedup.sort(key=lambda x: (order.get(x["severity"], 3),
                              x.get("file") or "", x.get("line") or 0))
    dedup = dedup[:max_issues]
    for idx, iss in enumerate(dedup, 1):
        iss["id"] = "static-%03d" % idx

    counts = {
        "tex_files": len(tex_items), "bib_files": len(bib_file_info),
        "bbl_files": len(project.get("bbl_files") or []),
        "bib_entries": len(bib_entries), "sections": len(sections),
        "labels": len(labels), "references": len(refs), "citations": len(cites),
        "tables": len(tables), "figures": len(figures), "equations": len(equations),
        "packages": len(packages), "environments": len(envs),
        "errors": sum(1 for x in dedup if x["severity"] == "error"),
        "warnings": sum(1 for x in dedup if x["severity"] == "warning"),
        "info": sum(1 for x in dedup if x["severity"] == "info"),
    }
    return {
        "main_file": main_rel,
        "documentclass": documentclass,
        "packages": packages,
        "sections": sections,
        "labels": labels,
        "references": refs,
        "citations": cites,
        "bib_entries": bib_entries,
        "bib_files": bib_file_info,
        "bbl_files": [{"path": rel_posix(Path(p), root),
                       "sha256": sha256_file(p)}
                      for p in (project.get("bbl_files") or [])],
        "thebibliography_keys": sorted(thebib_keys),
        "label_kinds": label_kinds,
        "tables": tables,
        "figures": figures,
        "equations": equations,
        "environments": envs,
        "inputs": inputs,
        "bibliography_commands": bibs,
        "bibliographystyles": bibstyles,
        "display_dollar": display_dollar,
        "brace_issues": brace_issues,
        "issues": dedup,
        "counts": counts,
        "files": files_info,
    }


def resolve_graphic(path, tex_rel, project):
    """检查 \\includegraphics 目标文件是否存在。"""
    root = Path(project["root"])
    candidates = []
    p = Path(path)
    if p.is_absolute():
        candidates.append(p)
    else:
        candidates.append(root / p)
        candidates.append((root / tex_rel).parent / p)
    base = candidates[:]
    for c in base:
        if c.exists():
            return c
        if not c.suffix:
            for ext in GRAPHIC_EXTS:
                if c.with_suffix(ext).exists():
                    return c.with_suffix(ext)
    # graphicspath
    for rel_file in project.get("tex_files") or []:
        try:
            text = read_text(rel_file, limit=2_000_000)
        except Exception:
            continue
        for m in re.finditer(r"\\graphicspath\s*\{((?:\s*\{[^}]*\})*)\s*\}", text):
            for g in re.findall(r"\{([^}]*)\}", m.group(1)):
                c = root / g / p
                if c.exists():
                    return c
                if not c.suffix:
                    for ext in GRAPHIC_EXTS:
                        if c.with_suffix(ext).exists():
                            return c.with_suffix(ext)
    return None


# ---------------------------------------------------------------------------
# 编译驱动
# ---------------------------------------------------------------------------


def detect_engines():
    engines = {}
    for name in ("latexmk", "pdflatex", "xelatex", "lualatex", "bibtex",
                 "biber", "tectonic"):
        path = shutil.which(name)
        engines[name] = path
    return engines


def engine_version(name, path):
    try:
        if name == "tectonic":
            out = subprocess.run([path, "--version"], capture_output=True, text=True,
                                 timeout=15).stdout
        elif name in ("pdflatex", "xelatex", "lualatex"):
            out = subprocess.run([path, "--version"], capture_output=True, text=True,
                                 timeout=15).stdout
        elif name == "latexmk":
            out = subprocess.run([path, "--version"], capture_output=True, text=True,
                                 timeout=15).stdout
        elif name in ("bibtex", "biber"):
            out = subprocess.run([path, "--version"], capture_output=True, text=True,
                                 timeout=15).stdout
        else:
            out = ""
        return _norm_ws(out.splitlines()[0] if out else "")[:200]
    except Exception:
        return None


def _run(cmd, cwd, timeout):
    start = time.time()
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout)
        return {
            "command": " ".join(cmd), "returncode": proc.returncode,
            "duration_s": round(time.time() - start, 2),
            "stdout_tail": proc.stdout[-4000:] if proc.stdout else "",
            "stderr_tail": proc.stderr[-4000:] if proc.stderr else "",
            "timeout": False,
        }
    except subprocess.TimeoutExpired:
        return {"command": " ".join(cmd), "returncode": None,
                "duration_s": round(time.time() - start, 2),
                "stdout_tail": "", "stderr_tail": "", "timeout": True}
    except FileNotFoundError:
        return {"command": " ".join(cmd), "returncode": 127,
                "duration_s": 0.0, "stdout_tail": "", "stderr_tail": "not found",
                "timeout": False}


def _read_log(build_dir, main_rel):
    main_path = Path(main_rel)
    stem = main_path.stem
    candidates = [build_dir / main_path.with_suffix(".log"),
                  build_dir / (stem + ".log")]
    for cand in candidates:
        if cand.exists():
            return read_text(cand, limit=4_000_000), cand
    logs = sorted(build_dir.rglob("*.log"))
    if logs:
        # 优先与主文件同名的日志
        named = [p for p in logs if p.name == stem + ".log"]
        chosen = (named or logs)[0]
        return read_text(chosen, limit=4_000_000), chosen
    return "", None


def guess_engine(text):
    """根据源码特征猜测引擎：fontspec/unicode-math/ctex 通常需要 XeLaTeX。"""
    low = (text or "").lower()
    if "\\directlua" in low or "\\usepackage{luacode}" in low or \
            "\\usepackage{luatexja}" in low:
        return "lualatex"
    hints = ("\\usepackage{fontspec}", "\\setmainfont", "\\setsansfont",
             "\\setmonofont", "\\usepackage{unicode-math}",
             "\\usepackage{xecjk}", "\\usepackage{ctex}",
             "\\documentclass{ctex", "\\usepackage{xltxtra}",
             "\\setcjkmainfont")
    if any(h in low for h in hints):
        return "xelatex"
    return None


def compile_project(build_dir, main_rel, timeout=180, prefer=None):
    """在 build_dir 编译 main_rel；返回真实编译信息（无引擎时 available=False）。"""
    build_dir = Path(build_dir)
    engines = detect_engines()
    choice = None
    driver = "pdf"
    if prefer in ("xelatex", "lualatex"):
        driver = prefer
        if engines.get("latexmk"):
            choice = "latexmk"
        elif engines.get(prefer):
            choice = prefer
        elif engines.get("pdflatex"):
            choice = "pdflatex"
            driver = "pdf"
    elif prefer in ("pdflatex", "latexmk", "tectonic"):
        if engines.get(prefer):
            choice = prefer
    if choice is None:
        for cand in ("latexmk", "pdflatex", "xelatex", "lualatex", "tectonic"):
            if engines.get(cand):
                choice = cand
                break
    if not choice:
        return {
            "available": False, "executed": False, "engine": None,
            "reason": "未检测到 latexmk / pdflatex / xelatex / lualatex / tectonic；"
                      "已完成静态分析，未生成 PDF，也未伪造编译日志",
            "engines": {k: bool(v) for k, v in engines.items()},
            "log_source": "none",
        }

    stem = Path(main_rel).stem
    commands = []
    passes = []
    start = time.time()

    if choice == "latexmk":
        flag = {"xelatex": "-xelatex", "lualatex": "-lualatex"}.get(driver, "-pdf")
        cmd = [engines["latexmk"], flag, "-interaction=nonstopmode",
               "-file-line-error", "-f", main_rel]
        passes.append(_run(cmd, build_dir, timeout))
        commands.append(" ".join(cmd))
    elif choice in ("pdflatex", "xelatex", "lualatex"):
        engine = engines[choice]
        cmd = [engine, "-interaction=nonstopmode", "-file-line-error", main_rel]
        passes.append(_run(cmd, build_dir, timeout))
        commands.append(" ".join(cmd))
        aux = build_dir / Path(main_rel).with_suffix(".aux")
        bib_stem = str(Path(main_rel).with_suffix(""))
        if aux.exists():
            aux_text = read_text(aux, limit=1_000_000)
            if "\\bibdata" in aux_text or "\\citation" in aux_text:
                if (build_dir / Path(main_rel).with_suffix(".bcf")).exists() and engines.get("biber"):
                    bcmd = [engines["biber"], bib_stem]
                    passes.append(_run(bcmd, build_dir, timeout))
                    commands.append(" ".join(bcmd))
                elif engines.get("bibtex"):
                    bcmd = [engines["bibtex"], bib_stem]
                    passes.append(_run(bcmd, build_dir, timeout))
                    commands.append(" ".join(bcmd))
        for _ in range(2):
            passes.append(_run(cmd, build_dir, timeout))
            commands.append(" ".join(cmd))
    else:  # tectonic
        cmd = [engines["tectonic"], "-X", "compile", main_rel, "--keep-logs"]
        passes.append(_run(cmd, build_dir, timeout))
        commands.append(" ".join(cmd))
        pdf_probe = build_dir / (stem + ".pdf")
        if passes[-1].get("returncode") not in (0, None) and not pdf_probe.exists():
            # 兼容旧版 tectonic：tectonic main.tex --keep-logs
            fallback = [engines["tectonic"], main_rel, "--keep-logs"]
            passes.append(_run(fallback, build_dir, timeout))
            commands.append(" ".join(fallback))

    log_text, log_path = _read_log(build_dir, main_rel)
    pdf_path = build_dir / Path(main_rel).with_suffix(".pdf")
    if not pdf_path.exists():
        pdfs = sorted(build_dir.rglob("*.pdf"))
        pdf_path = pdfs[0] if pdfs else None

    returncode = passes[-1]["returncode"] if passes else None
    success = bool(pdf_path and pdf_path.exists() and returncode == 0)
    if pdf_path and pdf_path.exists() and returncode not in (0, None):
        # 有些警告会让 latexmk 返回非零但 PDF 已产出；以日志致命错误为准
        success = "! " not in log_text and "Fatal error occurred" not in log_text
    info = {
        "available": True, "executed": True, "engine": choice,
        "driver": driver,
        "engine_path": engines.get(choice),
        "version": engine_version(choice, engines.get(choice)) if engines.get(choice) else None,
        "engines": {k: bool(v) for k, v in engines.items()},
        "commands": commands, "passes": passes, "pass_count": len(passes),
        "returncode": returncode,
        "success": success,
        "duration_s": round(time.time() - start, 2),
        "timeout": any(p.get("timeout") for p in passes),
        "log_source": "compile",
        "log_path": str(log_path) if log_path else None,
        "pdf_path": str(pdf_path) if pdf_path and pdf_path.exists() else None,
        "pdf_sha256": sha256_file(pdf_path) if pdf_path and pdf_path.exists() else None,
        "pdf_bytes": pdf_path.stat().st_size if pdf_path and pdf_path.exists() else None,
        "pdf_pages": pdf_pages(pdf_path) if pdf_path and pdf_path.exists() else None,
    }
    if not log_text:
        info["notes"] = ["编译命令已执行，但未找到 .log 文件；请检查编译输出"]
    return info


def pdf_pages(path):
    try:
        out = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True,
                             timeout=15).stdout
        m = re.search(r"^Pages:\s*(\d+)", out, re.MULTILINE)
        if m:
            return int(m.group(1))
    except Exception:
        pass
    try:
        import pymupdf  # noqa: F401
        doc = pymupdf.open(str(path))
        n = doc.page_count
        doc.close()
        return n
    except Exception:
        return None


def render_preview(pdf_path, out_dir, dpi=90):
    """用 pdftoppm 渲染首页 PNG；没有工具时返回 None（不伪造预览）。"""
    if not pdf_path or not Path(pdf_path).exists():
        return None
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir / "main"
    try:
        proc = subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-f", "1", "-l", "1",
                               str(pdf_path), str(prefix)],
                              capture_output=True, text=True, timeout=60)
        if proc.returncode == 0:
            candidates = sorted(out_dir.glob("main*.png"))
            if candidates:
                target = out_dir / "main.png"
                if candidates[0] != target:
                    shutil.move(str(candidates[0]), str(target))
                return str(target)
    except Exception:
        pass
    try:
        import pymupdf
        doc = pymupdf.open(str(pdf_path))
        page = doc[0]
        pix = page.get_pixmap(dpi=dpi)
        target = out_dir / "main.png"
        pix.save(str(target))
        doc.close()
        return str(target)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 编译日志诊断
# ---------------------------------------------------------------------------

FILE_LINE_RE = re.compile(
    r"^(?P<file>(?:\.{0,2}/)?[^\s:()]+\.(?:tex|ltx|sty|cls|def|bbl|aux|toc))"
    r":(?P<line>\d+):\s*(?P<rest>.*)$")

WARN_PATTERNS = [
    ("undefined_reference", re.compile(r"(?:LaTeX|Package \w+) Warning: Reference [`']([^`']+)[`'] .*undefined")),
    ("undefined_citation", re.compile(r"(?:LaTeX|Package \w+) Warning: Citation [`']([^`']+)[`'] .*undefined")),
    ("undefined_citation", re.compile(r"Package natbib Warning: Citation [`']([^`']+)[`'].*undefined")),
    ("biber_needed", re.compile(r"Please \(re\)run Biber|run Biber on the file")),
    ("rerun", re.compile(r"Rerun to get|Label\(s\) may have changed|Please rerun LaTeX")),
    ("rerunfilecheck", re.compile(r"Package rerunfilecheck Warning")),
    ("overfull_hbox", re.compile(r"Overfull \\hbox \(([\d.]+)pt too wide\).*lines? (\d+)")),
    ("overfull_vbox", re.compile(r"Overfull \\vbox \(([\d.]+)pt too high\)")),
    ("underfull", re.compile(r"Underfull \\[hv]box")),
    ("font_shape", re.compile(r"Font shape [`'][^`']+[`'] (?:undefined|not available)")),
    ("font_missing", re.compile(r"Font .* not found|mktexpk: .*failed")),
    ("hyperref_warning", re.compile(r"Package hyperref Warning: (.*)")),
    ("package_warning", re.compile(r"Package (\w+) Warning: (.*)")),
    ("latex_warning", re.compile(r"LaTeX Warning: (.*)")),
    ("class_warning", re.compile(r"Class (\w+) Warning: (.*)")),
    ("pdftex_warning", re.compile(r"pdfTeX warning.*: (.*)")),
]


def _error_template(msg, context, file, line):
    """返回 (root_cause, fix, auto_fixable, patch_hint)。"""
    low = msg.lower()
    ctx_first = next((c for c in context if c.strip() and not c.startswith(("l.", "<"))), "")
    macro_m = re.search(r"\\([A-Za-z@]+)", ctx_first or msg)
    macro = macro_m.group(1) if macro_m else None

    fm_any = re.search(r"file\s+[`']([^`']+)[`']\s+not\s+found", msg, re.I)
    fname_any = fm_any.group(1) if fm_any else ""
    if fm_any and fname_any.endswith((".sty", ".cls", ".def")):
        fm = fm_any
        fname = fm.group(1) if fm else "?"
        if fname.endswith(".cls"):
            stem = fname[:-4]
            return ("缺少文档类文件 %s（模板未安装或未随工程提供）" % fname,
                    "安装文档类（如 tlmgr install %s）或把 %s 放到主文件同目录；"
                    "不要用其他文档类顶替模板。" % (stem, fname), False,
                    "在导言区确认 \\documentclass{%s} 与模板版本一致。" % stem)
        stem = fname.rsplit(".", 1)[0]
        return ("缺少宏包文件 %s（TeX 发行版未安装该包，或项目未附带）" % fname,
                "安装提供 %s 的宏包（如 tlmgr install %s；包名可能与文件名不同，"
                "用 `tlmgr search --global --file %s` 查找），或把模板自带的 .sty 放到工程目录；"
                "删除功能代码并不能真正修复模板要求。" % (fname, stem, fname),
                False, "在导言区定位 \\usepackage{%s}，安装后重编译。" % stem)
    if "undefined control sequence" in low:
        pkg = MACRO_PACKAGES.get(macro or "")
        root = "命令 \\%s 未定义（宏包未加载、拼写错误，或命令不能在此模式使用）" % (macro or "?")
        if pkg:
            fix = "在导言区加入 \\usepackage{%s}；若模板已定义该命令，检查是否在导言区之前使用。" % pkg
            hint = "在 \\begin{document} 前加入 \\usepackage{%s}。" % pkg
        elif macro and macro in ("begin", "end", "item", "caption", "label", "ref"):
            fix = "检查 \\%s 的参数与位置（是否在数学模式/表格外误用）；确认环境已正确开始。" % macro
            hint = "查看 l.%s 附近源码，按上下文修正。" % (line or "?")
        else:
            fix = "若是宏包命令：查文档并在导言区加载对应宏包；若是自定义宏：先用 \\newcommand 定义；" \
                  "若是拼写错误：改为正确命令。"
            hint = "查看 l.%s 附近的 \\%s，确认来源宏包/定义。" % (line or "?", macro or "?")
        return root, fix, False, hint
    if "missing $ inserted" in low:
        return ("数学符号/上下标出现在文本模式（未用 $...$ 包裹）",
                "给数学内容加 $...$ 或 \\(...\\)；正文中的 _ ^ & # 需转义（\\_ \\& \\#）；"
                "表格内 & 是列分隔符，文本 & 写 \\&。", False,
                "检查 l.%s 附近最近的 _ ^ 或数学命令。" % (line or "?"))
    if "extra }" in low or "missing }" in low or "runaway argument" in low \
            or "paragraph ended before" in low or "missing { inserted" in low:
        return ("花括号不配对（多 } / 少 } / 宏参数未闭合）",
                "从报错行向上找最近的未闭合 {；检查宏参数中的中文标点、未转义 % 与 \\{ \\}；"
                "整段注释时确认 % 没有截断后续括号。", False,
                "在 l.%s 附近做括号配对检查，或临时注释该段定位。" % (line or "?"))
    if "environment" in low and "undefined" in low:
        em = re.search(r"environment\s+([A-Za-z*]+)\s+undefined", msg, re.I)
        env = em.group(1) if em else "?"
        pkg = ENV_PACKAGES.get(env)
        return ("环境 %s 未定义" % env,
                ("在导言区加载 \\usepackage{%s}；若模板已定义，检查名称拼写与模板版本。" % pkg)
                if pkg else "加载定义该环境的宏包，或改回模板已提供的环境。",
                False, "检查 \\begin{%s} 的宏包来源与拼写。" % env)
    if "on input line" in low and "ended by" in low:
        m = re.search(r"\\begin\{([^}]+)\}.*ended by \\end\{([^}]+)\}", msg)
        b, e = (m.group(1), m.group(2)) if m else ("?", "?")
        return ("环境嵌套错误：\\begin{%s} 被 \\end{%s} 关闭" % (b, e),
                "按后进先出配对 \\begin/\\end；检查漏写 \\end{%s}、重复 \\end，"
                "或环境跨越了分段/子文件边界。" % b, False,
                "在 l.%s 附近检查环境栈。" % (line or "?"))
    if "extra alignment tab" in low or "misplaced alignment tab" in low:
        return ("表格列数与 & 数量不一致，或 & 出现在表格外",
                "按列格式增删 &；跨列用 \\multicolumn{n}{对齐}{内容}；"
                "文本中的 & 写成 \\&；确认 tabular 的列格式与每行一致。", False,
                "检查 l.%s 所在表格的列格式与行内 &。" % (line or "?"))
    if "missing \\item" in low or "perhaps a missing \\item" in low:
        return ("列表环境缺少 \\item", "在 itemize/enumerate/description 内先写 \\item，再写内容；"
                "不要在 \\begin{...} 后直接跟文本。", False,
                "检查 l.%s 附近的列表环境。" % (line or "?"))
    if "no line here to end" in low:
        return ("\\\\ 出现在不允许换行的位置", "删除多余 \\\\，用空行分段；"
                "标题/作者块中的 \\\\ 应在 \\maketitle 前按模板要求使用。", False,
                "检查 l.%s 附近是否有多余 \\\\。" % (line or "?"))
    if "already defined" in low:
        return ("命令/环境重复定义", "用 \\providecommand 或 \\renewcommand 代替重复定义；"
                "检查是否重复加载同一宏包，或模板已定义该命令。", False,
                "定位 l.%s 附近的 \\newcommand/\\def。" % (line or "?"))
    if "option clash" in low:
        pm = re.search(r"option clash for package\s+(\w+)", msg, re.I)
        return ("宏包 %s 以不同选项重复加载" % (pm.group(1) if pm else "?"),
                "把选项合并到第一次 \\usepackage，删除后面的重复加载；"
                "确认模板要求的选项没有被覆盖。", False,
                "搜索该宏包的所有 \\usepackage 行并合并选项。")
    if "unknown option" in low or "keyval error" in low or "unknown key" in low:
        return ("宏包/文档类选项不受支持（版本不匹配或拼写错误）",
                "查阅当前 TeX 发行版与宏包文档，删除无效选项或升级宏包；"
                "模板要求的选项不要随意改。", False,
                "检查 l.%s 附近 \\usepackage[...] 的选项拼写。" % (line or "?"))
    if "unicode character" in low or "inputenc error" in low:
        cm = re.search(r"Unicode character\s+([^\s(]+)\s+\(U\+([0-9A-Fa-f]+)\)", msg)
        ch = cm.group(1) if cm else "?"
        return ("字符 %s 无法用当前编码/字体排版" % ch,
                "pdfLaTeX 时代优先用 ASCII 命令（如 \\textendash、\\textdegree）；"
                "或加 \\usepackage[utf8]{inputenc}（新发行版默认），"
                "中文用 ctex，复杂 Unicode 改用 XeLaTeX/LuaLaTeX + fontspec。", False,
                "定位 l.%s 的该字符并替换。" % (line or "?"))
    if "font" in low and ("not found" in low or "undefined" in low):
        fm = re.search(r"font\s+[`']([^`']+)", msg, re.I)
        return ("字体 %s 缺失或未配置" % (fm.group(1) if fm else "?"),
                "安装字体/字体宏包（tlmgr install），或改用 lmodern、"
                "fontspec 可用的系统字体；不要靠缩放掩盖缺字。", False,
                "检查导言区字体设置与 TeX 发行版字体包。")
    if "capacity exceeded" in low:
        return ("TeX 内存/循环超限", "检查递归宏、无限循环或超大表格；"
                "必要时提高 main_memory（texmf.cnf）；分段编译定位触发点。", False,
                "从 l.%s 附近开始注释二分定位。" % (line or "?"))
    if fname_any.endswith((".png", ".jpg", ".jpeg", ".pdf", ".eps", ".ps", ".svg")):
        return ("图片文件不存在：%s" % fname_any,
                "检查 \\includegraphics 路径/扩展名/大小写；图片放主文件目录或 "
                "\\graphicspath 声明目录；pdfLaTeX 用 pdf/png/jpg，EPS 需 epstopdf。",
                False, "检查 l.%s 附近 \\includegraphics 的路径。" % (line or "?"))
    if "i can't find file" in low or "file not found" in low:
        fm = re.search(r"file\s+[`']([^`']+)[`']", msg, re.I)
        return ("找不到文件 %s" % (fm.group(1) if fm else "?"),
                "检查文件名大小写、相对路径与 \\input/\\include 目标；"
                "文件应放在主文件目录或 TEXINPUTS 路径。", False,
                "检查 l.%s 附近的文件名。" % (line or "?"))
    if "citation" in low and "undefined" in low:
        cm = re.search(r"citation\s+[`']([^`']+)[`']", msg, re.I)
        return ("引用键 %s 未找到（.bib 缺失条目或未运行 bibtex/biber）" % (cm.group(1) if cm else "?"),
                "在 .bib 添加对应条目或修正 key；运行 bibtex/biber 后至少再编译两遍；"
                "检查 \\bibliography 路径与样式。", False,
                "检查该 key 与 .bib 条目的大小写/短横线。")
    if "reference" in low and "undefined" in low:
        rm = re.search(r"reference\s+[`']([^`']+)[`']", msg, re.I)
        return ("交叉引用 %s 未定义（标签缺失或编译轮次不足）" % (rm.group(1) if rm else "?"),
                "检查 \\label 是否存在/拼写一致；编译两遍让交叉引用收敛；"
                "若标签在被注释文件中，恢复该文件。", False,
                "搜索该 key 的 \\label 与 \\ref。")
    if "biblatex" in low and "error" in low:
        return ("biblatex 配置/后端错误",
                "确认 backend=biber 且运行 biber；不要与 bibtex+natbib 混用；"
                "删除旧 .bbl/.bcf 后重编译。", False,
                "检查导言区 biblatex 选项与构建命令。")
    if "natbib" in low and "bibliography not compatible" in low:
        return ("natbib 与当前 .bst 样式不兼容",
                "改用 plainnat/unsrtnat/apalike 等作者-年份样式，或设置 numbers 选项；"
                "确认 .bst 文件存在。", False,
                "检查 \\bibliographystyle 与 natbib 选项。")
    if "hyperref" in low and ("driver" in low or "wrong" in low):
        ctx_all = " ".join(context).lower()
        if "xetex is running" in ctx_all or "because xetex" in ctx_all:
            return ("源码在 XeTeX 引擎下加载了 ps2pdf 驱动（条件分支选错引擎）",
                    "优先用 pdflatex 编译；若必须用 XeTeX/LuaLaTeX，"
                    "把驱动选项改为 xetex/luatex 或删除 driver=... 让 hyperref 自动选择，"
                    "并用 iftex 的 \\ifPDFTeX/\\ifXeTeX 分支判断，而不是只判断 \\ifpdf。",
                    False, "检查导言区 \\ifpdf ... \\else ... \\fi 中的 hyperref 选项。")
        return ("hyperref 驱动选项与编译引擎不匹配",
                "删除 driver=... 选项，让 hyperref 自动选择；"
                "确认使用 pdflatex/xelatex/lualatex 对应驱动。", False,
                "检查 \\usepackage[...]{hyperref}。")
    if "unknown float option" in low:
        return ("浮动体位置选项不受支持（如未加载 float 就用 [H]）",
                "加载 \\usepackage{float} 后使用 [H]，或改用 [htbp]；"
                "模板可能禁用 H。", False, "检查 l.%s 的 \\begin{figure}[...]。" % (line or "?"))
    if "too many unprocessed floats" in low or "float(s) lost" in low:
        return ("浮动体队列溢出", "减少浮动体或加 \\clearpage 清空队列；"
                "检查是否在循环/表格中重复生成浮动体。", False,
                "在章节边界加 \\clearpage 定位。")
    if "not in outer par mode" in low:
        return ("浮动体放在不允许的位置（如 minipage/box 内）",
                "把 figure/table 移出 minipage/box；或在 minipage 内使用非浮动环境"
                "（如 captionof）。", False, "检查 l.%s 附近的浮动体嵌套。" % (line or "?"))
    if "caption outside float" in low:
        return ("\\caption 不在 table/figure 浮动体内",
                "把 \\caption 放进 table/figure 环境；longtable 的 caption 放在表体内；"
                "非浮动表格用 \\captionof。", False,
                "检查 l.%s 附近 \\caption 的位置。" % (line or "?"))
    if "missing \\begin{document}" in low:
        return ("正文前有文本/命令导致 Missing \\begin{document}",
                "确保所有正文内容在 \\begin{document} 之后；导言区只放宏包/定义。", False,
                "检查 \\begin{document} 之前的文本。")
    if "can be used only in preamble" in low:
        return ("导言区专用命令出现在正文",
                "把 \\usepackage/\\documentclass 等移到 \\begin{document} 之前；"
                "正文中需要时改用 \\RequirePackage 或重构。", False,
                "检查 l.%s 附近的宏包加载。" % (line or "?"))
    if "two \\documentclass" in low or "two \\documentstyle" in low:
        return ("重复的 \\documentclass", "只保留一个 \\documentclass；"
                "子文件不要包含文档类声明。", False, "搜索所有 .tex 的 \\documentclass。")
    if "unknown graphics extension" in low:
        return ("图片扩展名不被当前引擎支持",
                "pdfLaTeX 用 pdf/png/jpg；EPS 加 epstopdf 或先转换为 PDF；"
                "XeLaTeX 可用更多格式。", False,
                "检查 l.%s 的 \\includegraphics 扩展名。" % (line or "?"))
    if "emergency stop" in low or "fatal error occurred" in low or "job aborted" in low:
        return ("编译被终止（通常是前置致命错误或交互等待）",
                "先修复上面的第一个根因错误；使用 -interaction=nonstopmode 收集完整日志；"
                "不要只处理最后一条错误。", False,
                "按 errors 列表从第一个非级联错误开始修复。")
    if "no pages of output" in low:
        return ("没有生成任何页面", "检查 \\begin{document} 是否执行、是否在导言区提前结束；"
                "查看前一条致命错误。", False, "从第一个错误开始修复。")
    if "pdftex error" in low:
        return ("pdfTeX 输出阶段错误（字体扩展/图片格式/目标文件写入）",
                "检查图片格式（pdfLaTeX 用 pdf/png/jpg）、字体扩展设置与输出目录写权限；"
                "必要时先编译最小文档排除图片问题。", False,
                "查看 l.%s 附近与日志中的 pdfTeX error 上下文。" % (line or "?"))
    if "include cannot be nested" in low:
        return ("\\include 不能嵌套", "把 \\include 改为 \\input，或重构为单层 include；"
                "子文件内不要再次 \\include。", False, "检查 l.%s 的 \\include。" % (line or "?"))
    if "multiple \\label" in low:
        return ("同一公式/对象出现多个 \\label", "每个公式只保留一个 \\label；"
                "需要多个引用名时用 \\label{main} 并在正文统一引用。", False,
                "检查 l.%s 附近的 \\label。" % (line or "?"))
    if "pdftex error" in low:
        return ("pdfTeX 输出阶段错误（字体扩展/图片格式/目标文件写入）",
                "检查图片格式（pdfLaTeX 用 pdf/png/jpg）、字体扩展设置与输出目录写权限；"
                "必要时先编译最小文档排除图片问题。", False,
                "查看 l.%s 附近与日志中的 pdfTeX error 上下文。" % (line or "?"))
    if "missing number" in low or "illegal unit" in low:
        return ("长度/编号参数缺失或单位非法",
                "检查 \\vspace/\\hspace/\\includegraphics[width=...] 的参数与单位；"
                "不要留空参数。", False, "检查 l.%s 的命令参数。" % (line or "?"))
    if "double superscript" in low or "double subscript" in low:
        return ("上下标重复（如 x^a^b）", "用 { } 分组：x^{a+b}、x_{i}^{2}；"
                "检查是否漏写括号。", False, "检查 l.%s 的 ^/_ 用法。" % (line or "?"))
    if "bad math environment delimiter" in low:
        return ("数学环境定界符不匹配（$ \\( \\[ 混用）",
                "统一使用 $...$、\\(...\\)、\\[...\\] 或 equation/align；"
                "检查是否漏写结束定界符。", False, "检查 l.%s 附近的数学定界符。" % (line or "?"))
    if "display math should end with $$" in low:
        return ("$$ 显示公式未闭合", "改用 \\[ ... \\] 或 equation 环境，确保成对闭合。", False,
                "检查 l.%s 附近的 $$。" % (line or "?"))
    if "allowed only in math mode" in low or "invalid in math mode" in low \
            or "math mode" in low:
        return ("命令在错误的数学/文本模式下使用",
                "数学命令放进 $...$ 或数学环境；文本命令用 \\text{...}；"
                "检查是否漏写 $ 或提前结束数学环境。", False,
                "检查 l.%s 附近的模式切换。" % (line or "?"))
    if "extra }, or forgotten $" in low:
        return ("多余 } 或数学模式未闭合",
                "检查该行括号与 $ 配对；数学环境内不要直接写文本。", False,
                "检查 l.%s 的 } 与 $。" % (line or "?"))
    if "use of" in low and "doesn't match its definition" in low:
        return ("命令参数形式不符合定义（宏参数/分隔符错误）",
                "查该命令文档，按定义提供参数；检查是否把可选参数写成必选。", False,
                "检查 l.%s 附近命令的参数顺序。" % (line or "?"))
    if "package" in low and "error" in low:
        pm = re.search(r"Package\s+(\w+)\s+Error:\s*(.*)", msg, re.I)
        return ("宏包 %s 报错：%s" % (pm.group(1) if pm else "?",
                                     (pm.group(2) if pm else msg)[:160]),
                "按该宏包文档检查选项与命令用法；确认宏包版本与模板匹配；"
                "不要通过删除宏包来绕过模板要求。", False,
                "定位 l.%s 附近该宏包的调用。" % (line or "?"))
    if "class" in low and "error" in low:
        cm = re.search(r"Class\s+(\w+)\s+Error:\s*(.*)", msg, re.I)
        return ("文档类 %s 报错：%s" % (cm.group(1) if cm else "?",
                                       (cm.group(2) if cm else msg)[:160]),
                "按模板说明检查选项与必填命令；确认 .cls 版本与模板一致。", False,
                "定位 l.%s 附近文档类选项/命令。" % (line or "?"))
    return ("未归类的 LaTeX 错误：%s" % msg[:200],
            "按 l.%s 附近源码与日志上下文检查；先用最小可编译片段二分定位；"
            "不要删除模板要求的内容来换取编译通过。" % (line or "?"),
            False, "查看该错误前后 10 行日志与对应源码。")


def parse_compile_log(log_text, source_path=None):
    """解析 TeX 编译日志：错误分类、文件/行定位、级联与警告。"""
    lines = log_text.splitlines()
    errors = []
    warnings = []
    current_tex = None
    last_any = None
    fatal_id = None
    fatal_seen = False

    def add_error(msg, file=None, line=None, context=None, raw=None):
        nonlocal fatal_id, fatal_seen
        context = context or []
        root, fix, auto, hint = _error_template(msg, context, file, line)
        low = msg.lower()
        terminal = any(k in low for k in ("emergency stop", "fatal error occurred",
                                          "job aborted", "no pages of output"))
        category = _category_of(msg)
        eid = "err-%03d" % (len(errors) + 1)
        rec = {
            "id": eid, "severity": "error", "category": category,
            "message": _norm_ws(msg)[:400], "file": file, "line": line,
            "package": _package_of(msg), "context": [_norm_ws(c)[:220] for c in context[:12]],
            "raw": [_norm_ws(r)[:220] for r in (raw or [])[:12]],
            "root_cause": root, "fix": fix, "auto_fixable": auto,
            "patch_hint": hint, "is_cascade": False, "cascade_of": None,
            "terminal": terminal,
        }
        if fatal_seen and not terminal:
            rec["is_cascade"] = True
            rec["cascade_of"] = fatal_id
            rec["severity"] = "cascade"
        errors.append(rec)
        if terminal:
            # Emergency stop / Fatal error 通常是前一条错误的后果，不应作为独立根因
            prior = [x for x in errors if x["id"] != eid
                     and not x.get("is_cascade") and not x.get("terminal")]
            if prior:
                rec["is_cascade"] = True
                rec["cascade_of"] = prior[-1]["id"]
                rec["severity"] = "cascade"
                fatal_id = prior[-1]["id"]
            elif fatal_id is None:
                fatal_id = eid
            fatal_seen = True
        return rec

    i = 0
    while i < len(lines):
        raw_line = lines[i]
        line = raw_line.rstrip()
        # 跟踪文件上下文
        for fm in re.finditer(r"\((?:\./)?([^\s()]+\.(?:tex|ltx|sty|cls|def))", line):
            last_any = fm.group(1)
            if fm.group(1).endswith((".tex", ".ltx")):
                current_tex = fm.group(1)
        fm = FILE_LINE_RE.match(line)
        if fm:
            rest = fm.group("rest").strip()
            file = fm.group("file").lstrip("./")
            ln = int(fm.group("line"))
            if rest.startswith("!") or (rest and not re.match(
                    r"^(?:LaTeX|Package|Class|pdfTeX|Overfull|Underfull)\s+Warning", rest)):
                msg = rest[1:].strip() if rest.startswith("!") else rest
                context, raw_ctx, j = [], [], i + 1
                saw_l = False
                while j < len(lines) and j < i + 16:
                    l2 = lines[j].rstrip()
                    if l2.startswith("!"):
                        break
                    if FILE_LINE_RE.match(l2) and "Warning" not in l2:
                        break
                    if l2.startswith("l."):
                        lm = re.match(r"l\.(\d+)\s*(.*)", l2)
                        if lm:
                            ln = int(lm.group(1))
                            context.append(lm.group(2))
                            raw_ctx.append(l2)
                            saw_l = True
                        j += 1
                        continue
                    if re.match(r"^\s*$", l2):
                        if saw_l:
                            break
                        j += 1
                        continue
                    context.append(l2)
                    raw_ctx.append(l2)
                    j += 1
                add_error(msg, file, ln, context, raw_ctx)
                i = max(i + 1, j)
                continue
        if line.startswith("!"):
            msg = line[1:].strip()
            context, raw_ctx, j = [], [], i + 1
            ln = None
            saw_l = False
            while j < len(lines) and j < i + 16:
                l2 = lines[j].rstrip()
                if l2.startswith("!"):
                    break
                if l2.startswith("l."):
                    lm = re.match(r"l\.(\d+)\s*(.*)", l2)
                    if lm:
                        ln = int(lm.group(1))
                        context.append(lm.group(2))
                        raw_ctx.append(l2)
                        saw_l = True
                    j += 1
                    continue
                if FILE_LINE_RE.match(l2) and "Warning" not in l2:
                    break
                if re.match(r"^\s*$", l2):
                    if saw_l:
                        break
                    j += 1
                    continue
                context.append(l2)
                raw_ctx.append(l2)
                j += 1
            pkg = _package_of(msg)
            pkg_file = _find_package_file(lines, i, pkg) if pkg else None
            if pkg_file:
                # 宏包内部错误：优先指向该宏包文件，而不是主文件
                file = pkg_file
            else:
                file = current_tex or last_any
            add_error(msg, file, ln, context, raw_ctx)
            i = max(i + 1, j)
            continue
        i += 1

    # 警告解析
    warn_seen = {}
    for idx, line in enumerate(lines):
        for cat, rx in WARN_PATTERNS:
            m = rx.search(line)
            if not m:
                continue
            key = (cat, m.group(0)[:180])
            if key in warn_seen:
                warn_seen[key]["count"] += 1
                continue
            rec = {"id": "warn-%03d" % (len(warnings) + 1), "severity": "warning",
                   "category": cat, "message": _norm_ws(m.group(0))[:300],
                   "line_in_log": idx + 1, "count": 1}
            if cat in ("undefined_reference", "undefined_citation"):
                rec["key"] = m.group(1)
            if cat == "overfull_hbox":
                rec["points"] = m.group(1)
                rec["source_line"] = int(m.group(2)) if m.lastindex and m.lastindex >= 2 else None
            warnings.append(rec)
            warn_seen[key] = rec
            break
    # 警告按类别汇总
    warn_categories = {}
    for w in warnings:
        warn_categories[w["category"]] = warn_categories.get(w["category"], 0) + w["count"]

    undefined_refs = sorted({w["key"] for w in warnings
                             if w["category"] == "undefined_reference" and w.get("key")})
    undefined_cites = sorted({w["key"] for w in warnings
                              if w["category"] == "undefined_citation" and w.get("key")})
    rerun_needed = any(w["category"] in ("rerun", "biber_needed") for w in warnings)
    root_errors = [e for e in errors if not e["is_cascade"]]
    # 复现信息：引擎版本 + 宏包版本（从真实日志提取）
    tex_version = None
    for line in lines[:20]:
        m = re.match(r"This is ([^,]+),\s*Version\s+(\S+)", line)
        if m:
            tex_version = "%s %s" % (m.group(1).strip(), m.group(2))
            break
    package_versions = {}
    doc_class = None
    for line in lines:
        m = re.match(r"Package:\s+(\S+)\s+(\S+)\s+(.*)", line)
        if m:
            package_versions[m.group(1)] = {"date": m.group(2),
                                            "version": m.group(3).strip()[:120]}
        m = re.match(r"Document Class:\s+(\S+)\s+(\S+)\s+(.*)", line)
        if m and doc_class is None:
            doc_class = {"name": m.group(1), "date": m.group(2),
                         "version": m.group(3).strip()[:120]}
    return {
        "log_lines": len(lines),
        "tex_version": tex_version,
        "document_class_log": doc_class,
        "package_versions": dict(sorted(package_versions.items())[:80]),
        "log_path": source_path,
        "errors": errors,
        "error_count": len(errors),
        "root_error_count": len(root_errors),
        "cascade_count": len(errors) - len(root_errors),
        "warnings": warnings[:80],
        "warning_categories": warn_categories,
        "undefined_references": undefined_refs,
        "undefined_citations": undefined_cites,
        "rerun_needed": rerun_needed,
        "fatal": any(e.get("terminal") for e in errors) or
                 bool(re.search(r"no pages of output|fatal error occurred|job aborted",
                                log_text, re.I)),
        "categories": _count_by(errors, "category"),
        "first_root_error": next((e for e in root_errors), None),
    }


def _count_by(items, key):
    out = {}
    for it in items:
        v = it.get(key)
        if v:
            out[v] = out.get(v, 0) + 1
    return out


def _package_of(msg):
    m = re.search(r"(?:Package|Class)\s+(\w+)\s+(?:Error|Warning)", msg)
    return m.group(1) if m else None


def _find_package_file(lines, error_index, pkg, lookback=300):
    """在错误发生前的日志中找 (<pkg>.sty / <pkg>.cls；宏包错误应指向宏包文件。"""
    if not pkg:
        return None
    rx = re.compile(r"\((?:\./)?([^\s()]*" + re.escape(pkg) + r"\.(?:sty|cls))", re.I)
    for j in range(error_index - 1, max(-1, error_index - lookback), -1):
        m = rx.search(lines[j])
        if m:
            return m.group(1)
    return None


def _category_of(msg):
    """按日志消息归类；顺序敏感：先具体文件/宏包，再通用语法。"""
    low = msg.lower()
    if re.search(r"file\s+[`'][^`']+\.(?:sty|def)[`']\s+not\s+found", msg, re.I):
        return "missing_package"
    if re.search(r"file\s+[`'][^`']+\.cls[`']\s+not\s+found", msg, re.I):
        return "missing_class"
    if "undefined control sequence" in low:
        return "undefined_control_sequence"
    if any(k in low for k in ("missing $ inserted", "bad math environment",
                              "display math should end", "double superscript",
                              "double subscript", "forgotten $",
                              "allowed only in math mode", "invalid in math mode")):
        return "math_mode"
    if any(k in low for k in ("extra }", "missing }", "missing { inserted",
                              "runaway argument", "paragraph ended before",
                              "argument of", "doesn't match its definition",
                              "use of \\")):
        return "brace_mismatch"
    if any(k in low for k in ("ended by", "environment", "begin{document}",
                              "begin{", "end{")):
        return "environment_mismatch"
    if "alignment tab" in low:
        return "table_alignment"
    if "missing \\item" in low:
        return "list_structure"
    if "no line here to end" in low:
        return "line_break"
    if "already defined" in low:
        return "macro_conflict"
    if any(k in low for k in ("option clash", "unknown option", "keyval error",
                              "unknown key")):
        return "package_option"
    if any(k in low for k in ("unicode character", "inputenc error")):
        return "encoding"
    if "pdftex error" in low:
        return "pdf_output"
    if any(k in low for k in ("font", "mktexpk")):
        return "font"
    if "capacity exceeded" in low:
        return "capacity"
    if any(k in low for k in ("i can't find file", "file not found")):
        if re.search(r"\.(?:png|jpe?g|pdf|eps|ps|svg)[`']", low):
            return "graphics"
        return "missing_file"
    if "citation" in low and "undefined" in low:
        return "citation"
    if "reference" in low and "undefined" in low:
        return "reference"
    if "hyperref" in low and ("driver" in low or "wrong" in low):
        return "hyperref_driver"
    if any(k in low for k in ("biblatex", "biber", "bibtex", "natbib",
                              "bibliography")):
        return "bibliography"
    if any(k in low for k in ("float", "outer par mode", "caption outside")):
        return "float"
    if any(k in low for k in ("graphics", "image", "includegraphics", "epstopdf")):
        return "graphics"
    if any(k in low for k in ("preamble", "documentclass", "documentstyle")):
        return "preamble"
    if any(k in low for k in ("emergency stop", "fatal error", "job aborted",
                              "no pages of output")):
        return "terminal"
    if "include cannot be nested" in low:
        return "include"
    if "multiple \\label" in low:
        return "label"
    if "file" in low and "not found" in low:
        return "missing_file"
    return "other"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_analyze(args):
    project = discover_project(Path(args.project), {})
    analysis = analyze_project(project)
    analysis["counts"]["static_issues"] = len(analysis["issues"])
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(analysis, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(json.dumps({"ok": True, "out": args.out,
                      "main_file": analysis["main_file"],
                      "counts": analysis["counts"]}, ensure_ascii=False, indent=1))
    return 0


def _cmd_compile(args):
    info = compile_project(Path(args.project), args.main, timeout=args.timeout,
                           prefer=args.engine)
    log_text = ""
    if info.get("log_path") and Path(info["log_path"]).exists():
        log_text = read_text(info["log_path"], limit=4_000_000)
    report = parse_compile_log(log_text, info.get("log_path")) if log_text else None
    preview = None
    if info.get("pdf_path"):
        preview = render_preview(info["pdf_path"], args.preview_dir)
    out = {"compile": info, "diagnosis": report, "preview_png": preview}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(json.dumps({"ok": info.get("success", False), "engine": info.get("engine"),
                      "executed": info.get("executed"), "pdf": info.get("pdf_path"),
                      "errors": (report or {}).get("root_error_count"),
                      "out": args.out}, ensure_ascii=False, indent=1))
    return 0


def _cmd_logs(args):
    text = args.log
    path = None
    if Path(text).exists():
        path = text
        text = read_text(text, limit=4_000_000)
    report = parse_compile_log(text, path)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(json.dumps({"ok": True, "out": args.out,
                      "root_errors": report["root_error_count"],
                      "warnings": len(report["warnings"]),
                      "categories": report["categories"]}, ensure_ascii=False, indent=1))
    return 0


def _cmd_check(args):
    """一键检查：静态分析 + 可选编译，输出 JSON 摘要。"""
    project = discover_project(Path(args.project), {})
    analysis = analyze_project(project)
    result = {"analysis": analysis}
    if args.compile:
        build = Path(args.build)
        dest, main_rel, _ = materialize_project(project, build)
        info = compile_project(dest, main_rel, timeout=args.timeout)
        log_text = read_text(info["log_path"]) if info.get("log_path") else ""
        result["compile"] = info
        result["diagnosis"] = parse_compile_log(log_text, info.get("log_path")) if log_text else None
    print(json.dumps({"ok": True, "main_file": analysis["main_file"],
                      "counts": analysis["counts"],
                      "compile": {k: (result.get("compile") or {}).get(k)
                                  for k in ("available", "engine", "executed",
                                            "success", "pdf_path")}},
                     ensure_ascii=False, indent=1))
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                  encoding="utf-8")
    return 0


def main():
    ap = argparse.ArgumentParser(description="LaTeX 工程分析 / 编译 / 日志诊断")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("analyze", help="静态分析工程")
    p.add_argument("--project", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=_cmd_analyze)

    p = sub.add_parser("compile", help="编译工程并诊断日志")
    p.add_argument("--project", required=True)
    p.add_argument("--main", default="main.tex")
    p.add_argument("--out", required=True)
    p.add_argument("--preview-dir", default=None)
    p.add_argument("--engine", default=None,
                   choices=["latexmk", "pdflatex", "xelatex", "lualatex", "tectonic"])
    p.add_argument("--timeout", type=int, default=180)
    p.set_defaults(func=_cmd_compile)

    p = sub.add_parser("logs", help="只解析已有编译日志")
    p.add_argument("--log", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=_cmd_logs)

    p = sub.add_parser("check", help="静态分析 + 可选编译")
    p.add_argument("--project", required=True)
    p.add_argument("--build", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--compile", action="store_true")
    p.add_argument("--timeout", type=int, default=180)
    p.set_defaults(func=_cmd_check)

    args = ap.parse_args()
    if args.cmd == "check" and args.build is None:
        args.build = str(Path(args.project) / ".skill-build")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
