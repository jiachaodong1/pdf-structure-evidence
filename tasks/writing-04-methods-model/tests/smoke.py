#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""model-first v4 冒烟测试：语法检查 + 本地全量自测 + 示例输出校验。

用法（在 skill/ 目录下）：python3 tests/smoke.py
"""

import json
import pathlib
import subprocess
import sys

SKILL = pathlib.Path(__file__).resolve().parent.parent


def main():
    print("[1/3] 语法检查")
    py = sys.executable
    for p in sorted((SKILL / "scripts").glob("*.py")):
        r = subprocess.run([py, "-m", "py_compile", str(p)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print(r.stderr[-2000:])
            return 1

    print("[2/3] 本地全量自测（run_case → 模拟模型答案 → apply/checks/validate/export）")
    r = subprocess.run([py, str(SKILL / "tests/run_local_test.py")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        return 1
    print(r.stdout[-500:].strip())

    print("[3/3] 示例输出自检（示例数据，仅验证契约字段与证据字段结构）")
    d = json.loads((SKILL / "examples/example-output.json").read_text(
        encoding="utf-8"))
    assert d.get("_example_note"), "示例输出必须标注 _example_note"
    for key in ("case_id", "status", "evidence", "confirm_items",
                "methods_section", "experimental_setup", "steps",
                "parameters", "datasets", "controls", "reproducibility",
                "limitations"):
        assert key in d, "缺少契约字段: %s" % key
    assert d["status"] in ("success", "partial", "undetermined", "failed")
    print("示例输出字段完整，status=%s，evidence=%d 条"
          % (d["status"], len(d.get("evidence") or [])))
    print("冒烟测试通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
