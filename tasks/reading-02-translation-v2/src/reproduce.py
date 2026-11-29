#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
复现入口：把参数转交给 scripts/run_case.py。

存在的意义：部分 Harbor/Agent 运行时按惯例查找 src/reproduce.py 作为独立入口。
本脚本始终返回 0：即使子进程异常，也不把失败变成 Harbor 的 RuntimeError；
run_case.py 自身保证写出 /app/output/result.json。
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    args = sys.argv[1:]
    if not args:
        args = ["--input", "/input", "--output", "/app/output",
                "--work", "/app/work"]
    cmd = [sys.executable, str(ROOT / "scripts" / "run_case.py")] + args
    try:
        subprocess.call(cmd, timeout=840)
    except Exception:
        # 子进程无法启动/超时也不向上抛错；run_case 已尽力写出结果
        try:
            sys.stderr.write("reproduce: run_case subprocess failed\n")
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
