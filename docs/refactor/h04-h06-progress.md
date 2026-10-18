# H04—H06 实施记录

**观察21：H06真实客户端门槛通过。** 10039后客户端发送并通过绑定校验的10042；10043后同一连接发送并通过校验的10200。SDK/Mix、语音准备与主索引流程保持正常；10201及大厅未开放，持续加载对应初始化等待。[验收证据](validation/h04-h06/client-observation-21.json)。实例按同一stdio正常退出0、空stderr、三个端口释放。本次范围停在H06，接续见[交接](handoff-20261016-h06-accepted.md)；以下为历史阶段记录。

认证候选准备完成：入口`h06_local_authentication`以现有本地身份及单独11字段认证配置开放10043，观察同连接10200；语音及主索引字节不变。Python323通过/1权限跳过、两种PowerShell各297项、实际进程合成认证链与33种启动拒绝通过，新实例已核验实际Preview和既有规则。[当前AuthenticationLogin步骤](h06-local-authentication-trial.md)。原生10200仍待用户试跑，初始化/H07禁用。

观察20：真实语音包目录200及两语言索引206，语音准备节点正常退出且无40026；本地10039→绑定10042再次通过。[证据](validation/h04-h06/client-observation-20.json)。旧语音实例按同一stdio正常退出0、空stderr、三个监听释放。继续准备[独立10043→10200认证](h06-local-authentication-trial.md)，保持资源配置不变；中文156个缺失文件仍未补齐，H06/大厅尚未通过。以下为历史阶段记录。

语音候选已准备：真实321包目录及两语言索引固定本地路由、15模块/16角色/14项SDK处理器，网关仍止于10042。Python315通过/1权限跳过、两种PowerShell各255项、真实进程200/206及25种监听前准入拒绝通过；新实例实际Preview与既有网络规则核验通过。[当前VoiceGatewayLogin步骤](h05-voice-resource-compatibility.md)。客户端语音接受、10043→10200和H06整包仍未通过。

观察19：区服列表HTTP200后，本地10038→10039→校验通过的10042链已获真实客户端证据；未显示选择列表而自动使用区服。加载图标对应未开放10043的等待，后续10050在观察边界之外被拒绝。旧实例已正常退出0、空stderr、三个端口释放。[观察19](validation/h04-h06/client-observation-19.json)。当前先处理用户提出的语音404差异，已取得真实321三份语音材料并核验4766条中文语音引用（4760个不同文件），另缺156项仍保留；[来源与本轮范围](h05-voice-resource-compatibility.md)。不同时修改认证响应，H06未通过。

区服/网关观察阶段已完成本地准备：Python307通过/1权限跳过，两种PowerShell各252项，真实进程完成合成10038→10039→已验证10042且未发10043；19种真实启动拒绝、三个监听的正常关闭释放及新实例实际Preview通过。[准备证据](validation/h04-h06/sdk-gateway-preparation-01.json)、[新实例预检](validation/h04-h06/sdk-gateway-preflight-01.json)。当前用户步骤为[GatewayLogin](h06-local-gateway-trial.md)，真实10039接受和H06仍待验收。

16日21:44新官方采样已完成：成功Mix与三处相同区服响应获得当前参考，采样脚本、原目录/副本五份输入、受限ACL均已核验；[脱敏来源](validation/h04-h06/official-region-contract-20261016-01.json)。正在接入[独立区服与网关观察阶段](h06-local-gateway-trial.md)，首轮以本地10039后实际收到并验证10042为门槛，不提前发送10043或准备未来字段占位。下方“待补16日主日志”均为已被本次补证替代的历史状态；H06仍待隔离客户端验收。

观察18：本地Mix已获原生接受，Login成功回调与精确MixID区服查询构成证据，Int32异常不再出现；当前404位于区服接口。[记录](validation/h04-h06/client-observation-18.json)。用户16日正常启动只有旁日志、未找到SDK主日志；原boot.config含nolog，来源盘点见[核对记录](validation/h04-h06/official-sdk-sample-selection-01.json)。已准备同一官方采样器重新保存16日主日志；暂不把旧12日成功参考称为最新样本。旧实验实例正常关闭，H06仍未通过。

观察17：Mix严格请求通过、HTTP200完整响应抵达，但九位MixID触发原生Int32→Int64赋值异常；区服请求仍无MixID，404未被成功响应遮盖。[证据](validation/h04-h06/client-observation-17.json)。显式v2本地身份改为超出Int32的十位JSON整数，旧身份保留、SDK seed/cache不改；Python296通过/1权限跳过、两种PowerShell各207项及14种监听前拒绝通过，新实例与预检已准备。[接续](h05-local-mix-login.md)。原生Mix和H06仍待实际验收。

MixLogin首轮启动修正：实际缓存恢复成功；新启动器的子流程错误依赖受限QA原件，且早期预检未被安全诊断覆盖。现由父流程验证原件，子流程验证绑定的Lab副本和实际服务身份，权限不扩张；计划读取及静态失败均有生产try/catch回归。两种PowerShell各196项、Root原版失败/修复版通过及实际Preview通过。[验证](validation/h04-h06/sdk-mix-login-launcher-validation-02.json)。实例已刷新，当前只重试MixLogin；业务和身份绑定未改，原生Mix、区服和H06仍未通过。

