# Core Verification 运行规则证据审计（2026-11-17）

## 范围与证据等级

本文是下一步引擎设计的只读证据清单，不实现战斗、进度、领奖或服务接线。固定客户端 bundle SHA256 为 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。native literal 仅由惰性常量表解析器读取；动态行为仅从已有 traces 静态追踪；未执行 Lua、未启动客户端或服务。

- **native**：固定 bundle 的配置/trace，证明字段和可观察的客户端请求构造，不单独证明官服服务端资格规则。
- **frozen**：`qa/upstream-20261109/v5_server` 中冻结服务的静态分支，证明该上游快照实现了什么，不冒充官服确认或本地应照搬的契约。
- **local candidate**：本地 Task/成就配置表达出的意图；仍由 root 决定接线。

完整输入 SHA 在 [`core-verification-runtime-source-pins.json`](../../qa/resume-20261117/core-verification-runtime-source-pins.json)；按同寄存器前置 `FNEW` → `TSETS` 校准的 proto/pc 索引在 [`core-verification-runtime-trace-index.json`](../../qa/resume-20261117/core-verification-runtime-trace-index.json)；奖励 item 闭合在 [`core-verification-runtime-item-closure.json`](../../qa/resume-20261117/core-verification-runtime-item-closure.json)。静态 catalog 的 DATA/RULES SHA 分别为 `409f2c13bf87412d153df5a7d3fc1a121eb111ec3c9ecac61424f250b574153e` / `e8156bde7848fb13ce82a355fe6e69f634914b5c4270912b7667bf2de5363bb4`。

## p75 与战斗身份

### native 实际使用的普通 p75 消息

| native 消息 | 作用/字段 | native trace 定位 |
| --- | --- | --- |
| `sc_75009` | 周期快照：`now_cycle/next_cycle/stage_info/reward_list/lock_list/refresh_timestamp/affix_list/max_score_info` | `CoreVerificationAction` Proto10 KNUM pc5；`CoreVerificationData` Proto3 `UpdateCycleInfo` |
| `cs_75006` → `sc_75007` | 领取 `reward_list[]`；响应带实际 `reward_list[]` | Action Proto4 KNUM pc4/6 |
| `cs_75010` → `sc_75011` | 重置 `type` | Proto2 pc6/8 |
| `cs_75012` → `sc_75013` | 保存 `affix_info` | Proto8 pc9/11 |
| `sc_75015` | 更新 `id/score` | Action Proto10 KNUM pc12 |

同一 p75 namespace 还定义其他消息；不能因编号接近就接成 Core。冻结 `generator.py:2054–2112` 将 `sc_75017` 送入 Heart Demon payload，不是 Core。Frozen `operations.py:6826–6979` 仅实现上述领奖、重置和保存自选词缀路径。

### 挑战模式 native 消息

| mode | native 下行快照/通知 | native 请求 → 响应 |
| --- | --- | --- |
| 1 | `sc_89013` 主状态；`sc_89021` illustrated | `cs_89014→sc_89015` 保存 buff；`cs_89018→sc_89019` 领奖；`cs_89016→sc_89017` 全重置；`cs_89022→sc_89023` 单关重置；`cs_89036→sc_89037` season tip |
| 2 | `sc_89025` | `cs_89026→sc_89027` 保存 buff；`cs_89030→sc_89031` 领奖；`cs_89028→sc_89029` 全重置；`cs_89034→sc_89035` 单关重置；`cs_89038→sc_89039` season tip |
| 3 | `sc_89431` | `cs_89434→sc_89435` 领奖；`cs_89432→sc_89433` 全重置；`cs_89436→sc_89437` 单关重置；`cs_89438→sc_89439` season tip |
| 4 | `sc_89801`；native binds `sc_89811(score)` | `cs_89802→sc_89803` 单队重置；`cs_89804→sc_89805` 领奖；同一 `cs_89806→sc_89807` 被 ResetStage/ResetAll 两个 native 方法调用 |

每项请求/响应数字均来自对应 Action trace 的 `KNUM`，方法原型来自紧邻同寄存器 `FNEW/TSETS`；详见 trace index。协议 schema 还列出 `cs_89808/sc_89809`，但本次 native Action 无对应 KNUM、frozen `operations.py` 无处理器。`sc_89811` 是 native Bind 的 server→client score 通知，不是客户端请求；冻结 Core operation 未找到其产生路径。

### native 普通/挑战目的身份

