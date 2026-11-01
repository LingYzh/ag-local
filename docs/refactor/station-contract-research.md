# 321 弥弥观测站候选命令审查

## 结论

`67012` 已能由当前 321 客户端代码确认属于 `AdminCatExplore` 入场流程：`AdminCatExploreMainView` 检查 `isFirstOpen` 后调用 `AdminCatExploreAction.WeeklyFirstOpen`；该方法发送空 `cs_67012`，等待 `sc_67013` 并进入 `WeeklyFirstOpenCallBack`。它是每周首次入场标记，不是状态查询、派遣、领奖或每日次数扣减。用户所称“弥弥观测站”与这套管理喵探索 UI 强相关；提取资产没有给出对应的中文页面标题字符串，因此标题的逐字映射仍未独立证实。

调用点静态证据位于 [AdminCatExploreMainView.lua.traces.json](../../qa/h07/current-station-contract-20261020-a/AdminCatExploreMainView.lua.traces.json)：prototype 15 的 byte offset 3494 读取 `WeeklyFirstOpen`，3498 调用；[AdminCatExploreAction.lua.traces.json](../../qa/h07/current-station-contract-20261020-a/AdminCatExploreAction.lua.traces.json)：prototype 16 的 byte offset 3188 是 `67012`，3192 创建空请求，3196 指定响应 `67013`，3204 取回调。该 Action 模块在 byte offset 3453 将 `67001` 绑定到 `AdminCatExploreData.InitExploreData`，所以 `sc_67001` 是服务端推送的完整状态，不是由另一个 `cs` 查询命令请求；p67 协议里没有客户端状态查询命令。

当前 321 schema 把 67012 标为 `cs_67012 {}`，方向证据原文仍只是 `structural_name_prefix_only_not_runtime_traffic_evidence`；客户端调用链补足了语义证据。现存运行记录也确实观察到连接 14 的 `67012`、`body_bytes=0`，随后以 `unsupported-client-command` 拒绝，见 [service-events.jsonl 第 323–324 行](../../qa/h05/local-token-login-20261014-a/initialization-login-manual-b470791d-2364-4496-8dd8-b629934c2846/service-events.jsonl)。该次没有成功响应或 `sc_67001`，故不能作为领奖、计时或任务进度的成功样本；[本轮验证摘要](validation/h08/daily-native-followup-04.json) 也将命令与功能的映射标为未确认。

## 当前协议形状

