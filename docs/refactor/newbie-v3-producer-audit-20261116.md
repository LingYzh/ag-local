# 现代新手 330 行进度生产者审计（2026-11-16）

## 结论摘要

本审计对照运行设计、facts contract、候选任务全集和当前本地 accepted projector，盘点现代新手任务的 condition、additional_parameter 与行数。h09_newbie_v3_tasks.ALL_IDS 经静态 catalog 解析得到 330 个唯一任务行、43 种 condition（v5_server/business/h09_newbie_v3_tasks.py:16-22,168；v5_server/business/h09_newbie_task_data.py:1952）。以下统计只覆盖这 330 行。

源码读取快照：2026-11-16 21:50（Asia/Hong_Kong）；后续共享工作树新增实现不计入本次覆盖结论。

当前源码存在可追溯到现代任务行的代码路径：facts stock 121 行、accepted growth/servant/equipment/claim/action helper 52 行、Polyhedron transition 17 行；合计 190/330 行、24/43 种 condition。facts 由 TaskProjector.adopt_modern_newbie 调用；事件 helper 分别由 _observe_growth、_observe_gear、claim 和 observe_modern_user_action 调用；Polyhedron helper 的 17 个输出 ID 与候选 c424/c425 的 17 行完全相交。该数是代码路径覆盖，不代表每个业务来源都已单独完成 SQL 端到端验收。root 最新集成报告另称 16 个事件用例、自然 SQL 进度和 3 类 fault 检查通过；不把这组有限验收扩张为 190 行的逐行验收。具体分层与 ID 见下文。

进度合并遵守“现存行进度和真实 current-stock lower bound 取较大值，再加同一次已接受 transaction/preview 的增量”，按 need 封顶；不能用零 lower bound 重置。禁止用钱包余额、当前持有资产推断累计消费/获得，禁止用任意 query 或全历史扫描补累计数。依据：docs/refactor/newbie-v3-runtime-design-20261116.md:30-52,66-82；docs/refactor/newbie-v3-growth-facts-contract-20261116.md:10-18,71-81；v5_server/business/h09_newbie_v3_tasks.py:3-4,35-44,113-146。

冻结 qa/upstream-20261109/v5_server 只作为 APC503 本地兼容参考。新手 v3 的 FROZEN_APC_PINS 仅钉住 save_generator、new_player_service/config 和 sign/level/progress services，未钉住 task_listener.py 或 achievement_service.py（v5_server/business/h09_newbie_v3_data.py:100-120）。下文 APC 规则是兼容线索，不单独构成现代任务运行时规则；优先采用本地已接受业务 transaction/preview 与当前原始任务行。

### 当前已有接入（不属于剩余缺口）

- **facts stock：121 行、12 个 condition。** h09_newbie_v3_facts.STOCK_CONDITIONS 为 2/102/106/109/120/200/206/213/215/216/217/401；TaskProjector 在 adopt_modern_newbie 中调用 stock_lower_bounds 并 synchronize（v5_server/business/h09_newbie_v3_facts.py:18-23,264-312；h07_task_rewards.py:2850-2864）。c109 的真实事实是规范档案 archive.exp 与 owned archive 去重，不是 hero.trust.level；冻结 APC achievement_service.py:970-997 以 archive EXP 映射 Love Level，300 EXP 对应条件参数 [0,3] 的阈值。
- **accepted 事务事件：52 行。** growth 的 c103/c207/c350 为 13 行，servant refine c209 为 8 行，装备/每日领奖 c201/c204/c205/c500 为 29 行，已接受用户动作 c114/c115 为 2 行。对应 helper 在 TaskProjector 调用点被消费（v5_server/business/h07_task_rewards.py:2835-2848,3003-3005,3076-3084,3191-3193；h09_newbie_v3_events.py:17-32,97-173）。
- **c114/c115 用户动作已桥接。** c114 的 160185：PlayerAction proto94 CheckRecommendEquip 发 32042；CultureGravureView proto16 在 state=1 推荐页的 PC 0–5 调用检查。当前 h08_captured_queries 的 32042 handler 校验角色归属并调用 newbie_v3_adapter.user_action_reply。c115 的 160212：PlayerAction proto96 CheckHeroVoice 发 32044；HeroFileVoicePage proto22 PC26 绑定 callback proto20，发起检查后由 proto19 决定播放/停止；当前 32044 handler 同样触发 bounded task observation。它们只证明请求/查看动作，不证明完整播放/听取（qa/h07/newbie-player-action-static-20261116；qa/h07/newbie-recommend-static-20261116；qa/h07/newbie-user-actions-static-20261116；v5_server/business/h08_captured_queries.py:70-90；h07_account_snapshot.py:2640-2649；h09_newbie_v3_adapter.py:235-259）。
- **c424/c425 已接的 17 个确切 modern ID：** 172137、172138、172139、172140、172141、172142、172196、172197、172198、172199、172200、172281、172282、172283、172284、172285、172286。对照候选任务全集与 h09_polyhedron_task_rules.TASKS 的 ID 交集为 17/17；TaskProjector 的 observe_polyhedron_transition 消费 transition_progress 输出并只更新已有 task row（v5_server/business/h09_newbie_v3_tasks.py:16-22,168；h09_polyhedron_task_rules.py:20-57；h07_task_rewards.py:2896-2920,3416-3418）。

