# 谧光叙录 3941101 运行时证据核查（2026-11-16）

## 范围与证据边界

本报告是只读静态研究：读取 2026-11-14 的数据契约、当前内存数据 API、已冻结的 APC503 参考实现，以及固定客户端 bundle 的预提取 LuaJIT bytes/trace。未执行 Lua、游戏、服务端代码或测试；未访问或改写 SQLite、正式档、配置、服务或客户端。静态 trace 中的 prototype/pc 是定位证据，不等同于原生游戏实测。

当前分支的 [h09_hodur_data.py](../../v5_server/business/h09_hodur_data.py) 是封装内嵌数据的静态 API，不是运行状态机。运行状态机只在归档参考 [qa/upstream-20261109/v5_server](../../qa/upstream-20261109/v5_server) 中找到；该目录是冻结 APC503 参考，不应描述为当前运行服务。

## 源 pin 与 SHA-256

完整逐项结果保存在 [hodur-runtime-provenance.json](../../qa/resume-20261116/hodur-runtime-provenance.json)。

| 源 | SHA-256 | 核验 |
| --- | --- | --- |
| 固定 bundle：D:/ag-local-lab/clients/5.3.1-307-321/AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys（35,812,429 bytes） | d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019 | 实际整文件哈希与 pin 相同 |
| qa/h07/hodur-runtime-static-20261114/manifest.json | bd91d3765dddb8669e7952503ed8b44813d8b7c9381b4ddb7977e2481e88040f | lua_executed=false，client_started=false；source_sha256 与 bundle 相同 |
| tools/research/extract_current_client_assets.py | 099dccda71fd0861378232d8f9f771233e56c9ff5d2e2c1efdc36d2e4319077d | 与 manifest.tool_sha256 及 h09 SOURCE_PINS 相同 |
| qa/upstream-20261109/v5_server/hodur_contract.json | ca0d17560348dfec472864c002f12e4d4bcda2ff21b6344e6a82e7918db80dd0 | 与冻结 contract pin 相同 |
| docs/refactor/hodur-data-contract-20261114.md | e54ca3c508e8310776e17a509ee546477cfc9ba7de239ac8185adfa0c2c27d9e | 当前数据契约基线 |
| v5_server/business/h09_hodur_data.py | 6a8f4c2d74a9c118d10b55d21c686f9565efab160756fdcb734761c3817b268a | 静态 API；8 组 runtime bytes/trace 的哈希均匹配 manifest |

8 个预提取运行 Lua 的 .bytes 和 .traces.json 实际哈希逐项匹配 manifest。文件哈希与 bundle pin 不证明本次重新提取；这里只验证已存在产物与固定来源 pin。冻结 contract 中列出的 8 个旧反编译配置源路径在当前目录不存在；其历史哈希未重新验证，不能当作本次 bundle 的源码复核。

| 预提取文件 | bytes SHA-256 | traces.json SHA-256 |
| --- | --- | --- |
| HodurAction.lua | df900428e420b18d08c8ce57ada69be6e46454a8a05a3e31baa0e919b33d71a9 | bfd3d95f92fd00766daf5c950fabdfd89789af86c855bbec97703a01699fbe16 |
| HodurDataTemplate.lua | c505205efb971da949a13f5fb901c98bd238ee7778d4dba48edae3513d8dae69 | 4945b6eff10f50e2f88a7edd47f1525b963fd5e29467886d5d8ca69a80cccd84 |
| HodurSystemData.lua | 28dd6c304787e7b39cee9c1f2d66da0c266bc92dbc048145d4629b25d872d118 | ab35f750d4becf6342491a0e91b83d03f7b258f7cfed73a6d07c4555b2174c69 |
| HodurTools.lua | 11ce6d009890d7f1d904817abb4f64bc43f401be16baaebfc5a878264e9b8386 | acea1839cc7c7591b2076ffdfc80a98b23fe4d3dd5408ff254706d1bb58f0dc4 |
| BattleHodurStageTemplate.lua | c690e691feed8da31f8c0491fc87e864f8282c90b533032aa1ab91f6355387c8 | 07377a43a6ca327e1ddced650fbaaca97533a79e264e0bd029f9ae611a1b2075 |
| ReserveHodurChallengeTemplate.lua | 47eb7b57fd144aeb012b39859f5772b0ce22b3f940d3059d9a3466a10c5b3030 | 5294f26221d7f68492a97f7ff9be39ad615b394cdfcb05be497780d0cf8c9a09 |
| ActivityHodurSelectHeroProxy.lua | 1377a9f43b48314bbdc4841b04dbf1db28460c6a46b5dc25983d628b951c0d47 | c5ff621f8ff3f0e7e8ea40167e54234a55e4e92c7a0f39d60d959efb95687663 |
| HodurGameTempHeroData.lua | 5e5ce598e7c682a4793e1a7f1885c50c3178a7e3fa037cd87e4fe3d7f411be14 | 03257a04f16782b160ac9fe0ca6da6b11335772102cbddd40ef255090a16e41c |

