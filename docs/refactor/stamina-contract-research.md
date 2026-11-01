# 三种吨吨值补充的 321 契约核对

日期：2026-10-20。范围仅限只读 schema、当前客户端静态 Lua/config、既有不含请求 payload 的本地验收记录，以及 `qa/upstream-20261019` 源码。Lua 未执行；游戏、服务和抓包均未启动；未读取正式凭据；未改业务、测试、运行时或 store。

## 结论

三个命令的请求/回包 schema 均可确认；当前客户端静态配置给出 12046 每档 `item 4 × 30`、11/18 时段，15016 当前购买表与 10 次上限，17012 当前体力道具表及 UI 999 上限。上游 handler 与这些当前客户端契约有冲突：它给 12046 每档发 `item 4 × 60`，15016 则固定按 `num × 50` 付费、`num × 120` 发放且不校验次数。实现当前客户端行为时应以 321 当前客户端契约为准，不复制旧 upstream handler。现存日志没有 12046、15016、17012 的成功 payload；该事实说明当前没有正向抓包佐证，但不改变客户端静态可核规则。

最窄实现范围是遵循当前客户端配置并保留状态语义：12046 仅 type 11/18、每档 30 点和 UTC+8 05:00 日界；15016 使用当前前 10 档阶梯表并将 `left_time_fatigue` 与 `12089.total_buy_fatigue_times` 分开；17012 只处理配置明确的恢复体力道具，不泛化任意物品消费。成功 result、provider持久化细节及回包排序仍应单独核对。

## 证据基线

- 当前脚本 bundle：`D:\AetherGazerStarter\AetherGazer\AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys`，SHA-256 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。
- 当前 321 schema：`D:\ag-local\v5_server\artifacts\app307-resource321-static\schema.json`，SHA-256 `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`。
- 惰性提取输出：`D:\ag-local\qa\h07\current-stamina-contract-20261020-a\manifest.json`，明确记载 `lua_executed=false`、`client_started=false`。相关当前 Lua 的 SHA-256：
  - `DailyFatigueAction.lua.bytes`: `944b88f1d7a576d7bb4994870e5f576084e76e09e873a025ffcd8f9fb07da89c`
  - `DailyFatigueData.lua.bytes`: `f1f9bdbcde5b19c5898f1f5dd4f6c9af697a1026638ad388d5cb7dc614d15c06`
  - `ExchangeFatigueByCurrency.lua.bytes`: `100db8018a094c76dc9d32661b7f54aae1d458150c1d9fdb96dc572ab329c2c4`
  - `ExchangeFatigueByItem.lua.bytes`: `cf2eb58c68962415607bc9a6e9e663ea3e6c0f817209eab5c8e88d662a37b285`
  - `CurrencyAction.lua.bytes`: `9a9ba02dde2a52f750b04e36b7587fe51980355c9e2361fe1c7c67ca80edf9fe`
  - `GameCurrencyBuySetting.lua.bytes`: `da6e24dc045f34a508dc35daadc11f077c7eca8b2a517d704dbb3b0f7764d24b`
  - `ItemCfg.lua.bytes`: `dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09`
- `GameSetting.lua.bytes` 已由同一 bundle 的既有提取 `D:\ag-local\qa\h07\current-assets-20261016-b\GameSetting.lua.bytes` 提供，SHA-256 `42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81`。
- 既有本地验收 `D:\ag-local\docs\refactor\validation\h08\daily-native-followup-04.json` 列出未支持的 12046、15016、17012、67012；它记录用户确认的普通每日任务单领成功，但不含这三个命令的请求 payload。依任务边界，不读用户目录下日志中的凭据或认证内容。没有找到这三种补充的正向抓包证据。

## 12046：每日免费吨吨值补给

| 命令 | 当前 schema |
|---|---|
| `cs_12046` | 必填 `type:uint32`（schema `p12_pb.cs_12046`，约 line 55185） |
| `sc_12047` | 必填 `result:uint32` |
| `sc_12045` | `daily_fatigue_dessert_list[]`；每项必填 `type:uint32`、`is_got:bool` |

当前 `DailyFatigueAction.lua` prototype 2 pc 3–10 发送 `12046 {type}`，期待 `12047`；prototype 4 pc 4–7 绑定 `12045`。prototype 3 在成功时按返回类型更新 `DailyFatigueData`、红点并发送 `GET_FATIGUE_SUCCESS`。`DailyFatigueData.lua` prototype 0 读取 `sc_12045.daily_fatigue_dessert_list`，prototype 3 根据类型、服务端时间与日界计算 `AVAILABLE / NOT_AVAILABLE / CLAIMED`。`GameSetting.lua` 的 `daily_free_physical_strength.value` 是 `[[11,4,30],[18,4,30]]`；状态逻辑按每行首值查 type。行中后两值对应体力货币 4 与 30 的解释与上游实现存在冲突，不能静默选择其一。