## 全部 330 行 condition / 参数 / 行数

×n 表示候选中具有完全相同 condition 与原始参数的行数；{} 和空字符串 "" 按原始 catalog 形态保留。401 参数为精确关卡 ID；完整 row 展开以 h09_newbie_v3_tasks.native_task(id) 和静态 catalog 为准。

| Condition | additional_parameter → 行数 |
|---:|---|
| 2 | {}×7 |
| 9 | ""×1 |
| 102 | [0,20]×2; [0,30]×2; [0,40]×2; [0,50]×2; [0,60]×2; [0,70]×2; [0,80]×2 |
| 103 | [0]×2 |
| 106 | [0,20]×1; [0,40]×1; [0,60]×1; [0,80]×2; [0,100]×2; [0,120]×2; [0,150]×2; [0,175]×3; [0,200]×2; [0,225]×2 |
| 109 | [0,3]×1 |
| 112 | [0]×1 |
| 114 | [0]×1 |
| 115 | [0]×1 |
| 116 | [0]×1 |
| 118 | {}×1 |
| 120 | [0]×1 |
| 200 | [10]×1; [20]×1; [30]×5; [40]×4; [50]×5; [60]×6 |
| 201 | {}×2 |
| 204 | {}×15 |
| 205 | {}×9 |
| 206 | [10]×2; [20]×2; [30]×2; [40]×2; [50]×3; [60]×3 |
| 207 | {}×2 |
| 209 | {}×8 |
| 213 | {}×9 |
| 215 | [1]×2; [3]×2; [6]×2; [12]×3 |
| 216 | [1]×3; [3]×3 |
| 217 | [0,5]×1; [0,10]×1; [0,15]×1; [0,20]×1 |
| 301 | [5]×15 |
| 350 | [2]×3; [4]×6 |
| 401 | [1010613]×1; [1010710]×1; [1010805]×1; [1010811]×1; [1010912]×1; [1011019]×1; [1011119]×1; [1011215]×1; [1011315]×1; [1011416]×1; [1011529]×1; [1030107]×1; [1030206]×1; [1030306]×1; [1030412]×1; [1030508]×1 |
| 405 | [2011]×1; [2012]×2; [2013]×1; [2014]×1; [2015]×2; [2016]×1; [2011,2012,2013,2014,2015,2016]×3; [202]×3; [203]×1; [204]×1; [205]×6; [402]×1 |
| 406 | [0]×2 |
| 424 | [1]×1; [5]×1; [13]×1; [15]×1; [18]×1; [20]×1 |
| 425 | {}×11 |
| 440 | [0]×2 |
| 442 | [4010101,4010010]×1; [4010103,4010030]×1; [4010104,4010035]×1; [4010104,4010040]×1; [4010105,4010045]×1; [4010105,4010050]×1; [4010106,4010055]×1; [4010106,4010060]×1; [4010107,4010065]×1; [4010107,4010070]×1; [4010108,4010075]×1; [4010108,4010080]×1; [4010109,4010085]×1; [4010109,4010090]×1; [4010110,4010100]×1; [4010111,4010110]×1; [4010112,4010120]×1; [4010113,4010130]×1; [4010114,4010140]×1; [4010115,4010150]×1; [4010116,4010160]×1; [4010117,4010170]×1; [4010118,4010180]×1; [4010119,4010190]×1; [4010120,4010200]×1 |
| 454 | [0,0,1]×1; [0,0,2]×1; [0,1,2]×1; [0,2,2]×1; [0,3,2]×1; [0,4,2]×1; [0,5,2]×1; [0,6,2]×1; [0,7,2]×1; [0,8,2]×1; [0,9,2]×1; [0,10,2]×1; [0,11,2]×1; [0,12,2]×1; [0,13,2]×1; [1,1,0]×1; [1,2,0]×1; [1,4,0]×1; [1,6,0]×1; [1,8,0]×1; [1,10,0]×1; [1,13,0]×1; [1,16,0]×1; [1,19,0]×1; [1,20,0]×1 |
| 463 | {}×10; [0]×3 |
| 472 | [0,0,2]×1; [0,1,3]×1; [0,2,3]×2; [0,3,5]×2; [0,4,5]×2; [1,101,4]×2; [1,102,4]×3 |
| 473 | [0,6]×1 |
| 481 | [0]×1 |
| 495 | [1]×1; [2]×1; [3]×1; [4]×1; [5]×1; [6]×1; [7]×1; [8]×1 |
| 500 | [6,0]×3 |
| 600 | [0,0]×1 |
| 700 | [0]×1 |
| 902 | {}×5 |
| 903 | [0]×1 |

