# 2026-11-14 继续实施记录（进行中）

用户已明确恢复 W01–W11 现有 Windows PC 单机任务，不再处于暂停状态。关键实现可用 ACP Gemini 4 Hydrogen（H）xhigh；不可用时经济型 Luna 路由，6.1 Terra 仅用于实机操作。可选产品线仍不包括在内。本记录是进行中续接，不能作为发布或原生验收结论。

## 本次已经接通

- 新 `h09_rogueteam_run_state` 保留旧 closed v1 reader；新 v2 仅保存当前配置局、最近报告及有限累计统计。一次明确变更才采用旧进度下界，登录/读取不写采用事件。
- `run_actions` 统一 start/settle/retire_legacy，88100 开局强制配置快照，四个精确 trial 不变永久拥有；零房间放弃得零分、无零数量 grant；单调 run ID 与带独立命名空间的永久键 `['rogueteam-run-v1', save_uuid, 100001, run_id]`。
- 意图保存真实 Tape；run 事件另绑定 after_sha256 / effects_sha256，修改仍在合法范围内的随机 slot 也不能通过原准备结果的重放。
- 严格 `active` admission：当前配置局、闭合字段、图/节点/待办/精确 team/最新 attempt；冷渲染只在副本剥离失主 attempt，不改计数、HP、pending 或永久状态，不擦除胜利事实。
- 77 个 native Rogue 任务规则纳入原 TaskProjector，type1006/1007 实际钱包奖励仍走原 task claim。fresh policy10 的运行时补零行，immutable seed / FRESH_INITIALIZATION pin 不变；旧缺失任务行不制造未领奖状态。17 个可信成就由原 achievement owner 更新；六个 300011 无 producer，继续不推断。
- `shared_progress` 是纯有限行更新函数，由两个现有 owner 复用；Runtime.prepare 在同一 CAS 中核对 role/task 两个真实 TaskProjector 的 77 个固定键，永久凭据另外重算本次真实任务/成就后态、钱包、资料和完整模式后态。不要仅比模式的计划 shadow。
- adapter 的真实 88100/88306 与 cold active 初始化已经接入，另补只读 88030 / 元数据 88316（后两者尚待补针对性验证）。fresh seed 无 88305/88309 时由 SQLite extra 通知呈现，不改 immutable seed。当前模块闭包 236；handler 从 266 到 268，再到加入 88030/88316 后 270，新增后续模块时须同步四处 closure。
- `receipt()` 实际 API 返回 family/input_sha256/result，摘要按现有 extractor 的 `{family,key,input,result}` 包络计算，不能只 hash input。已修并由冷重复结算覆盖。
- 机制候选耗尽：候选 min(3, unowned)，全持有时直接完成真实阈值房间、不额外 grant、不推断叠加/续期。普通 3 选旧行为保留。
- 战术 bag：六个真实 type5 ID、camp/bag/energy 一致，首次真实程序取得达到 native 六件阈值才激活；source_type3/is_new1 只是本地战术取得通知，绝非永久图鉴。原生 static template 已找到 SuitSkillGetID → camp/type5 item → GetTreasureAffix 的消费链，不把 tactic effect 伪塞入 88017。
- H 修复中继岛返图、静音、猪猪的临时 stage：复用有界 silenced_nodes 保存 original/effective stage，败北保留、胜利消费时还原，校验图副本恢复原值。Root 复跑 stage/active/run/mechanism 19 项通过。

## 已有实际验证

`test_h09_rogueteam_run_sql` 3 项通过，使用可丢弃 policy10 正常认证、真实 Codec/外层帧、原 SQLite writer：四 trial、四个零房间永久键、单调 run1..4、冷后重复只读，以及 body/frame/SQL 错误不写和再次正常提交。此证据不等于原生游戏。

冷路径不是零历史行读取：实际允许 1 条最新 login fact 和至多 2 条最新 role fact，均 limit1 / offset=head.count-1；禁止 HistoryView.__iter__ 和前缀 fingerprint。冷态 records_written=0，模式/钱包/双任务 owner/成就与热态一致。

其他阶段检查：旧外围相关 29、shared/task/pinball/poly 37、task rules/active/run 45、module+outside SQL 7 已通过，存在重复回归，数量不相加。最终全量相关测试需等本次新对接稳定后统一跑。`test_h07_task_rewards` 的运行时类型覆盖已经精确加入 20 个1006和57个1007，旧 FRESH_INITIALIZATION 计数原样保留。

## 当前在做与下一步

1. H ACP 会话 `68971fdd-5539-4089-b131-927e37a7889c`（agy/gemini-4-hydrogen/xhigh）在实现 `RunDecisions(Tape)` 的三个惰性能力：单 action step_gain、实际 threshold 候选、真实 post-mark/pre-effect 的 finish_intent。它独占 core/preparation/rules；root 不应同时写这些文件。前面泛读任务已收窄，stage 修复已由 root 验证；此轮可复用其相关上下文，完成后按用户要求关闭。
2. Luna `rogue_gold_facts14` 仅在 pool301/events 的真实正金币写入接 `run_facts.record_gold_gain` 并测 acquisition parser；root 新 `run_facts.py` 已写。`_intent_gold_gain` 是 isolated action candidate 的 transient 数值，实际 gain 记一次，strip 后才准入 DTO；绝不持久，初始100不计。root 等 H 结束后串行补 core 的约五处直接 attrs[6]+= 写入。它将解析真实88021 opt1（重获计次数），忽略88205/升阶，不把type5纳入永久 collection。与APC结算剩余金币统计的区别需明确记录。
3. Luna `rogue_presentation14` 仅写新 helper/test/doc：根据实际已发送的匹配模式帧与 header ACK 绑定 run/map/pending 展示代际，阻止迟到slot/空88306误作用下一窗口/下一局。root 需接 **OwnAccountConnection.response_sent**（真实 per-frame drain callback；不是仅测试用的 responses_sent）及 adapter.require_presented。只记录当前状态对应 body 字节相等的合适 presenter；query 重同步、永久重复报告可只读重发。
4. Luna `weekly_gap_inventory14` 只读盘点 W04 的笼统剩余项，输出 qa/resume-20261114/weekly-gap-inventory.{json,md}。前面的 wire/active/shared/runSQL 等 worker 已完成，无需复用不相关上下文。
5. root 下一主块是同一个 run_actions 调用的 scene dispatcher（新模块可，但不得另起 writer/数据库/状态引擎），接 node/event/claim/recruit/shop/reroll/floor/plot 及 type78 battle bridge。H 的 RunDecisions 在真实边界取随机域，不通过重复预演整个操作猜随机；现有 `configured_followup_reward_domain` 可复用其共享 claim prefix。
6. 两个已明确的后续纯核心缺口：shop pool 耗尽（当前要求固定4/8个未拥有 offers，需合法短货架/空位并保留原index）；37根事件运行时不重复分配（初始per-floor参数与实际runtime全池必须分开验证，并按当前节点登记 actual assigned root，不能只靠全局 entered_events 给跨节点原param放行）。当前H stage修复仍保留初始 per-floor 参数，不可误说37运行池已完成。
7. frozen APC 的 replace/discard **consumer/owner** 在 rogueteam_transition.py，先前“函数不存在”的疑点已纠正；但尚无可信 event_type9/10 producer，不能只为了命令表数量注册一个假成功入口或凭空编窗口。详情看新 wire inventory 报告。

