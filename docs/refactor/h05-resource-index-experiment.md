# H05 当前资源索引的 loopback 试验

状态：2026-10-12 第六次真实ResourcesObserve仍停SDK初始化；日志及合成复现指向4槽并发在5路SDK突发时提前拒绝版本CONNECT。已仅把资源阶段有限并发改为8并记录满载原因，118项回归、当前制品自检及PS5.1/7各37项新实例检查通过，等待真实复测。旧报告保留历史源码范围，暂停点及参考见 [handoff](handoff-20261012-resource-index.md)。本地登录、10039/10043及大厅仍未验收。

## 证据与最小改动

第四次日志中当前 SDK 响应与准入正文 hash 相等、原生回调逐项相等，并结束 SDK 初始化。语音目录请求失败后，用户选择客户端原有取消流程；日志继续到 HotfixDiffNode 并请求当前 321 索引，CDN CONNECT 被固定 SDK 服务拒绝，导致 40022。[观察记录](validation/h04-h06/client-observation-04.json)

必需索引实际已在原目录与副本中存在：`AetherGazer_Data/StreamingAssets/Windows/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes`，7,341,633 字节，SHA-256 `35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda`。同目录 AssetHash_Info 同 hash。本次只提供这份现有文件，不从外网下载，不修改版本或资源内容，不隐藏后续文件差异。

`build_sdk_resource_response.py` 校验原始官方响应 hash `4cd711f941f06c7b4a8c4796625e3e56b16e759939edc6a70493fcbf7d82164b`，只修改 `data[0].downloadUrl` 为 `http://127.0.0.1:18183/pc/resources/`。回填该字段后必须与原响应完整语义相等。新正文为 1,004 字节，hash `39854c9575744de564785f4602ebb447b47934b97a7e621fabd0c27c80b45516`。旧正文保留供复核；不会把修改后的正文冒充官方原始响应。

这是本地服务的有限响应配置，未新增 HTTPS 名称信任或系统路由。现有两个 SDK 主机与叶证书继续使用，不为 CDN 导入证书。客户端是否采用这一 HTTP loopback 地址是本轮待验证项，不能从合成请求通过推断。

## 阶段准入与响应边界

新入口 `v5_server.business.h05_tls_resources_probe`，mode=tls-resources，仍只有一个 loopback SDK listener；gateway、authentication、initialization、hall 禁用。实际入口、基础 TLS / SDK helper、package 间接导入、bootstrap、解释器及运行时文件在监听前校验。八个制品角色仍为当前两套 TLS、base / update 响应、资源索引与阶段配置，不要求后续 LoginPlan 或存档种子。

版本正文必须包含精确的当前 307 / 321 类型与值，以及与实际监听端口一致的 loopback 资源根；不能回退外网地址。资源处理仅命中固定文件，不按请求路径打开文件，不提供目录遍历或任意文件服务。支持 origin-form 或指向该 listener 的精确 HTTP proxy absolute-form；Host 必须是该 loopback 地址与端口，其他路径、query、fragment、凭据、正文及 malformed / multi-range 明确拒绝。

完整 GET 返回固定索引；可选单区间 Range 返回准确 206 / Content-Range，越界 416，非法 400。响应 64 KiB 分块、限时 15 秒，沿用 4 KiB / 32 项头、5 秒读请求 / TLS 握手；资源阶段当前最多8个准入连接，早期base/startup阶段仍为4。日志只记录固定角色、状态、区间、字节数和固定拒绝码，不打印请求头、查询、正文或设备信息。shutdown仍复核私有实例，取消并等待连接任务后清理writer，再核验退出码和端口释放。

`voice_package_list_307_321.bytes` 没有可靠当前来源；同一资源根下该请求继续返回明确 404，不能填空 JSON。用户可按已出现的客户端提示取消语音包信息下载，观察是否能继续。语音实际用途、其他资源闭包和 76 项缺项仍保留未知；如后续真的触达某个缺失文件，记录精确文件和来源需求再推进。

## 客户端与输入保全

`ResourcesObserve` 绑定第四次匿名实验摘要及其三份执行记录，父子及启动前最终检查活跃实例和清单；实际测试 token Verify 两套证书，核对原目录 / 副本关键输入、命名索引和完整网络 guard。代理仍仅传给副本进程，原用户 profile 不复制。

客户端可能按原生流程在副本 StreamingAssets 中创建 AssetHash_Temp 等实验缓存；不把原目录选作写入目标。原目录及受保护输入继续运行前后核验。未知请求不兜底成功，不自动下载；没有对应实时清单的旧 SDK / 资源计划不能混用。

## 验证与接受条件

合成测试及实际制品自检必须分别保存源码 hash、当前 response / index hash、实例、manifest 与受控关闭结果。新模块通过测试后才能准备真实计划；不得用旧 100 项报告覆盖这次新模块。真实客户端最远阶段继续独立记录：索引收到且解析、文件差异处理、登录界面、10039 后的 10042、10043 后的 10200，不能越级宣布通过。