2026-10-16观察16：实际限定Restore成功，SDK本地通道再次接受，Mix封装字段及原生回调投影已恢复；观察器预定400后区服仍缺MixID。[证据](validation/h04-h06/client-observation-16.json)。现已准备独立本地Mix身份、严格SDK封装匹配和阶段专用MixLogin入口；Python294通过/1权限跳过，两种PowerShell各189项、真实受控进程自检及12类启动拒绝通过。新实例及实际预检见[接续说明](h05-local-mix-login.md)。本轮只验证原生Mix接受，区服仍404、网关/认证等后续阶段禁用；H05/H06尚未通过，下文为历史记录。

2026-10-16观察15：原生SDK通道登录已接受，独立配置POST/form四字段及本地六项响应已被实际客户端验证，随后出现真实Mix POST/form请求。观察器预定400导致Logout/ClearData，之后缺MixID的区服查询404；[证据](validation/h04-h06/client-observation-15.json)。用户后续Verify确认SDK缓存与创建时字节不同，先只读盘点当前变化，不覆盖或重做Apply。旧实例已受控关闭，Mix/区服/10039/10043尚未通过；[接续范围](h05-local-mix-login.md)。

2026-10-16观察14：用户未输入账号或点击登录；当前v2响应已收到，客户端仍单独请求配置并在失败后回退账号窗，未进入Mix。[证据](validation/h04-h06/client-observation-14.json)。官方成功参考也走该独立调用。当前新增固定公共配置处理器，响应只派生自已绑定的六项本地政策，无账号值；候选四字段POST/form未宣称已恢复。Python190通过/1权限跳过，两种PowerShell各135项校验、实际进程自检及8类准入负例通过。等待新实例上的实际客户端验证；H05/H06未通过。下文保留嵌入配置试验和更早历史。

2026-10-16观察13：实际TokenLogin启动成功，本地token及请求契约匹配，绑定响应HTTP200被客户端收到并进入LoginCallback；随后请求未开放的防沉迷配置，回退账号面板，无Mix。[证据](validation/h04-h06/client-observation-13.json)。当前只补源项目已有6字段的嵌入本地配置，未知35字段不造占位，不扩展未来阶段；新响应和旧制品分开保留。Python186通过/1权限跳过，两种PowerShell各134项验证及实际受控进程自检、8类准入负例通过；旧实例已正常关闭。下一次客户端验收仍待进行，H05/H06未通过；[当前步骤](h05-local-sdk-token-login.md)。下文按各阶段历史理解。

2026-10-15最新阶段：观察12之后的实际Verify确认SDK缓存仍与本地生成内容及归属一致。已准备 [SDK TokenLogin](h05-local-sdk-token-login.md)，只对当前本地seed的严格POST/form请求返回绑定成功响应，Mix仅观察/400，后续阶段禁用。Python回归186通过/1权限跳过，两种PowerShell各125项校验、实际受控进程自检及8类启动准入负例通过；新实例的实际Preview和FW只读核验通过。待原生客户端试跑，SDK/Mix身份接受与H06仍未通过。下文保留此前观察历史。

2026-10-14 已从 [暂停交接](handoff-20261013-password-captcha.md) 恢复。官方密码样本复核、验证码桥接及三张测试用户证书核验已完成；[观察11](validation/h04-h06/client-observation-11.json)确认 captcha/init HTTP 200，随后浏览器 ERR_UNKNOWN，本地服务未观察到 web 或账号登录请求。live-b 已正常关闭。用户已选择优先单个实验身份的本地登录态初始化与自动恢复，验证码浏览器修复后置。隔离用户盘点和获批的正常 profile 结构参考均已完成；本地 seed 已生成，初始化工具两种 PowerShell 各43项校验通过，真实 profile 已完成 Apply，root 核验归属、seed、工具及缓存 payload 绑定；[观察12](validation/h04-h06/client-observation-12.json)已证实客户端读取缓存并发送匹配token的POST/form请求，收到预定400后显示账号窗；实例已正常关闭。SDK身份仍未接受。新 token 请求阶段仅观察并拒绝，未开放 H06。当前路线见 [本地登录态实施记录](h05-local-token-bootstrap.md)，下文保留阶段历史。

本轮目标是当前 5.3.1 / app 307 / resource 321 的真实客户端接受链。完整副本、离线契约和合成 TCP 测试各自记录结果；它们不能代替本地客户端发送 10042、10200 的接受证据。G0 / G1 和大厅就绪仍未通过。

2026-10-14 本地登录态路线补充：实际测试用户盘点成功，2键/39值、3文件，无截断；[结果](validation/h04-h06/local-sdk-profile-observation-01.json)。正常 profile 的 [结构参考结果](validation/h04-h06/sdk-cache-shape-reference-observation-01.json) 恢复了 SDK prefs 的序列化结构，未导出或复用正式值。初始化工具 [验证](validation/h04-h06/local-sdk-cache-initializer-validation-01.json) 包含实际文件读写合成夹具及重解析拒绝，仍不能代替实际测试用户 Apply 或客户端读取证明。

## H04：副本已保全，用户及规则核验通过，流量边界待补证

源为 `D:\AetherGazerStarter\AetherGazer`，副本为 `D:\ag-local-lab\clients\5.3.1-307-321`。源启动器由用户正常退出后，工具于 2026-10-11 23:24:28—23:42:06（UTC+8）完成源前扫描、普通独立复制、副本扫描和源后扫描。三次扫描均为 70,800 文件、61,012,486,046 字节、563 目录，无遍历错误或 reparse/hardlink。逐文件路径、大小、SHA 一致；源前后无内容或被比较的元数据变化。