- 普通 `BattleCoreVerificationTemplate` Proto11 的 `GetDest` child2 返回 `self.infoID`；`GetStageId` child3 返回 `self.id`。构造阶段按 `self.id` 查 `BattleCoreVerificationCfg`。因此 native type67 的身份为：`dest = CoreVerificationInfoCfg.id`，实际战斗 `stage_id = Info.stage_id`，难度 `Info.difficult`。Frozen `middleware.py:1498,1813–1845` 按 `dest` 回查 Info；回查失败时会用 `dest` 冒充 Info ID，并退到 boss1/difficulty1，不能把该 fallback 当真实规则。
- 挑战 `BattleCoreVerificationChallengeStageTemplate` Proto11 的 `GetDest` child2 和 `GetStageId` child3 都返回 `self.id`，构造时另存 `activityID_` 并按 stage ID 查 CL Battle；因此 `dest/stage_id` 是 Battle stage ID，`activity_id` 是单独的挑战活动身份。`CoreVerificationChallengeTools` Proto49 `GetBattleStageType` child15 / `GetBattleClCfg` child19 按活动/关卡配置选择数据。
- native CL Battle 类型逐模式为：mode1 `88`×15、mode2 `90`×9、mode3 `91`×8、mode4 `93`×24。冻结 `middleware.py:1499` 的 CL 判别只认 `stage_type∈{88,90}` 或 `3092001≤dest≤3093099`。本地 56 阶段不等于这两个 type。具体漏判：mode4 的 `3093111,3093121,3093131,3093141,3093151` 均 type93 且超出 dest 范围，因此当前冻结 settlement 不会按 CL 记录它们；`3093091` 仍在区间内。不要扩大规则而不作兼容决策。

native 两类 Battle `GetHeroTeam` 分别合并 `heroList_ + heroTrialList_`。挑战 `CoreVerificationChallengeTools` Proto48 `CheckCanStartBattle` 会读 mode4 team、调用 `ReserveTools.GetHeroList` 并检查队伍/锁定数量；trace 没有证明账号拥有权或 trial 限制。Frozen 结算把战报英雄写入锁定集（`account_db.py:6354–6408,6440–6479`），Core 专用路径未见 owned/trial 校验。这里只能说审计路径没有证据，不能排除未审计的通用入口。

## 普通 Core：256 Info、32 Battle、领奖与重试

### 阶段与难度

native `CoreVerificationInfoCfg` 256 行是 16 个 cycle × Alpha/Beta 各 8 难度；每个 cycle `boss_type=1` 与 `2` 各 8 行。256 条 Info 引用 25 个 distinct Battle `stage_id`；32 条 Battle 原行均保留，7 条没有被 Info 引用：`3090012–3090018`。难度门槛按 native `unlock_level`：difficulty 1–2 为 level 60，3–8 为 level 80（每个难度 32 行）。`CoreVerificationData` Proto12 `GetMaxUnlockByBossType` child12 读取 `PlayerData.userLevel` 与每行 `unlock_level`，level 小于门槛则跳过该行，并继续调用 `IsChallengeType`/`IsOpenChallge`。Native Data Proto11 `GetMaxPassByBossType` 使用通关 `sign/passState` 推进最高通关；Proto10 `GetLockHeroByInfoID` 以 Info `boss_type` 选 Alpha/Beta 锁队。该客户端逻辑与 frozen 服务生成 payload 是两个证据层。

### 结算、重试、词缀与分数

- Frozen `middleware.py:1813–1845` 只在被归类为普通 Core 后记录当前 `cycle/info_id/boss_type/difficult`。`account_db.py:6354–6408` 重试保留最短正时间与最高 score；通高难度会按 `cycle*1000 + boss_type*100 + lower_d` 补低难度通关标记。native 256 个 Info ID 全部符合该编码式（用于解释兼容实现，不等于额外引擎规则）。正英雄 ID 会按 `(uid,cycle,boss_type,hero)` 并集锁定。
- 普通自选词缀通过 `cs_75012` 保存；`operations.py:6962–6979` 无词缀 ID/数量有效性检查。Frozen 结算仅 diff8 用已保存词缀列表中 `id==boss_type` 的部分计算挑战分。`weekly_challenge_service.py:621–631` 使用 `10000 + 800×词缀数 + max(0,3000−20×秒)`；时间输入大于1000视作毫秒，`info_id/diff` 不参与公式。这是冻结公式，不是 native 已证实计分；native Data Proto33–36 存在自己的 `GetMaxScore/UpdateSuperScore/GetSuperScore` 路径，且普通 Battle `GetStageAffix` child9 关联 native Info 词缀与池配置。
- Frozen `get_core_verification_data` (`weekly_challenge_service.py:633–730`) 每次按 cycle 构造 16 个 Info；只把 sign=1 的阶段放进 `stage_info`。DB 读取包在 `except: pass`，无数据/读取失败可退成空进度、0分。不能把这种缺态默认值当本地事实。

