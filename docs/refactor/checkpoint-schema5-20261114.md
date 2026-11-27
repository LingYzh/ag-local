# Checkpoint DTO Schema 5

日期：2026-11-14

## 变更范围

Checkpoint writer 升到 schema 5。此版本在不改动 schema 1–4 读契约的前提下，为 `v5_server.business.h09_ash_projector.Projector` 增加闭合 DTO。Schema 4 的契约在加入 Ash 前冻结；它仍只比 schema 3 多出 `WeeklyMode Projector._dream_normal_state`，不包含 Ash Projector 类或字段。

Schema 5 的 Ash DTO 有且仅有以下七个持久字段，七项均为必需字段；`_provider`、`_notices_provider` 和 `_state` 接受精确的 `dict` 或 `NoneType`，其余字段类型固定：

| 字段 | 精确类型 |
| --- | --- |
| `_provider` | `dict` 或 `NoneType` |
| `_notices_provider` | `dict` 或 `NoneType` |
| `_fresh` | `bool` |
| `_state` | `dict` 或 `NoneType` |
| `_provider_updates` | `dict` |
| `_effects` | `dict` |
| `_changed` | `bool` |

版本摘要按 `[version, contracts]` 的紧凑、排序 JSON 计算。Schema 1–4 的固定摘要未改变：

| 版本 | 读契约摘要 |
| --- | --- |
| 5 | `e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c` |
| 4 | `be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d` |
| 3 | `312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1` |
| 2 | `f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf` |
| 1 | `58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a` |

## Reader 行为

Writer 只输出版本 5 和上述 schema 5 摘要。`decode_state` 只接受版本与摘要精确配对的 schema 1、2、3、4、5，并按对应的冻结契约检查所有对象字段和精确字段类型。`compatible_schema_context` 也只认可这五个摘要。

Schema 1–4 的 contracts 快照仍分别用于旧图解码。特别是，带正确 schema 4 header 的 Ash Projector 图仍会被拒绝，因为 schema 4 不认识该对象类；schema 3 仍拒绝 schema 4 才引入的 `_dream_normal_state`。错误摘要、版本与摘要不匹配、未知版本、额外字段、缺少必需字段和错误字段类型均被拒绝。

读取旧 Weekly Projector 时不会补齐缺失属性，也不执行数据迁移。当前 schema 5 可读写完整 Ash Projector，并保留 graph alias 与 nullable 字段。编码仍为闭合 JSON DTO，不使用 pickle、开放读取回退、输入驱动导入或 replay。

## 验证

测试覆盖 schema 1–4 的准确历史配对及回读、schema 5 Ash DTO 往返和 alias、schema 4 reader 对 Ash 的拒绝、schema 3 对 `_dream_normal_state` 的拒绝、错误版本/摘要配对，以及额外字段和字段类型错误。

使用指定解释器运行：

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_state_codec -q
```

本次运行结果：`Ran 18 tests ... OK`。这是 checkpoint codec 的定向单元验证，不代表 Ash Projector、业务运行时或正式存档迁移已经完成验收。
