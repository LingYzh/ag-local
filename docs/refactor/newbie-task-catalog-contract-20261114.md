# 新手任务静态目录与版本契约（2026-11-14）

## 范围

[h09_newbie_task_data.py](../../v5_server/business/h09_newbie_task_data.py) 是纯静态目录：包含 native `AssignmentCfg.lua` 的新手/每日任务完整行、`NoobVersionCfg` 的 3 个版本行、任务 type/phase/pre_id 索引、版本原始路由数组及来源 pins。`DATA_SHA256` 是目录整体 canonical JSON（UTF-8、`sort_keys=True`、紧凑分隔符、`ensure_ascii=False`、拒绝 NaN）的 SHA-256：

```text
cf08c468199674802c1b92aaad956d51ebf9166c2e07f961dbe8ffb91645056f
```

getter 只做严格类型检查和 `deepcopy`。目录不判定账号版本、任务完成、阶段解锁、领奖资格或奖励发放，也不读文件、时钟、随机源、SQL 或账号状态。`TASKS` 中每行保留 native 原始字段及值形状，包括 `source` 的空字符串/列表、`additional_parameter` 的空字典/列表/空字符串；没有用 APC 的缩略映射补字段。

## Native 任务行

两份固定 resource321 导出合计检查了所有有整数 `id` 的 Assignment 行：ID 无重复；目标 type 只在 `AssignmentCfg.lua` 出现，`AssignmentCfg2.lua` 中没有目标 type。目录共 759 行：type 4 有 91 行、601 有 133 行、602 有 205 行、603 有 91 行、604 有 67 行、605 有 76 行、606 有 81 行、每日委托 type 10 有 15 行。完整 ID 和行数据在模块 `TASKS` 中，原始行按 id 排序供确定性读取。

`TYPE_TASK_IDS`、`TYPE_PHASE_IDS` 与 `TASK_PRE_ID_BY_ID` 均从这些完整 native 行直接派生；当前 759 行的 `pre_id` 全为 0。`TYPE_PHASE_IDS` 是 Assignment 行实际 `phase` 值，不代表该 phase 已对某个账号开放。

| type | 行数 | native phase 行数 | distinct condition 数 | distinct `condition` ID | 奖励 ItemCfg type 出现次数 |
|---:|---:|---|---:|---|---|
| 4 | 91 | 1:11, 2:11, 3:9, 4:10, 5:8, 6:8, 7:8, 8:9, 9:8, 10:9 | 30 | 2, 102, 103, 106, 108, 109, 112, 200, 201, 203, 204, 205, 206, 207, 209, 300, 301, 350, 404, 405, 423, 424, 440, 450, 460, 462, 470, 471, 500, 600 | type 1:172, 3:10, 6:81, 13:1 |
| 10 | 15 | 1–15 各 1 行 | 6 | 201, 204, 301, 350, 405, 500 | type 1:7, 3:7, 8:1 |
| 601 | 133 | 1:15, 2:15, 3:15, 4:15, 5:14, 6:15, 7:14, 8:14, 9:16 | 41 | 2, 102, 103, 106, 109, 112, 114, 115, 116, 117, 118, 120, 200, 201, 203, 204, 205, 206, 207, 209, 213, 215, 216, 300, 350, 401, 404, 405, 406, 408, 423, 424, 440, 442, 454, 463, 472, 473, 481, 600, 903 | type 1:267, 4:19, 5:10, 6:103 |
| 602 | 205 | 1:25, 2:18, 3:6, 4:23, 5:12, 6:24, 7:5, 8:15, 9:15, 10:41, 11:12, 12:9 | 15 | 106, 200, 204, 206, 213, 215, 216, 424, 425, 442, 454, 463, 472, 491, 902 | type 1:481, 4:12, 6:122 |
| 603 | 91 | 1–7 各 13 行 | 33 | 2, 9, 102, 103, 106, 109, 112, 114, 115, 116, 118, 120, 200, 201, 204, 206, 207, 209, 217, 350, 401, 405, 406, 440, 442, 454, 463, 472, 473, 481, 600, 700, 903 | type 1:195, 4:12, 5:2, 6:64 |
| 604 | 67 | 1:4, 2:3, 4:6, 5:2, 6:12, 7:2, 8:4, 9:6, 10:14, 11:2, 13:4, 14:2, 15:6 | 19 | 102, 106, 200, 204, 205, 206, 209, 213, 216, 301, 401, 405, 424, 425, 442, 454, 463, 472, 902 | type 1:149, 4:2, 6:50 |
| 605 | 76 | 1:3, 2:2, 4:5, 5:8, 6:6, 7:3, 8:4, 9:5, 10:24, 11:4, 12:5, 13:3, 14:2, 16:2 | 20 | 102, 106, 200, 204, 205, 206, 209, 213, 215, 216, 301, 405, 424, 425, 442, 454, 463, 472, 495, 902 | type 1:165, 4:4, 6:59 |
| 606 | 81 | 1:16, 2:7, 4:6, 6:5, 8:7, 9:2, 10:26, 12:4, 14:2, 16:6 | 15 | 106, 200, 204, 205, 209, 213, 215, 301, 405, 424, 425, 442, 454, 472, 495 | type 1:191, 6:52 |

