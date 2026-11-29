#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Skill 内置自测：不依赖外部文件、不联网、不编译。

覆盖：
- 编译日志错误分类、文件/行定位、级联标记
- verbatim / \verb 遮蔽，避免把示例命令当真实结构
- 条件分支中的重复宏包不误报冲突
- .bbl 作为文献来源，避免误报 missing citation
- 表格列数不一致检测
- 契约草稿 / 补答 / 校验闭环
- patch_tex 的安全匹配与越界拒绝

用法：
  python3 scripts/selftest.py
  python3 scripts/selftest.py --json
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import latex_analyzer as la  # noqa: E402
import contract as cm  # noqa: E402
import patch_tex as pt  # noqa: E402

RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append({"test": name, "ok": bool(condition), "detail": str(detail)[:500]})
    return bool(condition)


def test_log_categories():
    cases = [
        ("! LaTeX Error: File `siunitx.sty' not found.", "missing_package"),
        ("! LaTeX Error: File `elsarticle.cls' not found.", "missing_class"),
        ("! Undefined control sequence.", "undefined_control_sequence"),
        ("! Missing $ inserted.", "math_mode"),
        ("! Missing } inserted.", "brace_mismatch"),
        ("! LaTeX Error: Environment align undefined.", "environment_mismatch"),
        ("! LaTeX Error: \\begin{table} on input line 24 ended by \\end{document}.", "environment_mismatch"),
        ("! Extra alignment tab has been changed to \\cr.", "table_alignment"),
        ("! LaTeX Error: Something's wrong--perhaps a missing \\item.", "list_structure"),
        ("! LaTeX Error: There's no line here to end.", "line_break"),
        ("! LaTeX Error: Command \\foo already defined.", "macro_conflict"),
        ("! LaTeX Error: Option clash for package hyperref.", "package_option"),
        ("! Package inputenc Error: Unicode character – (U+2013) not set up for use with LaTeX.", "encoding"),
        ("! Font \\foo not found.", "font"),
        ("! TeX capacity exceeded, sorry [main memory size=5000000].", "capacity"),
        ("! I can't find file `main.tex'.", "missing_file"),
        ("! LaTeX Error: Unknown graphics extension: .eps.", "graphics"),
        ("! LaTeX Error: Can be used only in preamble.", "preamble"),
        ("! Emergency stop.", "terminal"),
        ("! pdfTeX error (font expansion): auto expansion is only possible with scalable fonts.", "pdf_output"),
        ("! LaTeX Error: \\include cannot be nested.", "include"),
        ("! Package hyperref Error: Wrong DVI mode driver option `ps2pdf',", "hyperref_driver"),
    ]
    bad = [(m, want, la._category_of(m)) for m, want in cases if la._category_of(m) != want]
    check("log: 22 类错误分类", not bad, bad)
    for m, _ in cases:
        r = la._error_template(m, ["l.10 \\foo"], "main.tex", 10)
        check("log: 根因/修复模板四元组 - %s" % m[:28], len(r) == 4, r)


def test_log_diagnosis():
    log = """This is pdfTeX
(./main.tex
(./sections/method.tex
! Undefined control sequence.
l.18 \\toprule
! Extra alignment tab has been changed to \\cr.
<recently read> \\cr
l.27 A & B & C & D \\\\
LaTeX Warning: Reference `fig:x' on page 1 undefined on input line 30.
LaTeX Warning: Citation `smith2024' on page 1 undefined on input line 12.
! LaTeX Error: File `siunitx.sty' not found.

! Emergency stop.
l.8 \\usepackage{siunitx}
! LaTeX Error: Something's wrong--perhaps a missing \\item.
l.44 \\end{itemize}
No pages of output.
"""
    d = la.parse_compile_log(log, "main.log")
    check("log: 根因错误计数", d["root_error_count"] == 3, d["root_error_count"])
    check("log: 级联错误标记（Emergency stop + 后续错误）",
          d["cascade_count"] == 2 and all(e.get("is_cascade") for e in d["errors"][-2:]),
          d["cascade_count"])
    check("log: 文件定位", d["errors"][0]["file"] == "sections/method.tex",
          d["errors"][0]["file"])
    check("log: 行号定位", d["errors"][0]["line"] == 18, d["errors"][0]["line"])
    check("log: undefined reference 提取", d["undefined_references"] == ["fig:x"],
          d["undefined_references"])
    check("log: undefined citation 提取", d["undefined_citations"] == ["smith2024"],
          d["undefined_citations"])
    check("log: fatal 标记", d["fatal"] is True, d["fatal"])


