# 测试材料说明（合成 fixture，不是平台案例）

本目录只放**合成测试文本**，用于验证 model-first v4 的摄取、分节识别、
受保护 token 入证据包与守恒检查。它们不是平台正式案例，也不是预写答案；
`tests/run_local_test.py` 只断言“应识别/应拦截”的性质，不把 fixture 当成
评测结果。

| 文件 | 用途 | 关注点 |
|------|------|--------|
| `section_hedging_en.md` | 六节结构（Abstract/Intro/Methods/Results/Discussion/Conclusion） | 分节识别、限定强度守恒、无数字“显著”提示、讨论绝对化提示 |
| `chinglish_en.md` | 直译腔与可数性 | `In the aspect of`、`more and more`、`amount of studies`、`This criteria`、缩写展开 |
| `terminology_drift_en.md` | 术语/写法漂移 | `tumour/tumor` 混用、缩写 `RMT` 全称定义晚于首次使用 |
| `zh_academic.md` | 中文学术摘要 | 口语化、冗余、`大约…左右`、术语与数字守恒 |

材料中的数字、引用、图表指向与限定词是**故意放置的受保护 token**：
任何模型改写如果动了它们，`checks.py` / `preservation_audit` 应拦截。
fixture 的文本可以自由替换，只要保持同类结构即可复用。

> v4 测试只在本目录上验证“run_case 能识别六节并把受保护 token 放入证据包”，
> 不要求在这四份 fixture 上生成完整模型答案；完整 apply/checks/validate
> 全绿路径在 `tests/mock_case/input/` 上验证。
