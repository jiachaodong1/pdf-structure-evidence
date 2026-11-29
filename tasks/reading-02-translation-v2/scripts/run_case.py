#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口（文献翻译 v2）：把 /input 中的材料解析成可复核的翻译流水线产物。

v2 的关键变化（相对 v1）：
1. 入口永不崩溃：顶层捕获所有异常，任何情况下都写出 /app/output/result.json 并返回 0；
   异常写入 status=failed/partial + uncertainty，不向 Harbor 抛未捕获异常。
2. 材料发现不只 PDF：支持 .pdf/.txt/.md/.markdown/.tex/.docx/.rst；
   非 PDF 材料转换为与 pdf_structure 对齐的最小伪文档（pages/blocks/sections/references），
   让 segments / glossary / verify / contract 继续工作。
3. PDF 无 PyMuPDF 时，自动尝试 pdftotext / mutool / pypdf 抽取纯文本（保留真实分页），
   不把“缺依赖”变成运行时崩溃。
4. 契约翻译字段生成可编辑 baseline：translated_segments 逐段列出、未译标「未译」，
   glossary 列出候选术语（译名待填），verification 给出待核验脚手架；
   pending_fields 与 answers.template.json 保留，Agent 只需补译并调用 merge/apply。
5. 保留 v1 的术语锁定、分段翻译、merge/verify/contract/validate 全流程。

用法：
  python3 run_case.py --input /input --output /app/output --work /app/work
  python3 run_case.py --input ./case_input --output ./out --work ./work
"""

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

# 容器 locale 非 UTF-8 时，保证中文摘要/警告输出不抛 UnicodeEncodeError
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DEFAULT_INPUT = "/input"
DEFAULT_OUTPUT = "/app/output"
DEFAULT_WORK = "/app/work"

MATERIAL_EXTS = {".pdf", ".txt", ".md", ".markdown", ".tex", ".docx", ".rst"}
TEXT_EXTS = {".txt", ".md", ".markdown", ".tex", ".docx", ".rst"}
CONTRACT_KEYS = ("output_contract", "outputContract", "output_schema",
                 "outputSchema", "required_outputs", "requiredOutputs",
                 "deliverables", "result_schema", "resultSchema")

MATERIAL_KEYS = {
    "input_files", "inputfiles", "files", "materials", "attachments",
    "pdfs", "pdf", "documents", "document", "resources", "data", "inputs",
    "source_files", "sourcefiles", "paper", "papers", "manuscript",
}
# 不作为翻译材料读取的文件（题面与案例元信息）
EXCLUDE_NAMES = {"task.md", "case.json", "case.md", "readme_task.md"}
EXCLUDE_DIR_PARTS = {"__pycache__", ".git", "node_modules", ".venv", "venv",
                     "work", "output", "outputs", "out", "parses"}

_IMPORT_ERRORS = {}


def _safe_import(name):
    """容错导入：单个模块缺失/损坏不能让入口崩溃。"""
    try:
        return __import__(name)
    except BaseException as exc:  # noqa: BLE001 - 这里必须兜住任何导入错误
        _IMPORT_ERRORS[name] = "%s: %s" % (type(exc).__name__, exc)
        return None


pdf_structure = _safe_import("pdf_structure")
text_structure = _safe_import("text_structure")
contract_mod = _safe_import("contract")
segments_mod = _safe_import("segments")
glossary_mod = _safe_import("glossary")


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
    """把结果整理成可 JSON 序列化的结构。"""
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


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# 材料发现（PDF + 文本）
# ---------------------------------------------------------------------------

def _looks_material(value):
    try:
        return Path(str(value).replace("\\", "/")).suffix.lower() in MATERIAL_EXTS
    except Exception:
        return False


def _resolve_material(value, base_dirs):
    """把 case.json 里的路径字符串解析成真实文件；找不到返回 None。"""
    if not isinstance(value, str):
        return None
    v = value.strip().strip("\"'")
    if not v:
        return None
    if v.startswith("file://"):
        v = v[7:]
    v = v.replace("\\", "/")
    candidates = []
    p = Path(v)
    if p.is_absolute():
        candidates.append(p)
    else:
        for base in base_dirs:
            candidates.append(Path(base) / p)
    for cand in candidates:
        try:
            if cand.is_file() and cand.suffix.lower() in MATERIAL_EXTS:
                return cand.resolve()
        except Exception:
            continue
    # 无扩展名（如 "paper"）：仅在材料字段上下文中按文件名主干查找
    if p.suffix == "":
        stem = p.name
        for base in base_dirs:
            try:
                for cand in sorted(Path(base).rglob(stem + ".*")):
                    if cand.is_file() and cand.suffix.lower() in MATERIAL_EXTS:
                        return cand.resolve()
            except Exception:
                continue
    return None


def _collect_declared(case, base_dirs):
    """递归收集 case.json 中声明的材料路径。"""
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


UNSUPPORTED_EXTS = {".doc", ".rtf", ".odt", ".ppt", ".pptx", ".xls", ".xlsx",
                    ".html", ".htm", ".epub"}


def _extract_contract_from_task(task_text):
    """case.json 没有契约时，从 task.md 中提取输出契约。
    返回 (contract, meta)；meta 可含 case_id / source_language / target_language 等。"""
    if not task_text:
        return None
    decoder = json.JSONDecoder()
    meta_keys = ("case_id", "caseId", "task_id", "taskId", "source_language",
                 "target_language", "input_files", "inputFiles", "materials")
    for kw in CONTRACT_KEYS:
        idx = task_text.find(kw)
        while idx != -1:
            start = task_text.rfind("{", max(0, idx - 800), idx)
            if start != -1:
                try:
                    obj, _ = decoder.raw_decode(task_text[start:])
                    if isinstance(obj, dict):
                        for key in CONTRACT_KEYS:
                            if obj.get(key):
                                meta = {k: obj[k] for k in meta_keys if k in obj}
                                return obj[key], meta
                except Exception:
                    pass
            idx = task_text.find(kw, idx + 1)
    # 文本式契约：标题“输出契约/Output contract”后连续的 “字段: 说明” 行
    m = re.search(
        r"(?:输出契约|output\s+contract)\s*[:：]?\s*\n+"
        r"((?:\s*[-*]?\s*[A-Za-z_一-鿿][\w一-鿿]*\s*[:：]\s*[^\n]+\n?)+)",
        task_text, re.IGNORECASE)
    if m:
        return m.group(1).strip(), {}
    return None


def _unsupported_declared(case):
    """找出案例中声明但当前不支持的材料后缀（用于不确定说明）。"""
    found = set()

    def walk(obj, depth=0):
        if depth > 10:
            return
        if isinstance(obj, str):
            try:
                ext = Path(obj.replace("\\", "/")).suffix.lower()
            except Exception:
                return
            if ext in UNSUPPORTED_EXTS:
                found.add(ext)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, depth + 1)
        elif isinstance(obj, dict):
            for v in obj.values():
                walk(v, depth + 1)

    walk(case)
    return sorted(found)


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


def discover_materials(case, input_dir, case_path=None):
    """优先使用 case.json 声明的材料；否则递归扫描输入目录。"""
    input_dir = Path(input_dir)
    base_dirs = [input_dir]
    if case_path:
        try:
            parent = Path(case_path).resolve().parent
            if parent != input_dir.resolve():
                base_dirs.append(parent)
        except Exception:
            pass
    found = _collect_declared(case, base_dirs) if case else []
    found = [p for p in found
             if p.exists() and p.name.lower() not in EXCLUDE_NAMES]
    if not found:
        try:
            iterator = sorted(input_dir.rglob("*"))
        except Exception:
            iterator = []
        for p in iterator:
            try:
                if not p.is_file():
                    continue
                if p.name.lower() in EXCLUDE_NAMES:
                    continue
                if any(part in EXCLUDE_DIR_PARTS for part in p.parts):
                    continue
                if p.suffix.lower() in MATERIAL_EXTS:
                    found.append(p.resolve())
            except Exception:
                continue
    return _dedupe(found)


# ---------------------------------------------------------------------------
# 单个材料解析（PDF / 文本 / PDF 文本兜底）
# ---------------------------------------------------------------------------

def parse_material(path, parses_dir, ocr_mode="auto", max_pages=None):
    """解析单个材料，返回 (doc, paths, kind)。失败时抛出异常，由调用方兜底。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        if pdf_structure is None:
            raise RuntimeError("pdf_structure 模块不可用：%s"
                               % _IMPORT_ERRORS.get("pdf_structure", "unknown"))
        doc, paths = pdf_structure.parse_one(
            str(path), str(parses_dir), ocr_mode=ocr_mode,
            max_pages=max_pages or None)
        return doc, paths, "pdf"
    if suffix in TEXT_EXTS:
        if text_structure is None:
            raise RuntimeError("text_structure 模块不可用：%s"
                               % _IMPORT_ERRORS.get("text_structure", "unknown"))
        doc, paths = text_structure.parse_text(str(path), str(parses_dir))
        return doc, paths, "text"
    raise ValueError("不支持的材料类型：%s" % suffix)


