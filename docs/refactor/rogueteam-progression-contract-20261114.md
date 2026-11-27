# 虚构推演科技、难度与自选词缀的固定来源

此层仍是未注册的纯辅助层，没有RogueTeam SQL或原生玩法验收。28个科技节点、204点全树成本、全部前置、重复解锁零扣费、4种严格难度与19个自选词缀已做纯测试。实际资产、run初始化和消费者必须由统一facade接入。

主代理从固定bundle以本仓库inert字面表解析器提取 `RogueTeamSkillTreeCfg`、`RogueTeamDifficultyCfg`、`RogueTeamAttributeCfg`、`ActivityAffixPoolCfg`。拒绝调用/函数/控制流，没有执行Lua、上游程序或客户端。28节点的id/cost/level/pre_node/effect与冻结APC行逐值相同，4难度的score/condition/params/affix/affix_pool也相同；空字面表仅在这些已知数组字段中归一为空列表。

冻结APC JSON的19个optional affix payload都为空，但当前客户端 `ActivityAffixPoolCfg` 有完整三元组：例如800000为`[321,1,3]`、800001为`[321,2,3]`、800018为`[187,1,0]`。原生 `BattleChallengeRogueTeamTemplate` proto12 pc208–237读取所选pool IDs，并通过这个表生成stage affix数组。因此空的上游导出不能被当成“自选词缀没有战斗效果”。新静态DATA已采用真实三元组；未来88001.affix_list保存/下发所选pool IDs供客户端消费，不能把三元组误塞进该uint32数组，也不能再伪造一套服务端同名加成导致重复应用。

难度4计分继续明确采用APC本地`min(250, base_score + 5*sum(points))`规则；不把它冒称完整官服计分证据。19个point值与固定客户端相同，选择ID唯一、仅难度4可选。不得自动把未解锁难度纠正成其它难度或推断历史通关。

初始属性继续采用已实现的APC server-start政策：attr4当前复活次数0、attr18基础恢复0。原生属性配置的对应默认值为2、50，差异保存在DATA和证据中；配置默认值本身不证明本地新局应获得免费重置密钥。10999增加上限，原始109992与其余技能metadata保留，不以它制造初始复活次数。10503增加attr13外接程序栏，10803增加attr12圣物栏，与原生参数及APC常量一致。

当前静态DATA内容SHA256为 `603fa65facf6c93396278acb6ba66f957af89bd5bfb91e8caa77926e72479f24`，取代早期只按上游JSON冻结的`77e42e92…`研究快照。来源哈希与逐项差异见 `qa/resume-20261113/rogue-progression-native-verification.json`，生成器为同目录 `generate_rogue_progression.py`。旧研究快照没有发布，也没有写入正式档。

科技纯辅助层与四个完整NPC trial的Codec测试联跑8项通过；这只证明定值/构造合同。11103周期升级、额外掉落、免战、扩展商店、全部难度run与真实battle lease仍需运行时消费者及SQLite、冷恢复、typed永久凭证验收。

四个标准试用3061049/3061055/3061138/3061061的21项冻结导出字段逐值匹配固定原生标准表；原表另外的hero_desc/hero_attrib/using_hero_chip三项在四行中均为空字符串，无需猜测新增协议值。NPC保留6件刻印、真实赋能池、6个跃迁专属槽位及各槽点数，80级/400星/普通技能35级/闪避1级，不额外按星级造技能等级。真实Codec分别检验54031成功ACK与54003.player_info；decode后再次完整核对装备、技能及跃迁，避免只验证消息可编码。该构造没有创建永久角色，也未代表模式实际战斗入场已通过。
