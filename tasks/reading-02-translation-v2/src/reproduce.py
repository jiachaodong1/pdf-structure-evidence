#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
复现入口：把参数转交给 scripts/run_case.py。

存在的意义：部分 Harbor/Agent 运行时按惯例查找 src/reproduce.py 作为独立入口。
本脚本始终返回 0：即使子进程缺失、无法启动、超时或异常，也保证输出目录里有
一份合法的 result.json，不把失败变成 Harbor 的 RuntimeError。
子进程正常退出但没有写出 result.json（崩溃/被信号杀死/脚本损坏）时同样补写兜底结果。
"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_CASE = ROOT / "scripts" / "run_case.py"

DEFAULT_INPUT = "/input"
DEFAULT_OUTPUT = "/app/output"
DEFAULT_WORK = "/app/work"

DEFAULT_FIELDS = ["title", "language_direction", "translated_segments",
                  "glossary", "verification"]

CONTRACT_KEYS = ("output_contract", "outputContract", "output_schema",
                 "outputSchema", "required_outputs", "requiredOutputs",
                 "deliverables", "result_schema", "resultSchema", "outputs")

TITLE_ALIASES = ("title", "paper_title", "document_title", "papertitle",
                 "标题", "题目", "论文标题", "文献标题")
DIRECTION_ALIASES = ("language_direction", "language_pair",
                     "translation_direction", "direction", "source_language",
                     "sourcelanguage", "target_language", "targetlanguage",
                     "翻译方向", "语言方向")
SEGMENT_ALIASES = ("translated_segments", "bilingual_segments",
                   "segment_translations", "paragraph_translations",
                   "translations", "译文", "段落译文", "双语对照", "翻译结果")
GLOSSARY_ALIASES = ("glossary", "terminology_table", "term_table",
                    "term_glossary", "terminology", "术语表", "术语")
VERIFICATION_ALIASES = ("verification", "verification_report",
                        "translation_checks", "translation_verification",
                        "quality_checks", "译文核验", "核验报告", "质量检查")


def _arg_value(argv, names, default=None):
    """从命令行参数里解析某个选项的值；解析不到返回 default。"""
    for i, arg in enumerate(argv):
        for name in names:
            if arg == name and i + 1 < len(argv):
                return argv[i + 1]
            if arg.startswith(name + "="):
                return arg.split("=", 1)[1]
    return default


def _parse_output_dir(argv):
    """从命令行参数里尽力解析输出目录；解析不到用默认值。"""
    return Path(_arg_value(argv, ("--output", "--out"), DEFAULT_OUTPUT))


def _norm(name):
    return str(name).strip().lower().replace("-", "_").replace(" ", "_")


def _field_kind(name, contract_mod=None):
    """把契约字段名映射成兜底值类型；优先用 contract.py 的别名表。"""
    if contract_mod is not None:
        try:
            std = contract_mod.resolve_field(name)
            if std:
                return std
        except Exception:
            pass
    low = _norm(name)
    if low in TITLE_ALIASES:
        return "title"
    if low in DIRECTION_ALIASES:
        return "language_direction"
    if low in SEGMENT_ALIASES:
        return "translated_segments"
    if low in GLOSSARY_ALIASES:
        return "glossary"
    if low in VERIFICATION_ALIASES:
        return "verification"
    return None


def _load_case(input_dir, case_path):
    """尽力读取 case.json；读不到返回 (None, None)。"""
    candidates = []
    if case_path:
        candidates.append(Path(case_path))
    if input_dir:
        for name in ("case.json", "Case.json", "CASE.json"):
            candidates.append(Path(input_dir) / name)
    for path in candidates:
        try:
            if path.is_file():
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f), path
        except Exception:
            continue
    return None, None