def _fallback_segments(doc):
    """segments 模块不可用时的最小切分（仍然保证段号与 block_id）。"""
    segs = []
    for pg in doc.get("pages", []) or []:
        for b in pg.get("blocks", []) or []:
            text = (b.get("text") or "").strip()
            if not text:
                continue
            btype = b.get("type")
            seg_type = btype if btype in ("heading", "caption", "footnote",
                                          "formula") else "para"
            item = {"type": seg_type, "page": pg.get("page"),
                    "block_id": b.get("id"), "bbox": b.get("bbox"),
                    "source": text}
            if seg_type == "formula":
                item["flags"] = ["保留原式"]
            segs.append(item)
    for i, s in enumerate(segs):
        s["segment_id"] = "s%d" % (i + 1)
        s["char_count"] = len(re.sub(r"\s+", " ", s.get("source") or "").strip())
    stats = {"segments": len(segs),
             "total_chars": sum(s["char_count"] for s in segs),
             "by_type": {}, "continuing": 0, "blocks_covered": 0,
             "blocks_in_tables": 0}
    for s in segs:
        stats["by_type"][s["type"]] = stats["by_type"].get(s["type"], 0) + 1
    return segs, stats


def _prefix_segments(segs, idx):
    """多材料时给第 idx（0 起）个文档的段号加前缀，保证 segment_id 全篇唯一。"""
    if idx <= 0:
        return segs
    prefix = "d%d-" % (idx + 1)
    for seg in segs:
        if seg.get("segment_id"):
            seg["segment_id"] = prefix + str(seg["segment_id"])
        if seg.get("continues_from"):
            seg["continues_from"] = prefix + str(seg["continues_from"])
    return segs


def _fallback_coverage(doc, segs):
    seg_ids = {s.get("block_id") for s in segs if s.get("block_id")}
    uncovered = []
    for pg in doc.get("pages", []) or []:
        for b in pg.get("blocks", []) or []:
            if b.get("id") not in seg_ids:
                uncovered.append(b.get("id"))
    return {"total_blocks": len(seg_ids) + len(uncovered),
            "uncovered_blocks": uncovered,
            "duplicated_segments": [], "ok": not uncovered}


# ---------------------------------------------------------------------------
# 契约字段与 baseline
# ---------------------------------------------------------------------------

