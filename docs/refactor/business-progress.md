# 业务接入准备进度

2026-10-19 G1 收口：用户确认已实现大厅和角色详情流程、退出重登及服务重启后的持久化可用；两轮实例与固定业务组合、正常退出和输入保全经独立复核。偶发登录 404 不阻塞主流程，76 项未触达资源仍为 `unknown`。[G1 验收](g1-hall-acceptance.md)与[汇总证据](validation/h08/g1-hall-01.json)。后续桌面优化遵循独立“启动服务”／“启动客户端”入口，开服不自动打开游戏。GM 仅完成[能力与开发分期评估](gm-capability-plan.md)，本轮不修改游戏数值。下文未通过 G1 的表述和包／revision 数字属于各自记录时的历史状态。

2026-10-19：本轮仅完成桌面组件库迁移，没有扩展游戏 RPC 或重新导入快照。`@lingyzh/ui@0.6.4` 保留法式配色，左侧改用专用列表，左右独立滚动，并复用库内置文档。最终包 19 项基础／27 项真实服务控制、23 项服务台／9 项库文档检查通过；实际存档 v7 / revision 104、39 条角色交易，验收字节保持，实例已正常关闭。[换库验收](h08-lingyzh-ui-migration.md)、[当前证据](validation/h08/lingyzh-migration-01.json)。用户两轮原生试跑正常，控制报告证明两次不同实例正常停服；具体设置值与奖励防重未独立比较。下方旧版包及 revision 保持历史含义。

截至 2026-10-18（UTC+8）。

重构工程已整体迁入 `D:\ag-local`，原 Alpha-Persei-Cluster 的 `codex/refactor` 工作区恢复到分支创建时的 `83c03f1`。代码、计划、候选 schema 与本地 QA 材料已保留；迁移核验见 [目录迁移说明](directory-migration.md)。下文既有记录中的采样时间及来源路径保持历史含义。

对 `7aea8f0` 的独立复核已形成 [5.3.1 大厅推进计划](../plan/AG-Local_531_Hall_Execution_Plan_v1.0.md)。P0 H01—H03 已完成本地及远端验收：修复 TS 监督器迟到退出清掉故障的问题，建立独立且锁定的 Python 工具环境，将离线匹配工具与合成测试迁入源码，并核验实际 CI 成功。结果、源码绑定和 CI 记录统一见 [P0 验证记录](p0-validation.md)。G0 / G1 仍未通过。

## 当前路线与结论

H08桌面接入已推进到实际业务控制：产品改名**Masurca Regulus**，法式组件库／浅深色预览先行验收后，默认总览通过独立监督器管理隔离Python。真实机器控制和开发态Electron两次按钮启停通过，存档v7/revision92、35条交易保持，材料页保留独立诊断。[H08执行与边界](h08-relogin-acceptance.md)、[用户操作步骤](h08-desktop-operation.md)。最终H08／G1仍等新桌面下的原生完整重启、设置恢复与日志复核；下文诊断按钮／手动入口起点为历史记录。

最终Windows包22项业务控制和19项基础验证通过，运行中关闭应用已实际确认受控停服；85项TS／44项Python、21项组件检查通过，1项符号链接权限跳过。[本地验收及源码／包绑定](h08-local-validation.md)。收尾服务关闭，用户通过`Start-Masurca-Regulus.bat`自行打开应用并开服；H08／G1原生步骤尚未执行。

2026-10-18集中试跑已完成。[观察20](validation/h07/native-observation-20.json)确认普通赠礼9次、信赖赠礼2次、升级1次及普通周常领奖1次成功；同一客户端在报错后用旧游标259重新认证、初始化至455，随后关闭重开的新连接从0初始化至196。用户确认游戏内直接重登成功。当前实际v7存档revision92、35条交易，原18条交易完整保留。关系网剧情仍有12002的 `progression-story-not-supported`，H07尚未关闭。

已交付[手动服务入口](manual-local-service.md)：用户双击 `D:\ag-local\Start-Local-Service.bat`，等待Service ready，再使用原InitializationLogin命令。每次自动核对已批准运行制品并安装全新实例绑定，存档与SDK身份保留；终端支持status、stop和Ctrl+C，单次最长1小时。[手动入口验收](validation/h07/manual-service-01.json)记录定向测试、双PowerShell检查及实际启停。本次收尾服务关闭，由用户自行开服。桌面按钮仍未接入真实业务，H08/G1不提前关闭。下文批次26及更早的实例、窗口与候选状态均为历史记录。

2026-10-18当前批次26已修复跨角色普通赠礼缺省档案，以及同一客户端断线后10042沿用旧游标被拒绝的问题；补齐27角色的信赖升级奖励库存归属，并批量接入抓包中的28010周常领奖。[范围、证据与集中验收](h07-role-generalization-and-relogin.md)。实际存档副本已验证9个缺失档案赠礼、周常领奖、196初始化provider编码和重开一致；368项关联回归无失败／2权限跳过。随后因自检事件断言调整补跑13项及受控进程自检，双PS各544项。实际v7/revision67与18条交易保持不变。**按用户要求保持服务关闭，新候选未激活；回来后重新建立并绑定实例，不能沿用下文旧实例。** 新增功能与直接重登待原生复核，H07/H08/G1未关闭。以下批次25及更早记录均为历史状态。

