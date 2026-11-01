# 上游已有功能缺口与下一轮采样计划

2026-10-28 本轮补证与集中验证完成：原定四项及方案应用、全部卸装、碎片／信赖礼物置换已接；修复序章1039的18片、1148的12片历史重放遗漏。925项回归及启动检查通过，gpt-6.1-terra原生验证范围和限制已记录，正式档正常推进至r561/469条事务，102模块/153处理器/196provider/v34，游戏与服务均正常关闭。下一轮先读[收尾交接](handoff-20261028-current-state.md)；当前结论见[本轮完成说明](h08-evidence-completion-20261027.md)与[证据73](validation/h08/evidence-completion-73.json)。

> 2026-10-27 最新缺口以[资料充分度审计](business-gap-audit-20261027.md)为准：4项限定游戏业务已有足够资料但尚未实现；其他项区分离线恢复、官服状态证据与本地模型口径。以下保留历史研究，不能把已经接通的高怨念/领奖/重置、观测站技能/解锁、商店及抽卡自选继续当成未接，也不能因为旧摘要漏列type13奖励而要求重采已有首清。当前98模块/147处理器/196provider/v34，正式r553/461不变；本次只读审计未接代码。

> 最新续接：下文保留当时盘点。第二批已接成就普通钱包/永久框领奖与两类角色进度、物语已读、卡池历史查询、四种固定材料箱、观测站技能/解锁、每日采购五栏材料及20次刷新、限定黑区与梦境战斗；缺口操作软报错。当前93模块/140处理器/196provider/v34，工程副本以revision483/397条事务为起点。详见[第二批说明](h08-business-expansion.md)及[证据63](validation/h08/business-expansion-63.json)。下一步可恢复资产商品发放、抽卡概率/保底及周期领奖；不重复要求这轮采样或重买换装。 原生自测又将正式档推进到revision492/406条事务（SHA256 c684ad557ddb143a87a15ea62a011899d509e307b95a6266bddf63174d8114fd），483是本轮工程起点，不能覆盖新进度；刷新价格/购买计数的UI修复与最终原生复验见证据63。

日期：2026-10-25。本文只做只读比较与下一轮采集规划，不接入业务实现、不修改启动脚本，也不改 profile、save 或 package。

## 核对基线

本地当前进度文档记录为 **85 个模块、130 个处理器**。该计数描述代码组织和处理器数量，不表示每个请求的所有玩法、数据分支或副作用都已完成。以下判断以本地处理函数、`qa/h08-captured-continuation-20261024/coverage.md` 的按命令/分支审计、现有原生记录为准；路由或 schema 存在本身不算业务完成。

2026-10-25 只读核对 GitHub `Mint-ARK/Alpha-Persei-Cluster` 的 `main`：最新 commit 是 [`8caf1863`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/commit/8caf1863cd66ad45697aa7bdb00d69414d101e66)，提交时间 2026-10-21 02:19:36 UTC，消息为“更新README”。仓库 API 的 `updated_at` 为 2026-10-25、`pushed_at` 为 2026-10-21；最新提交只改 `README_EN.md`，没有新的运行时代码。GitHub compare 以旧 checkout `83c03f1d75004ecb9f0ac1484676f6b5181dfa4e` 为 base、`main` 为 head，返回 `status=ahead, ahead_by=7, behind_by=0`，即 `main` 比旧 checkout 多 7 个提交。旧 checkout `D:\Alpha-Persei-Cluster` 保持未修改。前述主矩阵引用的 10 个上游文件已按固定 `main` tree blob SHA 与旧 checkout 比较，其中 6 个相同、4 个不同；另对家族盘点涉及的 25 个 `*_service.py` 比较了 blob SHA，其中 18 个相同、7 个不同。不同文件的 SHA 用于确认源版本；仅此前四个关键差异文件查看了固定 SHA 的相关原始代码片段，本次家族补充主要依据操作类名、服务文件清单和本地分支审计，没有逐个审阅全部服务实现，更不是逐行或端到端审计。没有保存大型源码副本。准确文件级比较及范围见[只读核对记录](../../qa/h08-upstream-gap-20261025/report.json)。