只读证据新包：`qa/resume-20261114/rogue-wire-inventory.{json,md}`；17 requests / 13 nested / 23 response shapes，源定位与局限完整。调查时 min3 机制已经由本次 worker 实现，不能把实时源码变化当旧 audit 错误。

## 不能越过的边界

本次未启动正式服务或游戏客户端，未切换/改写正式档、未暂存/提交。旧基线仍只是上次核实的 r677 / 194 receipts，最终需重新备份最新正式档，不能拿旧 QA 副本覆盖用户新进度。生产规则兼容边仍为空，最终 bundle / factories / data-only restore / full native / formal cutover 均未完成。

完整 Warchess、其他小游戏、W04/W09/W11 剩余项沿用 ledger；只完成本记录的 Rogue 基础并不等于 W01–W11 全部完成。用户负责战斗胜利；6.1 Terra 只准备、非战斗操作、观察结算/冷态，使用已授权的游戏协议提示和首次中央圈 QTE。

## 后续进行中增补（同日，未发布）

- H 的 RunDecisions 三能力实现已交付；root 自跑 deferred/stage/run/facts25通过，原H相关91通过仅作其focused报告，旧ACP会话已关闭。
- root 串行补 core 五个实际金币写入记录钩子。新增 battle_actions 把实际 report→胜利→完整 pending drops/final finish 放在一次意图内，loss/quit保留实际HP、80=0和88最大；显式新bid可替换冷后orphan attempt，冷读取仍只剥渲染副本。
- presentation helper 接实际 OwnAccountConnection.response_sent 成功回调与 adapter gate；不相关command先白名单早退，避免其他业务/初始化每帧完整校验Rogue。v2无active start明确豁免（固定协议无nonce），recent重复报告只读豁免；不声称解决同形迟到start。root实际SQL drain/拒绝/88030重同步/88316元数据/冷持久测试通过，原3个runSQL通过；合并后的runSQL4+window7+battle_actions3共14通过。
- 新 window_actions 已接 claim/reroll/floor/plot，严格真实候选ID或合法1-based索引、10399/1310017真实followup domain与tier限制。Luna focused28通过，root与player/mode_report/closure合计44通过（重复回归不相加）。
- root 新 room_actions 纯facade，已接节点/事件/招募/商店入口。普通battle节点已由实际run intent测试通过；choice37、shop耗尽/restock、>5招募候选等依赖下面核心收敛，尚不能视为完整运行玩法通过。
- 新 player helper由Luna交付四trial/混编/normal真实装备/真实combo芯片校验，focused32通过；root改为只构造选中1..3行的最小临时loadout校验view，免复制全部永久hero provider，复跑其5测试通过，无永久ownership授予。
- 新 type78 bridge（h09_rogueteam_battle）已接原BattleSessions、TCP54030/54032与UDP132 ModeReport。dest是node_id，stage是当前node.param，activity_id仅0；不能凭ACTIVITY_ID1100常量接受未证实caller。field9 resurrect_times按冻结APC parser补入ModeReport，opt-in parser独立测试通过，其他PrologueReport保留旧行为。
- 当前四处source closure已同步 **243 modules / 279 handlers**。新增9个p88入口：88004/88008/88024/88102/88200/88202/88218/88222/88224。Rogue模式有界成功批次预算32，其他业务仍8（既有draw32）。未上线/正式切换。

正在运行：

1. 新H ACP `cc248b54-09af-498c-b125-369c3074ad30`（agy/gemini-4-hydrogen/xhigh）仍独占core/events/preparation/rules及新event_assignment test/doc。它新核实APC并不是“首次总在全37重抽”：**cur未使用保留且0draw，cur已使用才抽未用37，全部耗尽再回退全池**。root已明确采纳该证据修订，提供 prepare_choice_event_assignment(state,target,tape)->int、assign_choice_event(state,target,event_id)->candidate 的稳定接口；same binding幂等，错绑拒绝。仍需等实际实现、review和focused测试，不要把分析回复当实现完成。
2. Luna rogue_battle_sql14只新增实际认证/Codec/SQLite/受owner-bid-peer约束UDP的自然start→node→战斗→claim→partial报告测试和契约。不得绕过业务失败人工种mode；遇bug报root。当前未交付结果。
3. Luna dream_normal_catalog14只新增普通Dream3/4的静态目录数据/test/doc：两个area、12group、60stage及原始stars/drops，root后续接W04自然业务。当前未交付结果。

下一核心工作（H释放core后串行）：

- shop类域耗尽：原slot identity保留，合法0空位只在同类未拥有域不足时出现；wire省略0而不重编号；1310004使用真实post-acquisition域惰性restock，不能before猜域。
- configured primary count0但仍有deferred reward时，_bind_configured_primary_or_deferred需要真实边界惰性deferred_head_choices；root battle_actions目前未处理这个少见耗尽分支，不能宣称满包长局完整通过。
- 招募按冻结APC允许actual全部永久owned候选，而当前core最多5。不要随意随机缩成5冒充APC。需串行扩展固定客户端有界候选并处理实际APC空88102跳过（现core拒绝empty）；已有无可招募时不显示500101的本地规则明确记录。
- 完成完整Rogue scene真实SQL/全部pure相关回归，再更新production定向规则迁移、bundle/factories/data-only/latest formal copy和统一native。正式档仍未改。

W04只读库存已收敛为普通Dream3/4真实缺口（qa/resume-20261114/weekly-gap-inventory）。冻结APC：type10+当前group的唯一dest身份，成功clear才加use_times，日05:00归零、未发现服务端次数上限；五stage后端不检查前序；60stage的三条件均[[8],[1,1],[4,180]]；切3/4保留group进度/共享star领奖史/use_times。上游成功路径把progress dict存入star_list而claim按bit==1统计，存在内部矛盾；应按固定客户端wire和明确条件闭合，不能照抄这个bug或人工seed通过充自然路线证据。