2026-10-18本批已恢复角色详情官方采样445个业务帧，成组接入普通／信赖赠礼、升级、普通与后续剧情、CG查看／批量领奖及27角色精确轶事奖励。[本批契约](h07-role-detail-completion.md)。最终Python314项无失败／2跳过、双PS各539项、完整账号副本迁移与31模块／38处理器的受控自检通过，实际新功能的原生验收待用户试跑。启动状态见[当前交接](handoff-20261017-h07-initialization.md)顶部。以下准备24及更早实例均为历史记录。

[观察18](validation/h07/native-observation-18.json)确认普通心链跨角色阅读八次成功；实际存档v6/revision46。新首拒绝为信赖赠礼73012，旧实例23已受控关闭。当前已完成[角色赠礼候选](h07-role-detail-gifts.md)：73012/73014及v7交易持久化、27角色规则、普通货币奖励和升级门槛；相关Python290项无失败／2跳过、双PS各515项、隔离副本迁移和受控自检通过，见[准备24](validation/h07/preparation-24.json)。新赠礼原生接受、950xxx专用奖励、普通好感RPC及其他剩余角色档案接口仍待完成。用户已同意一次九步补采；当前没有活动服务，实际存档／旧DATA／SDK身份未改，候选未激活。以下实例和有效期保持历史含义，当前状态以[交接顶部](handoff-20261017-h07-initialization.md)为准。

[观察17](validation/h07/native-observation-17.json)确认服务重启后初始化与角色信息链执行，但换角色读取新文本触发14102许可拒绝，实际v6/revision36存档未变。现已依据当前完整bundle恢复统一好感判定，覆盖63档案／315文本槽，并按持有角色形态、共享档案和好感阈值派生许可，无须逐角色写处理器。[通用心链规则](h07-archive-text-rules.md)。关联236项Python无失败／2权限跳过、双PS各502项及受控进程自检通过。新增模块纳入25模块启动绑定；配置、存档格式和全部账号快照保持。旧实例22已关闭，新规则原生多角色阅读与重登待验证。

最新[观察16](validation/h07/native-observation-16.json)确认实例21的两次试跑均完成大厅初始化：月卡及七日签到首轮成功、重登不重复领取，v6存档revision34→36，没有游戏业务拒绝、404或Lua异常。该实例已通过身份status、受控shutdown、stopped、exit0、stderr0及三端口独占重绑核验关闭。百宝箱凭证纳入后续商店工作包，当前账号无购买权益，不添加虚构状态。[连续奖励契约](h07-continuous-rewards.md)。

现在进入[H08重登验收与必要壳接入](h08-relogin-acceptance.md)。相同运行代码的新实例22已启动并更新绑定，磁盘存档仍为v6/revision36且字节不变，实际PowerShell5.1 Preview和三条网络规则Verify通过；[预检22](validation/h07/preflight-22.json)记录保守至13:08（UTC+8）的本轮窗口。完整服务重启后的原生恢复和桌面业务按钮接入待完成，G1不提前关闭。当前桌面按钮仍为诊断worker。

[源项目issue6核对](upstream-issue6-assessment.md)确认当前启动前绑定及307/321固定契约已防范其中主要风险；网站启动器接口尚不在当前直启链范围，不采用311活动数据。新增正确摘要下空版本data的语义拒绝回归，相关11项测试通过；业务运行模块未变，本轮复用既有全量回归，未重复570项及双PowerShell合成检查。以下各实例与测试数为历史时间顺序，不作为当前实例状态。

实例20的原生试跑已确认 `11010(activity_id=3)` 首次领取成功，`17023/11011` 回包被客户端接受，实验存档 v5/revision34 记录了当日 `20002 × 1`。客户端随后自动发送另一笔 `11010(activity_id=4400101)`；旧处理器拒绝七日签到并导致退回登录。实例20已按 UUID、manifest 与受控 shutdown 核验后关闭，旧绑定不可继续用于试跑。已有正式账号抓包还显示这组自动领取包含 `34024/34025` 月卡领取。现已按当前 321 资源与该抓包成组接入三类奖励，隔离副本核验 v5→v6 迁移保留首次领取和所有旧设置；[Python 全量回归26](validation/h07/python-regression-26.json) 570 项无失败、3 项权限跳过，受控进程自测通过连续领取和重开。实例21已在受控启动后把实际实验存档迁为 v6/revision34，安装新绑定；双 PowerShell Preview、服务健康与网络规则 Verify 均通过。[预检21](validation/h07/preflight-21.json)记录了实例身份和保守至 12:42（UTC+8）的试跑窗口。新实例尚未原生验收，H07/G0/G1 不据离线结果宣称通过。[连续登录奖励契约](h07-continuous-rewards.md)。下文实例与测试数字为历史记录。

第三批已按用户确认的托特「约会还是取材？」实现12002普通剧情完成、14104普通剧情已读、73020首次信赖、73016关系网条件组，共4个请求。完成与阅读共用账本，首次心情持久化，关系网以当前配置/绑定快照条件加运行时信赖层级校验；不发奖励、不接赠礼/升级/领奖。当前武器换算上限经当前函数核实为60，未照搬旧猜值。[本批范围与集中清单](h07-progression-extension-batch.md)。

