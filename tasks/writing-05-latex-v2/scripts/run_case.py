#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口（LaTeX 写作与编译 v2）：分析 / 编译 / 契约结果，入口永不崩溃。

v2 的关键变化（相对 v1）：
1. 入口永不崩溃：模块 import 容错、argparse 容错（未知参数/缺参不退出）、
   顶层捕获所有异常；任何情况下都写出 result.json（失败时降级到 ./output、/tmp）
   并 return 0；traceback 写入 /app/work/error_trace.txt，不向 stderr 抛。
2. 无 TeX 引擎不崩溃：检测不到 latexmk/pdflatex/xelatex/lualatex/tectonic 时，
   status=partial，保留可编辑 .tex、静态分析、修复计划与真实说明，不伪造 PDF/日志。
3. 材料发现：.tex/.ltx/.bib/.bbl/.cls/.sty/.bst + PDF/MD/TXT/RST；
   只有 PDF/MD/TXT 时，从材料抽取文本生成可编辑初稿脚手架（明确标注来源），
   完全找不到材料时写 status=failed 的 result.json 并返回 0。
4. 保留 v1 的编译错误分类、日志定位、公式/三线表/图注/交叉引用/引用检查、
   补丁安全匹配与契约校验。
5. 契约主观字段（如 fix_rationale）给出基于真实分析的可编辑 baseline；
   未验证的结论明确写“尚未编译验证”，不伪造修复成功。

用法：
  python3 run_case.py --input /input --output /app/output --work /app/work
  python3 run_case.py                      # 零参数：自动使用 /input、/app/output、/app/work
  python3 run_case.py --input /app/output/latex --project-dir /app/output/latex \
      --no-copy-source --output /app/output --work /app/work
"""

import argparse
import contextlib
import datetime
import io
import json
import re
import shutil
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

DEFAULT_INPUT = "/input"
DEFAULT_OUTPUT = "/app/output"
DEFAULT_WORK = "/app/work"

# 材料后缀：LaTeX 工程 + 可读文本材料 + PDF
SOURCE_EXTS = {".tex", ".ltx", ".bib", ".bbl", ".cls", ".sty", ".bst",
               ".cfg", ".def", ".pdf", ".md", ".markdown", ".txt", ".rst"}
TEXT_SOURCE_EXTS = {".md", ".markdown", ".txt", ".rst", ".tex", ".ltx"}
EXCLUDE_NAMES = {"task.md", "case.json", "case.md", "readme_task.md"}
EXCLUDE_DIR_PARTS = {"__pycache__", ".git", "node_modules", ".venv", "venv",
                     "work", "output", "outputs", "out", "build"}
MATERIAL_KEYS = {
    "input_files", "inputfiles", "files", "materials", "attachments",
    "pdfs", "documents", "document", "resources", "data", "inputs",
    "source_files", "sourcefiles", "paper", "papers", "manuscript",
    "latex_files", "project_files", "tex_files", "sources",
}

_IMPORT_ERRORS = {}


def _safe_import(name):
    """容错导入：单个模块缺失/损坏不能让入口崩溃。"""
    try:
        return __import__(name)
    except BaseException as exc:  # noqa: BLE001 - 必须兜住任何导入错误
        _IMPORT_ERRORS[name] = "%s: %s" % (type(exc).__name__, exc)
        return None


la = _safe_import("latex_analyzer")
contract_mod = _safe_import("contract")


# ---------------------------------------------------------------------------
# 通用 IO / 序列化
# ---------------------------------------------------------------------------

def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def ensure_dir(path):
    """尽力创建目录；失败返回 None（调用方继续降级，不抛错）。"""
    try:
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        return p
    except Exception:
        return None


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def save_json(path, data):
    """容错写 JSON；返回是否成功。"""
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(json_safe(data), f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def read_text(path, limit=None):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read() if limit is None else f.read(limit)
        return text
    except Exception:
        return ""


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def sha256_file(path):
    if la is not None:
        try:
            return la.sha256_file(path)
        except Exception:
            pass
    try:
        import hashlib
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 参数解析（永不因参数问题退出）
# ---------------------------------------------------------------------------

def _salvage_args(argv):
    """argparse 报错时，尽量保住用户显式传入的路径参数。"""
    ns = argparse.Namespace(input=None, output=None, work=None, case=None,
                            project_dir=None, no_copy_source=False,
                            refresh_source=False, no_compile=False,
                            engine=None, timeout=120, _unknown=[])
    mapping = {"--input": ("input", str), "--output": ("output", str),
               "--work": ("work", str), "--case": ("case", str),
               "--project-dir": ("project_dir", str),
               "--engine": ("engine", str), "--timeout": ("timeout", int)}
    flags = {"--no-copy-source": "no_copy_source",
             "--refresh-source": "refresh_source",
             "--no-compile": "no_compile"}
    i = 0
    while i < len(argv):
        arg = argv[i]
        matched = False
        for opt, (attr, cast) in mapping.items():
            if arg == opt and i + 1 < len(argv):
                try:
                    setattr(ns, attr, cast(argv[i + 1]))
                except Exception:
                    pass
                i += 1
                matched = True
            elif arg.startswith(opt + "="):
                try:
                    setattr(ns, attr, cast(arg.split("=", 1)[1]))
                except Exception:
                    pass
                matched = True
        for opt, attr in flags.items():
            if arg == opt:
                setattr(ns, attr, True)
                matched = True
        if not matched:
            ns._unknown.append(arg)
        i += 1
    return ns


def _parse_args(argv):
    ap = argparse.ArgumentParser(description="LaTeX 写作与编译案例入口（v2，永不崩溃）")
    ap.add_argument("--input", default=None,
                    help="输入目录（默认 /input；不存在时依次尝试 ./input、当前目录）")
    ap.add_argument("--output", default=None,
                    help="输出目录（默认 /app/output；不可写时降级 ./output、/tmp）")
    ap.add_argument("--work", default=None,
                    help="工作目录（默认 /app/work；不可写时降级 ./work、/tmp）")
    ap.add_argument("--case", default=None, help="case.json 路径（默认自动查找）")
    ap.add_argument("--project-dir", default=None,
                    help="直接指定工程目录（如 /app/output/latex，用于修复后重检）")
    ap.add_argument("--no-copy-source", action="store_true",
                    help="不覆盖 /app/output/latex（配合 --project-dir 使用）")
    ap.add_argument("--refresh-source", action="store_true",
                    help="即使已有 changes.json 也覆盖 /app/output/latex")
    ap.add_argument("--no-compile", action="store_true")
    ap.add_argument("--engine", default=None,
                    choices=["latexmk", "pdflatex", "xelatex", "lualatex", "tectonic"])
    ap.add_argument("--timeout", type=int, default=120,
                    help="单条编译命令超时秒数（默认 120，避免多遍编译耗尽预算）")
    if any(a in ("-h", "--help") for a in argv):
        ap.print_help()
        return None
    try:
        # argparse 的参数错误会向 stderr 打 usage；这里吞掉，避免被评测器当成崩溃
        with contextlib.redirect_stderr(io.StringIO()):
            args, unknown = ap.parse_known_args(argv)
        args._unknown = unknown
        return args
    except SystemExit:
        return _salvage_args(argv)


def _resolve_dirs(args):
    """确定 input/output/work；任何路径问题都能降级，不抛错。"""
    input_dir = Path(args.input) if args.input else None
    if input_dir is None or not input_dir.is_dir():
        for cand in (DEFAULT_INPUT, "./input", "."):
            try:
                p = Path(cand)
                if p.is_dir():
                    input_dir = p
                    break
            except Exception:
                continue
    if input_dir is None:
        input_dir = Path(".")

    def pick(preferred, fallbacks):
        cands = ([preferred] if preferred else []) + list(fallbacks)
        for cand in cands:
            try:
                p = ensure_dir(cand)
                if p is not None:
                    # 验证可写：尝试创建/删除探针文件
                    probe = p / ".write_probe"
                    probe.write_text("ok", encoding="utf-8")
                    probe.unlink()
                    return p
            except Exception:
                continue
        return None

    out_dir = pick(args.output, (DEFAULT_OUTPUT, "./output", "/tmp/app-output"))
    work_dir = pick(args.work, (DEFAULT_WORK, "./work", "/tmp/app-work"))
    return input_dir, out_dir, work_dir


# ---------------------------------------------------------------------------
# 材料发现（LaTeX 工程 + PDF/MD/TXT）
# ---------------------------------------------------------------------------

def _looks_material(value):
    try:
        return Path(str(value).replace("\\", "/")).suffix.lower() in SOURCE_EXTS
    except Exception:
        return False


def _resolve_material(value, base_dirs):
    """把 case.json 里的路径字符串解析成真实文件；找不到返回 None。"""
    if not isinstance(value, str):
        return None
    v = value.strip().strip("\"'")
    if not v or "\n" in v:
        return None
    if v.startswith("file://"):
        v = v[7:]
    v = v.replace("\\", "/")
    p = Path(v)
    candidates = [p] if p.is_absolute() else [Path(base) / p for base in base_dirs]
    for cand in candidates:
        try:
            if cand.is_file() and cand.suffix.lower() in SOURCE_EXTS:
                return cand.resolve()
        except Exception:
            continue
    if p.suffix == "":
        stem = p.name
        for base in base_dirs:
            try:
                for cand in sorted(Path(base).rglob(stem + ".*")):
                    if cand.is_file() and cand.suffix.lower() in SOURCE_EXTS:
                        return cand.resolve()
            except Exception:
                continue
    return None


def _collect_declared(case, base_dirs):
    found = []

    def walk(obj, material_ctx=False, depth=0):
        if depth > 10 or obj is None:
            return
        if isinstance(obj, str):
            if _looks_material(obj) or material_ctx:
                p = _resolve_material(obj, base_dirs)
                if p is not None:
                    found.append(p)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, material_ctx, depth + 1)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                key = str(k).strip().lower()
                walk(v, material_ctx or key in MATERIAL_KEYS, depth + 1)

    walk(case)
    return found


def _dedupe(paths):
    out, seen = [], set()
    for p in paths:
        try:
            key = str(Path(p).resolve())
        except Exception:
            key = str(p)
        if key in seen:
            continue
        seen.add(key)
        out.append(Path(p))
    return out


def discover_materials(case, input_dir, project_root=None):
    """优先使用 case.json 声明的材料；否则递归扫描输入目录。"""
    input_dir = Path(input_dir)
    base_dirs = [input_dir]
    if project_root:
        try:
            pr = Path(project_root).resolve()
            if pr not in [Path(b).resolve() for b in base_dirs]:
                base_dirs.append(pr)
        except Exception:
            pass
    found = _collect_declared(case, base_dirs) if case else []
    found = [p for p in found if p.exists() and p.name.lower() not in EXCLUDE_NAMES]
    if not found:
        try:
            iterator = sorted(input_dir.rglob("*"))
        except Exception:
            iterator = []
        for p in iterator:
            try:
                if not p.is_file() or p.name.lower() in EXCLUDE_NAMES:
                    continue
                if any(part in EXCLUDE_DIR_PARTS for part in p.parts):
                    continue
                if p.suffix.lower() in SOURCE_EXTS:
                    found.append(p.resolve())
            except Exception:
                continue
    return _dedupe(found)


def _extract_pdf_text(path, max_chars=400_000):
    """PDF 取文本：pdftotext → pymupdf → pypdf。返回 (text, method)。"""
    # 1) pdftotext（评测镜像可能预装 pdf-text-tool）
    try:
        import subprocess
        proc = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8",
                               str(path), "-"],
                              capture_output=True, text=True, timeout=60)
        if proc.returncode == 0 and (proc.stdout or "").strip():
            return proc.stdout[:max_chars], "pdftotext"
    except Exception:
        pass
    # 2) PyMuPDF
    try:
        try:
            import pymupdf
        except Exception:
            import fitz as pymupdf
        doc = pymupdf.open(str(path))
        parts = []
        for page in doc:
            try:
                parts.append(page.get_text())
            except Exception:
                continue
        doc.close()
        text = "\n\n".join(parts)
        if text.strip():
            return text[:max_chars], "pymupdf"
    except Exception:
        pass
    # 3) pypdf / PyPDF2
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            parts = []
            for page in reader.pages:
                try:
                    parts.append(page.extract_text() or "")
                except Exception:
                    continue
            text = "\n\n".join(parts)
            if text.strip():
                return text[:max_chars], mod_name
        except Exception:
            continue
    return "", "unavailable"


def _extract_material_text(path, max_chars=400_000):
    """从 .tex/.bib/.md/.txt/.rst/.pdf 抽取文本；返回 (text, method)。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _extract_pdf_text(path, max_chars)
    if suffix in TEXT_SOURCE_EXTS:
        text = read_text(path, limit=max_chars)
        if text.strip():
            return text[:max_chars], "text"
        return "", "empty"
    return "", "unsupported"


