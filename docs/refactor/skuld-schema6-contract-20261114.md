# Checkpoint DTO Schema 6

日期：2026-11-14

## 变更范围

Checkpoint writer 升到 schema 6。此版本在不改动 schema 1–5 读契约的前提下，为 `v5_server.business.h09_skuld_projector.Projector` 加入闭合 DTO。Schema 5 的 contracts 快照在加入 Skuld 前冻结；它包含 Ash Projector 和 WeeklyMode 的 `_dream_normal_state`，但不包含 Skuld Projector。

Schema 6 的 Skuld DTO 有且仅有以下七个必需字段；`_provider`、`_archives_provider` 和 `_state` 接受精确的 `dict` 或 `NoneType`，其余字段只接受精确类型：

| 字段 | 精确类型 |
| --- | --- |
| `_provider` | `dict` 或 `NoneType` |
| `_archives_provider` | `dict` 或 `NoneType` |
| `_fresh` | `bool` |
| `_state` | `dict` 或 `NoneType` |
| `_provider_updates` | `dict` |
| `_effects` | `dict` |
| `_changed` | `bool` |

Schema 6 的读契约摘要为 `7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5`。Schema 1–5 的摘要固定不变：

| 版本 | 读契约摘要 |
| --- | --- |
| 5 | `e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c` |
| 4 | `be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d` |
| 3 | `312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1` |
| 2 | `f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf` |
| 1 | `58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a` |

## Reader 行为

Writer 只输出版本 6 和 schema 6 摘要。`decode_state` 只接受版本与摘要精确配对的 schema 1–6，并使用对应的冻结契约检查对象字段和精确字段类型。`compatible_schema_context` 也只接受上述六个摘要。

Schema 1–5 的 contracts 快照继续用于旧图解码。有效 schema 5 header 下，Ash Projector 和带 `_dream_normal_state` 的 WeeklyMode Projector 仍可恢复；Skuld Projector 因 schema 5 契约不包含该对象类而被拒绝。版本与摘要不匹配、未知版本、错误摘要、额外字段、缺少必需字段和错误字段类型均被拒绝。

Schema 6 保留可空字段和 graph alias。缺少属性不作为可选字段处理，也不执行数据迁移。编码仍为闭合 JSON DTO，不使用 pickle、开放读取回退、输入驱动导入或 replay。

## 验证

定向测试覆盖 Skuld nullable DTO 与真实 mark intent 填充后的 roundtrip、共享对象 alias、七字段闭合性、读写两侧的额外/缺失/错误类型拒绝、Schema 5 对 Skuld 的拒绝和对 Ash/Weekly 的恢复，以及 schema 1–6 的精确 hash 配对与 context admission。

使用指定解释器运行：

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_skuld_state_codec tests.network.test_h09_state_codec tests.network.test_h09_rogueteam_checkpoint -q
```

本次运行结果：`Ran 27 tests in 2.701s ... OK`。这是 checkpoint codec/checkpoint 的定向单元验证，不代表 Skuld runtime、SQLite 持久化或服务集成已经完成验收。