Python回归22为527项（524通过/3权限跳过）、双PS各483项；实际受控自测通过四个请求、重复提交、序号与三次必要写盘，并已正常关闭。两进程[恢复02](validation/h07/progression-store-restart-02.json)通过。实际存档提前迁移的路径隔离偏差已保留[事件记录](validation/h07/progression-store-restart-incident-01.json)：root对照v3备份确认revision33及全部旧字段保持，只新增三个空进度字段。新实例未启用，旧DATA绑定仅为历史；最终准入/迁移/制品摘要以准备19为准。新接口原生试跑及完整服务重启后的修改恢复仍待验证，H07/G0/G1保持未完成。

最新[观察14](validation/h07/native-observation-14.json)：用户确认两次试跑正常、重启游戏保留设置；五个邮件接口与换装/看板/语音请求回复完整，日志无404/Lua/空引用/超时。存档v3/revision33，关闭服务后离线重开恢复通过。关注与BGM本轮没有请求，服务重启后的原生恢复仍待验证。实例18已按status身份核对后正常关闭，继续研究并分组实现剩余接口。以下实例启用信息为历史状态，不能沿用其TTL。

2026-10-18用户明确准备好后，已启用第二批试跑实例与37字段新启动绑定，双PS实际Preview和服务健康检查通过。实例预计于04:01:54（UTC+8）到期；控制会话、归属与有效绑定以[最新交接](handoff-20261017-h07-initialization.md)顶部和[预检18](validation/h07/preflight-18.json)为准。托特身份已确认，具体好感剧情段落及12002仍未接入。以下“没有等待试跑实例”为2026-10-17收工状态。

第二批7个页面RPC已完成本地接入：普通邮件列表/详情、收藏列表/详情与收藏切换，以及角色关注/取消。catalog绑定当前schema和旧账号seed，存档v3已离线迁移，保留revision17及旧外观/心链覆盖。最终Python回归21为505项、502通过/3权限跳过，双PS各455项；受控自测与跨进程存档恢复通过。[第二批范围与集中清单](h07-navigation-extension-batch.md)。当前没有等待试跑的实例；用户准备好后再激活新的37字段启动绑定并集中测试。原生验收和好感剧情12002仍待完成，H07/G0/G1不关闭。

[观察13](validation/h07/native-observation-13.json)：用户两次运行已确认主界面角色设置与心链已读恢复；新接口响应与存档写回通过，首轮游戏连接无拒绝。两份日志无HTTP404/Lua/空引用；额外好感剧情完成请求12002尚未实现，随后出现已知旧ack重连拒绝。BGM与32044语音检查本次没有原生请求，完整服务重启后的修改恢复仍待验收。按用户新要求，实例已正常关闭，不提前启动等候；下一批接口集中实现后待用户准备好再开启试跑。[最新交接](handoff-20261017-h07-initialization.md)。

2026-10-17 官方七组导航样本已收到并完成离线核对：908 MB 原件保留，完整游戏流副本解码 390 条业务帧；混入赠礼、信赖和领奖等操作已按协议单独识别。按用户确认的 H07 核心范围，集中接入 14102 心链阅读、32044 语音检查、14046 独立作战换装、32016 看板选择，并升级设置存档 v2。旧账号 seed/content/LoginPlan 不改；仅旧已读项和本次成功证明项可保存，其他解锁/信赖/赠礼/领奖后置。[批量契约与边界](h07-official-navigation-batch.md)。Python 回归19为483项、480通过/3权限跳过，双PowerShell各426项；实际受控进程与新绑定验收见最新交接。完整 H07/G0/G1 仍待原生设置持久化验收。以下观察12及更早段落为历史记录。

最新[观察12](validation/h07/native-observation-12.json)：启动器已过，角色详情14042/14043成功；心链阅读14102拒绝导致退出。用户要求改为成组取证，已准备[官方七组页面采样](h07-official-navigation-batch.md)，待一轮真实抓包后集中恢复契约和已读状态，减少逐接口启动。此次无设置修改请求，必要持久化原生验收仍待完成。live-p当前无监听、控制会话不可用且无正常退出回执，已在交接中如实记录；不以旧有效期宣称服务仍在线。

最新[观察11](validation/h07/native-observation-11.json)已确认服务重启后快照身份、角色与大厅外观一致；进入角色信息页遇到14042拒绝。已补14043响应和[必要设置持久化](h07-settings-persistence.md)，背景/BGM/展示与战斗皮肤联动覆盖恢复，原始快照不改写。回归17通过（463通过、3权限跳过），真实selftest-o通过；等待原生修改设置后的重登及服务重启验收。14042拒绝后的新游戏认证携旧ack问题仍独立保留，完整H07/G0/G1未通过。下段观察10为历史状态。

最新[观察10](validation/h07/native-observation-10.json)：同一live-l实例两次登录均完成认证/初始化，4次触摸请求全部回复，游戏业务拒绝/超时为0，两个客户端日志无404及Lua/空引用异常。用户报告完成三分钟待机唤醒和关闭后重登。两次网关读I/O错误及各11处统计上报400仍保留；没有诱发断线，不把同socket重试算作原生通过。已正常关闭live-l，准备同代码/快照的新实例验证服务重启重登。必要设置修改写回尚未实现，完整H07/G0/G1仍未通过。新增[ida-re-mcp评估](ida-re-mcp-assessment.md)，仅作为后续原生分析候选，未安装。