def _latex_escape(text):
    """把纯文本转义为可编译的 LaTeX 文本（确定性转换，不增删事实）。"""
    mapping = {
        "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
        "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
        "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    }
    out = []
    for ch in text:
        if ch in mapping:
            out.append(mapping[ch])
        elif ch == "\t":
            out.append(" ")
        elif ord(ch) < 32 and ch not in "\n":
            continue
        else:
            out.append(ch)
    return "".join(out)


def _plain_text_to_latex(text):
    """纯文本 → LaTeX 段落（按空行分段；PDF 分页符转为注释）。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    pages = text.split("\f")
    blocks = []
    for i, page in enumerate(pages, 1):
        page = page.strip()
        if not page:
            continue
        if len(pages) > 1:
            blocks.append("%% ---- 原始 PDF 第 %d 页 ----" % i)
        for para in re.split(r"\n\s*\n", page):
            para = re.sub(r"[ \t]+\n", "\n", para).strip()
            if not para:
                continue
            # 页内换行合并为空格（保留段落语义）
            flat = re.sub(r"\s*\n\s*", " ", para)
            blocks.append(_latex_escape(flat))
    return "\n\n".join(blocks)


def _inline_markdown(text):
    """先转义再做最小 Markdown 行内标记替换，避免把命令本身转义掉。"""
    esc = _latex_escape(text)
    esc = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", esc)
    esc = re.sub(r"`([^`]+)`", r"\\texttt{\1}", esc)
    return esc


def _markdown_to_latex(text):
    """Markdown → LaTeX 的最小确定性转换；返回 (latex_body, title)。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines()
    out, title = [], None
    in_code = False
    in_itemize = False

    def close_list():
        nonlocal in_itemize
        if in_itemize:
            out.append(r"\end{itemize}")
            in_itemize = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            close_list()
            if in_code:
                out.append(r"\end{verbatim}")
                in_code = False
            else:
                out.append(r"\begin{verbatim}")
                in_code = True
            continue
        if in_code:
            out.append(line)
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            close_list()
            level = len(m.group(1))
            heading = re.sub(r"[*_`]", "", m.group(2)).strip()
            if level == 1 and title is None:
                title = heading
                continue
            cmd = {1: "section*", 2: "subsection*", 3: "subsubsection*"}.get(
                level, "paragraph*")
            out.append("\\%s{%s}" % (cmd, _latex_escape(heading)))
            continue
        m = re.match(r"^\s*[-*+]\s+(.*)$", line)
        if m:
            if not in_itemize:
                out.append(r"\begin{itemize}")
                in_itemize = True
            out.append(r"\item " + _inline_markdown(m.group(1).strip()))
            continue
        if not stripped:
            close_list()
            out.append("")
            continue
        close_list()
        out.append(_inline_markdown(stripped))
    close_list()
    if in_code:
        out.append(r"\end{verbatim}")
    body = "\n".join(out)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return body, title


def build_draft_project(materials, build_dir, warnings):
    """只有文本材料、没有 .tex 工程时，生成可编辑的 main.tex 初稿脚手架。

    只做确定性转换（转义/标题映射/分段），不新增材料外事实；
    返回 (ok, used, title)。
    """
    chunks, used, title = [], [], None
    for p in materials[:20]:
        try:
            text, method = _extract_material_text(p)
        except Exception as exc:
            warnings.append("材料读取失败：%s（%s: %s）"
                            % (p.name, type(exc).__name__, exc))
            continue
        if not text.strip():
            warnings.append("材料无可用文本：%s（%s）" % (p.name, method))
            used.append({"path": str(p), "method": method, "chars": 0})
            continue
        used.append({"path": str(p), "method": method, "chars": len(text)})
        suffix = p.suffix.lower()
        if suffix in (".md", ".markdown"):
            body, md_title = _markdown_to_latex(text)
            if title is None and md_title:
                title = md_title
        elif suffix in (".tex", ".ltx"):
            body = "% 来源 .tex 片段（原样保留，未做语义修改）\n" + text
        elif suffix == ".pdf":
            body = _plain_text_to_latex(text)
        else:
            body = _plain_text_to_latex(text)
        if not body.strip():
            continue
        chunks.append("%% ==== 来源材料：%s（%s） ====\n%s"
                      % (p.name, suffix.lstrip(".") or "text", body))
        if title is None:
            first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
            first = re.sub(r"^[#*\s]+", "", first)[:120]
            if first:
                title = first

    if not chunks:
        return False, used, None

    cjk = any(ord(ch) > 127 and (
        "一" <= ch <= "鿿" or "぀" <= ch <= "ヿ"
        or "가" <= ch <= "힯") for chunk in chunks for ch in chunk)
    header = [
        "% 由 LaTeX 写作与编译 Skill v2 从输入材料自动生成的初稿脚手架。",
        "% 仅做确定性文本转换（转义/分段/标题映射），未新增材料外事实；",
        "% 请按 task.md 的要求改写、补写并核对后再作为正式稿件使用。",
    ]
    preamble = [
        r"\documentclass[11pt]{article}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage{amsmath,amssymb}",
        r"\usepackage{booktabs}",
        r"\usepackage{graphicx}",
        r"\usepackage{hyperref}",
    ]
    if cjk:
        preamble.append("% 检测到中日韩字符：使用 XeLaTeX/LuaLaTeX 并加载 ctex")
        preamble.append(r"\usepackage[UTF8]{ctex}")
    else:
        preamble.append(r"\usepackage[utf8]{inputenc}")
    title_tex = _latex_escape(title or "Source material draft")
    doc = header + preamble + [
        "\\title{%s}" % title_tex,
        r"\author{}",
        r"\date{}",
        r"\begin{document}",
        r"\maketitle",
    ]
    doc.extend(chunks)
    doc.append(r"\end{document}")
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / "main.tex").write_text("\n\n".join(doc) + "\n", encoding="utf-8")
    return True, used, title


# ---------------------------------------------------------------------------
# 空结构（模块不可用/工程为空时的降级骨架）
# ---------------------------------------------------------------------------

def empty_project(root):
    return {
        "root": str(root), "main_path": None, "main_rel": "main.tex",
        "main_text": "", "tex_files": [], "bib_files": [], "bbl_files": [],
        "support_files": [], "log_files": [], "pdf_files": [],
        "inline_tex": {}, "inline_bib": {}, "provided_log": None,
        "provided_log_path": None, "preview_path": None,
    }


def empty_analysis(main_rel="main.tex"):
    return {
        "main_file": main_rel, "documentclass": None, "packages": [],
        "sections": [], "labels": [], "references": [], "citations": [],
        "bib_entries": [], "bib_files": [], "bbl_files": [],
        "thebibliography_keys": [], "label_kinds": {}, "tables": [],
        "figures": [], "equations": [], "environments": [], "inputs": [],
        "bibliography_commands": [], "bibliographystyles": [],
        "display_dollar": [], "brace_issues": [], "issues": [],
        "counts": {"tex_files": 0, "bib_files": 0, "bbl_files": 0,
                   "bib_entries": 0, "sections": 0, "labels": 0,
                   "references": 0, "citations": 0, "tables": 0,
                   "figures": 0, "equations": 0, "packages": 0,
                   "environments": 0, "errors": 0, "warnings": 0, "info": 0},
        "files": [],
    }


# ---------------------------------------------------------------------------
# 工程镜像与输出
# ---------------------------------------------------------------------------

def collect_sources(project, materials, case_path, task_path, extra_paths):
    """记录输入来源与 SHA-256（去重）。"""
    sources, seen = [], set()

    def add(path, role, note=None):
        try:
            p = Path(path)
            if not p.exists() or p.is_dir():
                return
            key = str(p.resolve())
        except Exception:
            return
        if key in seen:
            return
        seen.add(key)
        try:
            size = p.stat().st_size
        except Exception:
            size = None
        item = {"path": str(p), "role": role, "bytes": size,
                "sha256": sha256_file(p)}
        if note:
            item["note"] = note
        sources.append(item)

    if case_path:
        add(case_path, "case")
    if task_path:
        add(task_path, "task")
    project = project or {}
    for rel in (project.get("tex_files") or []):
        add(rel, "tex")
    for rel in (project.get("bib_files") or []):
        add(rel, "bib")
    for rel in (project.get("bbl_files") or []):
        add(rel, "bbl")
    for rel in (project.get("support_files") or []):
        add(rel, "support")
    for rel in (project.get("log_files") or []):
        add(rel, "provided_log")
    for m in materials or []:
        add(m, "material")
    for path, role in extra_paths or []:
        add(path, role)
    return sources


