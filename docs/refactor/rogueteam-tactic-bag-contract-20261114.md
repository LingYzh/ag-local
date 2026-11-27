# RogueTeam 局内战术 bag 合同

日期：2026-11-14。本合同把既有的纯 `activation_plan` 接到 RogueTeam 局内 bag 边界：检查存档状态、确认同一局内程序新取得、在首次达标时把一个真实 type=5 战术 item 放入局内 `other_items`，并返回候选状态、事实和协议帧。它不接入 RPC writer 或存档 writer。

## 规则来源

| 来源 | 固定事实 |
|---|---|
| 原生局内程序和战术目录 | `v5_server/business/h09_rogueteam_task_data.py`；105 个 type=4 程序、6 个 type=5 战术；`DATA_SHA256=c78ad99c8386202861f5a2bfa728758da3d65abed7c35316727da6916f0b1112` |
| 纯激活 plan | `v5_server/business/h09_rogueteam_tactics.py`；`RULES_SHA256=13af18d87cc623ce8333d6e5c7016f2d857167da1070f9b9f4f0c1e51212446f` |
| 冻结 APC | `qa/upstream-20261109/v5_server/rogueteam_tactics.py`；SHA-256 `37e7de2f779f1e357d1d96f971ad6beb8dd578f9f76fe8f40b9e9e720e0cd16e` |

本模块直接调用 `activation_plan(before_treasures, after_treasures, current_camp, current_energy)`。阵营统计只使用原生目录的 `camp` 列表；双阵营程序分别计入两个真实阵营；按 1 到 6 选择最小达标阵营。只有 after 中出现 before 没有的程序 ID 才会激活。稀有度提升、仅读取已达标的旧包、或只移除程序都不产生新激活。已有非零阵营在本局锁定。

## `validate_bag(state)`

输入是 RogueTeam active state 字典。函数验证 `other_items` 为唯一的整数 ID 列表，且每项都通过 core `_basic_relics_valid` 的已知 relic、mechanism 或六个原生 type=5 ID 白名单。它还验证 `tactic_camp` 是 exact int 0–6，`tactic_energy` 是 exact uint32，并要求：

- 阵营 0：`other_items` 没有 type=5 item，能量为 0。
- 阵营 1–6：`other_items` 恰有一个 type=5 item，且 ID 是该阵营唯一的原生战术（`1500101` 至 `1500601`）；能量可为任意 uint32。

因此未知 ID、bool、重复 bag ID、其它阵营战术、缺失战术和永久 relic 替代项都会拒绝。成功返回 `True`；无效输入抛出 `ValueError("rogue-tactic-bag-invalid")`。这只校验局内 bag，不代表永久图鉴或账户收集。

## `activate(before, after)`

两个输入必须是完整有效的 active state，模板为 100001，save ID 为规范 UUIDv4，run ID 为 exact 正 uint64，并各自通过 `_basic_state_valid` 和 `validate_bag`。`save_id`、`run_id` 和 `tactic_camp` 必须前后一致；已有阵营不允许在 action 内改写。`tactic_energy` 可以变化，但只验证 uint32，真实战报校验归外层负责。程序快照仍由 `activation_plan` 严格验证，因此未知程序、重复程序、bool、错误字段和非法 rare 会拒绝。

返回 `(candidate, facts, frames)`：

- `candidate` 是 detached 的 `after` 副本。首次激活时，它会追加对应原生 tactic ID 到 `other_items`，同步设置 `tactic_camp`，并将 `tactic_energy` 设为 0；无激活时保留 `after` 的状态，包括已锁阵营的战报能量更新。
- `facts` 在首次新激活时恰为 `[{'camp': camp, 'item_id': tactic_id}]`，其它所有情况均为 `[]`。它不包含旧阵营、永久 collection、任务进度或奖励事实。
- `frames` 在首次新激活时恰为三帧：`88021` 的 `opt=1` 局内 `other_list` 新增 tactic；`88205` 的 `operate=1` 更新行使用 APC 原值 `is_new=1, rare=1, source_rare=0, source_type=3, source_item_id=0`；`88211` 设置 `{id: camp, value: 0}`。其它情况均为 `[]`。

APC 的 `source_type=3` / `is_new=1` 是该局内 item 获取帧的原始 wire 取值，不会触发本模块中的永久物品图鉴、钱包、奖励、任务或数据库写入。原生持有 item 仅写入 detached run candidate 的 `other_items`；同一 action 同时取得多个程序时以完整 after 快照计算，双阵营程序按两个阵营参与计数。取得后即使程序被移除，已锁阵营和其 bag item 仍保留。

该 helper 不调用 RNG、clock、SQL、RPC writer 或奖励系统，不写输入快照；返回帧只描述由外层原子提交的候选效果。当前边界尚未由此模块接入 core action，type=5 的 effect sync 消费兼容性也不在此合同范围内。

## 验证

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_rogueteam_tactic_bag tests.network.test_h09_rogueteam_tactics tests.network.test_h09_rogueteam_task_data
```

新测试检查六个真实 type=5 ID、bag 与 camp 一致性、首次六程序阈值、同 action 多程序与双阵营统计、旧程序 rare 提升无激活、锁阵营、能量边界、save/run 绑定、输入隔离和真实帧形状。原 tactics 和 task-data 测试维持目录及阈值规则的独立证据。上述均为纯 helper/状态 fixture 测试，不是客户端或原生战斗验证。