特别说明：上游这些服务和管理接口是该仓库自己的本地模拟器/本地 GM 实现。它们能证明“上游仓库代码已经提供什么”，不能证明这些随机规则、商店价格、概率或 GM 权限就是官方服务端行为。规则性实现应继续结合当前冻结客户端配置、实际协议和本地业务政策逐项确认。

## 功能差异矩阵

### 其他上游功能家族（低优先级盘点）

为避免只看下面六类候选，另从固定 `main` 的 [`operations.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/operations.py) 操作类及 [`core.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/core.py) 注册机制做家族盘点：`operations.py` 有 269 个 `*Op` 类，tree 中有 25 个 `*_service.py`。下表按注册类、服务文件名对照本地路由、投影和现有覆盖审计，只用于发现遗漏家族；不是对上游或本地每个分支的端到端审计。“已接/部分/仅种子/尚未接”只描述表内列明的范围。全部服务文件及固定源与旧 checkout 的 blob 对照见[QA 记录](../../qa/h08-upstream-gap-20261025/report.json)。

| 功能家族 / 代表操作 | 上游注册与服务证据 | 本地 handler / 投影与缺口 | 状态、已有样本与优先级 |
| --- | --- | --- | --- |
| 登录奖励、任务、通行证：`SignOp`、`DailySignOp`、`TaskSubmitOp`、`Passport*Op` | `operations.py` 对应操作类；[`periodic_gift_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/periodic_gift_service.py)、[`fatigue_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/fatigue_service.py)。 | 本地 `h07_daily_sign_rewards.py`、`h07_continuous_rewards.py`、`h07_task_rewards.py`、`h07_passport.py` 支持已配置的签到、奖励及任务/通行证分支；不代表所有活动进度触发器已接。 | **部分**。有 `11010`、月卡/连续奖励和任务领取的既有证据；P2，未覆盖活动奖励有实际需要时再采。 |
| 角色养成、装备、芯片、钥从、誓约/信赖、档案收藏：`Hero*Op`、`Equip*Op`、`Chip*Op`、`Servant*Op`、`Oath*Op`、`Trust*Op`、`ViewArchiveStoryOp` | 上游有对应的 `hero/equip/chip/servant/oath/trust/archive_service.py` 与操作类。 | 本地 `h07_character_growth.py`、`h07_equipment.py`、`h07_chips.py`、`h07_servants.py`、`h07_trust_gifts.py`、`h07_role_transactions.py`、`h07_role_collections.py` 有多条受配置、角色/物品归属约束的处理路径；不能推定家族全覆盖。 | **部分**。覆盖有 `46012`、`73012` 和档案/心链事务等现有样本；P3，优先复用，遇新入口再补采。 |
| 好友、聊天、公会：`MomoTalk*Op` | 固定操作类中有 `MomoTalkAddBreakOp`、`MomoTalkFinishBreakOp`、`MomoTalkSetReadOp`；此次 registry/service 名称盘点未发现 `Friend*Op`、`Guild*Op` 或独立 `friend/guild_service.py`，因此不声称上游已有通用好友/公会服务。 | 本地 `910xx` 只处理当前已投递的剧情通讯会话；`19030` 对采集到的 `type=1` 只回 ACK、不改好友列表；`190xx` GM 私聊是单独投递/回执链路。没有通用好友关系或公会玩法 handler。 | **部分**（限剧情通讯与 GM 私聊）；已有 `19030 type=1` 样本，剧情通讯有请求及本地验证；公会无本地业务样本。P3，暂不扩采。 |
| 宿舍/后宅/食堂/家具：`BackHome*Op`、`Canteen*Op` | 上游 [`backhome_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/backhome_service.py) 及对应操作类列出后宅、派遣、食堂、家具等操作。 | 本地 `58001` 家具数据作为快照/库存命名空间保留，`backhome_hero` 投影供信赖判定读取；没有宿舍、后宅或食堂玩法 handler。投影/种子存在不表示相关操作已接。 | **仅种子**。在所审计覆盖中未见上述家园操作的成功业务样本；P3，暂不扩采。 |
| 弥弥观测站：`AdminCat*Op`，包括 `67002/67004/67006/67008/67010` | 上游 [`admin_cat_explore_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/admin_cat_explore_service.py) 是观测站/弥弥探索服务，registry 列有技能、派遣、收取、周奖和解锁操作。 | 本地 [`h07_station.py`](../../v5_server/business/h07_station.py) 已接 `67004→67005` 派遣、`67006→67007` 收取及 `67008→67009` 周奖；但 `67002` 喵技能升级与 `67010` 解锁新猫在 `h07_gear_rpc.PENDING_RPC_FIELDS` 中显式待接，返回 `business_contract_pending`。字段/schema 和 handler 路由存在本身不等于业务已实现。 | **部分**。覆盖审计有 `67004`、`67006` 各 10 组成功样本；`67008` 已完成隔离副本回归并获用户验收，现有覆盖审计未列官方请求样本。`67002/67010` 仍 pending；P2，先评估其所需状态、奖励/解锁契约。 |
| 活动积分、Boss/周挑战、小游戏/偶像：`ActivityPoint*Op`、`BossChallenge*Op`、`SettlementRhythmGameOp`、`IdolTrainee*Op` | 上游 [`weekly_challenge_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/weekly_challenge_service.py)、[`minigame_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/minigame_service.py) 与操作类列有多个活动/挑战分支。 | 本地签到、任务、观测站周奖和其他已接分支各自限定；这些存在不代表通用 `ActivityPoint`/`BossChallenge`/小游戏进度或结算服务已接。 | **部分**。`540xx` 有既有战斗样本；未见所列小游戏/偶像或通用 Boss/周挑战的成功结算样本。P2，优先主矩阵的 1～2 个未覆盖单人模式。 |
| 神域榜单与专属模式：`MythicQueryInfoOp`、`Polyhedron*Op`、`WarChess*Op`、`RogueTeam*Op`、自走棋操作类 | 上游 [`polyhedron_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/polyhedron_service.py)、[`rogueteam_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/rogueteam_service.py)、[`autochess_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/autochess_service.py) 及 `stage_service.py`/registry 列出多种专属玩法；此处仅确认上游代码家族存在。 | 本地 `44016/44024` 只保存受限难度选择，`69002→69003` 只实现本人未上榜零值分支；`54030/32/34/38` 只覆盖矩阵列明的战斗类型，不能替代 Polyhedron、RogueTeam、WarChess、自走棋或真实排行榜数据。 | **部分**（所列专属模式及榜单数据仍未接）。有 `44016`、`44024`、`69002` 和通用战斗样本，无所列专属模式成功结算样本。P2，沿主计划按条件选 1～2 个模式，不造榜单数据。 |
| 充值/付费与 AI 自动回复：`RequestGSPayOp`、`NoobRechargeRewardOp` | 上游 [`recharge_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/recharge_service.py)、[`ai_bot_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/ai_bot_service.py) 和对应操作类存在。 | 本地没有支付履约或 AI 自动回复业务；登录累计充值静态字段和 GM 普通私聊不代表这两类功能。 | **尚未接**。未发现本地业务样本；P3，不采真实支付，也不为本地 GM 消息引入自动回复。 |

| 功能家族 / 命令 | 上游证据 | 本地范围 | 缺口与已有样本 | 采集必要性 / 优先级 |
| --- | --- | --- | --- | --- |
| **商店**：`20012→20013` 购买；`20014→20015` 单店刷新；`20016→20017` 全店同步；`20007/20009` 商店投影 | 固定提交的 [`shop_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/shop_service.py) 提供多类商店目录、商品/限购状态、购买履约、刷新及库存通知；[`operations.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/operations.py) 注册对应操作。上游商品、周期和随机规则仍只是仓库内的本地规则。 | [`h07_station_shop.py`](../../v5_server/business/h07_station_shop.py) 的 `handle_shop_rpc` 只接受 `shop_id=99`、`buy_source=0` 的观测站购买，限绑定配置中的 19 个普通 SKU；按本地价格、限购、库存和余额原子结算。没有通用商店刷新和全商店购买服务。 | 已有 `station-analysis-v1` 的 `20012→20013` 三组样本。2026-10-25 停服前实例又记录一次 `20012 game-result-rejected`；基线没有保留 `shop_id`、`buy_id` 或校验原因，不能据此断言是未知商店、SKU 或观测站既有分支回归。尚未从当前覆盖审计找到 `20014/20016` 成功样本。 | **P0：诊断本地实例拒绝**，仅补足安全的请求分支元信息；先不重复购买。一般商店扩展为 **P1**，先浏览目录，再在 **两类不同商店各买一件**低价普通商品（只用已有普通货币），记录购买前后的限购和余额；不使用真金，不买稀有材料、DLC、随机池或周期礼包。现有三组成功样本足以支持受限 `shop_id=99`，新采样重点是不同的一般商店族。 |
| **成就**：`53001` 登录全量状态、`53003` 进度差量、`53004→53005` 领奖、`53006→53007` 阅读成就物语 | 固定提交的 [`achievement_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/achievement_service.py) 含登录成就列表、进度触发、奖励领取和物语阅读；仓库说明其生成 478 条本地成就状态。具体触发条件/奖励是本地模拟器实现。 | 本地登录投影有 `53001` 初始状态字段/样本（[`login-observation-307-321.json`](login-observation-307-321.json) 与 H07 原生观察）；没有通用 `53004`/`53006` 交易 handler 或跨玩法成就事件服务。`h07_task_rewards.py` 的任务领奖不是成就领奖。 | **有 `53001` 状态样本；没有本地 `53004`/`53006` 成功请求/响应样本。** 覆盖审计也没有这两个请求的已实现行。当前无证据支持把任务或战斗进度自动转换成 478 项完整成就进度。 | **P1**。采集列表及进度，然后对自然已达成的项目执行单项领取；若客户端提供一键领取且已有项目满足条件，可一并采集。无需为领奖刷进度；记录领取前后状态、奖励及库存变化。 |
| **抽卡**：`16015` 卡池展示；`16012→16013` 保底/历史；`16016→16017` 自选 UP；`16018→16019` 卡池详情；`16010→16011` 单/十连 | [`draw_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/draw_service.py) 与 `operations.py` 实现查询、自选、历史、抽取及重复角色转换等。90/70 抽分组、歪后必定 UP、奖励转换等均为**上游本地规则**，不是官方概率依据。 | 本地没有通用抽卡业务服务。`h08-draw-upstream-reference.md` 记录本地服务实例 `4eef2168…` 观察到 `16012` 请求，但本地服务没有处理它；这是本地缺口观察，不是官方客户端/官方服务的拒绝证据。 | 已有本地服务实例的一次 **`16012` 请求观察但无本地成功响应**；所审查 H08 文件中未找到成功官方侧 `16012→16013` 查询样本或 `16010` 抽取结果。详见[抽卡参考](h08-draw-upstream-reference.md)。 | **P1：采集无消耗官方查询**。正常官方客户端查询 `16015/16012/16018` 及对应响应；不设 UP、不发 `16010`、不消耗抽卡资源。抽取概率/保底、券池边界仍作为后续本地业务规格，不从上游模拟器规则推导官方规则。 |
| **背包使用 / 礼包**：`17012→17013` 通用使用道具 | [`inventory_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/inventory_service.py) 的 `use_items` 与 [`operations.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/operations.py) 的 `UseItemOp` 对接背包效果。 | [`h07_local_resources.py`](../../v5_server/business/h07_local_resources.py) 只白名单支持采集到的体力/补给道具使用；现有 `17012` 五组请求均是该受限范围。`73012` 是角色信赖礼物赠送，不是通用背包使用。GM 附件中的普通礼包以未开封本体入库，见[目录说明](h08-mail-catalog-20261025.md)。 | 已有五组 `17012→17013` 体力/补给样本；没有普通礼包展开、任选盒、票券或通用材料使用样本/实现。623 项 GM 附件目录不代表可以开箱。 | **P1/P2**。可使用已经持有的普通固定礼包；若已有自选礼包且选项明确，可再采一个选择分支。采集使用前后库存、弹窗选项、发放结果及会话状态；不为采样购买礼包或稀有材料，未知内容/副作用可跳过。 |
| **战斗模式**：通用 `54030/54032/54034/54038`，以及玩法专属命令族 | 上游有普通关卡、周期挑战、棋盘/自走棋、Rogue/探索等业务服务，例如 [`stage_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/stage_service.py)、[`polyhedron_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/polyhedron_service.py)、[`autochess_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/autochess_service.py)、[`rogueteam_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/rogueteam_service.py)。它们展示上游模拟器可支持的模式，不证明所有规则/模式与官方一致。 | 本地 `h08_seizure_battle.py` 的 `54030/32/34/38` 只覆盖经配置/证据限定的序章/主线、资源、联合特勤、刻印和介质攫取等分支；`54032` 还要求本地签发会话与有效 UDP 结算报告。`54038` 的配置匹配扫荡不等于任意模式扫荡。 | 已有样本：`54030` 38、`54032` 44、`54034` 6、`54038` 19 组；覆盖审计指出仍有 `type=13` 和旧主线战斗分支等缺口。未见未接入专属模式的可复用成功结算样本。见[覆盖矩阵](../../qa/h08-captured-continuation-20261024/coverage.md)和[现有分组采样步骤](battle-matrix-sampling.md)。 | **P1**。不重采已覆盖的通用分支；选择 **1～2 个**未覆盖的单人模式，记录进入、正常完成结算；如第二个模式合适，可用游戏菜单正常退出一次，补齐退出分支。可按正常体验消耗少量现有体力/普通门票/材料，不因成本跳过；不购买稀有材料或重置现有长线进度。未知入口/条件再跳过。 |
| **GM 界面能力**：上游 `/inventory/add_item`、`/inventory/clear`、角色管理、商店管理等 | 上游 [`gm_api.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/gm_api.py) 含直接背包变更、角色解锁/养成、邮件和商店管理 Web API；它是上游仓库本地 GM，不是游戏客户端命令或官方服务。 | 本地 GM 界面提供自定义邮件、623 项附件目录和普通私聊；附件作为邮件领取并通过当前事务链路记账。贴纸布局属于游戏内客户端操作，由 `32038/32056` 原生处理器持久化，不是 GM UI 功能。GM 尚无直接任意库存 set/add/remove 或角色任意数值编辑。见[GM 工作台与独立贴纸实现](h08-gm-workspace-and-stickers.md)、[附件目录](h08-catalog-performance-review.md)、[GM 能力计划](gm-capability-plan.md)。 | 有本地邮件/领取/私聊和游戏内贴纸布局的既有验证；贴纸验证不是 GM UI 验证。上游 GM 直接写库能力是代码比较依据，不需要游戏抓包。 | **P2 / 不需游戏采样**。延续用户已提出的直接库存/角色值编辑评估；落地需给出业务范围、目标校验、数值边界、奖励/任务副作用与审计方式，并接入唯一存档所有者、原子账本/CAS和防重。这里没有新的权限审批项，也不照搬上游直接写库行为。 |