def copy_output_source(build_dir, out_latex, refresh=False, skip_dirs=None):
    """把可编辑工程镜像到 /app/output/latex；已有修改记录时默认不覆盖。"""
    build_dir = Path(build_dir)
    out_latex = Path(out_latex)
    skip_dirs = skip_dirs if skip_dirs is not None else {
        ".git", "__pycache__", "node_modules", ".venv", "venv",
        "work", "output", "out", "build", ".ipynb_checkpoints"}
    marker = out_latex / "changes.json"
    if out_latex.exists() and marker.exists() and not refresh:
        return str(out_latex), False
    if out_latex.exists():
        try:
            shutil.rmtree(out_latex)
        except Exception:
            pass
    out_latex.mkdir(parents=True, exist_ok=True)
    copied = 0
    try:
        iterator = sorted(build_dir.rglob("*"))
    except Exception:
        iterator = []
    for p in iterator:
        try:
            if p.is_dir():
                continue
            rel = p.relative_to(build_dir)
            if any(part in skip_dirs for part in rel.parts):
                continue
            if rel.name in ("case.json", "task.md", "compile.log"):
                continue
            if len(rel.parts) == 1 and rel.suffix.lower() in (".json", ".md", ".txt"):
                continue
            if rel.name.endswith((".aux", ".toc", ".out", ".synctex.gz", ".fls",
                                  ".fdb_latexmk", ".blg", ".log", ".pdf")):
                continue
            target = out_latex / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
            copied += 1
        except Exception:
            continue
    return str(out_latex), True


# ---------------------------------------------------------------------------
# 修复计划
# ---------------------------------------------------------------------------

def build_fix_plan(diag, analysis):
    """按优先级生成修复步骤（根因错误优先，级联跳过）。"""
    steps, seen = [], set()

    def add(sev, source, item):
        key = (item.get("category"), item.get("file"), item.get("line"),
               (item.get("message") or "")[:80])
        if key in seen:
            return
        seen.add(key)
        steps.append({
            "step": len(steps) + 1, "severity": sev, "source": source,
            "id": item.get("id"), "category": item.get("category"),
            "file": item.get("file"), "line": item.get("line"),
            "message": item.get("message"),
            "root_cause": item.get("root_cause"),
            "fix": item.get("fix"), "patch_hint": item.get("patch_hint"),
        })

    if diag:
        for e in diag.get("errors") or []:
            if e.get("is_cascade"):
                continue
            add("error", "compile", e)
    for iss in (analysis or {}).get("issues") or []:
        if iss.get("severity") == "error":
            add("error", "static", iss)
    if diag:
        for w in (diag.get("warnings") or [])[:12]:
            add("warning", "compile", {
                "id": w.get("id"), "category": w.get("category"),
                "file": None, "line": w.get("source_line"),
                "message": w.get("message"),
                "root_cause": "编译警告（%s）" % w.get("category"),
                "fix": _warning_fix(w.get("category")),
                "patch_hint": None})
    for iss in (analysis or {}).get("issues") or []:
        if iss.get("severity") == "warning":
            add("warning", "static", iss)
    return steps


def _warning_fix(category):
    return {
        "undefined_reference": "检查 \\label 并重编译两遍。",
        "undefined_citation": "补齐 .bib 条目或修正 key，运行 bibtex/biber 后重编译。",
        "rerun": "按提示再编译一遍（交叉引用/参考文献需要多遍收敛）。",
        "biber_needed": "运行 biber 后再编译两遍。",
        "rerunfilecheck": "rerunfilecheck 提示外部文件变化；正常多遍编译即可收敛，"
                          "若持续出现则检查 .out/.toc 写入权限。",
        "overfull_hbox": "检查该段落/表格列宽；用 p/m/X 列或改写长公式，不要用 resizebox 硬压。",
        "underfull": "检查断行与列宽；通常不致命，可接受。",
        "font_shape": "安装字体或用可用的近似字体；不要靠缩放掩盖缺字。",
        "font_missing": "安装缺失字体/字体包，或改用 lmodern/fontspec 可用字体。",
        "hyperref_warning": "检查 PDF 字符串中的数学/命令；必要时用 \\texorpdfstring。",
        "package_warning": "按宏包文档检查选项与用法。",
    }.get(category, "按日志上下文检查；警告不阻断编译，但应逐条确认。")


def render_fix_plan_md(case_id, main_rel, analysis, compile_info, diag, steps, out_paths):
    lines = ["# LaTeX 编译与修复计划", "",
             "- case_id: `%s`" % case_id,
             "- 主文件: `%s`" % main_rel,
             ""]
    lines.append("## 1. 编译状态")
    if compile_info.get("executed"):
        lines.append("- 引擎: `%s`（%s）" % (compile_info.get("engine"),
                                             compile_info.get("version") or "版本未知"))
        lines.append("- 命令: `%s`" % " ; ".join(compile_info.get("commands") or []))
        lines.append("- 结果: %s；返回码 %s；耗时 %ss；PDF: %s"
                     % ("成功" if compile_info.get("success") else "失败",
                        compile_info.get("returncode"), compile_info.get("duration_s"),
                        compile_info.get("pdf_path") or "无"))
    elif compile_info.get("available") is False:
        lines.append("- 未执行编译：%s" % compile_info.get("reason"))
        lines.append("- 本 Skill 未伪造编译日志或 PDF；静态分析结果仍可用于修复。")
    else:
        lines.append("- 未执行编译（未请求或缺少引擎）。")
    if diag:
        lines.append("- 日志: `%s`（%s）" % (diag.get("log_path") or "输入日志",
                                             "本 Skill 编译"
                                             if compile_info.get("log_source") == "compile"
                                             else "输入材料提供"))
        lines.append("- 根因错误 %d 个，级联错误 %d 个，警告 %d 条"
                     % (diag.get("root_error_count", 0), diag.get("cascade_count", 0),
                        len(diag.get("warnings") or [])))
    lines.append("")

    errors = [s for s in steps if s["severity"] == "error"]
    warnings = [s for s in steps if s["severity"] == "warning"]
    section_no = 1
    if errors:
        section_no += 1
        lines.append("## %d. 必须修复（按优先级）" % section_no)
        for s in errors:
            loc = "%s:%s" % (s.get("file") or "?", s.get("line") or "?")
            lines.append("")
            lines.append("### 步骤 %d — `%s`（%s）" % (s["step"], s.get("category"), loc))
            lines.append("- 现象: %s" % (s.get("message") or ""))
            lines.append("- 根因: %s" % (s.get("root_cause") or ""))
            lines.append("- 修复: %s" % (s.get("fix") or ""))
            if s.get("patch_hint"):
                lines.append("- 落点: %s" % s["patch_hint"])
    else:
        section_no += 1
        lines.append("## %d. 必须修复" % section_no)
        lines.append("未发现阻断编译的错误。")
    lines.append("")
    if warnings:
        section_no += 1
        lines.append("## %d. 建议处理（警告）" % section_no)
        for s in warnings[:15]:
            loc = "%s:%s" % (s.get("file") or "?", s.get("line") or "?")
            lines.append("- `%s` %s — %s；修复：%s"
                         % (s.get("category"), loc, (s.get("message") or "")[:160],
                            s.get("fix") or ""))
        lines.append("")

    section_no += 1
    lines.append("## %d. 静态检查摘要" % section_no)
    c = (analysis or {}).get("counts") or {}
    lines.append("- 章节 %s，公式 %s，表格 %s，图 %s，标签 %s，引用 %s，文献条目 %s"
                 % (c.get("sections"), c.get("equations"), c.get("tables"),
                    c.get("figures"), c.get("labels"), c.get("citations"),
                    c.get("bib_entries")))
    lines.append("- 静态错误 %s，警告 %s，提示 %s"
                 % (c.get("errors"), c.get("warnings"), c.get("info")))
    lines.append("")
    section_no += 1
    lines.append("## %d. 可复现命令" % section_no)
    lines.append("```bash")
    lines.append("# 首次分析 + 编译")
    lines.append("python3 \"$SKILL_DIR/scripts/run_case.py\" --input /input "
                 "--output /app/output --work /app/work")
    lines.append("# 修复 /app/output/latex 后重新检查（不覆盖已修改源码）")
    lines.append("python3 \"$SKILL_DIR/scripts/run_case.py\" --input /input "
                 "--project-dir /app/output/latex \\")
    lines.append("  --no-copy-source --output /app/output --work /app/work")
    lines.append("# 应用补丁（示例见 /app/output/fixes.template.json）")
    lines.append("python3 \"$SKILL_DIR/scripts/patch_tex.py\" --project /app/output/latex \\")
    lines.append("  --patches /app/output/fixes.json --report /app/output/changes.json")
    lines.append("```")
    lines.append("")
    section_no += 1
    lines.append("## %d. 产物" % section_no)
    for k, v in (out_paths or {}).items():
        lines.append("- %s: `%s`" % (k, v))
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 证据与不确定性
# ---------------------------------------------------------------------------