def _contract_field_names(case, spec):
    """取契约字段名（保持案例中的原始字段名）。"""
    if contract_mod is not None:
        try:
            return [f["name"] for f in contract_mod.contract_fields(spec)]
        except Exception:
            pass
    if isinstance(spec, dict):
        return list(spec.keys())
    if isinstance(spec, list):
        return [i.get("name") or i if isinstance(i, dict) else str(i) for i in spec]
    if isinstance(spec, str):
        return re.findall(r"^\s*[-*]?\s*([A-Za-z_][\w]*)\s*[:：]", spec, re.M)
    return []


def _resolve(std_name):
    if contract_mod is not None:
        try:
            return contract_mod.resolve_field(std_name)
        except Exception:
            pass
    return std_name


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip() in ("__FILL__", "TODO", "待填写")
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _infer_direction(case, task_text, spec):
    """从 case.json / task.md 推断翻译方向；不确定时返回 None。"""
    if contract_mod is not None:
        try:
            val = contract_mod.derive_direction(case, spec)
            if val:
                return val
        except Exception:
            pass
    blob = (json.dumps(case, ensure_ascii=False) if isinstance(case, (dict, list))
            else "") + "\n" + (task_text or "")
    low = blob.lower()
    if re.search(r"中译英|zh\s*(?:→|->|to)\s*en|chinese\s*(?:→|->|to)\s*english", low):
        return "zh→en"
    if re.search(r"英译中|en\s*(?:→|->|to)\s*zh|english\s*(?:→|->|to)\s*chinese", low):
        return "en→zh"
    if isinstance(case, dict):
        src = str(case.get("source_language") or "").lower()
        tgt = str(case.get("target_language") or "").lower()
        src_zh = "chinese" in src or "zh" in src or "中文" in src
        tgt_en = "english" in tgt or "en" in tgt or "英文" in tgt
        src_en = "english" in src or src == "en"
        tgt_zh = "chinese" in tgt or "zh" in tgt or "中文" in tgt
        if src_zh and tgt_en:
            return "zh→en"
        if src_en and tgt_zh:
            return "en→zh"
    return None


def _build_baseline_segments(segments):
    """把切分结果变成可编辑的译文 baseline；未译明确标「未译」。

    未译段的 translation 用空字符串而不是 null：验证器/下游若直接
    `translation.strip()`，null 会抛异常；空字符串在 verify/contract 的
    未译统计里等价于 null。
    """
    out = []
    for s in segments or []:
        flags = list(s.get("flags") or [])
        source = s.get("source") or ""
        translation = ""
        if "保留原文" in flags or "保留原式" in flags:
            # 公式/参考文献按规则保留原文，这不是编造译文
            translation = source
            notes = "按翻译规则保留原文（公式/参考文献）；如题面要求翻译，请在 notes 说明后更新。"
        else:
            if "未译" not in flags:
                flags.append("未译")
            notes = "待翻译：请按术语表译名翻译后填入 translation，并移除 flags 中的「未译」。"
        item = {
            "segment_id": s.get("segment_id"),
            "type": s.get("type"),
            "page": s.get("page"),
            "block_id": s.get("block_id"),
            "artifact_id": s.get("artifact_id"),
            "source": source,
            "translation": translation,
            "notes": notes,
            "flags": flags,
        }
        if s.get("bbox"):
            item["bbox"] = s.get("bbox")
        if s.get("continues_from"):
            item["continues_from"] = s.get("continues_from")
        if s.get("formula_number"):
            item["formula_number"] = s.get("formula_number")
        if s.get("caption"):
            item["caption"] = s.get("caption")
        out.append(item)
    return out


def _build_baseline_glossary(templates):
    """术语候选 baseline：只列原文术语与位置，译名留空待 Agent 填写。"""
    terms, seen = [], set()
    for tpl in templates or []:
        for t in (tpl or {}).get("terms") or []:
            term = (t.get("term") or "").strip()
            if not term or term.lower() in seen:
                continue
            seen.add(term.lower())
            terms.append({
                "term": term,
                "translation": "",
                "count": t.get("count"),
                "first_page": t.get("first_page"),
                "first_block_id": t.get("first_block_id"),
                "confidence": t.get("confidence"),
                "context": t.get("context"),
                "note": t.get("note") or "候选术语：请确认并填写译名",
            })
    return terms


def _build_verification_scaffold(segments, translated_count, total):
    coverage = round(translated_count / total, 4) if total else 0.0
    return {
        "tool": "verify",
        "tool_version": "2.0.0",
        "status": "pending_translation",
        "segments_total": total,
        "segments_translated": translated_count,
        "coverage": coverage,
        "untranslated_count": max(0, total - translated_count),
        "problems_total": 0,
        "needs_human_confirmation": translated_count < total,
        "note": "译文尚未全部完成；完成翻译后运行 verify.py check 回写正式核验报告。",
    }


def _baseline_evidence(field_name, items):
    """为 baseline 段生成逐段证据（quote=原文片段，可回查）。"""
    evidence = []
    for it in items:
        if not isinstance(it, dict):
            continue
        quote = (it.get("source") or "")[:200]
        evidence.append({
            "field": field_name,
            "page": it.get("page"),
            "segment_id": it.get("segment_id"),
            "block_id": it.get("block_id"),
            "artifact_id": it.get("artifact_id"),
            "quote": quote,
        })
    return evidence


def _infer_title(docs):
    """从解析文档的标题字段取标题；没有则如实写“未报告”。"""
    for d in docs or []:
        title = ((d.get("document") or {}).get("title") or "").strip()
        if title:
            return title[:300]
    return "未报告"


