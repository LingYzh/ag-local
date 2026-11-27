# Dream 普通模式 Checkpoint DTO Schema 4

日期：2026-11-14

## 变更范围

Checkpoint writer 升到 schema 4。它只为 `v5_server.business.h08_weekly_mode_rules.Projector` 增加可选字段 `_dream_normal_state`，精确类型为 `dict` 或 `NoneType`。该字段不在 required 字段列表中，因此 schema 4 可编码和读取没有该属性的旧对象；schema 4 也接受显式的 `None`。

Schema 1、2、3 的契约均保持冻结。Schema 3 在扩展前完整复制为 `CONTRACTS_V3`，并在模块导入时校验固定摘要。旧契约不会接受 `_dream_normal_state`。各版本摘要按 `[version, contracts]` 的紧凑、排序 JSON 计算：

| 版本 | 读取契约 | SHA-256 |
| --- | --- | --- |
| 4 | 当前契约，Weekly Projector 增加可选 `_dream_normal_state` | `be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d` |
| 3 | 固定的历史完整契约 | `312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1` |
| 2 | 固定的历史契约 | `f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf` |
| 1 | 既有历史契约 | `58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a` |

## Reader 行为

`decode_state` 只接受精确的版本与摘要配对：schema 4 当前契约，以及冻结的 schema 3、2、1 契约。Schema 1、2、3 的 Weekly Projector 可按原字段恢复；旧对象缺少 `_dream_normal_state` 时，读取不会补字段或执行迁移。调用方可以使用 `getattr(projector, '_dream_normal_state', None)` 读取默认值，并在显式采用新状态时保留旧字段和 receipts。

schema 3 header 携带 `_dream_normal_state` 会因旧契约字段检查失败。错误摘要、版本与摘要不匹配、未知版本和错误字段类型均被拒绝。`compatible_schema_context` 仅认可上述四个准确摘要。Graph 编码继续使用闭合 JSON DTO，不使用 pickle、开放读取回退、输入驱动导入或 replay。

## 验证

测试覆盖 v1 无新字段 fixture、schema 2/3 无新字段 DTO 往返、新 schema 字段缺省/`None`/非空字典往返、schema 3 拒绝新字段、错误摘要/版本拒绝，以及 schema 4 字段错误类型拒绝。

使用指定解释器运行：

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_state_codec
```