### 普通领奖与重置

冻结 `operations.py:6826–6931` 将 reward_type 映射为：1 Alpha 当前最高难度≥`task_id%10`；2 Beta 同式；3 两边较低的最高难度≥`task_id−1000`；4 永久首通，其中 2001–2008 要两边都达成、2011–2018 只看 Alpha、2021–2028 只看 Beta。1–3 按当前 cycle 查重并写 cycle；4 按 cycle0 查重并写 cycle0。未知 reward_type 默认 `can_claim=True`；配置奖励缺失/空时发 `40414×3 + currency 2×1000`。本地不得默认 grants 或把缺失领奖定义当可领。

`cs_75010` 在 frozen `operations.py:6934–6958` 调 DB reset：type0 删除当前 cycle 的关卡记录和英雄锁；非0只删除英雄锁（`account_db.py:6412–6420`）。不清 claims、affix 或 score；affix 表按 `(uid,mode_id)` 持久化。Native 只证实请求携带 type，具体 UI 重置值还要以 trace/调用分支解释，不能扩大 reset 范围。

## Challenge modes：native 全阶段与冻结投影

| mode | native Battle type | 全部 native stage IDs | frozen CL catalog 占位 ID（`activity_id=0,stage_type=0`） |
| --- | ---: | --- | --- |
| 1 | 88 | `3092001,3092002,3092021,3092022,3092051,3092052,3092061,3092062,3092101,3092102,3093001,3093021,3093051,3093061,3093101` | `2,4339501` |
| 2 | 90 | `3092011,3092012,3092031,3092032,3092071,3092072,3093011,3093031,3093071` | `2,4140501` |
| 3 | 91 | `3092041,3092042,3092043,3092081,3092082,3092083,3093041,3093081` | `2,4241901` |
| 4 | 93 | `3092091,3092092,3092093,3092111,3092112,3092113,3092121,3092122,3092123,3092131,3092132,3092133,3092141,3092142,3092143,3092151,3092152,3092153,3093091,3093111,3093121,3093131,3093141,3093151` | `2,4343501` |

native 每模式 Battle 行与 mode cfg stage 集合相同，共56行；每行只有 `monster_level` 等战斗字段，88行普通+挑战 Battle 未发现 NPC ID。Frozen projection 保留原生 stage 引用并额外插入占位；不能把占位合并为 native stage。Frozen challenge 结算 `middleware.py:1848–1876` 由 activity/stage 找 mode，stage_type=2 才加 `10000 + max(0,3000−20×秒)` 的分；stage_type 1 common clear 没有这段分数。

### 任务、徽章与资格

native `CoreVerificationClRewardCfg` 有124任务行，原始 condition/reward 保留；`CoreVerificationClBadgeCfg` 有80徽章行，含 activity、type、unlock_condition。冻结 CL 投影任务与 native 重合100项，native-only 24项：`50301–50306,50310–50315,50319–50324,50328–50333`；投影多出的 key 为 `0,4343501`。徽章重合60项，native-only `50301–50320`，投影额外 `12,514,3539301,4343301`。静态 condition ID 不是已解出的资格谓词：本次 evidence 没有找到通用 native 条件解析，也没有 frozen badge unlock 调用点；`account_db.py:6501–6512` 只有徽章写/读方法。Frozen snapshot builder 只是读取现存 badges (`weekly_challenge_service.py:732–867`)。

Modes1–3 的 frozen task claim handler（`operations.py:7003–7043,7115–7153,7206–7243`）按请求 task ID 从冻结表取奖励，无完成资格或重复领奖阻止；未知/无奖励时会 fallback `currency 1×100`。Mode1–3 的全活动/单关 reset 只删除 progress 行，claims/badges 留存（`account_db.py:6481–6499`）。这不是建议复制的契约。

Mode4 frozen `core_mode4_rewards_cfg.json` 两套 profile 与 `core_mode4_reward_service.py:16–76` 有明确受限规则：

| profile | parent/activity | 11304 清关任务 | 11307 队伍分任务 | 可证资格 |
| --- | --- | --- | --- | --- |
| 229 | 4343301 / 4343501 | 50209–50211 对应 3092111/12/13，各 currency1×80；50212 对应 3093111，currency1×60 | 50213/14 对应 3093111 分数≥15000/22000，分别 item40603×60 + currency2×30000、item40603×40 + currency2×30000 | 仅11304：profile activity 下 `is_cleared=1 AND mode=4` 的精确 stage ID |
| 311 | 4443301 / 4443501 | 50301–50303 对应 3092121/22/23，各 currency1×80；50304 对应 3093121，currency1×60 | 50305/06 对应 3093121 分数≥15000/22000，分别 item40603×60 + currency2×30000、item40603×40 + currency2×30000 | 同上；11307 明确拒绝，因为 frozen DB 没有按队伍的可验证分数 |