## 请求、通知和 protobuf body

协议字段来源为 qa/upstream-20261109/v5_server/lua_proto_messages.json（SHA-256 744ebf0cf3b7bb6f4ca93e15428c34f8ea4541c42986b500c38ecc1b8c997729）。HodurAction 的请求构造在 qa/h07/hodur-runtime-static-20261114/HodurAction.lua.traces.json；网络命令与回执对应关系由冻结 minigame_service.py 的 Operation 类和 skeleton.json 确认。

| 方向/命令 | body |
| --- | --- |
| 客户端 cs_89422：重置普通章节 | activity_id:uint32 必填(字段1)，chapter_id:uint32 必填(字段2) |
| 服务端 sc_89423 | result:uint32 必填(字段1)，成功为0 |
| 客户端 cs_89424：结算挑战 | activity_id:uint32 必填(字段1) |
| 服务端 sc_89425 | result:uint32 必填(字段1)，成功为0 |
| 客户端 cs_89426：选择事件 | activity_id:uint32 必填(字段1)，chapter_id:uint32 必填(字段2)，option_id:uint32 必填(字段3) |
| 服务端 sc_89427 | round:uint32 必填(字段1)，result:uint32 必填(字段2)；业务失败码使用字段2，成功 result=0 |
| 服务端 sc_89421：状态快照/战斗进度推送 | 字段1 normal_stage_info[]；字段2 challenge_stage_info[] |

sc_89421 的嵌套字段：

- normal_stage_info（hodur_normal_info）：normal_stage_id:uint32(1)，normal_option_info:uint32[](2)，normal_hero_stage_info:hodur_hero_info[](3)，normal_boss_id_list:hodur_normal_boss_info[](4)。hero_info 为 hero_id:uint32(1)、hero_blood:uint32(2)、hero_max_blood:uint32(3)；normal boss 为 boss_id:uint32(1)、result:uint32(2)。
- challenge_stage_info（hodur_challenge_info）：challenge_stage_id:uint32(1)，challenge_buff_info:uint32[](2)，challenge_max_score:uint32(3)，challenge_hero_stage_info:hodur_hero_info[](4)，challenge_boss_list:hodur_challenge_boss_info[](5)，last_status:hodur_hero_info[](6)，score_list:uint32[](7)。challenge boss 为 boss_id:uint32(1)、score:uint32(2)、max_score:uint32(3)。

sc_89421 不传 active、run_id 或 revision。它们属于冻结服务端私有持久状态/战斗 token，不属于原生 Hodur 快照。

任务差量为 sc_28007：progress_list 字段1 repeated assignment_info；该项至少有 id:uint32(1)、progress:uint32(2)、complete_flag:uint32(3)、expired_timestamp:uint32(4)。Hodur notify_tasks 实际发送 id/progress/complete_flag，省略的 expired_timestamp 使用 proto 默认值。服务内部 Events.HODUR_PROGRESS 触发该差量；它不是活动专用奖励帧。