`qa/upstream-20261019/v5_server/operations.py:8309-8378` 声明仅允许 type 11/18，采用东八区 11:00/18:00 门槛、按 `(uid,type,date_str)` 记领，并在首次成功时加 item 4 × 60；回包依次包括 `12047`、更新后的 `12045`、资产差量，重复领取只幂等回显。持久表结构在 `account_db.py:1876`。不过 `daily_fatigue_codec.py` 未包含在该 upstream QA 子集内，无法独立核实严格时间边界、日界实现；60 点也与当前 GameSetting 的每档 30 点相冲突。

**当前客户端静态规则补充（惰性 trace，未执行 Lua）：**`DailyFatigueData.lua.traces.json` prototype 3（`DailyFatigueData.lua.bytes` byte offset 245 起）依次读 `GetServerTime`、`GetLastZeroTime`、`GetDeltaToday`、`GetToday`。LuaJIT比较指令为真时执行紧随其后的 `JMP`：pc 24 `ISLT(GetDeltaToday, GetToday)` 为真便跳至 pc 33–35，直接判 `AVAILABLE`；否则继续计算日号差，pc 31 的 `ISGE(1, abs差)` 为真则跳至 pc 37 的逐档时间检查。pc 39 `ISGE(deadline, serverTime)` 为真（含相等）会跳至 pc 44–46 判 `NOT_AVAILABLE`，只有 `serverTime > deadline` 才判 `AVAILABLE`。正常日历状态下，午夜到刷新前偏移日号小于当前日号，未领旧档可继续领取；05 刷新后日号相等，旧档不再保留，新档仍须过本行11:00/18:00门槛。完整分支在 `D:\ag-local\qa\h07\current-stamina-contract-20261020-a\DailyFatigueData.lua.traces.json` prototype 3 pc 24–46。

`TimeMgr.lua.traces.json` 中 module constructor proto 65 将 `GetZeroTime`、`GetLastZeroTime`、`GetDeltaToday`、`GetToday` 分别绑定 child proto 19、21、47、50；proto 19/21 以 server time 加内部时区 anchor、按一天秒数 `ceil/floor` 取边界；proto 47 用 `GameSetting.refresh_time1.value[1] × 3600` 从 server time 减去刷新小时，再调用 `GetToday` 得到刷新偏移日号。当前 GameSetting 的日刷新是固定 UTC+8 05:00，赠送配置为 11:00/18:00 各 30 点；不要把 Windows 本地时区代入。惰性 trace 路径 `D:\ag-local\qa\h07\current-assets-20261017-v-time\TimeMgr.lua.traces.json`，原始 bytes SHA-256 `52394a096baaffe273e4ddb1364056eb0e16aad76f13dcb1a77297d6c8510d69`。这确认客户端门槛计算，不替代成功回包/服务端幂等证据。已有 seed 只有 12045 中 type 11/18 且 `is_got=false`，不是成功领取证据。

## 17012：使用可恢复体力的道具

| 命令 | 当前 schema |
|---|---|
| `cs_17012` | `use_item_list[]`，每项含必填 `item_info` 和重复 `use_list:uint32[]`；`item_info` 为 `id:uint32,num:uint32,time_valid?:uint32` |
| `sc_17013` | 必填 `result:uint32`、重复 `drop_list:item_net_rec[]` |
| `sc_17023` | 重复 `normal_items:item_net_rec[]` 等差量字段 |
| `sc_17025` | 必填 `last_fatigue_recover_time:uint32` |

当前 `ExchangeFatigueByItem.lua` prototype 6 生成选中的 item 列表，prototype 13 根据 `ItemCfg[item].param[1][2]` 汇总体力；prototype 6 pc 62–69 在当前值加选中值达到 999 时拒绝，pc 70–73 调用 `CommonAction.TryToUseItem`。这是客户端 UI 的 999 门槛，不能代替服务端限制。当前 `ItemCfg.lua` 中 `type=4,use=1,param=[[4,n]]` 的体力道具为：30 点 `{20001,20004}`；60 点 `{20002,20005,20008}`；120 点 `{20003,20006,20007,20009,20010,20011,20012,20022,20023,20024,20025,20026,20027,20028}`。基础货币 item 4 的 `max=999`。

