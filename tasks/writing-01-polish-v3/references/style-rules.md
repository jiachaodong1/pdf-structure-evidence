# 语义守恒细则（润色禁区）

本文件是 checks.py 守恒检查的人工对应规则。润色中以下 token 类别在原文与改文之间必须守恒；有意修改时必须有修改记录并写明依据。

> v3 说明：`baseline.py` 会自动应用“禁区”之外的确定性安全编辑；本文件的禁区
> token 在 baseline 中受 `_hard_tokens`（数字/引用/图表）与
> `_strength_signature` / `_logic_signature`（限定强度/因果/否定/条件）双重
> 守卫。规则命中但会改动这些 token 的候选一律丢弃。Agent 精修时仍适用本文件
> 全部规则；`preservation_audit` 与 `checks.py strength` 会在结果级再核对一次。

## 1. 数字、单位与显著性

- 数值精度原样保留：23.5%、p = 0.03、n = 47、1.5-fold、3.2 ± 0.4 的每一位数字都不动。
- 单位不换算、不增删：mg/kg 不写成 g/g；% 不写成 percent（如需展开须有记录）。
- 显著性符号：\*、\*\*、\*\*\*、p < 0.05 原样保留。
- 区间端点与量程：10–20 不写成 10~20（格式类修改除外，须记录）。

## 2. 引用与图表指向

- 数字引用 `[12]`、`[3-5]`、`[2,7]`；作者-年份 `(Smith et al., 2020)`、`(Wang and Li, 2021)` 原样保留。
- 图表指向 `Fig. 2`、`Figure 2B`、`Table 1`、`Eq. (3)`、`图3`、`表2`、`公式(1)` 原样保留，编号不动。
- 不得新增引用或删掉引用；"as shown in Fig. 2" 改成 "see Fig. 2" 属于可接受的表达修改，但编号必须不变。

## 3. 限定词强度（最容易出事故）

强度阶梯（由弱到强）示意，润色只能在同一级内换表达，不能跨级：

| 强度 | 英文 | 中文 |
|------|------|------|
| 弱（可能性） | may, might, could, possibly, potentially | 可能、或许、也许 |
| 中（倾向性） | suggest, indicate, appear, seem, tend, likely, probably | 提示、表明、暗示、似乎、倾向于 |
| 强（确定性） | show, demonstrate, confirm, prove, establish | 显示、证明、证实、确证 |

- 禁止把 suggest 改成 show、把"提示"改成"证明"；反向（证明→提示）同样是篡改作者主张。
- approximately/about/around/nearly 与精确表述之间不可互转。
- "Our results suggest that..." 不得变成 "Our results demonstrate that..."。

## 4. 因果与相关

- associated with / correlated with / linked to（相关）不得改成 caused by / leads to / results in（因果）。
- "与……相关"不得改成"导致"；"由于"保留在作者原意的位置。
- 机制性连接词（mediated by、driven by）不得无中生有。

## 5. 否定与条件

- 否定范围不动：not、no、cannot、without、unlikely；"不显著"不写成"无差异"（除非作者原意如此且有记录）。
- 条件句 if/unless/provided that/若/如果 及其从属关系保留。

## 6. 量词与范围

- all / most / some / few / several / none 之间不可互转。
- "所有/大多数/部分/少数" 与原文一致；"一定比例"不写成"大多数"。

## 7. 术语

- 以 case.json 的术语约束或术语表为准；无约束时以原文首次出现形式为准并全篇统一。
- 缩写首次出现：全称（缩写），之后只用缩写；不反向改写。
- **按文件**计算首次出现：同一内容的多格式材料（如 txt + docx）各自保留全称，
  不会因为前一份文件已出现而把后一份写成缩写。
- 同义混用（如 tumor/tumour、scRNA seq/scRNA-seq、T 细胞/T淋巴细胞）收敛到
  standard_form，每次收敛是一条 terminology 记录。
- 写法级一致：`scRNA-seq` 与 `scRNA seq` 视为不同写法，必须统一；checks.py
  的术语检查保留空格/连字符差异，不会被 `norm` 吞掉。

## 8. 分节语气

- 各节的功能与语气见 `references/section-style-rules.md`；
- 分节信息只用于检查与提示，不按章节自动重写；
- Results 不新增因果/解释，Discussion 不升级/降级限定词，Conclusion 不扩大范围；
- `section_map` 记录每节的限定词密度与强度是否保持，但不证明语义等价。

## 9. 审计字段

- `preservation_audit` 逐类列出受保护 token 的原文/改文计数与变化记录；
- `status=fail` 时 `validate` 报硬错误，结果降为 `partial`；
- 审计是 token 级，`changed_recorded` 不等于“改得对”，仍需人工判断。

## 10. 不新增、不删除

- 不新增材料外的事实、数据、引用、方法描述、结论。
- 不删除原文的结论、限定条件、反例说明。
- 表格、公式、参考文献块原样保留；需要改格式时逐条记录。
