# 本地测试记录与复现

## 1. 一键测试

```bash
cd skill
python3 tests/run_local_test.py
```

最近一次运行（2026-11，Linux/WSL，Python 3.14，PyMuPDF 2.2）：

```
[1/6] run_case.py 摄取与契约草稿
  - 文献库 12 条，事实 17 条，分组 4 个，pending=[introduction, related_work, research_gap, gap_derivation, contributions, related_work_groups, contribution_map, claim_ledger, citations]
[2/6] apply 合并补答
[3/6] compose 引用归一化与导出
[4/6] validate 必须 ok
  - 引用 12，证据 17/17，论断支持 11，分组 4
[5/6] 负例：未知引用与伪造 quote 必须被拦截
  - 已拦截：quote_not_found, unresolved_citation
[6/6] 自定义契约字段进入 pending 与模板
  - 自定义字段已列入 pending 并生成模板

全部通过。
```

耗时：mock 摄取约 0.25 s；完整测试约 1.6 s。

## 2. 测试材料

| 文件 | 来源/性质 | 用途 |
|------|-----------|------|
| `input/abstract.md` | 公开 arXiv:2608.17550 摘要（逐字，注明来源） | 背景/贡献事实 |
| `input/fact_sheet.md` | 由公开论文正文整理的事实摘要（合成重述，非原文整段） | 方法/结果/局限 |
| `input/related_work_notes.md` | 按路线重组的公开事实（合成重述） | 分组与转述 |
| `input/outline.md` | 合成写作提纲 | 大纲路径 |
| `input/library.bib.txt` | 公开论文参考文献表中的 12 条，元数据核对 | 文献库 |
| `input/case.json` | 合成 mock 契约 | 契约驱动 |
| `input/task.md` | 合成任务说明 | 触发 |
| `answers.json` | mock 补答（示例，不是正式答案） | 端到端 |
| `baseline.md` | 模拟基础 Agent 稿（示例） | 失败模式对照 |

所有 mock 文件都标注“仅作本地测试材料/示例”，不是平台正式案例，也不冒充参赛答案。

## 3. 真实 PDF 测试（不随包分发）

用公开 arXiv:2608.17550 的 16 页 PDF 测试 PDF 路径（PDF 不放进 Skill 包，避免体积/版权问题）：

```bash
mkdir -p /tmp/w3in
cp /path/to/arxiv-2608.17550.pdf /tmp/w3in/paper.pdf
cat > /tmp/w3in/case.json <<'EOF'
{"case_id":"pdf-test","task":"Write Introduction and Related Work.","citation_style":"ieee",
 "output_contract":{"introduction":"引言","related_work":"相关工作","citations":"引用",
 "evidence":"证据","research_gap":"研究空白","contribution_map":"贡献对照",
 "related_work_groups":"分组","claim_ledger":"论断"}}
EOF
python3 scripts/run_case.py --input /tmp/w3in --output /tmp/w3out --work /tmp/w3work
```

观察结果：

- 解析 16 页、38 条参考文献；正文引用（`[n]`）可映射到条目
- 识别 23 个章节，Related Work 的 2.1/2.2 子节成为分组来源
- 抽取约 65 条 source facts；生成 6 个分组（2 个来自论文 Related Work，其余按题名路线补齐）
- 摘要/作者从 PDF 元数据与块级阅读顺序兜底；作者 14 人识别成功
- 耗时约 13 s（含 PyMuPDF 表格/图注/参考文献解析）
- 用程序化补答跑 apply/compose/validate，`ok=true`；证据 quote 全部可回查

已知噪声：

- 会议模板的摘要跨栏顺序需要块级重排；脚本已按“栏 → y”重排，仍可能有脚注编号混入
- PDF 参考文献条目切分是启发式；个别条目的期刊/会议字段会被并入标题
- 图表/公式只保留题注/编号，不还原图内数据

## 4. 中文路径测试

用合成中文摘要 + 3 条中文 BibTeX 测试：

- 语言检测 `zh`；样式 `gbt7714`
- 中文句子切分、贡献/问题/结果分类可用
- 中文文献条目作者/期刊解析可用
- 分组在文献少时退化为“综述/其他”；真实案例应提供大纲或相关工作笔记

## 5. 负例

| 负例 | 预期 | 实测 |
|------|------|------|
| 正文加 `[@not_in_library]` | `unresolved_citation` error | 拦截 |
| evidence quote 改成不存在的句子 | `quote_not_found` error | 拦截 |
| pending 未清空却写 `status=success` | `status_mismatch` error | 拦截 |
| 自定义契约字段未补答 | 进入 `pending_fields` 与模板 | 通过 |
| 文献库为空 | warning + partial，不虚构引用 | 见 `limitations.md` |

## 6. 复现注意事项

- 测试脚本使用 `sys.executable`，确保与运行解释器一致
- PDF 测试需要 `pymupdf`；无 PDF 依赖时 mock 测试仍可全跑
- 测试会重建 `tests/mock_case/test_run/`；该目录是运行产物，提交前可删除
- 不要把 `test_run/` 或真实 PDF 放进提交包；平台只接受文本资源，且总量 ≤2MB