def _load_contract_module():
    """尽力加载 scripts/contract.py；失败返回 None（不影响兜底）。"""
    try:
        scripts = str(ROOT / "scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        import contract  # noqa: F401
        return contract
    except Exception:
        return None


def _find_contract_manual(case):
    """不依赖 contract.py 递归查找 output_contract（兜底路径用）。"""
    def walk(obj, depth=0):
        if depth > 6 or obj is None:
            return None
        if isinstance(obj, dict):
            for key in CONTRACT_KEYS:
                if obj.get(key):
                    return obj[key]
            for val in obj.values():
                found = walk(val, depth + 1)
                if found is not None:
                    return found
        elif isinstance(obj, list):
            for val in obj:
                found = walk(val, depth + 1)
                if found is not None:
                    return found
        return None
    return walk(case)


def _manual_field_names(spec):
    """把契约 spec（字典/列表/文本/JSON 字符串）解析成字段名列表。"""
    if isinstance(spec, str):
        text = spec.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                return _manual_field_names(json.loads(text))
            except Exception:
                pass
        return re.findall(r"^\s*[-*]?\s*([A-Za-z_][\w]*)\s*[:：]", text, re.M)
    if isinstance(spec, dict):
        for wrapper in ("fields", "properties", "required", "items"):
            if wrapper in spec and isinstance(spec[wrapper], (dict, list)):
                names = _manual_field_names(spec[wrapper])
                if names:
                    return names
        return [str(k) for k in spec.keys()
                if str(k) not in ("type", "description", "$schema")]
    if isinstance(spec, list):
        names = []
        for item in spec:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                name = (item.get("name") or item.get("field") or item.get("id")
                        or item.get("key"))
                if name:
                    names.append(str(name))
        return names
    return []


def _contract_field_names(case, contract_mod):
    """按 case.json 的 output_contract 取字段名；取不到用默认字段。"""
    if case is not None:
        if contract_mod is not None:
            try:
                spec, _, _ = contract_mod.find_contract(case)
                names = [f["name"] for f in contract_mod.contract_fields(spec)]
                if names:
                    return names
            except Exception:
                pass
        try:
            names = _manual_field_names(_find_contract_manual(case))
            if names:
                return names
        except Exception:
            pass
    return list(DEFAULT_FIELDS)


def _case_id(case, case_path, contract_mod):
    if case is not None and contract_mod is not None:
        try:
            return contract_mod.case_id_of(case, case_path)
        except Exception:
            pass
    if isinstance(case, dict):
        for key in ("case_id", "caseId", "task_id", "taskId", "id"):
            if case.get(key):
                return str(case[key])
    if case_path:
        return Path(case_path).stem
    return "unknown-case"


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _verification_scaffold():
    return {
        "tool": "verify", "tool_version": "2.0.0",
        "status": "pending_translation",
        "segments_total": 0, "segments_translated": 0,
        "coverage": 0.0, "untranslated_count": 0, "problems_total": 0,
        "needs_human_confirmation": False,
        "note": "入口兜底：未运行核验。",
    }


def _write_emergency_result(output_dir, reason, input_dir=None, case_path=None):
    """兜底写出一份合法的最小 result.json；已有结果则不覆盖；写失败也不抛异常。"""
    try:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        target = out / "result.json"
        if target.is_file():
            return
        case, found_case_path = _load_case(input_dir, case_path)
        contract_mod = _load_contract_module()
        fields = _contract_field_names(case, contract_mod)
        result = {
            "case_id": _case_id(case, found_case_path or case_path, contract_mod),
            "status": "failed",
        }
        present = set()
        for name in fields:
            kind = _field_kind(name, contract_mod)
            if kind:
                present.add(kind)
            if kind in ("translated_segments", "glossary"):
                result[name] = []
            elif kind == "verification":
                result[name] = _verification_scaffold()
            elif kind in ("title", "language_direction"):
                result[name] = "未报告"
            elif kind == "evidence":
                result[name] = []
            elif kind == "status":
                result[name] = "failed"
            elif _norm(name) in ("case_id", "caseid"):
                # 契约显式包含 case_id 时保留已解析的案例 id，不被空串覆盖
                result[name] = result.get("case_id") or "unknown-case"
            elif _norm(name) == "evidence":
                result[name] = []
            elif _norm(name) == "status":
                continue
            else:
                result[name] = ""
        # 契约未声明时也补齐关键字段，保证下游不会对 null 调用 .strip()
        if "title" not in present:
            result["title"] = "未报告"
        if "language_direction" not in present:
            result["language_direction"] = "未报告"
        if "translated_segments" not in present:
            result["translated_segments"] = []
        if "glossary" not in present:
            result["glossary"] = []
        if "verification" not in present:
            result["verification"] = _verification_scaffold()
        result.setdefault("evidence", [])
        result["pending_fields"] = [
            n for n in fields
            if n != "status" and _norm(n) not in ("case_id", "caseid")
            and n in result and _is_empty(result.get(n))
        ]
        result["uncertainty"] = [{"note": "复现入口兜底：%s" % str(reason)[:500]}]
        result["sources"] = []
        result["change_log"] = [{"action": "reproduce_emergency_fallback"}]
        with open(target, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def _result_missing(output_dir):
    try:
        return not (Path(output_dir) / "result.json").is_file()
    except Exception:
        return True


def main():
    args = sys.argv[1:]
    if not args:
        args = ["--input", DEFAULT_INPUT, "--output", DEFAULT_OUTPUT,
                "--work", DEFAULT_WORK]
    output_dir = _parse_output_dir(args)
    input_dir = Path(_arg_value(args, ("--input",), DEFAULT_INPUT))
    case_path = _arg_value(args, ("--case",), None)
    if not RUN_CASE.is_file():
        _write_emergency_result(output_dir,
                                "run_case.py 入口缺失：%s" % RUN_CASE,
                                input_dir=input_dir, case_path=case_path)
        return 0
    cmd = [sys.executable, str(RUN_CASE)] + args
    try:
        proc = subprocess.run(cmd, timeout=840, check=False)
    except Exception as exc:  # noqa: BLE001 - 启动失败/超时/任何子进程异常都不向上抛
        try:
            sys.stderr.write("reproduce: run_case subprocess failed: %s: %s\n"
                             % (type(exc).__name__, exc))
        except Exception:
            pass
        if _result_missing(output_dir):
            _write_emergency_result(
                output_dir,
                "子进程异常：%s: %s" % (type(exc).__name__, exc),
                input_dir=input_dir, case_path=case_path)
        return 0
    # run_case 正常退出但没写出 result.json（崩溃/被信号杀死/脚本损坏）也要兜底
    if _result_missing(output_dir):
        _write_emergency_result(
            output_dir,
            "run_case 未写出 result.json（returncode=%s）" % proc.returncode,
            input_dir=input_dir, case_path=case_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
