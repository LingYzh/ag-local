# 多维 SQLite 接线检查点

状态：已接入候选源码闭包、共享角色事务、schema2、登录及战斗分发。真实临时 SQLite 已通过完整25层、精确血量/击杀、重复结算、周奖励、冷恢复、跨周维护与经济响应故障检查。仍未发布规则迁移边、打包或切换正式档；没有原生验收。战报均为自动化合成数据。

## 唯一状态和提交者

`h09_polyhedron_projector` 使用明确的 `polyhedron_v1` 事实；旧 `polyhedron_redpoint` 事实保留原语义。新 projector key 为 `(18001, 'polyhedron-v1')`，保存一个基本类型当前态、当前 provider 和最近一次有限响应，不保存历史局列表。所有随机只由 `make_intent` 构造一次，事件携带完整 tape、save UUID、前态 hash 与 revision，`apply_intent` 确定性核验。`h09_polyhedron_adapter` 和 `h09_polyhedron_battle` 没有数据库写入函数。

共享接线包括：gear 模块登记、schema2 精确字段和 schema1 排除、server-only `values[-18]` 身份、private DTO 白名单、typed transition observer、永久 receipt 分类、必要帧预编码及既有 CAS。schema1 指纹仍为 `58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a`。旧 rules edge 在最终冻结前继续保持未发布状态，不按 kind 前缀放行。

`private_response_dto` 精确含 `effects/changed/state`。请求维护可能已暂存本周 period 事实，因此 adapter 必须读取本次候选 private DTO，不能再次拿确认检查点旧周状态构造业务意图。代码中的 `observe` 只读取相关 provider；不能改为全量 render 或扫描流水。

## 钱包和领取凭证

45、46 的 mode shadow 在每笔新事实前后都须与真实钱包相等；异常差异拒绝，不能从旧余额补造战斗/教学/健康进度。仅 `period` 可把真实45和shadow一同清零；46、解锁和永久凭证保留。已增加外部合法钱包修改的同一 CAS 同步：只同步真实45/46，不改变模式进度、领奖集合或胜利记录；普通读和render不执行同步。

`h09_polyhedron_receipts.receipt_specs` 要求精确 `before_projector/after_projector/transaction/values`，其中 values 还须捕获真实 `polyhedron_before_own/polyhedron_before_balances/polyhedron_before_sources`。它重新计算整笔候选，比较实际经济结果，再给出 `[polyhedron_run, run_id]` 或 `[polyhedron_week, period_start, level]`。无奖动作也要核验转换，不能一律归为可忽略事件。每局结果最多一次永久键；当前周最多20个级别，下一周清当前集合不删永久键。

冻结上游的主动放弃公式至少计当前第一层，会产生60/80经验及对应积分；这是已记录的本地 APC 兼容规则，不作为胜利、健康通关或已过层的事实。已有未知旧终局只能显式清理，不能按此公式补领。

## 新档与旧档

policy10 seed原本没有18001。缺失时仅对已验证 policy10 新档按固定 Theme44 活动4407301建立空态，模式免费初始角色取本次权威账号的实际解锁英雄交集；不授永久英雄，不造付费、任务或历史。该态在首次真实 mode 事实才持久化。实际 TCP 登录在10201前加入18001，并在11001展示本地活动；数据迁移工具的基础provider签名保持原样，避免把代码可用性策略误算为存档迁移差异。

正式备份的18001已确认是4407301、game state1、15个模式角色。继承档有provider时完整保留模式解锁及真实45/46；当前周完整领奖史未知时保留未知并拒领，下一次真实跨周才建立确定新集合。旧 state2 不猜战斗身份，旧 state3 仅显式 reset→clear_legacy 无补奖。缺provider的继承档仍拒绝，不套用新档零基线。

Theme44来源为冻结 `res_version_manager.py`，SHA256 `7ec06f80c3a196060ae4b857b425b97f49aeafae60c479366b4017c6a2ece04c`，只读取固定字段，运行时不导入该上游模块。

## 真实场景和战报

固定 `BattlePolyhedronStageTemplate` 的 `InitSystemHeroList/UpdateRoleDatas` 确认队长在前、其后只含仍存活的已选队友，使用本模式 standard_id/type2 模板。静态提取在 `qa/h07/polyhedron-battle-research-20261113`，模板SHA256 `b98a3589d981c2b93a3fe43bbba4c811652839cce6136abdf0fab8b4f241ae66`；未执行Lua。

type52 不走主线奖励。实际战斗 lease 阻止交互跳过；商店、招募、奖励等非战斗场景也经54030发布，必须允许它们各自正确的p18操作。商店买/刷新/回血可保留同场景 lease；门、选奖、招募、换队和连携改变使旧 lease 失效。自然路线测试现在包含这些非战斗场景发布，不能只从大厅直接调用选择函数。

ModeReport 的逐角色HP只接受精确实际队伍，缺失保留。新增 nested field11 击杀数依据冻结 APC parser；缺失为None，不生成击杀事实。此前模式的 PrologueReport 行为保持不变。此映射仍待原生捕获确认。

## 后续验收

`test_h09_polyhedron_sql.py` 的自然25层与精确血量/领取两项先通过（91.813s）；新增经济响应 body/frame/SQL 故障零写及连接序号回退通过，跨周失败回滚、登录维护、拒绝请求携带周重置、冷恢复及倒拨时钟只读通过。普通和冷路径禁止历史遍历、全前缀hash；冷路径禁止RNG。维护prefix现在也在handler可能提交前执行完整封包预检查。

另已通过冷重开新bid/attempt与旧bid、旧node拒绝（10.868s）。

## 任务边界

已嵌入固定客户端59条任务完整配置，源结构化提取SHA256为 `c56fd395c83af46f7ff2a6434f083126f7aa8d2f88e3b5b03320d9dff5507385`。typed observer重新验证模式的完整before→after证明，供角色与任务两个检查点使用；不从任务投影再次生成随机意图。

423按冻结APC每轮终局结算推进一次，含主动放弃；开局和中间胜利不推进。424仅真实full clear并满足配置最低难度。425读取真实46所对应终端等级；427按已达偏移奖励阈值数量作明确本地推断。目前消费共享任务系统已经支持且实际存在的5行：40316、100007、40409、40504、81002；不创建未解锁的新手阶段或历史运营任务。其它54条配置保留供后续对应任务系统接入，不能把静态目录计为已开放玩法。

固定客户端相关300xxx成就属于虚构推演，多维不会授予这些成就。任务纯证明/自然难度1及2路线4项、现有WarChess证明3项通过；root独立复跑新任务与登录时钟9项通过。真实SQL参与→28007→100007领奖→冷重复空奖ACK通过，下一周归零→新轮参与→第二个独立周收据通过（12.956s）。重复任务领奖沿用现有成功ACK加空reward_list语义，无新写入。

该自然链暴露的新档零值10503时钟问题也已修复：实际认证首次给policy10任务DTO建立日/周锚点，领取以受绑定宿舍创建时间为下界。继承档未知时间仍拒绝，通行证季节仍需自身证据；旧policy10初始化数据规则hash未改变，新增运行时语义纳入角色规则hash。

剩余：外部钱包同步集成、新档两种入口及正式档最新副本，54条新手/活动任务所依赖的阶段生命周期；随后冻结闭包和规则、构建工厂并验收。原生非战斗操作使用6.1 Terra，战斗胜利由用户完成。
