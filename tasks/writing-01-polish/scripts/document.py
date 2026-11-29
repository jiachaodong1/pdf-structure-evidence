#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输入摄取与文档模型：把 txt / md / docx / tex / pdf 材料统一成「段落-句子」结构，
为逐句润色与修改记录提供稳定的位置坐标。

文档模型（写入 <work>/docs/<name>.doc.json）：
{
  "source": {"path": ..., "sha256": ..., "kind": "txt|md|docx|tex|pdf", "chars": N},
  "paragraphs": [
    {"index": 1, "kind": "body|heading|caption|table|reference|equation|other",
     "page": 3, "block_id": "p3-b4",          # 仅 PDF 来源
     "text": "...",
     "sentences": [{"index": 1, "text": "..."}]}
  ],
  "stats": {"paragraphs": N, "sentences": N, "words": N, "language": "en|zh|mixed"}
}

位置坐标：段落 id = "par<n>"，句子 id = "par<n>-s<j>"（PDF 来源额外带 page/block_id）。

依赖：Python 3.8+ 标准库；PDF 路径需要 PyMuPDF（pdf_structure.py，缺失时明确报错）。

用法：
  python3 document.py ingest --input <file> --work <workdir>
  python3 document.py ingest --input <dir>  --work <workdir>   # 目录内全部文本材料
