# 最小示例（示例，不是正式案例结果）

本目录演示 model-first v4 的完整流程。所有输出都是**示例**，不是平台正式
案例结果。

| 文件 | 说明 |
|---|---|
| `example-case.json` | 单材料示例的 case.json（output_contract 5 个字段） |
| `example-input.md` | 示例摘要：含主谓一致、冠词、单复数与 `Fig.2` 格式问题 |
| `example-model-answers.json` | 模拟模型答案（revised_text + 4 条 changes），标注“示例” |
| `example-output.json` | 经 apply 生成的结果节选，标注“示例” |

## 复现

```bash
SKILL_DIR="$(cd .. && pwd)"   # 本文件在 skill/examples/ 下
rm -rf /tmp/ex-in /tmp/ex-out /tmp/ex-work
mkdir -p /tmp/ex-in

# 1) 准备输入
cp example-case.json /tmp/ex-in/case.json
cp example-input.md /tmp/ex-in/example.md

# 2) 证据包 + 空语义模板（status=partial 是预期）
python3 "$SKILL_DIR/scripts/run_case.py" \
  --input /tmp/ex-in --output /tmp/ex-out --work /tmp/ex-work

# 3) 使用示例模型答案（真实任务中由模型撰写）
cp example-model-answers.json /tmp/ex-work/answers.json

# 4) 合并 + 现场重算审计
python3 "$SKILL_DIR/scripts/contract.py" apply \
  --result /tmp/ex-out/result.json \
  --patch /tmp/ex-work/answers.json \
  --case /tmp/ex-in/case.json --work /tmp/ex-work

# 5) 9 项检查 + 契约校验
python3 "$SKILL_DIR/scripts/checks.py" all \
  --work /tmp/ex-work --answers /tmp/ex-out/result.json

python3 "$SKILL_DIR/scripts/contract.py" validate \
  --result /tmp/ex-out/result.json \
  --case /tmp/ex-in/case.json --work /tmp/ex-work
```

预期：`apply` 输出 `status=success`、`audit_status=pass`；
`checks.py all` 9 项全过；`validate` 返回 `ok=true`。
`example-output.json` 是结果节选（为便于阅读省略了 tool_log 等字段）。

## 说明

- 示例只修改语法/格式，不改数字 `23.5%`、图表指向 `Fig. 2` 与限定词
  `may improve`。
- `Fig.2 → Fig. 2` 是允许的格式变化：归一化后编号相同。
- 真实案例中，`example-model-answers.json` 必须由执行模型根据材料撰写；
  示例不能冒充正式案例答案。