以下观察09为历史状态：

最新[观察09](validation/h07/native-observation-09.json)：两次运行均无404及Lua/空引用异常，SDK公开查询修复已生效；用户确认第二次查看的全部角色模型可见。大厅点击/待机唤醒触发32054未支持拒绝，第一轮同连接重登10038也被拒绝，读写超时为0。已补32054/32055本地交互确认及有界网关重登；新原生验收待执行。触摸仅连接内记录，未实现累计/每日统计及任务推进；已有装扮写回、重启重登与完整H07仍待验收。live-j已受控关闭。

以下观察08为前一版历史状态：

最新[观察08](validation/h07/native-observation-08.json)：大厅、角色列表和用户查看过的多个模型正常，Lua/空引用异常为0；尚有1处404、13处400，以及新38016未支持拒绝。网关是读I/O错误，读/写超时为0。已据此补协议更新公告、两项SDK公开查询的有界GET/POST正文兼容，以及38016的校验后无回复丢弃；下一次原生复核同时验证退出重登。[源项目参考及剩余项](h07-residual-request-audit.md)。账号快照不改，当前装扮/背景/BGM修改仍不写回磁盘，不能将可见大厅当作完整持久化完成。

**H07最小大厅初始化的原生可见门槛已通过。** 用户本次正常进入大厅并看到角色，进入角色列表后头像正常；日志确认绑定v5账号候选、196条初始化下行，未出现LuaException或NullReferenceException，游戏连接无业务拒绝。[观察07](validation/h07/native-observation-07.json)。全部角色模型、持久化、退出重登和服务重启后重登仍未验证，因此不将H07全部要求或G0/G1标记完成。旧实例已受控关闭，不能重用旧绑定。

剩余请求已按[专项核对](h07-residual-request-audit.md)重新归类：三份PCAP未提供目标SDK路径的明文正文；配套官方日志足以恢复四个公开查询。已批量接入游戏配置、两种公告及年龄提示，并细分网关传输错误，等待新版原生复核。此前23次HTTP拒绝包含7次疑似空连接探活；剩余TLS请求是13次400、3次404。旧报告所称“网关超时”实际为一次合并的传输错误，具体原因尚未证明。三项上报契约仍未知，未统一返回成功。

背景RPC代码的历史本地验收为Python363通过／1权限跳过、两种PowerShell各364项、28种监听前拒绝；[准备04](validation/h07/preparation-04.json)和[预检04](validation/h07/preflight-04.json)绑定的实例已关闭，不能再用于试跑。当前v5版本的验证与有效实例以[H07交接](handoff-20261017-h07-initialization.md)为准，合成成功不等于黑屏修复。

v2本地回归355通过／1权限跳过，两种PowerShell各361项，实际进程10帧与4条零任务解码、双连接心跳和受控关闭通过。[v2源码回归](validation/h07/python-regression-02.json)。后续原生试跑已确认常驻任务异常消失，不能把候选编码或回调入口当作大厅成功。

v2的21项新数据／源码绑定启动负例、两个版本实际Preview及既有网络规则核验通过；实例已在第二轮观察后受控关闭。[v2准备](validation/h07/preparation-02.json)、[预检](validation/h07/preflight-02.json)。当前按真实新缺口准备11帧v3计划，下一步仍使用同一InitializationLogin入口。

第三轮v3本地验收：Python359通过／1符号链接权限跳过，两种PowerShell各361项，实际受控11帧自检及26项监听前拒绝通过。[v3准备](validation/h07/preparation-03.json)、[预检](validation/h07/preflight-03.json)。该实例已在第三轮观察后受控关闭；原引导异常消失，可见大厅仍未通过。

H07首轮本地验收已完成：Python351通过／1权限跳过，两种PowerShell各358项，真实受控进程9帧初始化与双连接心跳、45种监听前拒绝均通过。新三监听实例及实际Preview已就绪；下一步由用户运行InitializationLogin取得原生证据。[准备记录](validation/h07/preparation-01.json)、[预检](validation/h07/preflight-01.json)。初始化发送成功不等于大厅通过。

独立认证候选已完成本地验收：Python323通过/1权限跳过，两种PowerShell各297项；实际进程10043→10200合成链、33种监听前拒绝和受控关闭均通过。新三监听实例及两种实际Preview就绪，[AuthenticationLogin步骤](h06-local-authentication-trial.md)。本轮仅待原生10200验收，仍不发送10201、不进入H07，不以合成成功宣布H06通过。

观察20已确认语音准备节点正常退出，当前三份语音元数据响应成功、40026消失，SDK/Mix及10039→绑定10042仍通过。[证据](validation/h04-h06/client-observation-20.json)。语音实例已受控关闭，正在准备[独立10043→10200认证试验](h06-local-authentication-trial.md)，维持已通过的资源配置。H06整包仍待原生10200证据；不进入H07。下方各段按历史进展保留。

