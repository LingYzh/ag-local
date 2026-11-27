# RogueTeam 任务与成就进度契约（2026-11-14）

规则模块：`v5_server/business/h09_rogueteam_task_rules.py`  
纯函数单测：`tests/network/test_h09_rogueteam_task_rules.py`  
输入目录：`h09_rogueteam_task_data.py` 的 `DATA_SHA256 = c78ad99c8386202861f5a2bfa728758da3d65abed7c35316727da6916f0b1112`（77 任务、23 成就、105 普通程序、6 战术）  
规则摘要：`RULES_SHA256 = 2e9697bf556837eb6ce66981e4a4c6e27511e1a891e527dbfca8382ef631b7ca`，由模块 `RULES_DOCUMENT` 按排序紧凑 JSON 的 SHA-256 计算。

## 边界

模块只提供 `fresh_stats`、`validate_stats`、`adopt_stats`、`reduce_facts`、`evaluate_tasks` 与 `evaluate_achievements`。它不连接存储、不注册 `TaskProjector`、不发奖，也不导入冻结上游。调用方需要保留任务列表中的其他任务行，并负责生成任务完成/领奖状态。

`reduce_facts` 的事实必须由未来统一 run reducer 在接受一局后生成。此函数仅校验精确字段与有界值，再做加法或最大值更新；它本身不是有类型来源证明、run 接受检查、重放去重或领奖授权。`gold_gain` 表示真实 run 获得事实；starting gold 是否纳入由 writer 决定，本模块不推断。

DTO 精确字段为 `version`、`gold_acquired`、`programs_acquired`、`camp_programs`、`tactics_acquired`、`tactics_total`、`single_cast_max`、`win_relic_max`、`win_program_max`。所有状态计数是精确 Python `int`，范围为 uint32；bool、缺字段、多字段、越界和加法溢出均拒绝。`validate_stats` 要求 version 为 1 且 `camp_programs`、`tactics_acquired` 均含字符串键 `"1"` 至 `"6"`。`tactics_total >= sum(tactics_acquired.values())`；每个 `camp_programs[camp] <= programs_acquired`；`win_relic_max <= 64`、`win_program_max <= 105`。输入不被修改，`reduce_facts` 返回独立深拷贝。

facts 必须恰好含 `gold_gain`、`program_ids`、`tactic_camps`、`single_cast_max`、`victory_held`：

- `program_ids` 是长度不大于 105 的 native 普通程序 ID 列表；允许重复，因为每次真实取得都计累计程序数。每个 ID 的 native `camp` 列表分别加一；双阵营程序在两个 camp 各加一，但总获取数只加一。
- `tactic_camps` 是长度不大于 6、无重复的整数阵营列表（1 至 6），表示每局首次真实激活；取得不要求获胜。
- `single_cast_max` 是 uint32 或 `None`，表示可证明的单次战术击杀纪录；跨局取最大值，不累加，也不要求获胜。
- `victory_held` 是 `None` 或精确的 `{"relics": uint32<=64, "programs": uint32<=105}`。仅其非空时更新胜利持有圣物/程序最大值。

`adopt_stats(outside, task_rows, achievement_rows)` 仅供未来 writer 首次写入 v1 外围 DTO 时采用一次有限快照下界。它严格校验 outside 和共享任务行；成就行要求 `id`、`progress`、`complete_flag`、`achieve_time` 四个 exact uint32 字段且 ID 为正，允许现有 h08 provider 的额外字段。重复任务/成就 ID、bool、非法行形状和越界值拒绝。

