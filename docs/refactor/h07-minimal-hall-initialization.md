# H07 最小大厅初始化试验

**H06及H07大厅可见门槛已通过，完整H07仍待必要设置的原生持久化验收。** 自有账号 v5 快照已接入；用户已确认大厅、角色列表和查看过的角色模型可见。最新一轮按[批量导航采样](h07-official-navigation-batch.md)补心链阅读、语音检查、独立战斗皮肤和看板选择，设置存档升级 v2。当前实例、验收证据及具体步骤以[最新交接](handoff-20261017-h07-initialization.md)为准；以下按顺序保留历史缺口和修复依据，不能把旧黑屏结论当作当前状态。

## 首轮原生结果与v2修复依据

`initialization-login-6784a34a-372c-4181-ab34-e75ec15f6a6a` 的区服、10039／10043认证链均通过，客户端收到了原9帧并执行10201回调。之后的Lua栈为GetResidentActFinishState→GetResidentChapterOpenList排序→InitRedPoint→LateInitData。游戏心跳确认了ServerIndex9；稍后发生的接收超时晚于首个Lua异常，不能归因为区服未加载。该实例已按同一stdio正常关闭，退出0、空stderr、三个端口释放。

当前ChapterResidentTools proto13的Wulo车球分支直接读取`TaskData2:GetTask(id).complete_flag`（GetTask5115、CALL5123、字段5127），缺少空值保护。其余六组曾被列为研究候选，但在4839–4851有空值保护，未纳入种子。当前ActivityConst的`ACTIVITY_WULO_VEHICLE_BALL_MAIN=4243101`，对应ChapterClientCfg5050013、常驻toggle8；AssignmentCfg索引列出50101001–50101004。

四条实际配置位于AssignmentCfg2，当前ConfigHelper proto29将AssignmentCfg与AssignmentCfg2配对（6529／6537），通过setmetatable／__index（6565／6581）补充查找。生成工具同时验证主索引、扩展行、活动归属及`need>0`，不会因为只读取主表而接受缺失配置。[原始资产哈希、位置、消费指令及依赖记录](validation/h07/chapter-resident-dependency-01.json)。

v2种子增加这4条任务，每条仅含id、progress0、complete_flag0、expired_timestamp0；不标记完成或领取，不扩展至全部任务。新增`p28_pb.sc_28001`放在原8项基础状态之后、10201之前，总计10帧。TaskAction当前TaskNetHandler字面表明确将SCTaskList映射为28001，send_type0进入TaskInit。newbie_phase与assignment_phase显式取当前TaskData2构造默认值1，避免省略字段可能产生的默认0，也不采用参考项目的后期phase19。

内容、种子、LoginPlan在第二轮均为数据格式v2，三者混用被拒绝；原v1数据及观察保留。阶段清单本身仍为既有v2，模块／角色／监听数量不增加。第二轮已确认越过本节异常，但尚未显示大厅。

## 第二轮原生结果与v3修复依据

`initialization-login-7dfc755e-55b6-4ed9-a0bd-b830616bffec` 收到了v2全部10帧，游戏心跳确认ServerIndex10。先前ChapterResidentTools空任务异常消失，客户端进入LoginView.PlayOut／AwakeName，随后在CheckNewGuide→GuideManager.InitGuide→GuideTool.CheckGuide→IsUnlockFunction中发生“attempt to get length of a nil value”。区服和认证仍通过，不能把此时的加载图标归因为区服列表失败。该实例已受控关闭，退出0、空stderr、三个端口释放。

当前GuideTool proto6在3722–3750处理`qworldFunction`条件，读取条件参数并调用QWorldData.IsUnlockFunction。GuideBaseCfg117包含`qworldFunction/111010101`和`uiNameList/qworldMainHome`，不应为绕过检查而完成该引导。QWorldData proto29在2143读取尚未建立的`unLockFunctionIdList_`，并交给table.indexof。

