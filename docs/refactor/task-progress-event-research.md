# 任务进度事件映射盘点

日期：2026-10-20

本文只记录静态配置、现有服务实现和上游事件监听器能证明的映射，供后续接入任务进度事件时使用。本轮不修改业务、不补造任务状态，也不从当前余额或日历推算已发生的行为。

## 结论

当前可作为首批设计依据的两种真实事件是：成功购买体力推进每日任务 `6006`（condition `3`，按购买次数）；以及每日任务奖励实际发放物品 `22` 时，累计推进周常 `100008`（condition `300`、参数 `[22]`，按实际发放数量）。前者来自成功的付费购买动作，后者来自已提交任务的奖励结算。两者都应在对应业务交易中一次性记录并推进。

condition `350` 表示消耗资源。type 6 的 `6007`、`6009` 与 type 5 的 `100012` 都以参数 `[4]` 指定消耗体力，不能因补充体力或余额上升而推进。type 5 的 `100008` 需要能在跨过通用周刷新边界后领取；建议只为该既存任务放开通用周窗限制，继续要求其配置/行有效、真实累计进度达标且未领取。`120002` 继续只由真实 type 5 任务领取推进，任务进度或活跃度箱领取都不推进它。

“观测站”没有在当前 AssignmentCfg 中找到可静态证明的条件映射。周常 `100013` 的 condition `1012`、参数 `[20000]` 在本仓库上游监听器中没有处理分支；在找到原生任务行为或事件参数证据前，不应把观测站操作映射到它。

## 配置与代码证据

| 来源 | SHA-256 | 用途 |
|---|---|---|
| `qa/h07/current-assets-20261017-b/AssignmentCfg.lua.bytes` | `732FA4FCA90D5422097EAC5F947F103DC4C892741D61D869C9DBC6307C097612` | task id、type、condition、need、additional_parameter、reward 配置 |
| `qa/h07/current-task-daily-20261020-a/TaskConst.lua.bytes` | `52245AEADF141DDF68D1CBA76679B1F68318FF6F209B5BCC859194EE29DEF8BF` | `DAILY=6`、`WEEK=5`、`PASSPORT_DAILY=7`；未发现 `DAILY_TASK` 常量 |
| `qa/h07/current-assets-20261017-b/TaskData2.lua.bytes` | `CDB0D0E0C9695EC544EB0D3DB8EEB441B5C7D9AD4B87C90345DB761169DAFB6F` | `TaskModify` 更新服务端提供的任务进度 |
| `qa/h07/current-assets-20261017-c/TaskAction.lua.bytes` | `8F92FD78241A3C5A6CBFBCF4A9A59C4F9A5EB1DEED5E8B074CDE0CE8BFF21E66` | 接收 progress 更新；任务领奖后处理每日/每周活跃度箱 |
| `qa/upstream-20261019/v5_server/task_listener.py` | `180A71170A6707F6511BD00C21DCFEFDFFB9330275A2EA98FDA20CF3A5B5F901` | condition 事件映射、参数过滤、进度上限和差量推送 |
| `qa/upstream-20261019/v5_server/operations.py` | `99643F41B164AC88072D70B8A32B33623A379CDC572A71C76742079F21893394` | 事件发射位置与参数 |
| `v5_server/business/h07_task_rewards.py` | 当前工作树 | 本地任务投影、领奖、05:00 日切和 120002 里程碑 |

TaskData2/TaskAction 是客户端静态资产；它们说明进度由服务端下发，客户端并不根据 assignment condition 自行判断完成。TaskAction 的 `PostSubmitTaskList_DAILY`/`_WEEK` 会依据 ActivityPtCfg 和活动点状态追加已达成的箱子奖励；该箱子领取是独立于任务进度事件的操作。每日箱子奖励不能反向当成 item 22 的任务奖励，也不能作为 `100008` 的 condition 进度。

## 已配置的 DAILY 6 与 WEEK 5 条件

以下为 `activity_id=0` 的任务行。`param` 是 AssignmentCfg 的 `additional_parameter`；上游通用监听器会过滤非零参数，所以事件的参数必须与配置精确对应。