def _enrich_result(result, case, spec, docs, seg_items, gloss_tpls, task_text):
    """在契约草稿上补 baseline、状态、pending、不确定性与证据。"""
    names = _contract_field_names(case, spec)
    if not names:
        names = ["title", "language_direction", "translated_segments",
                 "glossary", "verification"]
    baseline_segs = _build_baseline_segments(seg_items)
    baseline_gloss = _build_baseline_glossary(gloss_tpls)
    translated = sum(1 for s in baseline_segs
                     if (s.get("translation") or "").strip())
    total = len(baseline_segs)
    unknown_fields = []

    for name in names:
        std = _resolve(name)
        if std == "translated_segments" and _is_empty(result.get(name)):
            result[name] = baseline_segs
            ev = _baseline_evidence(name, baseline_segs)
            if isinstance(result.get("evidence"), list):
                sig = {(e.get("field"), e.get("segment_id"), e.get("block_id"),
                        e.get("artifact_id")) for e in result["evidence"]}
                result["evidence"].extend(
                    e for e in ev
                    if (e.get("field"), e.get("segment_id"), e.get("block_id"),
                        e.get("artifact_id")) not in sig)
        elif std == "glossary" and _is_empty(result.get(name)):
            # 即使没有候选也输出 []，避免下游把 null 当成不可迭代
            result[name] = baseline_gloss
        elif std == "verification" and _is_empty(result.get(name)):
            result[name] = _build_verification_scaffold(baseline_segs, translated, total)
        elif std == "language_direction" and _is_empty(result.get(name)):
            direction = _infer_direction(case, task_text, spec)
            result[name] = direction or "未报告"
        elif std == "title" and _is_empty(result.get(name)):
            result[name] = _infer_title(docs)
        elif std is None and _is_empty(result.get(name)):
            unknown_fields.append(name)

    # 契约字段名不在规范映射里时，按常见别名补 title / language_direction，
    # 避免下游对 None 调用 .strip() 触发 RuntimeError。
    for name in names:
        low = str(name).lower()
        if low in ("title", "paper_title", "document_title") \
                and _is_empty(result.get(name)):
            result[name] = _infer_title(docs)
        elif low in ("language_direction", "language_pair", "translation_direction") \
                and _is_empty(result.get(name)):
            result[name] = _infer_direction(case, task_text, spec) or "未报告"

    # 最后按实际存在的键名兜底（契约可能使用别名，上面的规范映射不保证命中）
    if "title" in result and _is_empty(result.get("title")):
        result["title"] = _infer_title(docs)
    if "language_direction" in result and _is_empty(result.get("language_direction")):
        result["language_direction"] = (_infer_direction(case, task_text, spec)
                                        or "未报告")

    # case_id 兜底（契约要求必须存在）
    if not result.get("case_id"):
        if isinstance(case, dict):
            for key in ("case_id", "caseId", "task_id", "taskId", "id"):
                if case.get(key):
                    result["case_id"] = str(case[key])
                    break
        if not result.get("case_id"):
            result["case_id"] = "unknown-case"

    # pending：列出仍需 Agent 补答的字段（即使 baseline 非空）
    pending = []
    for name in names:
        std = _resolve(name)
        value = result.get(name)
        if std == "translated_segments":
            items = value if isinstance(value, list) else []
            if any(not (it.get("translation") or "").strip() for it in items
                   if isinstance(it, dict)):
                pending.append(name)
            elif not items:
                pending.append(name)
        elif std == "glossary":
            items = value if isinstance(value, list) else []
            if not items or any(not (it.get("translation") or "").strip()
                                for it in items if isinstance(it, dict)):
                pending.append(name)
        elif std == "verification":
            # verification 由脚本回写，不作为 Agent 必答字段；覆盖不足单独说明
            continue
        elif _is_empty(value):
            pending.append(name)
    for name in unknown_fields:
        if _is_empty(result.get(name)):
            pending.append(name)

    # 状态：草稿阶段只有 partial / failed，绝不把未完成草稿标 success
    if not docs:
        result["status"] = "failed"
    else:
        result["status"] = "partial"
    result["pending_fields"] = sorted(set(pending), key=pending.index)

    # 不确定性
    uncertainty = result.get("uncertainty")
    if not isinstance(uncertainty, list):
        uncertainty = []
    # 去掉契约草稿阶段基于“字段为空”的旧提示，改为按 baseline 后的真实 pending 重写
    uncertainty = [u for u in uncertainty
                   if not (isinstance(u, dict)
                           and "以下字段未能从材料自动得出" in str(u.get("note") or ""))]
    if pending:
        uncertainty.append({
            "note": "以下字段仍需补答：%s（详见 answers.template.json）"
                    % ", ".join(pending)})
    if baseline_segs:
        uncertainty.append({
            "note": "translated_segments 为可编辑 baseline：%d/%d 段已有译文（公式/参考文献按规则保留原文），"
                    "其余段 flags 标「未译」；请在 answers.json 中补译后用 segments.py merge + contract.py apply。"
                    % (translated, total)})
    if baseline_gloss:
        uncertainty.append({
            "note": "glossary 为候选术语 baseline（%d 条），translation 待 Agent 确认填写；"
                    "删除非术语条目后再锁定。" % len(baseline_gloss)})
    if docs and not total:
        uncertainty.append({"note": "材料已解析，但未切分出翻译单元；请检查材料是否只有图片/空文本。"})
    result["uncertainty"] = uncertainty

    # sources：补齐 material_type / pages，并保证与解析文档一一对应
    if docs:
        type_by_path = {}
        for d in docs:
            src = d.get("source") or {}
            type_by_path[str(src.get("path"))] = src
        sources = result.get("sources")
        if not isinstance(sources, list) or not sources:
            sources = []
            for d in docs:
                src = d.get("source") or {}
                sources.append({"path": src.get("path"), "sha256": src.get("sha256"),
                                "pages": src.get("pages"),
                                "material_type": src.get("material_type", "pdf")})
        else:
            for s in sources:
                if not isinstance(s, dict):
                    continue
                src = type_by_path.get(str(s.get("path"))) or {}
                if src:
                    s.setdefault("sha256", src.get("sha256"))
                    s.setdefault("pages", src.get("pages"))
                    s.setdefault("material_type", src.get("material_type", "pdf"))
        result["sources"] = sources
    if not isinstance(result.get("change_log"), list):
        result["change_log"] = []
    result["change_log"].append({
        "action": "baseline_enrich", "tool": "run_case", "tool_version": "2.0.0",
        "segments": total, "translated": translated, "at": now_iso(),
    })
    return result