## 可立即实现：本地已有明确 accepted producer，现代行尚未桥接

以下均是明示的成功 transaction/preview 事实，不从余额、库存或普通 query 推断累计进度。

1. **c700 抽卡**：任务 160158、参数 [0]、need 10。h08_draw_queries 的 draw_execute preview 含实际抽卡行和 grants；draw_confirm 只确认 pending。TaskProjector.observe_transaction 对 draw_execute 的现有特例仅同步英雄 shadow 后返回 []，没有 c700 增量（v5_server/business/h08_draw_queries.py:19-22,303-313,357-405；h07_task_rewards.py:2597-2630）。只在成功 draw_execute 后按真实抽卡行数计数。该模块标记 NO_TASK_EFFECT；不能把 draw_up_select、draw_new_tag_read 或打开抽卡页算成抽卡。

2. **c600 商店购买**：任务 160146、参数 [0,0]、need 1。实际 accepted producer 有 configured_shop_purchase、daily_shop_buy/daily_shop_assets_buy、station/general/fixed shop purchase。configured_shop 和 daily_shop 模块标记 NO_TASK_EFFECT（configured_shop 还标记 REPLAY_TASK_STATE）；其旧 task_progress 只回旧 task ID 6005，不能代表现代 c600 已更新。TaskProjector 既有 shop 分支也只改旧行（h08_configured_shop.py:17-22,929-934,1028；h08_daily_shop.py:19-24,506-515,601-606；h07_task_rewards.py:2673-2724）。应挂在成功购买；排除 refresh、read mark、query 和购买资格。

3. **c112 档案送礼**：任务 160159、参数 [0]、need 1。accepted favor_gift 会更新规范 archive 的 gift_list 和 exp（h07_role_transactions.py:977-985,1398-1425,1455-1466；h07_favor_gifts.py:188-242）。冻结 APC achievement_service.py:850-900 的 c112 reconciliation 按拥有档案的 gift_list 数量计。可从成功 gift transaction 或可信 gift_list lower bound 接入；当前 TaskProjector 尚未消费这个现代条件。

4. **c301 / c481 五星刻印获得**：c301 参数 [5] 共 15 行，need 1/3/6/12/20/25/30/35/40/50/60/70/80/90/100；c481 参数 [0] 一行，need 1。h08_equip_battles.preview 提供真实新获装备与奖励，可按 reward prefab 星级统计本次获得；stage 202 可精确支持 c481（h08_equip_battles.py:17-18,342-349,405-517；h08_equip_battle_rules.py:12-58 STAGES）。这是一个现成 grant source；c301 的其它 grant 来源还须覆盖。持有数量不是累计获取次数。item-use 等 NO_TASK_EFFECT 模块仍可产生真实物品奖励，但当前没有通用 modern c301 grant event。

5. **c405 本地已有副本章节**：候选共 23 行；本地 stage catalog 精确覆盖章节 2011–2016、202、203、204。resource/equip battle 和 sweep、joint rotation 均有 accepted preview/settlement 的 exact stage/chapter 和 clear count；目前各 task_progress 仅映射旧任务，modern c405 未接（h08_resource_battle_rules.py:10-1837 STAGES.chapter_id（含 2011–2016、203、204）；h08_resource_battles.py:15-17,125-132,195-253；h08_equip_battle_rules.py:12-58 STAGES；h08_equip_battles.py:17-18,342-349,381-517；h08_joint_rotation.py:16-21,224-231,346-377）。[205] 介质攫取 6 行、[402] 基础教学 1 行不在这些 stage catalog，需转其它玩法 producer。