私有完整报告为 `desktop/qa/clone-preflight/h04-20261011-b/clone-report.json`。清单摘要：

| 清单 | SHA-256 |
| --- | --- |
| source-before.jsonl | 15662ffa2bec7c10cb4e9521d3eb26a2cdd62de0ea531a980e8070f333839204 |
| destination-verification.jsonl | 94c1c0623308400675010af6044b98638e84b51743160bfde0b47830b681fef7 |
| source-after.jsonl | 92a044dfdfd626f106d24c7589da62cf954f540ab782b16742ce23e3fe36800a |
| missing-resource-register.json | 1293780c47c56b24b2d07b72f548de2d04b848aa6f6c49245c335b75b02d350d |

首次失败记录保留在 `h04-20261011`。它在复制前因 Windows `lstat/fstat` 对 EXE 执行位、ctime 及目录 size 的不同读法误报。修正只排除跨 provider 的执行位/ctime 差异和目录 size，保留文件身份、大小、内容、mtime、属性等检查；同句柄 ctime 与目录成员名称摘要仍核验。相关合成回归已纳入正式 runner。

索引 65,494 条引用，76 个不同 hash 缺失，共 991,553,023 字节。逐项 startup / SDK / hall 必要性全部保留 unknown，首次触达或资源加载错误即停在对应阶段，不下载、不补空文件。实验 data/logs/saves 的 `5.3.1-307-321` 子目录初始为空；未复制正式账号或存档。该保全范围是普通文件内容与目录路径，不是含 ACL、ADS 的磁盘镜像。

原 HKCU、LocalLow 有正式 SDK 状态，因此复制目录不能完成运行隔离。用户已批准并创建独立标准用户，账户启用及归属报告已只读核验；真实 profile 和连接边界仍需验证。方案及账户脚本修复记录见 [用户状态隔离](h04-client-profile-isolation.md)。在这些条件完成前，H04 整包不标完成。

## H05：当前调用点恢复，SDK 入口仍有缺口

静态研究从当前 scripts 的 LuaJIT 指令、常量与子原型链接定位登录调用，不执行 Lua。10039 成功分支把 ip/port、server_id、timestamp 和 user_id/gstoken 传给下一阶段；10043 成功分支设置时间、用户基础信息后请求 10200。

官方正常轨迹的 10039、10043 result 均为 0，随后客户端分别发送 10042、10200。结合当前 `isSuccess` 与 `TipsCfg.get_id_list_by_define.SUCCESS` 的比较，支持当前正常路径的 SUCCESS=0 推断；这不是找到配置表数值或从历史 LOGIN 枚举推测。

开发模式存在内登录分支，但当前原生 SDK ID、直接启动的有效条件和 `UpdateInfoGet` 回调契约尚未运行证实。SDK HTTPS 请求/响应正文仍未知，没有通用成功响应或旧服务回退。完整调用点与未知项以 H05 专门契约文档为准。H05 整包未完成。

## H06：处理器与准入准备，真实接受尚未执行

`network/codec.py` 按固定当前 IR 实现字段存在性、嵌套/重复、64 位整数和有界正文压缩。官方抓包去重 238 帧全部解码并语义重编码一致；原始输入和实际执行源码在前后核对中未改变。该结果不要求重编码字节顺序与原流完全一致，也不证明所有数据值有业务意义。私有报告为 `qa/h06/codec-capture-b.json`。

`bootstrap/phase_runtime.py` 在导入业务和开放监听前核验运行时、搜索路径、环境、工作目录、入口、依赖模块及阶段制品；从已核验的同一批字节加载业务和数据。只启用本次声明能力，后续阶段禁用，不要求或接受大厅 LoginPlan/种子占位文件。[使用与边界](../../tools/runtime/README.md)。独立真实进程的合成准入探针通过入口替换、环境偏离、工作目录偏离拒绝及私有生命周期检查，见 `qa/h06/admission-real-b/report.json`。

`business/h06_session.py` 接受明确配置的本地身份，签发短期单次 ticket，校验账号、通道、服务器、版本和会话绑定；不接受任意账号，也不读官方身份。网关观察模式到 10042 停止，不发 10043；认证模式到 10200 边界停止，不推大厅数据。非法输入关闭对应连接，不猜官方错误码。初始头部仅支持已观测的 marker 8 / index 0 / server_index 0，不把首连情况扩展为通用 echo 规则。verify_timestamp 等实验值明确由本地配置/时钟提供，仍须真实客户端验证。

`business/h06_service.py` 是独立 loopback 阶段入口，启动时再校验本阶段处理器、tuple 与身份数据，私有 stdio 支持 READY、status、shutdown。它尚未接入桌面按钮，也不提供 SDK 或初始化业务。监听成功、发出 10039/10043 均不能记作客户端接受。

首次整合回归运行 147 项，146 通过、1 项因本机无目录符号链接权限跳过，0 失败/错误；私有报告 `qa/h06/python-tests-a.json` 绑定当时源码。此报告早于 H06 service 与 session 的最终整合，不覆盖后来新增文件；最终回归另行保存。

