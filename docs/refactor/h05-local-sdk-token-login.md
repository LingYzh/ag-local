# H05 本地 SDK Token 登录阶段

2026-10-16最新：[观察15](validation/h04-h06/client-observation-15.json)确认原生SDK通道登录接受，配置onSuccess、ShowWelcome及ChannelLoginCallback已出现。独立配置实际wire为POST/form118字节、四项公共字段，已验证6项本地配置子集可使该试验推进到Mix。Mix请求随后收到本阶段预定400并触发SDK Logout/ClearData；后续缺mixId的action=server查询404。截图的404属于区服查询阶段，不把它归为token或公共配置失败。完整SDK/Mix和H05/H06仍未通过；[后续接续说明](h05-local-mix-login.md)。

旧实例已受控关闭。用户在ClearData后执行Verify run `sdk-cache-43f9726e-ce19-4a57-a92c-a5ae19501331`，在冻结初始化器第560行确认文件内容与原归属SHA不同。先用固定路径只读检查恢复当前结构，不重做Apply、不强行改写文件，也不重复TokenLogin；下文活跃实例及候选契约说明保留历史身份。

当前活跃实例已更换为独立配置接口阶段：`f5fa2c9a-e9cb-4ae0-ac57-73f3efd4700d`，manifest SHA `7b6be53da4ea071edeb338c104c858af68dffad4ccbfada1795f5400c7c875da`。实际READY/status和两种PowerShell的Preview已通过，三条防火墙规则只读核验通过；[实例绑定](validation/h04-h06/sdk-token-login-live-preparation-04.json)、[执行前记录](validation/h04-h06/sdk-token-login-live-preflight-04.json)。READY起1800秒，使用同一TokenLogin命令，只输入AGLocalLab的Windows密码，不输入游戏账号或点击账号登录。观察约一分钟后正常关闭并返回Run目录；启动器再次Verify当前缓存，拒绝覆盖客户端改写。以下旧实例均已受控关闭，只保留为历史，不能直接重试旧计划。SDK/Mix接受及H06仍未通过。

独立配置处理器已完成本地验收：[准备记录](validation/h04-h06/sdk-token-login-policy-route-preparation-01.json)。当前为10条明确SDK处理器、10项制品角色，配置/健康10字段和24字段计划不变。公共配置响应从已验证的v2制品派生，profile原始748字节保持不变，没有新建身份或复制官方配置。Python191项中190通过/1权限跳过；两种PowerShell各135项，真实受控进程自检、7类配置错误请求和8类启动准入负例通过。新接口仍需真实客户端验证请求契约及回调，不能用合成HTTP200宣告SDK接受。

2026-10-16观察14：[脱敏记录](validation/h04-h06/client-observation-14.json)对应run `fbc2312b-bc7f-4383-ae52-516a77a313d3`。实际助手退出0，缓存、证书、profile和关键输入通过核验。第3840行收到与v2制品完全相等的26字段响应，包含6项本地配置；第3863/3881行仍单独调用同一配置接口，AntiAddictionConfigCallback.onFailure之后ShowLogin。用户未输入账号或点击登录，无captcha/init和Mix请求。该结果否定“仅嵌入配置即可省去独立调用”的试验假设。旧v2实例已私有status/shutdown退出0，独占绑定确认端口释放。

root随后复核既有官方成功样本：它在返回完整41项嵌入配置后，同样调用独立配置接口，并在第3998行收到`errorCode`字符串0及41字段data对象。因此独立调用属于该成功样本的正常链路；[结构参考](validation/h04-h06/sdk-policy-contract-reference-01.json)只保存形状和非身份成功码，没有复制官方配置值。前面观察13的“未提供独立配置”结论仍成立，但不能把该调用归因为缺少嵌入字段。当前只增加固定独立配置处理器，响应沿用已绑定的本地6项配置，原v2响应制品不变；完整SDK/Mix接受仍未通过。下文旧实例及嵌入配置的试跑步骤均保留历史含义。

当前试跑实例已切换为v2：`772982c4-eda8-4e5b-97dc-db6b8a8a479b`，manifest SHA `7280cf2e6b4bb18925df51581e905857cced58a9b7163f8cbeac05973f38a4c0`。运行准入、私有status、两种PowerShell实际Preview和三条FW规则只读核验通过；[实例绑定](validation/h04-h06/sdk-token-login-live-preparation-03.json)、[执行前记录](validation/h04-h06/sdk-token-login-live-preflight-03.json)。READY起1800秒有效，使用本文同一TokenLogin命令；不输入游戏身份，观察约一分钟后正常关闭并返回Run目录。启动器仍在实际实验用户token下Verify原缓存，拒绝覆盖客户端改写；下面两个旧实例均已结束，历史准备记录不表示当前活跃。完整SDK登录与Mix接受仍待这次实际客户端证明。

