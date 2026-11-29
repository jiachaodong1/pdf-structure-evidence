# 限定强度守恒规则（v3 核心）

润色最容易“改坏”的地方不是拼写，而是**悄悄改变作者主张的强度**：
`may` 改成 `show`、`suggest` 改成 `demonstrate`、`associated with` 改成
`caused by`。这类改动即使语法更漂亮，也属于内容编辑，不是语言润色。

## 1. 三层强度

| 层级 | 英文 | 中文 | 语义 |
|------|------|------|------|
| weak | may, might, could, possibly, perhaps, potentially | 可能、或许、也许、大概 | 可能性，证据不足 |
| moderate | suggest(s/ed/ing), indicate(s/d/ing), appear(s/ed), seem(s/ed), imply/implies/implied, likely, probably, tend(s/ed) | 提示、表明、暗示、似乎、倾向于、很可能 | 倾向性/解释性 |
| strong | show(s/ed/n), demonstrate(s/ed/ing), prove(s/d/en/ing), establish(es/ed), confirm(s/ed) | 证明、证实、确证、显示 | 确定性/已证实 |

说明：

- `show` 在部分学科被当作中性“报告”，但在本规则中仍算 strong；是否可接受
  取决于原文，**润色不主动换层**。
- `significant` 不属于限定词层级；它可能是统计显著，也可能是“重要”。不要
  在无数字/检验上下文时把 `significant` 改成 `substantial` 或反之。
- `approximately/about/around/nearly` 与精确数值之间不可互转。

## 2. 禁止的变换（双向）

| 原文 | 禁止改成 | 为什么 |
|------|----------|--------|
| may/might/could | show/demonstrate/prove | 升级主张 |
| suggest/indicate | demonstrate/prove/establish | 升级主张 |
| show/demonstrate/prove | suggest/may | 降级主张（同样是篡改） |
| associated with / correlated with | caused by / leads to / results in | 相关→因果 |
| can | will / does | 能力→事实 |
| should | will / must | 建议→承诺/强制 |
| often/frequently | always | 频率升级 |
| some/many/most | all | 范围升级 |
| no evidence of | evidence of absence | 否定范围改变 |

反向的“降级”也禁止：作者写了 `demonstrate`，润色不能因为“更谨慎”改成
`suggest`。如果确实需要改变主张，应作为**内容修改**交作者确认，而不是润色。

## 3. 允许的变换

- **同层词形变化**：`suggest` → `suggests/suggested`（主谓一致/时态），
  `show` → `shows/showed/shown`，`indicate` → `indicates/indicated`。
- **同层同义表达**：`may` → `might`（语气略有差异，v3 默认不做）；
  `suggest` → `indicate`（细微差异，v3 默认不做，除非作者/术语表要求）。
- **语法修正**：`could provides` → `could provide`；`have indicates` →
  `have indicated`；`results shows` → `results show`。
- **冗余清理但不改层**：`may possibly` → `may` 看似同层，但删除了一个弱标记，
  v3 不自动做，列入 `confirm_items` 的 `double_hedge`。
- **缩写展开/术语统一**：`scRNA seq` → `scRNA-seq`，不影响强度。

## 4. v3 的三道防线

1. **编辑前守卫**（`baseline.py`）：
   - 每条候选编辑比较 `original` 与 `revised` 的 weak/moderate/strong 计数；
   - 任一层的计数变化 → 丢弃该候选（不写入 changes，也不写入改文）；
   - 因果/否定/条件标记的类别计数变化 → 丢弃（中文片段除外，见代码注释）。
2. **结果级检查**（`checks.py strength_report`）：
   - 全文三层计数必须与原文一致；
   - 逐条检查 changes：某条记录自身跨层（如 `may improve → proves`）→ 报错，
     **即使该记录写了理由**；
   - 这是硬错误，`validate` 会把 `status=success` 降为 `partial`。
3. **交付级审计**（`preservation_audit.strength`）：
   - 记录原文/改文的三层计数与 `status`；
   - `status=violation` → `preservation_audit.status=fail`；
   - 第三方可直接看到“哪个层级从几次变成几次”。

## 5. 判定流程（Agent 精修时）

对每一处拟改写：

1. 标出原文的限定词/因果/否定/条件/量词；
2. 写出改文后，再标一次；
3. 比较：
   - 层级计数变了 → 放弃，或把改写降为“同层改写”；
   - 相关词变成因果词 → 放弃；
   - 否定范围/条件从属关系变了 → 放弃；
4. 如果确实认为作者原意需要更强/更弱，写入 `confirm_items`，说明依据，
   不直接改 `revised_text`。

## 6. 示例（合成，不是论文原句）

| 原文 | 改文 | 判定 |
|------|------|------|
| `The results may improve outcomes.` | `The results show improved outcomes.` | 禁止：weak→strong |
| `These data suggest an association.` | `These data demonstrate an association.` | 禁止：moderate→strong |
| `X was associated with Y.` | `X caused Y.` | 禁止：相关→因果 |
| `The results suggests ...` | `The results suggest ...` | 允许：同层 + 主谓一致 |
| `We have indicates ...` | `We have indicated ...` | 允许：同层 + 完成时 |
| `The method may possibly work.` | `The method may work.` | 不自动：列入 double_hedge |
| `The method proves X.` | `The method suggests X.` | 禁止：降级 |

## 7. 边界

- 规则基于词表与计数，不判断“这个词在学科里算不算强”。例如理论论文的
  `prove` 是数学证明，不是过度主张；v3 不因为 `prove` 出现就报错，只禁止
  **润色改写造成的层级变化**。
- 同层不同词的语用差异（may vs might；suggest vs indicate）不在自动判定范围。
- 中文的“证明/表明/提示”按同一三层处理；中文片段不参与因果类别守卫，
  由 `checks.py conservation` 逐条核对。