随后在独立源码快照 `D:\ag-local-lab\validation\h04-h06-clean-20261012-b` 中完成整合验收，未复制本地 QA、依赖目录或运行日志；使用固定 H02 解释器运行 163 项，162 通过、1 项因目录符号链接权限跳过，0 失败/错误。报告绑定 105 个源码文件，包含实际业务模块及根 package，运行前后源码未变；回归结束时与工作区源码哈希一致。该快照早于下文防火墙校验修复，不作为后续脚本版本的验证证据。

可提交的复核材料位于 [验收摘要](validation/h04-h06/summary.json)、[163 项 Python 回归](validation/h04-h06/python-tests-163.json)、[238 帧契约复核](validation/h04-h06/codec-official-238.json)、[真实隔离进程的合成准入](validation/h04-h06/phase-bootstrap.json) 与 [76 个缺失资源登记](validation/h04-h06/missing-resources-76.json)。它们不包含原始抓包正文或正式身份，源哈希对应各自执行时刻，不能替代实际启动检查。当前工作尚未提交推送，没有本轮 CI 运行证据。

2026-10-12 首次防火墙应用在创建游戏规则后，因 `::/128` 被 Windows 规范化为 `::` 而误报校验失败；另两条规则未创建，归属报告仍为 applied=false。修复仅接受该等价表示，并在精确核对归属及全部现有规则后支持部分应用接续。Windows PowerShell 5.1 下 13 项规则/归属校验回归通过，没有防火墙写入；对本机游戏规则的只读校验通过，剩余缺失规则仍拒绝启动准入。详细记录见 [用户状态隔离](h04-client-profile-isolation.md)。

## 下一次阶段试跑

防火墙恢复已由用户执行，三条规则现经只读 Verify 核验，归属报告 applied=true。首次真实 profile 探针已取得正确测试用户 SID、Known Folder 与空游戏状态，客户端仍未启动；父脚本未可靠取得退出码而报错。已改为直接持有进程创建句柄，补充明确的退出状态报告，并通过四项辅助进程回归。完整跨账户 Probe 生命周期仍待本机重跑；旧记录及修复边界见 [用户状态隔离](h04-client-profile-isolation.md)。

用户重跑后的 `7200b5e3-4de5-4b27-b33a-b0008769236e` 已核验 helper_exit_code=0、正确 SID / LocalLow、空 HKCU / 游戏目录、无父子失败报告，完整 Probe 已通过。三条规则再次只读核验通过。该次 Probe 未启动客户端，不计作 H04 整包或 H06 接受通过。

先完成独立 Windows profile、程序路径及网络边界核验，在不输入正式身份的前提下观察最早启动/SDK 阻塞。SDK 未知项按具体失败补证，无法从现有材料确定的改动继续 grilling。再用网关观察模式取得真实 10042，最后开放认证响应取得真实 10200。每轮绑定新的 run ID、实际源码/制品清单和启动检查；原目录/正式 profile 不作为写入目标。

截至第二次真实客户端启动后，累计执行次数为 2。10039 本地接受与 10043 本地接受均仍为“未执行”；SDK HTTPS 配置未成功。用户目录归属已核验，网络有效边界仍无逐流证明。

## 首次 Observe：停在 SDK 启动网关信息请求

run `d851516e-6db7-408d-b1bd-05e7dbc2419b` 已由用户完成本机凭据输入并启动核验副本；helper_exit_code=0，子进程 SID、profile 和 LocalLow 匹配测试用户，启动前游戏状态为空。画面显示 40014“连接版本服务器失败”，信息 -1009。脱敏结果与输入记录哈希见 [首次入口观察](validation/h04-h06/client-observation-01.json)，原始日志保留实验目录，不入仓库。

`GatewayNode.RequestClientInfoByGMSDK` 经 `YsGMSDKN.GetGatewayInfo` 请求 `https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=base&version=307`。日志记录 curl error 7、Cannot connect to destination host，随后 `GatewayNewCallback` / `OnGateWayInfoGet error` 弹窗。日志标签为 `YSGMHttpRequest post:`，调用栈却为 `YSGMHttpRequest:Get(...)`；暂不认定真实 HTTP 方法，也未取得响应正文。这是早于 10038 的启动配置边界，不能当作本地 TCP 会话失败。本次尚未启动 SDK 服务或本地路由。

更早的 PCLauncherBridge 通知原生启动器出现 Connection refused，但客户端继续到上述请求，故不把启动器桥接列为已证实的当前首个硬阻塞。错误弹窗加载伴随 I18N 脚本缺失 / serialization layout 警告，退出时伴随 SDK UnInit 的 NullReferenceException；尚未对应到 76 个缺失 hash，不修改其 unknown 判定。

日志已有 NotifyEXEExit / SDK UnInit；读取时三个副本 EXE 均无活动进程，代理未强制终止。副本与原目录的 EXE、当前 scripts 哈希仍与基线一致；这是运行后的关键输入核验，未重做全量 70,800 文件扫描，也不是事前启动准入记录。连接失败与防火墙阻断相符，但没有 WFP 或当次抓包证明每个流量均被阻断，网络隔离有效性仍保留限制。下一步先恢复当前启动配置响应契约，再设计精确的本地路由试验。

## SDK 路由探针与第二次 RouteObserve

