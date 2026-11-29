#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一语料构建：把 JATS JSON/XML 或 PDF 论文转成带稳定段落 ID 的语料索引。

对应题面「输入修订」的真实案例形态：
- corpus-manifest.json：各论文 DOI / 作者 / 来源哈希 / 许可证
- material.json：两篇正文段落的汇总索引
- primary-material.json / secondary-material.json：两篇论文正文
- 可能还有 secondary-publisher.xml（供线性化公式核对）
位置一律用组织方 JATS 段落 ID（paragraph_id），不是 PDF 页码；
材料中没有 PDF 页码时，不得声称页码。

兼容 PDF 材料：用 pdf_structure.py 解析出带 block id 的段落索引。

输出（--work 目录）：
- corpus.json：论文清单 + 每篇段落索引 + 统计
- paragraphs.jsonl：全量段落（source_id, paragraph_id, section, text），供证据回查
- corpus_brief.md：给 Agent 的语料简报与抽取指引

用法：
  python build_corpus.py --input /input --work /app/work
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# 材料文件名模式（大小写不敏感）
MANIFEST_PATTERNS = ("corpus-manifest", "manifest")
MATERIAL_INDEX_PATTERNS = ("material", "materials-index", "paragraph-index")
PRIMARY_PATTERNS = ("primary-material", "primary")
SECONDARY_PATTERNS = ("secondary-material", "secondary")

# 段落类记录中的文本键 / ID 键 / 章节键（JSON 形态启发式）
TEXT_KEYS = ("text", "content", "value", "#text", "paragraph_text", "p_text", "body")
ID_KEYS = ("paragraph_id", "para_id", "p_id", "pid", "ref_id", "xml_id", "id")
SECTION_KEYS = ("section", "section_title", "sec", "sec_title", "heading", "label")
TITLE_KEYS = ("title", "section_title", "sec_title", "heading", "label")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return json.load(f)


def norm_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


def _pick(obj, keys):
    """在 dict 的多个候选键中取第一个非空值。"""
    if not isinstance(obj, dict):
        return None
    for k in keys:
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _coerce_authors(raw):
    """把 authors 归一为字符串列表；dict 取 name，其余转 str；空则 None。"""
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return None
    out = []
    for a in raw:
        if a is None:
            continue
        out.append(a.get("name") if isinstance(a, dict) else str(a))
    return out or None


def _looks_like_paragraph(obj):
    """判断一个 dict 是否像段落记录：有文本键，且不是纯元数据对象。"""
    if not isinstance(obj, dict):
        return False
    text = _pick(obj, TEXT_KEYS)
    if not text or len(norm_ws(text)) < 2:
        return False
    # 排除明显是“题注/作者/键值对”的对象
    if set(obj.keys()) & {"nodes", "edges", "queries", "authors", "references"} \
            and not (set(obj.keys()) & set(ID_KEYS)):
        return False
    return True


def iter_paragraph_records(obj, section="", out=None, seen_ids=None, depth=0):
    """递归遍历 JATS 风格 JSON，产出 {paragraph_id, section, text} 记录。

    - 遇到带 title 的容器 dict/list 时更新 section 上下文
    - 段落记录 = 同时有文本键与 ID 键的 dict；ID 缺失时按顺序生成稳定编号
    """
    if out is None:
        out = []
        seen_ids = {}
    if depth > 10:
        return out
    if isinstance(obj, list):
        for item in obj:
            iter_paragraph_records(item, section, out, seen_ids, depth + 1)
        return out
    if not isinstance(obj, dict):
        return out
    # 更新 section 上下文
    title = _pick(obj, TITLE_KEYS)
    if title and len(title) < 120:
        section = title
    if _looks_like_paragraph(obj):
        text = norm_ws(_pick(obj, TEXT_KEYS))
        pid = _pick(obj, ID_KEYS)
        if pid is None:
            pid = "para-%04d" % (len(out) + 1)
        # 去重：同 id 重复出现时加后缀，保证稳定
        if pid in seen_ids:
            seen_ids[pid] += 1
            pid = "%s-%d" % (pid, seen_ids[pid])
        else:
            seen_ids[pid] = 0
        out.append({"paragraph_id": pid, "section": section, "text": text})
        # 不再深入该记录的其余嵌套，避免把元数据当段落
        return out
    for value in obj.values():
        iter_paragraph_records(value, section, out, seen_ids, depth + 1)
    return out