奖励 type 统计按每个 native `reward` 条目对应 `h08_item_grant_rules.ITEM_RULES[item_id].type` 计数，不按奖励数量计；本次这些奖励 ID 均能在该静态 ItemCfg 映射中找到。这只证明物品目录映射存在，不证明任务 condition 有 producer 或任务奖励已经可领取。

对照当前 `h07_task_rewards.TASK_RULES` 的精确 tuple `(type, need, reward, activity_id)`：type 4 有 81/91 行完全匹配，10 行缺席（40100、40111、40201、40210、40220、40307、40315、40402、40411、40419；都属于 condition 500），没有已列规则的字段不匹配。type 10/601/602/603/604/605/606 在该 whitelist 中分别是 0/15、0/133、0/205、0/91、0/67、0/76、0/81。此处是静态 whitelist 对照，不推断其他业务模块的支持情况，也未改 condition producer 或奖励业务。

## 版本行与路由

`NoobVersionCfg.lua` 的 `all=[1,2,3]` 与三个完整 row 原样放入 `NOOB_VERSION_ALL`、`NOOB_VERSIONS`：

| version | `noob_task_type` | sign row 数 | 累计奖励配置 | `noob_advance_task_type` / open level / configured phase |
|---:|---:|---:|---|---|
| 1 | 4 | 15（含 2014、2015） | 空字符串 | 602 / 60 / 1 |
| 2 | 601 | 14 | 15/30/45/60/75/90/105 | 602 / 60 / 1 |
| 3 | 603 | 14 | 10/20/30/45/60/75/90 | 604/605/606 / 41/60/80 / 2/3/4 |

`VERSION_TASK_TYPES` 只表示每个版本 row 配置的主任务 type 加 advanced task types。`VERSION_ADVANCE_ROUTES` 原样保留三个 advanced 数组按位置配对的 type、等级、`configured_phase`、title。它们不被强行转换成 Assignment 行 `phase` 条件：v3 的 configured phase 是 2/3/4，但 type 605、606（以及 type 604）没有 AssignmentCfg `phase=3` 行。这个静态目录保留两种字段各自的含义，后续任务路由不能据此做 phase 等值筛选。

v1 的目录事实是 type 4 共 91 行、phase 1–10；配置的 advanced type 602 有 205 行、native phase 1–12。v1 route 配置的 phase 1 有 25 个任务（161101–161113、161201–161212），25 行 `condition` 均为 454。type4 的 native phase 表不是账号解锁进度表。

## 版本选择、RPC 与初始化证据