三份真实321语音材料的固定路由已实现并完成本地验收；网关观察行为保持不变。Python315通过/1权限跳过、两种PowerShell各255项，实际进程自检及25种监听前拒绝通过；新实例和实际Preview已就绪。[VoiceGatewayLogin操作与限制](h05-voice-resource-compatibility.md)。下一次只验证语音修复，仍不发10043；H06与大厅仍待真实客户端验收。

真实GatewayLogin已验证本地区服及10039接受，客户端继续发送并通过本地绑定校验的10042；本轮没有10043，加载图标不能再归为登录态失败。[观察19](validation/h04-h06/client-observation-19.json)。源项目通过平台缓存/CDN回源减少404；本轮已取得当前321语音包目录与两语言索引，准备只补固定本地语音清单路由、保持已通过网关行为。[语音差异与修复范围](h05-voice-resource-compatibility.md)。中文现有4766项哈希匹配、另缺156项，不能宣称语音闭包或大厅通过。10043→10200后续独立验证。

本地区服/网关观察入口已实现，最终Python307通过/1权限跳过、PowerShell5.1/7各252项、真实进程自检及19类监听前准入拒绝通过；新三监听实例和两种实际Preview已准备。首轮仅验证10039→10042，不发10043；用户下一步运行[GatewayLogin](h06-local-gateway-trial.md)。H06仍待真实隔离客户端证据，不能用合成成功替代。

16日21:44的官方采样已保存并核验，当前Mix成功响应、精确MixID区服查询及区服列表结构均有新日志依据；[来源与脱敏契约](validation/h04-h06/official-region-contract-20261016-01.json)。新日志仅提供TCP命令标记，应用上下文字段继续明确引用此前同tuple抓包。正在准备[本地区服与H06网关试验](h06-local-gateway-trial.md)：一次只开放10039→10042观察，随后再进入10043→10200验收。H06与大厅仍未通过；下方记录保留各次历史状态。

观察18已确认原生本地SDK/Mix接受：整数异常消失、Login成功回调出现，区服查询携带精确本地MixID；404已经推进到未开放的区服接口。[证据](validation/h04-h06/client-observation-18.json)。用户16日正常官方启动未使用采样器，当前仅找到19:43的浏览器/CrashSight旁日志，默认主日志未保存，boot.config含nolog；最新完整采样与Mix成功参考的来源差异已[单独核对](validation/h04-h06/official-sdk-sample-selection-01.json)。先补16日带logFile的官方参照再接区服/网关。旧Mix实例已受控关闭，H05完整链、H06及大厅仍未通过；[当前步骤](h05-local-mix-login.md)。

观察17已定位最新404之前的实际阻塞：严格Mix请求与本地SDK身份匹配，HTTP200响应抵达，但原生SDK把九位`data.id`解析为Int32后无法赋给Int64，未产生Mix成功回调，区服请求仍无MixID。[证据](validation/h04-h06/client-observation-17.json)。现已保留v1制品，准备同一SDK seed下的显式v2本地Mix身份（十位JSON整数，超出Int32），不改SDK缓存或token；Python296通过/1权限跳过、两种PowerShell各207项、真实进程自检及14类准入拒绝通过。[当前试跑](h05-local-mix-login.md)仍只需MixLogin；原生Mix、区服及H06未通过，不能以HTTP200宣告SDK/Mix成功。

首轮MixLogin启动失败已修复：Restore实际成功，实验子流程却在诊断try之外读取受限QA原件，退出后只有父流程`helper_wait`。现已分离父流程原件校验与实验子流程副本/manifest/seed/health校验，并把早期计划和静态失败纳入安全记录；两种PowerShell各196项及同条件原版失败/修复版通过验证均完成。[修复证据](validation/h04-h06/sdk-mix-login-launcher-validation-02.json)。私有ACL、SDK运行模块、身份制品和归属未变，旧实例受控关闭，新实例及预检已刷新；当前只需用户重试MixLogin，无需再次Restore。[操作说明](h05-local-mix-login.md)。原生Mix和H06仍待验收。

2026-10-16观察16已确认实际Restore成功，原SDK通道再次接受；恢复了Mix的`channelLoginRespInfo`封装，其原生回调投影与本地seed逐值匹配。旧观察器预定400后，缺MixID的区服查询仍404。[观察记录](validation/h04-h06/client-observation-16.json)。现已生成独立本地Mix身份并接入严格单身份换票处理器，监听前绑定入口、13模块、环境与11种当前制品；后续阶段禁用。最终Python回归294通过/1权限跳过，两种PowerShell各189项、真实进程自检及12类准入拒绝通过；[新MixLogin试验](h05-local-mix-login.md)和实际预检已准备。原生Mix接受、区服及10039/10043仍待验证，H05/H06、G0/G1未通过。以下记录保留其历史含义。

第二次Restore助手在读取profile缓存前失败：子流程两处归属SHA变量名缺少`256`后缀，已同时修正。新增生产子流程调用位置回归及变量声明检查，两种PowerShell各223项通过；实际保存的Inspect记录经同一调用只读复核通过。[验证记录](validation/h04-h06/local-sdk-cache-restore-validation-03.json)。恢复结果仍待用户实际执行，SDK服务运行绑定保持不变。