2026-10-16观察13已完成：[脱敏记录](validation/h04-h06/client-observation-13.json)绑定run `b4304add-71e8-4448-bafb-fe13b7f7a24b`。实际助手退出0，缓存/证书/profile/关键输入核验通过；本地token及严格请求契约匹配，connection33发送HTTP200。Player.log第3814行的完整响应与绑定制品相等，第3823—3851行进入LoginCallback，随后第3837/3855行请求并接收未开放的`/sdk-api/pass/syscfg/getIndulgeLimitCfgInfo`失败结果，AntiAddictionConfigCallback转入LoginModule，尚无Mix请求。账号面板不表示缓存读取失败，也不能把进入回调记为完整SDK登录成功。客户端已关闭，旧服务经私有status/shutdown退出0，独占绑定确认端口释放。

下一次受控试验仅给同一响应增加源项目已知的6项本地配置，原25项保持不变，不增加接口或开放后续阶段；[新制品](validation/h04-h06/sdk-token-response-artifact-02.json)、[准备验收](validation/h04-h06/sdk-token-login-policy-preparation-01.json)。Python回归186通过/1权限跳过，两种PowerShell各134项验证通过，实际进程自检及8种准入负例通过。新制品独立保存在`token-response-policy-v2.json`，原始25项制品保留；实验data副本和新实例计划激活时最后提交计划文件，不修改seed或SDK缓存。当前源码对应本段v2验证；下文首次实例及125/133项报告保留历史含义。

2026-10-16首次TokenLogin run `16674206-0506-4054-ba60-fa8130ea2833` 在启动客户端之前失败。base证书Verify已成功，失败原因为旧信任工具用PS5.1写出带UTF-8 BOM的JSON，新启动器第361行拒绝BOM。现仅在证书记录读取处显式允许BOM，其余严格JSON、字节上限、证书和用户身份检查保持有效；两种PowerShell各133项验证通过，新增实际PS5.1合成记录写入/读取及错误身份、错误证书、超限拒绝回归。实际Preview及私有status确认下述10月16日实例仍活跃，可使用同一TokenLogin命令重试，无需重新Apply。证书工具、SDK缓存/归属、服务入口和全部Python依赖未改；[故障与修复记录](validation/h04-h06/sdk-token-login-certificate-bom-fix-01.json)。首次真实启动仍待完成，不能把Preview或合成验证当作客户端接受。此前125项启动器报告绑定旧源码，当前修复报告绑定新增源码和133项结果。

2026-10-16重启接续：用户报告系统重启，旧18183监听已通过独占绑定确认不存在。最终源码、seed及响应制品未变，另建实例 `75b6e0f0-ee0e-447f-9395-454bb96bb6cc`，manifest SHA `bb93903325177365a6002b7c653984c27a91bbfa01f0dce278f1de4ea43ed935`。私有READY/status、两种PowerShell实际Preview及三条防火墙规则只读Verify通过；新manifest/config已复制，计划最后更新，旧计划保留。当前使用此实例，下面的10月15日实例仅为历史；[重启记录](validation/h04-h06/sdk-token-login-live-preparation-02.json)、[执行前核验](validation/h04-h06/sdk-token-login-live-preflight-02.json)。仍为1800秒TTL，同一TokenLogin命令；启动时由实际AGLocalLab助手再次Verify缓存和证书，没有重新Apply或修改系统配置，尚无本次客户端接受证据。

本次接续 [观察12](validation/h04-h06/client-observation-12.json)。当前客户端已读取新建的 SDK prefs，并以 POST/form 向本地实例发送与 seed 完全一致的 token。用户随后执行的 Verify run `sdk-cache-549e1d1f-9ff6-4213-97ce-57666efa537a` 确认缓存仍与归属记录一致；[验证结果](validation/h04-h06/local-sdk-cache-post-observation-verify-01.json)。客户端保持关闭。当前拒绝观察服务已正常关闭，本阶段另建入口和计划，保留旧观察行为及证据。

## 目标与验收

