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
import html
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


# 章节标题的常见词（用于识别 PDF/纯文本里“标题与正文粘在同一段”的情况）
_SECTION_WORDS = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(abstract|summary|introduction|background|"
    r"related\s+work|literature\s+review|materials?\s+and\s+methods?|"
    r"data\s+and\s+methods?|methods?|methodology|approach|"
    r"experimental\s+(?:setup|design|procedures?)|results?|main\s+results?|"
    r"findings|experiments?|evaluation|benchmarks?|discussions?|conclusions?|"
    r"limitations?|references?|bibliography|acknowledg(?:e)?ments?|appendix|"
    r"appendices|supplementary(?:\s+.*)?|摘要|引言|前言|背景|相关工作|文献综述|"
    r"方法|材料与方法|实验方法|结果|实验|评估|讨论|结论|参考文献|致谢|附录)\s*$",
    re.I)
_NUMBERED_HEADING = re.compile(r"^\d+(?:\.\d+)*\.?\s+\S")
_UPPER_HEADING = re.compile(r"^[A-Z][A-Z0-9 \-&/,:()]{2,70}$")


def _looks_like_heading_line(line):
    """判断一行是否是独立章节标题。

    只用于把“标题与正文粘在同一段”的纯文本/PDF 文本重新切开；判断保守：
    长度、词数、句末标点、数字开头后的标题主体大小写都要满足。
    """
    s = (line or "").strip()
    if not s or len(s) > 90 or len(s.split()) > 12:
        return False
    if s.startswith(("#", "\\", "|", "```", "$$", "[")):
        return False
    if s.endswith((".", "。", ";", "；", ":", "：", "!", "！", "?", "？", ",")):
        return False
    if _SECTION_WORDS.match(s):
        return True
    if _NUMBERED_HEADING.match(s):
        rest = _NUMBERED_HEADING.sub("", s, count=1).strip()
        # 标题主体必须以大写字母或中文开头；避免把“3.5 days ...”当标题
        if rest and (rest[0].isupper() or CJK_RE.match(rest[0])) \
                and len(rest.split()) <= 10:
            return True
    if _UPPER_HEADING.match(s) and re.search(r"[A-Z]{3,}", s):
        return True
    return False