实际制品自检 resources-a 已核对当前九个模块、bootstrap 和全部阶段制品，公开摘要见 [资源自检](validation/h04-h06/sdk-resources-probe-selftest.json)。两主机 TLS / 精确响应、完整索引和区间重组、未知语音目录404均通过，受控退出0、stderr0、exclusive bind确认监听释放。该报告不覆盖后续边界回归，也不表示游戏客户端已接受。

恢复时启动器将能由父用户读取的第四次摘要与三份记录、两套信任归属与工具哈希、原目录与副本关键输入前置到凭据提示前；子进程继续重复输入校验、在实际测试token下Verify两套证书，并在客户端启动前再次核对活跃服务身份。

## 恢复后的验收与下一次真实观察

新增资源入口/响应转换器共13项测试，与现有相关回归合并为113项（network87、lab26），全部通过、零跳过，源码前后未变；结果见 [113项回归](validation/h04-h06/sdk-resources-network-lab-tests-113.json)。动态loopback测试覆盖原字节GET、origin/absolute-form、suffix/open/end-clipped Range、非法/多Range、越界416、未知404、请求拒绝、写入失败/超时/取消、活动连接shutdown及任务清理。prepare错误绑定在TLS加载及监听前拒绝；实际证书/运行时另由资源自检验证。

PowerShell5.1和7.6.5各37项验证通过，含凭据前静态绑定、失效digest、当前计划格式及活跃instance/manifest错配拒绝；[启动器证据](validation/h04-h06/sdk-resources-launcher-tests-37.json)记录当时身份和源码hash。未请求凭据、修改信任/规则或启动游戏。

本次短时live instance为 `d979280e-9c9d-4cea-b3db-a7a297a171d8`，manifest为 `5163279fdbf64fcf2932958738f25895f5a1b63d8aca8d164bd24bc3e8e9025f`，只有loopback18183监听；私有输出resources-live-a，控制器session36508，READY/status/HTTP健康及阶段制品绑定已核验。服务限时1800秒，文档中的身份是记录时状态，不能据静态文字判断现在仍活跃。

新20字段计划位于 `D:\ag-local-lab\data\5.3.1-307-321\sdk-resources-probe.json`，绑定上述instance/manifest和第四次证据。用户实际运行新启动器时还会再次检查健康；若已过期，重新准备受控实例和绑定计划，不能复用旧instance或修改占位值。

用户操作：运行 `tools/lab/start-client-resources-observation.ps1 -Mode ResourcesObserve`，在本机输入AGLocalLab密码。若出现40026语音信息失败，按已经观察到的原生取消流程继续；到登录界面或新的阻塞时退出，保留Run directory及现象。不要输入正式游戏身份。本轮检验索引是否收到且解析、差异流程和下一项实际请求，尚不声称资源闭包或H06通过。

## 第五次真实结果：版本请求被拒绝，尚未到资源阶段

run `c11da094-cbb9-4191-abf6-638cf1ee3702`，用户报告本次任务前设备重启、客户端卡初始化后强制关闭。[观察05](validation/h04-h06/client-observation-05.json)已核验helper退出0、同一测试SID/profile、实际token下两套证书Verify、原目录/副本五项输入一致。三条既有规则再次只读Verify通过；服务实际base响应、两套TLS建立均有记录，不能将此次失败归为已证实的环境丢失。

Player.log为7,110,393字节，288,199条物理LF行，SHA-256 `ab0fffa9a0b6606357fa06fb7c78b7a44d447ae39ac8053d8bd4c549c25ac484`。LF927/984的版本URL六个查询键通过当前离线query parser，LF931为原生Get调用；LF1015版本请求HTTP400，LF1028回调空引用，之后重复等待SDK热更信息。无UpdateInfoGet回调、SDK结束或资源索引请求。旧服务仅记录通用400/404，不能从connection序号把拒绝分配给具体路径，实际wire拒绝原因尚未取得。

该instance已在重复status核验后正常shutdown，服务退出0、stderr0、exclusive bind确认端口释放；客户端退出码仍未知。需要补固定白名单拒绝原因和已知请求类别诊断，保持既有接受边界、限额及状态码，不记录header值、query、body、设备或令牌。诊断通过回归与实际制品自检后，重新准备短时实例及新绑定计划。旧resources-live-a计划已失效，不能现在重复运行客户端命令。

## 拒绝诊断已完成，准备重新观察

共享header读取/解析异常增加固定白名单reason；资源入口的TLS拒绝事件增加reason与已知request_kind（base/version/other/unavailable）。区分头读取超时、格式、重复/禁用头、非零正文，以及TLS Host、请求行、路径和查询拒绝；状态码、原有限额、受控关闭和接受范围未修改。不输出任意头名、头值、请求URL、签名、设备或正文。现有日志无法追溯这些新增标签，不能补写第五次原因。

新增原因码/隐私合成TLS测试后，网络90项、实验工具26项，共116项全部通过、零跳过，前后源码集合一致，[回归证据](validation/h04-h06/sdk-resources-diagnostics-tests-116.json)。当前真实制品selftest-b通过两主机TLS、固定响应/索引、Range重组、404及受控退出/端口释放，[自检证据](validation/h04-h06/sdk-resources-diagnostic-selftest-b.json)。

