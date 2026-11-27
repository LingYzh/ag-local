# 虚构推演接入当前 SQLite 的实施合同

状态：实施中。外围88300科技和60054的1101积分档位已接入当前角色事务、Codec与SQLite凭证提取；完整局内p88业务仍在接入。尚未发布包或切换正式档。纯三层路线和合成SQLite夹具均不属于原生验收。使用固定客户端307/321和冻结APC5.0.3；不执行上游Python/Lua。协议及原始字段取证见 `qa/resume-20261113/rogue-wire-inventory.md` 与其同名JSON。

## 唯一持久化路径

新入口沿用现有 role transaction：读取当前有限DTO/索引，准备一次意图，在候选上预演并编码全部必要body和外层帧，最后由现有连接完成一个CAS。局内状态、实际资产、共享任务/成就状态、永久结算凭证在同一事务中落地。不新增独立SQLite连接、第二份钱包或存档服务。读取、登录和冷恢复不扫描全历史、不重抽随机结果。

DTO保存当前局、有限的图鉴/科技/难度统计、递增run/attempt计数及最近报告；不把历次完整run数组塞回DTO。每局结算采用保存ID与递增run ID的永久索引键；最近报告被新局替换也不能删除旧领奖凭证。重复88306只返回该局既有报告，不再次记分、发70/71、更新通关、任务或成就。

意图必须绑定当前save/revision/完整before摘要、时间、动作及精确字段。所有随机选择仅在准备新意图时产生，选择结果/有界tape写入意图；预演、typed proof、冷态和确认态重建只消费已经确定的选择。失败候选不发布，不消耗真实节点/素材/重置次数。

`h09_rogueteam_receipts` 的证明接口会重算完整 Projector.preview，并比较前后角色、全部实际余额与来源、整个后态Projector（含真实32009资料道具更新）以及经济结果。协调器已提供 `rogueteam_before_own/balances/sources` 与对应 `rogueteam_after_*`；只比DTO或返回奖励列表不足以证明已经扣费/发奖。积分档位的新永久键是save UUID、1101、完整reward ID；每档结果来自固定真实配置。该验证器已注册到唯一SQL receipt extractor，科技扣费不生成虚假的奖励凭证。合成有限provider经真实协调器发60档、写60个真实SQL永久键、重复键整批回滚、冷读取和confirmed reconstruction通过；该夹具的2100点/204研究成果为明确测试输入，不是正式档或新档的已赚取进度。

资料奖励还必须提供 `rogueteam_after_profile`，取自协调器真正 `accept_provider_updates` 之后的32009公开投影，不能仅复制模式计划的 `_provider_updates`。证明器逐值比较预期与实际公开资料；缺少实际发布或仍是旧头像列表时，拒绝生成永久领奖凭证。Rogue观察器已经放在secondary provider发布之后，旧业务观察器顺序保持原样。

外围adapter仅对固定60个永久键逐键查询，旧完整领奖flags与索引做并集防重；登录不查这些键、不回放角色历史，也不写入外围采用状态。初始化只渲染当前两个有限provider，缺省仅由已验证policy10新档提供零状态。纯Ash批次交还既有60054，含Rogue的混合批次由Rogue严格整批拒绝，不能领取部分奖励。资料道具沿用grant helper原生17023取得通知，实际钱包使用绝对余额通知，所有body和外层帧先编码再CAS。

新增Projector使用checkpoint schema3，先冻结原schema2契约再添加新类。v1/v2分别只按自己的固定契约读取；旧header不允许新Rogue类或字段。三个摘要及读取边界见 `checkpoint-v3-rogue-compatibility-20261114.md`。生产ruleset兼容边仍为空，最终正式档迁移与冷恢复联验尚未执行。

## 三类积分与外围所有权

item70是实际背包勘察数据；item71是实际背包研究成果；88309.point是累计最终分数。三者分别验证，不能互相代替。88300按28个固定节点的全部前置消费实际71；已经解锁成功不再扣费。60054是积分奖励入口，不能另造不存在的cs88309；1101活动的60档使用item70作为不扣除的门槛，使用各档永久凭证发实际奖励。