| 类型 / 任务 | condition / need / param | 上游语义 | 本地已实现行为与证据边界 |
|---|---|---|---|
| DAILY `6001` | `1 / 1 / []` | 每个 05:00 游戏日首次登录 | 本地 TaskProjector 在日切后仅为已有行派生一次进度 1；这是登录条件唯一现成的本地派生。 |
| DAILY `6002`、`6004` | `402 / 1或5 / [0]` | 任意关卡通关次数 | 上游 `STAGE_PASS` 推进 condition 402；剧情对话、CG 查看、归档阅读不是关卡通关事件。当前本地进度投影未接入。 |
| DAILY `6005` | `600 / 1 / [0]` | 商店购买次数 | 上游有 SHOP_BUY 监听器；本地尚无被核实的商店购买事件源。 |
| DAILY `6006` | `3 / 1 / []` | 付费购买体力次数 | 上游 `BuyFatigueOp` 成功扣钻石、补充体力后发出 `BUY_FATIGUE(times=num)`；仅此购买动作计数。 |
| DAILY `6007`、`6009` | `350 / 100或300 / [4]` | 消耗体力数量 | 上游 `_item_deduct` 对资源 id 4 发出 `STAMINA_COST(amount=num)`。不是补充、购买或当前体力余额。 |
| DAILY `6013` | `8 / 1 / [0]` | 修正者升级、突破或钥从强化次数 | 上游订阅 `HERO_UPGRADE`；礼物/好感/信赖提升不是此动作。 |
| DAILY `6014` | `9 / 1 / [0]` | 刻印赋能/重构次数 | 上游订阅 `EQUIP_REFORGE`。 |
| DAILY `6015` | `10 / 1 / [0]` | 修正者派遣完成次数 | 上游订阅 `DISPATCH_FINISH`。 |
| DAILY `6016` | `2003 / 1 / [0]` | 后宅进餐/投喂次数 | 上游 `DORM_ACTION(feed/dine)`；本地礼物和信赖接口不是该事件。 |
| DAILY `6017` | `2008 / 1 / [0]` | 小游戏参与次数 | 上游 `DORM_ACTION(game)`；本地尚无对应进度事件。 |
| DAILY `6018` | `2007 / 1 / [0]` | 接取委托次数 | 上游 `DORM_ACTION(commission/commission_dispatch)`；派遣完成是另一个 DAILY 条件。 |
| DAILY `6019` | `2009 / 1 / []` | 训练室培养次数 | 上游 `DORM_ACTION(train)`；不能从角色经验或战斗结果反推。 |
| WEEK `100001`、`100003` | `405 / 1或2 / [301]` | 历战轮回通关次数 | 上游 on_stage_pass 调 condition 405 时未传 `param`；通用监听器会因配置 `[301]` 非零而拒绝匹配。当前证据不足以认为配置行实际可推进。 |
| WEEK `100005`、`100006` | `453 / 2或4 / []` | 黑区净化通关次数 | 上游 `STAGE_PASS` 仅在 black_zone 类型/关卡 id 范围触发；本地尚无对应事件源。 |
| WEEK `100007` | `423 / 1 / [0]` | 多维变量通关次数 | 上游 `POLYHEDRON_PASS` 触发；参数 0 在过滤器中是通配值。 |
| WEEK `100008` | `300 / 500 / [22]` | 实际获得 item 22 的数量累计 | 上游任务领取只在奖励 item 22 真正结算时发出 `ACTIVITY_POINT_GAIN(item_id=22, amount=奖励数)`；参数 `[22]` 对应本行。不得用 point1 当前余额、箱子奖励或客户端请求值代替。 |
| WEEK `100009` | `1 / 5 / []` | 05:00 日周期内登录/签到天数 | 上游 USER_LOGIN 监听有周期幂等，但其当前调用源为签到操作；本地没有可证明的周累计持久事件账本。本轮不从日历补算天数，也不接入此行。 |
| WEEK `100012` | `350 / 1000 / [4]` | 消耗体力数量 | 与 DAILY 的 6007/6009 同一消费事件，可累计消耗量；不能因体力增加推进。 |
| WEEK `100013` | `1012 / 20000 / [20000]` | 未知 condition 命名空间 | 上游 listener 没有 condition 1012 分支；不能仅凭“观测站”名称推断对应关系。 |
| WEEK `100014` | `350 / 50000 / [2]` | 消耗金币数量 | 上游 `_item_deduct` 对 currency id 2 发出 `GOLD_COST(amount=num)`；统计支出而非钱包余额。 |
| WEEK `100015` | `1014 / 5 / [8]` | 上游注释称派遣完成次数 | listener 调 condition 1014 时未传参数；配置 `[8]` 会被通用参数过滤器排除，故实际映射不成立。 |
| WEEK `100016` | `300 / 20000 / [39]` | 上游注释提及乐园印戳数量 | operations 当前仅对 item 22/35/23 发出 ACTIVITY_POINT_GAIN；未见 item 39 的实际事件源。 |
| WEEK `100017` | `601 / 1 / [15]` | 上游注释称家具购买 | `DORM_ACTION(furniture)` 调 condition 601 时未传参数；配置 `[15]` 会被过滤，不能据此映射。 |
| WEEK `100018` | `350 / 100 / [40603]` | 配置为某种物品消耗 | EQUIP_REFORGE 当前仅按 `times` 调 condition 350，没有传物品 id/数量；配置要求 item 40603 的数量，因此不能用重构次数替代。 |