6. **c9 观测站派遣**：任务 160145、need 1。AdminCatExplore 原始资源在 h07_station_rules；本地 h07_station 有 accepted station_dispatch transaction，task_progress 已把它映射旧任务 6014，不代表现代 c9 已桥接（h07_station.py:10-28,79-110,133-140）。按成功 dispatch 计数；不等派遣完成，也不从计时/query 补进度。h07_station 当前未标记 NO_TASK_EFFECT。

7. **c118 首页看板角色选择**：任务 160199、need 1。32016 已有 accepted handler，校验拥有角色后写入 settings.poster；settings store 持久化该选择（h07_account_snapshot.py:2211,2678-2687；h07_settings_store.py:2079-2088）。现代任务桥接未接。poster 当前值只能证明当前看板角色，不能证明任务激活后发生过一次切换；优先观察成功的 32016 action，stock 不能替代事件。

## 需要接入其它业务 producer

| 条件 | 当前任务行 | 真实 producer 与缺口 |
|---|---|---|
| 405 | 23 行；[205]×6、[402]×1 尚无本地上述 stage catalog 映射 | 需确认介质攫取与基础教学各自 accepted clear/source；不能把章节 2011–2016/202/203/204 的 clear 归入这些参数。 |
| 406 | 160160 need 2，160225 need 6，参数 [0] | 原始任务 desc 是完成角色教学关卡。冻结 APC task_listener.on_monster_kill 的 condition406 按 race 击杀计数，语义与教学关卡冲突，不能复用。h08_hero_trial 有 accepted first-clear，但目前仅捕获 4031170 一个教学 stage；需补全与现代两行相符的教程关卡集合与计数映射（qa/upstream-20261109/v5_server/task_listener.py:515-521；h08_hero_trial.py:14-31,109-150）。 |
| 440 / 442 | 历战轮回任意关卡 2 行；指定层 25 行，参数 [轮回 ID, stage/layer ID] | h08_weekly_modes.settle 有本地周常模式结算；需从成功 mythic-normal battle 的 exact stage clear 对照 442 原始参数。当前 TaskProjector 无 c440/c442 现代事件；难度选择、可进入层和 44009 query 不能证明通关（h08_weekly_modes.py:628-783）。 |
| 454 | 黑区净化 25 行，参数 [0,difficulty,2] 或 [1,怨念等级,0] | 本地 weekly modes 有 black-zone battle/result；需把 accepted win 的实际 difficulty/Ω层映射到三元参数。开放层或选择难度不证明通关。 |
| 463 | 13 行，10 行参数 {}、3 行参数 [0]；need 4/5/6/8/10/12/14/16/18/20 与 1/2/3 | Warchess 已有本地 accepted producer 和 canonical chapter exploration progress：h09_warchess.task_lower_bounds_from_provider 计算探索进度并按 condition 463 统计达成章节。现代 TaskProjector 的 observe_warchess_transition 当前只投影旧任务 IDs 40300/40306/40317/40401/40500，不含 modern 172132/172133/172186–172193/160184/160197/160211；需要把现代行加入有限的 transition projection，不是另找玩法 producer（h09_warchess.py:103-137；h07_task_rewards.py:2959-2980,3416-3454）。 |
| 472 | 13 行，参数 [0,tier,difficulty] 或 [1,101/102,4] | 本地 weekly mode 有 dream reconstruction/normal result；需以 accepted win 的实际难度/层级精确匹配。APC 旧 c472 handler 用于 black-zone（achievement_service.py:1233-1244），与现代行语义不同，不能照搬。 |
| 473 | 160195 参数 [0,6] need 1 | 本地 dream reward claim transaction 存在（h08_weekly_modes.py:203-220；h08_weekly_mode_rules.py:339-364），但现代 c473 claim event 未接。只有成功领取计数；达成/展示 6 星不等于领取。 |
| 902 | 联合攻坚 Boss 奖励领取 5 行，need 1–5 | h08_joint_rotation 是联合特勤/轮换副本，不是任务描述里的联合攻坚 Boss reward claim。需找到 accepted boss reward claim 业务 transaction；击杀或战斗胜利不能替代。当前未找到本地 guild-boss reward service。 |
| 903 | 160198 参数 [0] need 1 | 需要 guild join/create accepted producer。当前 business 目录没有 guild membership transaction；冻结 APC 登录策略/登录数据明确禁用公会体系（qa/upstream-20261109/v5_server/generator.py:1630-1640；new_player_login_policy.py:41-44）。普通公会 query/空 payload 不能证明已加入。 |