## 本段续接更新（以下覆盖上面的“正在做”状态，仍进行中）

- 两个旧 H 会话均已结束并关闭。RunDecisions、37 根事件按节点绑定、耗尽商店/真实 post-acquisition restock、primary 空时 deferred reward、1024 招募候选/显式空招募都已实现并接 facade。APC 实际事件分配是 cur 未使用则保留且零抽；使用过才抽全37未用，耗尽回退。root 修复旧 presentation/configured reward 非法 fixture 后50项通过。
- root 的 `test_h09_rogueteam_run_path` 四条完整纯 route（ending1/2/3/6）通过；每次 action 都实际 prepare+Tape冷重放，未手工写运行进度。`test_h09_rogueteam_battle_sql` 五项也已纳入 root 49模块合并回归，311项共131s：业务断言通过，仅两项历史 runtime source hash 校验失败。已修为区分历史提取时的 h07_task_rewards/h08_achievement 哈希与后续接入代码；原证据 hash 与静态数据均不改，native/冻结文件继续逐一校验；其后 task_data+schema+closure共49项通过。
- 真实14014培养暴露 h07_task_rewards.project_task_state 缺省 checkpoint 时重放seed的旁路；已自动使用绑定的 SQLite task checkpoint，旧非运行时历史 reader保留。71项相关回归及实际材料扣减/冷后战斗人物状态通过。没有接受“result0或2”这种弱化。
- 最新正式档只读备份在 `qa/resume-20261114/formal-latest-20261114T100147150443Z/save.sqlite3`，manifest同目录。仍 r677/194 receipts，源SHA878785da971c3708ba61d6453adfbd0644dde9f6fbfc0be79fdb4545a47142f9，backupSHA d610173913af895f6f57144203e3af4f02cc55ca2ade4f0e8eca89547be8517c。未改正式档/配置，未启动服务游戏。最终切换前须再次核对最新进度。
- 普通Dream3/4 新静态目录已完成（12group/60stage）。root已接自然45202、45001、type10原BattleSessions/真实54030+UDP132+54032、45004星奖、45006单组重置；纯 reducer 由新H实现。保留APC跨area共享star领奖、每日05次数、周四05换期，采用actual3bits与54033 progress分离修复上游冲突，不默认全3星。
- Dream专用持久字段是既有 WeeklyProjector 的 `_dream_normal_state`，没有混塞进 Mythic `_normal_state` 或其他字典。Luna新增schema4，冻结v3原hash312c118c…，v1/v2/v3完全保留，v4hash **be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d**。17编解码检查通过；production rules兼容边仍为空，尚未做最终定向迁移。
- root接默认空45201时一度让legacy golden与SQL冷报文不一致，已修为两读取路径均呈现同一菜单，immutable seed不改，严格migration比较未放宽。旧weekly/101/normal Mythic/period14项复跑通过，weekly+catalog+codec49项通过，Rogue bounded cold专项1项也通过。weekly实际人物/装备/等级使用当前projection，仅entry时额外render装备依赖，不使每次菜单都全量render装备。
- 当前源码闭包 **245 modules / 281 handlers**，四处列表及controller断言已同步。不可沿用上一段243/279或老正式207/265作新bundle计数。

当前活跃：

1. H `623487ba-4a1c-497a-a480-9e336fdfa250` (agy/gemini-4-hydrogen/xhigh) 只拥有新dream_normal_rules/test/doc，首次15项通过。root复核发现它错误添加前序关卡限制（与明确dispatch不符），已要求相关返工：只验证当前group唯一dest，允许任意阶段/重打并覆盖本关实际bits；补直接第五关与重打降星；RULES_DOCUMENT改显式完整政策dict并canonicalhash。此项必须review其真正实现后才接收，结束后关闭。
2. Luna `rogue_full_scene_sql14` 新sceneSQL测试/契约，实际认证/Codec/SQLite/UDP的ending1、relay ending6及shop+choice+rest partial；composition不能直接顶层import TestCase防止重复收集。最初受上面的migration mismatch阻塞，现在修后复跑，尚未交付通过结果。
3. Luna `dream_normal_sql14` 新自然Dream SQL测试/契约，只写新文件；不得种mode/45001/45201/星/钱包或mock player，root负责业务bug。覆盖自然新档入口、两area和101/102切换、actual星/领奖/冷重复、reset、日周/rollback/stale report和atomic faults，仍在写/跑。
4. Luna `pc_remaining_inventory14` 只读盘点Warchess26actions/globals、16小游戏/任务生命周期及1132309缺证，唯一输出忽略QA报告。root待报告再定下一实现批。

下一步继续普通Dream与完整Rogue SQL失败修复、收据/旧档/schema/实际diff验收，之后推进其余可实施PC核心；并非暂停或完成。Warchess/其他玩法生命周期、W09自然路线、最终bundle/factories/data-only/最新正式副本/统一实机/正式切换仍未完成。用户负责战斗胜利，实机操作仍只分配6.1Terra。

随后H返工已实际验收并关闭：移除前序关卡与已完成禁止重打限制；新增直接第五关/第五后第一/同关降星覆盖且其他关不变，RULES_DOCUMENT完整canonical政策绑定。root的catalog+reducer+schema+taskdata+closure共69项通过（H纯catalog/reducer20项包含在内，不相加）。H会话623487ba…已关闭，不再活跃。现仅三名Luna执行新Rogue sceneSQL、Dream SQL、剩余PC库存。root补45204未选择状态拒绝，旧weekly/period/101/mythic14项通过；新普通Dream只在SQLite受理。root未改任何正式配置/档或执行提交。

## 19:34 更新（继续工作；此段覆盖上面的活跃会话）

