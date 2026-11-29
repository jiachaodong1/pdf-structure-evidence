# 外部静态评审与加固记录（v4.1）

本文件记录一次提交前的独立外部审查，以及据此完成的确定性加固。审查方式是把
`task.md` 与 8 个核心文件（SKILL、run_case、methods_checks、evidence_pack、
reporting-checklist、model-writing-brief、output-schema、task.md）交给网页端
通用模型，按官方 100 分表做静态推演。它是**推断性评审**，不是官方分数，也不是
平台 Harness 实测；这里只把它当作“找缺口”的输入。

## 评审指出的主要缺口

1. 语义字段“写满”不等于“写好”：`coverage` 只做关键词命中，不检查同一参数的
   多个上下文（base/big、训练/验证/测试）是否分开写。
2. 证据包对多上下文参数标注不足，模型在预算紧张时容易混写或误写 not reported。
3. 数字豁免白名单偏窄：`Eq. (3)`、`§2.1`、版本号、`10×10` 维度写法可能误报。
4. 缺少 LICENSE、冒烟脚本与可复核的示例输出锚点。
5. 评审看到的上传副本尾部截断（实为上传阅读截断；本地 `ast.parse` 与
   `py_compile` 均通过，已在本文件记录核验命令）。

## 已完成的加固

| 项 | 改动 | 验证 |
|----|------|------|
| R1 多上下文一致性 | `methods_checks.context_report`：同名参数多上下文/多取值时，检查正文是否逐一出现；warning 级，不拦截 | 合成用例：缺 `0.0002` 时给出 warning；补写后 warning=0 |
| R2 证据包密度 | `evidence_pack.multi_context_params` + 字段简报“⚠ 多上下文参数”段；模板参数上限 16→24、数据集 4→6 | `tests/run_local_test.py` 全绿；模板含多上下文提示 |
| R3 入口健壮性 | 核对 `run_case.py` 尾部闭合；`ast.parse`、`py_compile` 通过 | 见下方命令 |
| R4 数字豁免 | 扩充 `Eq. (3)`、`§`、version、`top-10`、`10×10`；`accuracy of 0.87` 在阈值/协议语境下豁免 | 负例仍能拦截编造数字；结果值检查保留 |
| R6 工程卫生 | 新增 `LICENSE.md`（MIT）、`tests/smoke.py`、示例输出字段自检 | `python3 tests/smoke.py` 通过 |

## 本地核验命令

```bash
cd skill
python3 -c "import ast,pathlib; ast.parse(pathlib.Path('scripts/run_case.py').read_text()); print('AST OK')"
python3 -m py_compile scripts/*.py
python3 tests/smoke.py
```

结果：AST OK；语法检查通过；`run_case` 输出六个语义字段 pending；模拟模型
answers 的 apply/validate 全绿（checks 98、coverage 98、evidence 70/70）；中文
端到端 validate ok；契约别名 ok；公开 arXiv 1706.03762 摄取与 quote 回查通过。

## 未采纳的建议（避免过度设计）

- 不做 LLM 自动评判“方法叙事质量”：与“脚本只做确定性检查”的定位冲突；
- 不给 coverage 加语义相似度打分：本地启发式分数不进入官方评分；
- 不自动改写正文：违反 model-first；
- 不把 warning 全部升级为 fail：会误杀合法写法（如中文正文夹英文术语）。