def _split_glued_headings(raw):
    """在疑似标题行后补空行，让后续按空行切段时标题独立成段。

    只增加空行，不改动任何文本内容；标题识别失败时退化为原文本。
    """
    out = []
    for line in raw.splitlines():
        out.append(line)
        if _looks_like_heading_line(line):
            out.append("")
    return "\n".join(out)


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
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        raw = f.read()
    raw = raw.lstrip("\ufeff")
    # 纯文本/PDF 转文本常见“标题与正文粘在同一段”；先补空行让标题独立。
    # .tex 的标题由 \section 处理，不做该预处理。
    if path.suffix.lower() != ".tex":
        raw = _split_glued_headings(raw)
    paras = []
    idx = 0
    in_refs = False
    ref_titles = {"references", "reference", "bibliography", "works cited",
                  "参考文献", "文献", "参考资料"}
    for chunk in re.split(r"\n\s*\n", raw):
        chunk = chunk.strip("\n")
        if not chunk.strip():
            continue
        idx += 1
        kind = "body"
        text = chunk
        prefix = ""
        first = chunk.lstrip()
        lines = [ln for ln in chunk.splitlines() if ln.strip()]
        if first.startswith(("#", "##", "###", "####")):
            kind = "heading"
            m = re.match(r"^(#+)\s*", first)
            prefix = m.group(1) if m else "#"
            text = re.sub(r"^#+\s*", "", first, count=1).strip()
        elif path.suffix.lower() == ".tex":
            if first.startswith(r"\section") or first.startswith(r"\subsection"):
                kind = "heading"
                m = re.match(r"\\\w+\{(.+)\}", first)
                text = m.group(1) if m else first
            elif first.startswith((r"\begin{equation", r"\begin{align",
                                   r"\[", "$$")):
                kind = "equation"
            elif first.startswith((r"\begin{table", r"\begin{tabular",
                                   r"\begin{longtable")):
                kind = "table"
            elif first.startswith(r"\begin{figure"):
                kind = "other"
        else:
            # Markdown/纯文本：代码块、公式、表格、参考文献块原样保留
            if first.startswith("```"):
                kind = "other"
            elif first.startswith("$$") or first.startswith(r"\["):
                kind = "equation"
            elif len(lines) >= 2 and lines[0].lstrip().startswith("|") and \
                    sum(1 for ln in lines if "|" in ln) >= 2:
                kind = "table"
            elif re.match(r"^\s*\[\d+\]\s+[A-Z]", first):
                kind = "reference"
        if kind == "heading":
            title = re.sub(r"\s+", " ", text).strip().lower()
            in_refs = title in ref_titles
        elif in_refs and kind in ("body", "reference"):
            kind = "reference"
        sentences = split_sentences(text) if kind in ("body", "heading") else []
        # 表格/公式/参考文献/代码块保留原始换行与缩进，确保原样输出；
        # 正文与标题才做空白归一化，便于逐句润色。
        para_text = norm_ws(text) if kind in ("body", "heading") else text.strip("\n")
        para = {"index": idx, "kind": kind, "text": para_text,
                "sentences": [{"index": j + 1, "text": s}
                              for j, s in enumerate(sentences)]}
        if prefix:
            # 保留 Markdown 标题层级，供 revised_text 还原可编辑结构
            para["prefix"] = prefix
        paras.append(para)
    return paras


# ---------------------------------------------------------------- DOCX

def _docx_paragraphs(path):
    """用标准库读 docx：zip 内 word/document.xml 的段落文本。

    同时提取普通文本 <w:t> 与 Office Math 文本 <m:t>，否则公式变量（如
    $K$-wise 中的 K）会在润色稿里丢失；换行/制表符转为空格，XML 实体反转义。
    """
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    table_spans = [(m.start(), m.end())
                   for m in re.finditer(r"<w:tbl\b.*?</w:tbl>", xml, re.S)]
    paras = []
    for pm in re.finditer(r"<w:p\b.*?</w:p>", xml, re.S):
        p = pm.group(0)
        in_table = any(s <= pm.start() < e for s, e in table_spans)
        p_clean = re.sub(r"<w:(?:br|cr|tab)\b[^>]*/?>", " ", p)
        texts = []
        for m in re.finditer(r"<(w|m):t(?:\s[^>]*)?>(.*?)</\1:t>", p_clean,
                             re.S):
            texts.append(html.unescape(m.group(2)))
        style = ""
        m = re.search(r"<w:pStyle\s+w:val=\"([^\"]+)\"", p)
        if m:
            style = m.group(1)
        text = "".join(texts)
        if text.strip():
            paras.append({"style": style, "text": text,
                          "in_table": in_table})
    return paras


def ingest_docx(path):
    paras_out = []
    idx = 0
    in_refs = False
    ref_titles = {"references", "reference", "bibliography", "works cited",
                  "参考文献", "文献", "参考资料"}
    for p in _docx_paragraphs(path):
        idx += 1
        kind = "body"
        if p.get("in_table"):
            kind = "table"
        elif re.search(r"heading|标题|title", p["style"], re.I):
            kind = "heading"
        text = norm_ws(p["text"])
        if kind == "heading":
            in_refs = text.strip().lower() in ref_titles
        elif in_refs and kind == "body":
            kind = "reference"
        sentences = split_sentences(text) if kind in ("body", "heading") else []
        paras_out.append({"index": idx, "kind": kind, "text": text,
                          "sentences": [{"index": j + 1, "text": s}
                                        for j, s in enumerate(sentences)]})
    return paras_out


