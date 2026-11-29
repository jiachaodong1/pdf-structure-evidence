#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
复现入口：把参数转交给 scripts/run_case.py。

存在的意义：部分 Harbor/Agent 运行时按惯例查找 src/reproduce.py 作为独立入口。
本脚本始终返回 0：即使子进程异常，也不把失败变成 Harbor 的 RuntimeError；
run_case.py 自身保证写出 /app/output/result.json。若子进程没有写出结果
（例如解释器/脚本损坏），本脚本补写一份最小 failed result.json。
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _arg_value(args, name, default):
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default


def _emergency_result(args):
    """子进程没有产出时，补写最小 failed result.json（不编造内容）。"""
    output = _arg_value(args, "--output", None)
    candidates = [p for p in (output, "/app/output", "./output",
                              "/tmp/app-output") if p]
    payload = {
        "case_id": "unknown-case",
        "status": "failed",
        "pending_fields": [],
        "uncertainty": [{"note": "reproduce 入口未拿到 run_case 的 result.json；"
                                 "已写出最小 failed 结果作为兜底，不编造内容。"}],
        "evidence": [],
        "sources": [],
        "change_log": [{"action": "reproduce_emergency", "tool": "reproduce"}],
    }
    for cand in candidates:
        try:
            d = Path(cand)
            d.mkdir(parents=True, exist_ok=True)
            target = d / "result.json"
            if target.exists():
                return
            with open(target, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=1)
            return
        except Exception:
            continue


def main():
    args = sys.argv[1:]
    if not args:
        args = ["--input", "/input", "--output", "/app/output",
                "--work", "/app/work"]
    cmd = [sys.executable, str(ROOT / "scripts" / "run_case.py")] + args
    try:
        # subprocess.run 超时会终止子进程；call 不会，容易留下僵尸进程
        subprocess.run(cmd, timeout=840, check=False)
    except Exception:
        # 子进程无法启动/超时也不向上抛错；run_case 已尽力写出结果
        try:
            sys.stderr.write("reproduce: run_case subprocess failed\n")
        except Exception:
            pass
    _emergency_result(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