88305.collection_list、histories、tree_list、最近目标分别来自已提交的取得/结算/科技/选择事实。unlock_collection可以包含APC为灰色图鉴防崩而展示的真实圣物槽位；view_collection表示已读，两者均不能当作实际取得或通关。

已注册的 `h08_rogue_collection` 继续单独拥有88312已读集合：只接纳当前解锁目录中的真实圣物，不凭已读创造拥有。新外围render保留incoming view_collection，不创建另一份已读真相，也不改写旧view事实或凭证含义。不可变捕获provider与policy10 seed不因补玩法而改写。

图鉴事件的新事实仅收49个native `event_group=1` 主事件；分支事件留在局内历史用于条件判断，不冒充图鉴进度。旧已知child记录仍可严格接纳，后续49条收集任务与实际目录求交。已核实的15行活动树来自当前 `ActivityCfg` 和 `RogueTeamCfg`：1100主活动含1101积分、1102阶段任务、1103收集主页面，1103再连事件/圣物/六流派/结局子页面；1000是羁绊轮换。`h09_rogueteam_activity_rules` 已接入显式本地常驻窗口的读覆盖（start0/stop0xffffffff/state1），不改不可变seed、钱包或完成度；随外围adapter只读呈现。1103不是四名试用角色的发放活动。

## 战斗与冷恢复

type78只接受当前已选节点及实际stage、run/floor/map/hidden/node/attempt/bid的严格租约。普通章节、模式间和旧bid不能借用奖励。角色需来自真实永久owned或本模式精确四个固定trial；临时试用不得变成永久取得。战斗胜利由当前真实ModeReport会话证明；HP缺失时保持已有HP，不能推断满血。入场及胜负所需的局内通知与54031/54033同样必须先完整编码。

当前客户端 `ReserveChangeRogueTeamHeroPosTemplate` 明确将普通引用编码为hero_type1+真实hero ID、试用引用编码为hero_type2+标准配置ID；局内88019角色名单使用真实hero_id与temp_id。纯 `h09_rogueteam_heroes` 已验证四个精确配对及实际owned边界。局内名单可含板凳；新显式battle team绑定1..3名存活角色到attempt，ModeReport.characters必须精确覆盖该次参与者，不能覆盖未上场成员的HP。既有明确的局内全员效果单独执行；无HP报告不推断伤害或治疗。原无team的旧纯API为兼容既有测试保留whole-roster语义，完整原生bridge必须使用显式team，不能把该兼容API当身份凭证。

进程重启后旧租约失效。登录只呈现已提交局面；下一次合法进入应明确替换失去所有者的旧尝试，并使用新的attempt/bid。不能为了冷恢复在读取时自动获胜、领取、跳房或重新抽掉落。失败和退出不制造胜利，但经验证的实际HP/战术报告仍可按明示规则保存。

## 固定规则与兼容差异

结算计分按冻结APC使用终局当前地图的clean/normal/elite/boss数量，加当前持有物品、楼层基数及难度倍率。跨层room_passed_count用于周期效果，不是结算clean数量；不能把三层21步重复加进末层报告。

28科技、30个实际effect、4难度、19自选词缀已离线冻结到 `h09_rogueteam_progression_data`，当前内容SHA256为 `603fa65facf6c93396278acb6ba66f957af89bd5bfb91e8caa77926e72479f24`。纯 `h09_rogueteam_progression` 验证前置、204点全树总成本、重复不扣费、真实属性和严格难度上限。逐项native核对与数据差异见 [`rogueteam-progression-contract-20261114.md`](rogueteam-progression-contract-20261114.md)；该层尚未接入活动run，不能把这些测试称作全部科技生效。

初始复活次数按APC明确修正保持0；10999只增加上限，原始109992加次数的记录不造成免费密钥。native 19个自选词缀的真实triple已逐项核实；APC导出缺少optional affix payload，BattleChallengeRogueTeamTemplate proto12 pc208-237会按所选ID从ActivityAffixPoolCfg生成stage affix。当前run层仍不消费难度或科技词缀，不能称为战斗效果已接入。attr4/18继续保留明确APC初值0/0；native默认2/50是记录中的来源差异，本包不调整。10503作用attr13的外接程序栏位，10803作用attr12的圣物栏位，与原始参数和APC常量一致。