- Rogue sceneSQL三项已完成，215.958s：真实认证/Codec/SQLite/owner-bid-peer UDP synthetic routes ending1、relay ending6、shop→37-choice→rest空招募→partial。root审读测试/契约，确认未种进度/资产，actual tactics≥6 programs、dual77任务、23成就、钱包/typed receipt与冷关键点一致。当前49模块311项扫155.077s仅2项旧期望失败（schema3常量与fresh首登receipt数）；root已改当前版本断言、精确验证新增Dream period receipt/actual_login两family，复跑6项8.593s通过。不是新的业务失败。
- 普通Dream3/4自然SQL：worker3项45.008s通过，root独立3项45.991s通过。真实45110/14014训练消耗40102、type10当前人物/冷载荷、actual bits与progress分离、reset/claim/跨area防重、101/102切换、日周/clock rollback fail-closed、旧周战报拒绝及body/frame/SQL零写均覆盖。root修新生成group的静态allowed_targets，及domain InitializationError映射为业务拒绝；已合并重复except，不能退回仅weekly-mode前缀而遗漏dream-normal。
- 新H `f4e1c36e-9279-4919-919e-42d8eb97f592` 的Warchess CHECK/clear/stop/animation子批已交付并关闭。type10要求explicit executing coord匹配ANY配置格且所有格实际overlay.tag非0，status/rotation/tag0不算；pending真实完成后才检查。12001/12002/15002只清globals；13005停后续移动并继续本queue；16007仅原生动画的server持久无副作用（仍计event counter）。规则SHA d1bde0d6417c1e591762c34afdc2c70e9dcb76f81789a68912f784bdf3836b57；SEED hash原样。root更新旧拒绝测试以区分15张仍受5/6/7/9阻挡的地图，42项2.790s通过；原真实SQLite Warchess battle2项87.942s亦通过（synthetic）。剩21动作、5/6/7/9、secondary、船炮/多队/石块仍未实现。5张CHECK图入图不代表整图通关。
- 只读剩余库存已完成 `qa/resume-20261114/remaining-pc-core-inventory.{json,md}`：15family来自19Activity IDs、24284x合并以及PvP父子合并。Music/Pinball已接，其余12个单机family（Ash partial在内）仍需完整业务；PvP按已授权政策关闭。Poly/Rogue/Warchess另算，不把“16”混成统一计数。1132309仍缺自然可达/空队伍payload/接受证据。

### 当前活跃

1. H `9424cf7f-471e-4eb5-bfb4-d423a9e88d9a`（agy/gemini-4-hydrogen/xhigh）只新增 `h09_ash.py`、`test_h09_ash.py`、`ash-run-contract-20261114.md` 纯current-state Ash reducer，尚在实现。root已给exact state/API：version/save_id/revision/last_time/next_attempt/pending/stages/notices/origin/recent_report；begin唯一标准614201、actual13stage/前驱/技能，settle actual enemy*100的本局与max分离、12正片首通film总100与永久索引防重、missing_legacy来源首奖未知不发、captured已有clear不发、read_notice阈值30/60幂等；不得动DB/runtime/schema/其他文件。后续root负责原writer/Projector/points/tasks/battle/receipts与schema5，尚未注册Ash。
2. Luna `newbie_catalog14` 只新增纯 `h09_newbie_task_data.py`/test/doc，原始AssignmentCfg+2静态解析成功，跨表重复ID0，759行分别type4=91/601=133/602=205/603=91/604=67/605=76/606=81/10=15。目前在核Noob数据入口和生成数据，未交付最终测试结果；不要假定已完成。
3. Luna `ash_catalog14` 已完成并结束：`h09_ash_data.py` + test/doc，root独跑7项1.684s通过。接口CONTRACT、TASKS、RESIDENT_TASK_IDS(4)、LIMITED_TASK_IDS(24)、TRIAL_DATA、SOURCE_PINS、REAL_TO_LOGICAL/REAL_STAGE_IDS；DATA_SHA 571373388633aacd2c2d01bdd6ab9f3f4f9d731457c33c323469e910c31298a7。当前native614201/Hero6142+GameLevelSetting row1 hero_lv_exp_sum/weapon_lv_exp_sum0闭包，能Codec54003编码；不是永久英雄。运行无QA读取。合同与native源均保留pin，旧APC缺失路径只作为historical source，未假称当前Alpha同快照。

### 新手原始事实（避免再次混淆）

root直接静态解析 `qa/h07/current-assets-20261017-m/NoobVersionCfg.lua.bytes`：v1=type4/sign15/advanced602 level60/无pt奖励，v2=601/sign14/602，v3=603/sign14/604,605,606 levels41,60,80。当前h09_newbie_sign和fresh immutable policy10明确v1。APC new_player_cfg.noob.id=3，ensure_tasks删除4是其v3实验政策，不能全局套到当前v1；同样不能把phase索引存在视为所有版本都应seed。

Luna的当前固定bundle trace进一步证明：ActivityNewbieAction Bind59001→ActivityNewbieData.InitData将versionID_设常量1；ActivityNoobAction Bind59011→ActivityNoobData.InitData读version_id；ActivityNewbieTools.GetCurData先取open的NoobData，否则取NewbieData。schema59001无版本，59011有required version_id/max_phase、completed_time/got_pt_id_list。旧签到59002与现代59012不能作为两个独立账户奖励发两次。当前本地不播59011，APC播v3；没有本地v1→59011 caller，不能声称已验证这条切换。

fresh59001由minimum生成，只有newbie_sign补0，trigger_time没有初始化；现有59004要求positive trigger和60days，故新号课程/等级奖励window是实际待补点。root拟从持久TaskProjector.anchor（真实首次观察登录）取得激活下界，以显式owner/实际维护事实提交，不在read里写。具体legacy-v1 phase与producer仍等catalog事实后决定；不覆盖现代继承版本或迁移已有奖励。

截至本段：仍schema4、245module/281handler；新Ash与Noob纯数据/engine尚未注册，不能加到交付计数。正式规则edge为空，正式档未切换；最新只读备份仍是18:01的r677快照，不应假称用户此后绝无新进度。最终frozen bundle/factories/data-only/最新正式副本/统一native仍待做，用户战斗/6.1Terra非战斗规则照旧。

## 21:05 后续更新（进行中，覆盖此前当前状态）