客户端 raw/trace 来自同一 bundle SHA `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。下面的函数事实来自固定 trace（sha/path 在模块 `SOURCE_PINS`）；manifest 对应 `lua_executed=false`、`client_started=false`。Trace 是静态客户端字节码证据，不是本地服务发送某条响应的 runtime 记录。

- `ActivityNewbieAction` trace 中的 `Bind(59001)` 注册回调到 `ActivityNewbieData.InitData`。legacy `ActivityNewbieData.InitData` 设置 `openCurVersion_=true`、`versionID_=1`，把输入 `is_completed` 赋给 `isCompleted_`，并且只在 `trigger_time` truthy 时复制该字段。`IsOpenCurVersion` 返回 `openCurVersion_`；`IsFinishAllActivity` 的 trace 比较常量 1 与 `isCompleted_`，按字节码比较方向返回 `isCompleted_ > 1`，不把这个字段改写成布尔或默认归一化值。
- legacy `IsFinishClientJudge` 在 `trigger_time` falsy 时返回 false；有值时读取 `GameSetting.newbie_time_limit.value[1]`，乘以 24，再加 `GetHourInType(trigger_time, 2)`，减 `GetServerTime()`，以正值为 true。函数表达式是 `(value[1] * 24 + GetHourInType(trigger_time, 2) - GetServerTime()) > 0`。trace 本身只给出配置索引，不固定 `value[1]` 的实际值。
- `ActivityNoobAction` trace 中的 `Bind(59011)` 将消息传到 `ActivityNoobData.InitData`。modern 初始化从输入取 `version_id`、`completed_time`、`max_phase`、`got_pt_id_list`；其中 `max_phase` 写入 `unlockPhase_`。`IsOpenCurVersion` 同样只是返回 `InitData` 设置为 true 的字段。
- `ActivityNewbieTools.GetCurData` 先检查 modern `ActivityNoobData.IsOpenCurVersion()`，打开时返回 modern data；否则检查 legacy `ActivityNewbieData.IsOpenCurVersion()`，打开时返回 legacy data。`GetVersionID` 通过 `GetCurData()` 委托。当前这些 trace 里有 `IsOpenCurVersion`，未找到独立的 `IsOpen` 函数，因此没有另一套被证明的隐式版本选择条件。
- `ActivityNewbieTools.GetNoobTaskType` 读取当前 `GetVersionID()` 对应 `NoobVersionCfg` row 的 `noob_task_type`。`CheckAdvanceTaskTypeOpen` 读取 `PlayerData.userLevel` 与该 row `noob_advance_task_open[index]`；后续 advanced index 还检查前一 advanced type 是否全部完成。这是 advanced task 的 client gate 证据，不是 type 4 legacy task phase gate。
- `ActivityNoobAction` 的任务红点函数调用 `TaskTools.GetNoobPhaseTask(task_type)`；本 pin 集没有对应 `TaskTools` 实现 trace。legacy `ActivityNewbieData` 初始化也没有 `unlockPhase_`/`max_phase` 字段，`sc_59001` 没有 `max_phase`。因此当前 trace 只能证明 native type4 的任务 phase 行存在，不能证明 legacy 每个 phase 的实际开放条件。modern `sc_59011` 的 `max_phase` 是明确输入，但不等同于 `NoobVersionCfg.noob_advance_task_phase`。

静态 schema `v5_server/artifacts/app307-resource321-static/schema.json` SHA-256 为 `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`：

- `p59_pb.sc_59001`：required `is_completed`；optional `newbie_sign`、`newbie_level_reward`、`newbie_recharge_reward`、`trigger_time`。没有 `version_id`、`max_phase` 或累计任务 ID 字段。
- `p59_pb.sc_59011`：required `completed_time`、`max_phase`、`version_id`；optional 三类 newbie reward state 和 `trigger_time`；repeated `got_pt_id_list`。

由于 native `NoobVersionCfg` 明确包含 id 1，客户端 modern `ActivityNoobData.InitData` 在结构上可保存 `version_id=1`；但目前检查范围内没有 local v5_server `59011` 业务发送/初始化调用，也没有 capture 证明 version 1 实际通过 `sc_59011` 送达。schema 前缀映射只证明结构，不证明流量。当前本地 `h09_newbie_sign` 明确是固定 v1 的 sign policy，且声明 `NO_TASK_EFFECT=True`；不能由此推断所有继承账号均为 version 1，也不能把 APC v3 实验策略套到 native legacy v1。

本地生成的新号 `59001` 由 required 最小 record 初始化；`h07_account_snapshot.py` 当前只补 `newbie_sign={now_sign_times:0,last_sign_timestamp:0}`，没有补 optional `trigger_time`。本地 `h08_newbie_level_rewards.py` 的 59004 guard 要求 `trigger_time` 是正数且不晚于请求时间，并要求请求时间早于 `trigger_time + 60 days`。所以新号 seed 现在没有 59004 所需的激活锚点；本目录只记录这个缺口，不定义迁移、owner 或 read 时写入方案。

legacy 59001 与 modern 59011 是客户端工具中择一返回的两份 data record。local `h09_newbie_sign.handle_rpc` 接受请求命令 59002/59006，通过 `(59001, 'newbie_sign')` replay key 读取/更新 59001 provider；当前初始化 policy10 只播 59001，没有对应的 local 59011 初始化/发送调用。schema 和 client action 不能作为两套奖励都应发放的依据。

## APC 对照与来源 pin

APC 快照是辅助对照，不能替代完整 native Assignment 行：

- `qa/upstream-20261109/v5_server/new_player_cfg.json` SHA-256 `5eebb334fc938ade43eec5a7615525c8538a44fc12585543a1ebc92b01849e6c` 的 `noob` 是 id 3 / type 603，等于 native v3 row。
- 同目录 `assignment_phase.json` SHA-256 `d07f7c3675b8ab311b460967862aa56bae295f5edbc1bdb47b45e3cf72ed238f` 只有 4285 个 taskid/type/phase 对照，不含完整 `pre_id`、condition、reward 等任务字段。
- APC 的 `new_player_service.ensure_tasks` 删除 type 4 是其 v3 实验策略；不能推出 native version1 不支持 type 4。

模块 `SOURCE_PINS` 对每个 raw bytes、trace JSON、manifest 均包含相对仓库路径和 SHA-256，并校验 raw/trace SHA 与 manifest asset 记录一致。关键来源如下；完整 pin 字段由测试逐一读回验证：

| asset | raw path | raw SHA-256 | trace SHA-256 | manifest path / SHA-256 |
|---|---|---|---|---|
| AssignmentCfg.lua | `qa/h07/rogue-rewards-config-20261114/AssignmentCfg.lua.bytes` | `732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612` | `0f0eb6c52cfcd0db6b3a53ca069a2181e364c8ec83cd9cdfb7d76e706a6a9416` | `qa/h07/rogue-rewards-config-20261114/manifest.json` / `9b58caad6b6132646f613f9dafba5e79175a32aaaf3a01388b1f537ad41f40b1` |
| AssignmentCfg2.lua | `qa/h07/current-assets-20261017-e/AssignmentCfg2.lua.bytes` | `476f74d0321b9e45fc905b0c0496430ae32db128cc9e8c6c734ad815e35881fb` | `1276796abb2ad65b74eab4584e14bea83603d233a9f68bded93da319bb1a9d41` | `qa/h07/current-assets-20261017-e/manifest.json` / `d4b3738e666d25c509f47803fc4662aa681478f4c34fcc4879352205998fd466` |
| NoobVersionCfg.lua | `qa/h07/current-assets-20261017-m/NoobVersionCfg.lua.bytes` | `7762a31cfe579f929b81a73661989783a23fadb5e044c6ebc52f53e9474ad6a8` | `ea4808798911f98f1fbd115cd3581f8b27a5255927cff1e2e48ab16ff81db244` | `qa/h07/current-assets-20261017-m/manifest.json` / `6d89306e1d0c9dfecab539c0b9059083d8074c237965a45ec1376d18c873bdf2` |
| ActivityNewbieTools.lua | `qa/h07/current-assets-20261017-m/ActivityNewbieTools.lua.bytes` | `9d2aad676846089e990ccd5d78f2c4ec46a48fba38538e99d5a4c2c8ae96ac80` | `996517757b63ce3f0d25c98109e90073e0eea649123b7419ab3cd71c8a30fe5a` | `qa/h07/current-assets-20261017-m/manifest.json` / `6d89306e1d0c9dfecab539c0b9059083d8074c237965a45ec1376d18c873bdf2` |
| ActivityNewbieData.lua | `qa/h08-contract-exhaustion-20261029/economy-claims/research-assets/ActivityNewbieData.lua.bytes` | `a41cb81125842442732529915ad930dc05fb869b80073975c6a67ffe639f0a51` | `43d8e583ca0529aa86c4e04f56dd557d210bb86b06384e04fed602a74db82ddd` | `qa/h08-contract-exhaustion-20261029/economy-claims/research-assets/manifest.json` / `fe7e1f5ef26bc5ac0c91a74e381b6ee846e47be7d39795ad8d01d0275a9e65a0` |
| ActivityNewbieAction.lua | `qa/h08-contract-exhaustion-20261029/economy-claims/research-assets/ActivityNewbieAction.lua.bytes` | `499aa8387a302891d79baebdd646827f8712d6510fb403c5fbe691ed26a80941` | `c990eb7a7aa18e4f21a284f1556dcdab0ceb9b758ba75977662d77a974d40770` | `qa/h08-contract-exhaustion-20261029/economy-claims/research-assets/manifest.json` / `fe7e1f5ef26bc5ac0c91a74e381b6ee846e47be7d39795ad8d01d0275a9e65a0` |
| ActivityNoobData.lua | `qa/h08-offline-completion-20261028/economy/bundle-history-assets/ActivityNoobData.lua.bytes` | `2381784b7e10c13c62b2321f190a40117cf83f4b2b27f79b0b52fe6e042c752b` | `0fb81f89d09dc29dce77aaad8423998373685e4f0ee4da69b7385f9da43cb13d` | `qa/h08-offline-completion-20261028/economy/bundle-history-assets/manifest.json` / `3e0979af5fd8c69e142630b5b740ed1e144e2a1999bfb82a2dd1ce816364a31e` |
| ActivityNoobAction.lua | `qa/h08-offline-completion-20261028/economy/bundle-history-assets/ActivityNoobAction.lua.bytes` | `0bb4ab2174c07f3d8ea25954dd2e2b74d9398a5beb37d643f48277916231c550` | `812f86fa6b7afe063403cc3bfefe47a9b89a92edf952928d30019d482e605b89` | `qa/h08-offline-completion-20261028/economy/bundle-history-assets/manifest.json` / `3e0979af5fd8c69e142630b5b740ed1e144e2a1999bfb82a2dd1ce816364a31e` |

## 验证

纯静态单测：

```powershell
& 'qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe' -B -X utf8 -m unittest tests.network.test_h09_newbie_task_data
```

测试逐行重读固定原始 LuaJIT 字节并调用 `read_constant_return/plain`，比较完整 native rows、version rows、type/phase/pre_id 索引、来源 raw/trace/manifest pins、canonical hash、严格 getter 类型和返回对象 detached。测试不启动 runtime/网络，也不访问服务端或账号。
