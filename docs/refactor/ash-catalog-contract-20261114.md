# Ash 列车大劫案静态目录合同（2026-11-14）

本轮只冻结数据，未实现 Ash RPC、领奖、任务进度或任何持久化状态。合同来源是冻结文件 [`ash_contract.json`](../../qa/upstream-20261109/v5_server/ash_contract.json)，SHA256 为 `c0b5f9f7fe0b53c4d43dcbc6b03e5c6be8e478c58821f21bca8619dd83a71ccc`。其中 13 个逻辑 stage 对应原生 battle dest `5280301`、`5280302`、`5280304`、`5280306`、`5280311`、`5280312`、`5280313`、`5280316`、`5280322`、`5280324`、`5280325`、`5280326`、`5280327`；12 个正片首通影片进程合计 100，另有 1 个不产出影片进程的花絮。合同也完整保留 2 个技能解锁、2 个 MomoTalk 通知、每击杀 100 分的私服本地计分规则和 24 个限时任务 ID。

`DATA_SHA256` 按 ASCII、键排序、紧凑分隔符的 canonical JSON，对 `CONTRACT`、`TASKS`、`TRIAL_DATA` 一起计算；`CONTRACT_SHA256`、`TASKS_SHA256`、`TRIAL_SHA256` 是相同 canonical 方法下的分项摘要。源文件 SHA 集合单独由 `SOURCE_PINS_SHA256` 绑定。导入模块时只会校验内存中的常量，不读取源文件。

## 当前固定 AssignmentCfg

任务目录来自资源 321 固定原生客户端字节 [`AssignmentCfg.lua.bytes`](../../qa/h07/rogue-rewards-config-20261114/AssignmentCfg.lua.bytes)，SHA256 为 `732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612`。`manifest.json` 将它绑定到固定客户端 bundle SHA `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`，并记录没有执行 Lua 或启动客户端。解析使用 `tools/research/current_config_tables.py` 的 `read_constant_return/plain` 静态路径，保留原始完整 row 字段和空 Lua table 的 `{}` 形状。

`TASKS` 共 28 行：`RESIDENT_TASK_IDS` 是 `60517–60520` 四条 `activity_id=0`、条件 300、参数 79 的原生常驻任务；`LIMITED_TASK_IDS` 是合同列出的 `40401001–40401024` 二十四条限时任务。当前 resource 321 中另有 8 条 `380001/380002` 任务，均属于上述 limited ID；其中 6 条是 380001 通关任务，2 条是 380002 花絮分数任务。六条条件 501 汇总任务 `40401019–40401024` 都以完整子任务 ID 列表为参数，且只包含 `40401001–40401018`。十条限时影片进程任务 `40401007–40401016` 保持各自的 `activity_id=3600403`。数据目录不包含 claimed、progress 或玩家身份字段。

`40412002` 虽然条件为 300、参数为 79，且 `source` 提及 Ash 父活动和 `3639701`，但它的 `activity_id=3600413`，不在合同所列常驻/限时家族里，因此没有混入本目录。条件相同本身不足以认定同属 Ash 家族。

冻结合同的历史来源仍记录 `v5_server/data/activity_content_cfg.json` SHA256 `2bc2b4e43e2f247912b4eaec092ceacd51097f975c0efc53ab2240d5c935a2cc`。检查时 `D:\Alpha-Persei-Cluster\v5_server\data\activity_content_cfg.json` 不存在；本工作区对应文件也不存在。当前可以确认合同的 24 个限时 ID 全部存在于固定原生 `AssignmentCfg`，但没有 APC 原始文件可做逐行对比，所以不声称两个 catalog 是同一快照，也不虚构字段差异。

## 固定试用角色 614201

`TRIAL_DATA` 按 [`h09_pinball_battle_rules.py`](../../v5_server/business/h09_pinball_battle_rules.py) 的数据形状提供给 `h08_chapter19_map.trial_hero(614201, TRIAL_DATA)`；模块导入时不会调用 builder。它只来自固定 bundle 的静态原始字节：`HeroStandardSystemCfg.lua.bytes` SHA256 `a8dcc460692082d98097416b69eec46e18b87146cf546edd1bae10292870bdc6`、`HeroCfg.lua.bytes` SHA256 `a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f`，以及 `GameLevelSetting.lua.bytes` SHA256 `abb05af2e7541892f47d399b9a0ea383a044c3adb2ad52c54399d639ced0a4b6`。对应 manifest 均绑定固定 bundle SHA `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。

原生标准 614201 指向 HeroCfg 6142，等级和武器等级均为 1，技能等级为 1，武器 key 为 0。`GameLevelSetting` 原生 row 1 的累计 `hero_lv_exp_sum=0`、`weapon_lv_exp_sum=0` 是 builder 需要的两个经验值；同一行 `hero_level_exp1=10` 是单级经验增量，不是累计经验值。HeroStandard 的 `equip_list` 与 `equip_pool_list` 是空 Lua table，静态解析后保留为 `{}`；因此试用卡没有 equipment 或 enchant 行，也不需要从账号补充角色/装备数据。

测试通过纯内存 builder 生成该卡，并使用固定 schema 的 `Codec` 编码 `p54_pb.sc_54003`。这是静态结构和编码检查，不是服务、客户端或实际游戏验证；没有访问账号、AccountDB 或永久角色资产。

## 模块接口与后续边界

[`h09_ash_data.py`](../../v5_server/business/h09_ash_data.py) 只包含冻结合同、完整原生任务行、stage 反向映射、614201 静态试用数据和来源哈希。`get_stage` 接受逻辑 stage ID；`get_stage_by_real_id` 接受实际 battle dest。任务与 stage getter 都要求严格 `int`（拒绝 `bool`），并对返回值做深拷贝。`get_contract`、`get_tasks`、任务列表和 `get_trial_data` 同样返回独立副本。

此模块不读取 QA/文件系统，不导入 APC 或 AccountDB，不使用时钟、RNG、SQLite，也不创建任务进度、领奖、identity 或 CP 状态。schema、projector、entry、report、receipt、task/progress/point mirror 与玩家整合留给 root 后续处理。

聚焦验证命令：

```powershell
& 'qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe' -B -X utf8 -m unittest tests.network.test_h09_ash_data
```