def extract_paragraphs_from_json(path):
    """从 JSON 论文文件抽取段落。找不到段落时返回空列表并记录原因。"""
    try:
        obj = load_json(path)
    except Exception as exc:
        return [], ["JSON 解析失败：%s" % exc]
    records = iter_paragraph_records(obj)
    if not records:
        return [], ["未发现段落记录（缺少文本/ID 键）；请核对材料结构"]
    return records, []


def extract_paragraphs_from_xml(path):
    """从 JATS XML 抽取段落：<p> 元素的 id 属性为段落 ID，节标题来自祖先 <sec>/<title>。"""
    import xml.etree.ElementTree as ET
    records = []
    warnings = []
    try:
        tree = ET.parse(path)
    except Exception as exc:
        return [], ["XML 解析失败：%s" % exc]
    root = tree.getroot()

    def local(tag):
        return tag.rsplit("}", 1)[-1]

    # 用父链携带节标题
    def walk(el, sec_title):
        for child in el:
            tag = local(child.tag)
            cur = sec_title
            if tag == "sec":
                t = child.find("title")
                if t is not None and (t.text or "").strip():
                    cur = t.text.strip()
                walk(child, cur)
            elif tag in ("p", "abstract"):
                text = "".join(child.itertext())
                text = norm_ws(text)
                if len(text) >= 2:
                    pid = child.get("id") or "xpara-%04d" % (len(records) + 1)
                    records.append({"paragraph_id": pid, "section": cur, "text": text})
                if tag == "abstract":
                    walk(child, cur)
            else:
                walk(child, cur)
    walk(root, "")
    if not records:
        return [], ["未在 XML 中发现 <p> 段落"]
    return records, warnings


def extract_paragraphs_from_pdf(path, work_dir):
    """PDF 材料：用 pdf_structure.py 解析，正文块 + 表格文本作为段落。

    段落 ID 使用解析器的 block id（p{页}-b{序号}），section 为最近章节标题。
    PDF 的块 ID 是“解析器自建 ID”，在 uncertainty 中如实说明。
    """
    try:
        import pdf_structure
    except Exception as exc:
        return [], ["PDF 解析模块不可用（%s）；PDF 材料降级跳过，不伪造正文" % exc]
    parses_dir = Path(work_dir) / "parses"
    try:
        doc, paths = pdf_structure.parse_one(str(path), str(parses_dir),
                                             ocr_mode="auto", max_pages=None)
    except Exception as exc:
        return [], ["PDF 解析失败（%s）；该材料降级跳过，不伪造正文" % exc]
    records = []
    warnings = list(doc.get("warnings") or [])
    section_blocks = {s.get("block_id"): s.get("title", "")
                      for s in doc.get("document", {}).get("sections", [])}
    current = ""
    for pg in doc.get("pages", []):
        for b in pg.get("blocks", []):
            if b.get("type") == "heading":
                current = norm_ws(b.get("text"))
                continue
            if b.get("id") in section_blocks:
                current = section_blocks[b["id"]]
            text = norm_ws(b.get("text"))
            if len(text) >= 2:
                records.append({"paragraph_id": b.get("id"),
                                "section": current, "text": text})
    if not records:
        warnings.append("PDF 未提取到可排序正文块")
    return records, warnings


def discover_material_files(input_dir):
    """按文件名模式发现材料文件，返回 {类别: [路径]}。"""
    found = {"manifest": [], "index": [], "primary": [], "secondary": [],
             "xml": [], "pdf": [], "other_json": []}
    base = Path(input_dir)
    for p in sorted(base.iterdir()):
        if p.is_dir() or p.name.startswith("."):
            continue
        low = p.name.lower()
        if low.endswith(".pdf"):
            found["pdf"].append(p)
        elif low.endswith(".xml"):
            found["xml"].append(p)
        elif low.endswith(".json"):
            if any(k in low for k in MANIFEST_PATTERNS):
                found["manifest"].append(p)
            elif any(k in low for k in PRIMARY_PATTERNS):
                found["primary"].append(p)
            elif any(k in low for k in SECONDARY_PATTERNS):
                found["secondary"].append(p)
            elif any(k in low for k in MATERIAL_INDEX_PATTERNS):
                found["index"].append(p)
            elif low not in ("case.json", "config.json"):
                found["other_json"].append(p)
    return found