# ---------------------------------------------------------------- PDF

def ingest_pdf_with_info(path, work_dir):
    """调用 pdf_structure.parse_one，把块映射成段落模型（保留 page/block_id）。

    返回 (paragraphs, info)；info 保留 PDF 解析告警/低文本页，供 uncertainty 使用。
    """
    try:
        import pdf_structure  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("PDF 输入需要 PyMuPDF（pdf_structure.py）；未安装：%s" % exc)
    doc, _paths = pdf_structure.parse_one(str(path), str(work_dir), ocr_mode="auto")
    cov = doc.get("coverage") or {}
    info = {
        "warnings": doc.get("warnings") or [],
        "low_text_pages": (cov.get("low_text_pages")
                           or doc.get("low_text_pages") or []),
        "ocr_pages": (cov.get("ocr_pages")
                      or doc.get("ocr_pages") or []),
    }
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
    return paras, info


def ingest_pdf(path, work_dir):
    """兼容 v1 的简单接口：只返回段落模型。"""
    return ingest_pdf_with_info(path, work_dir)[0]


# ---------------------------------------------------------------- 汇总

def ingest_one(path, work_dir):
    """摄取单个材料文件，返回 doc 模型 dict。"""
    path = Path(path)
    ext = path.suffix.lower()
    pdf_info = None
    if ext in TEXT_EXTS:
        paras = ingest_text(path)
        kind = "md" if ext in (".md", ".markdown") else ext.lstrip(".")
    elif ext in DOCX_EXTS:
        paras = ingest_docx(path)
        kind = "docx"
    elif ext in PDF_EXTS:
        paras, pdf_info = ingest_pdf_with_info(path, work_dir)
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
    if pdf_info:
        doc["pdf_info"] = pdf_info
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
        if p.name in ("case.json", "task.md"):
            return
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


def material_issues(case, input_dir):
    """检查 case.json 声明的材料：缺失或明显不支持的类型。

    返回 {"missing": [...], "unsupported": [...]}；用于 uncertainty 如实说明，
    而不是静默忽略。
    """
    supported = TEXT_EXTS | DOCX_EXTS | PDF_EXTS
    unsupported_exts = {".doc", ".rtf", ".xls", ".xlsx", ".ppt", ".pptx",
                        ".odt", ".html", ".htm", ".epub", ".pages"}
    declared = []

    def walk(v, depth=0):
        if depth > 6:
            return
        if isinstance(v, str):
            declared.append(v)
        elif isinstance(v, list):
            for x in v:
                walk(x, depth + 1)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x, depth + 1)

    walk(case or {})
    missing, unsupported = [], []
    seen = set()
    for s in declared:
        s = s.strip()
        if not s or s.startswith(("http://", "https://")):
            continue
        # 只把“像路径”的字符串当材料声明：不含空白/CJK、长度合理
        if re.search(r"\s", s) or CJK_RE.search(s) or len(s) > 260:
            continue
        if any(ch in s for ch in "*?[]"):
            continue
        p = Path(s)
        ext = p.suffix.lower()
        if ext in supported:
            key = str(p)
            if key in seen:
                continue
            seen.add(key)
            full = p if p.is_absolute() else Path(input_dir) / p
            if not full.exists():
                missing.append(s)
        elif ext in unsupported_exts:
            if s not in unsupported:
                unsupported.append(s)
    return {"missing": missing, "unsupported": unsupported}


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


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        if isinstance(value, str):
            m = re.search(r"\d+", value)
            if m:
                return int(m.group(0))
        return value


def find_paragraph(doc, para_index):
    para_index = _as_int(para_index)
    for p in doc.get("paragraphs", []):
        if p.get("index") == para_index:
            return p
    return None


def find_sentence(doc, para_index, sent_index):
    p = find_paragraph(doc, para_index)
    if not p:
        return None
    sent_index = _as_int(sent_index)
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