上游 `_trigger_task_condition` 的核心行为是只处理未领取任务、按 `additional_parameter` 过滤、用事件 delta 累加并封顶到 `need`，再生成任务进度差量。监听器存在不等于当前服务已有事件源；上表特别标出事件源缺失或参数不匹配的行。

## 当前本地状态与真实事件范围

本地 `h07_task_rewards.py` 目前处理的是已存在任务行的静态任务领奖、领奖账本回放、每日 type 6 进度投影和每日 point1 箱子。投影以 seed 的 `10503.timestamp` 为日历锚点，按 UTC+8 05:00 切日；切日只重置已有 type 6 行及每日 point1 状态，再为已有 `6001` 派生日登录进度。它不会创建新的 AssignmentCfg 行，也不会为其余条件伪造进度。

type 5 行不会因每日 05:00 重置。type 5 任务的通用领取窗口来自 clock 的 `timestamp` 与 `next_weekly_refresh_time`。`MILESTONE_RULES` 中 `120002` 的规则只在真实 type 5 task_reward 领取应用时推进；单纯 condition 进度增加、point1/point3 更新及活动箱领取都不推进周里程碑。

本地已存在角色赠礼、信赖、剧情/CG、档案/图鉴等业务路径，但它们没有被证明等价于 DAILY/WEEK 的关卡通关、修正者升级、派遣、训练室或活动点获得条件。特别是“赠礼”不能因为任务描述提到角色或后宅就直接推进 `6013`/`6016`；“剧情/CG”也不能替代 `402`。对观测站同样需要先识别原生事件和目标 condition，再映射。

## 日切、周窗与最小接入建议

1. 对每日事件，沿用现有 UTC+8 05:00 epoch。用真实事件的事务时间推进：先按时间顺序推进必要的 epoch reset，再累加该事件对应的 condition。不能将跨日累计的余额差当作事件，也不能从当前快照推算已经发生过多少次。
2. 对成功购买体力，源事件必须是一次成功的购买操作（upstream `BUY_FATIGUE`），并按其 `times` 增量推进 6006；免费恢复、道具恢复、服务端初始化、奖励入账只改变体力，不生成该购买事件。
3. 对 100008，最小安全来源是同一 task_reward 交易中实际兑现的 item 22 数量。领奖账本应保证每个任务领取只贡献一次；任务点累加和周常累计应处在同一交易/可重放路径，不能仅在 snapshot render 时临时相加。
4. 100008 需要跨越通用 `next_weekly_refresh_time` 可领取。建议只对该精确 task id 增加领取期例外：仍要求存在 assignment/task 行、配置仍匹配 type 5/condition 300/need 500/param `[22]`、行未过期、累计进度达标且未领取。不要因此放宽其他 type 5 的领取窗口，也不要在没有周重置证据时自动清零/重造 100008；如果未来决定按新周重复，必须另有明确的周 epoch 和新行生成规则。
5. 保持 120002 只在成功提交真实 type 5 任务领奖时推进一次。活动点增加、condition 进度推进、28014 批量中的箱子奖励都不是任务领奖里程碑。
6. 周累计登录 100009 不做日历补算。若以后接入，必须从真实的、按 05:00 去重的登录/签到事件写入可重放状态，跨周时按游戏周规则重置；当前没有足够的本地持久事件记录支持回填。

## 本轮不接入

- 需要新购买/战斗/商城/派遣/训练室/观测站事件源的条件；监听器定义本身不代表本地操作已经可用。
- condition 1012 的“观测站”解释，以及 type 5 `100013`。
- 周累计登录 `100009`；不从日期差推算登录次数。
- condition 350 对体力增加的推进；它只接受实际消费，购买次数由 condition 3 独立处理。
- type `PASSPORT_DAILY=7`、type 5 活跃度箱和其他未授权的任务类别；不得与普通 DAILY=6 混合。
