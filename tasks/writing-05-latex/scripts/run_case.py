#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
赛题运行时入口：读取 /input/case.json 与 LaTeX 工程材料，生成可复核结果。

流程：
1. 定位 case.json / task.md / LaTeX 工程（.tex/.bib/.cls/.sty/日志/预览）
2. 复制到 /app/work/build 并做静态分析（章节/公式/表格/图/引用/交叉引用/宏包）
3. 检测并执行真实编译（latexmk → pdflatex → xelatex → lualatex → tectonic）
4. 解析真实编译日志（或输入提供的日志，明确 provenance），生成错误根因与修复建议
5. 输出可编辑源码、日志、预览与 /app/output/result.json（契约字段）
6. 生成 case_brief.md、fix_plan.md、answers.template.json

用法：
  python3 run_case.py --input /input --output /app/output --work /app/work
  python3 run_case.py --input /app/output/latex --project-dir /app/output/latex \
      --no-copy-source --output /app/output --work /app/work
"""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import latex_analyzer as la  # noqa: E402
import contract as contract_mod  # noqa: E402


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def collect_sources(project, case_path, task_path, log_path, preview_path):
    """记录输入来源与 SHA-256。"""
    sources = []
    roots = {Path(project.get("root") or ".")}
    seen = set()

    def add(path, role):
        p = Path(path)
        if not p.exists() or p.is_dir():
            return
        key = str(p.resolve())
        if key in seen:
            return
        seen.add(key)
        try:
            size = p.stat().st_size
        except Exception:
            size = None
        sources.append({"path": str(p), "role": role, "bytes": size,
                        "sha256": la.sha256_file(p)})

    if case_path:
        add(case_path, "case")
    if task_path:
        add(task_path, "task")
    for rel in (project.get("tex_files") or []):
        add(rel, "tex")
    for rel in (project.get("bib_files") or []):
        add(rel, "bib")
    for rel in (project.get("bbl_files") or []):
        add(rel, "bbl")
    for rel in (project.get("support_files") or []):
        add(rel, "support")
    if project.get("provided_log_path"):
        add(project["provided_log_path"], "provided_log")
    if log_path:
        add(log_path, "compile_log")
    if preview_path:
        add(preview_path, "preview")
    return sources


def copy_output_source(build_dir, out_latex, refresh=False):
    """把可编辑工程镜像到 /app/output/latex；已有修改记录时默认不覆盖。"""
    build_dir = Path(build_dir)
    out_latex = Path(out_latex)
    marker = out_latex / "changes.json"
    if out_latex.exists() and marker.exists() and not refresh:
        return str(out_latex), False
    if out_latex.exists():
        shutil.rmtree(out_latex)
    out_latex.mkdir(parents=True, exist_ok=True)
    copied = 0
    for p in sorted(build_dir.rglob("*")):
        if p.is_dir():
            continue
        rel = p.relative_to(build_dir)
        if any(part in la.SKIP_DIRS for part in rel.parts):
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
        try:
            shutil.copy2(p, target)
            copied += 1
        except Exception:
            continue
    return str(out_latex), True


def build_fix_plan(diag, analysis):
    """按优先级生成修复步骤。"""
    steps = []
    seen = set()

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
    for iss in analysis.get("issues") or []:
        if iss["severity"] == "error":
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
    for iss in analysis.get("issues") or []:
        if iss["severity"] == "warning":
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
                                             "本 Skill 编译" if compile_info.get("log_source") == "compile"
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
    c = analysis.get("counts") or {}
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
    lines.append("python3 \"$SKILL_DIR/scripts/run_case.py\" --input /input --output /app/output --work /app/work")
    lines.append("# 修复 /app/output/latex 后重新检查（不覆盖已修改源码）")
    lines.append("python3 \"$SKILL_DIR/scripts/run_case.py\" --input /input --project-dir /app/output/latex \\")
    lines.append("  --no-copy-source --output /app/output --work /app/work")
    lines.append("# 应用补丁（示例见 /app/output/fixes.template.json）")
    lines.append("python3 \"$SKILL_DIR/scripts/patch_tex.py\" --project /app/output/latex \\")
    lines.append("  --patches /app/output/fixes.json --report /app/output/changes.json")
    lines.append("```")
    lines.append("")
    section_no += 1
    lines.append("## %d. 产物" % section_no)
    for k, v in out_paths.items():
        lines.append("- %s: `%s`" % (k, v))
    lines.append("")
    return "\n".join(lines)


def make_evidence(analysis, diag, texts, log_rel, main_rel, compile_info=None):
    """生成可回查证据：优先引用源码行，其次引用日志上下文。"""
    ev = []
    seen = set()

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
        if text and line and 1 <= int(line) <= len(text.splitlines()):
            return text.splitlines()[int(line) - 1].strip()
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
    for iss in (analysis.get("issues") or []):
        if iss["severity"] != "error":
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
        first = next((l for l in texts[main_rel].splitlines() if l.strip()), "")
        add("structure", main_rel, 1, first)
    for c in (analysis.get("citations") or []):
        if not c.get("keys"):
            continue
        q = source_line(c.get("file"), c.get("line"))
        if q:
            add("citations", c["file"], c.get("line"), q)
        if len([x for x in ev if x["field"] == "citations"]) >= 3:
            break
    # 表格/公式/图：让“结构正确”也有可回查依据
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
    # 编译成功：引用真实日志中的输出行（不伪造）
    if compile_info and compile_info.get("executed") and compile_info.get("success"):
        log_text = texts.get(log_rel, "")
        for needle in ("Output written on", "Writing `", "Writing \\`"):
            hit = next((l.strip() for l in log_text.splitlines() if needle in l), None)
            if hit:
                add("compile", log_rel, None, hit)
                break
    return ev


def build_uncertainty(project, compile_info, diag, analysis, truncated):
    unc = []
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
        unc.append({"note": "compile_log 来自输入材料（平台提供），不是本 Skill 重新编译产生；"
                            "静态分析与源码结构由本 Skill 计算，二者需分别看待。"})
    if compile_info.get("executed") and compile_info.get("success"):
        unc.append({"note": "编译成功不等于内容正确：公式含义、表格数值与交叉引用语义仍需人工核对；"
                            "本 Skill 只验证可编译性与结构一致性。"})
    if diag and diag.get("cascade_count"):
        unc.append({"note": "日志中有 %d 条级联错误，已标记 cascade_of；修复应按第一个根因错误进行，"
                            "不要逐条处理级联信息。" % diag["cascade_count"]})
    if analysis.get("brace_issues"):
        unc.append({"note": "花括号平衡检查为启发式，可能把 verbatim/注释中的括号计入误差；"
                            "以编译器报错为准。"})
    if analysis.get("issues"):
        n = len(analysis["issues"])
        unc.append({"note": "静态检查含 %d 条启发式结果（宏包来源、模板必填项、列数等）；"
                            "编译通过后可忽略被模板覆盖的提示。" % n})
    if truncated:
        unc.append({"note": "主源码超过 300KB，result.latex_source 已截断；完整源码见 /app/output/latex/。"})
    if not project.get("main_text"):
        unc.append({"note": "未发现可识别的 LaTeX 主文件（含 \\documentclass）。"})
    return unc


def main():
    ap = argparse.ArgumentParser(description="LaTeX 写作与编译案例入口")
    ap.add_argument("--input", required=True, help="输入目录（含 case.json/task.md/工程材料）")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--project-dir", default=None,
                    help="直接指定工程目录（如 /app/output/latex，用于修复后重检）")
    ap.add_argument("--no-copy-source", action="store_true",
                    help="不覆盖 /app/output/latex（配合 --project-dir 使用）")
    ap.add_argument("--refresh-source", action="store_true",
                    help="即使已有 changes.json 也覆盖 /app/output/latex")
    ap.add_argument("--no-compile", action="store_true")
    ap.add_argument("--engine", default=None,
                    choices=["latexmk", "pdflatex", "xelatex", "lualatex", "tectonic"])
    ap.add_argument("--timeout", type=int, default=180)
    args = ap.parse_args()

    t0 = time.time()
    input_dir = Path(args.input)
    out_dir = Path(args.output)
    work_dir = Path(args.work)
    for d in (out_dir, work_dir, out_dir / "logs", out_dir / "preview",
              work_dir / "analysis"):
        d.mkdir(parents=True, exist_ok=True)

    case_path = contract_mod.find_case_file(input_dir)
    case = load_json(case_path) if case_path else {}
    task_path = input_dir / "task.md"
    task_text = read_text(task_path) if task_path.exists() else ""

    source_root = Path(args.project_dir) if args.project_dir else input_dir
    project = la.discover_project(source_root, case)
    # 修复后重检时，case 中的相对路径（日志/预览）应按 /input 解析，而非输出目录
    if source_root.resolve() != input_dir.resolve():
        if not project.get("preview_path"):
            for key in ("preview", "preview_path", "compiled_pdf", "pdf", "output_pdf"):
                val = case.get(key) if isinstance(case, dict) else None
                if isinstance(val, dict):
                    val = val.get("path")
                if isinstance(val, str) and val.strip():
                    cand = Path(val)
                    if not cand.is_absolute():
                        cand = input_dir / cand
                    if cand.exists():
                        project["preview_path"] = str(cand)
                        break
        if not project.get("provided_log_path"):
            for key in ("compile_log_path", "log_path"):
                val = case.get(key) if isinstance(case, dict) else None
                if isinstance(val, str) and val.strip():
                    cand = Path(val)
                    if not cand.is_absolute():
                        cand = input_dir / cand
                    if cand.exists():
                        project["provided_log_path"] = str(cand)
                        if not project.get("provided_log"):
                            project["provided_log"] = read_text(cand)
                        break
    build_dir = work_dir / "build"
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir, main_rel, copied = la.materialize_project(project, build_dir)

    # 分析实际参与编译的副本，保证行号与源码一致
    build_project = la.discover_project(build_dir, {})
    analysis = la.analyze_project(build_project)
    analysis_path = work_dir / "analysis" / "analysis.json"
    analysis_path.parent.mkdir(parents=True, exist_ok=True)
    save_analysis = dict(analysis)
    save_analysis["project_root"] = str(build_dir)
    analysis_path.write_text(json.dumps(save_analysis, ensure_ascii=False, indent=1),
                             encoding="utf-8")

    # 输出可编辑源码
    out_latex = out_dir / "latex"
    if args.no_copy_source:
        out_latex_str = str(out_latex) if out_latex.exists() else str(build_dir)
    else:
        out_latex_str, _ = copy_output_source(build_dir, out_latex,
                                              refresh=args.refresh_source)

    # 引擎提示：case 显式声明 > 源码特征（fontspec/unicode-math/ctex）
    engine_hint = None
    for key in ("engine", "compiler", "tex_engine", "latex_engine"):
        val = case.get(key) if isinstance(case, dict) else None
        if isinstance(val, str):
            low = val.strip().lower()
            for cand in ("xelatex", "lualatex", "pdflatex", "latexmk", "tectonic"):
                if cand in low:
                    engine_hint = cand
                    break
        if engine_hint:
            break
    if not engine_hint:
        engine_hint = la.guess_engine(read_text(build_dir / main_rel))

    # 编译（没有主源码时不做无意义的编译尝试）
    if not project.get("main_text") and not (build_dir / main_rel).exists():
        compile_info = {
            "available": bool(la.detect_engines().get("latexmk") or
                              la.detect_engines().get("pdflatex") or
                              la.detect_engines().get("tectonic")),
            "executed": False, "engine": None, "log_source": "none",
            "reason": "未发现可识别的 LaTeX 主文件（含 \\documentclass），跳过编译",
        }
    elif args.no_compile:
        compile_info = {"available": bool(la.detect_engines().get("pdflatex") or
                                          la.detect_engines().get("latexmk") or
                                          la.detect_engines().get("tectonic")),
                        "executed": False, "engine": None,
                        "reason": "按 --no-compile 跳过编译", "log_source": "none"}
    else:
        compile_info = la.compile_project(build_dir, main_rel, timeout=args.timeout,
                                          prefer=args.engine or engine_hint)

    log_text = ""
    log_source_path = None
    if compile_info.get("executed"):
        if compile_info.get("log_path") and Path(compile_info["log_path"]).exists():
            log_text = read_text(compile_info["log_path"])
            log_source_path = compile_info["log_path"]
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

    provided_diag = None
    if project.get("provided_log"):
        provided_diag = la.parse_compile_log(project["provided_log"],
                                             project.get("provided_log_path"))

    diag = la.parse_compile_log(log_text, log_source_path) if log_text else None
    if diag:
        compile_info["tex_version"] = diag.get("tex_version") or compile_info.get("version")
        compile_info["document_class_log"] = diag.get("document_class_log")
        compile_info["package_versions"] = diag.get("package_versions")

    # 预览处理
    preview = {"available": False,
               "reason": "未生成预览：本机无 TeX 引擎或编译未成功"}
    preview_png = None
    preview_pdf = None
    if compile_info.get("executed") and compile_info.get("pdf_path") \
            and Path(compile_info["pdf_path"]).exists():
        src_pdf = Path(compile_info["pdf_path"])
        target_pdf = out_dir / "preview" / "main.pdf"
        shutil.copy2(src_pdf, target_pdf)
        preview_pdf = str(target_pdf)
        preview_png = la.render_preview(target_pdf, out_dir / "preview")
        preview = {"available": True, "kind": "pdf", "path": str(target_pdf),
                   "png_path": preview_png, "pages": compile_info.get("pdf_pages"),
                   "bytes": target_pdf.stat().st_size,
                   "sha256": la.sha256_file(target_pdf),
                   "rendered_from": "compile",
                   "engine": compile_info.get("engine")}
    elif project.get("preview_path") and Path(project["preview_path"]).exists():
        src = Path(project["preview_path"])
        ext = src.suffix.lower() or ".pdf"
        target = out_dir / "preview" / ("external" + ext)
        shutil.copy2(src, target)
        if ext == ".pdf":
            preview_pdf = str(target)
            preview_png = la.render_preview(target, out_dir / "preview")
            preview = {"available": True, "kind": "pdf", "path": str(target),
                       "png_path": preview_png, "pages": la.pdf_pages(target),
                       "bytes": target.stat().st_size,
                       "sha256": la.sha256_file(target),
                       "rendered_from": "provided_input"}
        else:
            preview = {"available": True, "kind": ext.lstrip("."), "path": str(target),
                       "png_path": None, "bytes": target.stat().st_size,
                       "sha256": la.sha256_file(target),
                       "rendered_from": "provided_input"}

    # 日志落盘（.txt；.log 不能作为 Skill 资源，但运行时也统一用 txt 便于复查）
    log_rel = None
    if log_text:
        log_rel = "logs/compile.txt"
        header = ("%% provenance: %s\n%% engine: %s\n%% commands: %s\n%% source: %s\n"
                  % ("compile" if compile_info.get("log_source") == "compile" else "input",
                     compile_info.get("engine"),
                     " ; ".join(compile_info.get("commands") or []),
                     log_source_path or "input"))
        (out_dir / log_rel).write_text(header + log_text, encoding="utf-8")
        compile_info["log_path"] = str(out_dir / log_rel)
        if diag:
            diag["log_path"] = str(out_dir / log_rel)
        if provided_diag:
            provided_diag["log_path"] = str(out_dir / log_rel)

    # 提供一个“输入日志”的成功判断（不冒充本地编译）
    if provided_diag is not None:
        compile_info["provided_log_present"] = True
        compile_info["provided_success"] = not provided_diag.get("fatal") and \
            provided_diag.get("root_error_count", 0) == 0
        compile_info["provided_error_count"] = provided_diag.get("root_error_count", 0)
    compile_info["preview_verified"] = bool(preview.get("available") and
                                            preview.get("path") and
                                            Path(preview["path"]).exists())

    truncated = False
    main_path = build_dir / main_rel
    main_text = read_text(main_path) if main_path.exists() else ""
    if len(main_text) > 300_000:
        main_text = main_text[:300_000] + "\n% [TRUNCATED IN result.json; full source in /app/output/latex/]"
        truncated = True

    # 文本语料：证据回查
    texts = {}
    for rel in (project.get("tex_files") or []):
        try:
            r = la.rel_posix(Path(rel), project["root"])
            texts[r] = read_text(build_dir / r)
        except Exception:
            pass
    for rel in (project.get("bib_files") or []):
        try:
            r = la.rel_posix(Path(rel), project["root"])
            texts[r] = read_text(build_dir / r)
        except Exception:
            pass
    for rel in (project.get("bbl_files") or []):
        try:
            r = la.rel_posix(Path(rel), project["root"])
            texts[r] = read_text(build_dir / r)
        except Exception:
            pass
    for rel, content in (project.get("inline_tex") or {}).items():
        texts.setdefault(rel, content)
    for rel, content in (project.get("inline_bib") or {}).items():
        texts.setdefault(rel, content)
    if log_rel:
        texts[log_rel] = log_text
    (work_dir / "corpus.json").write_text(
        json.dumps({"texts": texts}, ensure_ascii=False, indent=0), encoding="utf-8")

    evidence = make_evidence(analysis, diag, texts, log_rel or "logs/compile.txt",
                             main_rel, compile_info)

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
    warnings_all.extend([{"category": iss["category"], "message": iss["message"],
                          "file": iss["file"], "line": iss["line"],
                          "source": "static"}
                         for iss in (analysis.get("issues") or [])
                         if iss["severity"] == "warning"])
    compile_errors = (diag or {}).get("errors") or [
        {**iss, "source": "static"} for iss in (analysis.get("issues") or [])
        if iss["severity"] == "error"]
    if not log_text:
        log_text = ("未生成编译日志：%s。\n"
                    "本 Skill 不会伪造日志；静态分析见 analysis.json。"
                    % ((compile_info.get("reason") or "未执行编译")))
        if log_rel is None:
            log_rel = "logs/compile.txt"
            (out_dir / log_rel).write_text(log_text, encoding="utf-8")
            texts[log_rel] = log_text
    fix_steps = build_fix_plan(diag or provided_diag, analysis)
    uncertainty = build_uncertainty(project, compile_info, diag or provided_diag,
                                    analysis, truncated)

    # 变更记录（patch_tex.py 写入 /app/output/latex/changes.json）
    changes = []
    for cand in (Path(out_latex_str) / "changes.json", build_dir / "changes.json"):
        if cand.exists():
            try:
                d = load_json(cand)
                changes = d.get("changes") if isinstance(d, dict) else d
                if isinstance(changes, list):
                    break
            except Exception:
                continue

    sources = collect_sources(project, case_path, task_path if task_path.exists() else None,
                              log_source_path, preview_pdf)

    # 状态（契约字段是否齐全由 contract.build_result 再算）
    if not main_text:
        status = "undetermined"
    elif compile_info.get("executed"):
        status = "success" if compile_info.get("success") else "partial"
    else:
        status = "partial"

    ctx = {
        "latex_source": main_text,
        "main_file": main_rel,
        "compile_success": compile_info.get("success") if compile_info.get("executed") else None,
        "error_count": (diag or {}).get("root_error_count") if diag else counts.get("errors"),
        "warning_count": (len((diag or {}).get("warnings") or []) if diag
                          else counts.get("warnings")),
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
        },
        "evidence": evidence,
        "uncertainty": uncertainty,
        "sources": sources,
        "status": status,
        "corpus": texts,
        "texts": texts,
    }

    case_data = case if isinstance(case, dict) else {}
    result = contract_mod.build_result(case_data, case_path, ctx)
    # 元字段始终保留
    result.setdefault("evidence", evidence)
    result.setdefault("sources", sources)
    result.setdefault("uncertainty", uncertainty)

    out_result = out_dir / "result.json"
    out_result.write_text(json.dumps(result, ensure_ascii=False, indent=1),
                          encoding="utf-8")

    # 修复计划与补丁模板
    fix_md = render_fix_plan_md(result.get("case_id", "unknown"), main_rel, analysis,
                                compile_info, diag, fix_steps,
                                {"可编辑源码": out_latex_str,
                                 "编译日志": str(out_dir / log_rel) if log_rel else "无",
                                 "预览": preview.get("path") or "无",
                                 "结果": str(out_result)})
    (out_dir / "fix_plan.md").write_text(fix_md, encoding="utf-8")
    (out_dir / "fix_plan.json").write_text(json.dumps(fix_steps, ensure_ascii=False,
                                                      indent=1), encoding="utf-8")
    (out_dir / "fixes.template.json").write_text(json.dumps({
        "_instructions": "按 fix_plan.md 填写补丁后运行 patch_tex.py；old 必须在目标文件中唯一匹配。",
        "patches": [{"file": s.get("file") or main_rel, "line": s.get("line"),
                     "old": "替换前原文（可留空表示按 line 插入）",
                     "new": "替换后内容", "rationale": s.get("fix") or ""}
                    for s in fix_steps[:3]]}, ensure_ascii=False, indent=1),
        encoding="utf-8")

    # 补答模板
    template = contract_mod.build_answer_template(case_data, result)
    (work_dir / "answers.template.json").write_text(
        json.dumps(template, ensure_ascii=False, indent=1), encoding="utf-8")

    # 简报
    brief = _render_brief(result, analysis, compile_info, diag or provided_diag,
                          fix_steps, project, main_rel, out_latex_str, out_result,
                          preview, template, work_dir)
    (work_dir / "case_brief.md").write_text(brief, encoding="utf-8")

    summary = {
        "ok": True,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "main_file": main_rel,
        "engine": compile_info.get("engine"),
        "compile_executed": compile_info.get("executed"),
        "compile_success": compile_info.get("success"),
        "compile_log_source": compile_info.get("log_source"),
        "pdf": compile_info.get("pdf_path"),
        "preview": preview.get("path"),
        "static_errors": counts.get("errors"),
        "static_warnings": counts.get("warnings"),
        "compile_root_errors": (diag or {}).get("root_error_count"),
        "pending_fields": result.get("pending_fields"),
        "outputs": {"result": str(out_result), "analysis": str(analysis_path),
                    "source": out_latex_str, "fix_plan": str(out_dir / "fix_plan.md"),
                    "brief": str(work_dir / "case_brief.md")},
        "elapsed_s": round(time.time() - t0, 2),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


def _env_counts(envs):
    out = {}
    for e in envs:
        name = e.get("name")
        if name:
            out[name] = out.get(name, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0]))[:30])


def _render_brief(result, analysis, compile_info, diag, fix_steps, project, main_rel,
                  out_latex, out_result, preview, template, work_dir):
    c = analysis.get("counts") or {}
    lines = ["# 案例简报（LaTeX 写作与编译）", "",
             "- case_id: `%s`" % result.get("case_id"),
             "- 状态: `%s`；pending_fields: %s"
             % (result.get("status"), result.get("pending_fields") or []),
             "- 主文件: `%s`" % main_rel,
             "- 可编辑源码: `%s`" % out_latex,
             "- 结果: `%s`" % out_result,
             ""]
    lines.append("## 发现")
    lines.append("- TeX 文件 %s，Bib 文件 %s，BBL 文件 %s，支撑文件 %s，输入日志 %s，预览 %s"
                 % (c.get("tex_files"), c.get("bib_files"), c.get("bbl_files"),
                    len(project.get("support_files") or []),
                    "有" if (project.get("provided_log") or
                             compile_info.get("log_source") == "input") else "无",
                    "有" if preview.get("available") else "无"))
    lines.append("- 章节 %s，公式 %s，表格 %s，图 %s，标签 %s，引用 %s，文献条目 %s（含 .bbl）"
                 % (c.get("sections"), c.get("equations"), c.get("tables"), c.get("figures"),
                    c.get("labels"), c.get("citations"), c.get("bib_entries")))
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
                                   "evidence", "_contract")])
    lines.append("- 待补答: %s（见 answers.template.json）" % (result.get("pending_fields") or []))
    lines.append("")
    lines.append("## 下一步")
    lines.append("1. 读 `%s` 与 `fix_plan.md`。" % (work_dir / "analysis" / "analysis.json"))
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


if __name__ == "__main__":
    raise SystemExit(main())