battle entry 使用通用 cs_54030 流程；冻结 middleware 解析出的业务信息是 type、dest、activity_id、heroes、opts。Hodur stage type 为92。challenge opts 被 hodur_challenge.selected_affixes 解释为至多一个 {key:1,value:[affix_id,...]} 项。该字段形状是服务端归一化参数；本报告未把它冒充为 cs_54030 的原始 protobuf 字段编号。战斗结算仍走通用回调，Hodur 从归一化 battle_info 读取 result、characters、battle_time、total_hitted_num 等字段；Hodur 专用消息中没有 battle report schema。

HodurAction 另有客户端内部回调：重置成功后 OnResetChapter(chapter_id)；选事件成功后本地 OnSelectEvent(chapter_id,option_id)，并向 SDK 发送 activity_currency_opt，body 字段名为 activity_id、chapter_id、round、params_list、params_select、buff_list（HodurAction trace prototype 9 pc 46–57）。这是客户端/SDK 消息，不是上述服务端 protobuf。

## 章节链、事件、buff 与普通 run

配置事实来自 h09 内嵌 native rows / NATIVE_PROJECTIONS 和冻结 contract；chapter_type=1 是普通章节，chapter_type=2 是挑战：

| 章节 | 关卡顺序 | 关卡前置与事件锁 |
| --- | --- | --- |
| 1 | 5310220 → 5310219 | 5310219 要求前关 5310220 与事件101 |
| 2 | 5310213 → 5310211 → 5310218 | 5310211 要求前关5310213与事件202；5310218要求前关5310211与事件203；5310213要求事件201 |
| 3 | 5310201 → 5310202 → 5310221 | 5310202要求前关5310201与事件302；5310221要求前关5310202与事件303；5310201要求事件301 |
| 4 | 5310203 → 5310204 → 5310205 → 5310206 | 极限研习；无普通事件锁 |

事件选项选择的是本章 buff 分支，关卡链本身仍是线性顺序：

| 事件 | 配置条件关卡 | 选项 → buff |
| --- | --- | --- |
| 101 | 5310220 | 1011→80488；1012→80489 |
| 201 | 无 | 2011→80490；2012→80499 |
| 202 | 5310213 | 2021→80491；2022→80500 |
| 203 | 5310211 | 2031→80492；2032→80501 |
| 301 | 无 | 3011→80493；3012→80496 |
| 302 | 5310201 | 3021→80494；3022→80497 |
| 303 | 5310202 | 3031→80495；3032→80498 |

普通数据的数据库事实位于 hodur_progress 的 uid/activity_id/chapter_id 行；option_id_list 保存选项，stage_clear_json 保存 boss_id/result，stat_json 保存 heroes、events_ever、run_id。reset 只清当前选项/HP，并把已有 clear 键写为 result=0、换 run_id，不删除 stage 键或 events_ever；因此“曾有记录”与“本轮成功”必须分开。普通关卡入口和事件前置要求本轮前置关卡 result=1；章节级前置检查只要求上个章节的每个 stage key 已存在。重置后的历史键仍能满足章节级历史门槛，但不能满足本轮关卡/事件门槛。旧服务的普通失败不写关卡进度；胜利写 result=1，可能携带战斗报告的 HP，并触发任务差量及 89421。过期战斗会因 chapter run_id 不匹配而拒绝。

