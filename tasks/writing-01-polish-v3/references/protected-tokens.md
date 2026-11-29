# 受保护 token 与守恒规则（v3）

“没改坏”的最小定义：原文中的**事实载体**在改文中保持同一值、同一指向、
同一强度。本文件列出 v3 识别的受保护类别、允许的格式变化与审计方式。

## 1. 类别与示例

| 类别 | 例子 | 允许的变化 | 禁止的变化 |
|------|------|------------|------------|
| number 数字与量值 | `23.5%`、`p = 0.03`、`n = 47`、`1.5-fold`、`3.2 ± 0.4`、`1,886` | 数字与运算符之间补空格（`p=0.03` → `p = 0.03`） | 改数值、改精度、改区间端点、把 `%` 展开成 `percent` |
| citation 引用 | `[12]`、`[3-5]`、`[2,7]`、`(Smith et al., 2020)`、`(Wang and Li, 2021)` | 引用前后的空格/标点规范 | 增删引用、改年份/作者/编号 |
| fig_ref 图表/公式 | `Fig. 2`、`Figure 2B`、`Table 1`、`Eq. (3)`、`图3`、`表2`、`公式(1)` | `Fig.2` → `Fig. 2`；`Table.1` → `Table 1`；`图 3` → `图3` | 改编号、改子图字母、把图指向改成表指向 |
| unit 单位（随数字） | `mg/kg`、`°C`、`ms`、`min`、`mL`、`μM` | 数字与单位间空格按目标期刊统一（需记录） | 换算单位、增删单位、改大小写导致含义变化 |
| hedge 限定/模糊 | `may`、`suggest`、`approximately`、`to some extent` | 同层词形变化（suggest→suggests） | 跨层升降级、删限定词 |
| causal 因果/相关 | `because`、`due to`、`associated with`、`leads to`、`因此`、`导致` | 同义因果词替换（`due to the fact that` → `because`，需记录） | 相关→因果、因果→相关、增删因果连接 |
| negation 否定 | `not`、`no`、`never`、`without`、`failed to`、`不`、`未`、`无` | 缩写展开（`don't` → `do not`）、语法修正 | 否定范围改变、双重否定变肯定、删否定 |
| conditional 条件 | `if`、`unless`、`when`、`provided that`、`若`、`如果` | 语法/标点修正 | 删条件、改条件从属关系、把条件句改成事实句 |
| quantifier 量词/范围 | `all`、`most`、`some`、`few`、`several`、`所有`、`大多数`、`部分` | 同义量词在**同范围**内替换（需记录） | `some`→`all`、`most`→`every`、`few`→`none` |

## 2. 格式变化 vs 内容变化

允许的格式变化必须满足：**归一化后 token 相同**。

- `Fig.2` 与 `Fig. 2`：归一化去掉句点/空格后都是 `fig2` → 允许。
- `Table.1` 与 `Table 1`：同上 → 允许。
- `p=0.03` 与 `p = 0.03`：数字 token `0.03` 相同 → 允许（运算符空格是排版）。
- `23.5%` 与 `25.3%`：token 不同 → 禁止。
- `Fig. 2` 与 `Fig. 3`：token 不同 → 禁止。
- `45%` 与 `45 %`：数字 token 相同，但单位空格是否允许取决于目标期刊；
  v3 不改，避免与“单位守恒”冲突。

## 3. 审计算法（preservation.py）

1. 用 `checks.PROTECTED_PATTERNS` 从原文与改文抽取 token，按归一化 key 计数；
2. 逐 token 比较 `original_count` 与 `revised_count`；
3. 计数相同 → `preserved`；
4. 计数不同但被某条 changes 的 `original/revised` 覆盖：
   - number/citation/fig_ref → `changed_prohibited`（有记录也不接受，审计 fail）；
   - 其他类别 → `changed_recorded`（需人工判断）；
5. 计数不同且无记录 → `changed_unrecorded`（审计 fail）；
6. 限定词另按 weak/moderate/strong 三层计数，任何跨层变化 → `violation`；
7. 术语表核心形式单独核对（`terminology` 小节）。

审计字段写入 `result.json` 的 `preservation_audit`，结构见
`references/preservation-audit.md`。

## 4. 与 checks.py 的分工

| 入口 | 作用 | 失败后果 |
|------|------|----------|
| `baseline._hard_tokens` | 编辑前守卫：候选若改变数字/引用/图表 token → 丢弃 | 不产生该修改 |
| `checks.conservation_report` | 全文 token 级比对，允许有记录的改动 | `checks.py` 报错，`validate` 警告 |
| `preservation_audit` strict 类 | number/citation/fig_ref 有记录也判 fail | `validate` 硬错误，降级 partial |
| `checks.strength_report` | 三层强度计数 + 逐条记录跨层检查 | **硬错误**，降级 partial |
| `preservation.audit_report` | 复核 `preservation_audit` 与当前文本一致 | **硬错误**，降级 partial |

## 5. 已知漏检（必须如实说明）

- 化学式、基因名中的数字（如 `TP53`、`IL-6`）可能被误当普通词或漏检；
- 区间写法 `10–20`、`10 to 20`、`10~20` 的归一化不完整；
- 上标/下标（`10^6`、`CO_2`）在纯文本中可能丢失格式；
- 补充材料编号 `Table S1`、`Fig. S2` 的识别依赖正则，可能漏；
- 引用作者名的变体（`Smith et al.` vs `Smith et al`）依赖句点规则；
- 审计是 token 级，不证明语义等价；`changed_recorded` 仍需人工判断合理性。

高风险材料（化学、临床、法律）应人工抽查审计表，不把 `status=pass` 当作
“语义完全没变”。
