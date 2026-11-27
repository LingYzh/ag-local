# RogueTeam 战术激活 plan 合同

日期：2026-11-14。此模块只根据完整的前后程序快照规划 RogueTeam 首个战术指令。它尚未接入 core、统一 writer 或战斗流程；返回 plan 不代表存档或游戏状态已经生效。

## 冻结来源与规则指纹

| 来源 | 固定值 |
|---|---|
| 静态原生目录 | `v5_server/business/h09_rogueteam_task_data.py`，105 个普通程序、6 个战术指令 |
| 原生目录 `DATA_SHA256` | `c78ad99c8386202861f5a2bfa728758da3d65abed7c35316727da6916f0b1112` |
| 冻结 APC 源码 | `qa/upstream-20261109/v5_server/rogueteam_tactics.py` |
| APC 源码 SHA-256 | `37e7de2f779f1e357d1d96f971ad6beb8dd578f9f76fe8f40b9e9e720e0cd16e` |
| plan `RULES_SHA256` | `13af18d87cc623ce8333d6e5c7016f2d857167da1070f9b9f4f0c1e51212446f` |

`RULES_DOCUMENT` 将原生目录数据哈希、冻结 APC 源文件哈希、门槛及本地策略一起固定；`RULES_SHA256` 是该文档的规范 JSON SHA-256。普通程序阵营只从 `get_program(id)["camp"]` 读取，不通过 ID 前缀或名称推断。原生 15 个双阵营程序分别计入其 `camp` 列表中的两个阵营。六条战术指令逐条读取静态目录的真实 `type=5` item 行。

## API 与状态转移

```python
activation_plan(before_treasures, after_treasures, current_camp, current_energy)
```

两个快照都是完整列表，每一项必须恰好有 `id` 和 `rare`：`id` 是目录中的普通程序 exact `int`，`rare` 是 exact `int` 且处于 1–4；列表内程序 ID 必须唯一。未知字段、未知 ID、bool、重复 ID、错误稀有度或错误容器都会导致 `ValueError`，不会返回部分 plan。

`current_camp` 是 exact `int` 0–6，`current_energy` 是 exact uint32。阵营为 0 时能量必须为 0。返回字典包含：

| 字段 | 含义 |
|---|---|
| `camp` | 保持中的阵营或本次选中的阵营；未激活为 0 |
| `item` | 从目录新取的真实战术 item 行；未激活为 `None` |
| `item_id` | 真实战术 item ID；未激活为 0 |
| `energy` | 已有战术保留原能量；新激活从 0 开始 |
| `activated` | 仅本次首次选择阵营时为 `True` |

只有 `current_camp == 0` 且 `after_treasures` 中至少有一个程序 ID 不在 `before_treasures` 时才计算激活。升稀有度不改变 ID 集，因此不会触发；只读一个已有合格旧 bag 也不会补发。发生新程序获取时，使用 `after` 中每个唯一程序的真实原生阵营列表逐阵营计数，达到 6 个后按阵营 1 到 6 选择第一个合格阵营。已有非零阵营整局锁定，丢弃持有物、获取其它阵营程序或其它阵营后来达标都不会改选，并保留原能量。

该函数只生成 detached plan。它不修改输入快照或目录，不创建持有物，不写入阵营/图鉴/任务计数/奖励/战报，不运行能量公式，也不访问 SQL、clock 或 RNG。目录若缺少某阵营的原生战术 item，则抛出 `RuntimeError` 作为冻结目录不完整错误。

## 验证

纯单元测试使用固定 Python 环境运行：

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_rogueteam_tactics
```

测试覆盖原生程序 `1410401` 的 camp 4、双阵营计数、六个阵营各自的六程序可达集合、阵营升序选择和 run 锁定、旧 bag 读取/升 rare 不触发、新程序从旧 bag 触发、丢弃后不切换、能量保留、输入输出隔离、无 RNG，以及无效 ID、字段、标量、重复项和范围的拒绝。此验证只覆盖纯 helper，不代表已完成 core 接线、SQL 持久化或原生游戏流程验收。