- Ash H `9424cf7f-471e-4eb5-bfb4-d423a9e88d9a` 已交付纯 engine 和原角色事务可用 Projector，root 审读并运行检查后已关闭。纯 engine 处理12正片共100胶卷、实际花絮分/历史max、captured与missing_legacy保守首奖，Projector持久恰好7字段，context冻结当时12键receipt列表，冷重放不依赖未来index。没有引入第二写库。
- root 新增 `h09_ash_adapter.py` / `h09_ash_battle.py` / `h09_ash_receipts.py` 并接原 gear/role/Task 两owner/runtime proof、BattleSessions type89/ModeReport、12120、初始化与source closure。原point owner新增按activity选60201及`observe_ash_balance`（Luna17checks），不能last-wins覆盖其他活动；root登录只替换Ash的60201，其余完整保留。首通永久键 `['ash-first-v1',save_uuid,logical_stage]`，强校验实际钱包、after point及两个task owner；root限定mode replay只render相关providers，不回放全史。
- 新 `h09_ash_shared_progress.py`（Luna13checks）只计算28任务：4常驻按actuallevel>=30、24限时只在真实parent3610001窗口内，先18基础再6meta。root接原task claim与可见性、有限原生profile奖励7023/2200017/2931、实际全局12119合并。未为了验收开放历史限时活动，也未增加永久trial614201。
- schema5新增Ash Projector，完整冻结schema4 hash **be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d**。current5 hash **e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c**；v1/v2/v3/v4精确pair reader保留，旧header不接受Ash。root64项pure/data/projector/point/task/codec检查4.630s通过；原fresh认证SQL初始化1项7.454s通过。41旧checkpoint/task/fresh/music/newbie-catalog检查11.757s通过。测试互相重叠，不相加成总数。
- 新手catalog已完成并通过9项：759完整native任务行/3版本，DATA_SHA **cf08c468199674802c1b92aaad956d51ebf9166c2e07f961dbe8ffb91645056f**。接口 `TASKS` 是有序tuple，必须用 `get_task(id)` / `get_tasks_for_type(type)`，不是int→row字典。v1 type4缺的10项全condition500，奖励包含11039碎片及最后3001贴纸；不能仅加whitelist而遗漏正确grant类型。legacy IsFinishAllActivity 实际 `is_completed > 1`，不能写成>=1；Lua0 truthy，缺省trigger才falsy。现代v3 phase配置与Assignment.phase不是同一轴。
- root设计activation仅来自真实已持久Task.anchor，不新增另一计数。已开始在runtime.base_state/prepare_login接 `_apply_newbie_activation`，只对verifiedpolicy10的59001缺省/0触发时间派生原anchor并借原_GrantedProvider持久；非fresh/已有positive期限/毕业状态不重开。H的helper尚未落盘，**此刻SQL测试可能暂时遇ModuleNotFoundError h09_newbie_lifecycle**，不要补假stub或弱化断言。源闭包四处已加入newbie data+helper，待H完成后最终应 **254 modules /282 handlers**（之前252是Ash完成、新手helper加入前）。controller当前断言也改254。

当前活跃：

1. H `cfd881b4-0641-4546-89dc-de2d88939667`，agy/gemini-4-hydrogen/xhigh，只新建 `h09_newbie_lifecycle.py`/test/doc，并小改`h08_newbie_level_rewards.py`的preview provider来源与规则文档。接口 `activation_overlay(provider,anchor,*,fresh=False)`；level owner应先用自身`_merge(dict(values),detached=True)`合并当前完整59001，再qualify，保留自己的received_levels与别的owner新trigger/sign/paid字段。禁止改runtime/schema/seed/其它业务；完成后root独立验收再关闭。get cursor240。root用functions store `newbie_h` / `newbie_h_cursor`保存id/cursor；不要原样text structuredContent/events（巨大），只输出status/cursor/最后agent_message。
2. Luna `/root/ash_sql14`，只新建自然 `test_h09_ash_sql.py` / contract。已读代码，正写3场景：自然12正片→花絮实际分/film100/永久12键/cold/pointclaim/notice，非法entry/peer/bid/冷orphan，body/frame/SQL原子失败。不要seed状态或资产，不直调engine冒充RPC。root需修业务错误，当前尚未交付通过结果。已告知新手helper暂缺依赖，待root发ready再跑。
3. Luna `/root/newbie_catalog14` 原catalog完成，relatedfollowup只读找TaskTools.GetNoobPhaseTask/GetNoobAdvancePhaseTask精确phase语义；唯一新增QA evidence，不扩runtime。不要凭现代59011 max_phase去猜legacy59001 phase。
4. Luna `/root/warchess_timing_facts14` 只读核native6countdown/7ORDER/9SEAL的actualcallsite/timing，QA evidence；SEAL的paramList[0]→pool.event_group_second/15001 predicate已解析，不要再次说unknown，真正待证是调用调度/时机。

下一步：收Ash自然SQL问题与新手anchor helper/owner集成，补actual login冷/rollback/重复资格检查；继续legacy任务阶段/条件生产者、Warchess剩余与其他12family。此刻Skuld节点类型数量曾被误读，以下21:45更新给出核实结果。整体任务继续，尚未暂停；production rules edge仍空，正式档/配置/服务/游戏均未动，无暂存/提交。

## 21:45 更新（进行中，覆盖此前活跃状态）

- 两个 Ash/Newbie H 会话均完成、独立验收并关闭。Ash自然认证/Codec/SQLite/owner-bid-peer synthetic SQL三项 root 独跑55.602s通过，12正片首奖/100胶卷、花絮本局分与历史max、通知、point claim、永久键、cold/orphan和原子失败覆盖。新手actual-anchor activation及原level owner合并已完成，实际首登/59002/冷恢复/四日间隔/时钟回退只读clamp/body-frame-SQL失败两项root16.655s通过；全量新手任务仍未完成。
- 当前四处源码闭包 **254 modules /282 handlers**，schema5保持 **e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c**，旧v1-v4精确reader保留。root另有88项5.944s、33项51.813s、12项104.301s回归通过，互相重叠不相加。Rogue checkpoint旧schema常量已更新为current5/unknown6。
- 最新正式档只读备份 `qa/resume-20261114/formal-latest-20261114T123717801469Z/save.sqlite3`，21:37核实仍r677/194 receipts，源SHA878785da971c3708ba61d6453adfbd0644dde9f6fbfc0be79fdb4545a47142f9，副本SHAd610173913af895f6f57144203e3af4f02cc55ca2ade4f0e8eca89547be8517c。不能据此假称此后正式进度未变。
- 当前254源码只对新QA副本执行真实认证/10200/冷重开及已领取hero_story_reward1095的71108 warm+cold重试，**21.148s PASS**，结果 `qa/resume-20261114/formal-current-probe-20261114T124113073582Z/result.json`。所有194旧receipt及provenance保留，钱包/owned不变，热冷初始化command/body逐帧一致，旧奖励empty-success零新发放/零写。受限HistoryView扫描/legacy fingerprint守卫通过，cold metrics读5history/67state，写0；offline reconstruction/full_verify通过。此为临时QA定向edge，production edges仍空，源档/备份/源码hash均未变。**result含巨大snapshot，读取时只选小标量，禁止整份Get-Content或打印confirmed_reconstruction对象。**
- TaskTools相关Luna已完成：raw numeric constants证明ActivityNoobAction.InitRedPointConst(1)的type4非0会到GetNoobPhaseTask；helper按AssignmentCfg.phase全分桶，但只证明红点路径。TaskData2.newbieTaskPhase_/plotPhase_与ActivityNoobData.cachePhase_/unlockPhase_不同；当前trace未把它们映射到28001 wire名，也未证明legacy实际菜单caller，不可盲目覆盖共享字段。
- Skuld数量更正：**36 logical nodes =17 type1 +19 type2；当前BattleSkuldStageCfg有30rows，仅17直接引用**。先前30battle+6puzzle为错误推断。固定bundle `D:/ag-local-lab/clients/5.3.1-307-321/AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys` SHA d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019；Luna只做新data/test/doc，含std220/108501/218、hero1085/1156和level EXP闭包，不改runtime/DB。Skuld纯engine尚未委派。