首次Restore因JSON对象字段读取缺陷在创建运行目录前退出，未写缓存。已修复并补生产JSON往返测试；两种PowerShell各203项通过，用户实际Inspect记录只读校验通过。[修正记录](validation/h04-h06/local-sdk-cache-restore-validation-02.json)。同一诊断实例和运行绑定已复核，等待用户重试Restore及TokenLogin；H05/H06状态不变。

2026-10-16实际Inspect已确认：Mix失败退出仅清空顶层自动恢复token，账号列表仍完整匹配原本地seed。Root从生成seed重建的精确退出状态SHA与实际快照一致，原归属记录未变。[检查记录](validation/h04-h06/local-sdk-cache-state-observation-01.json)。限定恢复工具已通过两种PowerShell各200项校验；私有Mix结构诊断、自检和8项准入负例已通过，完整Python套件287通过/1权限跳过。[新实例与操作顺序](h05-local-mix-login.md)已准备，实际恢复及试跑仍待本机凭据执行；H05/H06仍未通过。

2026-10-16观察15：本地token及独立配置均被当前客户端接受，出现原生SDK配置成功、欢迎界面和通道登录回调，已进入Mix请求。Mix观察处理器按设计返回400，SDK随后Logout/ClearData；缺mixId的区服查询返回404。[证据](validation/h04-h06/client-observation-15.json)。完整SDK/Mix、区服及H05/H06未通过。用户随后Verify确认缓存内容已变，旧实例已关闭；先只读恢复缓存结构及未知Mix封装字段，再建立本地Mix身份、区服和10039/10043链路。[下一步](h05-local-mix-login.md)。以下记录保留此前阶段历史。

2026-10-16观察14确认：26字段响应及嵌入本地配置已经到达，客户端仍正常发起独立配置调用，失败后显示账号窗；用户未提交账号，无captcha/Mix请求。[记录](validation/h04-h06/client-observation-14.json)。官方既有成功日志同样包含该独立调用，因此“嵌入配置可省去调用”的试验假设已排除。现已补固定公共配置接口，沿用绑定6项本地政策；候选四字段POST/form尚待实际请求验证，不作为已恢复wire事实。Python190通过/1权限跳过，两种PowerShell各135项、自检及8项准入负例通过；[当前试验](h05-local-sdk-token-login.md)。SDK/Mix和H05/H06仍未通过，以下记录保留历史含义。

2026-10-16最新：[观察13](validation/h04-h06/client-observation-13.json)确认当前客户端收到绑定token的HTTP200响应并进入LoginCallback，随后缺少本地防沉迷配置而回退账号面板，尚未请求Mix。已准备 [6项嵌入配置的本地试验](h05-local-sdk-token-login.md)，原25项响应与实验身份不变；Python186通过/1权限跳过，两种PowerShell各134项校验、实际进程自检和8项准入负例通过。旧实例已受控关闭，下一次用新绑定实例验证；H05/H06未通过。下面的TokenLogin首轮准备和400观察均保留历史含义。

最新接续：观察12后的实际Verify确认本地缓存未变；阶段专用 [SDK TokenLogin](h05-local-sdk-token-login.md) 已完成入口、依赖、环境、制品与语义绑定。Python187项中186通过/1权限跳过，两种PowerShell各125项启动器校验通过；正确本地token的HTTP200、8类错误请求及8种准入拒绝已自检。新实例及实际Preview/FW核验已完成，等待本机客户端试跑。Mix只观察并返回400，10039/10043尚未尝试，H05/H06未通过；下段此前400观察按其历史含义保留。

H04—H06 本轮进展见 [实施记录](h04-h06-progress.md)：完整当前客户端副本已保全，codec已验证官方238帧，阶段准入和本地网关/认证处理器已有合成验证。真实隔离客户端已接受321索引/差异验证并抵达SDK登录面板。正常官方密码样本已完成 [脱敏复核](validation/h04-h06/official-password-captcha-01.json)：验证码及密码响应成功，Mix 返回52015，未提供网关成功证据。验证码桥接修正回归为160通过、1权限跳过；三张测试用户证书已核验。[观察11](validation/h04-h06/client-observation-11.json)确认 captcha/init HTTP 200，浏览器随后 ERR_UNKNOWN，未观察到 web 或账号登录请求；live-b 已正常关闭并核验端口释放。用户已选择优先 [本地登录态初始化与自动恢复](h05-local-token-bootstrap.md)，验证码浏览器修复后置。隔离用户盘点完成后，获批的 [正常缓存结构参考](h05-sdk-cache-shape-reference.md) 已恢复 `ys_prefs.json` 的两项字符串键及内嵌账号数组；只保存结构，没有复制正式值。本地 seed 已生成，初始化工具的两种 PowerShell 各43项校验通过；真实实验 profile 已完成 Apply 并验证归属；[观察12](validation/h04-h06/client-observation-12.json)已证实客户端读取缓存并发送完全匹配本地token的POST/form恢复请求；服务按设计返回400，客户端回退账号窗。该观察服务已受控关闭，下一步先核验退出后的缓存状态，再推进本地SDK成功响应。SDK身份接受仍未通过。新 token 观察阶段始终返回400，后续阶段禁用。语音和完整资源闭包未通过，本地10039/10043未尝试，H05/H06未通过。下方盘点保留历史范围。