固定 runtime asset 列表中没有独立 ActivityHodurData.lua；ActivityHodurData 所指的普通/挑战客户端数据模型由 HodurDataTemplate 的 HodurChapterTemplate/HodurChallengeTemplate 和 HodurSystemData 承载。客户端普通模板的直接证据：
- HodurDataTemplate prototype 0 pc 7/9 分别初始化 complete_stage_list 与 cur_complete_stage_list；pc 39–41 无条件将每条 normal_boss_id_list 的 boss_id 放入 complete_stage_list；pc 42–49 仅在 result 非0时放入 cur_complete_stage_list。
- prototype 4 pc 0–4 返回两个列表长度；prototype 2 pc 0–5 的 ResetData 清 option_list、hero_list、cur_complete_stage_list，不清 complete_stage_list。
- HodurTools module prototype 34 pc 14–18 将 GetStagePass 绑定到 prototype 7；prototype 7 pc 9–14 用 cur_complete_stage_list 做关卡通过判断。
因此 complete_stage_list 是该响应中已出现的阶段键集合；当前 run 的 pass 位应取 result/cur_complete_stage_list。不要把重置后仍保留的 stage 键当作本轮胜利。

普通阶段 result 是0/1。旧服务的当前记录用同一个 boss_id 保留 result=0 的重置痕迹；客户端仍能显示历史阶段 ID，但 GetStagePass 使用当前成功列表。活动本身没有另一个普通挑战分数或战斗结算消息；胜利后的唯一 Hodur 状态推送是 sc_89421。选事件的成功 ACK 不附全量快照，客户端根据 ACK 在本地追加选项。

## 极限研习挑战、角色、阶段结果与退出

章节4挑战的四个阶段是 5310203/5310204/5310205/5310206；boss 配置依次 4010/4043/4032/4046。挑战词缀来自原生表并有如下 point 值：

| affix_id | point |
| ---: | ---: |
| 80478、80479、80480、80481、80482 | 10 |
| 80483、80484 | 15 |
| 80485 | 20 |
| 80486 | 60 |

冻结服务端只验证 opts 中唯一 key=1、value 为已知且不重复的词缀 ID 列表；运行中不能更换词缀。旧服务未独立执行客户端 CheckSpecialAffix 的组合规则，是否服务端也要拒绝特殊词缀组合是明确待定项。

挑战持久状态保存在同一 hodur_progress chapter_id=4 的 stat_json.challenge_v1 中：active、run_id、revision、affixes、heroes、scores（本轮各 boss 分数）、stage_best（各 boss 历史最佳）、best_score（已结算总分最佳）、best_affixes、last_status/last_stage/last_result、score_list。session 的 hodur_context 另外绑定 run_id/revision/stage/队伍/skin aliases/词缀，防止旧战报写入新 run。

首局必须满足普通章节各 stage 都有历史 clear 键；输入队伍为1–3个不同角色引用，底层不可重复同一角色。引用若在 trial_system_data.std_cfgs 中存在，则按试用标准映射 hero_id/skin_id；否则查询当前 uid 的 hero 行，验证自有，并把当前/战斗皮肤加入允许的 report alias。standard 236 当前映射 hero_id=1137、skin_id=1137。当前 bundle 的 BattleHodurStageCfg 只有八个普通 stage 明列 hero_list→standard 236；四个挑战 stage 的 hero_list 为空。冻结服务端却按整张 trials() 表接受挑战队伍里的 trial reference（包括236），而非按挑战 stage 的 hero_list 过滤。client 侧选人路径在 HodurGameTempHeroData prototype 3、ReserveHodurChallengeTemplate prototype 0/1、ActivityHodurSelectHeroProxy prototype 1；服务端实证在 hodur_challenge.py:61–74。不要把 NPC boss_id 当玩家试用英雄，也没有永久授予英雄的路径。

挑战开始时必须从第一战开始；启动时记录百万精度初始 HP。后续只允许按当前已成功 stage 数进入下一战或重打最近失败/最后一战；活跃 run 锁定词缀和存活队伍。战斗结果保存战后 HP；last_status 保存进入该次战斗前的队伍，失败重试使用 last_status 回滚到战前 HP。负 HP 按0处理；实战 report 角色必须与队伍 alias 一一匹配。challenge_boss_list 的 score 是本轮分数、max_score 是历史单 boss 最佳；challenge_max_score 是 settle 时更新的历史最佳总分；score_list 是四维明细。挑战 stages 没有原生 bool result 字段。