已独立匿名查询本次 base 配置，得到六键 JSON 的有限响应形状，未取得原生 SDK 接受证明。详见 [SDK 契约补证](h05-sdk-entry-contract.md)。已实现仅记录固定主机 CONNECT 并返回 502 的 loopback 探针；不转发 HTTPS、不输出身份、不提供 SDK 成功响应。

51 项网络回归通过；真实隔离进程完成入口/依赖/运行时准入、实例绑定、自检 CONNECT、受控关闭与端口关闭。首次准入拒绝记录保留，补齐实际间接依赖后重试通过。辅助进程/路由计划十项回归在 PowerShell 5.1 和 7.6.5 均通过。各报告绑定各自被测源码，既有 163 项报告不扩展覆盖新探针。

该次运行前计划已由 2026-10-12 第二次真实 RouteObserve 执行；结果见下方“第二次 RouteObserve 结果”。真实 CONNECT 只确认本地代理路由尝试及 502 失败，不代表 SDK 配置数据被接受。


## 第二次 RouteObserve 结果

run `efac80bc-f8a8-41e8-934d-9c4fa29b5a40` 已完成真实客户端启动。helper_exit_code=0；profile、SID 与 LocalLow 匹配先前核验的测试用户。启动时该测试 profile 与游戏 HKCU 状态已存在。本次客户端使用进程环境代理。

脱敏输入、Player.log、固定主机 CONNECT 事件的实例关联与规范化哈希、私有 phase manifest 绑定及白名单字段见 [第二次入口观察](validation/h04-h06/client-observation-02.json)。唯一匹配事件为固定主机的 `proxy_route_observed`，connection=10；事件 instance 与客户端记录相同。Player.log 记录 curl error 56、CONNECT tunnel failed、response 502，随后 `OnGateWayInfoGet error`；NotifyEXEExit 与 SDK UnInit 均有日志。该证据说明真实客户端采用了本地代理并到达固定主机 CONNECT，但未取得 SDK 成功配置数据。

SDK 未通过；本地 10039 与 10043 均未执行，大厅未就绪。没有 WFP 或抓包证明每条流都被阻断，不宣称防火墙逐流验证成功。事件 JSONL 可能继续追加，本记录只绑定固定匹配事件，不为动态全文件提供哈希。

随后已完成固定主机 HTTPS 证书准备，用户批准并导入测试用户 CurrentUser Root。实际 helper 退出 0、测试 SID 与指纹匹配；AnnaC 和 LocalMachine Root 的同指纹数量均为 0。方案及精确撤销见 [HTTPS 试验](h05-https-trust-experiment.md)，应用哈希记录见 [证书应用证据](validation/h04-h06/https-trust-applied.json)。当前 SDK 原生 TLS 接受仍待执行，证书导入不计作 SDK 通过。

TLS base 单阶段探针已完成 62 项网络回归与真实隔离进程自检，使用实际证书和当前匿名配置正文，入口 / 依赖 / 环境 / 制品校验在监听前完成；正常关闭退出 0，端口关闭。新 BaseObserve 启动器要求活跃实例和完整绑定、第二次匿名观察、实际测试用户证书只读 Verify，以及原目录 / 副本四份关键输入及三份 EXE 校验。19 项辅助进程/阶段计划回归及活跃健康三项校验均通过。第三次真实客户端启动已完成；客户端停在初始化界面，随后由用户强制关闭。服务确认 TLS 建立并发送基础配置响应，但客户端只解析基础配置，SDK / 业务 / 大厅未通过，10039 / 10043 未尝试。脱敏结果见 [第三次入口观察](validation/h04-h06/client-observation-03.json)。
## 第三次 BaseObserve 结果

run `b0b88212-948f-4fa3-b707-b54a9365acfe` 于 2026-10-12（UTC+8）完成。helper_exit_code=0，关键副本输入核验通过，客户端与先前核验的测试 profile 及 TLS 信任验证匹配。客户端记录对应实例 `7bd1116d-b531-47b0-8ee2-063b2da6bbc4`，阶段清单 SHA-256 为 `15e5f598cb654e5fbf48776f995082d89be114b29abb592dfebb91cec32000ee`，入口 `v5_server.business.h05_tls_base_probe` 的模块 SHA-256 为 `e8d9240c7ad31e12e93d7406542842fa0872c49362d6f213d495a3d1bad8d5d6`，bootstrap SHA-256 为 `68e3712177504f6d4e69e15f76e9091414584024c461868f4ee62a306093915a`，基础响应 SHA-256 为 `5b196d306d21eea522611864434960fdf1f954008b09260fe748bfd1ebd5130b`。信任验证 run `23f83fda-d0e8-4c72-8d63-873b1e91c3dd` verified=true，结果 SHA-256 为 `1ee6fd6048d788e700321939c9dccc0440625cffc326e61f9b0445327c39af92`，证书 DER SHA-256 为 `963f076f38e90d52d01f4970b5af4f6f048a0ac76d1303463976ca171735aa78`。

Player.log 共 501001 条物理 LF 行（末尾 LF 作为终止符，不另计一行）。基础配置 JSON 位于第 195 行，六项配置位于第 210–255 行；SDK 初始化、notice/current-info、game-config/info、协议 UI、update-version/latest 分别位于第 303、449、518、562、783 行。用户已接受协议 UI。基础配置接受为 true，但客户端没有完成 SDK 初始化；初始化错误始于第 873 行，异常标记位于第 903 行。