QWorldAction的28837处理器明确调用InitUnlockFunction（Bind2236／FNEW2240，调用421／429）；QWorldData proto2读取`sys_id_list`（607），若缺省则创建空表（619），两条路径均赋值到该成员（623）。当前`p28_pb.sc_28837`只有repeated uint32字段`sys_id_list`，空集合编码为零字节正文，仍需发送完整有效帧头触发处理器。[资产位置、字节码与schema依据](validation/h07/qworld-function-dependency-01.json)。

v3内容明确限定`qworld_functions.unlocked_ids=[]`，种子限定`qworld_unlocked_functions=[]`，拒绝非空、错误类型或缺失值。初始化在28001之后、10201之前新增28837，总计11帧；不解锁功能、不完成额外引导。三份数据均采用独立v3文件名并拒绝跨版本混用；v1／v2快照保留。第三轮已确认旧引导异常消失，但没有恢复官方28837的完整发送顺序。

## 第三轮原生结果与背景请求

`initialization-login-2ee30261-391e-4f51-b3a1-349e3256bf42` 消费了11帧，旧QWorld引导异常消失。随后客户端以marker8／Index1／ServerIndex11发出32108、正文3字节；服务端以unsupported-client-command拒绝并关闭连接。这早于重连10042携带旧确认序号11被拒绝，以及MainHomeView空值异常。日志的home路由记录不能替代可见大厅；黑屏异常与断线之间的具体因果仍未证实。旧实例已受控关闭，退出0、空stderr、三个端口释放。

当前HomeSceneSettingAction proto4明确以32108发送required uint32 `poster_background_id`，等待32109；proto6检查`isSuccess(result)`，成功后proto5用原请求参数调用SetCurScene。当前main.lua与TipsCfg的SUCCESS配置共同确认成功码为0。StreamConnection按“回复命令＋请求Index”找到等待回调，因此必须回填客户端Index1；ServerIndex继续在11项初始化之后递增，首个正常回复为12。[当前资产、schema、成功码与回调依据](validation/h07/home-scene-rpc-contract-01.json)。

新处理只对完成v3初始化的同一连接开放，仅确认内容配置已限定的背景6000；这是对既有最小默认状态的幂等确认，不解锁背景、不写存档文件。正请求序号必须递增，拒绝重放、越界确认、错误正文与其他背景，编码成功后才推进确认及回复序号。当前客户端配置还包含6100，GetDefaultScene路径可以选择它；在第三轮中，仅靠3字节正文不足以确认ID；第四轮已由6000专用处理器接受并回复，解决了该候选的不确定性。6100会返回独立的固定拒绝代码，便于下一轮补证，不记录正文或任意字段值。

11项初始化LoginPlan及三份v3文件保持不变，32108作为初始化后的明确请求处理器列入启动清单。此前因断线而出现的重连仍维持原认证边界；没有为绕过当前失败而放宽旧确认序号、ticket或未知请求。

## 第四轮原生结果与批量接入

最新观察`initialization-login-9f56fdb3-b29c-498a-8081-cbde2fb8b947`已验证32108请求的背景为6000，并收到32109（Index1／ServerIndex12）。下一条12026为Index2／确认12，旧版本拒绝后断线；MainHomeView异常发生在其后，尚不能据此认定黑屏只有一个原因。背景RPC实例已受控关闭，旧绑定04不可再试跑。

本批将32108、12026、14034、32132、19036、27012、38014放在同一连接验收。其中前三项是有明确回调的RPC，后四项是无回复的Push。14034将1084的基础皮肤请求归一为0；32132字段hero_id在当前调用点实际传皮肤1084。27012仅接大厅自动触发的operation2；19036只接朋友通道2的空收据；38014校验有界JSON后丢弃原值。不会把统计或收据补成成功RPC，也不伪造聊天室、签到、月卡奖励或URL签名。[完整契约、当前Lua依据与延后范围](h07-hall-request-batch.md)。

已有10日正常大厅抓包与16日最新正常启动日志，分别用于头信息／schema复核和当前调用链对照；两者不混称同一天的样本。此轮无需再次正常登录或重抓包。新扫描工具可从固定bundle生成有界命令索引，其完整性只限239个候选Action及网络资产，不表示穷尽客户端全部脚本。