12个引用缺effect的选项已有APC明确道具直发/孤儿效果补绑行为，正按单独白名单补齐。缺失原始effect定义仍保留原状，不能把APC已知行为说成还原了全部官服原意。8个缺失目标事件没有内容依据，继续拒绝；进入事件与呈现选项时需一并避免提供不可完成的路线，不能只在点击末端报错。

APC没有完整中继岛原生拓扑。本地纯状态层按冻结事实生成唯一剧情节点并完成隐藏地图、剧情结局2/3/6；这些API尚未注册p88 handler、未接SQLite，且不直接写资产。失败/放弃的通用结算、候选刷新、节点替换、丢弃、科技运行时消费者及全部任务/成就仍需后续完成。

## 中继岛纯状态层的已定边界

当前 `nodes` 表示正在操作的图；有界 `other_nodes` 保存另一图。`hidden=false` 时wire主图为nodes、中继图为other_nodes，`hidden=true` 时反之。私有map_id是单调图代际号，不是wire的1/2；每次切换或换层递增，防止回到同一主图后借用旧待办。run/attempt继续原递增身份。`open_story_event`、`choose_story_event` 与 `switch_story_map` 是显式纯状态API，不向普通选择或默认event API开放剧情动作。

仅在第2层主图403/60020打开守望；600221完成当前真实事件后标记进入中继岛。按APC本地规则生成一个col1/row3/type8/param60030的剧情节点，ID严格大于两图已有ID与900000。action20的实际返回分支完成后才允许回主图。切换标记绑定save/run/floor/map_id/hidden/source node；普通选择不得跨过尚未消费的切换标记。只有当前head/queue、可能的门槛弹窗全部处理完且source节点已完成，才发送sign2/3并接纳对应88008；不得以切换来跳过待领奖励。隐藏单节点完成不等于整层完成，也不发普通sign1。

scene初始化与所有88003增量都通过同一地图渲染helper使用上述固定wire身份；在主/中继图切换前后、待办窗口及冷拷贝上检查一致性。切回主图只恢复原节点和合法后继，不再次完成来源房间。普通换层清除已经结束的中继图，不能携带未完成待办换层。story房间不会消费1200002或附赠extra-event；该机制保留到后续合法node_type=7选择房，或随局结束。

剧情房间的action6按原生实际pool303 ID取得，保留已记录的1330001→1330002本地连锁；19/20只设置受拥有者绑定的切换事实。第三层603/60010的21/22使用原生结局1/2/3/6与房间4001/4002/4003/4004的实际stage，不能造结局编号。其它结局仍必须真实终局boss胜利、再确认88218剧情，才进入ready_settle；仅选择了结局选项不代表通关。

新增 `finish_story_final_boss`、`confirm_story_ending_plot`、`prepare_story_settlement` 支持结局1/2/3/6；结算目前严格difficulty1、已有score100，接受调用者提供的可信collection并只返回report/effect，不写数据库或直接发资产。现有default API仍只接纳Ending1。原有纯41项（battle17/pool5/events6/natural3/localbindings5/progression3/controls2）继续通过；新增story路线测试覆盖守望→云桥→Ending2、守望→中继岛→返回→Ending3/6、1200002保留、伪造切换/旧图owner/错误sign、pending阻塞、冷态零RNG及真实Codec检查。纯状态测试不得声称已接SQL或实际客户端。失败/放弃通用88306、科技消费者和唯一永久report仍由后续统一层接入，不以此纯图扩展创建第二个writer。

## 验收顺序

先完成纯状态与完整意图层，再接有限projector、typed收益/任务/成就证明、协议adapter和真实battle lease。真实Codec/SQLite验证完整自然路线、所有已知分支、必要通知/ACK/SQL失败原子性、同局重复结算、领取防重、冷态和confirmed reconstruction；涉及真实资产必须核对实际差量。

随后刷新正式档副本与最新源码指纹联验，保留全部旧凭证及不可变seed；最终包、两种工厂和数据恢复通过后再集中原生验收。玩家完成战斗胜利，代理负责准备、非战斗操作、结算观察和存档核对。正式切换前重新备份并迁移当时最新正式档，不能覆盖用户期间的新进度。
