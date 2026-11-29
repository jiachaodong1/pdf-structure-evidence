# 测试材料说明（合成 fixture，不是平台案例）

本目录只放**合成测试文本**，用于验证 v3 的规则、分节识别与守恒审计。
它们不是平台正式案例，也不是预写答案；`tests/run_local_test.py` 只断言
“应触发/不应触发”的性质，不把 fixture 当成评测结果。

| 文件 | 用途 | 关注点 |
|------|------|--------|
| `section_hedging_en.md` | 六节结构（Abstract/Intro/Methods/Results/Discussion/Conclusion） | 分节识别、限定强度守恒、无数字“显著”提示、讨论绝对化提示 |
| `chinglish_en.md` | 直译腔与可数性 | `In the aspect of`、`more and more`、`amount of studies`、`This criteria`、缩写展开 |
| `terminology_drift_en.md` | 术语/写法漂移 | `tumour/tumor` 混用、缩写 `RMT` 全称定义晚于首次使用 |
| `zh_academic.md` | 中文学术摘要 | 口语化、冗余、`大约…左右`、术语与数字守恒 |

材料中的数字、引用、图表指向与限定词是**故意放置的受保护 token**：
任何测试改写如果动了它们，`checks.py` 应拦截。fixture 的文本可以自由替换，
只要保持同类结构即可复用。