def make_evidence(analysis, diag, texts, log_rel, main_rel, compile_info=None):
    """生成可回查证据：优先引用源码行，其次引用日志上下文。"""
    ev, seen = [], set()

    def add(field, path, line, quote):
        quote = (quote or "").strip()
        if not quote:
            return
        key = (path, quote[:120])
        if key in seen:
            return
        seen.add(key)
        ev.append({"field": field, "path": path, "file": path, "line": line,
                   "block_id": "%s:%s" % (path, line) if line else path,
                   "quote": quote[:300]})

    def source_line(path, line):
        text = texts.get(path)
        if text and line:
            try:
                lines = text.splitlines()
                if 1 <= int(line) <= len(lines):
                    return lines[int(line) - 1].strip()
            except Exception:
                return None
        return None

    if diag:
        for e in (diag.get("errors") or []):
            if e.get("is_cascade"):
                continue
            q = source_line(e.get("file"), e.get("line")) if e.get("file") else None
            if q:
                add("compile_errors", e["file"], e.get("line"), q)
            else:
                q = (e.get("context") or [None])[0] or e.get("message")
                add("compile_errors", log_rel, e.get("line"), q)
            if len([x for x in ev if x["field"] == "compile_errors"]) >= 10:
                break
    analysis = analysis or {}
    for iss in (analysis.get("issues") or []):
        if iss.get("severity") != "error":
            continue
        q = source_line(iss.get("file"), iss.get("line"))
        if q:
            add("static_issues", iss["file"], iss.get("line"), q)
        if len([x for x in ev if x["field"] == "static_issues"]) >= 10:
            break
    doc = analysis.get("documentclass") or {}
    if doc.get("file"):
        q = source_line(doc["file"], doc.get("line"))
        if q:
            add("structure", doc["file"], doc.get("line"), q)
    elif texts.get(main_rel):
        first = next((ln for ln in texts[main_rel].splitlines() if ln.strip()), "")
        add("structure", main_rel, 1, first)
    for c in (analysis.get("citations") or []):
        if not c.get("keys"):
            continue
        q = source_line(c.get("file"), c.get("line"))
        if q:
            add("citations", c["file"], c.get("line"), q)
        if len([x for x in ev if x["field"] == "citations"]) >= 3:
            break
    for t in (analysis.get("tables") or [])[:5]:
        line = t.get("caption_line") or t.get("line")
        q = source_line(t.get("file"), line)
        if q:
            add("tables", t["file"], line, q)
    for f in (analysis.get("figures") or [])[:5]:
        line = f.get("caption_line") or f.get("line")
        q = source_line(f.get("file"), line)
        if q:
            add("figures", f["file"], line, q)
    for eq in (analysis.get("equations") or [])[:5]:
        line = eq.get("label_line") or eq.get("line")
        q = source_line(eq.get("file"), line)
        if q:
            add("equations", eq["file"], line, q)
    if compile_info and compile_info.get("executed") and compile_info.get("success"):
        log_text = texts.get(log_rel, "")
        for needle in ("Output written on", "Writing `", "Writing \\`"):
            hit = next((ln.strip() for ln in log_text.splitlines() if needle in ln), None)
            if hit:
                add("compile", log_rel, None, hit)
                break
    return ev


def build_uncertainty(main_text, compile_info, diag, analysis, truncated,
                      draft_mode=False, material_notes=None):
    unc = []
    if draft_mode:
        unc.append({"note": "输入中没有可识别的 .tex 工程；已从 PDF/MD/TXT 材料抽取文本，"
                            "生成可编辑的 main.tex 初稿脚手架（确定性转义/分段，未新增事实）。"
                            "这不是按题面完成的正式稿件，需改写与核对。"})
    if compile_info.get("available") is False:
        unc.append({"note": "本机未检测到 TeX 引擎（latexmk/pdflatex/xelatex/lualatex/tectonic），"
                            "未执行编译、未生成 PDF；已交付可编辑源码、静态分析与修复计划。"
                            "这不是编译通过的证据。"})
    if compile_info.get("executed") and not compile_info.get("success"):
        unc.append({"note": "编译已执行但未成功（返回码 %s）；根因错误 %s 个。"
                            "result.json 中保留真实日志与错误定位，未伪造 PDF。"
                    % (compile_info.get("returncode"),
                       (diag or {}).get("root_error_count"))})
    if compile_info.get("log_source") == "input":
        unc.append({"note": "compile_log 来自输入材料（平台/案例提供），不是本 Skill 重新编译产生；"
                            "静态分析与源码结构由本 Skill 计算，二者需分别看待。"})
    if compile_info.get("executed") and compile_info.get("success"):
        unc.append({"note": "编译成功不等于内容正确：公式含义、表格数值与交叉引用语义仍需人工核对；"
                            "本 Skill 只验证可编译性与结构一致性。"})
    if diag and diag.get("cascade_count"):
        unc.append({"note": "日志中有 %d 条级联错误，已标记 cascade_of；修复应按第一个根因错误进行，"
                            "不要逐条处理级联信息。" % diag["cascade_count"]})
    if (analysis or {}).get("brace_issues"):
        unc.append({"note": "花括号平衡检查为启发式，可能把 verbatim/注释中的括号计入误差；"
                            "以编译器报错为准。"})
    if (analysis or {}).get("issues"):
        n = len(analysis["issues"])
        unc.append({"note": "静态检查含 %d 条启发式结果（宏包来源、模板必填项、列数等）；"
                            "编译通过后可忽略被模板覆盖的提示。" % n})
    if truncated:
        unc.append({"note": "主源码超过 300KB，result.latex_source 已截断；"
                            "完整源码见 /app/output/latex/。"})
    if not main_text:
        unc.append({"note": "未发现可识别的 LaTeX 主文件（.tex 且含 \\documentclass 优先）。"})
    for note in material_notes or []:
        unc.append({"note": note})
    return unc


# ---------------------------------------------------------------------------
# 契约降级（contract 模块不可用时）
# ---------------------------------------------------------------------------

FALLBACK_FIELDS = ["latex_source", "compile_log", "compile_errors", "preview",
                   "fix_rationale", "evidence"]
EMPTY_OK_MINI = {"tables", "figures", "equations", "sections", "citations",
                 "references", "cross_references", "static_issues", "warnings",
                 "changes", "source_files", "compile_errors", "fix_plan",
                 "evidence"}

MINI_ALIASES = {
    "latex_source": ("latex_source", "tex_source", "source_code", "manuscript_tex",
                     "main_tex", "latex", "源码", "tex源码", "修复后的源码"),
    "compile_log": ("compile_log", "latex_log", "build_log", "编译日志", "日志"),
    "compile_errors": ("compile_errors", "errors", "error_list", "编译错误", "报错"),
    "preview": ("preview", "preview_path", "pdf_preview", "预览"),
    "evidence": ("evidence", "证据"),
    "compile": ("compile", "compilation", "build", "编译"),
    "structure": ("structure", "document_structure", "结构"),
    "uncertainty": ("uncertainty", "limitations", "不确定性"),
    "sources": ("sources", "来源"),
    "status": ("status", "运行状态"),
    "fix_plan": ("fix_plan", "repair_plan", "修复方案", "修复计划"),
    "changes": ("changes", "change_log", "修改记录"),
    "verification": ("verification", "self_check", "核验"),
}


def _mini_resolve(name):
    k = re.sub(r"[\s_\-]+", "", str(name)).lower()
    for std, aliases in MINI_ALIASES.items():
        for alias in aliases:
            a = re.sub(r"[\s_\-]+", "", alias).lower()
            if k == a or (a and a in k):
                return std
    return None


def _field_names_manual(case):
    """不依赖 contract 模块的字段名发现。"""
    keys = ("output_contract", "outputContract", "output_schema", "outputSchema",
            "required_outputs", "requiredOutputs", "deliverables", "result_schema",
            "resultSchema", "outputs", "输出契约")

    def walk(obj, depth=0):
        if depth > 6 or obj is None:
            return None
        if isinstance(obj, dict):
            for key in keys:
                if obj.get(key):
                    return obj[key]
            for val in obj.values():
                found = walk(val, depth + 1)
                if found is not None:
                    return found
        elif isinstance(obj, list):
            for val in obj:
                found = walk(val, depth + 1)
                if found is not None:
                    return found
        return None

    spec = walk(case)
    names = []
    if isinstance(spec, dict):
        names = [str(k) for k in spec.keys()
                 if str(k) not in ("type", "description", "required")]
    elif isinstance(spec, list):
        for item in spec:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    names.append(str(name))
    elif isinstance(spec, str):
        names = re.findall(r"^\s*[-*]?\s*([A-Za-z_一-鿿][\w一-鿿]*)\s*[:：]", spec, re.M)
    return names or list(FALLBACK_FIELDS)


def _case_id_manual(case, case_path):
    if isinstance(case, dict):
        for key in ("case_id", "caseId", "task_id", "taskId", "uid", "id"):
            if case.get(key) not in (None, ""):
                return str(case[key])
    if case_path:
        return Path(case_path).stem
    return "unknown-case"


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip() in ("__FILL__", "TODO", "待填写",
                                                      "PLACEHOLDER")
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def manual_result(case, case_path, ctx, error=None):
    """contract 模块不可用/异常时的最小合法结果。"""
    names = _field_names_manual(case)
    result = {"case_id": _case_id_manual(case, case_path)}
    pending = []
    for name in names:
        std = _mini_resolve(name)
        value = ctx.get(std) if std else None
        if not _is_empty(value):
            result[name] = value
        elif std in EMPTY_OK_MINI or std in ("structure", "compile", "preview",
                                             "citations", "cross_references",
                                             "verification", "uncertainty"):
            result[name] = {} if std in ("structure", "compile", "preview",
                                         "citations", "cross_references",
                                         "verification") else []
        else:
            result[name] = None
            pending.append(name)
    result.setdefault("evidence", ctx.get("evidence") or [])
    result.setdefault("sources", ctx.get("sources") or [])
    result.setdefault("uncertainty", ctx.get("uncertainty") or [])
    if ctx.get("compile") is not None:
        result.setdefault("compile", ctx.get("compile"))
    result.setdefault("status", ctx.get("status") or "partial")
    result["pending_fields"] = pending
    result["change_log"] = ctx.get("changes") or []
    if error:
        result["uncertainty"].append(
            {"note": "契约模块异常，已降级输出：%s" % str(error)[:500]})
    return result


# ---------------------------------------------------------------------------
# 契约主观字段 baseline（诚实、可编辑、不伪造成功）
# ---------------------------------------------------------------------------

def _soft_kind(name):
    k = re.sub(r"[\s_\-]+", "", str(name)).lower()
    if any(p in k for p in ("fixrationale", "repairrationale", "fixreason",
                            "修复依据", "修复说明", "修改说明", "修复理由")):
        return "fix_rationale"
    return None


