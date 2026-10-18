# H05 当前客户端 SDK 与入口契约

日期：2026-10-11（UTC+8）

2026-10-16新官方参考已取得：21:44的采样记录确认Mix成功后携带匹配MixID的区服请求和两项区服数组，含21条有重复键的配置项；正式值未导出。[新参考](validation/h04-h06/official-region-contract-20261016-01.json)。该日志只有10038/10039/10042/10043/10200标记，没有解码正文；下文白名单应用上下文仍来自同tuple旧抓包，不冒充新日志恢复。实施转入[本地区服与H06网关观察](h06-local-gateway-trial.md)，本地接受仍待试跑。

2026-10-16观察18：v2本地Mix响应已被原生SDK接受，Login成功码0及`YSMixLoginInfo`回调出现，后续区服请求带精确本地MixID；当前404在未开放的区服接口。[证据](validation/h04-h06/client-observation-18.json)。16日普通官方启动未留下可用主日志，只有旁日志；12日最新采样与较早Mix成功参考已明确[区分来源](validation/h04-h06/official-sdk-sample-selection-01.json)。下一步先补16日官方主日志，再实现最小区服契约和10039/10043；H06未通过。

2026-10-16观察17：Mix六字段及完整SDK封装已经严格匹配，HTTP200响应也等于绑定本地制品；但`data.id`九位整数在原生SDK中触发Int32→Int64异常，尚无Mix成功回调，区服仍不含MixID。[观察](validation/h04-h06/client-observation-17.json)。获批既有成功样本中的该字段为超出Int32的未加引号17位整数，只保留[类型/范围参考](validation/h04-h06/sdk-mix-integer-contract-reference-01.json)，不复制身份值。当前v2采用新生成的十位、超出Int32且低于2^53的JSON整数ID，原SDK seed与cache不变，原生接受仍待试验；[运行边界](h05-local-mix-login.md)。

2026-10-16观察16补证：实际Restore及原生SDK通道恢复成功。Mix六字段POST/form中的封装已确认为`channelLoginRespInfo` JSON字符串，外层恰`errorCode`/`errorMsg`/`data`；原生回调data16项与生成SDK响应投影逐值、逐类型一致，wire诊断见到本地token及SDK ID。[证据](validation/h04-h06/client-observation-16.json)。新`tls-mix-login`阶段严格比较完整封装，只返回绑定同一SDK seed的独立本地Mix身份，原生接受仍待试跑。Python294通过/1权限跳过、两种PowerShell各189项、真实进程自检及12种监听前拒绝均通过；[运行边界和操作顺序](h05-local-mix-login.md)。区服仍404，网关及认证未开放，H05/H06尚未通过，下文为历史记录。

2026-10-16观察15：当前原生SDK通道登录已推进到欢迎界面和ChannelLoginCallback，实际独立配置请求为POST/form118字节、appId/nonce/signature/timestamp四字段，当前六项本地配置响应已被接受。Mix POST/form748字节有五项已知字段及一项未知封装，按设计返回400后SDK Logout/ClearData；随后action=server区服请求不含mixId并404。Mix身份不能从SDK成功状态推导，原生SDK成功也不等于H05/H06完整通过。[本次证据](validation/h04-h06/client-observation-15.json)、[下一阶段](h05-local-mix-login.md)。

2026-10-16观察14及后续复核：本地v2完整响应抵达后仍调用独立配置接口，错误回调后显示账号窗，用户未提交账号。[本地证据](validation/h04-h06/client-observation-14.json)。既有官方样本第3980/3998行也走`/sdk-api/pass/syscfg/getIndulgeLimitCfgInfo`并收到字符串0和41字段data；[形状参考](validation/h04-h06/sdk-policy-contract-reference-01.json)。因此不能把独立调用归因为缺少嵌入配置。当前固定接口使用源项目6字段本地政策，未知35字段不造占位；请求方法/正文仍按候选契约待实测，SDK/Mix完整接受未通过。

2026-10-16观察13：当前客户端以严格POST/form请求本地token，服务200且客户端日志完整响应等于绑定制品，随后进入LoginCallback并额外请求`/sdk-api/pass/syscfg/getIndulgeLimitCfgInfo`，失败后回退账号面板，未进入Mix。新试验仅在相同token响应嵌入源项目配置处理器已知6项本地政策；官方参考嵌套41字段中其余35项仍未知，不补占位。SDK/Mix完整接受和10039/10043尚未通过；[观察证据](validation/h04-h06/client-observation-13.json)、[当前试验](h05-local-sdk-token-login.md)。

2026-10-15接续：观察12已恢复当前Token请求的POST/form五字段；退出后的实际Verify确认实验缓存未变。新 [SDK TokenLogin阶段](h05-local-sdk-token-login.md) 以当前本地seed生成25项合成profile，启动前同时核验制品哈希及确切身份/政策内容。成功码字符串0已由既有官方样本复核；未知indulge配置不填占位。实际客户端接受尚待验证，Mix/网关尚未开放；下方历史状态按对应观察时间理解。