def parse_manifest(path):
    """解析 corpus-manifest.json，返回论文元数据列表（尽力而为，缺失留 None）。"""
    try:
        obj = load_json(path)
    except Exception:
        return [], ["manifest 解析失败"]
    papers = obj.get("papers") if isinstance(obj, dict) else None
    if papers is None and isinstance(obj, list):
        papers = obj
    if papers is None:
        return [], ["manifest 中没有 papers 列表"]
    entries = []
    for i, p in enumerate(papers):
        if not isinstance(p, dict):
            continue
        entry = {
            "source_id": _pick(p, ("source_id", "paper_id", "doc_id", "id")),
            "doi": _pick(p, ("doi", "DOI")),
            "title": _pick(p, ("title", "article_title")),
            "authors": _coerce_authors(p.get("authors")),
            "license": _pick(p, ("license", "licence", "copyright")),
            "sha256": _pick(p, ("sha256", "hash", "source_hash", "file_sha256")),
            "file": _pick(p, ("file", "material_file", "filename")),
        }
        entries.append(entry)
    return entries, []


def build_corpus(input_dir, work_dir):
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    found = discover_material_files(input_dir)
    warnings = []
    papers = []
    manifest = []
    if found["manifest"]:
        manifest, mw = parse_manifest(found["manifest"][0])
        warnings.extend(mw)

    # 论文-材料文件配对
    paper_files = []
    for entry in manifest:
        path = None
        if entry.get("file"):
            cand = Path(input_dir) / entry["file"]
            if cand.exists():
                path = cand
        paper_files.append({"meta": entry, "path": path})
    primaries = found["primary"]
    secondaries = found["secondary"]
    # manifest 顺序对齐 primary/secondary
    for i, pf in enumerate(paper_files):
        if pf["path"] is None:
            pool = primaries if i == 0 else secondaries
            if pool:
                pf["path"] = pool.pop(0)
    used = {str(pf["path"]) for pf in paper_files if pf["path"]}
    for p in primaries + secondaries:
        if str(p) not in used:
            paper_files.append({"meta": {}, "path": p})
    for p in found["xml"]:
        # XML 一般属于 secondary 论文（供公式核对），单独成篇会重复；
        # 若已有 secondary 文本材料则只记录为核对文件
        if not secondaries:
            paper_files.append({"meta": {}, "path": p})
    for p in found["pdf"]:
        paper_files.append({"meta": {}, "path": p})
    # 回退：没有按命名识别的材料时，把输入目录里其余 JSON 当作论文材料（排除 case.json/config.json）
    if not paper_files:
        for p in found["other_json"]:
            paper_files.append({"meta": {}, "path": p})

    if not paper_files:
        return None, ["未发现论文材料（corpus-manifest / primary-material / "
                      "secondary-material / PDF 均未找到）"]

    sha_seen = {}
    for i, pf in enumerate(paper_files):
        path = pf["path"]
        meta = pf["meta"]
        source_id = meta.get("source_id") or path.stem
        source_id = re.sub(r"[^A-Za-z0-9_-]", "_", source_id) or ("paper-%d" % (i + 1))
        if source_id in [p["source_id"] for p in papers]:
            source_id = "%s-%d" % (source_id, i + 1)
        paper = {
            "source_id": source_id,
            "kind": None, "file": path.name, "path": str(path),
            "sha256": sha256_file(path),
            "doi": meta.get("doi"), "title": meta.get("title"),
            "authors": meta.get("authors"), "license": meta.get("license"),
            "paragraphs": [], "stats": {},
        }
        pw = []
        try:
            if path.suffix.lower() == ".pdf":
                paper["kind"] = "pdf"
                records, pw = extract_paragraphs_from_pdf(str(path), work_dir)
            elif path.suffix.lower() == ".xml":
                paper["kind"] = "jats-xml"
                records, pw = extract_paragraphs_from_xml(str(path))
            else:
                paper["kind"] = "jats-json"
                records, pw = extract_paragraphs_from_json(str(path))
        except Exception as exc:
            records, pw = [], ["材料解析异常（%s）；该篇降级为空段落，不伪造正文" % exc]
        paper["paragraphs"] = records
        paper["stats"] = {
            "paragraphs": len(records),
            "chars": sum(len(r["text"]) for r in records),
            "with_section": sum(1 for r in records if r["section"]),
        }
        warnings.extend("%s：%s" % (path.name, w) for w in pw)
        # 同源材料检测（同哈希 = 同一内容两种格式/两份副本，不构成跨篇证据）
        if paper["sha256"] in sha_seen:
            warnings.append("材料 %s 与 %s 的 SHA-256 相同：同一内容的多份副本"
                            "不构成跨篇证据" % (path.name, sha_seen[paper["sha256"]]))
        sha_seen[paper["sha256"]] = path.name
        papers.append(paper)

    if found["index"]:
        # material.json 是汇总索引，仅用于核对段落数与补充遗漏段落
        try:
            idx_obj = load_json(found["index"][0])
            idx_records = iter_paragraph_records(idx_obj)
            warnings.append("material.json 索引发现 %d 条段落记录（与论文正文文件核对，"
                            "以正文文件为准）" % len(idx_records))
        except Exception as exc:
            warnings.append("material.json 解析失败：%s" % exc)

    corpus = {
        "corpus_id": hashlib.sha256(
            "|".join(p["sha256"] for p in papers).encode()).hexdigest()[:16],
        "papers": papers,
        "warnings": warnings,
    }
    with open(work_dir / "corpus.json", "w", encoding="utf-8") as f:
        json.dump(corpus, f, ensure_ascii=False, indent=1)
    with open(work_dir / "paragraphs.jsonl", "w", encoding="utf-8") as f:
        for p in papers:
            for r in p["paragraphs"]:
                f.write(json.dumps({
                    "source_id": p["source_id"], "paragraph_id": r["paragraph_id"],
                    "section": r["section"], "text": r["text"],
                }, ensure_ascii=False) + "\n")
    write_brief(work_dir / "corpus_brief.md", corpus)
    return corpus, warnings