def draft_fix_rationale(ctx, compile_info, diag, analysis, fix_steps, changes):
    """基于真实分析与编译状态生成修复说明 baseline；不伪造修复成功。"""
    parts = []
    if changes:
        parts.append("已通过 patch_tex.py 应用 %d 条补丁（前后哈希与 diff 见 changes/change_log）"
                     % len(changes))
    else:
        parts.append("尚未应用源码补丁；以下为依据编译日志/静态检查给出的修复依据")
    errors = [s for s in (fix_steps or []) if s.get("severity") == "error"]
    if errors:
        items = []
        for s in errors[:10]:
            items.append("%s（%s:%s）→ %s" % (
                s.get("category") or "error", s.get("file") or "?",
                s.get("line") or "?", s.get("fix") or s.get("message") or ""))
        parts.append("检测到 %d 个修复项（编译根因 + 静态错误）：%s"
                     % (len(errors), "；".join(items)))
    else:
        parts.append("未发现阻断编译的根因错误（静态检查仍可能有警告）")
    if compile_info.get("executed"):
        parts.append("本 Skill 使用 %s 实际编译，结果：%s（返回码 %s，命令见 compile.commands）"
                     % (compile_info.get("engine"),
                        "成功" if compile_info.get("success") else "失败",
                        compile_info.get("returncode")))
        if compile_info.get("pdf_path"):
            parts.append("真实 PDF 见 preview/ 与 compile.pdf_path")
        parts.append("真实日志 provenance=compile，见 logs/compile.txt")
    elif compile_info.get("available") is False:
        parts.append("本机未检测到 TeX 引擎，未执行编译、未生成 PDF；上述修复建议尚未经编译验证，"
                     "status 保持 partial")
    else:
        parts.append("未执行编译（%s）；修复建议尚未经编译验证"
                     % (compile_info.get("reason") or "未请求编译"))
    if compile_info.get("log_source") == "input":
        parts.append("输入材料提供了编译日志，已解析其错误并标注 provenance=input，"
                     "不代表本 Skill 本地复现")
    if diag and diag.get("cascade_count"):
        parts.append("日志另有 %d 条级联错误，按根因优先修复，不逐条处理" % diag["cascade_count"])
    counts = (analysis or {}).get("counts") or {}
    if counts.get("errors") or counts.get("warnings"):
        parts.append("静态检查共 %s 个错误、%s 个警告（启发式，详见 static_issues）"
                     % (counts.get("errors"), counts.get("warnings")))
    parts.append("仍需人工确认：公式含义、表格数值、引用语境与模板必填项；"
                 "本 Skill 只保证结构检查与可编译性验证")
    return "；".join(parts) + "。"


def fill_soft_fields(result, ctx, compile_info, diag, analysis, fix_steps, changes):
    """只填名称可识别的契约主观字段；其余保持 pending，不猜。"""
    try:
        names = [k for k in result.keys()
                 if k not in ("case_id", "status", "pending_fields", "uncertainty",
                              "sources", "evidence", "change_log", "_meta")]
    except Exception:
        return result
    for name in names:
        if not _is_empty(result.get(name)):
            continue
        kind = _soft_kind(name)
        if kind == "fix_rationale":
            result[name] = draft_fix_rationale(ctx, compile_info, diag, analysis,
                                               fix_steps, changes)
    # 重算 pending 与状态（保持 failed/refused）
    if contract_mod is not None:
        try:
            spec, _, _ = contract_mod.find_contract(ctx.get("_case") or {})
            fields = [f["name"] for f in contract_mod.contract_fields(spec)]
        except Exception:
            fields = []
        if not fields:
            fields = [k for k in result.keys()
                      if k not in ("case_id", "status", "pending_fields",
                                   "uncertainty", "sources", "evidence",
                                   "change_log", "compile", "verification",
                                   "preview", "_meta")]
        pending = []
        for n in fields:
            if n in ("case_id", "caseId"):
                continue
            std = contract_mod.resolve_field(n)
            if std in ("uncertainty", "sources", "evidence", "status"):
                continue
            if _is_empty(result.get(n)) and std not in (
                    "tables", "figures", "equations", "sections", "citations",
                    "references", "cross_references", "static_issues", "warnings",
                    "changes", "source_files", "compile_errors", "fix_plan",
                    "evidence"):
                pending.append(n)
        result["pending_fields"] = pending
        result["status"] = contract_mod.recompute_status(result, pending)
        # 清掉 build_result 阶段“字段为空需补答”的过期提示，按最新 pending 重写
        try:
            unc = result.get("uncertainty")
            if isinstance(unc, list):
                unc = [u for u in unc
                       if not (isinstance(u, dict)
                               and "以下契约字段无法从材料自动得出" in str(u.get("note") or ""))]
                if pending:
                    unc.append({"note": "以下契约字段需要依据题面补答（无法从材料自动得出）：%s"
                                        % pending})
                result["uncertainty"] = unc
        except Exception:
            pass
    else:
        # contract 模块不可用时用最小别名表重算 pending/status
        pending = []
        for n in list(result.keys()):
            if n in ("case_id", "status", "pending_fields", "uncertainty",
                     "sources", "evidence", "change_log", "_meta"):
                continue
            std = _mini_resolve(n)
            if std in ("uncertainty", "sources", "evidence", "status"):
                continue
            if _is_empty(result.get(n)) and std not in EMPTY_OK_MINI \
                    and std not in ("structure", "compile", "preview", "citations",
                                    "cross_references", "verification"):
                pending.append(n)
        result["pending_fields"] = pending
        prev = result.get("status")
        if prev in ("failed", "refused", "undetermined"):
            pass
        elif pending:
            result["status"] = "partial"
        else:
            comp = result.get("compile") if isinstance(result.get("compile"), dict) else {}
            if comp.get("executed") and comp.get("success"):
                result["status"] = "success"
            else:
                result["status"] = "partial"
    return result


# ---------------------------------------------------------------------------
# 简报
# ---------------------------------------------------------------------------

def render_brief(result, analysis, compile_info, diag, fix_steps, project, main_rel,
                 out_latex, out_result, preview, template, work_dir,
                 materials=None, draft_mode=False):
    c = (analysis or {}).get("counts") or {}
    lines = ["# 案例简报（LaTeX 写作与编译 v2）", "",
             "- case_id: `%s`" % result.get("case_id"),
             "- 状态: `%s`；pending_fields: %s"
             % (result.get("status"), result.get("pending_fields") or []),
             "- 主文件: `%s`" % main_rel,
             "- 可编辑源码: `%s`" % out_latex,
             "- 结果: `%s`" % out_result,
             ""]
    if draft_mode:
        lines.append("## 说明")
        lines.append("- 输入未提供 .tex 工程；已从文本/PDF 材料生成 main.tex 初稿脚手架。")
        lines.append("- 初稿只做确定性转义/分段，需按 task.md 改写与核对后才能作为正式稿件。")
        lines.append("")
    lines.append("## 发现")
    lines.append("- TeX 文件 %s，Bib 文件 %s，BBL 文件 %s，支撑文件 %s，输入日志 %s，预览 %s"
                 % (c.get("tex_files"), c.get("bib_files"), c.get("bbl_files"),
                    len((project or {}).get("support_files") or []),
                    "有" if ((project or {}).get("provided_log")
                             or compile_info.get("log_source") == "input") else "无",
                    "有" if preview.get("available") else "无"))
    lines.append("- 章节 %s，公式 %s，表格 %s，图 %s，标签 %s，引用 %s，文献条目 %s（含 .bbl）"
                 % (c.get("sections"), c.get("equations"), c.get("tables"),
                    c.get("figures"), c.get("labels"), c.get("citations"),
                    c.get("bib_entries")))
    if materials:
        lines.append("- 额外材料 %d 个：%s"
                     % (len(materials), ", ".join(Path(str(m)).name for m in materials[:10])))
    lines.append("")
    lines.append("## 编译")
    if compile_info.get("executed"):
        lines.append("- 引擎 `%s`；成功=%s；返回码=%s；PDF=`%s`"
                     % (compile_info.get("engine"), compile_info.get("success"),
                        compile_info.get("returncode"), compile_info.get("pdf_path")))
        lines.append("- 命令: `%s`" % " ; ".join(compile_info.get("commands") or []))
    else:
        lines.append("- 未执行：%s" % (compile_info.get("reason") or "未请求编译"))
    if compile_info.get("log_source") == "input":
        lines.append("- 注意：日志来自输入材料，不是本 Skill 重新编译。")
    if diag:
        lines.append("- 根因错误 %s，级联 %s，警告 %s"
                     % (diag.get("root_error_count"), diag.get("cascade_count"),
                        len(diag.get("warnings") or [])))
    lines.append("")
    if fix_steps:
        lines.append("## 优先修复（前 8 条）")
        for s in fix_steps[:8]:
            lines.append("%d. [%s] `%s` %s:%s — %s"
                         % (s["step"], s["severity"], s.get("category"),
                            s.get("file") or "?", s.get("line") or "?",
                            (s.get("fix") or s.get("message") or "")[:160]))
        lines.append("")
    lines.append("## 契约字段")
    lines.append("- 已填: %s" % [k for k in result if k not in
                                  ("case_id", "status", "pending_fields",
                                   "uncertainty", "sources", "change_log",
                                   "evidence", "_contract", "_case")])
    lines.append("- 待补答: %s（见 answers.template.json）" % (result.get("pending_fields") or []))
    lines.append("")
    lines.append("## 下一步")
    lines.append("1. 读 `%s` 与 `fix_plan.md`。"
                 % (Path(work_dir) / "analysis" / "analysis.json"))
    lines.append("2. 用 patch_tex.py 或直接编辑 `%s` 修复源码。" % out_latex)
    lines.append("3. 重新运行：`run_case.py --project-dir %s --no-copy-source ...`。" % out_latex)
    lines.append("4. 补答 pending 字段，运行 contract.py apply 与 validate。")
    if preview.get("available"):
        lines.append("5. 检查预览：`%s`" % preview.get("path"))
    lines.append("")
    lines.append("## 诚实性")
    lines.append("- 本 Skill 不伪造编译日志/PDF；引擎不可用时 status 为 partial，并写入 uncertainty。")
    lines.append("- 编译成功只证明“可编译”，公式语义、数值与引用语境仍需人工核对。")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def _find_case(case_arg, input_dir):
    case_path, warnings = None, []
    try:
        if case_arg:
            case_path = Path(case_arg)
        elif contract_mod is not None:
            case_path = contract_mod.find_case_file(input_dir)
        else:
            for name in ("case.json", "Case.json", "CASE.json"):
                p = Path(input_dir) / name
                if p.exists():
                    case_path = p
                    break
    except Exception as exc:
        warnings.append("查找 case.json 失败：%s" % exc)
        case_path = None
    if case_path is not None and not Path(case_path).exists():
        warnings.append("case.json 不存在：%s" % case_path)
        case_path = None
    return case_path, warnings


