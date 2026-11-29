#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
提交包自检：
- 只允许 .md/.json/.py/.txt；
- 文件数 <= 50，单文件 <= 500KB，总计 <= 2MB；
- 无符号链接、无 __pycache__ / .pyc / .log；
- GITHUB_URL.txt 前两行符合要求；
- 所有 JSON 可解析、所有 Python 可编译；
- 不含本机绝对路径、私有论文编号或平台令牌。

运行：
  python3 -B tests/check_package.py
"""

import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ALLOWED = {".md", ".json", ".py", ".txt"}
MAX_FILES = 50
MAX_FILE = 500 * 1024
MAX_TOTAL = 2 * 1024 * 1024
GITHUB_URL = ("https://github.com/jiachaodong1/pdf-structure-evidence/tree/main/"
              "tasks/writing-03-intro-model")
FORBIDDEN_PATH = re.compile(r"/home/[a-z]+|/mnt/c/Users|C:\\\\Users")
FORBIDDEN_IDS = re.compile(r"2608\.17550|sk-[A-Za-z0-9]{10,}|API_KEY|TOKEN=")
SELF = Path(__file__).resolve()


def main():
    errors, warnings = [], []
    files = []
    for p in SKILL.rglob("*"):
        if p.is_symlink():
            errors.append("禁止符号链接：%s" % p.relative_to(SKILL))
            continue
        if p.is_dir():
            if p.name in ("__pycache__", ".git"):
                errors.append("禁止目录：%s" % p.relative_to(SKILL))
            continue
        files.append(p)
    if len(files) > MAX_FILES:
        errors.append("文件数 %d 超过 %d" % (len(files), MAX_FILES))
    total = 0
    for p in files:
        rel = p.relative_to(SKILL)
        suffix = p.suffix.lower()
        size = p.stat().st_size
        total += size
        if suffix not in ALLOWED:
            errors.append("不允许的扩展名：%s" % rel)
        if suffix == ".log" or p.name.endswith(".pyc"):
            errors.append("禁止文件：%s" % rel)
        if size > MAX_FILE:
            errors.append("单文件超过 500KB：%s（%d bytes）" % (rel, size))
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append("非 UTF-8 文本：%s" % rel)
            continue
        if FORBIDDEN_PATH.search(text) and p.resolve() != SELF:
            errors.append("含本机绝对路径：%s" % rel)
        if FORBIDDEN_IDS.search(text) and p.resolve() != SELF:
            errors.append("含私有编号/令牌样式：%s" % rel)
        if suffix == ".json":
            try:
                json.loads(text)
            except Exception as exc:
                errors.append("JSON 解析失败：%s（%s）" % (rel, exc))
        if suffix == ".py":
            try:
                compile(text, str(rel), "exec")
            except SyntaxError as exc:
                errors.append("Python 语法错误：%s（%s）" % (rel, exc))
    if total > MAX_TOTAL:
        errors.append("总大小超过 2MB：%d bytes" % total)

    gurl = SKILL / "GITHUB_URL.txt"
    if not gurl.exists():
        errors.append("缺少 GITHUB_URL.txt")
    else:
        lines = [x.strip() for x in gurl.read_text(encoding="utf-8").splitlines() if x.strip()]
        if len(lines) < 2 or lines[0] != GITHUB_URL or lines[1] != "SKILL.md":
            errors.append("GITHUB_URL.txt 前两行不符合要求：%r" % lines[:2])

    skill_md = SKILL / "SKILL.md"
    if not skill_md.exists():
        errors.append("缺少 SKILL.md")
    else:
        head = skill_md.read_text(encoding="utf-8")[:600]
        if not head.startswith("---"):
            errors.append("SKILL.md 缺少 YAML frontmatter")
        elif "name:" not in head or "description:" not in head:
            errors.append("SKILL.md frontmatter 缺 name/description")

    print(json.dumps({
        "ok": not errors,
        "files": len(files),
        "bytes": total,
        "max_files": MAX_FILES,
        "max_total_bytes": MAX_TOTAL,
        "errors": errors,
        "warnings": warnings,
    }, ensure_ascii=False, indent=1))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