本阶段只向确切匹配本地 seed 的当前 token 请求提供成功响应，观察客户端的下一条原生 Mix 请求。HTTP200只表示响应已发送；本地SDK token响应被接受，需要当次客户端日志的成功回调或后续Mix调用证据。Mix身份、区服、10039/10043及大厅不在本阶段开放，SDK/Mix/业务接受状态不能从服务READY推导。

原生SDK在成功后可能继续请求其他初始化接口；遇到未知请求记录必要结构并拒绝，不设置任意路径成功兜底。不因为HTTP200或账号窗口消失而宣告H05/H06通过。

## 响应来源和明确试验值

root再次核验已有官方Token样本第3954行：成功外层 `errorCode` 确为字符串 `"0"`。只导出这个非身份的协议值，没有导出正式账号状态、UID、token、出生日期或实名值；[契约参考](validation/h04-h06/sdk-token-login-contract-reference-01.json)。官方响应有26项data字段，源项目静态Token处理器有25项；差异是官方多一个含41项类型信息的 `indulgeLimitCfgInfo`。首轮采用25项最小结构，观察13现已确认客户端随后额外请求此配置并失败。源项目另有该固定配置接口的6项最小处理器，当前v2将这6项嵌入本地响应做受控试验，其余35项语义未知，不填占位。是否足以避免回退请求及完成原生回调，仍须真实客户端验证。

| 响应数据 | 本地来源 |
| --- | --- |
| userId / token / phone | 当前本地seed的SDK ID、token、实验手机号，三者保持同一身份绑定 |
| nickName | 固定实验名称AGLocalLab |
| regionNo / gender / loginType | 源项目格式线索，固定试验值`1` / `male` / `token`，不是当前SDK已接受的证明 |
| birth / birthday / age | 独立合成fixture：2000-01-01、毫秒时间946684800000、年龄26；不来自正式用户 |
| adult / realNameValid / realNameValidResult | 纯本地实验profile的固定状态`true` / `true` / `succ`；不代表任何真人的年龄或实名认证，不调用官方认证服务 |
| valid / locked / securityValid / registerFlag / guest / inviteLimit | 明确固定false，参考旧服务字段类型；状态语义及客户端接受仍需试验 |
| newMsgCount / totalRecharge / realNameUpdateLimit | 固定0；totalRechargeDis固定字符串`0.00` |
| privList / privPermList | 当前结构参考观测为空数组，实验fixture也为空；非空成员语义未恢复 |
| indulgeLimitCfgInfo | 仅6项：realNameStatus=`on`、realNameDefResult=`succ`、realNameTip=`AGLocalLab local test profile`、indulgeTimeStatus=`off`、indulgeRechargeStatus=`off`、enableGameEvent=true；字段及枚举来自旧服务该配置处理器，实际值为独立本地成年实验profile政策，不复制官方配置或认证状态，也不调用官方接口 |

以上固定值是可审查、绑定到源码及生成制品的实验profile政策，不是对官方账号状态的复制，也不把旧服务的硬编码UID或任意token成功逻辑移入新服务。全响应由当前seed和上述固定政策生成，启动时既核验SHA，也核验内容恰等于该生成结果；修改任何身份或政策数据，均须明确重新生成并建立新实例绑定。

## 当前请求边界

仅 `open.ys4fun.com` 对应的既有TLS角色处理 `POST /sdk-api/pass/user/loginByToken`，HTTP1.1、无查询串、form正文、有界Content-Length不超过8192字节、读取超时5秒。form根字段必须恰为 `appId/timestamp/nonce/signature/token`，大小写精确，重复、未知字段、JSON、GET、其它路径或Host均拒绝。

成功条件为token与当前seed完整常量时间匹配、seed生成时间在30日内、请求时间在本机时间前后300秒内。appId要求32位小写hex，nonce要求6位ASCII字母数字，signature要求32位小写hex。时间窗口与格式约束是本阶段的显式试验政策，未来按实际失败收敛。

旧观察只保存了appId长度，Player.log未记录请求正文，不能可靠恢复该值来预绑定AppId摘要。因此本阶段appId和signature只校验格式，明确不声称应用ID认证或签名认证；不能给未知摘要制作占位字段。身份准入由当前本地随机token精确绑定。成功请求可单独记录公开appId的SHA，供后续应用绑定使用；不记录token、UID、凭据或其摘要。

固定 `/mix-sdk-api/pass/user/login` 的GET查询或POST JSON/form只做有界结构观察，始终返回400。只记录白名单字段名、类型、截断后的字符串长度、未知字段计数和本地token匹配布尔值；不保留正文、未知字段名、设备值或任何账号值。未知编码、字段冲突、畸形头及超限有固定拒绝状态，取消与EOF不被解释为成功。

