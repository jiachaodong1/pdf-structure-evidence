# 受保护 token 与守恒规则（model-first）

“没改坏”的最小定义：原文中的**事实载体**在改文中保持同一值、同一指向、
同一强度。本文件列出 v4 识别的受保护类别、允许的格式变化与审计方式。

## 1. 类别与示例

| 类别 | 例子 | 允许的变化 | 禁止的变化 |
|---|---|---|---|
| number 数字与量值 | `23.5%`、`p = 0.03`、`n = 47`、`1.5-fold`、`3.2 ± 0.4`、`1,886` | 数字与运算符之间补空格（`p=0.03` → `p = 0.03`） | 改数值、改精度、改区间端点、把 `%` 展开成 percent |
| unit 单位 | `3.5 days`、`20 mg/kg`、`5 μM`、`3.5天` | 数字与单位间的排版空格（按目标期刊，需记录） | 换算单位、增删单位、改大小写导致含义变化（mM vs mm） |
| citation 引用 | `[12]`、`[3-5]`、`[2,7]`、`(Smith et al., 2020)`、`(Wang and Li, 2021)` | 引用前后的空格/标点规范 | 增删引用、改年份/作者/编号 |
| fig_ref 图表/公式 | `Fig. 2`、`Figure 2B`、`Table 1`、`Eq. (3)`、`图3`、`表2`、`公式(1)`、`\ref{fig:1}` | `Fig.2` → `Fig. 2`；`Table.1` → `Table 1`；`图 3` → `图3` | 改编号、改子图字母、把图指向改成表指向 |
| formula 公式/行内数学 | `$K$`、`$p < 0.05$`、`\(x_i\)`、`\[ ... \]` | — | 改公式内容、删变量、改上下标、把行内公式改成文字 |
| hedge 限定/模糊 | `may`、`suggest`、`approximately`、`to some extent`、`可能`、`约` | 同层词形变化（suggest→suggests） | 跨层升降级、删限定词 |
| causal 因果/相关 | `because`、`due to`、`associated with`、`leads to`、`因此`、`导致` | 同义因果词替换（`due to the fact that` → `because`，需记录） | 相关→因果、因果→相关、增删因果连接 |
| negation 否定 | `not`、`no`、`never`、`without`、`failed to`、`不`、`未`、`无` | 缩写展开（`don't` → `do not`）、语法修正 | 否定范围改变、双重否定变肯定、删否定 |
| conditional 条件 | `if`、`unless`、`when`、`provided that`、`若`、`如果` | 语法/标点修正 | 删条件、改条件从属关系、把条件句改成事实句 |
| quantifier 量词/范围 | `all`、`most`、`some`、`few`、`several`、`所有`、`大多数`、`部分` | 同义量词在**同范围**内替换（需记录） | `some`→`all`、`most`→`every`、`few`→`none` |

## 2. 格式变化 vs 内容变化

允许的格式变化必须满足：**归一化后 token 相同**。

- `Fig.2` 与 `Fig. 2`：归一化去掉句点/空格后都是 `fig2` → 允许。
- `Table.1` 与 `Table 1`：同上 → 允许。
- `Fig. 2` 与 `Figure 2`：**不允许**——词形改变会被 fig_ref 审计判为指向
  变化；润色保留原文的 `Fig.`/`Figure`/`Table`/`Eq.` 写法。
- `p=0.03` 与 `p = 0.03`：数字 token `0.03` 相同 → 允许（运算符空格是排版）。
- `23.5%` 与 `25.3%`：token 不同 → 禁止。
- `Fig. 2` 与 `Fig. 3`：token 不同 → 禁止。
- `three methods` 与 `3 methods`：文字数字↔阿拉伯数字会新增/删除数字 token
  → 默认不改；保留原文写法。
- `45%` 与 `45 %`：数字 token 相同，但单位空格是否允许取决于目标期刊；
  默认不改，避免与“单位守恒”冲突。

## 3. 单位识别的边界

`unit` 只在数字后提取（`(?<=\d)[\s\-]*单位`），避免把普通英文单词
（`m`、`s`、`h`、`g`）当成单位。支持的写法包括：

- 英文：`hours/days/weeks/months/years/minutes/seconds`、`ms/min/hr/h`、
  `mg/kg/μg/ng/pg`、`mL/μL/nL`、`mM/μM/nM`、`cm/mm/μm/nm/km/m`、
  `bp/kb/Mb/GB/MB/Hz/kHz/MHz/rpm/fold/times`；
- 中文：`天/小时/分钟/秒/毫秒/毫克/克/千克/公斤/毫升/升/微米/纳米/毫米/
  厘米/米/倍`。

`%`/`‰` 已包含在 number token 中，不重复计入 unit。
`mg/kg` 这类复合单位目前只识别数字后第一个单位（`mg`）；复合单位内部
变化需人工复核。这是已知漏检边界，见 `limitations.md`。

## 4. 审计算法（preservation.py）

1. 用 `checks.PROTECTED_PATTERNS` 从原文与改文抽取 token，按归一化 key
   计数；
2. 逐 token 比较 `original_count` 与 `revised_count`；
3. 计数相同 → `preserved`；
4. 计数不同但被某条 changes 的 `original/revised` 覆盖：
   - number/unit/citation/fig_ref → `changed_prohibited`（有记录也不接受，
     审计 fail）；
   - 其他类别 → `changed_recorded`（仍需人工判断是否合理）；
5. 计数不同且无记录 → `changed_unrecorded`（视为改坏）；
6. 三层强度单独计数；任何跨层变化 → `status=violation`。

## 5. 重要边界

- 审计是 **token 级确定性核对**，不证明语义等价。
- 会漏检：化学式、上标/下标、补充材料编号、复合单位内部、某些希腊字母
  变量、图片内文字。
- 会把某些词形变化视为 token 变化，再由 `_morph` / changes 覆盖；覆盖
  不等于语义正确，仍需人工看 changes 的 reason。
- 原文与改文都出现同一 token 但位置/指向不同，token 计数可能仍为
  `preserved`；这类“指向漂移”需人工复核。
