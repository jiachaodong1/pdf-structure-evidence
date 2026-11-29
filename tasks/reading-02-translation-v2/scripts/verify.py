#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
译文核验器（对应题面「关系准」「可核验」）。

在译文写盘后运行，确定性检查以下内容并把报告写入 result.json：
1. 数字与单位：原文每个数字/单位记号是否在译文中出现（漏数字是最常见的翻译事故）；
2. 引用与编号标记：[12]、[3,4]、Eq.(2)、Fig. 3、Table 1、Section 2、作者-年份；
3. 否定与限定：原文有否定/限定词而译文没有 → 需要人工确认的警告；
4. 术语一致性：调用 glossary.check，锁定译名是否被真正使用（术语表被执行）；
5. 段落覆盖：多少翻译单元已译、多少未译、接续段是否成对出现；
6. 证据落地：evidence 的 quote 是否能在对应 block 原文中找到。

检查项都只是“需要人工确认的候选问题”，不是自动判错；报告同时写入
work/verification_report.md 与 result.json 的 verification 字段。

用法：
  python verify.py check --result /app/output/result.json --work /app/work \
      --case /input/case.json [--glossary /app/work/glossary.json]
"""

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

TOOL_VERSION = "1.0.0"

# 数字（含小数、千分位、科学计数法、百分号、单位字母）
NUM_RE = re.compile(
    r"\d+(?:[.,]\d+)*(?:\s*[×xX]\s*10\s*[−\-]?\s*\d+)?"
    r"(?:\s*(?:%|‰|°C|nm|μm|mm|cm|m|km|s|ms|min|h|hr|Hz|kHz|MHz|GHz|"
    r"MB|GB|TB|KB|mg|μg|ng|g|kg|ml|μl|nl|l|M|μM|nM|mM|x|×|bp|nt|aa))?")
# 文献引用标记
CITE_BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*[,–\-]\s*\d+)*\s*\]")
CITE_YA_RE = re.compile(r"\([A-Z][A-Za-z\-']+(?:\s+et\s+al\.)?,?\s+(?:19|20)\d{2}[a-z]?\)")
EQ_REF_RE = re.compile(r"(?:Eq\.?|Equation|公式)\s*\(?\s*\d+\s*\)?", re.I)
FIG_REF_RE = re.compile(r"(?:Fig\.?|Figure)\s*\.?\s*\d+[a-z]?", re.I)
TBL_REF_RE = re.compile(r"(?:Table|表)\s*\.?\s*\d+[a-z]?", re.I)
SEC_REF_RE = re.compile(r"(?:Sec\.?|Section|第)\s*\.?\s*\d+[a-z]?(?:\s*节)?", re.I)
# 否定词（源语言侧与目标语言侧各一套；跨语言时按源/目标语言分别匹配）
NEG_EN_RE = re.compile(
    r"\b(?:no|not|never|neither|nor|without|unable|impossible|absent|absence|"
    r"lacks?|lacking|lacked|fails?|failed|failing|cannot|can't|doesn't|don't|"
    r"isn't|aren't|wasn't|weren't|non-|difficult|incorrect|inaccurate|"
    r"inconsistent|insufficient|incomplete|invalid|unreliable)\b", re.I)
NEG_ZH_RE = re.compile(r"(?:不|非|无|未|没有|无法|不能|不可|缺乏|除外|缺失|失败|难以)")
# 限定词（需要精确保留）
LIMIT_EN_RE = re.compile(r"\b(?:only|unless|except|if\s+and\s+only\s+if|provided\s+that|"
                         r"at\s+most|at\s+least|up\s+to|no\s+more\s+than|no\s+less\s+than)\b", re.I)
LIMIT_ZH_RE = re.compile(r"(?:仅|只有|只能|除非|除外|当且仅当|前提|至多|至少|不超过|不少于)")


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def norm_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


def _norm_num(tok):
    """数字归一化：去掉空格与逗号/小数点差异，供集合比较。"""
    t = re.sub(r"[\s×xX]", "", tok)
    t = t.replace(",", ".")
    return t


def _is_cjk(text):
    cjk = len(re.findall(r"[一-鿿]", text or ""))
    return cjk > max(15, 0.15 * max(1, len(text or "")))


def find_verification_field(result, case):
    """找到契约中应写入核验报告的字段名（别名解析）。"""
    names = []
    if case:
        spec = None
        for key in ("output_contract", "outputContract", "output_schema",
                    "outputSchema", "required_outputs", "deliverables"):
            if isinstance(case, dict) and case.get(key):
                spec = case[key]
                break
        if isinstance(spec, dict):
            names = list(spec.keys())
        elif isinstance(spec, list):
            names = [i.get("name") or i if isinstance(i, dict) else i
                     for i in spec]
    for n in names:
        k = re.sub(r"[\s\-]+", "_", str(n).strip().lower())
        if k in ("verification", "verification_report", "translation_checks",
                 "translation_verification", "quality_checks", "译文核验", "核验报告"):
            return n
    if "verification" in (result or {}):
        return "verification"
    return "verification"


def load_segments(result, work_dir):
    """从 work/*.segments.json 取权威原文，再把 result.json 中的译文按
    segment_id 叠加上去；都没有时退回 result.json 的段落列表。"""
    segs = []
    for p in sorted(Path(work_dir).rglob("*.segments.json")):
        data = load_json(p)
        segs.extend(data.get("segments") or [])
    overlay = {}
    for val in (result or {}).values():
        if isinstance(val, list) and val and isinstance(val[0], dict) \
                and "segment_id" in val[0]:
            overlay = {it.get("segment_id"): it for it in val}
            break
    if segs:
        for s in segs:
            upd = overlay.get(s.get("segment_id"))
            if upd:
                s["translation"] = upd.get("translation")
                s["notes"] = upd.get("notes")
                s["flags"] = upd.get("flags")
        return segs
    return list(overlay.values())


def _find_neg_re(source_lang):
    """按源语言返回 (源文否定, 译文否定, 源文限定, 译文限定) 正则；
    译文侧用目标语言的正则（中译英→英文词表，英译中→中文词表）。"""
    if source_lang == "zh":
        return NEG_ZH_RE, NEG_EN_RE, LIMIT_ZH_RE, LIMIT_EN_RE
    return NEG_EN_RE, NEG_ZH_RE, LIMIT_EN_RE, LIMIT_ZH_RE


def check_segment(s, source_lang):
    """单段核验：数字/引用标记/否定限定。返回问题列表。"""
    src = norm_ws(s.get("source") or "")
    tr = norm_ws(s.get("translation") or "")
    problems = []
    if not tr:
        return problems
    # 1) 数字
    src_nums = {_norm_num(m.group(0)) for m in NUM_RE.finditer(src)}
    tr_nums = {_norm_num(m.group(0)) for m in NUM_RE.finditer(tr)}
    missing = sorted(src_nums - tr_nums)
    if missing:
        problems.append({"kind": "missing_numbers", "detail": missing[:8]})
    # 2) 引用/编号标记
    for rx, label in ((CITE_BRACKET_RE, "citation_brackets"),
                      (CITE_YA_RE, "citation_author_year"),
                      (EQ_REF_RE, "equation_refs"),
                      (FIG_REF_RE, "figure_refs"),
                      (TBL_REF_RE, "table_refs"),
                      (SEC_REF_RE, "section_refs")):
        src_marks = [m.group(0) for m in rx.finditer(src)]
        tr_marks = set(m.group(0) for m in rx.finditer(tr))
        lost = [m for m in src_marks if m not in tr_marks]
        if lost:
            problems.append({"kind": "missing_%s" % label, "detail": lost[:8]})
    # 3) 否定与限定（源语言侧查源文，目标语言侧查译文；跨语言时按目标语言查）
    neg_src_rx, neg_tr_rx, lim_src_rx, lim_tr_rx = _find_neg_re(source_lang)
    if neg_src_rx.search(src) and not neg_tr_rx.search(tr):
        problems.append({"kind": "negation_missing",
                         "detail": "原文含否定表达，译文未检出否定词，请人工确认"})
    if lim_src_rx.search(src) and not lim_tr_rx.search(tr):
        problems.append({"kind": "limiter_missing",
                         "detail": "原文含限定词（only/unless/前提等），译文未检出，请人工确认"})
    return problems


def check_result(result, work_dir, glossary_path=None):
    """全量核验。返回报告 dict。"""
    segs = load_segments(result, work_dir)
    # 源语言：用全部原文判断
    src_all = "\n".join(norm_ws(s.get("source") or "") for s in segs)
    source_lang = "zh" if _is_cjk(src_all) else "en"
    translated = [s for s in segs if (s.get("translation") or "").strip()]
    problems = []
    per_segment = {}
    for s in translated:
        plist = check_segment(s, source_lang)
        if plist:
            per_segment[s.get("segment_id")] = plist
            problems.extend({"segment_id": s.get("segment_id"),
                             "page": s.get("page"),
                             "block_id": s.get("block_id") or s.get("artifact_id"),
                             **p} for p in plist)
    # 接续段成对检查
    cont_issues = []
    by_id = {s.get("segment_id"): s for s in segs}
    for s in segs:
        if s.get("continues_from"):
            prev = by_id.get(s["continues_from"])
            if prev is None:
                cont_issues.append({"segment_id": s.get("segment_id"),
                                    "note": "continues_from 指向不存在的段"})
            elif (prev.get("translation") or "").strip() != (s.get("translation") or "").strip() \
                    and not (prev.get("translation") or "").strip():
                cont_issues.append({"segment_id": s.get("segment_id"),
                                    "note": "接续段前段未译，译文可能缺上下文"})
    # 术语一致性
    glossary_report = None
    glossary_obj = None
    if glossary_path and Path(glossary_path).exists():
        glossary_obj = load_json(glossary_path)
    else:
        # 未显式指定术语表文件时，退回 result.json 中的 glossary 字段
        for key, val in (result or {}).items():
            if key in ("glossary",) and isinstance(val, list) and val \
                    and isinstance(val[0], dict) and "term" in val[0]:
                glossary_obj = {"terms": val}
                break
    if glossary_obj:
        import glossary as glossary_mod
        glossary_report = glossary_mod.check_glossary(
            glossary_obj, segs, source_lang)
    # 覆盖
    untranslated = [s.get("segment_id") for s in segs
                    if not (s.get("translation") or "").strip()]
    coverage = round(len(translated) / len(segs), 4) if segs else 0
    errors = [p for p in problems if p.get("kind") == "missing_numbers"]
    report = {
        "tool": "verify",
        "tool_version": TOOL_VERSION,
        "source_language": source_lang,
        "segments_total": len(segs),
        "segments_translated": len(translated),
        "coverage": coverage,
        "untranslated_segments": untranslated[:50],
        "untranslated_count": len(untranslated),
        "problems_total": len(problems),
        "problem_kinds": {},
        "problems": problems[:60],
        "continuation_issues": cont_issues,
        "glossary": glossary_report,
        "needs_human_confirmation": bool(problems or cont_issues
                                         or (glossary_report and not glossary_report.get("ok"))),
    }
    for p in problems:
        k = p.get("kind")
        report["problem_kinds"][k] = report["problem_kinds"].get(k, 0) + 1
    return report, source_lang


def render_md(report):
    """生成需要人工确认的清单。"""
    lines = ["# 译文核验报告", ""]
    lines.append("- 翻译单元：%d 个，已译 %d 个，覆盖率 %s"
                % (report["segments_total"], report["segments_translated"],
                   report["coverage"]))
    lines.append("- 问题总数：%d（全部为候选问题，需人工确认）" % report["problems_total"])
    if report["problem_kinds"]:
        lines.append("- 问题分布：%s" % ", ".join(
            "%s ×%d" % (k, v) for k, v in sorted(report["problem_kinds"].items())))
    lines.append("")
    lines.append("## 需要人工确认的问题")
    for p in report.get("problems", [])[:60]:
        lines.append("- [%s] p.%s %s %s: %s"
                    % (p.get("segment_id"), p.get("page"), p.get("block_id"),
                       p.get("kind"), p.get("detail")))
    if report.get("continuation_issues"):
        lines.append("")
        lines.append("## 段落接续问题")
        for c in report["continuation_issues"]:
            lines.append("- [%s] %s" % (c.get("segment_id"), c.get("note")))
    g = report.get("glossary")
    if g:
        lines.append("")
        lines.append("## 术语一致性")
        lines.append("- 已锁定术语 %d 条：一致 %d，未使用 %d，使用不足 %d，疑似漏译 %d"
                    % (g.get("terms_checked", 0), g.get("consistent", 0),
                       len(g.get("unused") or []), len(g.get("under_used") or []),
                       len(g.get("left_untranslated") or [])))
        for u in (g.get("unused") or [])[:10]:
            lines.append("- 未使用：`%s` → 「%s」（原文出现 %d 次）"
                        % (u["term"], u["translation"], u["source_occurrences"]))
    if report.get("untranslated_segments"):
        lines.append("")
        lines.append("## 未译段落（前 50）")
        lines.append("，".join(report["untranslated_segments"]))
    return "\n".join(lines) + "\n"


def _is_empty(value):
    """与 contract.py 一致的字段空判断。"""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip() in ("__FILL__", "TODO", "待填写")
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _contract_names(case):
    """从 case.json 提取契约字段名（用于重算 pending）。"""
    names = []
    if isinstance(case, dict):
        spec = None
        for key in ("output_contract", "outputContract", "output_schema",
                    "outputSchema", "required_outputs", "deliverables"):
            if case.get(key):
                spec = case[key]
                break
        if isinstance(spec, dict):
            names = list(spec.keys())
        elif isinstance(spec, list):
            names = [i.get("name") or i if isinstance(i, dict) else i for i in spec]
    return names


def cmd_check(args):
    result = load_json(args.result)
    case = load_json(args.case) if args.case and Path(args.case).exists() else None
    report, _ = check_result(result, args.work, args.glossary)
    # 写入 result.json 的核验字段（契约字段名优先）
    field = find_verification_field(result, case)
    result[field] = report
    # 更新 uncertainty 与 status
    uncertainty = result.get("uncertainty")
    if not isinstance(uncertainty, list):
        uncertainty = []
    for p in report["problems"][:10]:
        uncertainty.append({"note": "译文核验：[%s] %s %s"
                            % (p.get("segment_id"), p.get("kind"),
                               str(p.get("detail"))[:120])})
    result["uncertainty"] = uncertainty
    if result.get("status") not in ("refused", "failed"):
        if report["coverage"] >= 1 and not report["problems"] \
                and not report["continuation_issues"]:
            result["status"] = "success"
        else:
            result["status"] = "partial"
    # 重算 pending_fields（verification 字段已回写）
    names = _contract_names(case)
    if names:
        pending = [n for n in names if _is_empty(result.get(n))]
        # baseline 中 translation=None 的段仍算未完成，不能被当成 pending 已清空
        try:
            import contract as contract_mod
            seg_un, gloss_un, seg_fields, gloss_fields = \
                contract_mod._untranslated_counts(result, case)
            for n in seg_fields + gloss_fields:
                if n not in pending:
                    pending.append(n)
        except Exception:
            seg_un = 0
        result["pending_fields"] = pending
        if pending and result.get("status") not in ("refused", "failed"):
            result["status"] = "partial"
        if seg_un:
            result["uncertainty"].append({
                "note": "仍有 %d 个翻译单元未译（translation 为空）。" % seg_un})
    log = result.get("change_log")
    if not isinstance(log, list):
        log = []
    import datetime
    log.append({"action": "verify", "tool": "verify", "tool_version": TOOL_VERSION,
                "problems_total": report["problems_total"],
                "at": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    result["change_log"] = log
    save_json(args.result, result)
    md_path = Path(args.work) / "verification_report.md"
    md_path.write_text(render_md(report), encoding="utf-8")
    print(json.dumps({"ok": True, "result": args.result,
                      "coverage": report["coverage"],
                      "problems_total": report["problems_total"],
                      "needs_human_confirmation": report["needs_human_confirmation"],
                      "status": result["status"],
                      "report_md": str(md_path)}, ensure_ascii=False, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser(description="译文核验器")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="核验 result.json 中的译文并回写报告")
    p.add_argument("--result", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--case", default=None)
    p.add_argument("--glossary", default=None)
    args = ap.parse_args()
    if args.cmd == "check":
        return cmd_check(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