三份v3数据、11项通知、18模块、19制品角色、35字段启动计划与19字段健康信息保持不变。新增处理器由启动时的实际源码哈希和精确声明共同绑定；不以事后报告替代启动检查。RPC使用正递增请求Index并回填，回复ServerIndex递增；Push Index0不分配回复或ServerIndex，确认值只需单调且不超过已发送值。辅助Push共限256条／连接。旧H06入口与旧v1／v2初始化数据不开放这批处理器。

## 第五轮原生结果与v4展示初始化

`initialization-login-6ae528c2-2acd-4917-bb41-cd189505ad1e`已验证场景6000和BGM4，继续两次32108／32109后持续游戏心跳至确认序号45，并接受4条38014单向上报。游戏连接没有拒绝；MainHomeView在物理LF5736仍报attempt to index a nil value。点击能触发主页战斗、商店、回归入口以及看板触摸统计，说明部分交互已建立，不能据此认定画面已可用。[完整原生观察](validation/h07/native-observation-05.json)。该实例已按同一stdio验证后正常关闭。

MainHomeView proto46在16134调用RefreshPureModeTime，早于皮肤选择与32132同步；proto59在20747直接读取GetPureModeData返回表的pureModeTimeIndex。PlayerData.Init只建立皮肤等缓存，不建立该表；p181直接返回未初始化成员。PlayerAction Bind32009→PlayerCardInit才调用纯净模式两个setter。该路径与“客户端能交互、没有14034／32132、MainHome自身nil”吻合；剥离行号的原生栈仍不能单独证明这是唯一黑屏原因。[哈希、调用偏移、配置与范围](validation/h07/profile-default-dependency-01.json)。

v4内容新增profile_defaults，种子新增完整但有界的profile，LoginPlan在14009之后、28001之前插入p32_pb.sc_32009／seed.profile，总12项，仍在全组编码成功后才释放10201。默认头像2110841、头像框2001、贴纸背景4002、名片背景8001、聊天气泡9001均取当前GameSetting；看板与展示角色仅1084，场景6000，签名为空、点赞0、随机与装饰拥有集合为空。table_setting为pattern_id0／pattern_scope1／switch_frequency1／entry_time1，来自当前setter默认分支；组件布局集合为空。protobuf repeated空集合可不占线上的字段字节，不以占位元素模拟存在。

三份数据使用独立v4文件名并严格校验字段、类型、值及相互版本；v1—v3保留各自顺序与数据，不静默混用。18模块、19角色、35字段计划与19字段健康信息不变，没有新监听、额外引导完成、等级／资源或角色权益。SDK缓存身份不变。空集合是否足以覆盖后续所有主页消费者仍待原生验证。

另纠正前一轮静态归类：MainHomeView proto14在导出表中是OnExit，proto17才是OnEnterFunc。因此27012的operation2是该退出路径的聊天UI通知，不能当作自动进大厅的上线门槛。本批仍按Index0有界消费且不回复，固定事件名已纠正；[合同02](validation/h07/hall-request-batch-contract-02.json)保留并更正了[历史合同01](validation/h07/hall-request-batch-contract-01.json)的这项解释，历史准备06的绑定不改写。

源项目对照：旧login.py按数据库中的login_push顺序发送，并结合已存角色等业务状态生成部分回复；server_net.py生成多区服列表及固定角色预览。已有存档与SDK缓存身份是不同层，现有证据不能确认其属于用户当前官方账号。当前单服响应和旧多服列表也不应与黑屏混为同一故障；区服UI显示差异另行核实，未为制造列表而增加虚假区服或角色预览。

区服调查明确区分三种列表：HTTP游戏区服、非SDK的inner-server调试列表、SDK的区域／环境列表。LoginView proto16在SDKTools.IsSDK为真时跳过PC38—74的inner-server选择分支；PC150—161控制selectRegion_的GameToSDK.SERVER_LIST，随后通过AreaDifferenceCfg填充显示名，尚不能认定它就是HTTP返回的游戏区服数组。因此不能用“本地只有一服”解释当前缺少区服选择，也不能由HTTP200或10039／10043成功认定SDK已消费所有区服字段。SDK callback、CURRENT_SERVER与gameServerName之间的映射仍是独立缺口，暂不扩大试验配置。