TLS 服务事件记录了同一实例上的 connection 10 TLS 建立及基础配置响应发送；connections 11–15 各收到通用 HTTP 400。事件没有主机字段，不能把这些 connection 分配给具体 endpoint。动态 JSONL 的完整快照 SHA-256 为 `6d9168bb29265b779dc0a9d4c0af8c3c7351e622f3c41e31e30a6454aa22045a`，所选 8 条事件的规范化哈希见脱敏报告。探针服务最终 graceful shutdown exit code=0、listener closed=true、forced termination=false；此状态不表示客户端正常退出。

客户端一直停在初始化界面，用户随后强制关闭。运行记录没有客户端退出码；Player.log 中的清理记录不证明客户端正常退出。SDK、业务及大厅均未通过，真实 10039 / 10043 均未尝试。无本次 WFP 或抓包证据证明所有流量逐条隔离。

root 复核了实际准入清单、全部七个模块的当前哈希及启动时测试用户证书 Verify 记录；服务 stderr 为空。随后用户已完成正常官方启动采样，结果见下节；[准备证据](validation/h04-h06/official-sdk-sampling-preparation.json) 保留执行准备时的历史状态，不代表 SDK 通过。

## 正常官方参考：版本响应与回调映射已恢复

用户完成 `start-official-sdk-sample.ps1 -Mode Capture`，报告登录后、进入主界面前退出。该次运行使用正常官方用户状态，仅作成功契约参考，不增加隔离客户端累计启动数（仍为三次），也不计为 H05 / H06 本地通过。

root 独立核验原始日志、采样脚本、五份当前客户端输入及物理 LF 行号。第 1074 行是 `errorCode` 为字符串 `"0"`、`data` 为两元素数组的版本响应；第 1080 行的 `UpdateInfoGet` 回调，其 `info1` / `info2` 分别为前两项的 JSON 字符串。数组顺序、字段类型和两项语义相等关系均已验证，SDK 随后结束初始化。脱敏摘要见 [官方成功参考](validation/h04-h06/official-sdk-observation-01.json)，账号、设备、令牌及网关端点值仍仅保存在受限本机目录。

热更项明确为字符串 resource `321` / versionName `v5.3.1` / matchedAppVersion `307`。对应资源索引在原目录和副本中均为 7,341,633 字节，SHA-256 `35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda`；不再使用旧版本推测。提取器只输出这一版本响应及回调形状，不输出登录响应或正式账号数据。

下一次阶段试验拟增加固定 `open.ys4fun.com` 的版本 GET，监听仍仅为 loopback SDK；网关、认证、初始化及大厅禁用。用户已单独批准并完成新增叶证书仅向测试用户导入，实际 token / DER / 归属及退出 0 已核验；具体准入、检查和撤销见 [SDK 启动试验](h05-sdk-startup-experiment.md)。真实客户端接受 10039 / 10043 仍未执行。

## 第四次 StartupObserve：SDK 初始化完成，资源索引请求阻塞

run `4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28` 已由用户执行。当前版本响应被客户端接收：物理 LF 第 1079 行的正文 hash 与启动准入制品一致，第 1085 行 `info1` / `info2` 解码后分别等于两项数据，第 1104 行明确记录“结束初始化 SDK”。基础配置、当前版本与原生回调映射接受已证实；这不表示本地登录或完整 H05 通过。[第四次脱敏观察](validation/h04-h06/client-observation-04.json)

随后请求 `voice_package_list_307_321.bytes`，因当前服务拒绝两个 CDN 的 CONNECT，出现 40026 下载语音包信息失败。用户点击取消，日志退出 VoicePackagePrepareNode 并推进到 HotfixDiffNode；因此本次能用客户端原有流程跳过语音下载，但不宣称语音材料齐备。只读查找在三个可访问的限定来源中未发现该目录文件，测试用户 profile 的直接查找受权限限制；不造空语音清单。

接下来的 40022 是必需 `assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes` 的请求失败。第 1947 行请求、第 1981 行 curl 56 / CONNECT 400，与新截图“下载版本信息失败”一致；不是重现旧 SDK 版本回调失败。该索引和 AssetHash_Info 在原目录及副本中均为 7,341,633 字节，hash `35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda`。无需据此下载、改写或替换 76 项缺失资源。

两张截图、用户取消及退出操作与日志阶段一致；没有客户端退出码，不声称正常退出码 0。两套证书在此次实际测试 token 下 Verify 成功，五项关键输入运行后原目录 / 副本哈希仍匹配。客户端累计隔离启动数为四次，真实 10039 / 10043 未执行。服务已在私有 status 再次核验身份后正常 shutdown，退出 0、stderr 0、exclusive bind 确认端口释放。

下一轮计划仅将当前版本响应的 `data[0].downloadUrl` 改为 loopback 资源根，通过已捕获、准入哈希验证的索引提供固定 GET / 单区间 Range；版本、flags、assethash、其他元数据和安装项均保持。无需增加证书、修改 hosts / 代理设置 / 防火墙，语音目录未知仍明确拒绝；客户端是否接受 HTTP loopback 及后续是否请求缺失资源，继续以实际日志判断。具体方案见 [资源索引试验](h05-resource-index-experiment.md)。

## 2026-10-12 恢复：资源入口已准备真实观察

