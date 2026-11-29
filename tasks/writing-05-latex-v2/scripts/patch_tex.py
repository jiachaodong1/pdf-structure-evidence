#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
安全应用源码补丁：按 fix_plan 修复 LaTeX 源码并留下可复核记录。

补丁格式（JSON）：
{
  "patches": [
    {"file": "main.tex", "line": 8,
     "old": "\\usepackage{amsmath}",          # 必须唯一匹配；留空则按 line 插入
     "new": "\\usepackage{amsmath}\n\\usepackage{booktabs}",
     "rationale": "表格使用 booktabs 三线表命令"},
    {"file": "sections/method.tex", "line": 18,
     "old": "\\toprule", "new": "\\toprule", "occurrence": 1}
  ]
}

安全策略：
- 只允许修改 project 目录内的普通文件（拒绝绝对路径、..、符号链接）
- old 必须在文件中匹配；多匹配时必须给 occurrence，或 line 用于就近选择
- old 为空时按 line 在行前插入 new
- 默认写入 <project>/changes.json（供 run_case.py 读取），不修改 /input 原件
- --dry-run 只报告不写盘
"""

import argparse
import difflib
import hashlib
import json
import os
import sys
from pathlib import Path

MAX_FILE_BYTES = 8 * 1024 * 1024


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def safe_target(project, rel):
    """解析项目内文件路径；拒绝越界与符号链接。"""
    project = Path(project).resolve()
    p = Path(str(rel))
    if p.is_absolute():
        raise ValueError("补丁 file 必须是相对项目根目录的路径：%s" % rel)
    target = (project / p).resolve()
    try:
        target.relative_to(project)
    except ValueError:
        raise ValueError("补丁路径越出项目目录：%s" % rel)
    if target.is_symlink():
        raise ValueError("拒绝修改符号链接：%s" % rel)
    if not target.exists():
        raise ValueError("文件不存在：%s" % rel)
    if target.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("文件过大，拒绝修改：%s" % rel)
    return target


def locate_occurrences(text, old, line=None):
    """返回 old 在 text 中的 (start,end) 列表，按出现顺序。"""
    positions = []
    start = 0
    while True:
        idx = text.find(old, start)
        if idx < 0:
            break
        positions.append((idx, idx + len(old)))
        start = idx + max(1, len(old))
    return positions


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def apply_one(project, patch, dry_run):
    rel = patch.get("file") or patch.get("path")
    if not rel:
        return {"ok": False, "reason": "缺少 file 字段", "patch": patch}
    try:
        target = safe_target(project, rel)
    except ValueError as exc:
        return {"ok": False, "reason": str(exc), "patch": patch}
    text = target.read_text(encoding="utf-8", errors="replace")
    old = patch.get("old")
    new = patch.get("new")
    line = patch.get("line")
    if new is None:
        return {"ok": False, "reason": "缺少 new 字段", "file": rel, "patch": patch}
    before_hash = sha256_text(text)

    if old in (None, ""):
        if not line:
            return {"ok": False, "reason": "old 为空时必须提供 line（插入点）",
                    "file": rel, "patch": patch}
        lines = text.splitlines(keepends=True)
        if not (1 <= int(line) <= len(lines) + 1):
            return {"ok": False, "reason": "line 越界：%s" % line, "file": rel,
                    "patch": patch}
        insert_at = sum(len(x) for x in lines[:int(line) - 1])
        change_start, change_end = insert_at, insert_at
        new_text = text[:insert_at] + new + text[insert_at:]
        applied_line = int(line)
        match_note = "按行插入"
    else:
        positions = locate_occurrences(text, old)
        if not positions:
            return {"ok": False, "reason": "old 在文件中未找到（需逐字匹配，含空格）",
                    "file": rel, "patch": patch}
        occurrence = patch.get("occurrence")
        if occurrence:
            idx = int(occurrence) - 1
            if idx < 0 or idx >= len(positions):
                return {"ok": False,
                        "reason": "occurrence=%s 超出匹配数 %d" % (occurrence, len(positions)),
                        "file": rel, "patch": patch}
            start, end = positions[idx]
            match_note = "第 %d 处匹配" % occurrence
        elif len(positions) == 1:
            start, end = positions[0]
            match_note = "唯一匹配"
        elif line:
            # 多匹配时按 line 就近选择，并在报告中注明
            target_line = int(line)
            start, end = min(positions, key=lambda p: abs(line_of(text, p[0]) - target_line))
            match_note = "多匹配，按 line 就近选择"
        else:
            return {"ok": False,
                    "reason": "old 有 %d 处匹配；请提供 occurrence 或 line" % len(positions),
                    "file": rel, "patch": patch, "matches": [
                        {"line": line_of(text, p[0]), "text": old[:80]} for p in positions[:10]]}
        new_text = text[:start] + new + text[end:]
        applied_line = line_of(text, start)
        change_start, change_end = start, end

    if new_text == text:
        return {"ok": True, "changed": False, "file": rel, "line": applied_line,
                "reason": "内容相同，无需修改", "patch": patch}
    if dry_run:
        return {"ok": True, "changed": False, "dry_run": True, "file": rel,
                "line": applied_line, "reason": match_note, "patch": patch,
                "diff_preview": _diff(text, new_text, rel)}
    target.write_text(new_text, encoding="utf-8")
    return {
        "ok": True, "changed": True, "file": rel, "line": applied_line,
        "match": match_note, "rationale": patch.get("rationale"),
        "sha256_before": before_hash, "sha256_after": sha256_text(new_text),
        "old": (old or "")[:300], "new": (new or "")[:300],
        "diff_preview": _diff(text, new_text, rel),
    }


def _diff(before, after, rel, context=2):
    diff = list(difflib.unified_diff(
        before.splitlines(), after.splitlines(),
        fromfile="a/" + rel, tofile="b/" + rel, lineterm="", n=context))
    return diff[:80]


def main():
    ap = argparse.ArgumentParser(description="安全应用 LaTeX 源码补丁")
    ap.add_argument("--project", required=True)
    ap.add_argument("--patches", required=True)
    ap.add_argument("--report", default=None,
                    help="默认写入 <project>/changes.json")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    project = Path(args.project).resolve()
    if not project.is_dir():
        print(json.dumps({"ok": False, "error": "项目目录不存在：%s" % project},
                         ensure_ascii=False, indent=1))
        return 2
    data = load_json(args.patches)
    patches = data.get("patches") if isinstance(data, dict) else data
    if not isinstance(patches, list):
        print(json.dumps({"ok": False, "error": "补丁文件必须是列表或 {patches: [...]}"},
                         ensure_ascii=False, indent=1))
        return 2

    results = []
    failed = 0
    for i, patch in enumerate(patches, 1):
        try:
            r = apply_one(project, patch, args.dry_run)
        except Exception as exc:
            r = {"ok": False, "reason": "异常：%s" % exc, "patch": patch}
        r["index"] = i
        if not r.get("ok") or (r.get("ok") and not r.get("changed")
                               and not r.get("dry_run") and r.get("reason") != "内容相同，无需修改"):
            if not r.get("ok"):
                failed += 1
        results.append(r)
        print("[%d] %s %s:%s %s" % (i, "OK" if r.get("ok") else "FAIL",
                                    r.get("file", "?"), r.get("line", "?"),
                                    r.get("reason") or r.get("match") or ""),
              file=sys.stderr)

    report = {
        "project": str(project),
        "dry_run": bool(args.dry_run),
        "patches_total": len(patches),
        "applied": sum(1 for r in results if r.get("changed")),
        "failed": failed,
        "results": results,
        "changes": [{"file": r.get("file"), "line": r.get("line"),
                     "rationale": r.get("rationale"),
                     "sha256_before": r.get("sha256_before"),
                     "sha256_after": r.get("sha256_after")}
                    for r in results if r.get("changed")],
        "note": "changes.json 由 patch_tex.py 生成；可被 run_case.py 读取为修改记录。",
    }
    report_path = Path(args.report) if args.report else project / "changes.json"
    if not args.dry_run:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=1),
                               encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