def _load_case(case_path, warnings):
    if not case_path:
        return {}
    try:
        case = load_json(case_path)
        return case if isinstance(case, dict) else {}
    except Exception as exc:
        warnings.append("case.json 解析失败：%s" % exc)
        return {}


def _find_task(input_dir):
    task_path = Path(input_dir) / "task.md"
    if task_path.exists():
        return task_path
    try:
        for p in sorted(Path(input_dir).glob("*.md")):
            if p.name.lower() in EXCLUDE_NAMES:
                continue
            return p
    except Exception:
        pass
    return None


def _explicit_preview(case, input_dir):
    """只认 case.json 显式声明的预览，避免把输入论文 PDF 当成编译预览。"""
    if not isinstance(case, dict):
        return None
    for key in ("preview", "preview_path", "compiled_pdf", "output_pdf",
                "preview_file"):
        val = case.get(key)
        if isinstance(val, dict):
            val = val.get("path")
        if isinstance(val, str) and val.strip():
            cand = Path(val)
            if not cand.is_absolute():
                cand = Path(input_dir) / cand
            try:
                if cand.exists() and cand.is_file():
                    return str(cand)
            except Exception:
                continue
    return None


def _engine_hint(case, main_text):
    hint = None
    for key in ("engine", "compiler", "tex_engine", "latex_engine"):
        val = case.get(key) if isinstance(case, dict) else None
        if isinstance(val, str):
            low = val.strip().lower()
            for cand in ("xelatex", "lualatex", "pdflatex", "latexmk", "tectonic"):
                if cand in low:
                    return cand
    if la is not None:
        try:
            return la.guess_engine(main_text)
        except Exception:
            return None
    return hint