"""

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SCHEMA_VERSION = "1.0"

TEXT_EXTS = {".txt", ".md", ".markdown", ".tex", ".rst"}
DOCX_EXTS = {".docx"}
PDF_EXTS = {".pdf"}

# 句子切分时不开分的缩写（英文）
ABBREV = {
    "e.g.", "i.e.", "et al.", "etc.", "vs.", "cf.", "fig.", "figs.", "tab.",
    "eq.", "eqs.", "ref.", "refs.", "no.", "nos.", "vol.", "pp.", "p.",
    "dr.", "prof.", "mr.", "mrs.", "ms.", "st.", "approx.", "inc.", "ltd.",
    "al.", "ca.", "vs", "esp.", "sp.", "spp.", "suppl.", "sect.", "sec.",
}
TITLE_ABBREV = {"Mr", "Mrs", "Ms", "Dr", "Prof", "St", "Fig", "Eq", "Tab",
                "Ref", "No", "Vol", "Sec", "Sect", "Suppl", "Spp", "Sp"}

CJK_RE = re.compile(r"[一-鿿㐀-䶿]")
SENT_SPLIT_EN = re.compile(r"(?<=[.!?])\s+(?=[\"'“]?[A-Z0-9(])")
SENT_SPLIT_ZH = re.compile(r"(?<=[。！？])")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_ws(text):
    """把换行/连续空白压成单个空格，方便检索与比对。"""
    return re.sub(r"\s+", " ", text or "").strip()


def detect_language(text):
    cjk = len(CJK_RE.findall(text))
    alpha = len(re.findall(r"[A-Za-z]", text))
    total = cjk + alpha
    if total == 0:
        return "unknown"
    if cjk / total >= 0.4 and alpha / total >= 0.25:
        return "mixed"
    return "zh" if cjk > alpha else "en"


def split_sentences(text):
    """把一段文本切成句子（英文缩写防误切；中文按句末标点）。"""
    text = norm_ws(text)
    if not text:
        return []
    if detect_language(text) in ("zh", "mixed"):
        raw = SENT_SPLIT_ZH.split(text)
    else:
        raw = _split_en(text)
    out = [s.strip() for s in raw if s.strip()]
    return out


def _split_en(text):
    """英文切句：先保护缩写中的句点，再按句末标点切分。"""
    protected = []
    def _protect(m):
        protected.append(m.group(0))
        return "\x00%d\x00" % (len(protected) - 1)
    # 保护 e.g. / i.e. / et al. / Fig. 2 等
    text = re.sub(r"\b(?:[A-Za-z]\.){2,}(?=\s)", _protect, text)
    text = re.sub(r"\bet\s+al\.(?=\s)", _protect, text)
    text = re.sub(r"\b(?:Fig|Figs|Tab|Eq|Ref|Sec|Suppl|No|Vol|pp|p)\.\s*\d+",
                  _protect, text)
    parts = SENT_SPLIT_EN.split(text)
    out = []
    for p in parts:
        out.append(re.sub(r"\x00\d+\x00",
                          lambda m: protected[int(m.group(0)[1:-1])], p))
    return out


# ---------------------------------------------------------------- 纯文本

def ingest_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        raw = f.read()
    paras = []
    idx = 0
    for chunk in re.split(r"\n\s*\n", raw):
        chunk = chunk.strip("\n")
        if not chunk.strip():
            continue
        idx += 1
        kind = "body"
        text = chunk
        first = chunk.lstrip()
        if first.startswith(("#", "##", "###", "####")):
            kind = "heading"
            text = re.sub(r"^#+\s*", "", first, count=1).strip()
        elif path.suffix.lower() == ".tex":
            if first.startswith(r"\section") or first.startswith(r"\subsection"):
                kind = "heading"
                m = re.match(r"\\\w+\{(.+)\}", first)
                text = m.group(1) if m else first
            elif first.startswith(r"\begin{equation") or first.startswith("$$"):
                kind = "equation"
        sentences = split_sentences(text) if kind in ("body", "heading") else []
        paras.append({"index": idx, "kind": kind, "text": norm_ws(text),
                      "sentences": [{"index": j + 1, "text": s}
                                    for j, s in enumerate(sentences)]})
    return paras


# ---------------------------------------------------------------- DOCX

def _docx_paragraphs(path):
    """用标准库读 docx：zip 内 word/document.xml 的 <w:p> 与 <w:t>。"""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    paras = []
    for p in re.findall(r"<w:p\b.*?</w:p>", xml, re.S):
        texts = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", p, re.S)
        style = ""
        m = re.search(r"<w:pStyle\s+w:val=\"([^\"]+)\"", p)
        if m:
            style = m.group(1)
        text = "".join(texts)
        if text.strip():
            paras.append({"style": style, "text": text})
    return paras


def ingest_docx(path):
    paras_out = []
    idx = 0
    for p in _docx_paragraphs(path):
        idx += 1
        kind = "body"
        if re.search(r"heading|标题|title", p["style"], re.I):
            kind = "heading"
        text = norm_ws(p["text"])
        sentences = split_sentences(text) if kind in ("body", "heading") else []
        paras_out.append({"index": idx, "kind": kind, "text": text,
                          "sentences": [{"index": j + 1, "text": s}
                                        for j, s in enumerate(sentences)]})
    return paras_out


# ---------------------------------------------------------------- PDF

def ingest_pdf(path, work_dir):
    """调用 pdf_structure.parse_one，把块映射成段落模型（保留 page/block_id）。"""
    try:
        import pdf_structure  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("PDF 输入需要 PyMuPDF（pdf_structure.py）；未安装：%s" % exc)
    doc, _paths = pdf_structure.parse_one(str(path), str(work_dir), ocr_mode="auto")
    paras = []
    idx = 0
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            btype = b.get("type") or "other"
            kind = {"heading": "heading", "body": "body", "caption": "caption",
                    "reference": "reference", "formula": "equation",
                    "table": "table"}.get(btype, "other")
            text = norm_ws(b.get("text") or "")
            if not text:
                continue
            idx += 1
            sentences = (split_sentences(text)
                         if kind in ("body", "heading", "caption") else [])
            paras.append({
                "index": idx, "kind": kind,
                "page": pg.get("page"), "block_id": b.get("id"),
                "bbox": b.get("bbox"), "text": text,
                "sentences": [{"index": j + 1, "text": s}
                              for j, s in enumerate(sentences)],
            })
    return paras


# ---------------------------------------------------------------- 汇总

def ingest_one(path, work_dir):
    """摄取单个材料文件，返回 doc 模型 dict。"""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in TEXT_EXTS:
        paras = ingest_text(path)
        kind = "md" if ext in (".md", ".markdown") else ext.lstrip(".")
    elif ext in DOCX_EXTS:
        paras = ingest_docx(path)
        kind = "docx"
    elif ext in PDF_EXTS:
        paras = ingest_pdf(path, work_dir)
        kind = "pdf"
    else:
        raise ValueError("不支持的文件类型：%s（支持 %s）"
                         % (ext, sorted(TEXT_EXTS | DOCX_EXTS | PDF_EXTS)))
    text_all = "\n".join(p["text"] for p in paras)
    doc = {
        "schema": SCHEMA_VERSION,
        "source": {"path": str(path), "sha256": sha256_of(path),
                   "kind": kind, "chars": len(text_all)},
        "paragraphs": paras,
        "stats": {
            "paragraphs": len(paras),
            "sentences": sum(len(p["sentences"]) for p in paras),
            "words": len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", text_all)),
            "language": detect_language(text_all),
        },
    }
    return doc


def discover_materials(case, input_dir):
    """优先 case.json 声明；否则扫描输入目录的文本材料。"""
    found = []
    case = case or {}

    def add(val):
        if not isinstance(val, str):
            return
        p = Path(val)
        if not p.is_absolute():
            p = Path(input_dir) / p
        if p.exists() and p.is_file() and p.suffix.lower() in (
                TEXT_EXTS | DOCX_EXTS | PDF_EXTS):
            found.append(p)

    def walk(v, depth=0):
        if depth > 6:
            return
        if isinstance(v, str):
            add(v)
        elif isinstance(v, list):
            for x in v:
                walk(x, depth + 1)
        elif isinstance(v, dict):
            for k, x in v.items():
                if isinstance(x, (dict, list)) or isinstance(x, str):
                    walk(x, depth + 1)

    walk(case)
    if not found:
        for p in sorted(Path(input_dir).iterdir()):
            if p.is_file() and p.suffix.lower() in (TEXT_EXTS | DOCX_EXTS | PDF_EXTS):
                if p.name in ("case.json", "task.md"):
                    continue
                found.append(p)
    out, seen = [], set()
    for p in found:
        key = str(p.resolve())
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def load_docs(work_dir):
    """读取 work 目录下全部 *.doc.json。"""
    docs = []
    for p in sorted(Path(work_dir).rglob("*.doc.json")):
        try:
            with open(p, encoding="utf-8") as f:
                docs.append(json.load(f))
        except Exception:
            continue
    return docs


def find_paragraph(doc, para_index):
    for p in doc.get("paragraphs", []):
        if p.get("index") == para_index:
            return p
    return None


def find_sentence(doc, para_index, sent_index):
    p = find_paragraph(doc, para_index)
    if not p:
        return None
    for s in p.get("sentences", []):
        if s.get("index") == sent_index:
            return s
    return None


def full_text(docs, with_positions=False):
    """按文档顺序拼接全文；with_positions 时返回带坐标的段落列表。"""
    if with_positions:
        return [{"file": Path(d["source"]["path"]).name,
                 "paragraph": p["index"], "kind": p["kind"],
                 "text": p["text"]}
                for d in docs for p in d.get("paragraphs", [])]
    parts = []
    for d in docs:
        parts.append("[%s]\n%s" % (Path(d["source"]["path"]).name,
                                   "\n\n".join(p["text"] for p in d.get("paragraphs", []))))
    return "\n\n".join(parts)


def main():
    ap = argparse.ArgumentParser(description="输入摄取：材料文件 → doc 模型")
    ap.add_argument("command", choices=["ingest", "stats"])
    ap.add_argument("--input", required=True, help="文件或目录")
    ap.add_argument("--work", default="/app/work", help="工作目录（写 docs/）")
    ap.add_argument("--case", default=None, help="case.json（目录模式时声明材料）")
    args = ap.parse_args()

    work_dir = Path(args.work)
    docs_dir = work_dir / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)

    inp = Path(args.input)
    case = None
    if args.case and Path(args.case).exists():
        with open(args.case, encoding="utf-8") as f:
            case = json.load(f)

    if inp.is_dir():
        files = discover_materials(case, inp)
    else:
        files = [inp]

    if args.command == "stats":
        docs = load_docs(work_dir)
        print(json.dumps([{"file": Path(d["source"]["path"]).name,
                           "stats": d.get("stats")} for d in docs],
                         ensure_ascii=False, indent=1))
        return 0

    summary = []
    for f in files:
        try:
            doc = ingest_one(f, work_dir)
            out = docs_dir / (Path(f).stem + Path(f).suffix + ".doc.json")
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
            summary.append({"file": str(f), "doc": str(out),
                            "stats": doc["stats"]})
        except Exception as exc:
            summary.append({"file": str(f), "error": str(exc)})
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