当前仅两个Luna任务活跃：`newbie_v1_producers14`（type4+602条件/真实producer/grant类型证据，ignored QA）和`skuld_catalog14`（新静态data/test/doc，未注册闭包）。Warchess timing事实报告已交付，SEAL SetUp predicate已解析；WALK per-grid cadence与ORDER handler实际赋值仍无证，不可凭空实现。下一步root审两份事实，设计完整原writer接入，继续11剩余单机family/新手/Warchess/W09，再做最终冻结包/factories/data-only/最新正式副本/统一实机及切换；不是暂停或完成。正式服务/游戏/档/配置均未动，无暂存提交。

## 2026-11-14 13:28 UTC /21:28+08 更新（继续工作）

时间校正：前面若干叙事小时标签不一致；最新正式备份文件名 `123717Z` 对应香港 **20:37+08**，不是21:37。以UTC artifact名和明确offset为准，不重写历史原始证据。

- 当前候选已为 **schema6 /261modules /284handlers**。四源码列表与controller断言已同步。root发现Ash12120虽有实际handler、CORE admission列表也有，但h06/h07/controller三份exact core tuples漏了它，已补齐；原205命令合同不变。24controller checks3.793s通过。
- schema6新增Skuld Projector七字段，冻结v5 hash **e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c**，current6 hash **7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5**，v1–v5精确pair reader不扩大。新schema6测试由Luna27项2.701s通过；root随后包含这些的45grant/codec/checkpoint/fresh项4.894s通过。
- Skuld静态数据已完成并root审查：36nodes=17type1/19type2；30battlecfg保留13unused但entry只准17引用；14tag2story、2tag0普通、1tag1（native常量BOSS=1，不能凭tips称photograph已证）；19puzzlecfg、9archives、marks1..10、25limitedtasks、10pointtiers、7activityrows（321001/321201+320041..45闭包）、trial220/108501/218及实际英雄/等级/装备池闭包。最终DATA_SHA **b40b8e9ad94aef9f039db2262c828e223d5703913ee4d3776cfa5361cd7ec785**。
- ACP H **793a9651-cf63-4bf5-add4-cf5dcff3cf41** 完成 `h09_skuld.py` pure engine与 `h09_skuld_projector.py`及test/docs，root实际review+15data/pure检查4.167s、39pure/projector/shared/init/fresh检查4.182s通过，已关闭。state明确**11键**，早期dispatch写12但实际列11，按明确列表实现，不加冗余point/archive字段。missing_legacy可实际游玩但不推断首奖、禁止积分领奖；captured已有记录不补发；fresh自然36route只first一次、76合计100、point不消费。Projector冻结当时有限receipt context，不在replay看未来index。
- H准确指出root初版dispatch把profile误写14501、还要求跨intent保留full provider updates会覆盖后续profile owner。root已修订为真实 **32009**、严格当笔updates、原_GrantedProvider持有权利，mode.render不碰32009；H真实originalprofile sign/icon interop测试通过。root原grantcatalog补native30015 type10/subtype2/param320→17009材料，原生raw pin逐一验证；全supported-types测试已加入30015实际wallet增量而非放宽类型集合。
- root新增 `h09_skuld_adapter.py` / `h09_skuld_battle.py` / `h09_skuld_receipts.py`并接原Task两owner、role协调、runtime proof、permanent receipt、BattleSessions/UDP ModeReport、24052/24054、60054family路由、54034故事/54030 type602与初始化。**尚未经自然SQL验收，不能声称完成**。永久keys `['skuld-first-v1',save_uuid,node]` 和 `['skuld-point-v1',save_uuid,reward]`，context46固定lookups，不扫描全史。point始终actual item76；profile和双task owner在receipt抽取前核对。成功live只nativeACK/实际资产/24045newarchives/60107newIDs，不重播full24051。
- 活动只本地常驻321201开放，真实历史共享parent321001绝不由Skuld打开，320041..45缺失时closed，25任务包括type9的40005003都按真实parent窗口隐藏/拒领。Luna新 `h09_skuld_shared_progress.py` 12测试交付，root审并pure/shared19项0.043s通过；2bridge checks0.543s确认原礼物grant和父活动不被打开。
- v1 producer只读报告已完成296行/40条件、81/91和0/205白名单现状，JSON保留每行原参数、reward类型、exactsource pins。后面Skuld接入已合法修改h07_task_rewards/h08_item_grant_rules，报告旧源pin是审计时快照，不要改成新hash冒充旧行位置仍同版。condition500主meta每phase need=除自身行数；40103 desc累计10daily/params[6,0]，**没有确证consumer/跨日历史源/ready-vs-claimed谓词**。root已补TaskAction原生映射（见 `newbie-tasktools-phase`末尾），但legacy菜单和c404 need0 goal解释仍在查；fresh旧policy10并不seed这些type4，不能说现在新档已经误领，必须在完整课程接入前解决。

当前活跃：

1. Luna **skuld_sql14** 只新建 `tests/network/test_h09_skuld_sql.py` / contract和ignored QA。真实auth/Codec/唯一SQLite CAS、story1001→normal1002先小验，再完整36node/point/profile/cold/永久防重/owner-peer-bid/atomic faults；synthetic普通战报，不种mode/资产/活动、不直调engine冒充RPC。root负责业务修复。
2. Luna **skuld_native_callbacks14** 只ignored QA evidence。已18精确资产（12+6supplement）原样保留，不再提取；此前它想删除自建QA目录被自动审查拒绝，root改为全新兄弟目录非破坏性补提，未重试删除。已闭54034→54035callback→54032 static链、GetDest logical/type602、24043init/24045archive、24052本地预写/ACK RET0、24054ACK PassLevel。正在把已有sameSHA BattleBaseStageTemplate→ReserveTools→ReserveBaseTemplate hero/trial caller链写报告；actualModeReport tag1胜负仍缺nativepayload，使用明确frozenAPC outcome规则。
3. Luna **newbie_catalog14** 仅相关followup读4新legacyView/Phase/Item/Daily资产，写原phase QA报告并保留root追加的TaskAction mapping。查legacy phase菜单与condition404/405原生need0解释，不改runtime/catalog/tests。