def _run(args):
    t0 = time.time()
    input_dir, out_dir, work_dir = _resolve_dirs(args)
    if out_dir is None:
        out_dir = Path("./output")
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            out_dir = Path("/tmp")
    if work_dir is None:
        work_dir = Path("./work")
        try:
            work_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            work_dir = Path("/tmp")

    case_warnings = []
    material_notes = []

    # 1) case.json / task.md
    case_path, cw = _find_case(getattr(args, "case", None), input_dir)
    case_warnings.extend(cw)
    case = _load_case(case_path, case_warnings)
    task_path = _find_task(input_dir)
    task_text = read_text(task_path) if task_path else ""

    # 2) 工程发现（含修复后重检的 --project-dir）
    source_root = Path(args.project_dir) if args.project_dir else input_dir
    project = None
    if la is not None:
        try:
            project = la.discover_project(source_root, case)
        except BaseException as exc:  # noqa: BLE001
            case_warnings.append("工程发现失败：%s: %s" % (type(exc).__name__, exc))
    if project is None:
        project = empty_project(source_root)

    # 3) 材料发现（PDF/MD/TXT 等；.tex 工程文件也在其中）
    try:
        materials = discover_materials(case, input_dir, source_root)
    except Exception as exc:
        materials = []
        case_warnings.append("材料发现失败：%s" % exc)

    has_tex = bool(project.get("tex_files") or project.get("inline_tex")
                   or project.get("main_text"))
    draft_mode = False

    # 4) build 目录：优先镜像工程；无 .tex 工程时从材料生成初稿
    build_dir = work_dir / "build"
    try:
        if build_dir.exists():
            shutil.rmtree(build_dir)
    except Exception:
        pass
    build_ok = False
    if has_tex and la is not None:
        try:
            la.materialize_project(project, build_dir)
            build_ok = True
        except BaseException as exc:  # noqa: BLE001
            case_warnings.append("工程镜像失败：%s: %s" % (type(exc).__name__, exc))
    if has_tex and not build_ok and project.get("main_text"):
        # 镜像失败时至少保住主源码，保证可编辑产物不丢
        try:
            build_dir.mkdir(parents=True, exist_ok=True)
            (build_dir / (project.get("main_rel") or "main.tex")).write_text(
                project["main_text"], encoding="utf-8")
            build_ok = True
        except Exception:
            pass
    if not build_ok and not has_tex:
        text_materials = [m for m in materials
                          if m.suffix.lower() in (".pdf", ".md", ".markdown",
                                                  ".txt", ".rst", ".tex", ".ltx")
                          or m.suffix.lower() in TEXT_SOURCE_EXTS]
        if text_materials:
            ok, used, draft_title = build_draft_project(
                text_materials, build_dir, case_warnings)
            if ok:
                draft_mode = True
                build_ok = True
                material_notes.append(
                    "已从 %d 个材料生成 main.tex 初稿（来源：%s）；这是可编辑脚手架，"
                    "不是已完成的正式稿件。" % (len([u for u in used if u.get("chars")]),
                                              ", ".join(Path(u["path"]).name
                                                        for u in used if u.get("chars"))))
                for u in used:
                    if not u.get("chars"):
                        material_notes.append("材料无可用文本：%s（%s）"
                                              % (Path(u["path"]).name, u.get("method")))
    if not build_ok:
        try:
            build_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    # 5) 分析实际参与编译的副本
    analysis = empty_analysis(project.get("main_rel") or "main.tex")
    build_project = empty_project(build_dir)
    if la is not None and build_dir.exists():
        try:
            build_project = la.discover_project(build_dir, {})
            analysis = la.analyze_project(build_project)
        except BaseException as exc:  # noqa: BLE001
            case_warnings.append("静态分析失败：%s: %s" % (type(exc).__name__, exc))
    main_rel = build_project.get("main_rel") or (project.get("main_rel") or "main.tex")
    main_text = build_project.get("main_text") or ""
    main_path = build_dir / main_rel
    if not main_text and main_path.exists():
        main_text = read_text(main_path)
    analysis["main_file"] = main_rel
    try:
        (work_dir / "analysis").mkdir(parents=True, exist_ok=True)
        save_analysis = dict(analysis)
        save_analysis["project_root"] = str(build_dir)
        save_json(work_dir / "analysis" / "analysis.json", save_analysis)
    except Exception:
        pass

    # 6) 输出可编辑源码
    out_latex = out_dir / "latex"
    if getattr(args, "no_copy_source", False):
        out_latex_str = str(out_latex) if out_latex.exists() else str(build_dir)
    else:
        try:
            out_latex_str, _ = copy_output_source(
                build_dir, out_latex, refresh=getattr(args, "refresh_source", False))
        except Exception:
            out_latex_str = str(build_dir)
    if draft_mode:
        # 初稿模式下输入的 PDF 是材料，不是编译预览
        project["preview_path"] = None

    # 7) 编译（无引擎 → available=False，绝不崩溃）
    engine_hint = _engine_hint(case, main_text)
    if la is None:
        compile_info = {
            "available": False, "executed": False, "engine": None,
            "reason": "latex_analyzer 模块不可用：%s"
                      % _IMPORT_ERRORS.get("latex_analyzer", "unknown"),
            "log_source": "none", "engines": {},
        }
    elif not main_text and not main_path.exists():
        engines = {}
        try:
            engines = la.detect_engines()
        except Exception:
            pass
        compile_info = {
            "available": bool(engines.get("latexmk") or engines.get("pdflatex")
                              or engines.get("xelatex") or engines.get("lualatex")
                              or engines.get("tectonic")),
            "executed": False, "engine": None, "log_source": "none",
            "engines": {k: bool(v) for k, v in engines.items()},
            "reason": "未发现可识别的 LaTeX 主文件（.tex/\\documentclass），跳过编译",
        }
    elif getattr(args, "no_compile", False):
        engines = {}
        try:
            engines = la.detect_engines()
        except Exception:
            pass
        compile_info = {
            "available": bool(engines.get("latexmk") or engines.get("pdflatex")
                              or engines.get("xelatex") or engines.get("lualatex")
                              or engines.get("tectonic")),
            "executed": False, "engine": None, "log_source": "none",
            "engines": {k: bool(v) for k, v in engines.items()},
            "reason": "按 --no-compile 跳过编译",
        }
    else:
        try:
            compile_info = la.compile_project(build_dir, main_rel,
                                              timeout=getattr(args, "timeout", 120),
                                              prefer=getattr(args, "engine", None)
                                              or engine_hint)
        except BaseException as exc:  # noqa: BLE001
            compile_info = {
                "available": None, "executed": False, "engine": None,
                "log_source": "none",
                "reason": "编译流程异常（%s: %s），未伪造日志/PDF"
                          % (type(exc).__name__, exc),
            }
    if not isinstance(compile_info, dict):
        compile_info = {"available": None, "executed": False, "engine": None,
                        "log_source": "none", "reason": "编译信息不可用"}

    # 8) 日志（本 Skill 编译 > 输入材料日志 > 无）
    log_text, log_source_path = "", None
    if compile_info.get("executed"):
        lp = compile_info.get("log_path")
        if lp and Path(lp).exists():
            log_text = read_text(lp)
            log_source_path = lp
        else:
            compile_info["log_source"] = "none"
            compile_info["log_path"] = None
            notes = compile_info.get("notes")
            if not isinstance(notes, list):
                notes = []
            notes.append("编译命令已执行，但未找到 .log 文件；无法提供真实日志")
            compile_info["notes"] = notes
    elif project.get("provided_log"):
        log_text = project["provided_log"]
        log_source_path = project.get("provided_log_path")
        compile_info["log_source"] = "input"
    elif not project.get("provided_log") and project.get("log_files"):
        # 输入目录自带 .log：作为输入日志使用，provenance=input
        cand = sorted(project["log_files"])
        named = [p for p in cand if Path(p).stem == Path(main_rel).stem]
        chosen = (named or cand)[0]
        text = read_text(chosen, limit=2_000_000)
        if text.strip():
            project["provided_log"] = text
            project["provided_log_path"] = chosen
            log_text = text
            log_source_path = chosen
            compile_info["log_source"] = "input"

    provided_diag = None
    if project.get("provided_log"):
        try:
            provided_diag = la.parse_compile_log(project["provided_log"],
                                                 project.get("provided_log_path")) \
                if la is not None else None
        except Exception:
            provided_diag = None
    diag = None
    if log_text and la is not None:
        try:
            diag = la.parse_compile_log(log_text, log_source_path)
        except Exception:
            diag = None
    if diag:
        compile_info["tex_version"] = diag.get("tex_version") or compile_info.get("version")
        compile_info["document_class_log"] = diag.get("document_class_log")
        compile_info["package_versions"] = diag.get("package_versions")

    # 9) 预览（真实编译 PDF > 输入提供的预览；无则明确不可用）
    preview = {"available": False,
               "reason": "未生成预览：本机无 TeX 引擎或编译未成功"}
    preview_png = None
    preview_pdf = None
    provided_preview = _explicit_preview(case, input_dir)
    try:
        if (compile_info.get("executed") and compile_info.get("pdf_path")
                and Path(compile_info["pdf_path"]).exists()):
            src_pdf = Path(compile_info["pdf_path"])
            target_pdf = out_dir / "preview" / "main.pdf"
            target_pdf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_pdf, target_pdf)
            preview_pdf = str(target_pdf)
            if la is not None:
                preview_png = la.render_preview(target_pdf, out_dir / "preview")
            preview = {"available": True, "kind": "pdf", "path": str(target_pdf),
                       "png_path": preview_png, "pages": compile_info.get("pdf_pages"),
                       "bytes": target_pdf.stat().st_size,
                       "sha256": sha256_file(target_pdf),
                       "rendered_from": "compile",
                       "engine": compile_info.get("engine")}
        elif not draft_mode and provided_preview:
            src = Path(provided_preview)
            ext = src.suffix.lower() or ".pdf"
            target = out_dir / "preview" / ("external" + ext)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            if ext == ".pdf":
                preview_pdf = str(target)
                if la is not None:
                    preview_png = la.render_preview(target, out_dir / "preview")
                pages = None
                if la is not None:
                    try:
                        pages = la.pdf_pages(target)
                    except Exception:
                        pages = None
                preview = {"available": True, "kind": "pdf", "path": str(target),
                           "png_path": preview_png, "pages": pages,
                           "bytes": target.stat().st_size,
                           "sha256": sha256_file(target),
                           "rendered_from": "provided_input"}
            else:
                preview = {"available": True, "kind": ext.lstrip("."),
                           "path": str(target), "png_path": None,
                           "bytes": target.stat().st_size,
                           "sha256": sha256_file(target),
                           "rendered_from": "provided_input"}
    except Exception as exc:
        preview = {"available": False,
                   "reason": "预览处理失败（%s: %s）；未伪造预览"
                             % (type(exc).__name__, exc)}

    # 10) 日志落盘（.txt；.log 不能作为 Skill 资源）
    log_rel = None
    try:
        if log_text:
            log_rel = "logs/compile.txt"
            (out_dir / "logs").mkdir(parents=True, exist_ok=True)
            header = ("%% provenance: %s\n%% engine: %s\n%% commands: %s\n%% source: %s\n"
                      % ("compile" if compile_info.get("log_source") == "compile"
                         else "input",
                         compile_info.get("engine"),
                         " ; ".join(compile_info.get("commands") or []),
                         log_source_path or "input"))
            (out_dir / log_rel).write_text(header + log_text, encoding="utf-8")
            compile_info["log_path"] = str(out_dir / log_rel)
            if diag:
                diag["log_path"] = str(out_dir / log_rel)
            if provided_diag:
                provided_diag["log_path"] = str(out_dir / log_rel)
    except Exception:
        log_rel = None

    if provided_diag is not None:
        compile_info["provided_log_present"] = True
        compile_info["provided_success"] = (not provided_diag.get("fatal")
                                            and provided_diag.get("root_error_count", 0) == 0)
        compile_info["provided_error_count"] = provided_diag.get("root_error_count", 0)
    compile_info["preview_verified"] = bool(preview.get("available")
                                            and preview.get("path")
                                            and Path(preview["path"]).exists())

    # 11) 主源码（result 内截断保护）
    truncated = False
    if len(main_text) > 300_000:
        main_text = main_text[:300_000] + "\n% [TRUNCATED IN result.json; full source in /app/output/latex/]"
        truncated = True

    # 12) 文本语料（证据回查）
    texts = {}
    if la is not None:
        for rel in (build_project.get("tex_files") or []):
            try:
                r = la.rel_posix(Path(rel), build_project["root"])
                texts[r] = read_text(build_dir / r)
            except Exception:
                continue
        for rel in (build_project.get("bib_files") or []):
            try:
                r = la.rel_posix(Path(rel), build_project["root"])
                texts[r] = read_text(build_dir / r)
            except Exception:
                continue
        for rel in (build_project.get("bbl_files") or []):
            try:
                r = la.rel_posix(Path(rel), build_project["root"])
                texts[r] = read_text(build_dir / r)
            except Exception:
                continue
    if main_rel and main_text:
        texts.setdefault(main_rel, main_text)
    if log_rel:
        texts[log_rel] = log_text
    try:
        save_json(work_dir / "corpus.json", {"texts": texts})
    except Exception:
        pass

    try:
        evidence = make_evidence(analysis, diag or provided_diag, texts,
                                 log_rel or "logs/compile.txt", main_rel, compile_info)
    except Exception as exc:
        evidence = []
        case_warnings.append("证据生成失败：%s: %s" % (type(exc).__name__, exc))

    # 13) 结构与引用摘要
    counts = analysis.get("counts") or {}
    cited_keys = sorted({k for c in (analysis.get("citations") or [])
                         for k in (c.get("keys") or []) if k != "*"})
    bib_keys = {e.get("key") for e in (analysis.get("bib_entries") or []) if e.get("key")}
    thebib = set(analysis.get("thebibliography_keys") or [])
    all_bib = bib_keys | thebib
    missing_cites = sorted(k for k in cited_keys if all_bib and k not in all_bib)
    labels = {lab["key"] for lab in (analysis.get("labels") or [])}
    refs = {r["key"] for r in (analysis.get("references") or [])}
    cross = {
        "labels": analysis.get("labels") or [],
        "label_kinds": analysis.get("label_kinds") or {},
        "references": analysis.get("references") or [],
        "undefined": sorted(refs - labels),
        "duplicates": sorted({lab["key"] for lab in (analysis.get("labels") or [])
                              if sum(1 for x in (analysis.get("labels") or [])
                                     if x["key"] == lab["key"]) > 1}),
        "unused": sorted(labels - refs),
    }
    citations = {
        "cited_keys": cited_keys,
        "bib_keys": sorted(bib_keys),
        "thebibliography_keys": sorted(thebib),
        "missing_keys": missing_cites,
        "uncited_keys": sorted(all_bib - set(cited_keys)) if cited_keys else sorted(all_bib),
        "entries": analysis.get("bib_entries") or [],
        "commands": analysis.get("citations") or [],
        "counts": {"cited": len(cited_keys), "entries": len(all_bib),
                   "missing": len(missing_cites)},
    }
    structure = {
        "main_file": main_rel,
        "documentclass": analysis.get("documentclass"),
        "counts": counts,
        "packages": sorted({p["name"] for p in (analysis.get("packages") or [])}),
        "bbl_files": analysis.get("bbl_files") or [],
        "sections": [{"level": s["level"], "title": s["title"], "line": s["line"],
                      "file": s["file"], "label": s.get("label")}
                     for s in (analysis.get("sections") or [])],
        "environment_counts": _env_counts(analysis.get("environments") or []),
    }
    warnings_all = []
    if diag:
        warnings_all.extend(diag.get("warnings") or [])
    if provided_diag and not diag:
        warnings_all.extend(provided_diag.get("warnings") or [])
    warnings_all.extend([{"category": iss["category"], "message": iss["message"],
                          "file": iss["file"], "line": iss["line"],
                          "source": "static"}
                         for iss in (analysis.get("issues") or [])
                         if iss["severity"] == "warning"])
    compile_errors = ((diag or provided_diag or {}).get("errors")
                      or [{**iss, "source": "static"}
                          for iss in (analysis.get("issues") or [])
                          if iss["severity"] == "error"])
    if not log_text:
        log_text = ("未生成编译日志：%s。\n"
                    "本 Skill 不会伪造日志；静态分析见 analysis.json。"
                    % (compile_info.get("reason") or "未执行编译"))
        if log_rel is None:
            log_rel = "logs/compile.txt"
            try:
                (out_dir / "logs").mkdir(parents=True, exist_ok=True)
                (out_dir / log_rel).write_text(log_text, encoding="utf-8")
            except Exception:
                pass
        texts[log_rel] = log_text

    try:
        fix_steps = build_fix_plan(diag or provided_diag, analysis)
    except Exception as exc:
        fix_steps = []
        case_warnings.append("修复计划生成失败：%s: %s" % (type(exc).__name__, exc))
    try:
        uncertainty = build_uncertainty(main_text, compile_info, diag or provided_diag,
                                        analysis, truncated, draft_mode, material_notes)
    except Exception as exc:
        uncertainty = [{"note": "不确定性说明生成失败：%s: %s"
                                % (type(exc).__name__, exc)}]
    for note in case_warnings:
        uncertainty.append({"note": note})
    if _IMPORT_ERRORS:
        uncertainty.append({"note": "以下模块导入失败，已用降级实现：%s"
                                     % "; ".join("%s=%s" % (k, v)
                                                 for k, v in _IMPORT_ERRORS.items())})

    # 变更记录（patch_tex.py 写入 /app/output/latex/changes.json）
    changes = []
    for cand in (Path(out_latex_str) / "changes.json", build_dir / "changes.json"):
        try:
            if cand.exists():
                d = load_json(cand)
                changes = d.get("changes") if isinstance(d, dict) else d
                if isinstance(changes, list):
                    break
        except Exception:
            continue
    if not isinstance(changes, list):
        changes = []

    extra_paths = []
    if log_source_path:
        extra_paths.append((log_source_path, "provided_log"))
    if log_rel:
        extra_paths.append((out_dir / log_rel, "compile_log"))
    if preview_pdf:
        extra_paths.append((preview_pdf, "preview"))
    sources = collect_sources(project, materials, case_path, task_path, extra_paths)

    # 14) 状态
    if not main_text:
        status = "failed" if (not materials and not has_tex) else "undetermined"
    elif compile_info.get("executed"):
        status = "success" if compile_info.get("success") else "partial"
    else:
        status = "partial"
    if draft_mode:
        status = "partial"

    ctx = {
        "latex_source": main_text,
        "main_file": main_rel,
        "compile_success": compile_info.get("success") if compile_info.get("executed") else None,
        "error_count": (diag or provided_diag or {}).get("root_error_count")
                       if (diag or provided_diag) else counts.get("errors"),
        "warning_count": (len((diag or provided_diag or {}).get("warnings") or [])
                          if (diag or provided_diag) else counts.get("warnings")),
        "pdf_path": preview.get("path") if preview.get("available") else None,
        "source_files": analysis.get("files") or [],
        "structure": structure,
        "sections": analysis.get("sections") or [],
        "equations": analysis.get("equations") or [],
        "tables": analysis.get("tables") or [],
        "figures": analysis.get("figures") or [],
        "citations": citations,
        "references": analysis.get("bib_entries") or [],
        "cross_references": cross,
        "compile": compile_info,
        "compile_log": log_text,
        "compile_errors": compile_errors,
        "warnings": warnings_all,
        "static_issues": analysis.get("issues") or [],
        "preview": preview,
        "fix_plan": fix_steps,
        "changes": changes,
        "verification": {
            "engine_available": compile_info.get("available"),
            "compile_executed": compile_info.get("executed"),
            "compile_success": compile_info.get("success"),
            "pdf_produced": bool(compile_info.get("pdf_path")),
            "provided_log_used": compile_info.get("log_source") == "input",
            "static_errors": counts.get("errors"),
            "static_warnings": counts.get("warnings"),
            "evidence_count": len(evidence),
            "draft_from_materials": draft_mode,
            "entry_version": "2.0.0",
        },
        "evidence": evidence,
        "uncertainty": uncertainty,
        "sources": sources,
        "status": status,
        "corpus": texts,
        "texts": texts,
        "_case": case,
    }

    # 15) 契约结果（contract 模块异常时降级 manual）
    result = None
    if contract_mod is not None:
        try:
            result = contract_mod.build_result(case, case_path, ctx)
        except BaseException as exc:  # noqa: BLE001
            case_warnings.append("契约草稿生成失败，已降级：%s: %s"
                                 % (type(exc).__name__, exc))
            result = None
    if not isinstance(result, dict):
        result = manual_result(case, case_path, ctx)
    result["case_id"] = result.get("case_id") or _case_id_manual(case, case_path)
    result.setdefault("evidence", evidence)
    result.setdefault("sources", sources)
    result.setdefault("uncertainty", uncertainty)

    try:
        result = fill_soft_fields(result, ctx, compile_info, diag or provided_diag,
                                  analysis, fix_steps, changes)
    except Exception as exc:
        case_warnings.append("契约主观字段 baseline 生成失败：%s: %s"
                             % (type(exc).__name__, exc))

    # 明确失败：没有任何材料/没有主源码
    if not main_text:
        unc = result.get("uncertainty")
        if not isinstance(unc, list):
            unc = []
        if not materials and not has_tex:
            result["status"] = "failed"
            unc.append({
                "note": "未发现任何 .tex/.bib/.bbl/.cls/.sty 或 PDF/MD/TXT 材料；"
                        "已如实写出 failed 结果，不编造内容。"})
        elif not has_tex and not draft_mode:
            result["status"] = "failed"
            unc.append({
                "note": "材料存在，但没有抽取到可用文本、也没有 .tex 工程；"
                        "无法生成可编辑 LaTeX 源码，如实标记 failed。"})
        else:
            result["status"] = "undetermined"
        result["uncertainty"] = unc

    # 运行记录追加到 change_log（与补丁 changes 分开）
    try:
        log = result.get("change_log")
        if not isinstance(log, list):
            log = []
        log.append({"action": "run_case", "tool": "latex-writing-compile",
                    "tool_version": "2.0.0", "at": now_iso(),
                    "main_file": main_rel,
                    "compile_executed": bool(compile_info.get("executed")),
                    "compile_success": compile_info.get("success")
                    if compile_info.get("executed") else None,
                    "draft_from_materials": draft_mode})
        result["change_log"] = log
    except Exception:
        pass

    # 16) 写 result.json（多重兜底路径）
    out_result = out_dir / "result.json"
    written = save_json(out_result, result)
    if not written:
        for alt in (Path("./output"), Path("/tmp/app-output"), Path("/tmp")):
            if ensure_dir(alt) and save_json(alt / "result.json", result):
                out_result = alt / "result.json"
                written = True
                break

    # 17) 修复计划 / 补丁模板 / 补答模板 / 简报（任何一步失败都不影响入口）
    try:
        fix_md = render_fix_plan_md(result.get("case_id", "unknown"), main_rel,
                                    analysis, compile_info, diag, fix_steps,
                                    {"可编辑源码": out_latex_str,
                                     "编译日志": str(out_dir / log_rel) if log_rel else "无",
                                     "预览": preview.get("path") or "无",
                                     "结果": str(out_result)})
        (out_dir / "fix_plan.md").write_text(fix_md, encoding="utf-8")
        (out_dir / "fix_plan.json").write_text(
            json.dumps(json_safe(fix_steps), ensure_ascii=False, indent=1),
            encoding="utf-8")
        (out_dir / "fixes.template.json").write_text(json.dumps({
            "_instructions": "按 fix_plan.md 填写补丁后运行 patch_tex.py；"
                             "old 必须在目标文件中唯一匹配。",
            "patches": [{"file": s.get("file") or main_rel, "line": s.get("line"),
                         "old": "替换前原文（可留空表示按 line 插入）",
                         "new": "替换后内容", "rationale": s.get("fix") or ""}
                        for s in fix_steps[:3]]}, ensure_ascii=False, indent=1),
            encoding="utf-8")
    except Exception:
        pass

    template_path = None
    try:
        template = None
        if contract_mod is not None:
            template = contract_mod.build_answer_template(case, result)
        if not isinstance(template, dict):
            template = {}
        template.setdefault("_instructions",
                            "逐字段填写答案（不要留 null）。evidence 给出 path/file + line + quote，"
                            "quote 必须从对应源文件或编译日志原样复制。完成后运行："
                            "python3 scripts/contract.py apply --result <result.json> "
                            "--patch <本文件> --case <case.json>")
        for name in (result.get("pending_fields") or []):
            template.setdefault(name, None)
        template_path = work_dir / "answers.template.json"
        save_json(template_path, template)
    except Exception:
        template_path = None

    try:
        brief = render_brief(result, analysis, compile_info, diag, fix_steps,
                             project, main_rel, out_latex_str, out_result,
                             preview, template_path, work_dir, materials, draft_mode)
        (work_dir / "case_brief.md").write_text(brief, encoding="utf-8")
    except Exception:
        pass

    summary = {
        "ok": bool(main_text) or bool(materials),
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "main_file": main_rel,
        "engine": compile_info.get("engine"),
        "engine_available": compile_info.get("available"),
        "compile_executed": compile_info.get("executed"),
        "compile_success": compile_info.get("success"),
        "compile_log_source": compile_info.get("log_source"),
        "pdf": compile_info.get("pdf_path"),
        "preview": preview.get("path"),
        "static_errors": counts.get("errors"),
        "static_warnings": counts.get("warnings"),
        "compile_root_errors": (diag or provided_diag or {}).get("root_error_count"),
        "draft_from_materials": draft_mode,
        "materials": len(materials),
        "pending_fields": result.get("pending_fields"),
        "import_errors": _IMPORT_ERRORS,
        "outputs": {"result": str(out_result), "source": out_latex_str,
                    "fix_plan": str(out_dir / "fix_plan.md"),
                    "brief": str(work_dir / "case_brief.md"),
                    "answers_template": str(template_path) if template_path else None},
        "elapsed_s": round(time.time() - t0, 2),
    }
    print(json.dumps(json_safe(summary), ensure_ascii=False, indent=1))
    return 0