状态：2026-10-14 [观察11](validation/h04-h06/client-observation-11.json)确认 captcha/init HTTP 200，但验证码网页报 ERR_UNKNOWN，尚无账号登录或本地网关认证。用户已选择 [本地登录态初始化与自动恢复](h05-local-token-bootstrap.md) 优先，验证码浏览器修复后置。官方 Token/Mix 响应字段形状及获批的 SDK prefs 序列化结构已恢复；本地 seed 和初始化工具已准备，真实实验 profile 已完成 Apply 并验证归属；[观察12](validation/h04-h06/client-observation-12.json)已证实缓存被消费，恢复请求为POST/form，五字段appId/timestamp/nonce/signature/token与本地seed token匹配；服务返回预定400，SDK身份尚未接受。该观察实例已关闭。此前 captcha 服务已关闭，本地10039/10043尚未尝试，H05/H06未通过。早先观察结论按各自时间保留。

## 当前判定

绑定到当前 5.3.1 客户端脚本包后，可以静态确认登录 UI 的 DEV 分支、SDK 回调到网关登录的字段流、10038 / 10039、10042 / 10043，以及 10043 成功后发出 10200 的调用链。网关和游戏连接各自进入当前 StreamConnection 的发送封装。

当前脚本没有提供可复核的 SDK HTTPS URL、HTTP 方法、请求 / 响应字段或失败码；抽取结果也不能证明某个直接启动参数能跳过 SDK 原生初始化。不要据此构造空成功响应或默认成功路径。

首次真实 Observe 补充了原生启动层事实：`GatewayNode.RequestClientInfoByGMSDK` 请求 `https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=base&version=307`，经 `YsGMSDKN.GetGatewayInfo` 到 YSGMHttpRequest 后连接失败，显示 40014 / -1009。日志 `post:` 标签与 `Get(...)` 调用签名不一致，HTTP 方法仍未确认；成功响应字段及解析条件没有观测到。PCLauncherBridge 更早的通知失败未阻止此请求。详见 [当次脱敏记录](validation/h04-h06/client-observation-01.json)。当前只能确认该直接启动路径抵达了启动配置请求，不能推广为跳过 SDK 或已可登录。

## 证据绑定与范围

| 项目 | 身份 |
| --- | --- |
| 当前脚本 bundle | D:\AetherGazerStarter\AetherGazer\AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys；35,812,429 字节；SHA-256 d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019。 |
| 静态提取器 | D:\ag-local\tools\research\current_client_static.py；SHA-256 0cbbd9ccef44ff645658df751223e81d31e50e283f08aca934045580e400f4f1。 |
| 本次静态报告 | D:\ag-local\qa\h05\current-client-static-stream-final.json；SHA-256 f6b19348bc0038c60dda501b05ef0f93685de5e170f891e6962f130124fa00d5。 |
| 分开的脱敏登录证据 | D:\ag-local\qa\h06\codec-capture-b.json；SHA-256 53b580cfd455d5ec447b1aa2a135e1a4fc29153abe45a0755fea1ade5d0379cc。只用于文中标明为观测或推断的线级结果；原始 PCAP 未复制到报告。 |

提取器报告绑定了 source bundle SHA，且明确 lua_execution=false、client_launch=false、packet_capture_read=false。下列 byte_offset 均直接取自已绑定 JSON 中的 bytecode 指令偏移，不是 Lua 源码行号。静态 bundle 身份本身不证明运行中的 EXE 实际加载了它。当前登录样本的版本轴为 app 307 / resource 321。

## 最小 SDK / 入口表

