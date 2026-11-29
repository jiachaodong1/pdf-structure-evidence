#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
输出契约适配：发现 output_contract、生成结果草稿、合并补答、校验证据。

设计原则：
- 契约字段名不改名，按别名映射到 LaTeX 分析器的标准字段
- 结构字段自动填；主观/题面问题字段留空并生成 answers.template.json
- status 与真实编译状态一致：没有 TeX 引擎或编译失败时不会强行 success
- evidence.quote 必须能在对应源文件/编译日志中找到（归一化后）
"""

import argparse
import datetime
import glob
import json
import re
from pathlib import Path

CONTRACT_KEYS = ("output_contract", "outputContract", "output_schema",
                 "outputSchema", "required_outputs", "requiredOutputs",
                 "expected_outputs", "outputs", "contract", "输出契约")

STATUS_VALUES = {"success", "partial", "undetermined", "refused", "failed"}

# (标准字段, 别名列表)；匹配时先精确、再最长子串
ALIASES = [
    ("latex_source", ["latex_source", "tex_source", "source_code", "manuscript_tex",
                      "main_tex", "main_tex_source", "latex", "latex_code",
                      "fixed_source", "fixed_tex", "corrected_tex",
                      "revised_tex", "final_tex",
                      "源码", "latex源码", "tex源码", "修复后的源码"]),
    ("source_files", ["source_files", "project_files", "tex_files", "file_list",
                      "files", "文件清单", "源文件"]),
    ("main_file", ["main_file", "main_tex_file", "entry_file", "主文件"]),
    ("compile_success", ["compile_success", "build_success", "compilation_success",
                         "编译成功"]),
    ("error_count", ["error_count", "num_errors", "error_total", "错误数"]),
    ("warning_count", ["warning_count", "num_warnings", "warning_total", "警告数"]),
    ("pdf_path", ["pdf_path", "compiled_pdf", "pdf_output", "output_pdf",
                  "pdf文件", "编译产物"]),
    ("structure", ["structure", "document_structure", "outline", "document_outline",
                   "结构", "文档结构"]),
    ("sections", ["sections", "section_hierarchy", "chapter_hierarchy", "chapters",
                  "章节", "章节结构"]),
    ("equations", ["equations", "formulas", "math_equations", "math",
                   "公式", "数学公式"]),
    ("tables", ["tables", "table_list", "表格"]),
    ("figures", ["figures", "figure_list", "images", "图", "图片"]),
    ("citations", ["citations", "citation_keys", "cites", "引用", "引用检查"]),
    ("references", ["references", "bibliography", "bib_entries", "reference_list",
                    "文献", "参考文献"]),
    ("cross_references", ["cross_references", "crossrefs", "cross_refs", "labels",
                          "交叉引用", "标签"]),
    ("compile", ["compile", "compilation", "build", "build_info", "编译", "编译结果"]),
    ("compile_log", ["compile_log", "latex_log", "build_log", "compilation_log",
                     "log", "编译日志", "日志"]),
    ("compile_errors", ["compile_errors", "errors", "error_list", "error_report",
                        "编译错误", "报错", "错误"]),
    ("warnings", ["warnings", "compile_warnings", "warning_list", "警告"]),
    ("static_issues", ["static_issues", "issues", "lint", "lint_issues",
                       "静态检查", "问题清单"]),
    ("preview", ["preview", "preview_path", "pdf_preview", "rendered_preview",
                 "预览", "预览文件"]),
    ("fix_plan", ["fix_plan", "repair_plan", "fixes", "suggestions",
                  "修复方案", "修复计划", "修改建议"]),
    ("changes", ["changes", "change_log", "diff", "modifications", "修改记录",
                 "改动", "变更"]),
    ("verification", ["verification", "self_check", "check_report", "qa",
                      "核验", "自检"]),
    ("evidence", ["evidence", "evidence_list", "citations_evidence", "证据"]),
    ("uncertainty", ["uncertainty", "uncertainties", "limitations", "不确定性",
                     "边界"]),
    ("sources", ["sources", "source_info", "input_sources", "来源", "输入来源"]),
    ("status", ["status", "run_status", "运行状态"]),
]

# 允许为空列表/空字典的字段（表示材料中确实没有该类对象）
EMPTY_OK = {"tables", "figures", "equations", "sections", "citations", "references",
            "cross_references", "static_issues", "warnings", "changes", "source_files",
            "compile_errors", "fix_plan", "evidence"}

DEFAULT_FIELDS = [
    {"name": "latex_source", "description": "主 .tex 源码（可编辑）", "type": "string"},
    {"name": "structure", "description": "文档结构：文档类、章节、宏包与对象计数", "type": "object"},
    {"name": "compile", "description": "编译信息：引擎、命令、轮次、成功与否、PDF 路径", "type": "object"},
    {"name": "compile_log", "description": "真实编译日志（或输入提供的日志，注明来源）", "type": "string"},
    {"name": "compile_errors", "description": "编译错误：文件/行/包/根因/修复建议", "type": "array"},
    {"name": "preview", "description": "预览文件信息（PDF/PNG），不可用时明确说明", "type": "object"},
    {"name": "evidence", "description": "关键结论的证据：文件/行/引文", "type": "array"},
]


# ---------------------------------------------------------------------------
# 基础
# ---------------------------------------------------------------------------

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def _norm_key(name):
    return re.sub(r"[\s_\-]+", "", str(name)).lower()


def find_case_file(input_dir):
    """在输入目录中定位 case.json。"""
    input_dir = Path(input_dir)
    for name in ("case.json", "Case.json", "CASE.json"):
        p = input_dir / name
        if p.exists():
            return p
    matches = sorted(glob.glob(str(input_dir / "*.json")))
    hints = tuple(CONTRACT_KEYS) + ("case_id", "caseId", "input_files", "inputFiles",
                                    "task", "materials", "latex_source")
    for m in matches:
        try:
            d = load_json(m)
        except Exception:
            continue
        if isinstance(d, dict) and any(k in d for k in hints):
            return Path(m)
    return None


def find_contract(obj, path=""):
    """递归查找输出契约；返回 (spec, path, key)。"""
    if isinstance(obj, dict):
        for key in CONTRACT_KEYS:
            if key in obj and obj[key]:
                return obj[key], path + "/" + key, key
        for key, val in obj.items():
            found = find_contract(val, path + "/" + str(key))
            if found[0] is not None:
                return found
    elif isinstance(obj, list):
        for i, val in enumerate(obj):
            found = find_contract(val, path + "/%d" % i)
            if found[0] is not None:
                return found
    return None, path, None


def contract_fields(spec):
    """把契约 spec 解析为 [{name, description, type}]。"""
    fields = []
    if spec is None:
        return fields
    if isinstance(spec, str):
        text = spec.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                return contract_fields(json.loads(text))
            except Exception:
                pass
        for line in text.splitlines():
            m = re.match(r"^\s*[-*]?\s*([A-Za-z_一-鿿][\w一-鿿]*)\s*[:：]\s*(.+)$", line)
            if m:
                fields.append({"name": m.group(1), "description": m.group(2).strip(),
                               "type": None})
        return fields
    if isinstance(spec, dict):
        for wrapper in ("fields", "properties", "required", "items"):
            if wrapper in spec and isinstance(spec[wrapper], (dict, list)):
                inner = contract_fields(spec[wrapper])
                if inner:
                    return inner
        for name, val in spec.items():
            if name in ("type", "description", "$schema", "required"):
                continue
            desc, ftype = None, None
            if isinstance(val, str):
                desc = val
            elif isinstance(val, dict):
                desc = val.get("description") or val.get("desc")
                ftype = val.get("type")
            fields.append({"name": name, "description": desc, "type": ftype})
        return fields
    if isinstance(spec, list):
        for item in spec:
            if isinstance(item, str):
                fields.append({"name": item, "description": None, "type": None})
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("id") or item.get("key")
                if name:
                    fields.append({"name": name,
                                   "description": item.get("description") or item.get("desc"),
                                   "type": item.get("type")})
        return fields
    return fields


def resolve_field(name):
    """把契约字段名映射到标准字段；精确匹配优先，其次最长子串。"""
    k = _norm_key(name)
    for std, aliases in ALIASES:
        for alias in aliases:
            if k == _norm_key(alias):
                return std
    best, best_len = None, 0
    for std, aliases in ALIASES:
        for alias in aliases:
            a = _norm_key(alias)
            if a and a in k and len(a) > best_len:
                best, best_len = std, len(a)
    return best


def case_id_of(case, case_path=None):
    top_keys = ("case_id", "caseId", "task_id", "taskId", "uid", "id")
    if isinstance(case, dict):
        for key in top_keys:
            if case.get(key) not in (None, ""):
                return str(case[key])
        for key in ("case_id", "caseId", "task_id", "taskId"):
            found = _find_key(case, key)
            if found not in (None, ""):
                return str(found)
    if case_path:
        return Path(case_path).stem
    return "unknown-case"


def _find_key(obj, key, depth=0):
    if depth > 5:
        return None
    if isinstance(obj, dict):
        if key in obj and obj[key] not in (None, ""):
            return obj[key]
        for v in obj.values():
            found = _find_key(v, key, depth + 1)
            if found not in (None, ""):
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_key(v, key, depth + 1)
            if found not in (None, ""):
                return found
    return None


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip() in ("__FILL__", "TODO", "待填写", "PLACEHOLDER")
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def contract_key_names(case):
    spec, _, _ = find_contract(case)
    return [f["name"] for f in contract_fields(spec)]


# ---------------------------------------------------------------------------
# 生成结果
# ---------------------------------------------------------------------------

def build_result(case, case_path, ctx, spec=None):
    """依据契约与标准分析上下文生成 result.json 草稿。"""
    if spec is None:
        spec, _, _ = find_contract(case)
    fields = contract_fields(spec)
    used_default = False
    if not fields:
        fields = [dict(f) for f in DEFAULT_FIELDS]
        used_default = True

    result = {"case_id": case_id_of(case, case_path)}
    pending = []
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        std = resolve_field(name)
        value = ctx.get(std) if std else None
        if std == "status":
            value = ctx.get("status")
        if not _is_empty(value):
            result[name] = value
        elif std in EMPTY_OK:
            result[name] = [] if std not in ("structure", "compile", "preview",
                                             "citations", "cross_references",
                                             "verification", "uncertainty") else {}
        else:
            result[name] = None
            pending.append(name)

    # 必备元字段（即使契约没写）；compile 是状态判定的依据，必须保留 provenance
    result.setdefault("evidence", ctx.get("evidence") or [])
    result.setdefault("sources", ctx.get("sources") or [])
    result.setdefault("uncertainty", ctx.get("uncertainty") or [])
    if ctx.get("compile") is not None:
        result.setdefault("compile", ctx.get("compile"))
    if ctx.get("verification") is not None:
        result.setdefault("verification", ctx.get("verification"))
    result.setdefault("status", ctx.get("status") or "partial")
    result["pending_fields"] = []
    result["change_log"] = ctx.get("changes") or []

    # 重新计算 pending（含未映射字段；空列表是合法结果时不算待补答）
    pending = []
    for f in fields:
        name = f["name"]
        if name in ("case_id", "caseId"):
            continue
        if name not in result:
            pending.append(name)
        elif _is_empty(result.get(name)) and resolve_field(name) not in EMPTY_OK:
            pending.append(name)
    result["pending_fields"] = pending
    result["status"] = recompute_status(result, pending)
    if pending:
        result["uncertainty"].append({
            "note": "以下契约字段无法从材料自动得出，需 Agent 依据题面与材料补答：%s"
                    % pending})
    return result


def recompute_status(result, pending=None):
    """status 与真实编译状态一致，不把“未编译”写成 success。"""
    if pending is None:
        pending = [n for n in (result.get("pending_fields") or [])
                   if _is_empty(result.get(n))]
    prev = result.get("status")
    if prev in ("failed", "refused"):
        return prev
    if prev == "undetermined":
        return prev
    if pending:
        return "partial"
    compile_info = result.get("compile") if isinstance(result.get("compile"), dict) else None
    if compile_info is None:
        return "success"
    if compile_info.get("executed"):
        return "success" if compile_info.get("success") else "partial"
    # 未由本 Skill 执行编译：无论输入日志是否显示成功，都不能声称本地复现 → partial
    return "partial"


def build_answer_template(case, result):
    """为 pending_fields 生成补答模板。"""
    names = contract_key_names(case) or list(result.get("pending_fields") or [])
    pending = [n for n in names if _is_empty(result.get(n))]
    descriptions = {}
    spec, _, _ = find_contract(case)
    for f in contract_fields(spec):
        descriptions[f["name"]] = f.get("description")
    template = {
        "_instructions": "逐字段填写答案（不要留 null）。evidence 中给出 path/file + line + quote，"
                         "quote 必须从对应源文件或编译日志原样复制。完成后运行："
                         "python3 scripts/contract.py apply --result <result.json> "
                         "--patch <本文件> --case <case.json>",
        "_field_descriptions": {n: descriptions.get(n) for n in pending},
        "_hints": {n: "先读 /app/work/case_brief.md、/app/output/fix_plan.md 与分析 JSON；"
                      "需要定位时用 scripts/query.py" for n in pending},
        "evidence": [],
    }
    for n in pending:
        template[n] = None
    return template


# ---------------------------------------------------------------------------
# 合并与校验
# ---------------------------------------------------------------------------

def apply_patch(result, patch, case=None):
    """合并 Agent 补答；只接受契约字段与元字段。"""
    allowed = set(contract_key_names(case)) if case else None
    meta = {"evidence", "sources", "uncertainty", "changes", "change_log",
            "status", "compile", "verification", "preview", "case_id", "caseId"}
    skipped = []
    for key, value in patch.items():
        if key.startswith("_"):
            continue
        if allowed is not None and key not in allowed and key not in meta:
            skipped.append(key)
            continue
        if key in ("evidence", "sources", "uncertainty", "changes") and isinstance(value, list):
            existing = result.get(key)
            if isinstance(existing, list):
                existing.extend(value)
            else:
                result[key] = value
        elif key in ("compile", "verification", "preview") and isinstance(value, dict):
            if isinstance(result.get(key), dict):
                result[key].update(value)
            else:
                result[key] = value
        elif key == "status":
            if value in STATUS_VALUES:
                result["status"] = value
        elif key == "change_log" and isinstance(value, list):
            result.setdefault("change_log", []).extend(value)
        else:
            result[key] = value
    names = contract_key_names(case) if case else []
    if names:
        pending = [n for n in names
                   if n not in result or (_is_empty(result.get(n))
                                          and resolve_field(n) not in EMPTY_OK)]
    else:
        pending = [n for n in (result.get("pending_fields") or [])
                   if n not in result or (_is_empty(result.get(n))
                                          and resolve_field(n) not in EMPTY_OK)]
    result["pending_fields"] = pending
    result["status"] = recompute_status(result, pending)
    log = result.get("change_log")
    if not isinstance(log, list):
        log = []
    log.append({"action": "apply_patch", "keys": sorted(patch.keys()),
                "skipped": skipped,
                "at": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    result["change_log"] = log
    return result


def _norm_quote(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _corpus_from_ctx(ctx):
    corpus = {}
    if not isinstance(ctx, dict):
        return corpus
    for key in ("corpus", "texts"):
        val = ctx.get(key)
        if isinstance(val, dict):
            for k, v in val.items():
                if isinstance(v, str):
                    corpus[k] = v
    return corpus


def validate(result, case=None, ctx=None):
    """校验契约字段、状态、证据可回查性与诚实性。"""
    errors, warnings = [], []
    names = contract_key_names(case) if case else []
    cid = result.get("case_id")
    if not cid:
        errors.append("缺少 case_id")
    missing = [n for n in names if n not in result]
    empty = []
    for n in names:
        if _is_empty(result.get(n)):
            std = resolve_field(n)
            if std in EMPTY_OK:
                warnings.append("字段 `%s` 为空（材料中未发现该类对象）" % n)
            else:
                empty.append(n)
    if missing:
        errors.append("缺少契约字段：%s" % missing)
    status = result.get("status")
    if status not in STATUS_VALUES:
        errors.append("status 非法：%r（允许：%s）" % (status, sorted(STATUS_VALUES)))
    if empty:
        if status == "success":
            errors.append("status=success 但契约字段为空：%s" % empty)
        else:
            warnings.append("status=%s，以下字段为空（需在 uncertainty 说明原因）：%s"
                            % (status, empty))
    blob = json.dumps(result, ensure_ascii=False)
    for ph in ("__FILL__", "TODO", "待填写", "PLACEHOLDER"):
        if ph in blob:
            warnings.append("结果中仍含占位符：%s" % ph)

    # 证据回查
    evidence = result.get("evidence") or []
    if names and not evidence:
        warnings.append("没有 evidence 记录，关键结论不可回查")
    corpus = _corpus_from_ctx(ctx)
    unverified, wrong_file = [], []
    if corpus:
        for e in evidence:
            if not isinstance(e, dict):
                continue
            quote = e.get("quote")
            if not quote:
                continue
            path = e.get("path") or e.get("file") or e.get("source")
            target = None
            if path:
                pnorm = str(path).replace("\\", "/").lstrip("./")
                for k, text in corpus.items():
                    knorm = str(k).replace("\\", "/").lstrip("./")
                    if knorm == pnorm or knorm.endswith("/" + pnorm) or \
                            Path(knorm).name == Path(pnorm).name:
                        target = text
                        break
            nq = _norm_quote(quote)
            if target is not None:
                if nq not in _norm_quote(target):
                    # 跨行引文可能因换行失败，再按去空行比较
                    compact = re.sub(r"\s+", "", target)
                    if re.sub(r"\s+", "", str(quote)) not in compact:
                        wrong_file.append({"path": path, "quote": str(quote)[:80]})
            else:
                if not any(nq in _norm_quote(t) for t in corpus.values()):
                    unverified.append({"path": path, "quote": str(quote)[:80]})
    if wrong_file:
        warnings.append("以下证据 quote 未能在指定文件中找到：%s" % wrong_file[:5])
    if unverified:
        warnings.append("以下证据 quote 未能在任何材料中找到（可能跨行/需人工复核）：%s"
                        % unverified[:5])

    # 诚实性检查
    compile_info = result.get("compile") if isinstance(result.get("compile"), dict) else None
    if compile_info:
        if compile_info.get("executed") and not compile_info.get("log_path"):
            errors.append("compile.executed=true 但没有真实日志路径")
        if compile_info.get("executed") and compile_info.get("success") and not compile_info.get("pdf_path"):
            errors.append("compile.success=true 但没有 PDF 产物")
        if compile_info.get("available") is False and compile_info.get("pdf_path"):
            errors.append("TeX 引擎不可用却声称有 PDF 产物")
        if compile_info.get("log_source") == "input":
            warnings.append("compile_log 来自输入材料（未由本 Skill 重新编译）；"
                            "uncertainty 应说明未本地复现")
        if not compile_info.get("executed"):
            if not (result.get("uncertainty") or []):
                warnings.append("未执行编译且 uncertainty 为空；应说明原因（如引擎不可用）")
    preview = result.get("preview")
    if isinstance(preview, dict):
        p = preview.get("path") or preview.get("pdf_path")
        if p and not Path(str(p)).exists():
            warnings.append("preview.path 指向的文件不存在：%s" % p)
        if preview.get("available") is False and not preview.get("reason"):
            warnings.append("preview.available=false 但没有 reason")
    if status == "success" and compile_info and not compile_info.get("executed"):
        warnings.append("status=success 但编译未由本 Skill 执行；请确认依据")
    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "missing_fields": missing,
        "empty_fields": empty,
        "pending_fields": result.get("pending_fields") or [],
        "evidence_checked": len(evidence),
        "evidence_unverified": len(unverified) + len(wrong_file),
    }
    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def discover(case_path):
    case = load_json(case_path)
    spec, path, key = find_contract(case)
    fields = contract_fields(spec)
    return {
        "case_file": str(case_path),
        "case_id": case_id_of(case, case_path),
        "contract_key": key,
        "contract_path": path,
        "fields": fields,
        "used_default": not bool(fields),
    }


def main():
    ap = argparse.ArgumentParser(description="输出契约适配与校验")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("discover", help="打印 case.json 中的输出契约")
    p.add_argument("--case", required=True)

    p = sub.add_parser("apply", help="合并 Agent 答案补丁")
    p.add_argument("--result", required=True)
    p.add_argument("--patch", required=True)
    p.add_argument("--case", default=None)

    p = sub.add_parser("validate", help="校验 result.json")
    p.add_argument("--result", required=True)
    p.add_argument("--case", default=None)
    p.add_argument("--work", default=None,
                   help="work 目录（读取 analysis.json 建立证据语料）")

    p = sub.add_parser("answer-template", help="为 pending_fields 生成补答模板")
    p.add_argument("--case", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--out", required=True)

    args = ap.parse_args()
    if args.cmd == "discover":
        print(json.dumps(discover(args.case), ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "apply":
        result = load_json(args.result)
        patch = load_json(args.patch)
        case = load_json(args.case) if args.case else None
        result = apply_patch(result, patch, case)
        save_json(args.result, result)
        print(json.dumps({"ok": True, "status": result.get("status"),
                          "pending_fields": result.get("pending_fields")},
                         ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "answer-template":
        result = load_json(args.result)
        case = load_json(args.case)
        template = build_answer_template(case, result)
        save_json(args.out, template)
        print(json.dumps({"ok": True, "out": args.out,
                          "pending_fields": [k for k in template if not k.startswith("_")]},
                         ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "validate":
        result = load_json(args.result)
        case = load_json(args.case) if args.case else None
        ctx = {}
        if args.work:
            corpus = {}
            for p in Path(args.work).rglob("*.json"):
                if p.name.endswith(".parse.json") or p.name == "analysis.json":
                    continue
                try:
                    d = load_json(p)
                except Exception:
                    continue
                if isinstance(d, dict) and isinstance(d.get("texts"), dict):
                    corpus.update(d["texts"])
            ctx["corpus"] = corpus
        report = validate(result, case, ctx)
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if report["ok"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