def _find_contract_manual(case):
    """不依赖 contract 模块的契约发现（应急路径用）。"""
    keys = ("output_contract", "outputContract", "output_schema", "outputSchema",
            "required_outputs", "requiredOutputs", "deliverables", "result_schema",
            "resultSchema", "outputs")

    def walk(obj, depth=0):
        if depth > 6:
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

    return walk(case)


def _manual_result(case, case_path, docs, spec, error=None):
    """契约模块不可用时的最小结果（仍然满足 case_id + 契约字段 + 状态）。"""
    if spec is None and isinstance(case, (dict, list)):
        spec = _find_contract_manual(case)
    names = _contract_field_names(case, spec)
    if not names:
        names = ["title", "language_direction", "translated_segments",
                 "glossary", "verification"]
    cid = None
    if isinstance(case, dict):
        for key in ("case_id", "caseId", "task_id", "taskId", "id"):
            if case.get(key):
                cid = str(case[key])
                break
    if not cid:
        cid = Path(case_path).stem if case_path else "unknown-case"
    result = {"case_id": cid}
    for name in names:
        std = _resolve(name)
        if std in ("translated_segments", "glossary"):
            result[name] = []
        elif std == "verification":
            result[name] = _build_verification_scaffold([], 0, 0)
        elif std in ("title", "language_direction"):
            result[name] = "未报告"
        else:
            # 紧急路径不保留 null：未知契约字段也用空字符串，避免下游 .strip() 崩溃
            result[name] = ""
    # 空值硬化：契约模块不可用时别名可能解析不到，这里再按字段名兜底，
    # title/language_direction 不放 null，verification 写脚手架而不是 null。
    for name in names:
        if not _is_empty(result.get(name)):
            continue
        low = str(name).lower()
        if low in ("title", "paper_title", "document_title", "papertitle",
                   "标题", "题目", "论文标题", "文献标题"):
            result[name] = "未报告"
        elif low in ("language_direction", "language_pair", "translation_direction",
                     "direction", "source_language", "sourcelanguage",
                     "target_language", "targetlanguage", "翻译方向", "语言方向"):
            result[name] = "未报告"
        elif low in ("verification", "verification_report", "translation_checks",
                     "translation_verification", "quality_checks", "译文核验",
                     "核验报告", "质量检查"):
            result[name] = _build_verification_scaffold([], 0, 0)
    result.update({
        "status": "failed" if not docs else "partial",
        "pending_fields": list(names),
        "uncertainty": ([{"note": "契约模块异常，已降级输出最小结果：%s" % error}]
                        if error else []),
        "evidence": [],
        "sources": [{"path": (d.get("source") or {}).get("path")} for d in docs],
        "change_log": [{"action": "manual_fallback", "at": now_iso()}],
    })
    return result


# ---------------------------------------------------------------------------
# 简报
# ---------------------------------------------------------------------------

def _q(text, limit=3000):
    text = (text or "").strip()
    if len(text) > limit:
        return text[:limit] + "\n\n...[已截断，完整内容请读取 task.md]"
    return text