`qa/upstream-20261019/v5_server/operations.py:1840-1890` 的 `UseItemOp` 委托 `inventory_service.use_items(...)`，成功时先发 `_refresh_frames` 再回 `17013`；`_refresh_frames` 在 `operations.py:341-377` 生成 `17023`，若触及体力 4 则再生成 `17025`。`inventory_service.py` 未包含在该 upstream QA 子集，所以扣除规则、可用道具白名单、`use_list` 具体含义、服务端 999 上限、并发/失败事务及准确的 provider 更新均没有源码证据。当前 item 配置只能限定候选，不足以实现通用道具消费。

当前客户端 `CommonAction.lua` 的惰性 trace 进一步确认 `TryToUseItem` 的请求包装：顶层 `{use_item_list = ...}`；每个 entry 复制 `item_info.id` 与 `item_info.timeValid`（映射至 schema `time_valid`），并原样附上调用方提供的 `use_list`；然后发送 17012、以 17013 为主回包。该 helper 只做过期校验与封装，没有替调用方构造 `time_valid` 或 `use_list`。因此只有不依赖过期批次选择的配置明确体力道具适合后续窄实现；不能从 helper 推断任意物品消费规则。惰性 trace 路径 `D:\ag-local\qa\h07\current-stamina-callsite-20261020-a\CommonAction.lua.traces.json`，原 bytes SHA-256 `f96a0255507825cbed11e07102b33473241b87ccb03052ac3bbdd4cf90e3b655`。

`17013` 回调（CommonAction proto4 pc3–6绑定，child proto1 pc0–18）只转发 `ON_TRY_TO_USE_ITEM` 通知、读取 `result` 并触发 `USE_ITEM_SUCCESS`，不读取 `drop_list`，也不更新 CurrencyData/MaterialData。资产走独立 `17023`：ItemAction proto5 pc4–7绑定 child proto0；child proto0读取 `normal_items` 并交 `ModifyItemList`，其循环调用 `AddItemData`，currency 分支最终走 `CurrencyAction.SetCurrencyValue`，material 分支走 `MaterialAction.SetMaterialValue`。因此 `17023` 更新绝对库存后再发 `17013` 主回包不会重复加奖。

## 15016：钻石购买体力

| 命令 | 当前 schema |
|---|---|
| `cs_15016` | 必填 `num:uint32`（schema `p15_pb.cs_15016`，约 line 95964） |
| `sc_15017` | 必填 `result:uint32`、重复 `reward_list:item_net_rec[]` |
| `sc_15009` | 重复 `currency_list:currency_net_rec[]`，另有必填 `last_fatigue_recover_time:uint32`；currency record 含 id、num、time_valid |
| `sc_12089` | `total_buy_fatigue_times:uint32` 是玩家初始化状态字段 |

当前 `CurrencyAction.lua` prototype 8 pc 3–9 的 `BuyFatigue` 实际调用 `SendWithLoadingNew(15016, {}, 15017, OnBuyFatigue)`，也就是当前客户端发空请求表；虽然 schema 将 `num` 标为 required，Lua 侧没有填它。兑换视图用 `CurrencyData.GetFatigueBuyTimes()+1` 选择 `GameCurrencyBuySetting` 行；`GameSetting.fatigue_max_buy_time.value=[10]`。当前可达前 10 行为：每次增加 60；花费按购买序号 1–2 为 25、3–5 为 50、6–9 为 100、第 10 次为 200（钻石 id 1）。表还有后续行，但 10 次上限下不可达；不能按表外推次数。客户端货币更新路径将 item 4 限到 `ItemCfg[4].max=999`。

`qa/upstream-20261019/v5_server/operations.py:1951-1973` 的 `BuyFatigueOp` 默认 `num=1`，每个 num 扣 50 钻石并加 120 体力，未执行当前 10 次上限或阶梯价校验；它会发 `BUY_FATIGUE` 事件，然后以 `17023/17025` 差量先于 `15017` 主回包。上游 `account_db.py:272` 有 `total_buy_fatigue_times` 字段，但相关事件累计/每日重置/provider 代码不在此 QA 源码子集中。**该实现与当前客户端的费用、发放数量、空请求形状均不一致，不能复用。**