root复核旧资源路由，确认本地文件优先及续传机制可复用，229/311清单不能替代321。当前索引MD5与文件名后缀相等；新增资源服务保持固定当前文件、只开放有限loopback入口。此前真实制品自检已核对九模块/3910运行时文件的准入，完整索引及区间重组、两套TLS/响应、未知语音404、受控退出和监听释放通过，见 [自检](validation/h04-h06/sdk-resources-probe-selftest.json)。

新增13项行为回归并入网络/实验工具113项，全部通过、零跳过，源码前后匹配。新启动器把可读取的证据、信任归属/工具和关键客户端输入校验移到凭据提示前，保留子进程实际测试token验证及启动前再次健康检查。PS5.1/7各37项计划、静态绑定及活跃身份验证通过；详见 [资源试验及证据](h05-resource-index-experiment.md)。没有新增系统信任、网络规则或UI功能。

短时资源阶段live服务和绑定新20字段计划已准备，等待用户本机输入测试用户凭据执行ResourcesObserve。真实客户端累计仍四次；本地10039/10043尚未尝试，大厅未通过。此前 [handoff](handoff-20261012-resource-index.md)继续保留暂停时的历史状态，当前状态以本节及新运行记录为准。

## 第五次ResourcesObserve及有限拒绝诊断

run `c11da094-cbb9-4191-abf6-638cf1ee3702`由用户执行，报告任务前设备曾重启，客户端卡初始化后强制关闭。实际两套证书在测试token下Verify、同一SID/profile、五项原目录/副本输入及三条网络规则仍核验通过。SDK版本URL查询形状通过离线parser，但实际HTTP400，回调空引用；服务未发update响应，日志没有SDK初始化结束或资源索引请求。本轮没有证据要求重新配置持久用户、证书或规则。[观察05](validation/h04-h06/client-observation-05.json)

原临时服务在重复私有status后正常shutdown，退出0、stderr0、监听释放，旧计划保全。根代理为拒绝添加固定原因码和已知请求类别，保留既有接受边界及隐私限制；116项网络/实验工具回归、当前制品自检、PS5.1/7各37项新实例检查通过。新短时诊断实例及绑定计划已准备，等待同一隔离客户端再观察一次，完整说明及新证据见 [资源试验](h05-resource-index-experiment.md)。真实累计启动数目前为五次，本地10039/10043尚未尝试。

## 第六次观察：有界并发缺陷已复现和修复

用户运行 `ba786432-73e9-48c1-849f-178783c9e035` 后等待一分钟关闭，仍卡初始化。版本CONNECT报400、未进入TLS版本解析；其余4个open TLS拒绝原因均为其他请求。当前5类初始SDK调用与旧4槽容量冲突，容量拒绝分支无日志；实际该次版本拒绝由容量触发是推断。根代理以旧live-b入口相同SHA的源码独立运行同一回归，确证第5条版本CONNECT会被拒，修复后5路成功而第9路仍有界拒绝并记录原因。[观察06](validation/h04-h06/client-observation-06.json)

只将资源试验入口容量改为8，早期base/startup仍4，未知接口和身份规则未放宽。118项网络/实验工具回归、当前真实制品自检及PS5.1/7各37项新绑定检查通过，修复前后证据见 [资源试验](h05-resource-index-experiment.md)。临时live-b已受控关闭、旧计划保全，新live-c及绑定计划等待用户复测。累计真实启动数仍为六次，资源入口和本地10039/10043尚未实际接受。

## 第七次观察：当前索引接受，抵达登录界面

run `1430f17e-c711-4ef3-aa58-3d697cd31549` 已由用户完成。语音更新失败后点击取消，过场动画后抵达登录界面，随后关闭客户端。用户进一步确认这是有账号/手机号/验证码输入框的SDK登录面板，未确认游戏标题界面。根代理核验同一测试用户/profile、实际测试token下两套证书Verify，以及运行后原目录/副本五项关键输入；详情见 [观察07](validation/h04-h06/client-observation-07.json)。

Player.log 为165,349字节、4,249条物理LF行，SHA-256 `c6e6e0e0be7121128f10c899085a6c1e2dba7018321bee59c4a6cf777ff72d0b`。物理LF1080正文hash匹配准入的loopback资源版响应，1086回调info1/info2与两项正文语义相等，1105结束SDK初始化，无NullReferenceException。1792请求当前321索引；同实例connection24返回206，区间0–7341632、完整7,341,633字节。1832记录差异比较0、本地和服务端buildCode均321，1838记录65,417个可复用本地文件，1844结束差异更新，1896结束差异验证；随后进入游戏启动及SDK环境登录流程，与用户画面一致。行号按LF计数，未使用会额外拆分其他控制字符的splitlines。

该次证明资源入口和当前索引解析接受，不证明所有资源齐备或语音下载成功。76项缺失资源必要性仍未知；本次未请求其补齐，也未伪造语音清单。副本AssetHash_Info仍匹配当前索引，记录时AssetHash_Temp已不存在。未观察到登录动作或本地10039/10043，完整H05、本地H06和大厅仍未通过。累计隔离客户端启动数为七次。

用户已确认客户端关闭；根代理在再次核验live-c私有status的instance/manifest后正常shutdown，服务退出0、stderr0、exclusive bind确认监听释放。日志3907有NotifyEXEExit，但没有客户端退出码。原资源阶段计划现已失效，下轮需新的受控实例及实际绑定。后续若要求保留客户端运行，须在试跑指令中提前明确；未特别说明时观察后关闭即可。