Service 只选择 version config 当前 `core_verification_activity_id` 的 profile；request activity 可为该 profile parent/activity，但领奖前要求两者都处于活动列表开放窗口。读错误向外抛；claim 必须传非空、唯一、严格整数且已知 task ID，奖励正数，防止已领。资格查询按 profile activity 写入/读取 stage progress；claimed key 写 profile activity + task。没有可靠 team score 时，11307 不能按“缺行=0”或历史 max score 放行。native/frozen 之外缺少正式队伍总分事实与徽章资格解释。

## reward 身份与周期边界

Frozen DB 当前 key 观察值：

| 数据 | frozen 键 | 审计含义/问题 |
| --- | --- | --- |
| 普通 clear | `(uid,cycle,info_id)` | 进度依赖 cycle 和 Info 身份 |
| 普通 hero lock | `(uid,cycle,boss_type,hero_id)` | boss 分区+cycle；clear 时追加英雄 |
| 普通 super score | `(uid,stage_id)` | SQL 不含 cycle |
| 普通 reward claim | 查询 `(uid,task_id,cycle)`；schema PK 实为 `(uid,task_id)` | 周期列不能实际保留同一 task 多个历史 cycle；INSERT OR REPLACE 会覆盖旧周期 |
| CL clear / reward claim | `(uid,activity_id,stage_id)` / `(uid,activity_id,task_id)` | 绑定活动，不只绑定 mode/task |
| CL badge | `(uid,badge_id)` | 不含 activity/profile；native config 的 activity 维度未进入 DB key |
| 普通 affix | `(uid,mode_id)` | 不含 cycle；reset 不清 |

据此，任何新的永久/周期奖励身份至少要区分 owner、reward/task、真实周期或活动 profile；cycle 1–16 会循环复用，不能无意把16周前的永久性事实与本周期混成一个键。上述是对现存键的审计，不代 root 选择本地 schema 或周期政策。

Frozen `weekly_challenge_service.py:611–619` 周期为 `C_n=1700000000+n×604800`，`cycle=(floor((now−1700000000)/604800) mod 16)+1`。Anchor 在 HKT 为 2023-11-15 06:13:20；周期边界每周同一时刻。`get_next_thursday_5am` (`:16–29`) 用服务本地时区的周四 05:00；在 HKT 首个边界 `R_0=2023-11-16 05:00:00`。`R_0−C_0=82,000s=22:46:40`，每周 offset 恒定，不是周长差：cycle 会在周三 06:13:20 先变，而 payload refresh_timestamp 到次日周四 05:00 才到。两者都是604800秒重复，但相位不一致。

Frozen getter按当前公式懒查询记录/claims，settlement写当下 cycle；未发现周刷新清理作业或统一 rollover。Native `CoreVerificationData` Proto3 `UpdateCycleInfo` 接收 `now_cycle/next_cycle/refresh_timestamp`，Proto22 `GetRefreshTime` 只返回已有状态，没有本地周期公式证据，无法裁决周四刷新还是 anchor cycle 才是产品边界。此冲突及16周循环都留给 root 决策。

## item 路由闭合、c495 与未决项

Native Core normal/CL 与冻结 Mode4 奖励共19个唯一 item ID，均命中 ItemCfg/ItemCfg2 惰性 literal 表；这只闭合静态定义与类别身份，不代表期限语义已闭合：

