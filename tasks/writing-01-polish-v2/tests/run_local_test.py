#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v2 本地自测：验证「确定性 baseline 填满契约字段 + 双通道复核 + 负例拦截」。

覆盖：
1. 内置 3 材料 mock（合成英文段落 + 合成中文摘要 + 公开 arXiv 摘要）
   - run_case.py 直接产出 status=success、pending_fields=[] 的完整 result.json
   - 契约字段非空；数字/引用/图表/限定词守恒；证据 quote 可回查
   - validate 0 error；checks.py all 通过
2. 可选的 5 材料 mock（需 --extra-materials-dir，指向带 docx/PDF 的目录）
3. 无 output_contract 的降级 case（默认字段集仍为 success）
4. 空输入（status=failed，保留 result.json）
5. 负例（checks.py 必须拦截）：
   - 偷改数字/图表/限定词 → conservation
   - 整段重写且清空 changes → record/diffstat
   - 修改记录 original 与原文不一致 → position
   - 编造 evidence.quote → evidence + validate 报错
   - 术语变体残留 → terminology

用法（在 skill/ 目录下）：
  python3 tests/run_local_test.py
  python3 tests/run_local_test.py --extra-materials-dir /path/to/5-material-input
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
PY = sys.executable


def run(args, expect=(0,)):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if r.returncode not in expect:
        print("命令失败(%s)：%s\nSTDOUT:\n%s\nSTDERR:\n%s"
              % (r.returncode, " ".join(str(a) for a in args),
                 r.stdout[-1500:], r.stderr[-1500:]))
        raise SystemExit(1)
    return r


def run_json(args, expect=(0,)):
    r = run(args, expect)
    try:
        return json.loads(r.stdout)
    except Exception:
        print("输出不是 JSON：%s\n%s" % (" ".join(map(str, args)), r.stdout[:1500]))
        raise SystemExit(1)


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1),
                          encoding="utf-8")
    return str(path)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def checks(work, answers, expect=(0, 2)):
    return run_json([PY, SCRIPTS / "checks.py", "all",
                     "--work", work, "--answers", answers], expect=expect)


def report_of(data, name):
    for r in data.get("reports", []):
        if r.get("check") == name:
            return r
    return {}


def test_3_materials(tmp):
    print("== 1. 3 材料 baseline：run_case.py 直接产出 success")
    case = SKILL / "tests/mock_case/input"
    work, out = tmp / "w3", tmp / "o3"
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", case,
                  "--output", out, "--work", work])
    assert d["documents"] == 3, d
    assert d["status"] == "success", d
    assert d["pending_fields"] == [], d
    assert d["validation_ok"] is True, d
    assert d["checks_ok"] is True, d
    assert d["changes"] >= 12, d
    print("   documents=3 status=success changes=%d validation_ok=True"
          % d["changes"])

    result = load(out / "result.json")
    contract = load(case / "case.json")["output_contract"]
    for name in contract:
        value = result.get(name)
        assert value not in (None, "", [], {}), (name, value)
    print("   契约字段 %d 个全部非空" % len(contract))

    revised = result["revised_text"]
    for token in ("23.5%", "p = 0.03", "45%", "[12]", "Fig. 2", "Table 1",
                  "图3", "表2", "may improve"):
        assert token in revised, ("protected token missing", token)
    assert "single-cell RNA sequencing (scRNA-seq)" in revised
    assert "scRNA seq" not in revised, "scRNA seq 未统一"
    assert "约为45%" in revised, "中文冗余未处理"
    print("   数字/引用/图表/限定词守恒；术语与中文冗余已处理")

    # 证据 quote 全部可回查
    ev = checks(work, out / "result.json")
    assert ev["ok"], json.dumps(ev, ensure_ascii=False)[:1000]
    assert report_of(ev, "evidence")["ok"] is True
    print("   checks.py all：守恒/术语/差异/位置/记录/证据 全部通过")

    v = run_json([PY, SCRIPTS / "contract.py", "validate",
                  "--result", out / "result.json",
                  "--case", case / "case.json", "--work", work])
    assert v["ok"] and v["change_records_unverified"] == 0, v
    assert v["quality_checks"]["conservation_ok"] is True, v
    print("   validate：0 error，%d 条修改记录全部可回查" % len(result["changes"]))

    # apply / export 冒烟
    patch = {"revised_text": revised,
             "style_notes": ["本地测试：Agent 确认 baseline 后可继续精修"]}
    patch_path = write_json(tmp / "patch.json", patch)
    patched = tmp / "o3" / "result.patched.json"
    shutil.copy(out / "result.json", patched)
    run_json([PY, SCRIPTS / "contract.py", "apply",
              "--result", patched, "--patch", patch_path,
              "--case", case / "case.json"])
    v2 = run_json([PY, SCRIPTS / "contract.py", "validate",
                   "--result", patched, "--case", case / "case.json",
                   "--work", work])
    assert v2["ok"], v2
    run_json([PY, SCRIPTS / "contract.py", "export",
              "--result", patched, "--field", "revised_text",
              "--out", tmp / "revised.md"])
    assert (tmp / "revised.md").exists()
    print("   apply/validate/export 冒烟通过")

    return result, work, out