- `gold_acquired` 取五个阶段金币子任务 progress 最大值。
- `programs_acquired` 取两个累计任意程序任务、type-1 唯一图鉴数量、以及六个阵营下界最大值三者中的最大值。阵营计数先从真实唯一程序图鉴按 native camp 派生，双阵营各计一；camp 4 再取旧「刃影」任务 progress 最大值。旧 `programs // 2` 不用于补阵营。
- `tactics_acquired` 逐阵营采用对应 300009 成就 progress；`tactics_total` 取六阵营之和与两个通用战术任务 progress 最大值。通用旧总数保留为未归因总数，不分配给任一 camp；之后真实战术取得会同时增加 total 和具体 camp。
- `single_cast_max` 只在 63016 的 progress 达 native need 时采用 5；`win_relic_max` 只在 63009 progress 达 need 时采用 10；`win_program_max` 只在 63010 progress 达 need 时采用 20。
- 统计采用只看 progress，不从 complete flag、achieve time、领奖状态或灰色 unlock/view 推断其他事实；outside 本身已有的真实 collections/history 仍由任务和成就 evaluator 正常读取。

这些字段仅代表当前有限已发布快照能证明的下界。历史真实累计可能更高，但快照无法证明的部分不伪造；后续接受的真实 run 事实在采用值上继续递增。

## 任务映射

`evaluate_tasks(outside, stats, task_rows)` 先调用既有 `validate_outside`，再验证状态及标准共享 assignment 行。每行必须精确含 `id`、`progress`、`complete_flag`、`expired_timestamp`；四值均排除 bool，完成位仅为 0 或 1。只解析已知 77 个 RogueTeam ID；其重复行拒绝。其他标准任务行不进入结果，调用方应原样保留。`expired_timestamp` 只验证，不参与派生进度。

输出只含全部 77 个 native ID，值为 `min(native need, derived progress)`：

| native condition | 派生进度 |
| --- | --- |
| 300001 阶段元任务 | 五个固定阶段各有三个子任务。`max(derived, existing child progress)` 达子任务 need，或对应共享任务行 `complete_flag == 1`，就计一个完成子任务。未领取三项子任务也可达 3；不读取阶段自身 flag。 |
| 300002 | `stats.gold_acquired`。 |
| 300003 | `outside.collections["3"]` 的真实唯一圣物 ID 数量。 |
| 300004，type 1006 | 参数 0 用累计 `programs_acquired`，阵营 1 至 6 用累计 `camp_programs`。 |
| 300004，type 1007 | `outside.collections["1"]` 的唯一程序 ID 数量；阵营统计按 native camp 列表，双阵营各计一个。 |
| 300005 | 参数指定难度的 `outside.difficulty_clears` 实际通关次数。已解锁难度不算通关。 |
| 300006 | 参数指定结局的 `outside.ending_clears` 实际通关次数。 |
| 300008 | `outside.collections["2"]` 与 native 49 个 event group-1 图鉴根 ID 的交集数量；不把旧子分支 ID 算作目录根。 |
| 300009 | type 1006 参数 0 用 `tactics_total`，其他参数使用对应阵营次数。 |

局部修正：300003 使用圣物图鉴，不误用程序；300009 使用真实战术激活次数，不再以程序数除二；300005 检查实际通关记录，不把解锁作为通关；累计获取与永久唯一图鉴分别计数。

## 成就映射

`evaluate_achievements(outside, stats)` 输出 17 个有可信来源的真实成就 ID（进度为 0 也输出），每项按 native need 封顶。300005/300006 读取实际难度/结局通关记录；300009 按阵营读取累计战术激活；300012 在 `single_cast_max >= 5` 时完成；300013 在 `win_relic_max` 达配置门槛时完成；300014 在 `win_program_max` 达配置门槛时完成。

六个 300011 被动战术击杀成就不输出。当前受信事实没有按战术类型归属的被动击杀证据，因此不得使用总敌人死亡数或 record 88 代替。读取图鉴、灰色解锁、普通战斗、程序升阶均不会直接产生本模块事实。

## 验证

使用仓库指定解释器运行：

```powershell
& '.\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_rogueteam_task_rules
```

单测覆盖全量 77/17 映射、双阵营重复获取、累计与唯一收藏、旧子任务 progress 保持阶段完成、实际通关与解锁、无胜利战术取得、单次最大值、被动成就关闭、有限旧快照下界与后续 +1、未知阵营战术总数保留、claimed flag 不补统计、严格字段/类型/边界、溢出原子拒绝及无输入变更。模块尚未集成到统一 run writer。