以下字段来自 `v5_server/artifacts/app307-resource321-static/schema.json`，对应资产 `p67_pb.lua` SHA-256 `3595559922affd8e50975feb64a6f214d622ccae0a63e353af14dfa8f5cfde80`；bundle SHA-256 为 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。schema 行号分别为 [cs_67002](../../v5_server/artifacts/app307-resource321-static/schema.json#L531174)、[cs_67004](../../v5_server/artifacts/app307-resource321-static/schema.json#L531504)、[cs_67006](../../v5_server/artifacts/app307-resource321-static/schema.json#L531667)、[cs_67008](../../v5_server/artifacts/app307-resource321-static/schema.json#L531743)、[cs_67010](../../v5_server/artifacts/app307-resource321-static/schema.json#L531902)、[cs_67012](../../v5_server/artifacts/app307-resource321-static/schema.json#L531978)、[sc_67001](../../v5_server/artifacts/app307-resource321-static/schema.json#L534383)、[sc_67007](../../v5_server/artifacts/app307-resource321-static/schema.json#L535070)、[sc_67009](../../v5_server/artifacts/app307-resource321-static/schema.json#L535347) 和 [sc_67013](../../v5_server/artifacts/app307-resource321-static/schema.json#L535670)。

| 客户端请求 | 对应响应 | 协议及用途 |
|---|---|---|
| 67002 | 67003 | `{mimir_id, skill_id}`；升级已解锁管理喵技能，结果码响应 |
| 67004 | 67005 | `{area_id, hour_time, mimir_id}`；派遣，单个与一键入口都会复用此命令 |
| 67006 | 67007 | `{area_id}`；结束队列并领奖，响应含 `result, event_id, reward_list` |
| 67008 | 67009 | `{}`；领取周累计奖励，响应含 `result, reward_list` |
| 67010 | 67011 | `{mimir_id}`；解锁管理喵，结果码响应 |
| 67012 | 67013 | `{}`；每周首次进入标记，结果码响应 |
| 服务端推送 | 67001 | 完整状态：已解锁喵及技能、探索队列、`weekly_time`、`daily_time`、`weekly_reward_state`、`weekly_scene_open`、`total_explore_c` |

队列必要状态字段为 `area_id, mimir_id, start_time, stop_time, target_explore_hour`；状态响应另含 `explore_event` 时间轴。协议没有“每日剩余探索次数”字段。

## v5.0.1 实现参考与边界

固定参考是 v5.0.1 commit [`041738120e53eed7228c7500e6be4c94060e8325`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/tree/041738120e53eed7228c7500e6be4c94060e8325)。本地上游快照包含 `operations.py`、`account_db.py`、`task_listener.py`；被引用的 `admin_cat_explore_service.py` 不在快照中，因此本段基于该固定 commit 的只读 [service 源码](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/admin_cat_explore_service.py) 和 [operations 注册](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L9362-L9520)。

- `67012` 的 handler 调 `set_weekly_scene_open`，只把 `weekly_scene_open` 置为 1 并回 `sc_67013 result=0`；操作响应没有附带 `sc_67001`。`get_or_create_explore_data` 会在每周一 05:00（宿主本地时区）重置 `weekly_time`、`weekly_reward_state` 与 `weekly_scene_open`。第一次建档会建默认喵 10001。
- `67004` 使用当前等级的区域列表、最长派遣小时数和队列容量校验；同一区域或同一只喵不可重复占用。成功后持久化队列。仅成功派遣时，如果当天尚未记过，设置 `daily_time=now` 并令 `weekly_time` 增 1。这里没有每日派遣上限；`daily_time` 是时间戳，只用于每天计一次周累计天数。
- 该上游的“同日”判断比较 `tm_yday/tm_year`，即日历日；周重置则以周一 05:00 为界，两种边界在周一 00:00–04:59 不一致。不得将这段重置逻辑直接当作已验证的客户端时区规则。
- `67006` 按队列、时长、区域奖励、技能、推荐区域天赋及随机奇遇结算。上游 `AdminCatExploreFinishOp` 显式传 `force_finish=True`，使普通未到 `stop_time` 的保护失效；本地实现不可复制这个便利默认。更关键的是，上游公式与当前客户端配置冲突：`ExploreMeowSkillCfg` 描述技能只加“探索代币收益”，奇遇 `effect` 的类型 1/2 分别是代币/经验收益；而上游把技能与奇遇百分比加总后乘到每个区域奖励上。客户端 `ExploreMeowInbornCfg` 对推荐区域配置 30%，上游却固定加 10%。详见固定版本 [结算代码 328–377 行](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/admin_cat_explore_service.py#L328-L377) 与 [当前 321 静态配置](../../qa/h07/current-station-contract-20261020-a/manifest.json)、[天赋配置](../../qa/h07/current-station-inborn-20261020-a/manifest.json)。因此上游结算只能作排查线索，不能作当前客户端奖励公式。
- `67008` 上游只在 `weekly_time > 0` 且本周未领时发奖并标记已领，并把当前等级 `accumulate_rewards` 乘以自定义 `WEEKLY_RATE_MAP=[0,1,2,3,4,6,8,10]`。当前客户端 `AdminCatExploreRewardView` trace 使用 `EXPLORE_ACCUMULATE_TIME` 与 `rate`；该全局倍率来源尚未在本轮静态提取中恢复。`AdminCatExploreData.CheckCanGetWeeklyReward` trace 还会读取 `GetGameServerWeek()`，其日历含义未验证。不能照搬上游资格或倍率；更没有成功领奖抓包。
- `67002` 的升级成本从 `ExploreMeowSkillCfg.skill_up_consume` 扣 item 56；`67010` 的解锁条件由累计 `total_explore_c` 校验，另按 `ExploreMeowCfg.consume` 扣 item 56。两者成功都需返回真实结果并推 `sc_67001`。上游以 `skill_id` 独立取配置，移植时还应核验它确属指定 `mimir_id`。

上游 DB 表列于 [`account_db.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/account_db.py#L2257-L2283)：主状态保存周天数、每日时间戳、领奖/首次进入标记、累计产出和周重置时间；喵列表保存技能等级；队列保存区域、喵、开始/结束时间、目标时长和事件 JSON。相应读写方法见 [`account_db.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/account_db.py#L2561-L2677)。

## 当前客户端配置和任务证据

已用仓库的静态提取器从本机 321 bundle 提取到被忽略的 [QA manifest](../../qa/h07/current-station-contract-20261020-a/manifest.json) 与 LuaJIT 指令 trace。提取器记录 `lua_executed=false`、`client_started=false`；没有运行 Lua 或客户端。关键资产：`AdminCatExploreAction.lua` SHA-256 `318f98dccde8848e4a3540f1ed8bf1330d2cd4cc0639d8000dd446f95f38478b`，`AdminCatExploreData.lua` `f910ac67dadfa99c219db0c4aa73aae3dc0379adc1de7c64e948ea0366e30ab4`，`AdminCatExploreMainView.lua` `336850b96277c976056bd4c918560ef52270e62bdb7220d34e905a05bccdb94`。

静态常量表确认等级 1–5 的派遣上限为 4/8/10/12/20 小时、队列容量为 1/2/3/4/5；区域表明确给出 `reward`、`event_probability` 和事件 ID 列表；技能表给出 item 56 成本及各级效果。上游硬编码的等级数值、区域奖励/奇遇概率与这些配置相符，但区域和喵的展示名称已过时，例如客户端区域 10001 是“艾因索菲”、喵 10001 是“弥特尔”，上游分别写作“欧莫菲斯”和“欧特”。`ExploreMeowSkillCfg` 和 `ExploreEventCfg` 资产的效果说明还能区分代币与经验；[ExploreMeowInbornCfg](../../qa/h07/current-station-inborn-20261020-a/manifest.json)（资产 SHA-256 `7be8de3d67ee170487ec1d23d247255010c27cc1c6d27106dac944a7e66f2b9e`）明确配置推荐区域 30% 天赋加成。内容与成本应读当前 321 配置，不能复制旧名称或把上游公式视为原生服务器证明。

每日/周常任务关联仍未知。当前 `ConditionCfg.lua` 有 1379 个静态条目；按中文条件描述检索未找到明确的管理喵探索条件。现有 `TaskAction.lua` 只确认通用任务和每日/周活跃度领取。上游 [`task_listener.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/task_listener.py#L359-L365) 的 `on_dispatch_finish` 更新 condition 10/1014，但 p67 operation/service 没有调用该任务事件；不能因此推定 67006 会推进这些任务。当前静态资产清单没有 `TaskCfg`/每日任务定义，且无成功的 67012/67006 抓包，故确切任务条件、成功时序与奖励值未知。

## 本轮范围

本轮只恢复入口标记和已有状态显示：`67012` 持久化 `weekly_scene_open` 并返回 `sc_67013`；`sc_67001` 继续作为现有状态推送用于显示。`67012` 本身不查询或承载状态，也不应捎带模拟奖励。状态 push 的实际发送时机要沿用本地既有状态初始化路径，不虚构一个 `cs` 查询命令。

其余五个入口 `67002/67004/67006/67008/67010` 本轮暂不开放，也不应返回成功空包。派遣/领奖路径需要持久队列、严格完成时间、效果按类型结算、周奖倍率及任务进度事件；当前证据不足以用上游近似逻辑替代，且上游结算与 321 配置有明确差异。相关任务条件仍待成功客户端流程证据。