- currency(type1)：`1,2,60`；material(type5/6)：`30091,40414,40415,40603`；icon-frame(type12)：`2946,2947,2948,2951,2952,2953`；portrait(type11)：`2200008,2200009,2200010,2200116,2200117,2200118`。
- `ItemCfg.lua.bytes` SHA `dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09`：六个头像框均 type12/sub_type1204；`2946/2947/2948` 的 param 为 `[id,56]` 且 desc 写获取56天后到期；`2951/2952/2953` 的 param 为 `[id,28]` 且 desc 写获取28天后到期。
- `ItemCfg2.lua.bytes` SHA `a3457eb6d2084db2d16c132ce895a917136b9e63ec23d1aaee1c0d4258f8bba6`：`2200008/9/10` 均 type11/sub_type1，param `[id,56]` 且 desc 写限时动态头像/头像于获取56天后到期；`2200116/17/18` 同类型，param `[id,28]` 且 desc 写28天后到期。`ProfileDecorateItemCfg.lua.bytes` SHA `ce00ec31fa1401d3e83150aa073d2923edacc72207e8def4e858c3c5cfbbe20f`：六个 `item_type=2`；decorate `type` 依序为 `2,1,1,2,1,1`，resource 对应 2200008/9/10。
- Frozen `inventory_service.py:146,188–243,726–760` 把 ItemCfg type11 路由到 `player_card.kind='portrait'`、type12 路由到 `icon_frame`；执行路径依赖 `item_catalog.type`。`operations.py:290–299` 的 `_item_add` 转 `grant_item`，异常不做旧路由降级；`player_card` 没有期限列，`peripheral_service.py:1286–1294` 对头像/头像框统一下发 `lasted_time=0`。静态搜索未证明 ItemCfg2 到 `item_catalog` 的启动导入；也未见冻结 inventory 路由把上述 param 的28/56天写入 profile期限。
- 本地 `h08_item_grant_rules.py:19,39` 将这12项都列入 rules，但 `time_configured=False`；`h08_item_grants.py:18–20,421–437,481–505,637` 将type11/12分别写到 `icon_list/icon_frame_list`，profile grant 会写 `lasted_time=0`，因此当前把配置时限错误地变成永久。`h08_profile.py:354–360` 的 `_owned_asset` 会拒绝 `lasted_time<=now` 的临期资产，但这不能补上 grant 的期限写入；本次没有证据证明头像/头像框到期后当前选择会自动回退。
- 结论：六个头像的 ItemCfg2 来源、类型与原 portrait 目标已找齐，无需未知物料降级；但全部12个限时头像/框必须走 timed profile bridge 才能保留 native duration。上游 `item_catalog` 启动装载、期限grant、到期后选择回退仍是 root 实施约束，不能称当前本地 grant 语义完全闭合。

native TaskCfg 的 condition495 八项 `172206,172207,172289–172294` 分别要求 Alpha 难度1–8及以上；本地 `h08_achievement_rules.py` 的 `61001–61008` 同为 condition495、参数1–8。结合 native Info `boss_type=1 Alpha,2 Beta`，这是 Alpha win + `difficulty≥parameter` 的强候选。Frozen `achievement_service.py:1196–1225` 当前只在 `stage_kind/kind == 'matrix'` 时触发495，审计未见 Core callsite；故这是本地接线候选，不是官服触发证明。

保留给 root 的缺口/决策：

1. 普通周期锚与周四05:00相差固定22:46:40，选哪一个作本地唯一边界；1–16循环与永久 claim 如何共同存储。
2. frozen middleware 对5个 mode4末尾 native stage 未分类；决定是否按配置身份修正，不能静默将type91/93并入88/90。
3. CL native badge condition 的真实解析/持久资格未证；模式1–3 frozen领奖含未知任务默认 currency grant，不能照搬。
4. Mode4 11307 缺少按队伍/attempt 可验证的分数记录；不把缺行视为0或用单次历史最高分代替。
5. `item_catalog` 启动装载完整性未被本次来源证明；不能因 ItemCfg2 有行就声称 frozen DB 正常启动一定加载。
6. 12个头像/头像框虽有 ItemCfg type 和 profile 目标，但本地通用 grant 把 native 28/56天期限写成 `lasted_time=0`；必须经 timed profile bridge 保留期限，并单独核查到期后的当前头像/头像框回退。
7. Native 88条 Battle 无直接 NPC ID；不得由 `monster_level` 猜 NPC。
8. 普通 Info/battle的事实全集、affix引用与 source hash 见既有 catalog contract；本文不再实现/补写运行时。

最后静态检查没有运行 unittest、游戏或服务；该文档与新增 QA 仅为规则来源审计，不是实现验收。
## 2026-11-18 ConditionCfg 后续静态证据

新增纯目录契约 [`core-verification-conditions-contract-20261118.md`](core-verification-conditions-contract-20261118.md) 与 QA：ConditionCfg literal 1379 keys / 1378 行，Core 124 reward + 80 badge 共204个引用、105个唯一 condition ID（含0）；104个非零定义全部命中，type分布11304×56、11305×16、11306×16、11307×16。condition 0 无定义，精确由36个 reward ID引用、无 badge 引用。56个 stage ID及43个affix pool/type ID闭合到既有native Core catalog。

该证据补充了 native 条件定义和静态身份链接，但不证明官服 predicate/事件触发、stage clear 判定、队伍总分资格、徽章解锁或领奖行为；0 仍不作rank/default推断。