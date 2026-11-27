# Checkpoint schema v3: RogueTeam 兼容性

日期：2026-11-14

## 版本边界

Checkpoint writer 升到 schema 3。Schema 2 的闭合契约先通过 `deepcopy` 冻结为 `CONTRACTS_V2`，包含 Pinball 且不含 RogueTeam；其固定摘要在模块导入时重算并核对。Schema 3 只新增 `h09_rogueteam_projector.Projector` 的外层 DTO 契约，精确包含并要求以下七个字段：

| 字段 | 精确类型 |
| --- | --- |
| `_provider` | `NoneType` 或 `dict` |
| `_points_provider` | `NoneType` 或 `dict` |
| `_fresh` | `bool` |
| `_state` | `NoneType` 或 `dict` |
| `_provider_updates` | `dict` |
| `_effects` | `dict` |
| `_changed` | `bool` |

每个字段都必填。类型比较使用精确 Python 类型，因此整数 `0/1` 不会替代布尔值。

现有 schema 1 契约构造及摘要保持原样。各代摘要按 `[version, contracts]` 的紧凑、排序 JSON 计算：

| 版本 | 读取契约 | SHA-256 |
| --- | --- | --- |
| 3 | 当前契约，含 RogueTeam | `312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1` |
| 2 | 冻结契约，含 Pinball、不含 RogueTeam | `f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf` |
| 1 | 既有历史契约 | `58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a` |

## Reader 行为

`decode_state` 只接受精确的版本与摘要配对：当前 schema 3、冻结的 schema 2 或既有 schema 1。每个版本都用自己的闭合契约检查 object class、必需字段、允许字段及字段类型。旧 header 不会开放 RogueTeam 新 class 或新字段；未知版本、摘要不匹配和布尔版本号均拒绝。

`compatible_schema_context` 同样只认可上表三个摘要。类导入仍由仓库中的 `CONTRACTS` 符号表驱动，输入内容不能选择模块或类；序列化继续使用显式 JSON graph，不使用 pickle。

## 验证

新增 checkpoint 测试手写 schema 2 Pinball graph，验证旧 header 下有效 graph 仍恢复相同值；测试 RogueTeam 七字段 roundtrip，以及 schema 1/2 header 对 RogueTeam class、新字段、坏摘要、错误类型和未知版本的拒绝。手写 schema 2 fixture 不由 schema 3 writer 编码后改写 header 得到。

使用指定解释器运行：

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_rogueteam_checkpoint -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_state_codec tests.network.test_h09_state_parts -v
```

结果：新增测试 5 项通过；既有 codec 与 StateParts 测试 19 项通过。StateParts 没有自己的 checkpoint schema header gate，沿用 `StateCodec.decode` 的版本闭合校验，因此本次未改 `h09_state_parts.py`。
