# 版本对照与本地实测（v1 / v2 / v3；不是正式 Benchmark）

**口径声明（重要）**：

- 本文件是**单组公开/合成材料上的本地实测**，不是平台正式白板、盲评或官方分。
- v1 的官方分 66 来自平台（写作01，`partial`）；v2 已提交、尚未出分；v3 未提交。
  本文件**不预测**任何版本的官方分。
- 没有接入真实基础 Agent 的在线结果；基础 Agent 一侧按题面明示的典型失败模式
  构造负例，用来验证检查能否拦截。

## 1. 机制差异

| 维度 | v1（官方 66，partial） | v2 | v3 |
|------|------------------------|----|----|
| `revised_text` | 留给 Agent 补答 | baseline 自动生成 | baseline 自动生成 |
| `changes` | 留给 Agent 补答 | 每条编辑自动记录 | 每条编辑自动记录 |
| `terminology_table` | 约束预填，首次出现靠 Agent | 约束 + 显式定义自动检测 | 同 v2 |
| `preservation_audit` | 无 | 无 | **8 类 token + 三层强度 + 术语核心形式，自动生成** |
| `section_map` | 无 | 无 | **章节识别 + 分节语气密度 + 强度是否保持** |
| `evidence` | Agent 补 | 每条修改自动 quote | 同 v2 |
| 限定强度守卫 | 无 | 仅 `_hard_tokens`（数字/引用/图表） | **编辑前 strength/logic 守卫 + 结果级 strength 检查 + 审计** |
| 分节语气 | 无 | 无 | **识别但不自动改写；绝对化/无数字“显著”进 confirm_items** |
| 运行后状态 | 有 pending → partial | 字段齐全 → success | 字段齐全且 audit pass → success；强度/审计违规 → partial |

## 2. 本地实测（确定性脚本，无模型调用）

测试材料：

- 3 材料：`tests/mock_case/input/`（合成英文段落、合成中文摘要、公开 arXiv
  摘要 arXiv:2301.11270）；
- 5 材料：上述 3 份 + 运行时生成的同内容 docx + PDF（不随 Skill 分发二进制）；
- 分节 fixture：`tests/fixtures/section_hedging_en.md`（六节）+
  `chinglish_en.md` + `zh_academic.md`。

| 指标 | v2（3 材料） | v3（3 材料） | v3（5 材料） | v3（分节 fixture） |
|------|--------------|--------------|--------------|---------------------|
| 摄取文档数 | 3 | 3 | 5 | 4 |
| changes | 18 | 18 | 30 | 22 |
| `status` / `pending_fields` | success / [] | success / [] | success / [] | success / [] |
| `validate` | ok，0 error | ok，0 error | ok，0 error | ok，0 error |
| `checks.py all` | 通过（6 项） | 通过（8 项，含 strength/audit） | 通过 | 通过 |
| 识别章节 | — | 3 个（均为 front_matter，材料无章节标题） | 5 个 | 9 个条目（含 6 个标准节） |
| 审计受保护 token | — | 30 | — | 32 |
| 限定强度 | 未单独检查 | preserved | preserved | preserved |
| confirm_items | — | 1 | — | 6 |

说明：

- 3 材料上 v2/v3 的 changes 都是 18：v3 新规则没有在该合成材料上额外命中，
  但 v3 增加了审计与强度检查；分节 fixture 专门触发新规则（20 条）。
- 5 材料的 docx/PDF 由测试脚本现场生成，避免把二进制放进 Skill 包；内容与
  3 材料相同，用于验证“多格式同内容不漂移、术语按文件独立计算首次出现”。
- 分节 fixture 的 section_hedging_en.md 六节均被识别，`strength_preserved=True`；
  Discussion 的 `proves that ... always` 与 Results 的无数字 `was significant`
  只进入 `confirm_items`，未被改写。另含 `tumour/tumor` 写法漂移与 `RMT`
  定义晚于首次使用的提示。

## 3. 负例拦截（v3 本地实测）

| 违规改写 | 检查结果 |
|----------|----------|
| `23.5%→25.3%`、`Fig. 2→Fig. 3`、`may improve→prove` | conservation 拦截 number/fig_ref/hedge；**strength 同时报错** |
| 整句重写且 `changes=[]` | record 拦截“文本有改动但 changes 为空” |
| 修改记录 `original` 改成原文没有的句子 | position 拦截 |
| 编造 `evidence.quote` | evidence 拦截 + validate error |
| 全文把 `scRNA-seq` 写成 `scRNA seq` | terminology 拦截 |
| `may improve→proves` 且补了一条 changes 记录 | **strength 仍报错**：不接受“有记录”作为升级理由 |
| 改 `revised_text` 但保留旧 `preservation_audit=pass` | **audit 现场重算**并报“与当前文本不一致” |
| `preservation_audit.status=fail` | validate error，status 降 partial |
| `23.5%→25.3%` 且补了一条 changes 记录 | **audit strict 仍判错**：数字/引用/图表有记录也不接受 |

## 4. 质量增益的边界

- 确定性增益集中在“任务完成度 + 没改坏 + 讲得清”：契约字段完整、逐条记录、
  守恒/强度检查、quote 回查、审计表、分节坐标。
- “改得对、说得像”的上限取决于规则覆盖与执行 Agent 的精修；baseline 不替代
  人工润色，语义候选写入 `confirm_items`。
- 单组材料、无盲评，不构成统计结论；正式质量对比以组织方白板为准。
- v3 新增的 `section_map`/`preservation_audit` 是**证据字段**，不是分数；
  第三方应据表复核，而不是只看 `status=success`。

## 5. 复现方法

```bash
cd skill
python3 tests/run_local_test.py
python3 /path/to/check_skill_package.py .
```

测试只依赖 Python 标准库；5 材料中的 PDF 生成需要 PyMuPDF，缺库时自动用
第 5 份文本替代并打印说明，不影响其余断言。