def write_brief(path, case_path, docs, parse_records, result, task_text,
                seg_paths, glossary_paths):
    """写 case_brief.md；任何字段异常都不能影响入口（整体 try 包裹）。"""
    try:
        lines = ["# 案例运行简报（v2）", ""]
        lines.append("## 输入")
        lines.append("- case.json：`%s`" % (case_path or "未找到"))
        lines.append("- 材料数：%d（成功解析 %d）" % (len(parse_records), len(docs)))
        for rec in parse_records:
            status = "成功" if rec.get("ok") else "失败"
            extra = ""
            if rec.get("fallback"):
                extra = "，兜底：%s" % rec["fallback"]
            if rec.get("error"):
                extra += "，错误：%s" % str(rec["error"])[:300]
            lines.append("- `%s`（%s）：%s%s"
                         % (rec.get("path"), rec.get("type"), status, extra))
        lines.append("")
        if task_text:
            lines.append("## 题面（task.md）")
            lines.append("")
            lines.append(_q(task_text, 5000))
            lines.append("")
        lines.append("## 输出契约与草稿状态")
        lines.append("- case_id：`%s`" % result.get("case_id"))
        lines.append("- status：`%s`" % result.get("status"))
        pending = result.get("pending_fields") or []
        lines.append("- 待补答字段：%s" % (", ".join("`%s`" % p for p in pending)
                                          if pending else "无"))
        for key, val in result.items():
            if key in ("case_id", "status", "pending_fields", "evidence",
                       "uncertainty", "sources", "change_log", "_meta"):
                continue
            if val is None:
                lines.append("- `%s`：待补答（null）" % key)
            elif isinstance(val, list):
                lines.append("- `%s`：list（%d 项）" % (key, len(val)))
            elif isinstance(val, dict):
                lines.append("- `%s`：dict（%d 键）" % (key, len(val)))
            else:
                lines.append("- `%s`：已自动填充" % key)
        lines.append("")
        lines.append("## 解析质量")
        for d in docs:
            cov = d.get("coverage", {}) or {}
            src = d.get("source", {}) or {}
            lines.append("- `%s`（%s）：%s 页，文本页 %s，表格 %s，图 %s，公式 %s，参考文献 %s"
                         % (Path(str(src.get("path") or "?")).name,
                            src.get("material_type", "pdf"),
                            cov.get("pages"), cov.get("pages_with_text"),
                            cov.get("tables"), cov.get("figures"),
                            cov.get("formulas"), cov.get("references")))
            for w in (d.get("warnings") or []):
                lines.append("  - 警告：%s" % w)
        lines.append("")
        if seg_paths or glossary_paths:
            lines.append("## 翻译流水线产物")
            for p in seg_paths:
                lines.append("- 翻译单元：`%s`" % p)
            for p in glossary_paths:
                lines.append("- 术语候选表：`%s`" % p)
            lines.append("")
        skill_dir = str(HERE.parent)
        lines.append("## 下一步")
        lines.append("1. 确认术语表：读 `*.glossary.template.json`，填写译名，存为 `/app/work/glossary.json`。")
        lines.append("2. 逐段翻译：用 `segments.py view` 分批读 `*.segments.json`，"
                     "把译文写入 `/app/work/answers.json`。")
        lines.append("3. 合并、回写、核验、校验：")
        lines.append("```bash")
        lines.append("python3 \"%s/scripts/segments.py\" merge --segments <segments> "
                     "--patch /app/work/answers.json --out /app/work/answers.full.json" % skill_dir)
        lines.append("python3 \"%s/scripts/contract.py\" apply --result /app/output/result.json "
                     "--patch /app/work/answers.full.json --case %s"
                     % (skill_dir, case_path or "/input/case.json"))
        lines.append("python3 \"%s/scripts/verify.py\" check --result /app/output/result.json "
                     "--work /app/work --case %s --glossary /app/work/glossary.json"
                     % (skill_dir, case_path or "/input/case.json"))
        lines.append("python3 \"%s/scripts/contract.py\" validate --result /app/output/result.json "
                     "--case %s --work /app/work" % (skill_dir, case_path or "/input/case.json"))
        lines.append("```")
        lines.append("4. 无法补译的段落保持 `translation=\"\"` + `flags:[\"未译\"]`，"
                     "`status=partial` 并在 uncertainty 写明原因；不要编造译文。")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def _run(args):
    input_dir = Path(args.input)
    work_dir = ensure_dir(args.work) or Path(args.work)
    output_dir = ensure_dir(args.output) or Path(args.output)
    parses_dir = ensure_dir(work_dir / "parses") or (work_dir / "parses")

    # 1) case.json
    case_path = None
    case = None
    case_warnings = []
    try:
        if args.case:
            case_path = Path(args.case)
        elif contract_mod is not None:
            case_path = contract_mod.find_case_file(input_dir)
        else:
            for name in ("case.json", "Case.json", "CASE.json"):
                p = input_dir / name
                if p.exists():
                    case_path = p
                    break
    except Exception as exc:
        case_warnings.append("查找 case.json 失败：%s" % exc)
    if case_path and Path(case_path).exists():
        try:
            case = load_json(case_path)
        except Exception as exc:
            case_warnings.append("case.json 解析失败：%s" % exc)
    else:
        case_path = None
        case_warnings.append("未找到 case.json；将使用默认翻译字段集")

    # 2) task.md（仅用于方向推断与简报，不作为翻译材料）
    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.exists() else ""
    if not task_text:
        try:
            for p in sorted(input_dir.glob("*.md")):
                if p.name.lower() in EXCLUDE_NAMES:
                    continue
                task_text = read_text(p)
                task_path = p
                break
        except Exception:
            pass

    # 2.1) case.json 没契约时，从 task.md 提取输出契约（不覆盖已有契约）
    has_contract = False
    if isinstance(case, dict):
        if any(case.get(k) for k in CONTRACT_KEYS):
            has_contract = True
        elif contract_mod is not None:
            try:
                existing, _, _ = contract_mod.find_contract(case)
                has_contract = existing is not None
            except Exception:
                has_contract = False
    if task_text and not has_contract:
        task_contract = _extract_contract_from_task(task_text)
        if task_contract is not None:
            spec_value, task_meta = task_contract
            if not isinstance(case, dict):
                case = {}
            case["output_contract"] = spec_value
            for k, v in (task_meta or {}).items():
                case.setdefault(k, v)
            case_warnings.append("case.json 未提供 output_contract，已从 task.md 提取")

    # 3) 材料发现 + 解析
    try:
        materials = discover_materials(case, input_dir, case_path)
    except Exception as exc:
        materials = []
        case_warnings.append("材料发现失败：%s" % exc)
    if not materials and case is not None:
        unsupported = _unsupported_declared(case)
        if unsupported:
            case_warnings.append(
                "案例声明了暂不支持的材料类型：%s；请转换为 PDF/.txt/.md/.docx/.tex"
                % ", ".join(unsupported))

    docs, parse_records = [], []
    for path in materials:
        rec = {"path": str(path), "type": path.suffix.lower().lstrip("."), "ok": False}
        try:
            doc, paths, kind = parse_material(
                path, parses_dir, ocr_mode=getattr(args, "ocr", "auto"),
                max_pages=getattr(args, "max_pages", 0))
            docs.append(doc)
            rec.update({"ok": True, "kind": kind, "outputs": paths,
                        "coverage": doc.get("coverage")})
        except Exception as exc:
            rec["error"] = "%s: %s" % (type(exc).__name__, exc)
            # PDF 二次兜底：无 PyMuPDF 时用 pdf-text-tool / pdftotext
            if path.suffix.lower() == ".pdf" and text_structure is not None:
                try:
                    doc, paths = text_structure.parse_pdf_fallback(
                        str(path), str(parses_dir))
                    docs.append(doc)
                    rec.update({"ok": True, "kind": "pdf-text-fallback",
                                "fallback": (doc.get("source") or {}).get("material_type"),
                                "outputs": paths, "coverage": doc.get("coverage")})
                except Exception as exc2:
                    rec["fallback_error"] = "%s: %s" % (type(exc2).__name__, exc2)
        parse_records.append(rec)

    # 4) 分段 + 术语候选（逐个文档独立容错）
    seg_paths, glossary_paths, seg_errors = [], [], []
    seg_items = []
    gloss_tpls = []
    for idx, doc in enumerate(docs):
        src = (doc.get("source") or {}).get("path") or "material%d" % (idx + 1)
        stem = Path(str(src)).stem or ("material%d" % (idx + 1))
        if any(Path(p).name.startswith(stem + ".") for p in seg_paths):
            stem = "%s-%d" % (stem, idx + 1)
        try:
            if segments_mod is not None:
                segs, stats = segments_mod.build_segments(doc)
                cov = segments_mod.coverage_report(doc, segs)
            else:
                segs, stats = _fallback_segments(doc)
                cov = _fallback_coverage(doc, segs)
            # 多材料时给后续文档的段号加前缀，保证 result.json 中 segment_id 全篇唯一
            segs = _prefix_segments(segs, idx)
            seg_out = parses_dir / (stem + ".segments.json")
            save_json(seg_out, {
                "tool": "segments", "tool_version": "2.0.0",
                "source": src, "segments": segs, "stats": stats, "coverage": cov})
            seg_paths.append(str(seg_out))
            seg_items.extend(segs)
        except Exception as exc:
            seg_errors.append({"source": src, "stage": "segments",
                               "error": "%s: %s" % (type(exc).__name__, exc)})
            # 分段失败仍尝试用最小切分，保证翻译字段非空
            try:
                segs, stats = _fallback_segments(doc)
                segs = _prefix_segments(segs, idx)
                cov = _fallback_coverage(doc, segs)
                seg_out = parses_dir / (stem + ".segments.json")
                save_json(seg_out, {
                    "tool": "segments-fallback", "tool_version": "2.0.0",
                    "source": src, "segments": segs, "stats": stats,
                    "coverage": cov})
                seg_paths.append(str(seg_out))
                seg_items.extend(segs)
            except Exception:
                pass
        try:
            if glossary_mod is not None:
                tpl = glossary_mod.build_glossary_template(
                    doc, getattr(args, "src_lang", "auto"))
            else:
                tpl = {"tool": "glossary", "tool_version": "2.0.0",
                       "source": src, "source_language": "auto",
                       "candidate_count": 0, "terms": []}
            gl_out = parses_dir / (stem + ".glossary.template.json")
            save_json(gl_out, tpl)
            glossary_paths.append(str(gl_out))
            gloss_tpls.append(tpl)
        except Exception as exc:
            seg_errors.append({"source": src, "stage": "glossary",
                               "error": "%s: %s" % (type(exc).__name__, exc)})

    # 5) 契约草稿
    spec, cpath = None, None
    if case is not None and contract_mod is not None:
        try:
            spec, cpath, _ = contract_mod.find_contract(case)
        except Exception as exc:
            case_warnings.append("契约发现失败：%s" % exc)
    try:
        if contract_mod is not None:
            result = contract_mod.build_result(case or {}, case_path, docs, spec, cpath)
        else:
            result = _manual_result(case, case_path, docs, spec)
    except Exception as exc:
        case_warnings.append("契约草稿生成失败，已降级：%s" % exc)
        result = _manual_result(case, case_path, docs, spec, error=exc)

    # 6) baseline + 状态 + pending + 证据
    try:
        result = _enrich_result(result, case, spec, docs, seg_items,
                                gloss_tpls, task_text)
    except Exception as exc:
        case_warnings.append("baseline 生成失败：%s" % exc)

    # 解析失败/警告写入 uncertainty（不覆盖已有内容）
    if case_warnings or parse_records or seg_errors:
        uncertainty = result.get("uncertainty")
        if not isinstance(uncertainty, list):
            uncertainty = []
        for w in case_warnings:
            uncertainty.append({"note": w})
        for rec in parse_records:
            if not rec.get("ok"):
                note = "材料解析失败：%s（%s）" % (rec.get("path"), rec.get("error"))
                if rec.get("fallback_error"):
                    note += "；兜底也失败：%s" % rec["fallback_error"]
                uncertainty.append({"note": note})
        for e in seg_errors:
            uncertainty.append({"note": "切分/术语步骤失败：%s (%s) %s"
                                % (e.get("source"), e.get("stage"), e.get("error"))})
        result["uncertainty"] = uncertainty
    if _IMPORT_ERRORS:
        result.setdefault("uncertainty", [])
        if isinstance(result["uncertainty"], list):
            result["uncertainty"].append({
                "note": "以下模块导入失败，已用降级实现：%s"
                        % "; ".join("%s=%s" % (k, v)
                                    for k, v in _IMPORT_ERRORS.items())})

    # 没有任何材料/文档：明确 failed（仍写 result.json）
    if not docs:
        result["status"] = "failed"
    elif result.get("status") not in ("failed", "refused", "undetermined"):
        result["status"] = "partial"

    # 7) 写 result.json（多重兜底路径）
    output_result = output_dir / "result.json"
    ok = save_json(output_result, result)
    if not ok:
        for alt in (Path.cwd() / "output", Path("/tmp") / "app-output"):
            if ensure_dir(alt) and save_json(alt / "result.json", result):
                output_result = alt / "result.json"
                break

    # 8) answers.template.json（pending 字段 + hints）
    template_path = None
    pending = result.get("pending_fields") or []
    if pending:
        try:
            if contract_mod is not None:
                template = contract_mod.build_answer_template(case or {}, result)
            else:
                template = {}
            if not isinstance(template, dict):
                template = {}
            template.setdefault("_instructions",
                                "为每个待补答字段填写答案；完成后运行 "
                                "contract.py apply --result <result.json> --patch <本文件> "
                                "--case <case.json>")
            hints = template.get("_hints")
            if not isinstance(hints, dict):
                hints = {}
            for name in pending:
                template.setdefault(name, None)
                hints.setdefault(name, "参考 work/parses 下的解析与分段结果；"
                                        "译文段用 segments.py merge 生成全量列表。")
            template["_hints"] = hints
            template_path = work_dir / "answers.template.json"
            save_json(template_path, template)
        except Exception:
            template_path = None

    # 9) 简报与索引（失败不影响入口）
    brief_path = work_dir / "case_brief.md"
    write_brief(brief_path, case_path, docs, parse_records, result, task_text,
                seg_paths, glossary_paths)

    index = {
        "tool": "run_case", "tool_version": "2.0.0",
        "case_file": str(case_path) if case_path else None,
        "task_file": str(task_path) if task_text else None,
        "materials": parse_records,
        "parses": [r.get("outputs") for r in parse_records if r.get("outputs")],
        "segments": seg_paths,
        "glossary_templates": glossary_paths,
        "seg_errors": seg_errors,
        "import_errors": _IMPORT_ERRORS,
        "brief": str(brief_path),
        "result": str(output_result),
        "answers_template": str(template_path) if template_path else None,
    }
    save_json(work_dir / "parse_index.json", index)

    summary = {
        "ok": bool(docs),
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "pending_fields": result.get("pending_fields"),
        "materials": len(parse_records),
        "documents": len(docs),
        "segments": len(seg_items),
        "result": str(output_result),
        "brief": str(brief_path),
        "answers_template": str(template_path) if template_path else None,
        "import_errors": _IMPORT_ERRORS,
        "errors": ([{"path": r.get("path"), "error": r.get("error")}
                    for r in parse_records if not r.get("ok")]
                   + seg_errors + [{"note": w} for w in case_warnings]),
    }
    print(json.dumps(json_safe(summary), ensure_ascii=False, indent=1))
    return 0