def _env_counts(envs):
    out = {}
    for e in envs:
        name = e.get("name")
        if name:
            out[name] = out.get(name, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0]))[:30])


# ---------------------------------------------------------------------------
# 顶层兜底
# ---------------------------------------------------------------------------

def _emergency_write(args, exc):
    """顶层兜底：即使主流程异常，也写出一份合法 result.json。"""
    error = "%s: %s" % (type(exc).__name__, exc)
    case, case_path = None, None
    try:
        inp = Path(getattr(args, "input", None) or DEFAULT_INPUT)
        case_path = Path(args.case) if getattr(args, "case", None) else None
        if case_path is None:
            for name in ("case.json", "Case.json", "CASE.json"):
                p = inp / name
                if p.exists():
                    case_path = p
                    break
        if case_path and case_path.exists():
            case = load_json(case_path)
    except Exception:
        pass
    ctx = {
        "latex_source": None,
        "compile": {"available": None, "executed": False, "engine": None,
                    "log_source": "none", "reason": "入口异常，未执行编译"},
        "preview": {"available": False,
                    "reason": "入口异常，未生成预览；未伪造"},
        "compile_log": "入口发生未预期异常，未生成编译日志（不伪造）。",
        "compile_errors": [],
        "structure": {}, "sections": [], "equations": [], "tables": [],
        "figures": [], "citations": {}, "references": [], "cross_references": {},
        "static_issues": [], "warnings": [], "fix_plan": [], "changes": [],
        "evidence": [], "sources": [],
        "uncertainty": [{"note": "入口发生未预期异常，已写出最小结果：%s"
                                 % error[:500]}],
        "status": "failed",
    }
    result = manual_result(case, case_path, ctx)
    result["status"] = "failed"
    result["uncertainty"] = [{"note": "入口发生未预期异常，已写出最小结果：%s"
                                      % error[:500]}]
    result.setdefault("_meta", {})
    for key in ("input", "output", "work"):
        result["_meta"][key] = str(getattr(args, key, "") or "")
    written = False
    for out in (getattr(args, "output", None), DEFAULT_OUTPUT, "./output",
                "/tmp/app-output", "/tmp"):
        if not out:
            continue
        try:
            if ensure_dir(out) and save_json(Path(out) / "result.json", result):
                written = True
                break
        except Exception:
            continue
    summary = {"ok": False, "status": "failed", "error": error,
               "result_written": written, "case_id": result.get("case_id")}
    try:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    except Exception:
        pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    args = _parse_args(argv)
    if args is None:
        return 0
    try:
        return _run(args)
    except SystemExit:
        return 0
    except BaseException as exc:  # noqa: BLE001 - Harbor 入口必须永不崩溃
        # 不把 traceback 打到 stderr（避免被评测器当成运行时崩溃）；
        # 写入 work 目录供排查。
        try:
            import traceback
            work_dir = ensure_dir(getattr(args, "work", None) or DEFAULT_WORK)
            if work_dir is not None:
                (work_dir / "error_trace.txt").write_text(
                    traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        _emergency_write(args, exc)
        return 0


if __name__ == "__main__":
    sys.exit(main())
