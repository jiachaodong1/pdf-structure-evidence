#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
材料摄取：把科研材料统一成「可定位单元」模型。

支持类型：
- PDF（PyMuPDF 解析，保留 page / block_id / bbox / 章节）
- 纯文本 / Markdown / TeX / Bib / HTML（按段落或行）
- JSON / YAML / TOML / INI / CFG（键值展平，保留原始行）
- 日志（按行，供参数抽取）
- 代码（按行，供 argparse / 赋值 / 命令抽取）
- CSV / TSV（表头 + 行）
- DOCX（zip 内 document.xml 提取段落）

材料模型（写入 <work>/materials/<name>.material.json）：
{
  "source": {"name", "path", "kind", "ext", "sha256", "bytes", "chars", "pages"},
  "units": [{"id", "kind", "locator", "text", "page", "block_id", "bbox", "meta"}],
  "text": "全文（用于证据回查）",
  "sections": [...], "tables": [...], "config": {...}, "warnings": [...]
}

设计原则：只读取材料，不改写、不推断；解析失败如实记录，不伪造内容。
"""

import argparse
import configparser
import csv
import hashlib
import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SCHEMA_VERSION = "1.0"

TEXT_EXTS = {".txt", ".md", ".markdown", ".tex", ".rst", ".bib", ".html", ".htm"}
CONFIG_EXTS = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf"}
LOG_EXTS = {".log", ".jsonl"}
CODE_EXTS = {".py", ".sh", ".bash", ".r", ".jl", ".m", ".js", ".ts", ".sql"}
TABLE_EXTS = {".csv", ".tsv"}
DOCX_EXTS = {".docx"}
PDF_EXTS = {".pdf"}
SUPPORTED_EXTS = (TEXT_EXTS | CONFIG_EXTS | LOG_EXTS | CODE_EXTS |
                  TABLE_EXTS | DOCX_EXTS | PDF_EXTS)

# 不作为材料的平台文件
SKIP_NAMES = {"case.json", "task.md", "README.md", "SKILL.md", "result.json",
              "answers.json", "answers.template.json", "facts.json",
              "parse_index.json", "example-output.json", "example-answers.json",
              "model_answers.mock.json", "review_notes.json"}


def _looks_like_case_or_result(path):
    """跳过 case/结果 JSON，避免把输出当材料。"""
    try:
        if path.stat().st_size > 5 * 1024 * 1024:
            return False
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            data = json.load(f)
    except Exception:
        return False
    if not isinstance(data, dict):
        return False
    keys = set(data.keys())
    if "output_contract" in keys and "case_id" in keys:
        return True
    if "case_id" in keys and ("pending_fields" in keys or
                              ("status" in keys and "evidence" in keys)):
        return True
    return False


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_ws(text):
    """折叠空白，便于证据子串比对。"""
    return re.sub(r"\s+", " ", text or "").strip()


def read_text(path):
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read(), enc
        except (UnicodeDecodeError, LookupError):
            continue
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read(), "utf-8-replace"


def detect_kind(path):
    ext = path.suffix.lower()
    name = path.name.lower()
    if ext in PDF_EXTS:
        return "pdf"
    if ext in CONFIG_EXTS:
        return "config"
    if ext in LOG_EXTS or "log" in name:
        return "log"
    if ext in CODE_EXTS:
        return "code"
    if ext in TABLE_EXTS:
        return "table"
    if ext in DOCX_EXTS:
        return "docx"
    if ext in TEXT_EXTS:
        return "text"
    return "text"


def _unit(uid, kind, locator, text, **extra):
    u = {"id": uid, "kind": kind, "locator": locator,
         "text": text if text is not None else ""}
    u.update({k: v for k, v in extra.items() if v is not None})
    return u


# ---------------------------------------------------------------- PDF

def ingest_pdf(path, work_dir, max_pages=None):
    import pdf_structure  # 延迟导入：只有 PDF 才需要 PyMuPDF

    outdir = Path(work_dir) / "parses"
    doc, paths = pdf_structure.parse_one(
        str(path), str(outdir), ocr_mode="auto", max_pages=max_pages)

    sections = doc.get("document", {}).get("sections", []) or []
    sec_by_block = {}
    for s in sections:
        if s.get("block_id"):
            sec_by_block[s["block_id"]] = s

    units = []
    current_section = None
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            bid = b.get("id")
            if bid in sec_by_block:
                current_section = sec_by_block[bid].get("title")
            text = norm_ws(b.get("text"))
            if not text:
                continue
            units.append(_unit(
                bid or ("p%d-u%d" % (pg.get("page", 0), len(units) + 1)),
                b.get("type") or "body",
                "p%s/%s" % (pg.get("page"), bid),
                text,
                page=pg.get("page"),
                block_id=bid,
                bbox=b.get("bbox"),
                meta={"section": current_section,
                      "font_size": b.get("font_size")},
            ))

    tables = []
    for t in doc.get("tables", []) or []:
        tid = t.get("id") or ("p%s-t?" % t.get("page"))
        md = t.get("markdown") or ""
        tables.append({"id": tid, "page": t.get("page"),
                       "rows": t.get("rows"), "cols": t.get("cols"),
                       "markdown": md, "bbox": t.get("bbox")})
        units.append(_unit(
            tid, "table", "p%s/%s" % (t.get("page"), tid),
            norm_ws(md), page=t.get("page"), block_id=tid,
            bbox=t.get("bbox"), meta={"section": current_section}))

    full_text = "\n".join(u["text"] for u in units)
    notes = list(doc.get("warnings", []))
    cov = doc.get("coverage", {})
    if cov.get("low_text_pages"):
        notes.append("低文本页（可能无文字层）：%s" % cov["low_text_pages"])
    return {
        "source": {
            "name": path.name,
            "path": str(path),
            "kind": "pdf",
            "ext": path.suffix.lower(),
            "sha256": doc.get("source", {}).get("sha256") or sha256_file(path),
            "bytes": path.stat().st_size,
            "chars": len(full_text),
            "pages": doc.get("source", {}).get("pages"),
        },
        "units": units,
        "text": full_text,
        "sections": sections,
        "tables": tables,
        "config": None,
        "warnings": notes,
        "parse_json": paths.get("parse_json"),
    }


# ---------------------------------------------------------------- 文本

def _paragraph_units(text, kind="text"):
    units = []
    lines = text.splitlines()
    buf, start = [], 1
    for i, line in enumerate(lines, 1):
        if line.strip():
            buf.append(line)
        else:
            if buf:
                units.append((start, i - 1, "\n".join(buf)))
                buf = []
            start = i + 1
    if buf:
        units.append((start, len(lines), "\n".join(buf)))
    out = []
    for j, (a, b, chunk) in enumerate(units, 1):
        stripped = chunk.strip()
        ukind = kind
        if re.match(r"^\s{0,3}#{1,6}\s+", stripped):
            ukind = "heading"
        elif re.match(r"^\\(?:section|subsection|subsubsection)\{", stripped):
            ukind = "heading"
        out.append(_unit("tx%d" % j, ukind, "lines %d-%d" % (a, b), stripped))
    return out


def ingest_text(path):
    text, enc = read_text(path)
    units = _paragraph_units(text)
    notes = []
    if enc != "utf-8":
        notes.append("文本以 %s 编码读取" % enc)
    return {
        "source": {"name": path.name, "path": str(path), "kind": "text",
                   "ext": path.suffix.lower(), "sha256": sha256_file(path),
                   "bytes": path.stat().st_size, "chars": len(text),
                   "pages": None},
        "units": units, "text": text, "sections": [], "tables": [],
        "config": None, "warnings": notes,
    }


def ingest_docx(path):
    notes = []
    parts = []
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", "replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        text = re.sub(r"<[^>]+>", "", xml)
        text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    except Exception as exc:
        raise RuntimeError("DOCX 解析失败：%s" % exc)
    for idx, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if line:
            parts.append(line)
    body = "\n\n".join(parts)
    units = _paragraph_units(body)
    for u in units:
        u["kind"] = "body" if u["kind"] == "text" else u["kind"]
    return {
        "source": {"name": path.name, "path": str(path), "kind": "docx",
                   "ext": path.suffix.lower(), "sha256": sha256_file(path),
                   "bytes": path.stat().st_size, "chars": len(body),
                   "pages": None},
        "units": units, "text": body, "sections": [], "tables": [],
        "config": None, "warnings": notes,
    }


# ---------------------------------------------------------------- 配置

def _flatten(obj, prefix=None, out=None):
    """把嵌套配置展平成 (key_path, value)。"""
    prefix = list(prefix or [])
    out = [] if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten(v, prefix + [str(k)], out)
    elif isinstance(obj, list):
        if all(not isinstance(v, (dict, list)) for v in obj):
            out.append((".".join(prefix), obj))
        else:
            for i, v in enumerate(obj):
                _flatten(v, prefix + [str(i)], out)
    else:
        out.append((".".join(prefix), obj))
    return out


def _parse_toml(text):
    try:
        import tomllib  # Python 3.11+
        return tomllib.loads(text)
    except Exception:
        pass
    # 极简 TOML 兜底：section + key = value
    data, cur = {}, data
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[([^\]]+)\]$", line)
        if m:
            cur = data
            for part in m.group(1).split("."):
                cur = cur.setdefault(part.strip(), {})
            continue
        m = re.match(r"^([\w.\-]+)\s*=\s*(.+)$", line)
        if m:
            val = m.group(2).strip().strip('"').strip("'")
            if re.match(r"^-?\d+$", val):
                val = int(val)
            elif re.match(r"^-?\d+\.\d+$", val):
                val = float(val)
            elif val.lower() in ("true", "false"):
                val = val.lower() == "true"
            cur[m.group(1)] = val
    return data


def _coerce_scalar(val):
    val = val.strip()
    if val.lower() in ("true", "false"):
        return val.lower() == "true"
    if val.lower() in ("null", "none", "~"):
        return None
    if re.match(r"^-?\d+$", val):
        return int(val)
    if re.match(r"^-?\d+\.\d+([eE][+-]?\d+)?$", val):
        return float(val)
    return val.strip('"').strip("'")


def _parse_yaml_simple(text):
    """无 PyYAML 时的极简 YAML：支持嵌套 key: value、列表标量、行内列表。"""
    root = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        m = re.match(r"^(\s*)([\w.\-]+)\s*:\s*(.*)$", raw)
        if not m:
            continue
        indent = len(m.group(1))
        key, val = m.group(2), m.group(3).strip()
        while stack and stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        if val == "":
            child = {}
            parent[key] = child
            stack.append((indent, child))
        elif val.startswith("[") and val.endswith("]"):
            items = [_coerce_scalar(x) for x in val[1:-1].split(",") if x.strip()]
            parent[key] = items
        else:
            parent[key] = _coerce_scalar(val)
    return root


def _parse_config(path, text):
    ext = path.suffix.lower()
    data = None
    if ext == ".json":
        data = json.loads(text)
    elif ext in (".yaml", ".yml"):
        try:
            import yaml
            data = yaml.safe_load(text)
        except Exception:
            data = _parse_yaml_simple(text)
    elif ext == ".toml":
        data = _parse_toml(text)
    elif ext in (".ini", ".cfg", ".conf"):
        cp = configparser.ConfigParser()
        cp.read_string(text)
        data = {s: dict(cp.items(s)) for s in cp.sections()}
        if cp.defaults():
            data["DEFAULT"] = dict(cp.defaults())
    return data


def ingest_config(path, text=None):
    if text is None:
        text, _ = read_text(path)
    notes = []
    data = None
    try:
        data = _parse_config(path, text)
    except Exception as exc:
        notes.append("配置解析失败（按纯文本处理）：%s" % exc)
    flat = _flatten(data) if isinstance(data, (dict, list)) else []
    if len(flat) > 1000:
        notes.append("配置键过多（%d），仅保留前 1000 个用于抽取" % len(flat))
        flat = flat[:1000]

    # 原始行单元：证据 quote 优先取原文行
    units = []
    for i, line in enumerate(text.splitlines(), 1):
        if line.strip():
            units.append(_unit("cfg-l%d" % i, "config_line", "line %d" % i,
                               line.strip()))
    if not units:
        units = _paragraph_units(text)
    for j, (key, val) in enumerate(flat, 1):
        loc = "config:%s" % key if key else "config"
        units.append(_unit("cfg-k%d" % j, "config_kv", loc,
                           "%s = %s" % (key, json.dumps(val, ensure_ascii=False)
                                        if isinstance(val, (dict, list)) else val),
                           meta={"key": key,
                                 "value": val if not isinstance(val, (dict, list))
                                 else json.dumps(val, ensure_ascii=False)}))
    return {
        "source": {"name": path.name, "path": str(path), "kind": "config",
                   "ext": path.suffix.lower(), "sha256": sha256_file(path),
                   "bytes": path.stat().st_size, "chars": len(text),
                   "pages": None},
        "units": units, "text": text, "sections": [], "tables": [],
        "config": data, "flat_config": flat, "warnings": notes,
    }


# ---------------------------------------------------------------- 日志 / 代码 / 表格

def ingest_lines(path, kind):
    text, enc = read_text(path)
    units = []
    lines = text.splitlines()
    truncated = len(lines) > 50000
    for i, line in enumerate(lines[:50000], 1):
        if line.strip():
            units.append(_unit("l%d" % i, kind + "_line", "line %d" % i,
                               line.rstrip()))
    notes = []
    if enc != "utf-8":
        notes.append("文本以 %s 编码读取" % enc)
    if truncated:
        notes.append("文件行数超过 50000，仅摄取前 50000 行")
    return {
        "source": {"name": path.name, "path": str(path), "kind": kind,
                   "ext": path.suffix.lower(), "sha256": sha256_file(path),
                   "bytes": path.stat().st_size, "chars": len(text),
                   "pages": None},
        "units": units, "text": text, "sections": [], "tables": [],
        "config": None, "warnings": notes,
    }


def ingest_table(path):
    text, _ = read_text(path)
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    units, rows = [], []
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delim)
        for i, row in enumerate(reader, 1):
            if not any(c.strip() for c in row):
                continue
            rows.append(row)
            units.append(_unit("row%d" % i, "table_row", "row %d" % i,
                               " | ".join(row)))
    except Exception:
        units = _paragraph_units(text)
    tables = []
    if rows:
        tables.append({"id": "csv-table", "header": rows[0],
                       "rows": rows[1:], "n_rows": max(0, len(rows) - 1)})
    return {
        "source": {"name": path.name, "path": str(path), "kind": "table",
                   "ext": path.suffix.lower(), "sha256": sha256_file(path),
                   "bytes": path.stat().st_size, "chars": len(text),
                   "pages": None},
        "units": units, "text": text, "sections": [], "tables": tables,
        "config": None, "warnings": [],
    }


def ingest_one(path, work_dir, max_pages=None, name=None):
    path = Path(path).resolve()
    kind = detect_kind(path)
    if kind == "pdf":
        model = ingest_pdf(path, work_dir, max_pages=max_pages)
    elif kind == "config":
        model = ingest_config(path)
    elif kind in ("log", "code"):
        model = ingest_lines(path, kind)
    elif kind == "table":
        model = ingest_table(path)
    elif kind == "docx":
        model = ingest_docx(path)
    else:
        model = ingest_text(path)
    if name:
        model["source"]["name"] = name
    model["schema_version"] = SCHEMA_VERSION
    model["tool"] = "materials.py"
    return model


# ---------------------------------------------------------------- 发现材料

CASE_KEYS = ("materials", "input_files", "inputFiles", "files", "attachments",
             "documents", "datasets", "resources", "data", "configs",
             "logs", "code", "corpus", "supplementary", "supplements")


def _iter_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_strings(v)


def _looks_like_path(s):
    if not s or len(s) > 500:
        return False
    if re.match(r"^[a-z]+://", s, re.I):
        return True
    ext = Path(s).suffix.lower()
    if ext in SUPPORTED_EXTS:
        return True
    # 带目录分隔符且末尾有扩展名的相对/绝对路径
    if ("/" in s or "\\" in s) and ext:
        return True
    return False


def discover_materials(case, input_dir):
    """返回 (paths, missing, urls, notes)。"""
    input_dir = Path(input_dir).resolve()
    paths, missing, urls, notes = [], [], [], []
    seen = set()

    def add_path(p):
        try:
            rp = Path(p).resolve()
        except Exception:
            return
        if rp.is_file() and rp.suffix.lower() in SUPPORTED_EXTS:
            if rp not in seen:
                seen.add(rp)
                paths.append(rp)
        elif str(rp) not in seen:
            seen.add(str(rp))
            missing.append(str(p))

    # 1) case.json 声明的材料
    for key in CASE_KEYS:
        if key not in (case or {}):
            continue
        for s in _iter_strings(case.get(key)):
            if not _looks_like_path(s):
                continue
            if re.match(r"^[a-z]+://", s, re.I):
                urls.append(s)
                continue
            p = Path(s)
            candidates = []
            if p.is_absolute():
                candidates.append(p)
            else:
                candidates += [input_dir / p, Path(case.get("_path", input_dir)).parent / p]
            # 递归按文件名兜底
            candidates.append(None)
            hit = None
            for c in candidates:
                if c is None:
                    for f in input_dir.rglob(p.name):
                        if f.is_file():
                            hit = f
                            break
                elif c.is_file():
                    hit = c
                if hit:
                    break
            if hit:
                add_path(hit)
            else:
                missing.append(s)

    # 2) 扫描 input 目录（排除 case/task 与隐藏目录）
    for f in sorted(input_dir.rglob("*")):
        if not f.is_file():
            continue
        if f.name in SKIP_NAMES:
            continue
        if any(part.startswith(".") for part in f.parts):
            continue
        if f.parent.name in ("output", "work", "__pycache__"):
            continue
        if f.suffix.lower() == ".json" and _looks_like_case_or_result(f):
            continue
        if f.suffix.lower() in SUPPORTED_EXTS:
            add_path(f)

    notes.append("共发现 %d 个材料文件" % len(paths))
    if missing:
        notes.append("声明但未找到的材料：%s" % missing[:10])
    if urls:
        notes.append("材料含 URL（本 Skill 不联网，未下载）：%s" % urls[:10])
    return paths, missing, urls, notes


def write_material(model, work_dir):
    outdir = Path(work_dir) / "materials"
    outdir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w.\-]+", "_", Path(model["source"]["name"]).stem)[:80]
    target = outdir / (stem + ".material.json")
    i = 2
    while target.exists():
        target = outdir / ("%s-%d.material.json" % (stem, i))
        i += 1
    with open(target, "w", encoding="utf-8") as f:
        json.dump(model, f, ensure_ascii=False, indent=1)
    return target


def load_material(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser(description="摄取单个材料文件")
    ap.add_argument("input")
    ap.add_argument("--work", required=True)
    ap.add_argument("--max-pages", type=int, default=0)
    args = ap.parse_args()
    model = ingest_one(args.input, args.work,
                       max_pages=args.max_pages or None)
    target = write_material(model, args.work)
    print(json.dumps({"ok": True, "output": str(target),
                      "kind": model["source"]["kind"],
                      "units": len(model["units"]),
                      "chars": model["source"]["chars"],
                      "warnings": model["warnings"]},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
