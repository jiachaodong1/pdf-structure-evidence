#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v3 本地自测：验证“分节语气 + 限定强度守恒 + 守恒审计 + 完整契约字段”。

覆盖：
1. 3 材料 mock（合成英文/中文 + 公开 arXiv 摘要）
   - run_case.py 直接产出 status=success、pending_fields=[]
   - preservation_audit.status=pass、限定强度 preserved、section_map 存在
   - 契约字段非空；数字/引用/图表/限定词守恒；证据 quote 可回查
   - validate 0 error；checks.py all（含 strength/audit）通过
2. 5 材料 mock：3 份文本 + 运行时生成的 docx + PDF（不在 Skill 包内放二进制）
3. 分节 fixture：Abstract/Intro/Methods/Results/Discussion/Conclusion 识别、
   分节强度守恒、讨论绝对化/无数字“显著”进入 confirm_items
4. 直译腔/可数性 fixture：新规则命中，受保护 token 不动
5. 无 output_contract、空输入的降级行为
6. 负例：数字/图表/限定词、整段重写、original 不匹配、编造 quote、术语残留、
   记录在案的强度升级、审计字段与当前文本不一致
7. 规则守卫：不该改的句子不动；缩写展开、reason is because、criteria 等

用法（在 skill/ 目录下）：
  python3 tests/run_local_test.py