已选路线是由新的 Vue / Electron / TypeScript 桌面壳管理隔离的 Python 兼容服务，先让当前客户端通过大厅 G1，再逐步把业务服务迁移到 TypeScript。两份原计划仍提供版本身份、取证和 G1 验收标准；本路线记录用户之后明确选定的实施顺序。

截至本记录，未判定 G0 完成，也没有 G1 通过结论。当前完成的是桌面底座、只读客户端识别、受控 Python 进程控制、当前脚本的静态 schema 恢复及纯 Python TCP 分帧。官方登录轨迹的全部 238 帧已逐帧匹配；这些结果尚不代表本地服务端业务可用。

## 已有证据

| 范围 | 当前证据 | 边界 |
| --- | --- | --- |
| 当前客户端候选 | 只读 inventory 检查了 D:\AetherGazerStarter\AetherGazer。AssetHash_Info 记录 appVersion=307、buildCode=321、channel=0、versionName=v5.3.1；索引有 65,494 项，index SHA-256 为 35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda。 | 这是本机当前材料识别结果；官方最新状态、完整资源闭包和 5.3.1 运行组合仍未独立确认。buildCode 保留原字段含义，不据此改写其他版本轴。 |
| 脚本制品 | scripts MD5 为 f9468cd00564c3c98e4f819210760be1，SHA-256 为 d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019。 | 只核验了关键文件指纹，不是全客户端或全资源闭包。尚无隔离客户端克隆，也未用当前客户端实际登录。 |
| 客户端识别 | Electron 界面提供选择客户端及识别材料功能；命令行 inventory 只读目标目录，并将完整报告写到用户指定的新文件。 | 输出是 observed 观察材料，不是兼容准入或 G0 通过报告。 |
| Python 生命周期 | 主进程中的监督器校验 Python 绝对路径及 SHA-256、完整准入 bundle，直接创建私有子进程，以随机 UUID 和私有 JSONL 管道核对 READY、独立 status、shutdown 确认与退出码。 | 不按 PID 或进程名结束进程。这个监督器尚未接入桌面按钮，也不是游戏业务服务。 |
| 受控 Python 入口 | v5_server/bootstrap/controlled_service.py 仅使用标准库；不导入旧 main、不监听网络、不读写存档。READY 和 status 明确返回 businessReady=false。 | 只执行制品预检和控制协议；不能响应真实游戏客户端。 |
| 229 schema 候选 | Alpha-Persei-app307-resource229-schema-candidate 的源版本是 app 307 / resource 229 / v5.2.1。原始客户端协议定义 3,061 条、6,889 个字段；增加一个有源码依据的三字段兼容别名后，候选有 3,062 个消息键、6,892 个字段。schema SHA-256 为 b9101c965ed4f75317aa9c0199e17e5a7d2c3e0c0e23b982217a960b1a6ee79f。 | 仅为 229 静态证据，不能代替当前 321 的恢复结果，也不作为运行回退。静态复核报告明确 runtime_test_performed=false。 |
| 当前静态 schema | 当前 scripts 的 92 个协议资产恢复为 3,061 条限定名消息、6,889 个字段，1,368 个消息引用全部闭合。schema SHA-256 为 917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0；保存于 `v5_server/artifacts/app307-resource321-static/`。 | 当前 92 个协议资产的名称与逐项 SHA 均与历史记录一致，证明这部分静态字节一致，不外推到整个 scripts、内容、SDK 或大厅行为。无额外兼容别名，未执行 Lua，未做运行准入。 |
| 官方正常登录抓包 | 用户提供本机 `official-startup-01.pcapng`，131,622,688 字节，SHA-256 为 e1218b5dcff6d89578fcc7f8d47df0932f3c02f37d207fb0a6a43b3d0f8449db；实际采样为 2026-10-10 21:41:36–21:43:12（UTC+8），61,616 个包。去重后的网关 10038→10039 与游戏 17 上行、219 下行已分帧；登录帧声明 client_vs=307 / resource_vs=321。 | 用户确认只登录并停在大厅。目标流观测前缀闭合且无重组冲突；不声称未采样的长连接结束。没有 TLS 密钥，SDK 正文未知；用户选择先完成协议和 TCP 契约。尚无本地大厅运行记录，不能标记 G1。 |
| 复制前资源盘点 | 当前目录共 70,800 文件、61,012,486,046 字节，无 reparse entry 或遍历错误；D 盘足够容纳完整副本。索引 65,494 条引用去重为 65,493 个 hash，65,417 个对应文件存在且大小匹配。 | 76 个 hash 缺失，约 0.92 GiB；22 个声音条目处于 pending catalog、13 个视频、41 个其他资源，不能仅凭类别假设可忽略。尚未完整哈希、复制或证明必需资源闭包。 |

当前客户端识别使用：

    npm run inventory:client -- --client <客户端绝对路径> --output <新报告绝对路径>

受控 Python 准入探针要求固定运行时哈希、controlled_service.py 和完整的已准入制品目录：

    npm run preflight:python -- --python <python.exe绝对路径> --python-sha256 <python.exe的SHA-256> --entry <controlled_service.py绝对路径> --bundle <完整准入制品目录> --output <新报告绝对路径>