TEX_MASK = r"""\documentclass{article}
\usepackage{amsmath}
\ifpdf
 \usepackage[pdftex]{hyperref}
\else
 \usepackage[ps2pdf]{hyperref}
\fi
\begin{document}
See \verb|\begin{document}| in the example.
\begin{verbatim}
\begin{equation}\label{fake}
E = mc^2
\end{equation}
\end{verbatim}
\section{Real}\label{sec:real}
\begin{equation}\label{eq:real}
a^2+b^2=c^2
\end{equation}
\end{document}
"""


def test_static_masking():
    p = la.parse_tex_file("main.tex", TEX_MASK)
    check("static: \\verb 中的 begin{document} 被遮蔽", len(p["begin_document"]) == 1,
          p["begin_document"])
    check("static: verbatim 中 equation 不计数", len(p["equations"]) == 1,
          len(p["equations"]))
    check("static: 真实 label 只有 2 个且不含 fake",
          len(p["labels"]) == 2 and all(x["key"] != "fake" for x in p["labels"]),
          [x["key"] for x in p["labels"]])
    pkgs = {x["name"]: x for x in p["packages"]}
    check("static: 条件分支宏包标记", pkgs["hyperref"].get("conditional") is True,
          pkgs["hyperref"].get("conditional"))


TEX_TABLE = r"""\documentclass{article}
\usepackage{booktabs}
\begin{document}
\begin{table}
\caption{T}\label{tab:t}
\begin{tabular}{lcc}
\toprule
A & B & C \\
\midrule
1 & 2 & 3 & 4 \\
\bottomrule
\end{tabular}
\end{table}
\end{document}
"""


def test_table_columns():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "main.tex").write_text(TEX_TABLE, encoding="utf-8")
        project = la.discover_project(root, {})
        analysis = la.analyze_project(project)
        cats = [i["category"] for i in analysis["issues"]]
        check("static: 表格列数不一致", "table_column_mismatch" in cats, cats)
        check("static: 三线表识别", analysis["tables"][0]["booktabs"] is True,
              analysis["tables"][0]["booktabs"])


TEX_BBL = r"""\documentclass{article}
\usepackage{natbib}
\begin{document}
Text \citep{alpha} and \citep{beta}.
\bibliographystyle{plainnat}
\bibliography{refs}
\end{document}
"""
BBL = r"""\begin{thebibliography}{2}
\bibitem{alpha} A. Author. Alpha. 2020.
\bibitem{beta} B. Author. Beta. 2021.
\end{thebibliography}
"""


def test_bbl_source():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "main.tex").write_text(TEX_BBL, encoding="utf-8")
        (root / "main.bbl").write_text(BBL, encoding="utf-8")
        project = la.discover_project(root, {})
        check("static: .bbl 被发现", len(project.get("bbl_files") or []) == 1,
              project.get("bbl_files"))
        analysis = la.analyze_project(project)
        cats = [i["category"] for i in analysis["issues"]]
        check("static: .bbl 满足引用", "missing_citation_key" not in cats,
              [i["message"] for i in analysis["issues"]
               if i["category"] == "missing_citation_key"])
        check("static: .bbl 条目入账", analysis["counts"]["bib_entries"] >= 2,
              analysis["counts"]["bib_entries"])
        check("static: 缺 .bib 降级为 warning",
              any(i["category"] == "missing_bib_file" and i["severity"] == "warning"
                  for i in analysis["issues"]), analysis["issues"])