def test_5_materials(tmp, extra_dir):
    if not extra_dir:
        print("== 2. 5 材料 mock：跳过（未提供 --extra-materials-dir）")
        return
    print("== 2. 5 材料 mock（含 docx/PDF）：直接产出 success")
    work, out = tmp / "w5", tmp / "o5"
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", extra_dir,
                  "--output", out, "--work", work])
    assert d["documents"] == 5, d
    assert d["status"] == "success" and d["pending_fields"] == [], d
    assert d["validation_ok"] is True and d["checks_ok"] is True, d
    ev = checks(work, out / "result.json")
    assert ev["ok"], json.dumps(ev, ensure_ascii=False)[:1000]
    print("   documents=5 status=success changes=%d checks_ok=True"
          % d["changes"])


def test_no_contract(tmp):
    print("== 3. 无 output_contract：默认字段集仍为 success")
    inp, out, work = tmp / "nc-in", tmp / "nc-out", tmp / "nc-work"
    inp.mkdir(parents=True)
    write_json(inp / "case.json", {"case_id": "no-contract",
                                   "input_files": ["a.md"]})
    (inp / "a.md").write_text(
        "The results shows that a effect exists. "
        "23.5% of cells was abnormal (Fig.2).\n", encoding="utf-8")
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", inp,
                  "--output", out, "--work", work])
    assert d["status"] == "success" and d["pending_fields"] == [], d
    result = load(out / "result.json")
    for key in ("revised_text", "changes", "terminology_table", "evidence",
                "sources", "input_stats", "confirm_items", "style_notes"):
        assert key in result, key
    assert "an effect" in result["revised_text"]
    assert "Fig. 2" in result["revised_text"]
    assert "cells were" in result["revised_text"]
    print("   默认字段齐全；a/an、单复数、Fig.2 已修正")


def test_empty_input(tmp):
    print("== 4. 空输入：诚实 failed + 保留 result.json")
    inp, out, work = tmp / "empty-in", tmp / "empty-out", tmp / "empty-work"
    inp.mkdir(parents=True)
    write_json(inp / "case.json", {"case_id": "empty", "input_files": []})
    r = run([PY, SCRIPTS / "run_case.py", "--input", inp,
             "--output", out, "--work", work], expect=(1,))
    result = load(out / "result.json")
    assert result["status"] == "failed", result.get("status")
    assert result["uncertainty"], result
    print("   status=failed；uncertainty 已写明材料缺失")