独立配置候选契约：只处理`POST https://open.ys4fun.com/sdk-api/pass/syscfg/getIndulgeLimitCfgInfo`，固定path、HTTP1.1、无查询串、form四项`appId/timestamp/nonce/signature`，沿用有界长度、5秒读取、字段格式及前后300秒时间窗口。方法/正文尚未由实际wire确认，四字段是依据同一SDK token传输方式准备的明确试验契约；不将其写为已恢复事实。合法候选请求返回`{"errorCode":"0","data":本地六项配置}`，无UID/token/账号数据，不表示登录或签名认证。只检查appId/signature格式，认证标志仍false；未知字段、JSON、GET、查询串、重复字段、畸形头、超限或过期均拒绝并仅记录安全元数据。未知实际字段以当次元数据收敛，不放宽成任意路径或任意正文成功。

## 运行准入与隔离

新入口为 `v5_server.business.h05_tls_token_login`，模式 `tls-token-login`。只启用SDK loopback监听；gateway、authentication、initialization、hall明确禁用。当前10项制品角色为既有启动配置/证书/索引、local_sdk_cache_seed和sdk_token_response；不准备未来Mix身份、LoginPlan或大厅种子占位。配置恰10项，健康响应恰10项，全部接受flag仍为false，增加的SDK响应SHA用于当前实例绑定。

监听前校验实际入口、全部依赖源码、独立运行时及环境、seed、SDK响应和本阶段制品。新24项启动计划绑定实例/manifest/seed/响应、旧匿名profile祖先证据、两张已有测试用户证书及当前输入。启动器在实际AGLocalLab token下重新Verify缓存，核验profile、hive、Known Folder和防火墙后才启动副本。证书、网络规则和正式profile没有新的变更；不重复Apply缓存。

SDK成功响应、当前返回码和服务状态在日志中独立记录。试跑后仍以同一实例的完整来源证据核验原生客户端接受，并由私有status/shutdown信号控制关闭，不通过PID或进程名强制结束服务。

## 验证结果与本机试跑（2026-10-15，UTC+8）

[准备验收](validation/h04-h06/sdk-token-login-preparation-01.json)绑定最终入口、11份依赖源码、bootstrap、运行时和响应制品。Python回归187项中186通过、1项因目录符号链接权限跳过；Windows PowerShell 5.1和PowerShell 7.6.6各125项启动器合成校验通过。真实受控进程自检确认正确token收到绑定HTTP200响应，8类错误请求全部400，3种Mix请求均400；8种启动准入负例均在监听前拒绝，包括重新绑定哈希的另一身份响应。测试服务已通过私有shutdown退出0，独占绑定确认端口释放。这些结果不代表原生客户端接受。

正式试跑另建实例 `83507314-cbce-4809-a832-2ad800102e26`，manifest SHA `15f660c9553899da0cae4cd1c3de2d4377b62697ee321dc391f81187e2dfa01c`，只监听127.0.0.1:18183。运行准入和私有status已核对，两种PowerShell的实际Preview均通过静态绑定及活跃健康核验，三条已有防火墙规则只读Verify通过；[实例记录](validation/h04-h06/sdk-token-login-live-preparation-01.json)、[执行前记录](validation/h04-h06/sdk-token-login-live-preflight-01.json)。原关闭实例的计划和副本保留在私有run，激活时最后替换启动计划；未改写seed、SDK缓存或归属记录。

服务自READY起限时1800秒；以下步骤只在该实例仍活跃时有效。过期后需root建立新实例并更新绑定，不重新Apply缓存。此前TokenObserve计划已经结束，不能用它测试新响应。

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-client-token-login.ps1' -Mode TokenLogin
```

只输入AGLocalLab的Windows密码，不输入游戏账号、手机号、密码或验证码。若出现语音更新失败，点击取消；标题界面可点击一次。观察约一分钟，记录自动恢复、报错或账号面板，再正常关闭客户端，返回Run目录与界面变化。无需保持客户端启动，也不重复点击登录。

实际启动器会在测试用户token下再次Verify缓存、两张证书、profile、hive、网络规则和当前制品。纯本地SDK成功响应后，Mix仍返回400，因此账号面板仍可能出现；验收依据是同次客户端成功回调、下一条Mix请求和完整来源记录，不仅是UI变化。10039/10043仍未尝试，H05/H06未通过。