## SDK登录请求的下一轮观察已准备

根代理复核官方参考的Token恢复/Mix登录/区服选择形状，以及LoginAction的tostring账号流，发现现有H06实验前缀与数字SDK身份不兼容；账号密码请求仍无当前证据，详见 [契约补充](h05-sdk-entry-contract.md)。未复制正式身份或原服务的任意账号成功逻辑。

资源探针仅增加三条已知登录路径的固定拒绝类别；非零正文继续400、未知接口仍拒绝。当前118项回归、实际制品自检、PS5.1/7各37项新实例绑定检查通过。live-d和新20字段计划已准备，旧live-c计划保全。[下一轮说明](h05-local-login-request-observation.md)要求只尝试一次专用无效账号密码，观察后关闭，不需要保持客户端运行；没有账密入口则直接关闭报告，不尝试手机号/短信。真实累计仍七次，SDK身份和本地10039/10043仍未通过。

## 第八次观察：手机号密码界面，验证码初始化被拒绝

run `efe44f17-c1a8-4396-b6f2-0f4dda677c54`由用户执行，截图确认SDK密码登录的账号栏为+86手机号。此前提供字母账号不适合该字段，后续实验输入改用专用11位手机号格式，仅作隔离密码登录观察，不触发短信或使用正式身份。[观察08](validation/h04-h06/client-observation-08.json)绑定截图hash、原始日志hash、实际清单、两套测试token证书Verify和运行后五项受保护输入。

本次仍完成SDK初始化、当前321索引及差异验证；Player.log为168,934字节、4,308条物理LF行，SHA-256 `8e9e50e3013af37df7b7de9adac512adfeb64ab92791cf7cde569061320b5a0d`。LF3833明确进入LoginByPwd，3862为GetCaptchaInitData，3872请求`open.ys4fun.com/sdk-api/pass/captcha/init`，3902记录SDK errorCode400。没有后续账号密码登录请求。因此点击已触发请求，“无反馈”的已知链路停在验证码初始化；不能仅把它归因于手机号格式。

既有固定分类未包含captcha，通用other拒绝不能事后按connection归到该路径，HTTP方法及请求/成功响应结构仍未知。官方成功参考只走Token恢复，无captcha样本；旧服务的离线Geetest默认成功不是当前契约。先补当前请求形状观察，保持失败响应，取得字段和编码后再选择可靠成功响应的取证路径。

读取时游戏进程已不存在，LF3952有NotifyEXEExit，客户端退出码未知。根代理核对live-d私有status身份后正常shutdown，退出0、stderr0、监听释放；旧计划已失效。本地10039/10043仍未尝试，真实累计启动数为八次。后续若需常驻会提前说明；当前不需要保持客户端运行。

验证码拒绝诊断现增加有界正文形状观察，仅固定路径、已验证头和非零正文拒绝分支，8KiB/5秒；只输出已知字段名/类型及未知字段数量，保留原400，不转发或提供成功身份。根代理复核后121项相关回归、真实制品自检及PS5.1/7各37项新实例验证通过；[准备及操作](h05-local-login-request-observation.md)。旧live-d计划保全，新live-e和20字段计划已重新绑定。下一次使用手机号格式`13800000000`及实验密码，仅点密码登录一次，30秒后关闭；不保持常驻，不触发短信。本地H06仍未执行。

## 第九次观察：验证码请求结构已恢复，转向正常密码登录补证

用户完成run `fad2dd2b-892f-452e-ae2d-cd77e026b097`，报告点击后SDK面板进入disabled状态。Player.log为169,530字节、4,318条LF，SHA-256 `4f59a76d08680971833a36919a9dbce897b415f661b7fc124f66385ddb9545ce`。LF3845进入LoginByPwd、3874为GetCaptchaInitData、3884请求captcha/init、3914报SDK错误400，没有账号密码请求。[观察09](validation/h04-h06/client-observation-09.json)

同实例connection31的形状事件确认POST/form/118字节，仅appId/timestamp/nonce/signature四个字符串字段、未知字段0；随后同connection的header-content-length拒绝400直接关联，不再按通用other推测路径。没有手机号、密码、账号或设备字段；字段值被丢弃，没有转发。本轮支持客户端停在验证码等待链，不证明原生UI为何没有恢复点击，也不把disabled归为号码格式失败。

实际两套证书Verify、profile及五项原目录/副本输入仍匹配；根代理重新核对live-e私有status后正常shutdown，退出0、stderr0、端口释放。客户端退出码未知，日志有关闭回调，读取时未运行。当前资源计划已失效，隔离启动累计九次；本地SDK身份、10039/10043和大厅未通过。

一次只带公开appId和本地生成时间/nonce、不带签名或身份的公开POST返回HTTP200/errorCode50013，无成功data；[匿名结果](validation/h04-h06/public-captcha-unsigned-01.json)。用户确认无现成密码成功日志，但明确愿意正常登录采样，并确认已有Token需要原生退出后走密码登录。已增加官方采样Purpose=password-captcha，PS5.1/7的Preview/PrepareOnly与26项lab回归通过，未启动客户端。操作/抓包条件见 [正常密码补证](h05-official-captcha-sampling.md)。这是官方契约参考，仍不构成本地H06接受。