## 下一轮对接顺序

先用上游固定源码、当前冻结客户端配置和现有样本离线完成适配，不把所有工作都押在新抓包上：

1. 一般商店与成就优先：先核对目录/限购/价格、成就状态与物语字段，再把可证实的普通购买、领奖和已读行为接入现有原子账本；本次 `20012` 拒绝同时按分支定位。
2. 背包使用按物品效果扩展：先固定内容与自选礼包，保持发放礼包本体和打开礼包两个独立动作；费用、奖励和选择边界由配置验证。
3. 抽卡先接卡池列表、详情、保底与历史查询；正式抽取的概率/保底继承和重复转换另列业务规格，不随查询入口自动开放。
4. 观测站技能升级/新猫解锁两条明确pending接口，以及GM直接库存/角色数值能力，作为下一批离线契约研究；两者都优先复用配置，不要求重抓已验证的观测站派遣/收取。
5. 下方合并采样用于补足成功响应、奖励通知、限购变化等尚缺证据的分支；未覆盖专属战斗模式另选代表，不重复全套资源本和主线。

本轮只完成修复、核对和计划，上述下一批业务尚未新增处理器。

## 下一轮可选分段采样

本轮只形成计划，不执行采集、不启动客户端、不写 profile/save/package，也不扩大实现任务。所有后续抓包使用正常官方客户端并由官方服务正常响应；本地处理器的缺口不能写成官方查询会拒绝或断开会话。可逐段跳过。禁止现实支付、抽卡消耗和稀有材料购买；已授权普通少量货币/材料消耗，体力与普通门票不作一概禁项，按正常少量消耗采集。遇到未知入口/条件、会清除既有长线进度或难以恢复的操作时再跳过。已在 `battle-matrix-sampling.md` 记录的抓取、正常退出和保存流程继续沿用，不另改采集脚本。