def test_negatives(tmp, base_result, work):
    print("== 5. 负例：checks.py 必须拦截违规改写")
    answers = json.loads(json.dumps(base_result))

    # 5.1 偷改数字/图表/限定词
    bad = json.loads(json.dumps(answers))
    bad["revised_text"] = (bad["revised_text"]
                           .replace("23.5%", "25.3%")
                           .replace("Fig. 2", "Fig. 3")
                           .replace("may improve", "prove"))
    p = write_json(tmp / "bad1.json", bad)
    d = checks(work, p)
    cons = report_of(d, "conservation")
    assert not d["ok"] and cons["missing_from_revised"], d
    classes = {t["class"] for t in cons["missing_from_revised"]}
    assert {"number", "fig_ref", "hedge"} <= classes, classes
    print("   5.1 数字/图表/限定词被改：conservation 拦截 %s" % sorted(classes))

    # 5.2 整段重写且清空修改记录
    bad = json.loads(json.dumps(answers))
    target = ("Recent studies have indicated that single-cell RNA sequencing "
              "(scRNA-seq) data often contains technical noise.")
    bad["revised_text"] = bad["revised_text"].replace(
        target, "Technical noise in scRNA-seq data is a pervasive limitation, "
                "as numerous investigations have established.")
    bad["changes"] = []
    p = write_json(tmp / "bad2.json", bad)
    d = checks(work, p)
    rec = report_of(d, "record")
    assert not d["ok"] and rec["problems"], d
    assert any("changes 为空" in x.get("issue", "") for x in rec["problems"]), rec
    print("   5.2 重写且无记录：record 拦截")

    # 5.3 修改记录 original 与原文不一致
    bad = json.loads(json.dumps(answers))
    bad["changes"][0]["original"] = "THIS TEXT IS NOT IN THE DOCUMENT"
    p = write_json(tmp / "bad3.json", bad)
    d = checks(work, p)
    pos = report_of(d, "position")
    assert not d["ok"] and pos["problems"], d
    print("   5.3 记录无法回查：position 拦截")

    # 5.4 编造 evidence.quote
    bad = json.loads(json.dumps(answers))
    bad["evidence"][0]["quote"] = "A fabricated quote never present in the source."
    p = write_json(tmp / "bad4.json", bad)
    d = checks(work, p)
    ev = report_of(d, "evidence")
    assert not d["ok"] and ev["problems"], d
    # validate 应把编造 quote 视为 error
    bad_path = write_json(tmp / "bad4-result.json", bad)
    r = run([PY, SCRIPTS / "contract.py", "validate", "--result", bad_path,
             "--case", SKILL / "tests/mock_case/input/case.json",
             "--work", work], expect=(1,))
    vr = json.loads(r.stdout)
    assert not vr["ok"] and any("evidence.quote" in e for e in vr["errors"]), vr
    print("   5.4 编造证据：evidence 检查 + validate error 拦截")

    # 5.5 术语变体残留（标准形式消失）
    bad = json.loads(json.dumps(answers))
    bad["revised_text"] = bad["revised_text"].replace("scRNA-seq", "scRNA seq")
    p = write_json(tmp / "bad5.json", bad)
    d = checks(work, p)
    term = report_of(d, "terminology")
    assert not d["ok"] and term["problems"], d
    print("   5.5 术语变体残留：terminology 拦截")


def test_rule_guard():
    print("== 6. 规则守卫：受保护 token 与误改样例")
    sys.path.insert(0, str(SCRIPTS))
    import baseline
    # 图表格式统一允许通过；数字/图表编号改动必须被拒绝
    assert baseline._hard_tokens("Fig.2") == baseline._hard_tokens("Fig. 2")
    assert baseline._hard_tokens("Table.1") == baseline._hard_tokens("Table 1")
    assert baseline._hard_tokens("23.5%") != baseline._hard_tokens("25.3%")
    assert baseline._hard_tokens("Fig. 2") != baseline._hard_tokens("Fig. 3")
    # 高风险误改样例不应触发
    safe = [
        "The number of samples was small.",
        "We used a unilateral approach.",
        "We performed an analysis of variance.",
        "The data shows a clear trend.",
        "an hour and a university and an RNA-seq assay",
        "Our research team completed the study.",
        "The results have shown consistent effects.",
    ]
    for text in safe:
        edits = baseline.collect_rule_edits(text)
        assert not edits, (text, [(e.original, e.revised) for e in edits])
    print("   受保护 token 守卫与 7 条误改样例全部通过")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra-materials-dir", default=None,
                    help="可选的 5 材料目录（含 docx/PDF）")
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="polish-v2-test-"))
    try:
        result, work, _out = test_3_materials(tmp)
        test_5_materials(tmp, args.extra_materials_dir)
        test_no_contract(tmp)
        test_empty_input(tmp)
        test_negatives(tmp, result, work)
        test_rule_guard()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。测试产物已清理。")


if __name__ == "__main__":
    main()