## 缺少可用事实或需语义证据

- **c116 160186：条件语义未证实，暂不映射任何 read event。** 新手行原始 desc 是心链剧情，但目前没有 native condition 规则证明它等价于普通 14102 ReadHeartLink。客户端静态证据区分 HeroAction proto68 ReadHeartLink→14102 text_list 与 proto66 ReadStory→14104 video_list；两条是不同动作（qa/h07/newbie-user-actions-static-20261116）。本地 archive_text_reads 虽有持久 read slots（h07_settings_store.py:510,2079+；h07_archive_texts.py:1-10,96-126），在 condition 对应关系确认前不能作为 c116 stock，也不能把普通 heart_chain 文本、剧情视频、super-heart view 或 reward claim 推测成任务进度。等待原始剧情条件专项核对。
- **c495**：当前任务描述为迭代校验回归测试 α 难度 1–8 及以上（8 行），需要 exact accepted mode clear 与难度。冻结 APC achievement_service.py:1210-1225 的 c495 是旧 matrix stage-pass 难度事件，不能证明现代行语义；本地尚未找到与这些行绑定的 clear producer。不得用旧成就进度、模式开放或其它模式 clear 填充。
- **c109/c112 事件边界**：c109 stock 已按 owned archive 与 archive.exp 接入；不读 hero.trust.level。c112 的 favor_gift 业务 preview 与 gift_list 可用，但 modern c112 事务桥接尚未接入（h09_newbie_v3_facts.py:18-23,264-286；h07_role_transactions.py:977-985,1398-1425,1455-1466）。
- **114/115/116 的可持久事实边界**：114/115 的明示 owned-role-check action 会以 newbie_task_observation role transaction 进入 replay；这不是 current stock，普通页面 query 不可计数。c116 虽有 text-read slots 的持久化，但 condition 语义尚未证明，暂不可把该字段计作 stock。
- **118 的状态边界**：settings.poster 是真实持久的当前选择；它不是“任务开始后切换过”的累计事件。以 32016 accepted action 接桥，不从当前 poster 值单独推断已做过任务动作。

## NO_TASK_EFFECT 与 query 边界

NO_TASK_EFFECT 标记表达通用旧任务投影不会自动产出现代 condition 事件，不表示业务 transaction 不真实。TaskProjector 在特定模块上有显式 replay/legacy 支持，但不能因此把旧 task_progress 当现代进度。

- h08_configured_shop 标记 NO_TASK_EFFECT 和 REPLAY_TASK_STATE；h08_daily_shop 标记 NO_TASK_EFFECT。accepted purchase 是 c600 真实 producer，但当前回调只服务旧 6005 或不产生现代行；需在 purchase commit 上显式加 c600（h08_configured_shop.py:17-22,929-934；h08_daily_shop.py:19-24,506-515）。
- h08_draw_queries 标记 NO_TASK_EFFECT；TaskProjector 对 draw_execute 有单独 shadow-sync 分支后 return []，不产生 c700。只消费该成功 transaction 的实际 draw rows；confirm、pool selection、new-tag read 和 query 都不能算抽卡（h08_draw_queries.py:19-22,303-313,357-405；h07_task_rewards.py:2616-2630）。
- AdminCatExplore 静态资源由 h07_station_rules 引用；本地 accepted dispatch 在 h07_station，task_progress 只回旧 6014。该 module 当前未标 NO_TASK_EFFECT；它可作为 c9 transaction producer，但旧回调不表示现代 c9 已接。station_finish 的旧 100016 奖励数也不是派遣次数（h07_station.py:10-28,133-140）。
- query、页面预取、read mark、余额和当前持有量分别只说明可见状态，不能证明累计购买、抽取、获得或用户动作次数。只用原 preview/commit 明确接受的 action 与因果 before/after；任何历史扫描均不用于猜测进度。

## 支出、装备与旧任务映射的边界