| 版本证据 | 客户端调用位置 | 成功 / 失败条件 | 响应来源 | 下一阶段触发 |
| --- | --- | --- | --- | --- |
| 当前 bundle 与 307 / 321 样本轴；脚本 SHA 见下表。 | SDKTools.lua proto 0 reads CURRENT_SDK_ID at byte_offset 17 and DEV at 25, with ISNEV comparison at 29; IsSDK is bound in proto 27 at byte_offset 5180. LoginView.lua proto 16 fetches IsSDK with TGETS at 1439 and calls it at 1443; IST at 1447 and JMP at 1451 test the result. The inner-login-list load then begins with require GGET at 1455 and module-name KSTR at 1459. | 静态比较表明 IsSDK 在 CURRENT_SDK_ID 不等于 DEV 时为真。LoginView 的真分支跳过内登录列表加载；false 分支加载 lua_exclude/innerLoginList。RefreshState（proto 37）另有两处 CURRENT_SDK_ID 与 DEV 的相等比较（8079、8163）。运行时 SDK ID 未知；此 UI 分支不能证明完整 SDK 绕过路径。 | UpdateInfoGet 符号出现在 CheckVersion.lua proto 1（285）、proto 7（1280）及 SDKCallBack.lua proto 0（832）。脚本未给出可核对的 HTTPS endpoint、HTTP method、请求 / 响应 schema 或 SDK 失败条件；相关候选资产没有抽取到 sanitized URL literal。用户已确认没有 TLS keylog。 | 已验证的只是 SDK 回调到网关登录的 Lua 调用点。LoginView.lua proto 38 对 LoginAction.GateWayLogin 的引用为 GGET 8697、TGETS 8701、CALL 8717；是否能从受支持的直接启动路径抵达仍未知。 |
| 同一当前 bundle。 | SDKCallBack.lua proto 8 读取 id（5902）、token（5910）、channelId（5918）、appId（5926），再取 LoginAction.GateWayLogin（5938、5942），并将这些字段作为调用参数传递（TGETS 5950/5958/5966/5974; CALL 5978）。 | 只恢复到字段级静态数据流；不记录任何运行时身份、令牌或字段值，也未验证 SDK 回调是否可由内登录 UI 独立产生。 | SDK 原生回调；其上游 HTTPS 交换不可见。 | 登录动作接收回调字段后构造 10038。 |
| 同一当前 bundle；脱敏样本标注 app 307 / resource 321。 | LoginAction.lua proto 0 引用 GateWaySend（539），构造 10038（543），写入 channel_id、account、token、device_id、app_id、platform_type（563、575、579、599、615、627），并在同一调用区出现 10039（631）及调用（647）。NetManager.lua proto 49 绑定为 GateWaySend（proto 50：FNEW 4793、TSETS 4797），随后经 gateWayConnection_.SendSyncNoEnqueue（proto 49：TGETS 4410, TGETS 4418, CALL 4446）。 | 10039 handler（LoginAction.lua proto 9）将 result 传给 isSuccess（2920–2928）。成功分支消费 ip、port、server_id、user_id（2948–2960），并调用 Login(user_id, gstoken)（TGETS 3020, user_id 3024, gstoken 3028; CALL 3032）。失败分支有封禁 / 维护提示与通用结果提示；具体枚举值未恢复。 | 当前网关 TCP 流；脱敏样本观测目标端口 8102，主机地址不在本文中复述。10039 的 result_code=0 是观测值。 | 正常成功分支调用 Login，随后构造 10042；该正常流程支持 result_code=0 为此样本成功值的推断，不等于恢复了 SUCCESS 枚举。 |
| 同一当前 bundle；10042 字段含 client_vs / resource_vs；当前样本为 307 / 321。 | LoginAction.lua proto 10 调用 SendSyncNoEnqueue（TGETS 3792; final CALLT 4776）并构造 10042（3796）；字段写入至少包括 channel_id、server_id、account、user_id、gstoken、platform_type、device_id、client_vs、app_id、resource_vs（3812、3824、3836、3840、3916、3928、3940、3964、4296、4396）。NetManager.lua proto 30 绑定为 SendSyncNoEnqueue（proto 50：FNEW 4673、TSETS 4677），经 tcpConnection_.SendSyncNoEnqueue（proto 30：TGETS 3015, TGETS 3023, CALL 3051）。10043 response handler 为 LoginAction.lua proto 14。 | 10043 handler 将 result 传给 isSuccess（6754–6762）。成功路径保存 register_timestamp、uid_sign（6850–6862）并调用 RequestGameData（TGETS 6874; CALL 6890）；失败路径显示结果并以 register_timestamp 调用 LoginForSDK（6950–6958）。具体 SUCCESS 数值和失败码映射未知。 | 当前游戏 TCP 流；脱敏样本观测目标端口 8105，主机地址不在本文中复述。10043 的 result_code=0 是观测值。 | 10043 成功调用 RequestGameData，触发 10200。样本中后续正常请求支持 result_code=0 为该 tuple 成功值的推断。 |
| 同一当前 bundle；脱敏样本当前轴为 307 / 321。 | LoginAction.lua proto 19 走 SendSyncNoEnqueue（8191），发出 10200（8195），并关联 10201（8203）及 OnRequestGameData（8211、8223）。游戏发送封装同上一行。 | 复核纠正：对应 handler 是 proto 20（8293–8893），不是 proto 18 的 OnReconnect。它读取 timestamp（8349），进入 home 系统层（8645）并调用 LateInitData（8657）；当前 sc_10201 没有 result 字段。编码成功或执行回调不能单独证明大厅稳定。 | 当前游戏 TCP 流；时间由本地提供者实时产生。 | H06 观察21已证实本地10043之后客户端发出10200。H07实现初始化候选与10201，须以新的原生试验验证；见[h07最小大厅初始化](h07-minimal-hall-initialization.md)。 |