已准备resources-live-b，instance `c550fd85-3263-4271-a61c-0ca6551a6ade`，manifest `6470a65b08fb8f82bd917e686124aa3507d82e1d1e5063fdf4998b0b3e059bc1`，控制器session11574，限时1800秒。旧已关闭计划保存在resources-live-a/client-plan-preserved.json，新计划重新核对模块/制品/HTTP健康后原子替换；PS5.1/7各37项对新实例检查通过，见 [新启动器证据](validation/h04-h06/sdk-resources-diagnostic-launcher-tests-37.json)。记录时再次私有status核验成功，不将文档中的身份当作永久活跃保证。

用户可用同一ResourcesObserve命令再观察一次。若仍停初始化，等待约30–60秒后正常退出即可；若窗口无法正常退出，由用户关闭并说明方式。保留Run directory供根代理读取固定拒绝原因。此次不清除测试用户状态，不重新导入证书，不修改网络规则或客户端文件；仍不输入正式游戏身份。

## 第六次结果及并发修复

run `ba786432-73e9-48c1-849f-178783c9e035`；Player.log为19,833,378字节、805,369条物理LF，SHA-256 `8f8d19db264b49ef41ad581c10e8f7e37ff36f78e1431390cf05009ce37678d1`。LF1015版本CONNECT报curl56/400，LF1022版本回调空引用；仍无版本响应或资源请求。[观察06](validation/h04-h06/client-observation-06.json)核验了同一profile、两套实际证书和五项输入。

新增诊断只记录到4个open TLS：3个other请求因非零正文拒绝、1个other路径404，没有version类型TLS事件。这些正文拒绝不能归到版本GET上。客户端同时发出公告、配置、协议更新、安装上报、版本这5类初始SDK调用；旧容量分支在4个连接占满时直接回复400且无日志。实际版本CONNECT是否正由容量分支拒绝属于证据支持的推断，不能补造不存在的实时容量日志。

根代理用此前live-b manifest中的SHA精确重建旧入口字节，并用相同2项真实合成TLS回归独立执行：旧实现第5个version CONNECT返回400，两项预期失败；修复后两项通过，第5个版本返回完整固定响应，第9个在8个慢连接占满时仍被拒绝并记录connection-limit/active_connections/limit，未知路径仍404，shutdown清理连接和监听。[修复前后及自检证据](validation/h04-h06/sdk-resources-burst-fix-selftest.json)

修复仅作用于tls-resources入口：上限8为5路突发及基础连接/关闭留出有界余量，base/startup仍4；SDK路由、身份、正文、索引、限时和阶段隔离不变。新增满载/停止拒绝日志没有请求值。网络92+实验工具26共118项通过，零失败/跳过，源码前后相等，[118项回归](validation/h04-h06/sdk-resources-burst-tests-118.json)。当前制品selftest-c也验证实际TLS/响应/索引/Range/404和受控退出。

已受控关闭live-b并保全其计划。新live-c instance `891b17cb-b35c-4f9a-97f6-70052b06a967`，manifest `9a7092b23e2790350e581ee5c9e2474d9dc3832d02be505b2bad7edf87eda85a`，session29673，限时1800秒；新计划重新核验后原子更新。PS5.1/7各37项新绑定/健康验证通过，[就绪证据](validation/h04-h06/sdk-resources-burst-launcher-tests-37.json)。真实客户端修复后尚未运行，需用同一ResourcesObserve命令复测；若推进到语音信息失败40026可取消，登录界面或新阻塞时退出并保留目录。不输入正式游戏身份。

## 第七次真实接受与关闭

用户完成run `1430f17e-c711-4ef3-aa58-3d697cd31549`，取消语音更新后经过动画抵达登录界面，并确认客户端已关闭。后续澄清为SDK账号/手机号/验证码输入面板，未确认游戏标题界面。[观察07](validation/h04-h06/client-observation-07.json)绑定本次实际源码/阶段清单、两套证书Verify、关键输入、完整已关闭服务journal及Player.log哈希。版本正文、回调和SDK初始化结束均核验；connection24发送完整索引206，客户端记录差异比较0、local/server buildCode321、65,417个可复用文件，并结束差异更新/验证。原目录及副本五项受保护输入仍匹配；副本AssetHash_Info与当前索引相同。

本轮取得此前缺少的真实资源接受证据，支持有界8槽修复后该启动链能够推进。语音失败取消、76项缺失和完整资源闭包仍分别保留，不能把差异比较0解释成所有文件存在。登录界面为用户观察，日志推进到游戏启动和SDK环境；没有登录动作或10039/10043接受证据。

live-c经私有status身份核验后正常shutdown，退出0、stderr0、端口释放；当前资源计划已失效。无需保留客户端常驻，后续需要保持运行会在试跑前明确说明。下一步恢复最小本地SDK身份与网关入口契约，阶段仍按实际工具/处理器/数据准入，不提前开放大厅或用正式账号状态替代实验身份。
