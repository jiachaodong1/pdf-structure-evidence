# 本地单案例对照：基础稿 vs 本 Skill

> **口径**：单案例、本地构造、人工判定，不是平台正式 Benchmark，也不代表官方评分。基线稿由同一模型在**未加载本 Skill、未使用证据包/校验脚本**的条件下写的一版；Skill 稿走完整 `run_case → apply → compose → validate` 流程。两边使用同一份 mock 材料（公开 arXiv:2608.17550 的摘要、事实表、重组相关工作笔记、12 条 BibTeX）。

## 1. 材料与方法

- 案例：`tests/mock_case/`（`case.json` 明确标注 mock）
- 基线稿：`tests/mock_case/baseline.md`（模拟基础 Agent：泛化背景 + 按题名逐条罗列）
- Skill 稿：`tests/mock_case/answers.json` + `scripts/` 全流程
- 判定：`contract.py validate` 的确定性指标 + 人工检查分组/比较/空白/贡献
- 运行时间：mock 摄取 0.25 s，完整测试 1.59 s；16 页公开 PDF 摄取约 13 s（本机）

## 2. 指标对照

| 指标 | 基线稿 | 本 Skill 稿 | 说明 |
|------|--------|-------------|------|
| 正文引用标记可解析 | 11/12（1 个未知 key） | 12/12 | 基线含 `[@niu2025]`，但文献库无此条 |
| 独有被引文献 | 12/12 | 12/12 | 覆盖率不是差异点 |
| 引言引用标记 | 0 | 13 处 | 基线引言无引用 |
| 相关工作分组 | 0（一段罗列） | 4 组 | 扁平解析 / 元素级代码生成 / 基准 / 综述 |
| 比较维度 | 0 处显式维度 | 4 组各有 dimension | 基线仅 “many works are related” |
| 比较性表述 | 1 处 however，0 处 in contrast/limitation | 每组有 however/but/limitation | 基线是逐篇摘要式罗列 |
| 研究空白推导 | 无 supporting works | 3 条 gap_derivation，均带 key | 基线只说 “there are still challenges” |
| 贡献-证据锚点 | 0 | 3/3 | 基线贡献为“提出框架/构建数据集/广泛实验” |
| 论断账本 | 无 | 12 条；11 supported + 1 author_judgment | 基线无 claim/evidence |
| 证据 quote 可回查 | 0 | 17/17 | 基线无证据 |
| validate errors / warnings | 不适用（无 result 结构） | 0 / 0 | 基线无契约交付 |

## 3. 基线稿的具体失败

1. **背景空转**：`In recent years, document AI has attracted widespread attention...` 没有具体任务/失败模式。
2. **相关工作逐篇罗列**：12 个工作各一句，没有分组、比较维度、结论/局限。
3. **空白无依据**：`there are still some challenges`，没有 supporting works。
4. **贡献不可核对**：`we propose a new framework / build a new dataset / conduct extensive experiments`，找不到方法/图表锚点。
5. **引用与论断脱节**：引言无引用；相关工作引用只说明“某系统是某系统”。

## 4. Skill 稿的改进

1. 引言按“领域事实 → 具体失败模式 → 现有尝试不足 → 本文表示 → 贡献”组织，12 处引用落在具体句。
2. 相关工作按 4 条路线分组，每组写“做法—结论/适用条件—局限—与本文关系”。
3. `gap_derivation` 3 条，每条有 supporting works 与本文对应关系。
4. `contribution_map` 3 条，均带 anchor quote。
5. `claim_ledger` 12 条，11 条 supported（引用或证据），1 条 author judgment 显式标注。
6. `validate` 0 error / 0 warning；引用全部可回查，证据 quote 全部命中。

## 5. 不能从本对照推出的结论

- 不能推出“本 Skill 在所有学科/语言/期刊都优于基础 Agent”——只测了一个计算机领域英文案例。
- 不能推出“基线稿代表平台基础 Agent 的真实水平”——它是本地模拟稿，可能偏弱。
- 不能推出“分组数 4 是最优”——分组应按材料与贡献调整。
- 不能推出“warning=0 等于学术质量高”——validate 只查一致性，不判断创新性与论证深度。
- 运行时间受机器/材料影响；PDF 解析时间随页数增长。

## 6. 复现

```bash
python3 tests/run_local_test.py
```

测试会重新生成 `tests/mock_case/test_run/`（work/out/validation），并验证：

- 基线稿中的未知引用会被 `unresolved_citation` 拦截
- 伪造 quote 会被 `quote_not_found` 拦截
- Skill 稿 `validate.ok=true`，citations=12，evidence 17/17，groups=4