1. **A 段：商店**。正常官方客户端浏览一般商店目录、商品价格与当前限购。从两类不同商店各选一件低价普通商品，以已有普通货币各购买一次，保存 `20012→20013` 及购买前后货币、库存、限购变化；不付真金、不碰充值/DLC/稀有材料/随机礼包。若某类没有合适商品或代价不明确，浏览后跳过该笔。现有三组样本只覆盖观测站 `shop_id=99`，本段补一般商店族。
2. **B 段：成就**。记录 `53001` 状态和页面自然进度；如已有可领项目，采一条 `53004→53005` 单领；若客户端提供一键领取且已有达标项，再采客户端实际使用的批量领奖请求及响应（不预设其命令号）。不为采样刷进度，记录领取前后成就状态、奖励及库存。
3. **C 段：背包礼包/道具**。只使用现有背包中已拥有的固定内容普通礼包；如恰有自选礼包，再选一个已清楚展示内容的选项采 `17012→17013`。记录开包前后库存、展示选项、奖励明细及后续页面状态。不购买礼包/稀有材料；内容或选择效果未知则跳过。
4. **D 段：抽卡只读查询**。浏览卡池列表、保底/历史和卡池详情，保存 `16015`、`16012→16013`、`16018→16019` 等实际查询与响应；不设 UP、不抽单/十连、不消耗任何票券/货币。官方客户端正常查询应由官方服务响应；本地尚未实现这些处理器只作为工程缺口，不影响官方侧采集。
5. **E 段：1～2 个未覆盖单人模式**。参考既有[战斗分组采样计划](battle-matrix-sampling.md)，优先选上游已有、本地覆盖矩阵未列成功结算证据的模式。至少一个正常进入并完成结算；若第二个模式可安全进入，可通过游戏内菜单正常退出，取得中途退出分支。记录模式/关卡、入口命令、战斗过程、结算或退出回包以及前后状态。可按正常游戏体验消耗少量现有体力、普通门票和材料；不为采样强刷、不重置会清空既有长线进度的挑战。
6. **GM 不做游戏采样**。通过本地 GM 测试记录和上游固定提交的只读代码对照直接库存/角色值能力；按既有评估方向补业务规格与原子账本方案，不调用上游宽权限 API、不新增 GM 操作。