def write_brief(path, corpus):
    lines = ["# 语料简报（知识图谱构建）", ""]
    lines.append("## 论文清单")
    for i, p in enumerate(corpus["papers"]):
        lines.append("")
        lines.append("### 论文 %d：source_id=`%s`（%s）" % (i + 1, p["source_id"], p["kind"]))
        lines.append("- 文件：`%s`（SHA-256 前 12 位 `%s`）" % (p["file"], p["sha256"][:12]))
        if p.get("doi"):
            lines.append("- DOI：%s" % p["doi"])
        if p.get("title"):
            lines.append("- 标题：%s" % p["title"])
        authors = _coerce_authors(p.get("authors"))
        if authors:
            lines.append("- 作者：%s" % ", ".join(authors))
        st = p["stats"]
        lines.append("- 段落：%d 段，共 %d 字符，%d 段带章节信息"
                     % (st["paragraphs"], st["chars"], st["with_section"]))
        if p["kind"] == "pdf":
            lines.append("- 注意：PDF 材料的段落 ID 是解析器自建 block id（`p{页}-b{序号}`），"
                         "不是原 PDF 页码；引用时只用 `paragraph_id`，不得声称原 PDF 页码。")
    if corpus["warnings"]:
        lines.append("")
        lines.append("## 语料警告")
        for w in corpus["warnings"]:
            lines.append("- %s" % w)
    lines.append("")
    lines.append("## 检索方式（不要整份读入上下文）")
    lines.append("```bash")
    lines.append("python3 %s --graph <result.json> --corpus %s --grep-paragraphs \"关键词\" --limit 8"
                 % (HERE / "graph_query.py", path.parent / "corpus.json"))
    lines.append("```")
    lines.append("")
    lines.append("## 抽取要求（详见 SKILL.md 与 references/entity-relation-schema.md）")
    lines.append("1. 实体必须真实出现在段落中，禁止常识补全；每个节点带 "
                 "source_id + paragraph_id + quote。")
    lines.append("2. 关系必须有直接证据，注明 direction 与 condition；"
                 "共现/综述转述/推测不得写成直接证据（用 evidence_kind 区分）。")
    lines.append("3. 跨论文对齐：只有正向身份证据才合并；同名不同对象记入 not_merged；"
                 "不跨篇合成数值结论。")
    lines.append("4. quote 必须从段落原文逐字复制（validate 会回查）。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="统一语料构建：JATS/PDF → corpus.json")
    ap.add_argument("--input", default="/input", help="输入目录（默认 /input）")
    ap.add_argument("--work", default="/app/work", help="工作目录（默认 /app/work）")
    args = ap.parse_args()
    corpus, warnings = build_corpus(args.input, args.work)
    if corpus is None:
        print(json.dumps({"ok": False, "errors": warnings}, ensure_ascii=False))
        return 1
    print(json.dumps({
        "ok": True,
        "papers": [{ "source_id": p["source_id"], "kind": p["kind"],
                     "paragraphs": p["stats"]["paragraphs"] } for p in corpus["papers"]],
        "warnings": warnings,
        "corpus": str(Path(args.work) / "corpus.json"),
        "brief": str(Path(args.work) / "corpus_brief.md"),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