client ChallengeTemplate prototype 6 在 pc 71–83 对 challenge_boss_list 的每项无条件添加 boss_id 至 complete_stage_list，并将 score/max_score 分别映射当前/历史分；challenge score list 则映射为 detail_score_list。冻结服务端 payload 为所有四战始终产生 boss 列表行，即使 score=0。因此 challenge complete_stage_list 是配置/响应阶段 ID 列表，不是当前 run 清关位；阶段结果需读当前 score。HodurTools prototype 29 用 complete_stage_list 计算 GetChallengeComplete，含义应视为待确认，不能直接移植为通关判定。

client 本地结算由 HodurTools prototype 30 先 CacheChallengeData 再调用 HodurAction.SettleChallenge；HodurChallengeTemplate prototype 7 ResetData 对 cur_score_list 求和、更新本地 max_score，prototype 12 的 GetCurTotalScore 也只求当前四项之和。预提取客户端 trace 没有揭示原生计分公式。冻结服务端 hodur_challenge.py:167–181 明确将算法标为私服兼容规则；合同中的 private_reward_calibrated_v1、100000/300000/800000 门槛、80万 floor、四维和 time/hit 上限也不是官方公式证据。combo/mechanism 维度仍未解析。本文不推导或实现该算法。

退出挑战的专用请求只有 cs_89424。冻结 settle 只要求 active，可提前结算；它保存更高 best_score，清本轮 active/队伍/词缀/分数，保留 stage_best/best_score/best_affixes，再回 sc_89425 result=0。client 已缓存本轮分数并本地 ResetData，所以 settle 后不再推一帧会清除缓存的 sc_89421。Hodur 专用接口中未见取消/放弃 run 消息；普通章节 89422 不接受 chapter_id=4。

## 任务、领奖与冷恢复

当前固定 bundle 的原始 AssignmentCfg 捕获只确认四条常驻任务，h09 API 对应 60529–60532；它们全部 condition=400004、need=1，分别要求普通 stage 5310219、5310211、5310201、5310221，奖励依次为 41302×50、40603×100、40104×80、1×300。没有当前 resident/limited point-reward 行。

旧 contract 的22个限时 task ID（150476–150478、40700001–40700018、40707002）在当前 AssignmentCfg 没有原始行；h09 标为 MISSING_NATIVE_TASK_IDS，LIMITED_TASK_IDS 为空。旧服务的 400001/2/3/5 分支与限时 task 聚合是代码能力，不是这些缺失任务的原始行。当前原始四行也没有 challenge score/affix 条件任务。不要补造任务、奖励或进度。

归档 runtime 在 generator.py:965–967 提供 build_89421_payload；普通登录任务恢复路径 new_player_service.py:443–444 只明确调用 restore_for_login/project_tasks。挑战 progress 本身能从 SQLite chapter4 JSON 重建，但 sc_89421 不暴露 active/run_id/revision。challenge battle publication 和结算使用 battle session token；服务器重启或断线后的 UI 冷恢复/重新入战路径尚需 root 按实际当前传输编排核定。原生 trace 未发现 HodurAction 自己请求 89421 的方法，因此初始常驻快照何时推送需在集成层确认；challenge 入战初始化会在 cs_54030 的首帧序列中推送 sc_89421。

## 供 root 决策的差异与问题