当前客户端次数状态闭环：`CurrencyAction.lua` proto 17 将 15007 绑定给 child proto 1；该 handler 将 `left_time_coin`、`left_time_fatigue` 原序传给 `CurrencyData.CurrencyBuyTimes`。后者存为两个独立内存 upvalue 并发 `CURRENCY_BUY_TIME_UPDATE`；`CurrencyData.GetFatigueBuyTimes` 只返回第二个计数。购买客户端用此 getter 加 1 选择阶梯行。`sc_12089.total_buy_fatigue_times` 是独立累计字段，不能代替 `left_time_fatigue` 做购买日次数索引。证据在 `D:\ag-local\qa\h07\current-stamina-contract-20261020-a\CurrencyAction.lua.traces.json` proto 1、`CurrencyData.lua.traces.json` proto 1/8 及当前 schema；绑定路径与原 bytes 均在该 QA 目录。

`15017` 的 `OnBuyFatigue` 回调（CurrencyAction proto17 pc34–35绑定 child proto9，child pc0–8）只发 `ON_BUY_FATIGUE` 更新通知，不读取 `reward_list` 或写入货币。`15009` 则绑定 child proto2，调用 `CurrencyInit(currency_list,last_fatigue_recover_time)`；CurrencyInit 遍历列表走货币 setter。该 setter以 `num` 写回库存表，非增量。故同一项同时由 `15009` 与 `17023` 携带时是最后写入胜出，不会双加；建议先发 `17023`/`15009` 绝对状态更新，再发 `17013`/`15017` 主回包，使成功通知看到的资产已同步。

**尚未由成功样本确认：**required `num` 空请求如何由目标协议库编码/服务端规范化；次数 provider 如何原子持久化；达到 10 次、钻石不足、体力接近 999 时的 result 码；`15009`、`17023`、`17025`、`15017` 实际回包排序。当前客户端购买次数由 `left_time_fatigue` 控制，日刷新采用上文已核实的 UTC+8 05:00 规则；seed 中 `total_buy_fatigue_times=0`、`left_time_fatigue=0` 只是初态，不证明购买结果。

## 建议下一步

1. 对 15016 采用当前 `GameCurrencyBuySetting` 前 10 档与当前 60 点配置，不采纳旧 upstream 的固定价/发放量。
2. 对 17012 保持配置明确的体力恢复道具范围，遵守当前 `TryToUseItem` 请求形状；不据客户端 helper 泛化任意物品消费。
3. 对 12046 只支持当前配置 type 11/18、每档 30 点；落实 05:00 UTC+8 日界与 11/18 开放边界，上一日待领状态不得越过 05:00。

本轮没有改写业务代码、测试、运行时配置、客户端或 store；唯一新建的正式记录是本文件。静态提取物保留在其 `qa/h07/current-stamina-contract-20261020-a` 目录，报告记录未执行 Lua、未启动客户端。

## 独立静态配置对照

2026-10-20 新增并运行 `D:\ag-local\qa\h08-client-exit-20261019\check-resource-static.py`。脚本直接用 `tools.research.current_config_tables.read_constant_return` 与 `plain` 解析既有 current 321 原始配置，再与 `h07_local_resources`、`h07_task_rewards` 导出常量比较；未把预期值硬编码为解析结果。结果 `PASS`，无配置/导出差异：

- ItemCfg 派生的 19 个 `type=4,use=1,param=[[4,n]]` 体力道具与 `POTION_RULES` 完全相同。
- GameSetting 两档每日补给是 `[[11,4,30],[18,4,30]]`；购买上限为 10。GameCurrencyBuySetting 前十档价格依次为 `25,25,50,50,50,100,100,100,100,200`，每档奖励 60。
- ActivityPtCfg id 3 / item 35 的周活跃目标 `100/200/300/400/500` 及每档全量奖励与 `WEEKLY_ACTIVITY_BOXES` 一致。
- AssignmentCfg 6006 为 condition 3、need 1、奖励 `[[22,10],[12,20]]`；100008 为 condition 300、need 500、additional_parameter `[22]`、奖励 `[[35,80],[2,500],[40103,1]]`；均与业务常量一致。

参与对照的当前 321 原文件 SHA-256：GameSetting `42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81`；GameCurrencyBuySetting `da6e24dc045f34a508dc35daadc11f077c7eca8b2a517d704dbb3b0f7764d24b`；ItemCfg `dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09`；AssignmentCfg `732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612`；ActivityPtCfg `b795b4f3807260bd09ca1b1252e2b805a56e43fa0d50f5b8e9dd2efb288a0a2b`。本次只新增该 QA 对照脚本并更新本研究记录；没有改业务代码、测试、运行时配置、客户端或 store，未启动服务或游戏。