## 当前客户端依据

当前轴固定为 5.3.1／app307／resource321。脚本 bundle SHA-256 为 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`，schema 为 `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`。

使用 `tools/research/extract_current_client_assets.py` 提取指定 TextAsset，再由 `current_config_tables.py` 只解释常量表构造指令。两者均不执行 Lua。前者保留 bundle／资产哈希、Unity 对象位置与指令偏移，后者拒绝调用、全局访问和分支。原始提取资料只在本地 `qa/h07/current-assets-*`；可提交的候选生成工具为 `build_minimal_hall_candidate.py`，不读取官方账号或 protobuf 抓包载荷。

LoginAction.lua proto19 在 8195 发出 10200、8203 关联 10201、8211 关联 OnRequestGameData。真正回调是 proto20：8349 读取 timestamp，8645 设置 home 系统层，8657 调用 LateInitData。先前文档把 proto18 OnReconnect 的 result 检查误写给了10201，已纠正；当前 sc_10201 只有三个 required 时间字段，没有 result。

DataInclude 初始化各业务模块，PlayerData 自带默认值，因此没有把219个下行观测全部列为必发。下表保留v1—v3候选及其消费依据；v4在14009后追加32009，当前12项顺序见上文。

| 顺序／命令 | 消息与提供者 | 当前消费依据／候选必要性 |
| --- | --- | --- |
| 1／10503 | p10_pb.sc_10503；clock.refresh | PlayerAction proto123 Bind17973／FNEW17977→proto3；先建立当前时间及刷新边界。 |
| 2／23009 | p23_pb.sc_23009；seed.player | Bind18221／FNEW18225→proto14；本地昵称、零经验／进度、一个角色。 |
| 3／12009 | p12_pb.sc_12009；seed.level | Bind18333／FNEW18337→proto18→PlayerData proto33；设置 originalLevel1。显示用 userLevel 由前一项23009的 total_exp 经 PlayerData.PlayInfoInit／LvTools 计算。 |
| 4／12001 | p12_pb.sc_12001；seed.story | Bind18277／FNEW18281→proto16；空剧情集合，不声称完成剧情。 |
| 5／12011 | p12_pb.sc_12011；seed.guides | NewPlayerGuideAction proto7 Bind877／FNEW881→proto0；仅必要引导501例外。 |
| 6／12111 | p12_pb.sc_12111；seed.weak_guides | 同资产 Bind905／FNEW909→proto1；弱引导集合为空。 |
| 7／15009 | p15_pb.sc_15009；seed.currency | CurrencyAction proto17 Bind2160／FNEW2164→proto2；空持有量与当前恢复时间。 |
| 8／14009 | p14_pb.sc_14009；seed.hero | HeroAction proto95 Bind18499／FNEW18503→proto1；一个当前合法初始角色及关联结构。 |
| 9／28001（v2新增） | p28_pb.sc_28001；seed.resident_tasks | 当前TaskAction映射到TaskData2.TaskInit；仅Wulo车球4条零状态任务，见上文真实失败依据。 |
| 10／28837（v3新增） | p28_pb.sc_28837；seed.qworld_functions | 当前QWorldAction→QWorldData.InitUnlockFunction；空解锁列表建立成员，避免引导条件检查读取nil，不解锁任何功能。 |
| 11／10201 | p10_pb.sc_10201；clock.initialize | LoginAction proto20；先前10项全部编码成功后才释放回调。原v1／v2此项顺序分别为9／10。 |

这是一条保守串行依赖，不声称恢复官方全部依赖关系。版本化 LoginPlan 为每项保存完整消息名、命令、触发、前置条件、依赖、提供者、必要性、证据、失败处理、合成夹具和 static_candidate 范围。固定白名单以外的条目不能自动发送。任一编码失败终止该连接，不发送半组成功数据；沿后续调用链批量补齐已有依据的相关处理器，再做一次原生试跑；证据不足的必要行为单独补证。

## 种子与必要例外

当前持久化文件为独立实验data中的`local-hall-seed-v3.json`，绑定同一本地阶段会话哈希；原v1／v2文件保留，SDK缓存及本地身份不变。昵称为本地实验名，等级1、经验0、剧情进度0、无货币、物品、装备、活动完成或额外角色，仅保留前述4条零任务记录与空功能解锁集合。该文件提供稳定起点；退出重登和服务重启的一致性要在后续真实试验中单独验收。

角色1084取自当前 HeroCfg／GameSetting 初始教学配置，使用基础皮肤1084。HeroCfg 的 unlock_star 是100，对应 HeroStarCfg 的 star1／phase0；不能把100误当100星。技能为1084101、1084201、1084202、1084203、1084209、1084305，初始等级均1。武器经验与突破均0；信赖沿当前默认模板 level0／exp0／mood1。默认场景6000来自 GameSetting.home_sence_default 的首项，沿用客户端默认设置，未另发玩家展示配置。

唯一完成引导为501：当前 GuideBaseCfg.all 包含它，open_condition为空、is_no_home=true，skip_condition要求关卡1030001；GuideStepCfg50101 为 EnterStage(1030001)，50102 为 WaitBattleResult。为执行已选的大厅试验而仅完成501，**不伪造该关卡通关**，其后依赖关卡完成的引导不会因此一并完成。早先研究候选11／1101／13／1301分别依赖40级／30级功能及其页面，已经排除；未完成其余引导。空集合与默认场景是否足够仍是显式试验假设。

时间来自可注入时钟，刷新时区固定 UTC+8、每日05:00取当前 GameSetting.refresh_time1；周／月边界算法仍需原生验证。此前verify_timestamp等于当前秒数的假设已被10月17日自有账号采样和TimeMgr静态消费者否定；现在10043/10503/10201/10051统一使用时区锚316800，实际timestamp仍动态变化，见[时间锚契约](validation/h07/time-anchor-contract-01.json)。网关 ticket、身份关联沿H06本地生成链，不复用正式账号、历史token或捕获的服务器序号。

## 启动准入与传输边界

新增 `h07_local_initialization` 入口和 `h07_initialization` 纯处理器。阶段清单v2显式启用 sdk／gateway／authentication／initialization，大厅功能阶段仍禁用。初始化复用认证 TCP 连接，因此仍只有SDK、网关、认证三个loopback监听；没有为了阶段名称新增空监听。

清单绑定18个模块、19个制品角色；新增 content_config／seed／login_plan 角色。启动计划35字段、健康信息19字段携带三份新数据的哈希。实际入口、依赖源码、解释器、stdlib运行时、环境、路径和阶段数据先校验再导入／监听。旧阶段继续使用v1并拒绝未来 LoginPlan／seed，不以占位文件绕过准入。

保留当前SDK／Mix、区服、主资源索引与三份语音元数据。网关处理器10038／10050，初始化入口的游戏处理器为10042／10200／10050／32108／12026／14034／32132／19036／27012／38014，清单必须精确声明十项；旧H06入口不增加未来处理器。初始认证仍执行H06验证；初始化推送使用本连接新生成的正递增ServerIndex、Index0；32109回填对应请求Index，心跳10050校验后返回本地10051，拒绝倒退或越界确认。未研究的命令记录安全头信息后拒绝，不统一返回成功。日志不记录请求正文或身份值。

合成测试只证明严格数据、编码、传输、生命周期与阶段边界。原生验收还需要客户端实际消费初始化、进入home并显示可用大厅，检查异常、后续必要请求及稳定停留；“发送10201”“健康READY”或加载图标均不能替代。

## 当前验证与后续路线

v4合成验证与源哈希见[准备07](validation/h07/preparation-07.json)，其后原生结果见[观察06](validation/h07/native-observation-06.json)。v4确实推进到14034和32132，但画面仍黑屏；ActivityNewbieTools异常及看板同步拒绝均未解决。

live-g实例已核对身份后正常关闭，退出0、空stderr、三个端口释放。旧计划不可再次试跑。用户于2026-10-17明确选择以自己的已有账号数据替代后续最小种子试验，并选择新采目标账号登录至大厅的记录。按[自有账号快照步骤](h07-own-account-snapshot.md)采集，原最小种子及历史观察保留，尚未导入新数据或验收大厅。
