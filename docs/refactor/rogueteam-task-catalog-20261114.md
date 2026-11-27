# RogueTeam 任务与目录数据合同

日期：2026-11-14。此目录只冻结 RogueTeam 的原生配置数据，供后续设计评估和接线使用；它不注册 handler，不读取账号/存档，不计算进度，也不领奖或发奖。

## 冻结范围

| 类别 | 数量 | 纳入规则与字段 |
|---|---:|---|
| 任务 | 77 | 当前 `AssignmentCfg` 中 `type` 为 1006/1007 且 `additional_parameter[0] == 100001` 的行。完整保留每条原生 row，包括 `source: {}` 的空表形状。 |
| 成就 | 23 | 当前 native `AchievementCfg` 中确实存在的 63001–63004、63006–63024。保留原生 `id/condition/need/parameter/reward/desc`；与本地 `h08_achievement_rules` 对应行核对。63005 不存在，不生成。 |
| 普通程序 | 105 | 与现有 `h09_rogueteam_outside.COLLECTION_IDS[1]` 完全相同的 ID 集。只保留原生 `id/camp/type/sub_type`，`camp` 数组原样记录。 |
| 战术指令 | 6 | 1500101、1500201、1500301、1500401、1500501、1500601。只保留原生 `id/type/item_temp/camp/effect_id_list`。当前 native 类型为 5；六行与冻结 `rogueteam_tactics_contract.json["tactics"]` 的 id/type/template/camps 逐项核对。 |

目录将 57 条永久收集类任务按原生 `activity_id` 分布冻结为：1104 有 10 条，1105 有 13 条，1107–1112 各 5 条，1113 有 4 条；1102 有 20 条阶段任务。`AssignmentCfg` 没有开放时间、截止时间或刷新周期字段，目录不据此断言活动当前开放状态。

显式描述 RogueTeam、但不符合模板任务筛选的四个外部活动行被排除：150294、150295、30604004、40412003。它们不在任务查找目录中，单测确认查询会拒绝这些 ID。

## 原生阵营值

普通程序均是原生 `type=4`，数量按 `sub_type` 分别为 1:72、2:18、3:15。全部 `camp` 字段保持配置中的整数列表；没有用 ID 前缀或中文名称推断阵营。尤其 15 条 `sub_type=3` 双阵营程序完整保留如下映射：

| 原生 ID | 原生 `camp` |
|---:|---|
| 1431201 | `[1, 2]` |
| 1431301 | `[1, 3]` |
| 1431401 | `[1, 4]` |
| 1431501 | `[1, 5]` |
| 1431601 | `[1, 6]` |
| 1432301 | `[2, 3]` |
| 1432401 | `[2, 4]` |
| 1432501 | `[2, 5]` |
| 1432601 | `[2, 6]` |
| 1433401 | `[3, 4]` |
| 1433501 | `[3, 5]` |
| 1433601 | `[3, 6]` |
| 1434501 | `[4, 5]` |
| 1434601 | `[4, 6]` |
| 1435601 | `[5, 6]` |

普通程序样例 1410401 的原生 `camp` 是 `[4]`。战术行的 native `effect_id_list` 分别是 `[15001011]`、`[15002011]`、`[15003011]`、`[15004011]`、`[15005011]`、`[15006011]`；APC tactics contract 不含 effects 字段，因此这些值只由原生 RogueTeamItemCfg 提供。

## 来源与哈希

- RogueTeam 客户端 bundle SHA-256：`d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。
- 证据 JSON 内的 43 个 `source_hashes` 已逐项读取文件并核对；`SOURCE_SHA256` 还固定证据 `.json/.md/.py` 和 RogueTeamItemCfg 的原始 bytes、trace、manifest，共 49 个文件 pin。模块和单测均可见完整 path → SHA-256 映射。
- AssignmentCfg 来自 `qa/h07/rogue-rewards-config-20261114/AssignmentCfg.lua.bytes`，由受限 `current_config_tables.read_constant_return/plain` 解析；77 个入选原生行逐字段值与证据 JSON 比较。AchievementCfg 同样由当前 native literal parser 读取，并与证据行及本地规则核对。未执行 Lua。
- 普通程序与战术指令来自 `qa/h07/rogue-config-sweep-20261113/RogueTeamItemCfg.lua.bytes`；manifest 和 trace 哈希也核验。105 个普通程序 ID 由现有 `COLLECTION_IDS[1]` 精确筛选；六个战术 ID 与冻结 APC tactics contract 对照。
- 证据 markdown 的旧正文称 JSON 固定了 36 个来源哈希；JSON 实际含 43 个，43 项全部有效。本合同按 JSON 记录的 43 项核验。
- 完整数据 `DATA_SHA256`：`c78ad99c8386202861f5a2bfa728758da3d65abed7c35316727da6916f0b1112`。此哈希覆盖任务、成就、普通程序、战术行及四个排除 ID 的规范 JSON 数据；`SOURCE_SHA256` 单独覆盖来源文件。模块导入时校验数据 hash 和摘要数量，所有公开 lookup 都返回 `deepcopy`。

## 边界与验证

该合同只冻结静态目录。它不包含任务或成就进度、累计规则、激活逻辑、奖励资格、领取历史或账号状态；有奖励字段也不代表执行发奖。condition 300009、300011 等值只是原生成就字段，本数据包不从数值推导实际消费者，也不据此实现进度规则。目录不表示任何账号已完成任务或领取奖励，也未接入 RogueTeam 业务和系统层。

运行来源校验并生成模块：

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 'qa\resume-20261113\generate-rogue-task-catalog.py'
```

指定数据测试命令：

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_rogueteam_task_data
```

测试覆盖目录数量和 ID 集、49 个来源哈希、空表形状、双阵营原生值、代表程序 camp `[4]`、六条 native type=5 战术行、deepcopy、严格 exact-int lookup 和被排除 ID。生成器还对原生 AssignmentCfg/AchievementCfg/RogueTeamItemCfg 进行逐行或字段核对。