source closure schema6自然SQL仍未完成；上一254/schema5正式副本21.148s PASS仅是那个明确版本的里程碑，**不能当当前261/schema6正式副本验收**。最终production edge仍空，formal/native/frozen bundle/factories/data-only仍待做；所有11未验收单机family/Warchess/Newbie/W09继续，不能暂停或宣告整体完成。正式档/配置/服务/客户端均未动，无暂存提交。

### 13:40 UTC /21:40+08 续接

- 最新正式源再次只读备份 `qa/resume-20261114/formal-latest-20261114T133912303375Z/save.sqlite3`，21:39+08核实仍r677/194receipts，同sourceSHA878785da…与backupSHAd6101739…，但不能推断此后绝无进度变化。
- **当前261/284/schema6已独立通过新正式副本probe21.254s**，结果 `qa/resume-20261114/formal-current-probe-20261114T133931079647Z/result.json`。全部194旧receipt/provenance保留，钱包/owned不变，热冷10200报文逐字节相同；既有hero_story1095的71108 warm/cold重复空成功零写。受限HistoryView扫描/legacy前缀fingerprint守卫通过，cold读5history/67state、写0；offline reconstruction8commits/full_verify通过，源档/备份/261modulehash未变，production edge仍空（QA临时定向edge）。**该结果JSON巨大，schema hash字段旧名仍叫schema5但值是正确current6，后续脚本已改version-neutral keys；旧artifact未改写。只选小标量和metrics读取，禁止打印confirmed_reconstruction.snapshot或整份文件。**
- root旧AshSQL3+newbieActivationSQL2共5项74.208s通过，证明新schema6与新Skuld初始化没破坏这两条已验收路径。新Skuld自然smoke先暴露role private Projector三处白名单缺失（已加skuld_rules），再暴露story写库后`mark_settled`误要求UDP报告导致result2。root已把`skuld_story`加入story无UDP豁免及长TTL，新增实际issue/no-report/超过normalTTL的桥回归，3bridge项0.605s通过。worker用**新fixture**重跑story1001→normal1002真实TCP+syntheticUDP smoke 1项7.47s通过；未用已写失败库冒充fresh。
- `skuld_native_callbacks14` 已完成/结束，报告 `qa/resume-20261114/skuld-native-callbacks.{md,json}`。原生hero/trial链完整：当前cfg三pair→ReserveBaseTemplate.FormatHeroList/GetTrialID→返回槽r4→BattleBaseStageTemplate.InitHeroList写heroTrialList_→SkuldTemplate.GetHeroTeam→BattleController.LaunchBattle r11[pos]写hero_type2的hero_id，固定220/108501/218来源已证。P19和P8实际`ItemTools.getItemNum(CurrencyIdMapCfg.CURRENCY_SKULD_COIN_4_0.item_id)`，24051.point客户端SetData不读；60105独立score，60107完成reward IDs。tag1具体ModeReport胜负payload仍native缺证，用明确APC outcome本地规则。
- `newbie_catalog14` 最后相关followup已结束，追加legacy菜单及Rogue共享phase证据，原root TaskAction映射保留。Legacy TaskView.GetAssignmentPhase→SwitchPhase，Item只progress>=cfg.need；六个c404 need0 rows `40108,40110,40114,40205,40217,40304` 会0/0 ready；root另确认p28.assignment_info.progress **uint32**（不能用-1基线）。旧freshpolicy10未seedtype4所以不是已发生新档误领；完整课程接入必须按可信condition门槛延迟分配这些零goal行，不能直接全零seed。四RogueTaskData/Item/图鉴view/item raw无globalphase getter，Rogue任务stage可按activity metadata/Assignment.phase与GetTaskComplete派生；本地当前并未照抄APC assignment_phase=1..5，继续保持，无证据要求覆盖legacy1..10。未覆盖所有Roguecaller，不扩大成全客户端不存在。

当前仅：Luna **skuld_sql14** 完整自然36node/10point/profile/cold/atomic SQL仍在写跑；Luna **osiris_catalog14** 新下一family静态目录（只newh09_osiris_data.py/test/doc+ignoredQA，未注册/无engine/不改运行时）。Root已直接读冻结osiris_service/contract/export：323801、18lesson+6sandbox、7chapter、16hero/trial、25limitedtasks(含跨activityIDs)、point=count unique18normal、score local base800000+max(120000-ms,0)*5(ms0无bonus)、actual record93..100；staticworker先收精确当前rows/16trial装备闭包，不能当玩法已完成。

下一步继续收Skuld完整SQL问题和root独立验收，再推进Noob完整legacy课程/每日委托及其它PCfamily/Warchess/W09；最终freeze/factories/data-only/全native/正式切换仍待，未暂停。

### 2026-11-14T14:27:11+00:00 root continuation

- Root独立Skuld完整SQL **3项117.816s PASS**，日志 `qa/resume-20261114/skuld-root-sql-final.log`。36自然node/10pointtier/profile/cold/永久索引与12原子失败覆盖，包括最后wallet hydration/cache奖励展示修复；defaulttrial覆盖，非默认编队静态审查及native仍待。旧session69712结果已不可回收，因此此次实际重跑保留日志，不据旧session猜测。
- 当前261/284/schema6重新正式副本probe **24.832s PASS**，`qa/resume-20261114/formal-current-probe-20261114T142505429738Z/result.json`，准确version-neutral schema keys；194旧receipt及provenance/钱包/owned保留、冷热报文一致、旧1095领奖warm+cold空成功零写，history/prefix守卫、离线reconstruction/full_verify及源/backup/源码hash均通过。只读133912Z备份，未切换正式档。巨大JSON只读小标量，不能整份打印。
- Osiris新静态data/test/doc交付，root已直接审冻结service和数据API；24stages/7chapters/16trial/29tasks/18tiers/6activity，DATA_SHA1cbdc435638fd2ce6faa4ab8fb67cae02523675007a4039399a0cdfb795f1030。H bffd33c5-75ae-4d02-80eb-6b7f7fb94d83（agy/gemini-4-hydrogen/xhigh）只pure reducer/test/doc，未注册闭包/无运行时；Osiris为type86，Pinball为603；先前type603判断有误，已按冻结middleware直接纠正；本活动60201需独立seed与渲染，不能覆盖Ash。
- Luna newbie_chapter_conditions14只核404整章normal成员及405未闭分组，osiris_native_callbacks14只核实际队伍/common_info/6817x/60201消费者。skuld_native_callbacks14相关followup在核默认与exclusive编队、连携/opts；都只ignoredQA，不改业务。新手localfact报告已交付，transition实际6slot不是12、DreamNormal3/4与DreamReconstruction101/102字段不同，均不得混读。