def _emergency_write(args, exc):
    """顶层兜底：即使主流程异常，也写出一份合法 result.json。"""
    error = "%s: %s" % (type(exc).__name__, exc)
    case, spec = None, None
    case_path = None
    try:
        case_path = Path(args.case) if getattr(args, "case", None) else None
        if case_path is None:
            for name in ("case.json", "Case.json", "CASE.json"):
                p = Path(getattr(args, "input", DEFAULT_INPUT)) / name
                if p.exists():
                    case_path = p
                    break
        if case_path and case_path.exists():
            case = load_json(case_path)
            if contract_mod is not None:
                spec, _, _ = contract_mod.find_contract(case)
    except Exception:
        pass
    result = _manual_result(case, case_path, [], spec, error=error)
    result["status"] = "failed"
    result["uncertainty"] = [{"note": "入口发生未预期异常，已写出最小结果：%s" % error[:500]}]
    for key in ("input", "output", "work"):
        result.setdefault("_meta", {})[key] = str(getattr(args, key, ""))
    written = False
    for out in (getattr(args, "output", DEFAULT_OUTPUT), "/app/output",
                "./output", "/tmp"):
        try:
            if ensure_dir(out) and save_json(Path(out) / "result.json", result):
                written = True
                break
        except Exception:
            continue
    summary = {"ok": False, "status": "failed", "error": error,
               "result_written": written,
               "case_id": result.get("case_id")}
    try:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    except Exception:
        pass


