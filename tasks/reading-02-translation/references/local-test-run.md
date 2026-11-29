# 本地测试记录（2026-11-29）

环境：WSL2，Python 3.14.6（miniconda base），PyMuPDF 1.28.5，无 Tesseract。
Skill 目录：`tasks/reading-02-translation/skill`；测试目录：`tasks/reading-02-translation/test`
（测试目录不随 Skill 提交；mock 译文全部为本地测试数据，与平台正式案例无关）。

## 测试 1：英译中，契约齐全（公开 arXiv PDF，16 页双栏）

- 输入：`test/mock-input/`（case.json 含 output_contract：title/language_direction/
  translated_segments/glossary/verification；paper.pdf = arXiv:2608.17550；task.md）
- 命令：`run_case.py` → `segments.py merge` → `contract.py apply` → `verify.py check` → `contract.py validate`
- 结果：
  - 解析：16 页、5 表、7 图、23 参考文献；翻译单元 416 个，块覆盖 424/424，接续标记 18 处
  - 契约字段：title/language_direction 自动填充（en→zh）；translated_segments/glossary/verification 补齐后 pending 清空
  - 证据：425 条（416 段 + 9 术语），`validate` ok、quote 全部可回查
  - 核验：mock 只译 11 段（2.64% 覆盖）→ status=partial，符合预期；3→2 个候选问题均为真演示
    （块尾脚注标记 "1" 漏译；"Fig. 1"→「图 1」合法改写假阳性，notes 已说明）
  - 耗时：run_case 13.3s（解析+切分+术语抽取）
- 结论：主流程闭环，证据链完整。

## 测试 2：无契约回退

- 输入：`test/mock-nocontract/`（case.json 无 output_contract）
- 结果：默认字段 title/language_direction/translated_segments/glossary/verification 生成；
  language_direction 留 pending（case.json 无方向信息），模板 hints 正确。

## 测试 3：中译英（合成中文 PDF，5 段）

- 输入：`test/mock-zh/`（fitz 生成的单页中文 PDF + 中译英契约）
- 结果：zh 术语候选（11 条高频字串/引号术语）、全 5 段翻译后 coverage=1.0、
  problems=0、status=success、validate ok；术语检查发现复数形变（"graph neural
  networks" vs 锁定译名）并列入人工确认——正是"词形变化需人工核对"的设计行为。

## 测试 4：包格式预检

- `check_skill_package.py`：ok=true，17 个文件，203KB，无错误/警告。

## 已修复的问题（开发期回归记录）

1. glossary `_first_occurrence` 页码变量误用（int 当 dict）
2. 覆盖检查把表格/参考文献单元的多块归属误报为"重复"
3. 术语抽取：大小写变体合并、单首字母大写词的常见词过滤、arXiv 内 "Xiv" 误匹配（词边界）
4. 参考文献条目 block_id 归属偏移 → 按文本重定位到真实块；同块多条分别成段
5. validate 的 quote 校验扩展：block → artifact（表格/图/公式）→ 参考文献条目文本
6. verify 的否定/限定词表：目标语言侧用目标语言词表（中译英用英文词表），补「只能」等
7. 术语正则：含中文词用子串匹配，英文词用词边界 + 忽略大小写（修复 "Cell type annotation" 计数）
8. verify 回写 verification 字段后未重算 pending_fields

## 已知未解决（如实记录）

- 参考文献条目文本是解析器的重组文本（与块原文有行连接差异），quote 校验按条目文本兜底
- 术语候选仍含作者名（confidence=low，需 Agent 确认）
- 复数/词形变化会触发"使用不足"提醒（设计行为，人工确认）