## 2026-11-14T15:51:18+00:00 Osiris integrated, continuing W02

- Current269modules/284handlers, schema7 **2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268**; exactV6 **7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5** frozen before adding Osiris seven-attr Projector. Exact1..6 readers retained. Source four lists and controller/module assertions synchronized; no new auth command forOsiris. Root script `qa/resume-20261114/integrate_osiris.py` already executed; **do not rerun**. Exact prior18 file bytes under `osiris-integration-before`; generated duplicate rules assignment was removed byroot and script corrected. Refreshable diff `osiris-integration.patch` predates last manual session/default fixes; actual current source is authoritative.
- H bffd33c5-75ae-4d02-80eb-6b7f7fb94d83 completed pure+Projector+strict cold DTO guards, reviewed and CLOSED. EngineRULESHA384cdbe77d44fa1059eb6831eb4aabf1018b76f793c86a7fe401fb259feba429; current ProjectorRULESHA **17e3774e347696d35cd6e0ca2791a2a39744dfaf92d1cfc016593b5825c1cb73** (after root known-wire defaults), seedRULESHA1ce14682fb86951883f91538e3aefb777897d6dffed10c84c91ee6876f08691c. Root fixed inclusive engine.MAX_BID (already2**52-1), session ModeReport registration, and0ms admission onlyforOsiris.
- Root created Osiris seed/adapter/battle/receipts; Luna shared helper14checks andschema7codec31checks delivered. Root appended shared visible_rows/claimable withresident4/limited25 boundaries andover-need monotonic legacy preservation. SourceRelay -71 metadata independentOsiris60201, -70 exact4 keys version/save_id/receipt_points/limited_active; actuallimited eligibility freezes perintent. Never inject mode60201 intoAsh generic view; profilegrants original32009 + current GrantedProvider ownership. Sole CAS/permanent [osiris-point-v1,saveUUID,tier],18fixedlookups,nofirststagecash.
- Osiris complete natural SQL **worker13/202.925s + root13/200.689s PASS**. Rootlog `qa/resume-20261114/osiris-root-full-sql.log`; natural18normal+6sandbox,all18tiers,profile7020/tag/sign/icon interop,Ash isolation,cold/lease/dedupe and9separate failurefixtures passed. SyntheticModeReport viarealendpoint, no nativegame. Root other focusedchecks recordedinledger, overlapnotadditive.
- Formal-copy exactcurrent269/schema7 **21.467s PASS**, `qa/resume-20261114/formal-current-probe-20261114T151531320860Z/result.json`. All194oldreceipt/provenance,owned/wallet retained;warm/coldcommand+bytes identical;oldhero_story1095duplicatezero-write;history/prefix guards,cold5history/67state/0writes,offline reconstruction/full_verify/source+backup guards passed.269modulehashes rechecked afterrootSQL exactequal. Firstschema7attempt failed becauseactualoldwire68171={} and60201={activity_id323801,point0}, validomittedemptyrepeated; root addedknown-only canonical defaults beforestrictpureengine,20targetchecks PASS. Do not print hugeJSON/confirmed snapshot. ProductionedgesEMPTY; latestbackup still133912Z source r677/194,noformalpromotion.
- Skuld default naturalSQL3/117.816s accepted earlier. Native variant report nowcomplete: defaultteam isfallback, serializercanownedtype1ortrialtype2; stage602UI editingnotproven; currentCOMBO_SKILL_ROLEShasno1085+1156combo, opts inheritedempty. Do not calldefaultpartyhardcodednativeencoder. Allnativebatchstillpending;9otherPCminigamefamilies remainafterOsiris.
- Noob factsfinal: legacy59001 Data fixedversion1; modern59011 Data takeswireversion_id/max_phase. Version3=current60391+advanced604/605/606224,14signslots; legacy40410100..05static64stageprefixmembersbutno10300crosswalk;405202/402localroutesmissing,301hookmissing,403only4031170firstclear. Adopt **new separatelyversioned modernv3 fresh policy**; preserveoldpreset8/policy10/oldsaveversion/rights, noautoconversion. Root design `newbie-v3-claims-design-20261114.md` has exactpurecontract; GameSetting actual1030007/60days rootverified; modernfresh completiondeadline2461420799 fromfrozenAPC explicitlocaloverride, captureddeadlineunchanged.
- ACTIVE ACP H **c8ad1a34-0a1b-46a4-8f0d-81db725a2eed** agy/gemini-4-hydrogen/xhigh (`newbie_v3_h` store) only NEW h09_newbie_v3{,_data}.py /matching2tests/2docs. Readrootdesign; pureactivate/14sign/5level/7progress/graduate, noSQL/grants/UID/paid/runtime/oldpolicy edits. Data preserveSignCfgslot14=>row2015(day15), native315+offers15; Noneunknownsnapshot fields. Notregistered, do not claim implementedruntime.
- ACTIVE Luna newbie_v3_fact_inventory14 onlyignoredQA315+15condition/acceptedproducer/reward route inventory; ACTIVE relatednewbie_version_routes14 followup onlyownQA reports forsuccesscallbacks/59011 double-increment/order,pointindexvsThreshold,dailyofferaccessaftermodernend andactivationcallers. Bothno runtime.
- Hodur static DONE: h09_hodur_data.py/test/doc,8tests5.305s worker; rootdirectreview/independenttestpending.4chapters/12stage/7events/14options,23buff/pools,9challengeaffixes;std236/Hero1137normal8,challenge4bossIDs4010/4043/4032/4046notplayertrials. Current4resident60529..32;22frozenlimitedIDs ALLREMOVEDin currentAssignmentCfg => archival FROZEN/MISSING sets only,currentLIMITEDempty, nofake reward rows/whitelist.7Activityrows includingfullsharedparent3910001/resident3941101/ranking3941201/closedlimitedchildren;0pointtiers. NoHodurengine/source-registrationyet. QA generator/evidence areunder actual `ignoredqa/resume-20261114` perworker; donot assumeqa path.
- Next: rootreviewnewNoBpure/data andcallbackfacts,finishmodernTaskproducer+originalgrant+freshfactorypolicy+source/schema integration/naturalSQL. ParallelnextHodurwholeordinary+challenge/state/task/battleimplementationneedsrootarchitecturefirst. Warchess21/global5/6/7/9 etc stillunsupported;frozenAPCalsodoesnotimplementadvancedglobals, donotpretendupstreamsolvesmissingtiming. W09/dormevidencegapsandfinalfreeze/factories/data-only/native(usercombat)/latestformalbackup+promotionstillpending. Userhasnotpaused;continue fullPCcore,no finalcompletion/noGitwrites.