1. 当前分支只有静态 h09_hodur_data API，没有 Hodur runtime engine；应把冻结 APC503 源码作为行为参考还是只取已验证的不变量，需要 root 定义。
2. 原生当前 AssignmentCfg 仅有四条普通 stage 常驻任务；冻结 contract/服务另含22个限时 ID及 score/affix等任务投影逻辑，二者来源不同。新运行契约应只启用原始行覆盖的任务。
3. 服务器端章节门槛在冻结代码中看历史 stage key；单章内 stage/event 门槛看本 run result=1。重置后章节 unlock 与本轮 pass 的可见状态可能不同，需确定要保留 APC 行为还是严格按当前客户端章状态。
4. client/服务器有私有 challenge score 规则，尚无原生公式；奖励阈值和私服公式是否保留、是否将 score 留为未实现字段，必须由 root 决定。
5. chapter4 原生 BattleHodurStageCfg 未声明玩家 trial 236，但旧服务从完整试用标准表接受该引用，且当前客户端有 challenge reserve/trial 入口。需决定兼容该旧通用入口还是限缩到明确的挑战配置来源。
6. sc_89421 快照不含服务器内部 active/run identity，冷恢复与结算后的缓存一致性依赖客户端缓存/通用活动拉取顺序；需在实际登录、断线、重打、结算退出路径验证。
7. client CheckSpecialAffix 可见，但冻结服务端只查合法/不重复 affix IDs；特殊词缀组合规则的服务端校验范围未确定。

## 源路径与 prototype/pc 定位索引

| 结论 | 静态 LuaJIT 证据 |
| --- | --- |
| 89422/89424/89426 请求字段构造 | HodurAction.lua.traces.json：prototype 2 pc 1–4；prototype 5 pc 1–3；prototype 8 pc 1–5。响应 handler 由 module prototype 11 pc 8–19 绑定；89422/89424/89426 ID 映射见 minigame_service.py:792–878。 |
| 普通状态历史/本轮字段分离 | HodurDataTemplate.lua.traces.json：prototype 0 pc 7/9、39–49；prototype 2 pc 0–5；prototype 4 pc 0–4。HodurTools.lua.traces.json：module prototype 34 pc 14–18 映射 GetStagePass，prototype 7 pc 9–14 查 cur_complete_stage_list。 |
| 事件与普通解锁门槛 | HodurTools.lua.traces.json：module prototype 34 将 GetStageUnlock/GetEventUnlock/GetEventComplete 绑定 prototype 8/9/10；prototype 8 pc 2–25 使用 previous_stage/event_lock，prototype 9 pc 0–15 读取 event.condition。服务端判定见 hodur_service.py:119–162。 |
| 挑战字段映射与当前/历史分数 | HodurDataTemplate.lua.traces.json：module prototype 15 pc 27–52 绑定 HodurChallengeTemplate；prototype 6 pc 0–18 映射挑战字段，pc 58–83 读取 boss score/max_score并追加阶段 ID，pc 86–94映射 score_list。 |
| challenge settle 前缓存/本地总分 | HodurTools.lua.traces.json：prototype 30 pc 0–6；HodurDataTemplate.lua.traces.json：prototype 7 pc 9–23，prototype 12 pc 0–8。 |
| 试用/自有选人及 HP | HodurGameTempHeroData.lua.traces.json：prototype 3（Hodur trial/standard 数据入口）；ReserveHodurChallengeTemplate.lua.traces.json：prototype 0/1；ActivityHodurSelectHeroProxy.lua.traces.json：prototype 1；BattleHodurStageTemplate.lua.traces.json：prototype 2/16。服务端 alias/所有权校验见 hodur_challenge.py:61–74、report_hp:147–164。 |

冻结 APC503 来源哈希：hodur_service.py 7e05b864051b1f787730764e168db0e18d766da01eae538db1f2733e9e9be287；hodur_challenge.py 04ff159826e738919faec754e48d9146c21354396fd4e011a5e66da0b3efaee9；minigame_service.py 48f8e367e57e430c0515c461cc2feaf4d5e2e5405ce4ce932466c86cd2ad10dd；middleware.py b1f842912bb475482dd66d855f685dd8795428890d8885e32940efb7f29ec073；lua_proto_messages.json 744ebf0cf3b7bb6f4ca93e15428c34f8ea4541c42986b500c38ecc1b8c997729；trial_system_data.json 28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e。归档 repair reports 对本地源阶段专项/Core 曾有历史通过声明，但报告标注未实机；本次未运行这些验证。