### 下一步顺序与需记录的候选政策

1. 先分析本次本地实例的 `20012` 拒绝：补齐可脱敏保存的 `shop_id`、`buy_id` 数量/来源以及本地校验分支；它与后续官方客户端抓包分开。若落入现有 `shop_id=99` 支持范围，诊断既有分支；否则作为一般商店扩展依据。按本轮授权，可在两类不同商店各采一件普通货币商品，以取得购买前后限购状态。
2. 以 `53001` 当前状态为基线，收集/实现一项已有成就的只读显示与可选领奖，不把上游 478 条目录全量视作本地客户端契约。
3. 抽卡先限于 `16015/16012/16018` 无消耗查询的协议与冻结客户端配置核对；`16010` 抽取、概率/保底继承、券池边界等列为待明确的本地兼容政策，不随查询接入自动开放。
4. 通用背包使用只按已拥有且效果明确的物品类别逐个扩展；未开封礼包是否允许直接展开、随机礼包如何表达为业务政策候选，默认不推断。
5. GM 直接库存修改与任意角色值编辑按既有评估方向推进业务规格；范围、目标合法性、数值边界、奖励/任务副作用及审计明确后，沿用唯一存档所有者、CAS、原子账本和防重，不照搬上游直接写库端点。

以上排序先并行取得官方查询/商店普通购买/自然成就与背包奖励证据，再用一至两个实际未覆盖模式补齐战斗进入、结算和正常退出。既有 `20012` 本地拒绝作为单独诊断项，不冒充官方服务端失败；已有 `shop_id=99`、五组普通 `17012` 和若干 `540xx` 样本不重复采集。