- **c350 参数与阈值**：[4] 有 6 行，need 80/100/200/200/300/300（吨吨值/体力消耗）；[2] 有 3 行，need 20,000/20,000/70,000（艾因索菲币）。currency_cost_increments(costs) 消费已接受原 preview 的毛 costs，不用余额差或退款后净值（h09_newbie_v3_events.py:78-92）。成长 transaction 从 _observe_growth 走；其它 gear transaction 从 _observe_gear 走（h07_task_rewards.py:2972-2987,2991-3067）。
- **battle preview 的 stamina item 4**：resource battle/sweep 返回 {4: stage.cost * count}、refund 单独返回；equip battle/sweep 同样返回毛成本、refund 单独返回；mainline chapter battle 返回 {4: cost}、退款另列；joint battle/sweep 包装 resource preview 并透传 costs/refunds（h08_resource_battles.py:210-253；h08_equip_battles.py:405-517；h08_story_replay.py:606-692；h08_joint_rotation.py:346-377）。这些已接受 preview 可由 c350 gross-cost helper 计入；不得减去 level-up refund。hero_trial_first_clear 是零体力（h08_hero_trial.py:14-31,109-150）。周常模式不通过 item-4 规则推定消费。
- **装备条件行统计与 APC 对照**：c201 参数 {} 共 2 行，160180 need 1、110010 need 2；c204 参数 {} 共 15 行，need 1/2/3/6/9/12/20/25/30/35/40/50/65/80/100；c205 参数 {} 共 9 行，need 1/3/6/9/12/15/18/21/24（v5_server/business/h09_newbie_v3_tasks.py:16-22,168；h09_newbie_task_data.py:1952）。冻结 achievement_service 的 EQUIP_REFORGE listener 以 oper=enchant 在 roll 后发 c204，以 race_refresh 在 race roll 后发 c205；confirm 不产生 roll 事实（qa/upstream-20261109/v5_server/achievement_service.py:1565-1580；冻结 equip_service.py 的 _enchant/directional_enchant/refresh_race 在 preview 之后发事件，confirm_enchant/confirm_race 不发）。APC listener 未证明 c201 官方触发器；当前本地 equipment_increments 对已接受 equip_break/equip_one_key 取 now_break_level 实际差作为兼容补充。equip_enchant_roll/equip_directional 记 c204；race_roll 记 c205；confirm 不重复计数（h09_newbie_v3_events.py:33-45,94-127）。
- **c500 日常任务**：只在原任务 owner 成功 claim、type=6 时计 1。三行参数 [6,0]：110001 need5、110003/110006 need10。daily_claim_increments 位于成功 claim 路径；不能从完成未领、通行证领取或批量奖励 UI 推断（h09_newbie_v3_events.py:129-135；h07_task_rewards.py:3091-3176）。
- **已接 Polyhedron**：condition424 六行、425 十一行通过 observe_polyhedron_transition 的真实 transition proof 与 h09_polyhedron_task_rules.transition_progress 计算（h07_task_rewards.py:2879-；h09_polyhedron_task_rules.py:20-）。保持只对现存已分配行应用真实 transition proof，不从解锁表或战斗历史扫描补数。

## 下一批接入顺序

1. c700 draw_execute：真实抽卡行数已在 accepted preview；补现有 explicit branch 的 modern increment。
2. c600 configured/daily/station/general/fixed shop purchase：每笔成功购买精确计一次，排除 refresh/read/query。
3. c112 favor_gift：复用 accepted gift preview 与规范 gift_list；c109 archive EXP stock 已接。
4. c301/c481 equip battle/sweep：接新获奖励的 prefab 星级；继续覆盖 c301 的其它 grant producer。
5. c405 本地 catalog 对应章节：从 accepted settlement exact stage 增量更新；单独确认 [205]/[402]。
6. c118 的 32016 accepted poster selection：对现有持久 settings.poster 写一个有边界的 action observation；不要由当前值构造历史事件。
7. c463 把 modern row IDs 加入现有 Warchess transition projection；c406 先完成 tutorial stage mapping；weekly-mode c440/c442/c454/c472/c473 按各自 accepted result/claim 接。
8. c116 与 c495 暂停映射，直到 native task semantics / exact producer 证据到位；c902/c903 等 guild-boss/guild membership 业务 transaction。

本审计只修改此文档。未改业务代码、数据库或服务；未启动游戏或运行测试。