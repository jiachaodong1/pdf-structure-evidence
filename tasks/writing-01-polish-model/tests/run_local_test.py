#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
model-first v4 本地自测。

覆盖：
1. run_case 只产出“原文坐标 + 证据包 + 空语义模板”，不自动生成 revised_text；
2. 模拟模型答案（tests/model_answers/3_materials.answers.json，标注示例）
   走 apply → checks.py all → validate 全绿；
3. 5 材料（3 文本 + 运行时生成 docx/PDF）与 revised_paragraphs 分批提交；
4. 分节 fixture：六节识别、受保护 token 入证据包；
5. 负例：改数字/单位/引用/图表/限定词、重写无记录、坏 original、坏 quote、
   术语残留、记录在案的强度升级、旧审计、删除审计、空 revised_text；
   以及模型自报 preservation_audit=pass 被 apply 忽略并重算为 fail；
6. 设计守卫：不存在 baseline 自动润色；模板明确“必须写、不能留空、不能编造”。

用法（在 skill/ 目录下）：
  python3 tests/run_local_test.py
"""

import argparse
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
PY = sys.executable
MODEL_ANSWER = HERE / "model_answers" / "3_materials.answers.json"


def run(args, expect=(0,)):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if r.returncode not in expect:
        print("命令失败(%s)：%s\nSTDOUT:\n%s\nSTDERR:\n%s"
              % (r.returncode, " ".join(str(a) for a in args),
                 r.stdout[-2000:], r.stderr[-2000:]))
        raise SystemExit(1)
    return r


def run_json(args, expect=(0,)):
    r = run(args, expect)
    try:
        return json.loads(r.stdout)
    except Exception:
        print("输出不是 JSON：%s\n%s" % (" ".join(map(str, args)), r.stdout[:2000]))
        raise SystemExit(1)


def write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1),
                          encoding="utf-8")
    return str(path)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def checks(work, answers, expect=(0, 2)):
    return run_json([PY, SCRIPTS / "checks.py", "all",
                     "--work", work, "--answers", answers], expect=expect)


def validate(result, case, work, expect=(0, 1)):
    return run_json([PY, SCRIPTS / "contract.py", "validate",
                     "--result", result, "--case", case, "--work", work],
                    expect=expect)


def report_of(data, name):
    for r in data.get("reports", []):
        if r.get("check") == name:
            return r
    return {}


def make_docx(path, text):
    """最小 OOXML docx（只含 word/document.xml）。"""
    def esc(s):
        return (s.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;"))

    paras = "".join(
        '<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % esc(p)
        for p in str(text).split("\n\n") if p.strip())
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/'
           'wordprocessingml/2006/main"><w:body>%s</w:body></w:document>'
           % paras)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/'
                   '2006/content-types"><Default Extension="xml" '
                   'ContentType="application/xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships"></Relationships>')
        z.writestr("word/document.xml", doc)


def make_pdf(path, text):
    try:
        import pymupdf
        mod = pymupdf
    except Exception:
        return False
    doc = mod.open()
    page = doc.new_page()
    y = 72
    for line in textwrap.wrap(str(text), 78):
        page.insert_text((72, y), line)
        y += 15
    doc.save(str(path))
    doc.close()
    return True


# ---------------------------------------------------------------- 1. run_case

def test_run_case_model_first(tmp):
    print("== 1. run_case：只出证据包与空语义模板，不生成 revised_text")
    case = SKILL / "tests/mock_case/input"
    work, out = tmp / "w1", tmp / "o1"
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", case,
                  "--output", out, "--work", work])
    assert d["design"] == "model-first", d
    assert d["documents"] == 3, d
    assert d["status"] == "partial", d
    assert d["changes"] == 0, d
    assert "revised_text" in d["pending_fields"], d
    assert "revised_text" in d["semantic_fields_pending"], d
    assert "changes" in d["semantic_fields_pending"], d
    assert d["audit_status"] == "not_run", d
    result = load(out / "result.json")
    assert result["revised_text"] == "", result["revised_text"]
    assert result["changes"] == [], result["changes"]
    assert result["_meta"]["design"] == "model-first"
    assert (work / "evidence_pack.json").exists()
    assert (work / "evidence_pack.md").exists()
    assert (work / "evidence").is_dir()
    pack = load(work / "evidence_pack.json")
    assert len(pack["documents"]) == 3, pack.keys()
    # 逐句证据含受保护 token
    found = set()
    for doc in pack["documents"]:
        for p in doc["paragraphs"]:
            for s in p["sentences"]:
                for t in s["protected"]:
                    found.add(t["token"])
    for token in ("23.5%", "Fig. 2", "[12]", "may", "45%", "图3"):
        assert token in found, (token, sorted(found))
    assert pack["style_rules"]["sections"], pack["style_rules"].keys()
    tpl = load(work / "answers.template.json")
    for key in ("_instructions", "_forbidden", "_required_flow",
                "_answer_schema", "_example_change"):
        assert key in tpl, key
    assert tpl["revised_text"] == ""
    assert tpl["changes"] == []
    assert any("规则替换" in x for x in tpl["_forbidden"]), tpl["_forbidden"]
    print("   documents=3 status=partial semantic=%s audit=not_run"
          % d["semantic_fields_pending"])
    print("   证据包含 23.5%%/Fig. 2/[12]/may/45%%/图3；模板明确禁止规则替换")
    return work, out, case


# ---------------------------------------------------------------- 2. green path

def test_model_answer_green(tmp, work, out, case):
    print("== 2. 模拟模型答案（示例）→ apply/checks/validate 全绿")
    result = out / "result.json"
    run_json([PY, SCRIPTS / "contract.py", "apply",
              "--result", result, "--patch", MODEL_ANSWER,
              "--case", case / "case.json", "--work", work])
    r = load(result)
    assert r["status"] == "success", r["status"]
    assert r["pending_fields"] == [], r["pending_fields"]
    assert r["preservation_audit"]["status"] == "pass", r["preservation_audit"]
    assert r["preservation_audit"]["strength"]["status"] == "preserved"
    assert r["_meta"]["alignment"]["status"] == "exact"
    assert r["revised_text"].count("## ") == 3
    for token in ("23.5%", "p = 0.03", "45%", "[12]", "Fig. 2", "Table 1",
                  "图3", "表2", "may improve"):
        assert token in r["revised_text"], token
    assert "single-cell RNA sequencing (scRNA-seq)" in r["revised_text"]
    assert "scRNA seq" not in r["revised_text"]
    assert "约为45%" in r["revised_text"]
    assert len(r["changes"]) == 19
    assert len(r["evidence"]) == 19
    assert r["quality_checks"]["ok"] is True
    print("   status=success changes=%d audit=pass alignment=exact"
          % len(r["changes"]))

    c = checks(work, result)
    assert c["ok"], json.dumps(c, ensure_ascii=False)[:1500]
    for name in ("conservation", "terminology", "strength", "audit",
                 "diffstat", "structure", "position", "record", "evidence"):
        assert report_of(c, name)["ok"], (name, report_of(c, name))
    v = validate(result, case / "case.json", work)
    assert v["ok"] and not v["errors"], v
    assert v["change_records_unverified"] == 0
    print("   checks：9 项全过；validate：0 error，%d 条记录可回查"
          % len(r["changes"]))

    run_json([PY, SCRIPTS / "contract.py", "export", "--result", result,
              "--field", "revised_text", "--out", out / "revised.md"])
    assert (out / "revised.md").exists()
    print("   revised.md 已导出")
    return r


def test_apply_ignores_self_reported_audit(tmp, work, case, green):
    print("== 3. apply 忽略模型自报审计：改数字 + audit=pass → 仍判 fail")
    bad = copy.deepcopy(green)
    bad["revised_sections"] = {
        "sample_en.md": green["revised_text"].split("## sample_en.md\n\n")[1]
        .split("\n\n## ")[0].replace("23.5%", "25.3%")
    }
    bad.pop("revised_text", None)
    bad["preservation_audit"] = {"status": "pass"}
    bad["status"] = "success"
    bad_path = write_json(tmp / "bad_audit_answers.json", bad)
    work2, out2 = tmp / "w3", tmp / "o3"
    run_json([PY, SCRIPTS / "run_case.py", "--input", case,
              "--output", out2, "--work", work2])
    r = run_json([PY, SCRIPTS / "contract.py", "apply",
                  "--result", out2 / "result.json", "--patch", bad_path,
                  "--case", case / "case.json", "--work", work2])
    assert r["status"] == "partial", r
    assert r["audit_status"] == "fail", r
    res = load(out2 / "result.json")
    assert res["preservation_audit"]["status"] == "fail", res["preservation_audit"]
    assert any("preservation_audit" in (n.get("note") or "")
               for n in res["uncertainty"]), res["uncertainty"]
    v = validate(out2 / "result.json", case / "case.json", work2,
                 expect=(1,))
    assert not v["ok"], v
    print("   模型自报 pass 被忽略；apply 重算 audit=fail；validate 非 ok")


def test_incremental_apply(tmp, case):
    print("== 3b. 分批 apply：段落按（文件,段落）合并，changes 按 id 合并")
    work, out = tmp / "w3b", tmp / "o3b"
    run_json([PY, SCRIPTS / "run_case.py", "--input", case,
              "--output", out, "--work", work])
    full = load(MODEL_ANSWER)
    en_body = full["revised_sections"]["sample_en.md"].split("\n\n", 1)[1]
    zh_body = full["revised_sections"]["sample_zh.md"].split("\n\n", 1)[1]
    en_changes = [c for c in full["changes"] if c["id"] in
                  {"c%d" % i for i in range(1, 14)}]
    zh_changes = [c for c in full["changes"] if c["id"] in
                  {"c%d" % i for i in range(14, 20)}]
    a1 = {"_example": "分批示例 1", "revised_paragraphs": [
        {"file": "sample_en.md", "paragraph": 2, "text": en_body}],
        "changes": en_changes, "terminology_table": full["terminology_table"],
        "confirm_items": [], "style_notes": ["batch1"], "change_summary": "batch1"}
    a2 = {"_example": "分批示例 2", "revised_paragraphs": [
        {"file": "sample_zh.md", "paragraph": 2, "text": zh_body}],
        "changes": zh_changes, "terminology_table": [],
        "confirm_items": [], "style_notes": ["batch2"], "change_summary": "batch2"}
    p1 = write_json(tmp / "inc_a1.json", a1)
    p2 = write_json(tmp / "inc_a2.json", a2)
    r1 = run_json([PY, SCRIPTS / "contract.py", "apply",
                   "--result", out / "result.json", "--patch", p1,
                   "--case", case / "case.json", "--work", work])
    assert r1["status"] == "success" and r1["changes"] == 13, r1
    r2 = run_json([PY, SCRIPTS / "contract.py", "apply",
                   "--result", out / "result.json", "--patch", p2,
                   "--case", case / "case.json", "--work", work])
    assert r2["status"] == "success" and r2["changes"] == 19, r2
    res = load(out / "result.json")
    assert "have indicated" in res["revised_text"]
    assert "深入分析" in res["revised_text"]
    c = checks(work, out / "result.json")
    assert c["ok"], json.dumps(c, ensure_ascii=False)[:1000]
    v = validate(out / "result.json", case / "case.json", work)
    assert v["ok"], v
    print("   apply1=13 条、apply2=19 条；两批文本与记录均保留，checks/validate 通过")


# ---------------------------------------------------------------- 4. 5 材料

def test_5_materials(tmp):
    print("== 4. 5 材料（3 文本 + 运行时 docx/PDF）+ revised_paragraphs")
    root = tmp / "m5"
    inp = root / "input"
    inp.mkdir(parents=True)
    base = SKILL / "tests/mock_case/input"
    for n in ("sample_en.md", "sample_zh.md", "arxiv_2301.11270.txt"):
        shutil.copy(base / n, inp / n)
    arxiv = (base / "arxiv_2301.11270.txt").read_text(encoding="utf-8")
    en = (base / "sample_en.md").read_text(encoding="utf-8")
    make_docx(inp / "arxiv_2301.11270.docx", arxiv)
    pdf_ok = make_pdf(inp / "sample_en.pdf", en)
    if not pdf_ok:
        (inp / "sample_en_copy.md").write_text(en, encoding="utf-8")
        print("   PyMuPDF 不可用：用第 5 份文本替代 PDF（其余断言不变）")
    names = ["sample_en.md", "sample_zh.md", "arxiv_2301.11270.txt",
             "arxiv_2301.11270.docx",
             "sample_en.pdf" if pdf_ok else "sample_en_copy.md"]
    case = load(base / "case.json")
    case["case_id"] = "v4-5mat"
    case["input_files"] = names
    write_json(inp / "case.json", case)
    work, out = root / "w", root / "o"
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", inp,
                  "--output", out, "--work", work])
    assert d["documents"] == 5, d
    assert d["status"] == "partial", d
    assert d["audit_status"] == "not_run", d

    ans = load(MODEL_ANSWER)
    ans.pop("revised_sections", None)
    ans["_example"] = "示例（5 材料批量提交，由本地测试生成）"
    ans["terminology_table"] = []
    ans["revised_paragraphs"] = [
        {"file": "sample_en.md", "paragraph": 2,
         "text": "Recent studies have indicated that single-cell RNA sequencing "
                 "(scRNA-seq) data often contain technical noise. The results show "
                 "that normalization methods may improve the quality of downstream "
                 "analysis. We compared three methods, and the batch correction "
                 "algorithm performed better than the other two. These findings "
                 "suggest that scRNA-seq data processing should be carefully "
                 "optimized. The improvement was about 23.5% compared with the "
                 "baseline (p = 0.03), as shown in Fig. 2 and Table 1. Because the "
                 "sample size is small, our conclusion needs to be validated in "
                 "larger cohorts. We analyzed the marker genes, and the result was "
                 "consistent with previous reports [12]. In summary, substantial "
                 "evidence indicates that the proposed pipeline could provide a "
                 "reliable basis for further study."},
        {"file": "sample_zh.md", "paragraph": 2,
         "text": "本研究利用单细胞RNA测序技术对肿瘤微环境进行了深入分析。我们发现，"
                 "T细胞在肿瘤组织中的比例明显下降，这一现象可能与免疫逃逸存在一定"
                 "的关系。通过一系列实验验证，我们进一步证明了PD-1抑制剂能够在一定"
                 "程度上恢复T细胞的功能，其有效率约为45%，见图3和表2。因此，本研究"
                 "结果为肿瘤免疫治疗提供了新的思路和方法。"},
    ]
    ans_path = write_json(root / "answers.json", ans)
    r = run_json([PY, SCRIPTS / "contract.py", "apply",
                  "--result", out / "result.json", "--patch", ans_path,
                  "--case", inp / "case.json", "--work", work])
    assert r["status"] == "success", r
    assert r["audit_status"] == "pass", r
    assert len(r["alignment"]["documents"]) == 5, r["alignment"]
    res = load(out / "result.json")
    for n in names:
        assert ("## " + n) in res["revised_text"], n
    c = checks(work, out / "result.json")
    assert c["ok"], json.dumps(c, ensure_ascii=False)[:1500]
    v = validate(out / "result.json", inp / "case.json", work)
    assert v["ok"], v
    print("   documents=5 status=success changes=%d；checks/validate 通过"
          % len(res["changes"]))


# ---------------------------------------------------------------- 5. 分节 fixture

def test_section_fixture(tmp):
    print("== 5. 分节 fixture：六节识别 + 受保护 token 入证据包")
    root = tmp / "sec"
    inp = root / "input"
    inp.mkdir(parents=True)
    fixtures = SKILL / "tests/fixtures"
    names = ["section_hedging_en.md", "chinglish_en.md",
             "terminology_drift_en.md", "zh_academic.md"]
    for n in names:
        shutil.copy(fixtures / n, inp / n)
    write_json(inp / "case.json", {
        "case_id": "v4-section",
        "input_files": names,
        "output_contract": {
            "revised_text": "润色后的完整文本",
            "changes": "逐条修改记录",
            "preservation_audit": "守恒审计",
            "section_map": "分节统计",
            "evidence": "证据定位",
        },
    })
    work, out = root / "w", root / "o"
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", inp,
                  "--output", out, "--work", work])
    assert d["documents"] == 4, d
    result = load(out / "result.json")
    assert result["revised_text"] == ""
    sections = {s["section"] for s in result["section_map"]
                if s["file"] == "section_hedging_en.md"}
    for key in ("abstract", "introduction", "methods", "results",
                "discussion", "conclusion"):
        assert key in sections, (key, sections)
    pack = load(work / "evidence_pack.json")
    text = json.dumps(pack, ensure_ascii=False)
    assert "23.5%" in text or "45%" in text, "证据包缺少数字 token"
    print("   六节识别：%s；证据包含数字 token，revised_text 仍为空"
          % "/".join(sorted(sections)))


# ---------------------------------------------------------------- 6. 无契约/空输入

def test_no_contract(tmp):
    print("== 6. 无 output_contract：默认字段仍留语义 pending")
    inp, out, work = tmp / "nc-in", tmp / "nc-out", tmp / "nc-work"
    inp.mkdir(parents=True)
    write_json(inp / "case.json", {"case_id": "no-contract",
                                   "input_files": ["a.md"]})
    (inp / "a.md").write_text(
        "The results shows that a effect exists. 23.5% of cells was abnormal "
        "(Fig.2).\n", encoding="utf-8")
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", inp,
                  "--output", out, "--work", work])
    assert d["status"] == "partial", d
    assert "revised_text" in d["semantic_fields_pending"], d
    result = load(out / "result.json")
    for key in ("revised_text", "changes", "terminology_table",
                "preservation_audit", "section_map", "evidence", "sources",
                "input_stats", "confirm_items", "style_notes"):
        assert key in result, key
    assert result["revised_text"] == ""
    assert result["preservation_audit"]["status"] == "not_run"
    print("   默认字段齐全；revised_text 为空、审计 not_run（不伪造）")


def test_empty_input(tmp):
    print("== 7. 空输入：诚实 failed，审计 not_run")
    inp, out, work = tmp / "empty-in", tmp / "empty-out", tmp / "empty-work"
    inp.mkdir(parents=True)
    write_json(inp / "case.json", {"case_id": "empty", "input_files": []})
    run([PY, SCRIPTS / "run_case.py", "--input", inp,
         "--output", out, "--work", work], expect=(1,))
    result = load(out / "result.json")
    assert result["status"] == "failed", result.get("status")
    assert result["uncertainty"], result
    assert result["preservation_audit"]["status"] == "not_run"
    print("   status=failed；uncertainty 已写明材料缺失；审计不伪造 pass")


# ---------------------------------------------------------------- 8. 负例

def _mutated(result, tmp, name, fn):
    bad = copy.deepcopy(result)
    fn(bad)
    return write_json(tmp / ("neg_%s.json" % name), bad)


def test_negatives(tmp, work, case, green):
    print("== 8. 负例：确定性检查必须拦截违规改写")
    # 8.1 偷改数字/图表/限定词
    def m1(x):
        x["revised_text"] = (x["revised_text"].replace("23.5%", "25.3%")
                             .replace("Fig. 2", "Fig. 3")
                             .replace("may improve", "prove"))
    p = _mutated(green, tmp, "numbers", m1)
    d = checks(work, p)
    cons = report_of(d, "conservation")
    stren = report_of(d, "strength")
    assert not d["ok"] and cons["missing_from_revised"], d
    classes = {t["class"] for t in cons["missing_from_revised"]}
    assert {"number", "fig_ref", "hedge"} <= classes, classes
    assert stren["ok"] is False, stren
    v = validate(p, case / "case.json", work, expect=(1,))
    assert not v["ok"], v
    print("   8.1 数字/图表/限定词被改：conservation + strength + validate 拦截")

    # 8.2 整段重写且清空修改记录
    def m2(x):
        x["revised_text"] = x["revised_text"].replace(
            "Recent studies have indicated that single-cell RNA sequencing "
            "(scRNA-seq) data often contain technical noise.",
            "Technical noise in scRNA-seq data is a pervasive limitation, as "
            "numerous investigations have established.")
        x["changes"] = []
    p = _mutated(green, tmp, "rewrite", m2)
    d = checks(work, p)
    rec = report_of(d, "record")
    assert not d["ok"] and rec["problems"], d
    v = validate(p, case / "case.json", work, expect=(1,))
    assert not v["ok"], v
    print("   8.2 重写且 changes=[]：record + validate 拦截")

    # 8.3 修改记录 original 与原文不一致
    def m3(x):
        x["changes"][0]["original"] = "THIS TEXT IS NOT IN THE DOCUMENT"
    p = _mutated(green, tmp, "position", m3)
    d = checks(work, p)
    pos = report_of(d, "position")
    assert not d["ok"] and pos["problems"], d
    v = validate(p, case / "case.json", work, expect=(1,))
    assert not v["ok"], v
    print("   8.3 记录无法回查：position + validate 拦截")

    # 8.4 编造 evidence.quote
    def m4(x):
        x["evidence"][0]["quote"] = "A fabricated quote never present in the source."
    p = _mutated(green, tmp, "evidence", m4)
    d = checks(work, p)
    ev = report_of(d, "evidence")
    assert not d["ok"] and ev["problems"], d
    v = validate(p, case / "case.json", work, expect=(1,))
    assert not v["ok"] and any("evidence.quote" in e for e in v["errors"]), v
    print("   8.4 编造证据：evidence 检查 + validate error 拦截")

    # 8.5 术语变体残留
    def m5(x):
        x["revised_text"] = x["revised_text"].replace("scRNA-seq", "scRNA seq")
    p = _mutated(green, tmp, "term", m5)
    d = checks(work, p)
    term = report_of(d, "terminology")
    assert not d["ok"] and term["problems"], d
    print("   8.5 术语变体残留：terminology 拦截（checks 非 ok）")

    # 8.6 有记录的强度升级：仍然判错
    def m6(x):
        x["revised_text"] = x["revised_text"].replace(
            "may improve", "proves to improve")
        x["changes"].append({
            "id": "cx", "position": {"file": "sample_en.md", "paragraph": 2,
                                     "sentence": 2},
            "original": "may improve", "revised": "proves to improve",
            "type": "word_choice", "reason": "测试：有记录的强度升级",
            "severity": "style",
        })
    p = _mutated(green, tmp, "strength", m6)
    d = checks(work, p)
    stren = report_of(d, "strength")
    assert not d["ok"] and not stren["ok"], d
    assert any("该修改记录本身改变了限定强度" in x.get("issue", "")
               for x in stren["problems"]), stren
    print("   8.6 记录在案的 may→prove：strength 仍判错（不接受“有记录”）")

    # 8.7 旧审计与当前文本不一致
    def m7(x):
        x["revised_text"] = x["revised_text"].replace("23.5%", "25.3%")
        assert x["preservation_audit"]["status"] == "pass"
    p = _mutated(green, tmp, "stale", m7)
    d = checks(work, p)
    audit = report_of(d, "audit")
    assert not d["ok"] and not audit["ok"], d
    assert any("与当前文本不一致" in x.get("issue", "")
               for x in audit["problems"]), audit
    print("   8.7 改文后未更新审计：audit 现场重算并拦截")

    # 8.8 审计字段自报 fail：validate error
    def m8(x):
        x["preservation_audit"]["status"] = "fail"
    p = _mutated(green, tmp, "auditfail", m8)
    v = validate(p, case / "case.json", work, expect=(1,))
    assert not v["ok"] and any("preservation_audit" in e for e in v["errors"]), v
    print("   8.8 preservation_audit=fail：validate error 拦截")

    # 8.9 数字改动即使有记录也判错（strict class）
    def m9(x):
        x["revised_text"] = x["revised_text"].replace("23.5%", "25.3%")
        x["changes"].append({
            "id": "cy", "position": {"file": "sample_en.md", "paragraph": 2,
                                     "sentence": 5},
            "original": "23.5%", "revised": "25.3%",
            "type": "format", "reason": "测试：有记录的数字改动",
            "severity": "style",
        })
    p = _mutated(green, tmp, "numrecord", m9)
    d = checks(work, p)
    audit = report_of(d, "audit")
    assert not d["ok"] and not audit["ok"], d
    assert any("数字/引用/图表指向被改" in x.get("issue", "")
               for x in audit["problems"]), audit
    print("   8.9 数字改动有记录：audit strict 仍拦截")

    # 8.10 删除审计字段也不能绕过
    def m10(x):
        x["revised_text"] = x["revised_text"].replace("23.5%", "25.3%")
        x.pop("preservation_audit", None)
    p = _mutated(green, tmp, "noaudit", m10)
    d = checks(work, p)
    audit = report_of(d, "audit")
    assert not d["ok"] and not audit["ok"], d
    print("   8.10 删除 preservation_audit：按当前文本重算并拦截")

    # 8.11 revised_text 为空：model-first 硬错误
    def m11(x):
        x["revised_text"] = ""
        x["changes"] = []
    p = _mutated(green, tmp, "empty", m11)
    v = validate(p, case / "case.json", work, expect=(1,))
    assert not v["ok"] and any("revised_text 为空" in e
                               for e in v["errors"]), v
    print("   8.11 revised_text 为空：validate error 拦截（不能留空冒充 success）")


def test_unit_formula_guards(tmp):
    print("== 8b. 单位/公式/LaTeX 引用：严格类，记录在案也不接受")
    root = tmp / "uf"
    inp = root / "input"
    inp.mkdir(parents=True)
    original = ("The run took 3.5 days at 20 mg/kg on $K$-wise folds "
                "\\cite{smith2020} (Fig. 2).\n")
    (inp / "uf.md").write_text(original, encoding="utf-8")
    write_json(inp / "case.json", {
        "case_id": "v4-uf",
        "input_files": ["uf.md"],
        "output_contract": {
            "revised_text": "润色后的完整文本",
            "changes": "逐条修改记录",
            "preservation_audit": "守恒审计",
        },
    })
    work, out = root / "w", root / "o"
    run_json([PY, SCRIPTS / "run_case.py", "--input", inp,
              "--output", out, "--work", work])
    revised = ("The run took 3.5 hours at 30 mg/kg on K-wise folds "
               "[12] (Fig. 2).\n")
    ans = {
        "_example": "示例（单位/公式/LaTeX 引用负例）",
        "revised_text": "## uf.md\n\n" + revised,
        "changes": [
            {"id": "c1", "position": {"file": "uf.md", "paragraph": 1,
                                      "sentence": 1},
             "original": "3.5 days", "revised": "3.5 hours",
             "type": "word_choice", "reason": "测试：改单位",
             "severity": "style"},
            {"id": "c2", "position": {"file": "uf.md", "paragraph": 1,
                                      "sentence": 1},
             "original": "$K$-wise", "revised": "K-wise",
             "type": "format", "reason": "测试：去公式",
             "severity": "style"},
            {"id": "c3", "position": {"file": "uf.md", "paragraph": 1,
                                      "sentence": 1},
             "original": "\\cite{smith2020}", "revised": "[12]",
             "type": "format", "reason": "测试：改引用形式",
             "severity": "style"},
            {"id": "c4", "position": {"file": "uf.md", "paragraph": 1,
                                      "sentence": 1},
             "original": "20 mg/kg", "revised": "30 mg/kg",
             "type": "word_choice", "reason": "测试：改裸整数",
             "severity": "style"},
        ],
        "terminology_table": [],
        "confirm_items": [],
        "style_notes": ["负例：单位/公式/LaTeX 引用被改。"],
        "change_summary": "3 条违规修改（负例）。",
    }
    ans_path = write_json(root / "answers.json", ans)
    r = run_json([PY, SCRIPTS / "contract.py", "apply",
                  "--result", out / "result.json", "--patch", ans_path,
                  "--case", inp / "case.json", "--work", work])
    assert r["status"] == "partial", r
    assert r["audit_status"] == "fail", r
    res = load(out / "result.json")
    prohibited = {(e["class"], e["token"])
                  for e in res["preservation_audit"]["prohibited_changes"]}
    assert any(c == "unit" for c, _ in prohibited), prohibited
    assert any(c == "formula" for c, _ in prohibited), prohibited
    assert any(c == "citation" for c, _ in prohibited), prohibited
    assert any(c == "number" for c, _ in prohibited), prohibited
    d = checks(work, out / "result.json")
    assert not d["ok"] and report_of(d, "audit")["ok"] is False, d
    v = validate(out / "result.json", inp / "case.json", work, expect=(1,))
    assert not v["ok"], v
    print("   number/unit/formula/citation 均为 strict：apply 重算 fail，"
          "validate 非 ok")


# ---------------------------------------------------------------- 9. 设计守卫

def test_design_guards():
    print("== 9. 设计守卫：无 baseline 自动润色；模板与结果带 model-first 标记")
    assert not (SCRIPTS / "baseline.py").exists(), "v4 不应包含 baseline 自动润色器"
    src = (SCRIPTS / "run_case.py").read_text(encoding="utf-8")
    assert "import baseline" not in src and "baseline_mod" not in src, \
        "run_case 不应导入 baseline"
    for p in (SCRIPTS / "run_case.py", SCRIPTS / "contract.py",
              SCRIPTS / "evidence_pack.py"):
        text = p.read_text(encoding="utf-8")
        assert "model-first" in text or "model_first" in text, p
    print("   无 baseline.py；run_case/contract/evidence_pack 均标注 model-first")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="保留临时目录")
    args = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="polish-model-v4-test-"))
    try:
        work, out, case = test_run_case_model_first(tmp)
        green = test_model_answer_green(tmp, work, out, case)
        test_apply_ignores_self_reported_audit(tmp, work, case, green)
        test_incremental_apply(tmp, case)
        test_5_materials(tmp)
        test_section_fixture(tmp)
        test_no_contract(tmp)
        test_empty_input(tmp)
        test_negatives(tmp, work, case, green)
        test_unit_formula_guards(tmp)
        test_design_guards()
    finally:
        if args.keep:
            print("临时目录保留：%s" % tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。测试产物已清理。")


if __name__ == "__main__":
    main()
