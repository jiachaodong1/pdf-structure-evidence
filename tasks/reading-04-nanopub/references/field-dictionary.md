# 字段字典（Nanopublication 结果结构）

本文件定义 `result.json` 中 nanopublication 相关字段的语义、类型与约束，
供 Agent 填写与下游程序解析时对照。示例一律标注为示例。

## 结果顶层字段

| 字段 | 类型 | 语义 | 填写方式 |
|------|------|------|----------|
| `case_id` | string | 案例标识，与 `/input/case.json` 一致 | 脚本自动 |
| `nanopublications` | array | 按 nanopublication 结构组织的断言列表（核心交付） | Agent 逐条填写 |
| `assertions` | array | 与 `nanopublications` 一一对应的断言摘要（np_id + text + triple + scope + modality） | `finalize` 自动聚合 |
| `evidence` | array | 全部断言的证据汇总（含 np_id 归属） | `finalize` 自动聚合 |
| `provenance` | array | 整份结果的来源元数据（文献、源文件 SHA-256、方法） | 脚本自动 |
| `pubinfo` | object | 生成者、生成时间、许可 | 脚本自动 |
| `publication` | object | 来源文献元数据（标题/作者/年份/arXiv/DOI/版本） | 脚本自动（可复核） |
| `status` | string | `success` / `partial` / `undetermined` / `refused` / `failed` | 脚本 + Agent |
| `pending_fields` | array | 尚未补答的契约字段 | 脚本自动 |
| `uncertainty` | array | 未报告、无法判断、材料冲突、启发式字段的说明 | 脚本 + Agent |
| `sources` | array | 输入文件路径、SHA-256、页数 | 脚本自动 |
| `change_log` | array | 解析/补丁/后处理的变更记录 | 脚本自动 |

## 单条 nanopublication 结构

```
{
  "id": "np-1",                    # 唯一编号（finalize 自动分配，格式 np-<n>）
  "assertion": {                   # 主张（拆得细的最小单元）
    "text": "...",                 # 一条可独立判断真假的断言文本（必填）
    "triple": {                    # 主体-谓词-对象三元组（推荐，增强下游检索）
      "subject": "...",            # 主体：主张的对象（实体/方法/模型）
      "predicate": "...",          # 谓词：受控词表优先（见 relation-vocabulary.md）
      "object": "..."              # 对象：主张的内容（数值/性质/关系）
    },
    "scope": "...",                # 条件与限定范围（如 "as released in arXiv v1"；无则 null）
    "modality": "reported"         # 认识情态：reported / claimed / hypothesized / observed
  },
  "provenance": {                  # 追得回的链路
    "publication": {...},          # 来源文献元数据（同顶层 publication）
    "location": {                  # 原文位置（必填 page + block_id 或 artifact_id）
      "page": 2,
      "block_id": "p2-b3"          # 或 "artifact_id": "p3-t1"（表格/图）
    },
    "method": "..."                # 抽取方法说明
  },
  "pubinfo": {                     # 生成者信息
    "creator": "...",
    "created": "ISO8601 时间"
  },
  "evidence": [                    # 对得上的证据（至少 1 条）
    {
      "type": "direct_quote",      # 受控词表：direct_quote / table_data /
                                   # figure_caption / formula_text / inferred_from /
                                   # multiple_sources
      "page": 2,
      "block_id": "p2-b3",         # 或 artifact_id（表格/图/公式）
      "quote": "原文逐字片段",      # 必须能在对应 block/artifact 原文中找到
      "cell": "..."                # 可选：表格单元格定位（table_data）
    }
  ],
  "checks": [...],                 # finalize 写入的质量检查结果（见 assertion-rules.md）
  "confidence": {                  # 置信度（由 checks 计算）
    "level": "high|medium|low",
    "basis": "..."
  }
}
```

## 证据类型受控词表

| type | 含义 |
|------|------|
| `direct_quote` | 正文原句引用（默认形态） |
| `table_data` | 表格数据（artifact_id + 可选 cell 定位） |
| `figure_caption` | 图或题注（artifact_id） |
| `formula_text` | 公式文本（artifact_id 或 block_id） |
| `inferred_from` | 非直接引用的推论（必须写明推断依据与原文位置） |
| `multiple_sources` | 多个位置共同支撑（各条 evidence 分别列出） |

## 置信度判定

- `high`：质量检查 0 失败且警告 ≤ 1
- `medium`：0 失败但有 ≥ 2 警告
- `low`：存在失败的检查项

判定依据可复现：见 `assertion-rules.md` 的 C1–C11 检查项。