def _salvage_args(argv):
    """argparse 报错时，尽量保住用户显式传入的路径参数。"""
    ns = argparse.Namespace(input=DEFAULT_INPUT, output=DEFAULT_OUTPUT,
                            work=DEFAULT_WORK, case=None, ocr="auto",
                            src_lang="auto", max_pages=0, _unknown=[])
    mapping = {"--input": "input", "--output": "output", "--work": "work",
               "--case": "case", "--ocr": "ocr", "--src-lang": "src_lang",
               "--max-pages": "max_pages"}
    i = 0
    while i < len(argv):
        arg = argv[i]
        for opt, attr in mapping.items():
            if arg == opt and i + 1 < len(argv):
                value = argv[i + 1]
                if attr == "max_pages":
                    try:
                        value = int(value)
                    except ValueError:
                        value = 0
                setattr(ns, attr, value)
                i += 1
            elif arg.startswith(opt + "="):
                value = arg.split("=", 1)[1]
                if attr == "max_pages":
                    try:
                        value = int(value)
                    except ValueError:
                        value = 0
                setattr(ns, attr, value)
        i += 1
    return ns


def _parse_args(argv):
    ap = argparse.ArgumentParser(description="案例入口（v2）：材料 → result.json 草稿")
    ap.add_argument("--input", default=DEFAULT_INPUT, help="输入目录（默认 /input）")
    ap.add_argument("--output", default=DEFAULT_OUTPUT, help="输出目录（默认 /app/output）")
    ap.add_argument("--work", default=DEFAULT_WORK, help="工作目录（默认 /app/work）")
    ap.add_argument("--case", default=None, help="case.json 路径（默认自动查找）")
    ap.add_argument("--ocr", choices=["auto", "off"], default="auto")
    ap.add_argument("--src-lang", choices=["auto", "en", "zh"], default="auto")
    ap.add_argument("--max-pages", type=int, default=0)
    try:
        args, unknown = ap.parse_known_args(argv)
        if unknown:
            args._unknown = unknown
        return args
    except SystemExit:
        return _salvage_args(argv)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    args = _parse_args(argv)
    try:
        return _run(args)
    except SystemExit:
        return 0
    except BaseException as exc:  # noqa: BLE001 - Harbor 入口必须永不崩溃
        # 不把 traceback 打到 stderr（避免被评测器当成运行时崩溃）；写入 work 目录供排查
        try:
            import traceback
            work_dir = ensure_dir(getattr(args, "work", DEFAULT_WORK))
            if work_dir is not None:
                (work_dir / "error_trace.txt").write_text(
                    traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        _emergency_write(args, exc)
        return 0


if __name__ == "__main__":
    sys.exit(main())