另有只使用合成十类制品 fixture 的 Python 双启停 smoke 命令。两个独立 Python 生命周期测试均使用不同 UUID；这项验证只覆盖控制面。当前静态恢复入口、预算与输出说明见 [static-protocol-recovery.md](static-protocol-recovery.md)。

## 桌面与控制面状态

桌面 bridge 有八个语义方法：getEnvironment、getStatus、startService、stopService、chooseBundle、inspectBundle、chooseClient、inspectClient。现有界面的 startService/stopService 管理的是独立 TypeScript 诊断服务。Python 监督器已实现并由 CLI 探针使用，但没有接入游戏业务界面。

当前受控 Python 入口和 TS 诊断服务的 READY 都只表示控制或诊断通道可用。它们不能被解释成游戏网络端口已经开放、SDK 登录已完成或业务就绪；businessReady 始终为 false。

## 迁移基线的历史验证记录

以下是迁移前及 `7aea8f0` 阶段的记录，检查数与原路径保持历史含义。当前 P0 结果使用 [新报告](p0-validation.md)，不改写历史 16 项 smoke 报告或将旧 QA 文字当作本轮可复核证据。

- npm check 通过。
- Vitest：5 个文件，51 项通过、1 项跳过；包括关闭超时后迟到退出不得抹掉故障、所有权释放前拒绝重启、READY 复核超时与迟到消息处理。
- Python unittest：13 项运行，12 项通过；1 项因 Windows 当前权限不允许创建目录符号链接而跳过。
- Electron 开发版 smoke：19 项通过，覆盖真实桌面按钮、worker 和合成客户端识别，含浅色与深色主题。
- npm run package 生成 portable-Xhbo0T；真实便携包 smoke:package 的 19 项检查通过。
- 当前客户端识别报告截图 client-inventory.png 与 client-inventory-dark.png 已由主代理在 1280×900 浅色、深色主题下完成视觉验收。
- inventory producer 与 IPC validator 的互操作断言通过。
- 真实客户端两次只读识别的 6 项关键文件指纹一致，报告为 `desktop/qa/business/client-inventory-first.json` 与 `client-inventory-final.json`；该核验仍不等于完整资源保全或 G0 通过。
- Python synthetic smoke：使用十类合成制品完成两次启停，实例 UUID 不同；报告另存于 fixture 之外的新文件，只证明生命周期控制。最新报告为 `desktop/qa/python-synthetic-6aOGE5-report.json`。
- 静态协议 unittest：44 项通过；包含 UnityFS/SerializedFile 范围与解压预算、LuaJIT 常量编码、查表数据流、声明归属、完整命名空间、默认值来源、引用闭合与拒绝边界。
- 当前制品两次实际 CLI 发布的三个文件逐字节一致；schema 26,504,729 字节，报告 7,815,768 字节，均低于 32 MiB 上限。桌面真实 schema loader 接受此 IR，核对 3,061 消息、6,889 字段和 1,368 引用；92 个历史资产 SHA 全部匹配。报告仍明确 runtime_test_performed=false / compatibility_admitted=false。
- 生产 Python framing：15 项测试通过，真实 238 帧按碎片和粘包解码再编码逐字节一致，无残帧。当前实现只处理已观测头部和 opaque body，不监听业务端口。
- 当前 schema 抓包匹配：15 项边界测试通过；去重后的 238 帧全部映射、wire 匹配通过，未知字段、线类型冲突、required 缺失和 incomplete 均为 0。9 个压缩下行均有界解压。机器观察材料为 [login-observation-307-321.json](login-observation-307-321.json)，不是可执行 LoginPlan。
- 本轮结束前重新核验 PCAP SHA 与客户端 6 项关键文件指纹，均未变化；这仍不等于全客户端保全或 G0。
- 上述自动化、截图和打包证据均未覆盖当前游戏客户端的登录或大厅。

## 仍待完成

1. 根据已匹配的 238 帧逐项恢复必要性、数据来源和失败语义；229 候选只保留作历史参考。
2. 为当前目标补齐版本来源、EXE / SDK / 资源索引 / 必需资源及服务端 bundle 的完整指纹；inventory 的关键文件哈希不等于完整资源闭包。
3. 本地SDK及真实10039/10043接受已由观察21验证到10200；保留当前输入、身份与源码绑定，后续从H07初始化缺口接续。[H04–H06记录](h04-h06-progress.md)与[交接](handoff-20261016-h06-accepted.md)包含结果。已有抓包无需因文件较大重采样；[采样说明](hall-capture.md)保留作按需补证指引。
4. 据同版本静态 schema、可观察请求顺序和实际响应，整理 LoginPlan、SDK 契约、网关阶段、动态字段及大厅必需数据；未知项继续标未知。
5. 已有独立客户端副本、服务及测试数据目录；后续仍需完成大厅实际进入、退出重登和服务重启后复测，并核对同一组合的指纹与必要资源。
6. 只有达到 G1 后，才把真实业务功能按已验证接口迁移到 TypeScript。

计划文档中的 G1 门槛要求版本来源与运行组合可追溯、使用目标客户端克隆和独立测试存档实际进入大厅并能重登、受保护文件哈希不变、请求和错误可关联、服务重启后行为可复现。当前材料还没有满足这些运行条件；逐项证据缺口见 [当前大厅契约](hall-contract.md)。
