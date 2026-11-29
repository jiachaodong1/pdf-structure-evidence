#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
model-first v4 本地自测：
1. run_case.py 只准备证据包，六个语义字段保持 pending（不生成正文）；
2. 模拟模型 answers（tests/model_answers.mock.json，标注示例）走
   apply → methods_checks → validate → export 全绿；
3. 负例：编造数字 / 静默冲突 / 坏 quote / 空字段 / 未解析 E 编号 /
   占位符 / 缺要素，必须被拦截；
4. 确定性：两次 run_case 的证据包核心字段一致；
5. 中文路径：language=zh 时证据包与模板切换语言；
6. 可选：公开 arXiv PDF（--pdf），验证摄取、证据 quote 与页码定位。

用法（在 skill/ 目录下）：
  python3 tests/run_local_test.py
  python3 tests/run_local_test.py --pdf /path/to/public/arxiv.pdf
"""

import argparse
import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
CASE = SKILL / "tests/mock_case/input"
MOCK_ANSWERS = SKILL / "tests/model_answers.mock.json"


def run(args, ok_codes=(0,)):
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode not in ok_codes:
        print("命令失败(%s)：%s\nSTDOUT:\n%s\nSTDERR:\n%s"
              % (r.returncode, " ".join(str(a) for a in args),
                 r.stdout[-2500:], r.stderr[-2500:]))
        raise SystemExit(1)
    return r


def json_out(r):
    try:
        return json.loads(r.stdout)
    except Exception:
        print("输出不是 JSON：\n%s\n%s" % (r.stdout[-2000:], r.stderr[-2000:]))
        raise SystemExit(1)


def run_case(py, input_dir, out, work, extra=None):
    args = [py, str(SKILL / "scripts/run_case.py"),
            "--input", str(input_dir), "--output", str(out),
            "--work", str(work)]
    if extra:
        args += extra
    return json_out(run(args))


def apply_answers(py, result, answers, case, work, ok_codes=(0,)):
    return json_out(run([py, str(SKILL / "scripts/contract.py"), "apply",
                         "--result", str(result), "--patch", str(answers),
                         "--case", str(case), "--work", str(work)],
                        ok_codes=ok_codes))


def validate(py, result, case, work):
    # 负例 validate 会以 exit 1 表示问题；测试通过 JSON 的 ok 判断
    return json_out(run([py, str(SKILL / "scripts/contract.py"), "validate",
                         "--result", str(result), "--case", str(case),
                         "--work", str(work)], ok_codes=(0, 1)))


def checks(py, result, work):
    return json_out(run([py, str(SKILL / "scripts/methods_checks.py"), "all",
                         "--work", str(work), "--answers", str(result)],
                        ok_codes=(0, 1)))


def apply_and_validate(py, result_path, answers_path, case, work):
    a = apply_answers(py, result_path, answers_path, case, work)
    v = validate(py, result_path, case, work)
    return a, v


def issue_codes(report):
    return [i.get("code") for i in report.get("issues", [])]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--pdf", help="可选：公开 arXiv PDF 路径，额外测试 PDF 路径")
    args = ap.parse_args()
    py = args.python
    tmp = Path(tempfile.mkdtemp(prefix="methods-v4-test-"))
    work, out = tmp / "work", tmp / "output"
    results = {}

    print("== 1. run_case.py（只准备证据包，语义字段 pending）")
    d = run_case(py, CASE, out, work)
    assert d["mode"] == "model-first-v4", d
    assert d["materials"] == 5, d
    assert d["status"] == "partial", d
    pending = set(d["semantic_fields_pending"])
    six = {"methods_section", "experimental_setup", "steps", "controls",
           "reproducibility", "limitations"}
    assert six.issubset(pending), pending
    assert d["facts"]["facts"] > 40, d["facts"]
    assert d["facts"]["conflicts"] == 1, d["facts"]
    assert d["evidence_entries"] > 30, d
    for p in ("result.json",):
        assert (out / p).is_file(), p
    # model-first：run_case 不得生成正文/成稿
    assert not (out / "methods.md").exists(), "run_case 不应生成 methods.md"
    for p in ("facts.json", "evidence_pack.json", "evidence_pack.md",
              "answers.template.json", "case_brief.md"):
        assert (work / p).is_file(), p
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    for field in ("methods_section", "experimental_setup", "steps", "controls",
                  "reproducibility", "limitations"):
        assert result.get(field) is None, (field, result.get(field))
    for field in ("parameters", "datasets", "evidence", "confirm_items",
                  "status", "uncertainty"):
        assert result.get(field) not in (None, "", [], {}), field
    pack = json.loads((work / "evidence_pack.json").read_text(encoding="utf-8"))
    assert len(pack["field_briefs"]) >= 6, pack["field_briefs"].keys()
    for canon in six:
        assert pack["field_briefs"][canon]["evidence_ids"], canon
        assert pack["field_briefs"][canon]["must_include"], canon
    assert len(pack["evidence_index"]) == d["evidence_entries"], d
    template = json.loads((work / "answers.template.json").read_text(encoding="utf-8"))
    for canon in six:
        assert template[canon] in ("", [], {}), (canon, template[canon])
    results["run_case"] = {
        "materials": d["materials"], "facts": d["facts"],
        "evidence_entries": d["evidence_entries"],
        "semantic_fields_pending": d["semantic_fields_pending"],
        "status": d["status"],
    }
    print("   materials=%d facts=%d evidence=%d pending=%d status=%s"
          % (d["materials"], d["facts"]["facts"], d["evidence_entries"],
             len(d["semantic_fields_pending"]), d["status"]))

    print("== 2. 模拟模型 answers（示例）→ apply → checks → validate → export")
    a, v = apply_and_validate(py, out / "result.json", MOCK_ANSWERS,
                              CASE / "case.json", work)
    assert a["ok"], a
    assert a["pending_fields"] == [], a
    assert a["evidence_ids_unresolved"] == [], a
    c = checks(py, out / "result.json", work)
    assert c["ok"], json.dumps(c, ensure_ascii=False)[:2500]
    assert c["score"] >= 90, c["score"]
    assert c["params"]["unknown_count"] == 0, c["params"]
    assert c["params"]["conflicts_uncovered"] == [], c["params"]
    assert c["evidence"]["unverified_count"] == 0, c["evidence"]
    assert c["placeholders"]["ok"], c["placeholders"]
    assert c["limits"]["ok"], c["limits"]
    assert v["ok"], json.dumps(v["issues"], ensure_ascii=False)[:2500]
    assert v["status"] == "success", v["status"]
    assert v["pending_fields"] == [], v
    assert v["evidence_unverified"] == 0, v
    assert v["parameter_issues"] == 0, v
    assert v["coverage"]["score"] >= 90, v["coverage"]["score"]
    exp = json_out(run([py, str(SKILL / "scripts/contract.py"), "export",
                        "--result", str(out / "result.json"),
                        "--out", str(out)]))
    methods_md = (out / "methods.md").read_text(encoding="utf-8")
    for head in ("Methods and Experimental Setup", "Parameter table",
                 "Datasets and splits", "Reproducibility checklist",
                 "Limitations"):
        assert head in methods_md, head
    assert (out / "review_notes.md").is_file()
    results["positive"] = {
        "apply_ok": a["ok"], "checks_ok": c["ok"], "score": c["score"],
        "coverage": v["coverage"]["score"], "validate_ok": v["ok"],
        "evidence_checked": v["evidence_checked"],
        "parameter_rows": v["parameter_rows"],
        "exports": sorted(exp["outputs"].keys()),
    }
    print("   apply ok; checks score=%d; validate ok; coverage=%d; evidence=%d"
          % (c["score"], v["coverage"]["score"], v["evidence_checked"]))

    print("== 3. 负例（必须被拦截）")
    applied = json.loads((out / "result.json").read_text(encoding="utf-8"))

    def neg(mutate, label):
        bad = copy.deepcopy(applied)
        mutate(bad)
        p = tmp / ("neg-%s.json" % label)
        p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        rep = validate(py, p, CASE / "case.json", work)
        return rep

    # 3.1 编造数字
    def m_fab(x):
        x["methods_section"] = x["methods_section"].replace(
            "batch size of 32", "batch size of 987654")
        assert "987654" in x["methods_section"]
    rep = neg(m_fab, "fabricated")
    assert not rep["ok"] and "prose_numbers_fabricated" in issue_codes(rep), rep
    results["neg_fabricated_number"] = issue_codes(rep)

    # 3.2 静默冲突：删掉第二个取值与所有冲突说明
    def m_silent(x):
        for k in ("methods_section", "experimental_setup", "steps", "controls",
                  "reproducibility", "limitations"):
            s = json.dumps(x[k], ensure_ascii=False)
            s = s.replace("0.0007", "the legacy value")
            s = s.replace("conflict", "difference").replace("Conflict", "Difference")
            s = s.replace("pending author confirmation", "recorded separately")
            s = s.replace("pending confirmation", "recorded separately")
            s = s.replace("author confirms", "the author notes")
            x[k] = json.loads(s)
    rep = neg(m_silent, "silent-conflict")
    assert not rep["ok"] and "conflicts_silent" in issue_codes(rep), rep
    results["neg_silent_conflict"] = issue_codes(rep)

    # 3.3 坏 quote
    def m_bad_quote(x):
        x["evidence"].append({
            "field": "methods_section", "material": "config.json",
            "locator": "config:training.batch_size",
            "quote": "This sentence does not exist in any material at all."})
    rep = neg(m_bad_quote, "bad-quote")
    assert not rep["ok"] and "evidence_unverified" in issue_codes(rep), rep
    results["neg_bad_quote"] = issue_codes(rep)

    # 3.4 空 semantic field
    def m_empty(x):
        x["methods_section"] = ""
    rep = neg(m_empty, "empty")
    assert not rep["ok"] and "missing_fields" in issue_codes(rep), rep
    results["neg_empty_field"] = issue_codes(rep)

    # 3.5 未解析 E 编号（走真实 apply，应 exit 1）
    bad_answers = tmp / "answers-unresolved.json"
    bad_answers.write_text(json.dumps({
        "methods_section": applied["methods_section"],
        "evidence": [{"field": "methods_section", "evidence_id": "E999"}],
    }, ensure_ascii=False), encoding="utf-8")
    fresh_run = tmp / "unresolved"
    run_case(py, CASE, fresh_run / "out", fresh_run / "work")
    a2 = apply_answers(py, fresh_run / "out/result.json", bad_answers,
                       CASE / "case.json", fresh_run / "work", ok_codes=(1,))
    assert not a2["ok"] and a2["evidence_ids_unresolved"] == ["E999"], a2
    rep = validate(py, fresh_run / "out/result.json", CASE / "case.json",
                   fresh_run / "work")
    assert not rep["ok"] and "evidence_ids_unresolved" in issue_codes(rep), rep
    results["neg_unresolved_evidence_id"] = {
        "apply_exit_ok": a2["evidence_ids_unresolved"],
        "validate": issue_codes(rep)}

    # 3.6 占位符 + 缺要素（methods_checks）
    bad = copy.deepcopy(applied)
    bad["limitations"] = ["TODO: add limitations later."]
    bad["controls"] = []
    p = tmp / "neg-placeholder.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    c2 = checks(py, p, work)
    assert not c2["ok"], c2
    assert not c2["placeholders"]["ok"], c2["placeholders"]
    assert "controls" in c2["coverage"]["missing"], c2
    assert not c2["limits"]["ok"], c2["limits"]
    results["neg_placeholder_and_missing"] = {
        "placeholders": len(c2["placeholders"]["hits"]),
        "missing": c2["coverage"]["missing"]}

    # 3.7 方法章写结果值
    bad = copy.deepcopy(applied)
    bad["methods_section"] += (" The model achieves 99.9 BLEU on newstest2014.")
    p = tmp / "neg-results.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    c3 = checks(py, p, work)
    assert not c3["results"]["ok"], c3["results"]
    results["neg_results_in_methods"] = c3["results"]["count"]

    print("   编造数字/静默冲突/坏 quote/空字段/未解析E/占位符/缺要素/结果值 均被拦截")

    print("== 4. 确定性（两次 run_case 证据包一致）")
    d2 = run_case(py, CASE, tmp / "out2", tmp / "work2")
    pack2 = json.loads((tmp / "work2/evidence_pack.json").read_text(encoding="utf-8"))
    assert pack["evidence_index"] == pack2["evidence_index"]
    assert pack["field_briefs"] == pack2["field_briefs"]
    assert d2["facts"] == d["facts"]
    results["determinism"] = {
        "evidence_entries": len(pack["evidence_index"]),
        "field_briefs_identical": True,
    }
    print("   evidence entries=%d; field briefs identical"
          % len(pack["evidence_index"]))

    print("== 5. 中文路径（case.language=zh）")
    zh_in = tmp / "zh_input"
    zh_in.mkdir()
    for p in CASE.iterdir():
        if p.is_file():
            shutil.copy(str(p), str(zh_in / p.name))
    case_zh = json.loads((CASE / "case.json").read_text(encoding="utf-8"))
    case_zh["language"] = "zh"
    (zh_in / "case.json").write_text(json.dumps(case_zh, ensure_ascii=False),
                                     encoding="utf-8")
    dz = run_case(py, zh_in, tmp / "zh_out", tmp / "zh_work")
    assert dz["language"] == "zh", dz
    assert dz["status"] == "partial", dz
    pack_zh = json.loads((tmp / "zh_work/evidence_pack.json").read_text(
        encoding="utf-8"))
    assert pack_zh["language"] == "zh", pack_zh["language"]
    md_zh = (tmp / "zh_work/evidence_pack.md").read_text(encoding="utf-8")
    assert "必须由模型写入" in md_zh, md_zh[:200]
    zh_answers = SKILL / "tests/model_answers.zh.json"
    az, vz = apply_and_validate(py, tmp / "zh_out/result.json", zh_answers,
                                zh_in / "case.json", tmp / "zh_work")
    assert az["ok"] and az["pending_fields"] == [], az
    cz = checks(py, tmp / "zh_out/result.json", tmp / "zh_work")
    assert cz["ok"], json.dumps(cz, ensure_ascii=False)[:2000]
    assert vz["ok"], vz["issues"]
    assert vz["coverage"]["score"] >= 90, vz["coverage"]["score"]
    json_out(run([py, str(SKILL / "scripts/contract.py"), "export",
                  "--result", str(tmp / "zh_out/result.json"),
                  "--out", str(tmp / "zh_out")]))
    zh_md = (tmp / "zh_out/methods.md").read_text(encoding="utf-8")
    assert "参数表" in zh_md and "复现清单" in zh_md, zh_md[:500]
    results["chinese"] = {"language": dz["language"], "status": dz["status"],
                          "checks_score": cz["score"],
                          "coverage": vz["coverage"]["score"],
                          "validate_ok": vz["ok"]}
    print("   language=zh; checks=%d; coverage=%d; validate ok"
          % (cz["score"], vz["coverage"]["score"]))

    print("== 6. 契约别名路径（methods/setup/repro/limits）")
    alias_in = tmp / "alias_input"
    alias_in.mkdir()
    for p in CASE.iterdir():
        if p.is_file():
            shutil.copy(str(p), str(alias_in / p.name))
    case_alias = json.loads((CASE / "case.json").read_text(encoding="utf-8"))
    case_alias["case_id"] = "alias-001"
    case_alias["output_contract"] = {
        "methods": "Methods chapter", "setup": "Setup", "steps": "Steps",
        "params": "Parameter table", "data": "Datasets",
        "controls": "Controls", "repro": "Repro", "limits": "Limits",
        "evidence": "Evidence", "confirm_items": "Confirm",
        "status": "Status", "uncertainty": "Uncertainty",
    }
    (alias_in / "case.json").write_text(
        json.dumps(case_alias, ensure_ascii=False), encoding="utf-8")
    da = run_case(py, alias_in, tmp / "alias_out", tmp / "alias_work")
    assert set(da["semantic_fields_pending"]) == {
        "methods", "setup", "steps", "controls", "repro", "limits"}, da
    aa, va = apply_and_validate(py, tmp / "alias_out/result.json",
                                MOCK_ANSWERS, alias_in / "case.json",
                                tmp / "alias_work")
    assert aa["ok"] and aa["pending_fields"] == [], aa
    assert va["ok"], va["issues"]
    json_out(run([py, str(SKILL / "scripts/contract.py"), "export",
                  "--result", str(tmp / "alias_out/result.json"),
                  "--out", str(tmp / "alias_out")]))
    alias_md = (tmp / "alias_out/methods.md").read_text(encoding="utf-8")
    assert "Methods and Experimental Setup" in alias_md
    assert "Parameter table" in alias_md
    results["alias_contract"] = {"pending": da["semantic_fields_pending"],
                                 "validate_ok": va["ok"]}
    print("   alias 契约：apply/validate/export 全绿")

    if args.pdf:
        print("== 7. 公开 arXiv PDF 路径（摄取 + 证据回查）")
        pdf = Path(args.pdf).resolve()
        assert pdf.is_file(), pdf
        pin = tmp / "pdf_input"
        pin.mkdir()
        shutil.copy(str(pdf), str(pin / pdf.name))
        case = {
            "case_id": "public-arxiv-pdf",
            "language": "en",
            "materials": [pdf.name],
            "output_contract": {
                "methods_section": "Methods and Experimental Setup",
                "experimental_setup": "setup", "steps": "steps",
                "parameters": "parameters", "datasets": "datasets",
                "controls": "controls", "reproducibility": "reproducibility",
                "limitations": "limitations", "evidence": "evidence",
                "confirm_items": "confirm items", "status": "status",
                "uncertainty": "uncertainty",
            },
        }
        (pin / "case.json").write_text(json.dumps(case, ensure_ascii=False),
                                       encoding="utf-8")
        dp = run_case(py, pin, tmp / "pdf_out", tmp / "pdf_work",
                      extra=["--max-pages", "12"])
        assert dp["materials"] == 1, dp
        assert dp["facts"]["facts"] > 20, dp
        assert dp["evidence_entries"] > 10, dp
        assert dp["status"] == "partial", dp
        ppack = json.loads((tmp / "pdf_work/evidence_pack.json").read_text(
            encoding="utf-8"))
        evs = list(ppack["evidence_index"].values())
        assert any(e.get("page") is not None and e.get("block_id")
                   for e in evs), "PDF evidence 缺 page/block_id"
        sys.path.insert(0, str(SKILL / "scripts"))
        import methods_checks as mc
        ev_rep = mc.evidence_report({"evidence": evs}, str(tmp / "pdf_work"))
        assert ev_rep["ok"], ev_rep
        assert ev_rep["verified"] == len(evs), ev_rep
        vp = validate(py, tmp / "pdf_out/result.json", pin / "case.json",
                      tmp / "pdf_work")
        # 语义字段仍 pending，validate 应失败且明确列出 missing_fields
        assert not vp["ok"] and "missing_fields" in issue_codes(vp), vp
        results["pdf_case"] = {
            "materials": dp["materials"], "facts": dp["facts"]["facts"],
            "parameters": dp["facts"]["parameters"],
            "evidence_entries": dp["evidence_entries"],
            "evidence_verified": ev_rep["verified"],
            "pending_fields": len(dp["semantic_fields_pending"]),
        }
        print("   PDF：facts=%d params=%d evidence=%d（全部 quote 可回查），"
              "语义字段 pending"
              % (dp["facts"]["facts"], dp["facts"]["parameters"],
                 dp["evidence_entries"]))

    print("\n== 全部测试通过")
    print(json.dumps(results, ensure_ascii=False, indent=1))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