def test_contract_flow():
    case = {"case_id": "selftest-1",
            "output_contract": {"latex_source": "源码", "compile_log": "日志",
                                "preview": "预览", "answer": "需要补答的问题"}}
    ctx = {"latex_source": "\\documentclass{article}",
           "compile_log": "log", "preview": {"available": False, "reason": "no engine"},
           "compile": {"available": False, "executed": False, "log_source": "none"},
           "evidence": [], "sources": [], "uncertainty": [{"note": "no engine"}],
           "status": "partial"}
    result = cm.build_result(case, "case.json", ctx)
    check("contract: 未映射字段进入 pending", result["pending_fields"] == ["answer"],
          result["pending_fields"])
    check("contract: 引擎不可用时 status=partial", result["status"] == "partial",
          result["status"])
    result = cm.apply_patch(result, {"answer": "已补答"}, case)
    check("contract: 补答后 pending 清空", result["pending_fields"] == [],
          result["pending_fields"])
    report = cm.validate(result, case, {"corpus": {}})
    check("contract: validate 通过", report["ok"], report)


def test_patch_tex():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f = root / "main.tex"
        f.write_text("\\documentclass{article}\nA\nB\n", encoding="utf-8")
        r = pt.apply_one(root, {"file": "main.tex", "old": "A", "new": "A2"}, False)
        check("patch: 唯一匹配替换", r.get("ok") and "A2" in f.read_text(encoding="utf-8"), r)
        f.write_text("X\nX\n", encoding="utf-8")
        r = pt.apply_one(root, {"file": "main.tex", "old": "X", "new": "Y"}, False)
        check("patch: 多匹配时拒绝", not r.get("ok"), r)
        r = pt.apply_one(root, {"file": "../outside.tex", "old": "X", "new": "Y"}, False)
        check("patch: 拒绝越界路径", not r.get("ok"), r)
        r = pt.apply_one(root, {"file": "main.tex", "line": 2, "new": "INSERT\n"}, False)
        check("patch: 按行插入", r.get("ok") and "INSERT" in f.read_text(encoding="utf-8"), r)


# ---------------------------------------------------------------------------
# v2 新增：入口容错 / 降级 / 材料初稿（不联网、不编译）
# ---------------------------------------------------------------------------

def test_entry_safety():
    import run_case as rc
    a = rc._parse_args([])
    check("entry: 零参数不退出", a is not None and a.input is None,
          None if a is None else a.input)
    check("entry: 默认超时 120s", a is not None and a.timeout == 120,
          None if a is None else a.timeout)
    a = rc._parse_args(["--bogus", "x", "--timeout", "abc", "--input", "/tmp/x"])
    check("entry: 非法参数回收路径", a is not None and a.input == "/tmp/x",
          None if a is None else a.input)
    a = rc._parse_args(["--engine", "not-an-engine"])
    check("entry: 非法 engine 不退出", a is not None, a)


def test_fallback_result():
    import run_case as rc
    case = {"case_id": "fallback-1",
            "output_contract": {"latex_source": "源码", "compile_log": "日志",
                                "fix_rationale": "修复依据", "answer": "主观题"}}
    ctx = {"latex_source": "\\documentclass{article}", "compile_log": "log",
           "compile": {"available": False, "executed": False, "log_source": "none"},
           "preview": {"available": False, "reason": "no engine"},
           "evidence": [], "sources": [], "uncertainty": [{"note": "no engine"}],
           "status": "partial"}
    r = rc.manual_result(case, "case.json", ctx)
    check("fallback: case_id", r.get("case_id") == "fallback-1", r.get("case_id"))
    check("fallback: latex_source 自动填", "\\documentclass" in (r.get("latex_source") or ""),
          r.get("latex_source"))
    check("fallback: 未映射字段进 pending",
          "answer" in (r.get("pending_fields") or []), r.get("pending_fields"))
    check("fallback: status 保留 partial", r.get("status") == "partial", r.get("status"))