isSuccess 的脚本实现位于 main.lua proto 31，绑定点为 proto 86 的 FNEW 20543 / GSET 20547。proto 31 取当前 TipsCfg 的 SUCCESS 定义（10505、10509、10513），在 10517 比较输入；相等分支返回 true。脚本未给出此定义的数值。脱敏样本中 10039 与 10043 的 result_code=0 均后续正常推进，因此“0 在这两个已观测 tuple 中表示成功”是推断，不能推广成历史枚举或通用默认值。

后续白名单复核 `qa/h06/codec-capture-c.json` 还记录初始应用上下文：10038 与 10042 的 channel_id=9、platform_type=3，10042 type=0、client_vs=307、resource_vs=321；10038 的 app_id 为当前请求携带的应用标识，保留在该脱敏报告中。它们不包含账号、设备标识或令牌。资源索引 channel=0 与登录 channel_id=9 是不同来源字段，不得互相替代。

字节码条件分支解释参照 [LuaJIT 官方 VM 的比较与真假测试实现](https://github.com/LuaJIT/LuaJIT/blob/v2.1/src/vm_x64.dasc)。这用于核对 opcode 语义，不证明客户端原生 SDK 的运行值。

## StreamConnection 与 H06 状态机的静态约束

| 主题 | 当前客户端可证事实 | 对 H06 的限制 |
| --- | --- | --- |
| 首次构造与 Reset | StreamConnection.lua proto 44 将 proto 1 绑定为 Ctor（FNEW 8310、TSETS 8314），将 proto 2 绑定为 Reset（FNEW 8318、TSETS 8322）。Ctor 在 proto 1 的 Reset 读取 / 调用位于 65、69。Reset 设置 netStatus=NONE（109、113）、重试和错误计时为 0（117–129）、connection_ 为空（149–153）、idx_=1（177、181）、serverIdx_=0（185、189），并新建 packetList_、sendingPacketCount、syncSendQueue_、syncSendNoQueueTmp_、waitCallbacks_（133–145、193–205、217–221）。这是客户端对象构造时的初始化证据；没有据此断言每次重连都会重置。 | 不得把内部 idx_=1 直接等同首个线上 Index。 |
| SendSyncNoEnqueue 的未连接语义 | proto 44 将 proto 26 绑定为 SendSyncNoEnqueueImpl（8494、8498），proto 37 绑定为公开包装器 SendSyncNoEnqueue（8582、8586）。proto 37 将变参转发至实现（7593–7601）。实现比较 netStatus 与 CONNECTED（6003、6011、6015、6019）：已连接时调用 SendSyncImpl（TGETS 6027; CALL 6059）；未连接时把原参数暂存到 syncSendNoQueueTmp_（TGETS 6075; table.insert CALL 6111），并调用 CheckConnectStatus（TGETS 6119; CALL 6123）。 | 名称中的 NoEnqueue 不代表尚未连接时一定立即写 socket；实现存在单独的临时待发送区。 |
| 连接成功后的暂存发送 | OnConnectedHandler 为 proto 5（proto 44：8334、8338）。连接成功分支设 netStatus=CONNECTED（1543、1547），随后调用 SendNoQueuePacket（TGETS 1715; CALL 1719）。proto 33 遍历 syncSendNoQueueTmp_，逐项调用 SendSyncImpl（7254、7274、7282、7294），发送后将该列表替换为空表（7306）。 | H06 的连接建立和认证发送应保留“连接成功后再排出暂存请求”的状态转换；不得把临时缓冲误当业务成功。 |
| Index 与 ServerIndex | OnReceiveHandler 为 proto 23（proto 44：8470、8474）。它读取 Index 与当前 serverIdx_（4506、4510）、读取 ServerIndex（4518）；比较路径为 ServerIndex、常量 0、ISGE、JMP（4606、4610、4614、4618），只有正值才落入对 serverIdx_ 的写入（4622、4626）。随后用 "_" 与接收 Index 组合成 waitCallbacks_ 查找键（4710、4714、4718、4722）。SendSyncImpl 为 proto 27（proto 44：8502、8506），以 "_" 与 idx_ 组成待回调键并存 callback / data（6283–6319）。其分支选择器的语义名未恢复：一支给 BuildProtocol 传 idx_ 和 serverIdx_ 后 idx_ 加一（6335–6367）；另一支显式传 0 和 serverIdx_（6379–6399; CALL 6399）。 | 线上首批认证头中 Index=0、ServerIndex=0，而 Reset 的内部 idx_=1。现有证据没有把具体 auth 调用参数与上述分支选择器绑定起来，也没有证明所有调用均原样回显 Index。 |
| marker 7 / 8 | SendBuildProtocol 为 proto 29（proto 44：8518、8522），Lua 调用 Protocol.BuildProtocolMessage（Protocol GGET 6579; BuildProtocolMessage TGETS 6583; CALL 6595）。此 Lua 调用点没有恢复出 marker 7 / 8 的选择条件；实际 marker 由原生 builder 的行为决定。 | 脱敏当前样本的客户端 10038、10042、10200 均为 marker 8、Index 0、ServerIndex 0；服务器 10039、10043 没有 marker 字段，compression/Index/ServerIndex 均为 0。其他客户端消息出现 marker 7 或 8。不得推广成按命令号固定选择规则。 |

p23 的比较路径按 LuaJIT v2.1 ISGE 分支语义解读：0 >= ServerIndex 时跳过 setter，因此客户端仅在 ServerIndex > 0 时覆盖 serverIdx_；ServerIndex 为 0 或负值时保留原值。此处 serverIdx_ 的本地更新规则来自脚本，不能替代服务端索引分配语义。

## 当前缺口

- 首次实际 Observe 已定位启动配置 endpoint（下文补证）；实际客户端 HTTP method、原生响应解析条件、完整错误映射和 native SDK 身份来源仍未知。已有 TLS 抓包不足以恢复正文。
- DEV 内登录 UI 存在，但本证据集没有验证的、SDK-free 的启动路径，也没有证明 innerLoginList 能单独建立全部 SDK 所需状态。
- Reset 只证明构造路径初始化，不证明重连或账号切换时何时重置。
- auth 调用传入的 Index 分支选择参数名称与运行值未知；内部 idx_ 到线上 Index=0 的对应关系仍待受控验证。
- marker 7 / 8 的选择位于原生协议 builder；本次只静态读取 LuaJIT 资产。
- 数字 SUCCESS 枚举未恢复；result_code=0 仅为当前两个正常推进响应的有限推断。
- 已累计启动三次隔离客户端；第三次接受 base 配置后停在 SDK 热更版本回调。没有通过 10039、10043 的本地客户端接受验证，H05 / H06 均不能标记为试跑通过。

## 实际使用的脚本资产 SHA-256

以下为本契约静态查看过的当前 bundle 脚本内容哈希；不包含原始 Lua 文本或任何运行时身份字段。

| 资产 | SHA-256 |
| --- | --- |
| CheckVersion.lua | cb3506d026e371e85e159cbac968cd7fe2db160940a3345d5c8cd38c345c25b4 |
| innerLoginList.lua | a01a7d5151570865671a5bdfad8f236523e6f4f0177e54cc86c8f2713a9f3398 |
| LoginAction.lua | b2f91b205fb8e8f576f913e4534685413cb5d504e195c647b3016bf2840c3e7d |
| LoginView.lua | c85f442f4969c3a8b14a20c3843b2edc56469fa156c042fa3625b48ec79f18f5 |
| main.lua | b42596f1bd91d15f7b60554462cf6fc5a8d60e416e171fbb291c1176257d444b |
| NetManager.lua | 8a61e28dd0264a2ace1b5ebccc8aa2365492e37313bcb0218ae18f2147dbf849 |
| SDKAction.lua | c3908dc777fff27e70576eb8369fafa0cfd2437de7343876d2f7576464b3214a |
| SDKCallBack.lua | b68a6b2cc87b6c3c7720023e49fcf18035ac9f863d77c38108c95a7b441a0270 |
| SDKTools.lua | 9dfdae595138dafd5bab8b4f8afc5cb4f088088d7b17db309d0ac07ac2f8b3e3 |
| StreamConnection.lua | fb979a8ad36f1c73c451b9fe40a09dbdaee2041994b7b03029589bca6a968330 |

The innerLoginList.lua asset only had bounded stripped-bytecode structure evidence in this report; no full method trace was available for it.

## 启动配置补证与 RouteObserve 试验准备

首次 Observe 的 SDK 连接失败已形成 [独立观察记录](validation/h04-h06/client-observation-01.json)。root 随后对日志中的 base 配置 URL 做了一次匿名、只读 GET：无账号、令牌、设备字段或 Cookie，禁止重定向，响应限 2 MiB；这是独立的公开配置查询，不是客户端 TLS 解密结果，也不是子代理采集。HTTP 200、JSON 635 字节，正文 SHA-256 为 `5b196d306d21eea522611864434960fdf1f954008b09260fe748bfd1ebd5130b`。原始正文留在本地 QA，提交材料仅含 [形状和键名](validation/h04-h06/public-sdk-base-sample.json)。

该响应顶层为 errorCode 字符串 `0`、data.env 字符串和六项 config 的 key/value 字符串：FORUM_URL_HOME、USE_SDK_HOT_FIX、PC_FEEDBACK、PC_SHOP、FORUM_URL、REFUND_URL。没有 REST_URL 或 OFFICIAL_URL。历史服务的七键响应不能直接当作当前契约。当前 Lua 消费点包括 LoginAction proto 6 的 FORUM_URL（1890）/ FORUM_URL_HOME（1914）、LoginView proto 17 的 PC_FEEDBACK（3894）、proto 20 的论坛键（4300/4324）、MainHomeView_UI_Listener proto 25 的 REFUND_URL（5488）；这些是静态提取器的字节偏移。PC_SHOP / USE_SDK_HOT_FIX 的确切消费点和原生成功解析条件尚未恢复；REST_URL 在 ChatReportView 出现，不证明其为本次启动配置的必需键。

下一轮只检验 SDK 是否采用进程环境中的代理。`h05_proxy_probe.py` 仅允许当前固定主机的 CONNECT 和带实例标识的 loopback 健康检查，限制头大小、时间和并发。CONNECT 记录固定目标事件后返回 502；不隧道转发、不解析 TLS 或业务正文、不生成 SDK 身份。`run_sdk_route_probe.py` 启动前绑定入口、实际 package 依赖、运行时、环境和 SDK 配置；后续阶段禁用，没有要求未来 LoginPlan 或种子。package 初始化所导入的纯 H06 合约同样列入哈希清单，不开放网关或游戏监听。

真实隔离进程自检已通过：准入、私有 READY/STATUS 身份、HTTP 健康标识、合成 CONNECT→502、再次验证身份后 shutdown、退出 0、端口关闭；[源码绑定记录](validation/h04-h06/sdk-route-probe-selftest.json) 仅证明探针。首轮准入因未声明实际 package 间接导入而拒绝，监听未开启；保留失败目录并补齐真实依赖后重试，没有绕过检查。[51 项网络回归](validation/h04-h06/sdk-route-network-tests-51.json) 均通过，包含八项探针测试；该回归早于控制器新增，控制器由上述真实启动自检另行覆盖。

`RouteObserve` 启动前在父、子进程分别验证活跃探针的实例和清单哈希，只复用首次无账号失败启动留下的、具有输入记录哈希的测试用户状态。代理环境仅传给副本进程，不改 HKCU 代理、hosts、证书或现有防火墙。curl 支持代理环境变量，但应用显式代理选项可能覆盖它；当前 SDK 是否采用这些变量必须由真实事件判断，不能从库惯例推定。依据：[curl 环境变量](https://curl.se/libcurl/c/libcurl-env.html)、[CURLOPT_PROXY](https://curl.se/libcurl/c/CURLOPT_PROXY.html)。

真实 CONNECT 事件最多证明客户端采用了本地路由，不能证明 base 配置接受，更不能证明 10039 / 10043 接受。此处记录的是运行前计划；第二次真实 RouteObserve 已证实客户端采用临时进程代理，当前结果与下一步见文末“第二次 RouteObserve 结果”。


## 第二次 RouteObserve 结果（2026-10-12）

run `efac80bc-f8a8-41e8-934d-9c4fa29b5a40` 的真实客户端经进程环境代理对固定主机发起 CONNECT。私有 `phase-manifest.json` 声明实际入口 `v5_server.business.h05_proxy_probe`；manifest SHA-256、入口模块哈希、客户端实例关联及该单条规范化事件哈希见 [第二次脱敏观察记录](validation/h04-h06/client-observation-02.json)。清单哈希与客户端观测记录一致，入口模块内容哈希与私有清单声明一致。启动脚本哈希作为运行后的来源声明记录，不冒充启动制品准入证明。

Player.log 记录 curl error 56、CONNECT tunnel failed、response 502，随后出现 `OnGateWayInfoGet error`；NotifyEXEExit 与 SDK UnInit 有日志。helper_exit_code=0，profile/SID/LocalLow 与已核验测试用户一致。本次启动时测试 profile 与游戏 HKCU 已存在。

该 CONNECT 证明客户端采用了本地路由并尝试连接固定主机；502 说明本次 SDK 配置请求没有成功，未观测到 SDK 响应正文。HTTP method 仍未确认。SDK 不通过；本地 10039、10043 均未执行，大厅未就绪。没有 WFP 或抓包证明每条流都被阻断，不宣称防火墙逐流验证成功。动态事件 JSONL 可能继续追加，仅对固定匹配事件计算规范化哈希。

固定主机 HTTPS 证书已经用户批准并导入 AGLocalLab 的 CurrentUser Root，指纹与实际 token 已核验；AnnaC 与 LocalMachine Root 同指纹数量为 0。详见 [信任试验与撤销](h05-https-trust-experiment.md)。下一轮仍只测试当前 base 配置，原生 TLS 和 SDK 数据接受尚未通过。

## 第三次 BaseObserve：配置接受，版本回调阻塞

run `b0b88212-948f-4fa3-b707-b54a9365acfe` 的实例与实际准入清单绑定一致，启动前在测试 token 下 Verify 固定证书成功，原目录及副本关键输入校验通过。服务 connection 10 记录 CONNECT、TLS 建立、base 响应发送；Player.log 随后记录当前响应、逐项解析六个配置键、结束 GatewayNode 并开始 SDK 初始化。因此确认本次固定 base 的 GET / TLS / 配置接受，先前仅有日志标签而方法未知的缺口在此请求上已补齐。[第三次脱敏记录](validation/h04-h06/client-observation-03.json)

后续当前客户端实际请求如下；仅记录路径，不导出签名、请求值、设备或应用密钥：

| 主机 | 路径 | 本次证据 / 边界 |
| --- | --- | --- |
| open.ys4fun.com | /sdk-api/pass/game/notice/getCurrent | SDK 公告请求，连接失败；必需性未确定。 |
| open.ys4fun.com | /sdk-api/pass/gamecfg/getInfo | SDK 游戏配置请求，连接失败；成功字段未恢复。 |
| open.ys4fun.com | /mix-sdk-api/pass/game/activate/log/add | 首次安装上报失败；不能据此列为初始化前置。 |
| open.ys4fun.com | /mix-sdk-api/pass/game/updateversion/getLatest | 当前日志记录 URL 与 GET 调用链；失败后进入 GameUpdateInfoCallback 空引用，SDKNode 持续等待热更信息。 |
| ta.ys4fun.com | 未恢复 | 遥测配置失败；已有遥测初始化成功日志，不将它列为已证实的首个硬阻塞。 |

客户端显示协议界面，用户同意后长期停在初始化，并由用户强制关闭。设备信息回调已出现 code=0；版本查询的 failure 回调调用 `UnityToPC.GameUpdateInfoCallback` 时出现一次 NullReferenceException，之后重复的是等待热更版本的诊断消息，不是不断抛出同一异常。服务 connection 11–15 只有通用 400 记录，不能逐连接指定为上表某一请求。不能从协议确认或 base 接受推导完整 SDK 就绪。

当前静态补查仅确认 CheckVersion proto 1 的 `UpdateInfoGet` 请求（285），SDKCallBack proto 0 转交 `info1 / info2`（836 / 840），以及 CheckVersion proto 2 的两个参数和两次 cjson.decode（470 / 510）。它不提供 HTTPS JSON 到原生回调的字段映射。当前 metadata 无标准 IL2CPP magic；裸字节命中不当作可用的类型 / 方法解析。旧服务的 install / noInstall 与 229 / 311 配置只作搜索线索。

root 以固定公开 appId / channelId / platformType 做一次匿名 unsigned GET，未发送账号、设备、Cookie、签名或日志里的参数；HTTP 200 / errorCode `50001`，无成功 data。[脱敏结果](validation/h04-h06/public-sdk-update-unsigned.json) 只含形状与哈希，私有响应保存在 `qa/h05/public-update-read-20261012-a`，工具为 `tools/research/read_public_sdk_update.py`。该查询不能补出成功契约，也不会把 200 当 SDK 成功。

用户随后已完成正常官方启动采样，成功版本响应和回调映射见下节。base 服务已按私有 status / shutdown 正常关闭，退出 0，端口关闭；本地 10039 / 10043 仍未执行。

## 官方成功参考补齐的最小版本契约

依据 [官方成功参考](validation/h04-h06/official-sdk-observation-01.json)，HTTP 版本响应的 `errorCode` 是字符串 `"0"`，`data` 是直接包含两项的数组（没有 `items` 包装）。原始正文 1,054 字节，SHA-256 `4cd711f941f06c7b4a8c4796625e3e56b16e759939edc6a70493fcbf7d82164b`。`UpdateInfoGet` 回调 `code` 为整数 0，`info1`、`info2` 是 JSON 字符串，解码后分别严格等于 `data[0]`、`data[1]`；不得调换顺序。

第一项 `type=noInstall`，`version="321"`、`versionName="v5.3.1"`、`matchedAppVersion="307"`、`forceUpdate=false`；第二项 `type=install`、`version="307"`、`versionName="307"`、`forceUpdate=true`。两项 platformType 均为 `pc`。日期、大小、权重、批次字段为整数；四项更新开关为布尔值。完整字段形状见上述摘要，下载地址值仅留本机，不转发或下载资源。

第一项 `assethash` 和 JSON 字符串 `extraData.assethash` 均为 `assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes`。原目录与副本文件哈希已一致核验。新阶段实际入口校验这一索引、两个固定响应、两套 TLS 制品、所用依赖模块及 Python 环境之后才开放监听，后续阶段仍禁用。

版本 GET 的六个查询键为 `platformType,appId,timestamp,nonce,channelId,signature`，客户端日志中的值、签名和请求头不导出。本地试验只检查格式及公开静态 app/channel/platform，返回固定的当前版本响应，不声称验证正式 SDK 签名。其他 SDK 路径仍拒绝；真实运行若出现下一个阻塞，先补证再扩展。新证书方案与准入口径见 [SDK 启动试验](h05-sdk-startup-experiment.md)。本次正常官方成功不能替代隔离客户端接受证据。

## 登录身份与区服选择：已恢复形状，账号密码仍缺证

第七次的界面已由用户明确为SDK账号/手机号/验证码面板，没有提交登录请求或SDK身份回调。官方成功日志只提供已有Token恢复，再进入Mix登录与区服选择的成功参考。根代理独立复核原始日志及字节码，字段形状、文件哈希和真正的物理LF行号见 [登录参考](validation/h04-h06/official-sdk-login-shapes-01.json)；splitlines还会拆分其他控制字符，此处不能用它生成LF行号。

| 范围 | 当前证据 | 缺口与边界 |
| --- | --- | --- |
| /sdk-api/pass/user/loginByToken | 物理LF3920请求、3954响应。errorCode为string，data为object；userId整数、token字符串，另含用户状态及indulgeLimitCfgInfo嵌套结构。 | 未恢复请求HTTP方法、正文编码/字段；不复制正式Token或这些用户状态。不能推广为账号密码登录成功契约。 |
| /mix-sdk-api/pass/user/login | LF4095请求、4108响应。id/channelId等为整数，channelUserId/token为字符串，enableLogin等为布尔值。 | 请求方法/正文仍未知；该成功参考发生在Token恢复之后。原生回调的标量类型未直接记录。 |
| /skzy-activity/gateway/get | LF4194/4210/4228请求含action/version/mixId键，LF4248响应data为数组。ip字符串、port整数、serverId字符串、maintain布尔值，config为key/value数组；一项另含gameUserInfoList。 | 当前区服选择、配置必要性和本地接受尚未验证；不复制官方地址或玩家摘要。 |
| 账号密码入口 | 旧server_net.py读取username/password，但忽略密码并默认成功。第七次没有对应请求。 | 只作为固定路径搜索线索；不能据此写当前成功处理器。 |

当前LoginAction.lua proto0在byte_offset47取tostring、51传首参数、55调用、59存TMP_ACCOUNT_ID，再于571/575写10038.account。与Mix响应整数id合看，它会产生十进制账号文本，不会添加ag-local-前缀。现有h06_service的实验前缀限制与此不兼容；接入真实SDK身份时需显式验证本地生成来源及实际ID/Token绑定，不放宽为任意账号或伪造响应类型。

下一轮仅用无效专用输入观察SDK登录请求，固定拒绝类别已回归验证，仍不提供成功身份或开放H06。[具体试跑和停止条件](h05-local-login-request-observation.md)。

## 第八次补充：密码登录之前的验证码初始化

用户截图确认密码登录账号字段为+86手机号；字母实验账号选择有误，后续采用手机号格式。点击已在当前原生SDK触发LoginByPwd（物理LF3833），随后GetCaptchaInitData（3862）和`https://open.ys4fun.com/sdk-api/pass/captcha/init`（3872），SDK错误码400（3902），没有实际账号密码登录请求。[观察08](validation/h04-h06/client-observation-08.json)

这是当前密码链路的第一处已知阻塞，不能把无反馈直接认定为号码格式校验失败。请求方法、编码/字段、成功响应和原生接受条件尚未恢复。现有官方参考走Token恢复，未包含captcha；当前Lua提取器不解析原生SDK，metadata非标准，裸字节搜索无方法/结构证明。旧captcha handler只是假定的离线Geetest结构，不能无证据复制为成功响应。

下一步只观察这一固定路径的有界请求形状、保留原拒绝响应，再根据字段决定最小补证路径。不提前转发官方请求、返回captcha成功或放行账号/网关。测试用户已有信任和规则无需因此重配。

第九次[观察09](validation/h04-h06/client-observation-09.json)已恢复POST/form/118字节，appId/timestamp/nonce/signature四项字符串、未知字段0，实际对应同connection400拒绝；没有账号密码请求。用户看到面板disabled。一次不带签名的公开POST只返回HTTP200/errorCode50013，无成功data。

2026-10-14 已复核用户后续提供的正常官方密码样本，[脱敏报告](validation/h04-h06/official-password-captcha-01.json)绑定日志、抓包及五项输入：captcha/init 返回字符串 errorCode `0`，providerType `geetest_v3`；clientInitParam 的 success/newFailback 为 true，offline 为 false，三个不透明字段均为 32 字符。webstatic 页面路径为 `/gameweb/prod/geetest.html`，成功原生回调对象有 geetest_challenge/geetest_validate/geetest_seccode，长度分别 34/32/39。密码响应 errorCode 字符串 `0`；新账号额外完成实名步骤，随后 Mix 返回 `52015`，未见成功 data 或网关标记。该错误不作含义推断，也不把实名步骤列为所有本地身份的必需操作。

这些成功结构支持新的 [本地验证码桥接实验](h05-local-captcha-bridge.md)。只使用本地生成数据与自包含测试页，观察实际密码请求体的有界字段结构；身份成功和本地 H06 仍禁用。新 webstatic 信任需单独授权，实际客户端接受条件仍待验证。