"""

import argparse
import json
import re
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
    Path(path).parent.mkdir(parents=True, exist_ok=True)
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


def make_case_input(root, files, case_extra=None):
    """把 fixture 复制到临时 input 目录，并写 case.json。"""
    root = Path(root)
    input_dir = root / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    names = []
    for src in files:
        src = Path(src)
        shutil.copy(src, input_dir / src.name)
        names.append(src.name)
    case = {
        "case_id": "v3-test",
        "task": "学术语言润色测试：逐句最小编辑，保留数字/引用/图表/限定强度。",
        "input_files": names,
        "output_contract": {
            "revised_text": "润色后的完整文本",
            "changes": "逐条修改记录",
            "terminology_table": "术语表",
            "preservation_audit": "语义守恒审计：数字/引用/图表/限定强度",
            "section_map": "分节语气统计",
            "evidence": "证据定位",
            "confirm_items": "需要人工确认的条目",
            "input_stats": "输入统计",
            "sources": "输入来源",
        },
    }
    if case_extra:
        case.update(case_extra)
    write_json(input_dir / "case.json", case)
    return input_dir


def make_docx(path, text):
    """最小 OOXML docx（只含 word/document.xml），供 document.py 读取。"""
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
    """用 PyMuPDF 生成带文本层的测试 PDF；缺库时返回 False。"""
    try:
        import pymupdf  # noqa: F401
        mod = pymupdf
    except Exception:
        try:
            import fitz as mod  # type: ignore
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


# ---------------------------------------------------------------- 1. 3 材料

def test_3_materials(tmp):
    print("== 1. 3 材料 baseline：success + 审计 pass + 分节字段")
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
    assert d["preservation_status"] == "pass", d
    print("   documents=3 status=success changes=%d audit=pass"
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

    audit = result["preservation_audit"]
    assert audit["status"] == "pass", audit
    assert audit["strength"]["status"] == "preserved", audit["strength"]
    assert not audit["unrecorded_changes"], audit["unrecorded_changes"]
    for cls, info in audit["classes"].items():
        assert info["status"] == "pass", (cls, info)
    assert result["section_map"], "缺少 section_map"
    assert result["quality_checks"]["strength_ok"] is True
    assert result["quality_checks"]["preservation_audit_ok"] is True
    print("   审计：受保护 token %d 个，8 类全部 pass，强度 preserved"
          % audit["protected_total"])

    ev = checks(work, out / "result.json")
    assert ev["ok"], json.dumps(ev, ensure_ascii=False)[:1000]
    assert report_of(ev, "strength")["ok"] is True
    assert report_of(ev, "audit")["ok"] is True
    print("   checks.py all：守恒/术语/强度/审计/差异/位置/记录/证据 全部通过")

    v = run_json([PY, SCRIPTS / "contract.py", "validate",
                  "--result", out / "result.json",
                  "--case", case / "case.json", "--work", work])
    assert v["ok"] and v["change_records_unverified"] == 0, v
    assert v["quality_checks"]["conservation_ok"] is True, v
    assert v["quality_checks"]["strength_ok"] is True, v
    print("   validate：0 error，%d 条修改记录全部可回查" % len(result["changes"]))

    tpl = load(work / "answers.template.json")
    assert tpl["_status"]["pending_fields"] == [], tpl
    assert "_instructions" in tpl
    print("   answers.template.json：无 pending，模板仅用于可选精修")

    # apply / export 冒烟
    patch = {"style_notes": ["本地测试：确认 baseline 后可继续精修"]}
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


# ---------------------------------------------------------------- 2. 5 材料

def test_5_materials(tmp):
    print("== 2. 5 材料 mock（3 文本 + 运行时 docx/PDF）")
    root = tmp / "m5"
    input_dir = root / "input"
    input_dir.mkdir(parents=True)
    base = SKILL / "tests/mock_case/input"
    shutil.copy(base / "sample_en.md", input_dir / "sample_en.md")
    shutil.copy(base / "sample_zh.md", input_dir / "sample_zh.md")
    shutil.copy(base / "arxiv_2301.11270.txt",
                input_dir / "arxiv_2301.11270.txt")
    arxiv_text = (base / "arxiv_2301.11270.txt").read_text(encoding="utf-8")
    en_text = (base / "sample_en.md").read_text(encoding="utf-8")
    make_docx(input_dir / "arxiv_2301.11270.docx", arxiv_text)
    pdf_ok = make_pdf(input_dir / "sample_en.pdf", en_text)
    if not pdf_ok:
        (input_dir / "sample_en_copy.md").write_text(en_text, encoding="utf-8")
        print("   PyMuPDF 不可用：用第 5 份文本替代 PDF（其余断言不变）")
    names = ["sample_en.md", "sample_zh.md", "arxiv_2301.11270.txt",
             "arxiv_2301.11270.docx",
             "sample_en.pdf" if pdf_ok else "sample_en_copy.md"]
    write_json(input_dir / "case.json", {
        "case_id": "v3-5mat",
        "input_files": names,
        "terminology": [
            {"term": "scRNA-seq",
             "standard_form": "single-cell RNA sequencing (scRNA-seq)"},
            {"term": "PD-1 inhibitor", "standard_form": "PD-1 inhibitor"},
        ],
        "output_contract": {
            "revised_text": "完整润色文本",
            "changes": "逐条修改记录",
            "terminology_table": "术语表",
            "preservation_audit": "守恒审计",
            "evidence": "证据",
            "confirm_items": "人工确认项",
            "input_stats": "统计",
            "sources": "来源",
        },
    })
    work, out = root / "w", root / "o"
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", input_dir,
                  "--output", out, "--work", work])
    assert d["documents"] == 5, d
    assert d["status"] == "success" and d["pending_fields"] == [], d
    assert d["validation_ok"] is True and d["checks_ok"] is True, d
    assert d["preservation_status"] == "pass", d
    result = load(out / "result.json")
    for n in names:
        assert ("## " + n) in result["revised_text"], n
    assert len(result["sources"]) == 5
    ev = checks(work, out / "result.json")
    assert ev["ok"], json.dumps(ev, ensure_ascii=False)[:1200]
    print("   documents=5 status=success changes=%d audit=pass checks_ok=True"
          % d["changes"])


# ---------------------------------------------------------------- 3. 分节

def test_section_fixture(tmp):
    print("== 3. 分节 fixture：六节识别 + 强度守恒 + 语义候选")
    fixture_dir = SKILL / "tests/fixtures"
    input_dir = make_case_input(
        tmp / "sec",
        [fixture_dir / "section_hedging_en.md",
         fixture_dir / "chinglish_en.md",
         fixture_dir / "terminology_drift_en.md",
         fixture_dir / "zh_academic.md"])
    work, out = tmp / "sec-w", tmp / "sec-o"
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", input_dir,
                  "--output", out, "--work", work])
    assert d["status"] == "success", d
    assert d["validation_ok"] is True and d["checks_ok"] is True, d
    result = load(out / "result.json")

    sections = [s for s in result["section_map"]
                if s["file"] == "section_hedging_en.md"]
    names = {s["section"] for s in sections}
    for key in ("abstract", "introduction", "methods", "results",
                "discussion", "conclusion"):
        assert key in names, (key, names)
    assert all(s["strength_preserved"] for s in sections), sections
    print("   章节=%s；每节 strength_preserved=True"
          % "/".join(sorted(names)))

    candidates = {c.get("candidate") for c in result["confirm_items"]}
    assert "claim_strength" in candidates, candidates
    assert "quantify_claim" in candidates, candidates
    assert "translationese" in candidates, candidates
    assert "spelling_variant_drift" in candidates, candidates
    assert "abbreviation_order" in candidates, candidates
    print("   confirm_items 覆盖：%s" % ", ".join(sorted(candidates)))

    revised = result["revised_text"]
    # 讨论中的绝对化原句不得被 baseline 降级或删改
    assert "normalization is always beneficial" in revised
    # 受保护 token 原样
    for token in ("23.5%", "45%", "AUC of 0.94", "n = 21", "500 genes",
                  "[12]", "Fig. 2", "Table 1"):
        assert token in revised, token
    print("   绝对化原句与数字/引用/图表均原样保留")

    # 直译腔 fixture 的新规则命中
    rules = {c.get("rule") for c in result["changes"]}
    for rule in ("in_aspect_of", "more_and_more_noun", "worth_being_pointed",
                 "amount_count", "irregular_plural", "contraction",
                 "can_be_able", "reason_is_because", "be_verb_on"):
        assert rule in rules, (rule, sorted(rules))
    assert "pay attention to" in revised, "需人工判断的直译腔不应被自动改"
    print("   新规则命中 %d 类；pay attention to 保留并进入 confirm_items"
          % len(rules))

    audit = result["preservation_audit"]
    assert audit["status"] == "pass", audit
    assert audit["strength"]["status"] == "preserved", audit["strength"]
    print("   审计 pass；限定强度 preserved")


# ---------------------------------------------------------------- 4. 降级

def test_translation_pending(tmp):
    print("== 4b. 翻译/双语字段：不伪造，留 pending + 模板，可补答")
    inp, out, work = tmp / "tr-in", tmp / "tr-out", tmp / "tr-work"
    inp.mkdir(parents=True)
    (inp / "zh.md").write_text(
        "本研究对这个现象进行了分析，大约在45%左右，见图3。\n", encoding="utf-8")
    write_json(inp / "case.json", {
        "case_id": "tr-001",
        "input_files": ["zh.md"],
        "output_contract": {
            "revised_text": "中文润色稿",
            "changes": "逐条修改记录",
            "translated_text": "英文译文",
            "bilingual_alignment": "中英句对齐",
            "preservation_audit": "守恒审计",
        },
    })
    d = run_json([PY, SCRIPTS / "run_case.py", "--input", inp,
                  "--output", out, "--work", work])
    assert d["status"] == "partial", d
    assert set(d["pending_fields"]) >= {"translated_text",
                                        "bilingual_alignment"}, d
    result = load(out / "result.json")
    assert result["revised_text"], result
    assert not result.get("translated_text"), "baseline 不得伪造译文"
    tpl = load(work / "answers.template.json")
    assert "translated_text" in tpl and "bilingual_alignment" in tpl, tpl
    assert "_bilingual_schema" in tpl, tpl
    # 模拟执行 Agent 真实补答
    patch = {
        "translated_text": "This study analyzed this phenomenon; the rate was "
                           "about 45% (Fig. 3).",
        "bilingual_alignment": [{
            "source": "本研究对这个现象进行了分析，大约在45%左右，见图3。",
            "target": "This study analyzed this phenomenon; the rate was "
                      "about 45% (Fig. 3).",
            "position": {"file": "zh.md", "paragraph": 1, "sentence": 1},
        }],
    }
    patch_path = write_json(tmp / "tr-patch.json", patch)
    patched = out / "result.patched.json"
    shutil.copy(out / "result.json", patched)
    run_json([PY, SCRIPTS / "contract.py", "apply", "--result", patched,
              "--patch", patch_path, "--case", inp / "case.json"])
    v = run_json([PY, SCRIPTS / "contract.py", "validate", "--result", patched,
                  "--case", inp / "case.json", "--work", work])
    assert v["ok"], v
    patched_result = load(patched)
    assert patched_result["status"] == "success", patched_result["status"]
    assert patched_result["pending_fields"] == []
    print("   baseline 留 pending；Agent 补答后 validate ok、status=success")


def test_no_contract(tmp):
    print("== 4. 无 output_contract：默认字段集仍为 success")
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
    for key in ("revised_text", "changes", "terminology_table",
                "preservation_audit", "section_map", "evidence", "sources",
                "input_stats", "confirm_items", "style_notes"):
        assert key in result, key
    assert "an effect" in result["revised_text"]
    assert "Fig. 2" in result["revised_text"]
    assert "cells were" in result["revised_text"]
    assert result["preservation_audit"]["status"] == "pass"
    print("   默认字段齐全（含 preservation_audit/section_map）；a/an、单复数、"
          "Fig.2 已修正")


def test_empty_input(tmp):
    print("== 5. 空输入：诚实 failed + 保留 result.json")
    inp, out, work = tmp / "empty-in", tmp / "empty-out", tmp / "empty-work"
    inp.mkdir(parents=True)
    write_json(inp / "case.json", {"case_id": "empty", "input_files": []})
    r = run([PY, SCRIPTS / "run_case.py", "--input", inp,
             "--output", out, "--work", work], expect=(1,))
    result = load(out / "result.json")
    assert result["status"] == "failed", result.get("status")
    assert result["uncertainty"], result
    assert result["preservation_audit"]["status"] == "not_run"
    print("   status=failed；uncertainty 已写明材料缺失；审计不伪造 pass")


# ---------------------------------------------------------------- 5. 负例

def test_negatives(tmp, base_result, work):
    print("== 6. 负例：checks.py 必须拦截违规改写")
    answers = json.loads(json.dumps(base_result))

    # 6.1 偷改数字/图表/限定词
    bad = json.loads(json.dumps(answers))
    bad["revised_text"] = (bad["revised_text"]
                           .replace("23.5%", "25.3%")
                           .replace("Fig. 2", "Fig. 3")
                           .replace("may improve", "prove"))
    p = write_json(tmp / "bad1.json", bad)
    d = checks(work, p)
    cons = report_of(d, "conservation")
    stren = report_of(d, "strength")
    assert not d["ok"] and cons["missing_from_revised"], d
    classes = {t["class"] for t in cons["missing_from_revised"]}
    assert {"number", "fig_ref", "hedge"} <= classes, classes
    assert stren["ok"] is False and stren["problems"], stren
    print("   6.1 数字/图表/限定词被改：conservation + strength 拦截 %s"
          % sorted(classes))

    # 6.2 整段重写且清空修改记录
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
    print("   6.2 重写且无记录：record 拦截")

    # 6.3 修改记录 original 与原文不一致
    bad = json.loads(json.dumps(answers))
    bad["changes"][0]["original"] = "THIS TEXT IS NOT IN THE DOCUMENT"
    p = write_json(tmp / "bad3.json", bad)
    d = checks(work, p)
    pos = report_of(d, "position")
    assert not d["ok"] and pos["problems"], d
    print("   6.3 记录无法回查：position 拦截")

    # 6.4 编造 evidence.quote
    bad = json.loads(json.dumps(answers))
    bad["evidence"][0]["quote"] = "A fabricated quote never present in the source."
    p = write_json(tmp / "bad4.json", bad)
    d = checks(work, p)
    ev = report_of(d, "evidence")
    assert not d["ok"] and ev["problems"], d
    bad_path = write_json(tmp / "bad4-result.json", bad)
    r = run([PY, SCRIPTS / "contract.py", "validate", "--result", bad_path,
             "--case", SKILL / "tests/mock_case/input/case.json",
             "--work", work], expect=(1,))
    vr = json.loads(r.stdout)
    assert not vr["ok"] and any("evidence.quote" in e for e in vr["errors"]), vr
    print("   6.4 编造证据：evidence 检查 + validate error 拦截")

    # 6.5 术语变体残留（标准形式消失）
    bad = json.loads(json.dumps(answers))
    bad["revised_text"] = bad["revised_text"].replace("scRNA-seq", "scRNA seq")
    p = write_json(tmp / "bad5.json", bad)
    d = checks(work, p)
    term = report_of(d, "terminology")
    assert not d["ok"] and term["problems"], d
    print("   6.5 术语变体残留：terminology 拦截")

    # 6.6 有记录的强度升级：仍然判错
    bad = json.loads(json.dumps(answers))
    bad["revised_text"] = bad["revised_text"].replace(
        "may improve", "proves to improve")
    bad["changes"].append({
        "id": "cx", "position": {"file": "sample_en.md", "paragraph": 1},
        "original": "may improve", "revised": "proves to improve",
        "type": "word_choice", "reason": "测试：有记录的强度升级",
        "severity": "style",
    })
    p = write_json(tmp / "bad6.json", bad)
    d = checks(work, p)
    stren = report_of(d, "strength")
    assert not d["ok"] and not stren["ok"], d
    assert any("该修改记录本身改变了限定强度" in x.get("issue", "")
               for x in stren["problems"]), stren
    print("   6.6 记录在案的 may→prove：strength 仍判错（不接受“有记录”）")

    # 6.7 审计字段与当前文本不一致（stale audit）
    bad = json.loads(json.dumps(answers))
    bad["revised_text"] = bad["revised_text"].replace("23.5%", "25.3%")
    assert bad["preservation_audit"]["status"] == "pass"
    p = write_json(tmp / "bad7.json", bad)
    d = checks(work, p)
    audit = report_of(d, "audit")
    assert not d["ok"] and not audit["ok"], d
    assert any("与当前文本不一致" in x.get("issue", "")
               for x in audit["problems"]), audit
    print("   6.7 改文后未更新审计：audit 现场重算并拦截")

    # 6.8 审计字段自报 fail：validate 必须报错
    bad = json.loads(json.dumps(answers))
    bad["preservation_audit"]["status"] = "fail"
    bad_path = write_json(tmp / "bad8-result.json", bad)
    r = run([PY, SCRIPTS / "contract.py", "validate", "--result", bad_path,
             "--case", SKILL / "tests/mock_case/input/case.json",
             "--work", work], expect=(1,))
    vr = json.loads(r.stdout)
    assert not vr["ok"] and any("preservation_audit" in e
                                for e in vr["errors"]), vr
    print("   6.8 preservation_audit=fail：validate error 拦截")

    # 6.9 数字改动即使有记录也判错（strict class）
    bad = json.loads(json.dumps(answers))
    bad["revised_text"] = bad["revised_text"].replace("23.5%", "25.3%")
    bad["changes"].append({
        "id": "cy", "position": {"file": "sample_en.md", "paragraph": 1},
        "original": "23.5%", "revised": "25.3%",
        "type": "format", "reason": "测试：有记录的数字改动",
        "severity": "style",
    })
    p = write_json(tmp / "bad9.json", bad)
    d = checks(work, p)
    audit = report_of(d, "audit")
    assert not d["ok"] and not audit["ok"], d
    assert any("数字/引用/图表指向被改" in x.get("issue", "")
               for x in audit["problems"]), audit
    print("   6.9 数字改动有记录：audit strict 仍拦截")

    # 6.10 删除审计字段也不能绕过
    bad = json.loads(json.dumps(answers))
    bad["revised_text"] = bad["revised_text"].replace("23.5%", "25.3%")
    bad.pop("preservation_audit", None)
    p = write_json(tmp / "bad10.json", bad)
    d = checks(work, p)
    audit = report_of(d, "audit")
    assert not d["ok"] and not audit["ok"], d
    print("   6.10 删除 preservation_audit：按当前文本重算并拦截")


# ---------------------------------------------------------------- 6. 守卫

def test_rule_guard():
    print("== 7. 规则守卫：强度不动 + 新规则命中 + 误改样例")
    sys.path.insert(0, str(SCRIPTS))
    import baseline
    import section_style

    # 受保护 token 归一
    assert baseline._hard_tokens("Fig.2") == baseline._hard_tokens("Fig. 2")
    assert baseline._hard_tokens("Table.1") == baseline._hard_tokens("Table 1")
    assert baseline._hard_tokens("23.5%") != baseline._hard_tokens("25.3%")
    assert baseline._hard_tokens("Fig. 2") != baseline._hard_tokens("Fig. 3")

    # 强度/因果句不被自动改写
    safe = [
        "The results may improve outcomes.",
        "The treatment could reduce mortality.",
        "The data suggest a positive trend.",
        "The evidence demonstrates a clear link.",
        "The method may possibly improve accuracy.",
        "The number of samples was small.",
        "We used a unilateral approach.",
        "We performed an analysis of variance.",
        "an hour and a university and an RNA-seq assay",
        "The results have shown consistent effects.",
        "He said \"we don't know\" in the report.",
    ]
    for text in safe:
        edits = baseline.collect_rule_edits(text)
        assert not edits, (text, [(e.original, e.revised) for e in edits])

    # 新规则命中
    got = {(e.original, e.revised) for e in baseline.collect_rule_edits(
        "We don't know; it's likely that the reason is because the data is noisy.")}
    assert ("don't", "do not") in got, got
    assert ("it's", "it is") in got, got
    assert ("the reason is because", "the reason is that") in got, got

    got = {(e.original, e.revised) for e in baseline.collect_rule_edits(
        "Much evidence support the claim, and this criteria is unclear.")}
    assert ("evidence support", "evidence supports") in got, got
    assert ("this criteria", "this criterion") in got, got

    # 章节识别
    assert section_style.classify_heading("Abstract") == "abstract"
    assert section_style.classify_heading("5 Discussions and conclusions") \
        == "discussion"
    assert section_style.classify_heading("2.4 RMT-guided sparse PCA "
                                          "outperforms baselines") is None
    assert section_style.classify_heading("Appendix A Proofs") == "back_matter"
    assert section_style.strength_counts("may suggest that these results show") \
        == {"weak": 1, "moderate": 1, "strong": 1}
    print("   受保护 token、11 条不改样例、新规则与章节识别全部通过")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="保留临时目录")
    args = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="polish-v3-test-"))
    try:
        result, work, _out = test_3_materials(tmp)
        test_5_materials(tmp)
        test_section_fixture(tmp)
        test_translation_pending(tmp)
        test_no_contract(tmp)
        test_empty_input(tmp)
        test_negatives(tmp, result, work)
        test_rule_guard()
    finally:
        if args.keep:
            print("临时目录保留：%s" % tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    print("\n全部通过。测试产物已清理。")


if __name__ == "__main__":
    main()