def test_latex_escape():
    import run_case as rc
    out = rc._latex_escape("a & b _c 50% $x$ #1 {y} ~z ^2 \\d")
    check("draft: 特殊字符全部转义",
          all(tok in out for tok in ("\\&", "\\_", "\\%", "\\$", "\\#",
                                     "\\{", "\\}", "\\textasciitilde{}",
                                     "\\textasciicircum{}", "\\textbackslash{}")),
          out)


def test_draft_from_materials():
    import run_case as rc
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        md = root / "paper.md"
        md.write_text("# Demo Title\n\n## Abstract\n\nWe study x & y_1 at 50%.\n\n"
                      "- **bold** and `code`\n- second\n\n## Methods\n\nPlain paragraph.\n",
                      encoding="utf-8")
        build = root / "build"
        warn = []
        ok, used, title = rc.build_draft_project([md], build, warn)
        tex = (build / "main.tex").read_text(encoding="utf-8") if (build / "main.tex").exists() else ""
        check("draft: 生成 main.tex", ok and "\\documentclass" in tex, warn)
        check("draft: 标题取自一级标题", title == "Demo Title", title)
        check("draft: 特殊字符转义", "\\&" in tex and "\\_" in tex and "\\%" in tex, tex[:200])
        check("draft: 列表环境", "\\begin{itemize}" in tex and "\\item" in tex, "")
        check("draft: 行内标记不被转义", "\\textbf{bold}" in tex and "\\texttt{code}" in tex
              and "textbackslash{}textbf" not in tex, tex[:400])
        check("draft: 章节映射", "\\subsection*{Abstract}" in tex and "\\subsection*{Methods}" in tex, tex[:300])
        check("draft: 来源注释", "初稿脚手架" in tex, "")
        # 无文本材料：不生成，交给 failed 结果
        empty = root / "empty.txt"
        empty.write_text("   \n\n", encoding="utf-8")
        ok2, used2, title2 = rc.build_draft_project([empty], root / "build2", [])
        check("draft: 无文本不伪造", not ok2 and title2 is None, (ok2, title2))


def test_emergency_write():
    import run_case as rc
    import argparse
    with tempfile.TemporaryDirectory() as tmp:
        ns = argparse.Namespace(input=tmp, output=tmp, work=tmp, case=None)
        rc._emergency_write(ns, RuntimeError("simulated"))
        out = Path(tmp) / "result.json"
        data = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        check("emergency: 写出 result.json", out.exists(), tmp)
        check("emergency: status failed", data.get("status") == "failed", data.get("status"))
        check("emergency: 不确定性问题", any("未预期异常" in str(u.get("note"))
              for u in (data.get("uncertainty") or [])), data.get("uncertainty"))


def main():
    ap = argparse.ArgumentParser(description="LaTeX Skill 自测")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    test_log_categories()
    test_log_diagnosis()
    test_static_masking()
    test_table_columns()
    test_bbl_source()
    test_contract_flow()
    test_patch_tex()
    test_entry_safety()
    test_fallback_result()
    test_latex_escape()
    test_draft_from_materials()
    test_emergency_write()
    passed = sum(1 for r in RESULTS if r["ok"])
    report = {"ok": passed == len(RESULTS), "passed": passed,
              "total": len(RESULTS),
              "failed": [r for r in RESULTS if not r["ok"]],
              "tests": RESULTS}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        for r in RESULTS:
            print("%s %s%s" % ("PASS" if r["ok"] else "FAIL", r["test"],
                               "" if r["ok"] else " -> " + r["detail"]))
        print("\n%d/%d passed" % (passed, len(RESULTS)))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
