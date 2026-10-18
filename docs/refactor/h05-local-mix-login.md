# H05 本地 Mix 身份接续

当前依据是[观察18](validation/h04-h06/client-observation-18.json)，目标仍止于H06。v2响应已被原生SDK接受：第3994行出现Login成功码0，第4004行进入`YSMixLoginInfo`回调，后续区服查询精确使用本地生成的MixID，原整数赋值异常消失。当前404位于尚未开放的区服接口；不能把SDK/Mix已经通过这一步误写为完整H05/H06或大厅通过。旧实例已受控关闭并核验端口释放。

16日21:44的新官方采样已取得，来源、五份关键输入和受限ACL核验通过，成功Mix之后的区服结构已恢复。[新参考](validation/h04-h06/official-region-contract-20261016-01.json)替代此前主日志缺失状态。当前实现与后续试跑入口转到[本地区服与H06网关试验](h06-local-gateway-trial.md)；下方采样命令和MixLogin命令均作为历史记录，不需再次执行。

## 历史：16日首次普通启动没有主日志

用户确认16日直接使用官方客户端正常登录，没有通过采样脚本启动。[采样来源核对](validation/h04-h06/official-sdk-sample-selection-01.json)已按capture时间核对原采样目录：最新完整采样仍为12日22:33的`f295…`，其中密码SDK成功但Mix返回52015；已有Mix成功响应参考为12日02:19的`5cf…`。此前数值宽度判断明确来自后者，不能称为最新正常登录样本。

16日19:43的`Player-browser.log`和CrashSight日志证明本次正常启动留下了旁日志，但它们没有SDK/Mix响应标记；已检查的默认游戏目录没有主`Player.log`。原客户端`boot.config`含`nolog=`，与普通启动没有主日志一致。未读取正式SDK缓存值，未改原客户端配置，未将旁日志冒充成功HTTP证据。

当前操作改为在AnnaC正常会话使用已获批采样器，它显式传入`-logFile`并保存受限日志，不改boot.config、证书、路由或防火墙。5份关键客户端输入和PowerShell5.1只读Preview已复核通过。无需退出正常账号或专门重做密码登录，沿用正常会话自动恢复；到标题界面正常关闭，若自动进入大厅则直接退出、不操作玩法，只返回新Run directory：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Capture -Purpose startup
```

该步骤是官方参照补证，不是实验用户试跑，不输入AGLocalLab密码。以下保留刚完成的本地Mix阶段实现和历史试跑说明；旧Mix实例已关闭，不再按下方历史MixLogin命令重跑。

## 当前接续：单个本地Mix身份

本次实际Restore的run为`sdk-cache-restore-6351a499-3101-4c2b-88d0-fbac9530804b`，用户客户端run为`dafe994b-e52c-4e73-a9de-ea4ab4d6f5a7`。[恢复记录](validation/h04-h06/local-sdk-cache-restored-01.json)确认助手退出0，已知232字节退出状态保全后恢复为283字节原始实验缓存，原归属记录保持不变；root未直接读取实验profile。

Mix实际请求为POST/form748字节、无查询串，恰有`appId`、`channelId`、`nonce`、`signature`、`timestamp`和`channelLoginRespInfo`六项。最后一项是JSON字符串，外层为`errorCode`字符串、`errorMsg`空值及`data`对象。观察16中SDK通道原生回调的16项data与生成响应投影逐值、逐类型相同，含三项SDK补入空值；观察17又由严格Mix处理器验证了完整wire封装、本地SDK token与SDK ID。该请求匹配不等于SDK接受Mix响应，后者本次仍被类型异常阻断。

新增业务入口`v5_server.business.h05_tls_mix_login`，模式为`tls-mix-login`。成功路径只接受上述六字段、PC通道候选值9及严格16字段SDK封装；token与SDK ID必须精确匹配既有本地seed，其余字段同样匹配绑定的本地响应投影。重复字段、额外字段、错误编码、查询串、超限、过期时间及冲突身份均拒绝。appId和signature仅作格式检查，不宣称官方签名认证。

当前本地Mix身份为[显式v2制品](validation/h04-h06/local-mix-identity-generation-02.json)：仍为九字段、引用同一SDK seed UUID和整份制品SHA，`format_version=2`；MixID为本地新生成的十位整数，范围2147483648—9999999999，超出Int32且小于2^53；token为32位随机十六进制前缀、点号和十位ID后缀，共43字节。原九位v1 master及Lab副本保持原字节，仅作为失败试验依据，不静默迁移或回退。新master为`local-mix-identity-v2.json`，实验data保存同名、相同字节副本。公共计划和报告只绑定整份SHA，不导出身份值；十五字段响应仍保留JSON整数类型，不转换为字符串或浮点数。

观察17客户端第3988行的完整响应等于绑定制品，第3994行为`JsonException`，源类型Int32、目标类型Int64。异常值在内存中比较后只匹配`data.id`。获批的既有官方成功样本第4111行使用未加引号、超出Int32的17位整数ID，其余数值字段（包括零充值）具有已记录的兼容形状；这里只保存类型和范围，不复制正式值。[数值契约参考](validation/h04-h06/sdk-mix-integer-contract-reference-01.json)。十位范围是针对这一赋值约束的本地候选策略，不宣称它是官方ID规则或已获原生接受。

当前阶段启动前核对真实业务入口、13个模块、解释器、环境、11种必需制品的SHA及SDK/Mix语义绑定；配置和health各11项，运行计划25项。沿用原SDK成功响应、资源处理及独立公共配置；网关、认证、初始化和大厅全部禁用，不要求未来阶段LoginPlan或种子占位。新启动器`tools/lab/start-client-mix-login.ps1`使用独立`sdk-mix-login.json`，原TokenLogin计划保留为历史，不能混用阶段。

[首版业务阶段验证](validation/h04-h06/sdk-mix-login-preparation-01.json)绑定当时源码：完整Python套件295项中294通过、1项因目录符号链接权限跳过；PowerShell5.1和7.6.6各189项合成断言通过。真实受控进程自检验证本地SDK/公共配置/Mix成功响应，以及15类Mix拒绝、8类token拒绝、7类配置拒绝；日志只含限定元数据，无SDK/Mix身份值。12种运行准入负例（含重新计算哈希后的外来SDK响应、外来seed绑定、Mix token后缀及来源错误）均在监听前拒绝。自检进程正常退出0，并以独占绑定确认端口释放。这些是合成和受控进程证据，不是原生Mix接受证据。后续启动器修正及其最终源码绑定见下文。

v1实例`3bfcd2a7-121c-45d8-a05c-56b4a6b36317`已在修改模型前通过私有控制协议正常关闭、退出0并核验端口释放。[v2实例绑定](validation/h04-h06/sdk-mix-int64-live-preparation-01.json)为`f27bcca3-6c49-4086-84f9-0bffdef8a500`，manifest为`2fa8ffd746e77dbd963ade5098e00519d035f7580482917765984565a1037e3a`。原仅loopback18183、有效期1800秒，现观察18完成后也已受控关闭。[当时实际预检](validation/h04-h06/sdk-mix-int64-preflight-01.json)核验两种PowerShell Preview、stdio status、既有三条防火墙规则、客户端关闭，以及v2副本/运行绑定；SDK seed、SDK响应、缓存归属、证书、hosts、防火墙和全局代理未改。

[v2准备验证](validation/h04-h06/sdk-mix-int64-preparation-01.json)绑定最终源码：完整Python297项中296通过、1项因目录符号链接权限跳过；两种PowerShell各207项通过。模型及HTTP测试验证整数边界、未加引号的JSON整数和十位token后缀，旧策略运行新增回归先失败、修复后通过；PowerShell严格JSON读取器在两个合法边界均读为Int64，拒绝旧版、Int32最大值、九位ID、字符串、浮点和布尔值。真实受控进程自检通过Mix/SDK/配置成功响应与原拒绝用例，14种运行准入负例均在监听前拒绝，新增重绑哈希后的旧格式和Int32身份拒绝。原父流程私有原件校验、子流程副本校验及早期安全记录测试均保留。这些验证仍不能代替原生SDK的下一次接受证据。

首次MixLogin的run为`mix-login-67a568f0-7e11-4a03-a177-ea2984d30735`，父流程仅收到助手退出1，没有子流程或客户端记录。[失败记录](validation/h04-h06/sdk-mix-login-launcher-failure-01.json)。新启动器错误地让实验子流程读取受限QA目录中的Mix原件，且这段静态预检位于子流程的诊断try之外；因此既违反预定访问边界，也没有留下实际失败行号。源码与ACL检查已确认这个依赖缺陷，用同一处“拒绝访问”注入可在原生产函数中复现。

修复保持私有目录权限不变：父流程在Preview和凭据提示前校验实际原件；实验子流程严格校验Lab副本SHA、manifest路径/哈希、SDK seed语义，以及实际服务health中的相同身份绑定。子流程的计划读取与静态预检移入安全诊断try，失败发生在profile、缓存或客户端启动之前时也能留下阶段及行号。SDK入口、运行依赖、身份制品、原初始化器和Restore工具均未修改。

[上轮权限修复验证](validation/h04-h06/sdk-mix-login-launcher-validation-02.json)绑定当时启动器及测试源码，两种PowerShell各196项通过。新增测试实际执行生产子流程的try/catch，分别故意在`plan_load`和`static_bindings`失败，确认精确安全记录已写入且未进入身份、profile、缓存或客户端步骤；计划读取失败时也未调用静态预检。Root另外以同一拒绝访问注入分别执行原版与修复版生产静态校验：原版一次读取私有原件后失败，修复版零次读取且通过，父流程仍拒绝不可读原件。两种PowerShell的真实Preview也通过。当时只改PowerShell而未重跑Python；本次v2修改模型后已按上文重新执行完整Python套件。

用户本次`Restore`的run为`sdk-cache-restore-b75d2b8b-65e8-4d6c-9a00-565bbe48091a`，[已核实成功](validation/h04-h06/local-sdk-cache-restored-02.json)，不应重复恢复。客户端保持关闭，当前仅重试：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-client-mix-login.ps1' -Mode MixLogin
```

凭据提示仅输入AGLocalLab的Windows密码，不输入SDK账号或点击密码登录。启动器仍会先调用冻结初始化器的只读Verify，通过后才启动。等待约一分钟后正常关闭，无需保持客户端启动，返回新的MixLogin Run directory；失败时也保留该次目录，不重做Apply或Restore。

本阶段区服查询仍返回404，因此界面仍可能出现404；验收依据是原生Mix成功回调及后续有效本地MixID，而不是错误提示是否消失。通过后才开放绑定该Mix身份的单个本地区服，再推进10039后实际10042及10043后实际10200。READY、HTTP200或合成测试不能替代这些客户端证据；H05/H06、G0/G1与businessReady均未升级。

## 观察15及恢复工具故障记录（历史）

以下保留此前诊断、两次恢复失败和修复过程，命令及实例均属于历史；当前操作以上方MixLogin阶段为准。

## 已确认的边界

| 链路 | 本次事实 |
| --- | --- |
| 本地token恢复 | POST/form176字节，五字段严格匹配，本地seed token匹配，HTTP200；客户端第3828行完整响应等于绑定制品。 |
| 独立公共配置 | POST/form118字节，恰appId、nonce、signature、timestamp四项，无查询串/未知字段；HTTP200，第3869行记录响应，随后配置onSuccess、ShowWelcome及原生登录回调。该候选请求格式现在已有实际wire证据。 |
| Mix登录 | POST/form748字节；已知appId、channelId、nonce、signature、timestamp均为字符串，另有一项尚未命名的字段。当前观察器按设计返回400，没有生成Mix身份。 |
| SDK后续状态 | Mix onFailure触发SDK Logout，并在第4030行出现ClearData。不能假定原缓存仍保持初始字节。 |
| 区服查询 | 三次独立查询均为action=server，只有action/version，没有mixId；当前服务返回404。不能先填区服成功响应来掩盖上游Mix身份失败。 |

观察器中的`local_seed_token_matched=false`只说明Mix请求没有在现有白名单的顶层token字段完成匹配。它没有解析那一项未知字段，不能据此断言请求没有本地token，更不能放宽为接受任意身份。

## 缓存状态先核实

用户随后运行只读Verify，run为`sdk-cache-43f9726e-ce19-4a57-a92c-a5ae19501331`。助手退出1，失败阶段`verify_cache`、冻结初始化器第560行，即当前文件内容SHA与创建时的归属记录不符；身份、profile和归属校验已先通过。这与观察到的ClearData一致，但尚不能据此判断具体清空了哪些键。

[Verify脱敏证据](validation/h04-h06/local-sdk-cache-post-mix-verify-01.json)绑定失败输入、冻结源码和原归属记录。归属记录没有变化；失败发生在有界读取后的SHA比较，说明该时刻文件存在，但尚未进行当前JSON语义验证，不能称为缓存损坏或已确定清空。

冻结的`initialize-client-sdk-cache.ps1`及原归属记录保持不变。不得反复Apply、跳过Verify、强制Remove或直接写回初始payload。下一步使用固定缓存路径的只读检查，报告结构、长度、与当前本地seed的匹配布尔值，不复制缓存值或读取正式profile。若SDK只是更新了仍属于该本地身份的序列化状态，研究受验证的归属演进；若身份token被清空，先保全当前状态，再设计仅针对已归属实验文件的恢复。具体处理以前述只读结果为依据。

只读工具为`tools/lab/inspect-client-sdk-cache-state.ps1`，仅提供Preview和Inspect。它先核对冻结初始化器的SHA，再导入其中的限定常量与函数定义，不执行初始化器的主流程。Inspect由实际AGLocalLab身份验证SID、profile、HKCU和KnownFolders，只读固定的`ys_prefs.json`，检查前后要求客户端关闭及归属记录不变。它不写缓存、归属记录或注册表；只在新建的`sdk-cache-state-UUID`运行目录写脱敏摘要和失败元数据。整份缓存SHA仅留本机摘要用于后续状态绑定，不输出单个凭据的值或哈希。未知字段名也不导出。

客户端保持关闭，在本机终端执行：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\inspect-client-sdk-cache-state.ps1' -Mode Inspect
```

提示凭据时仅输入AGLocalLab的Windows密码，完成后返回Run directory；失败时同样保留运行目录。

[检查器验证记录](validation/h04-h06/local-sdk-cache-state-inspector-validation-01.json)绑定冻结初始化器、检查器和测试源码SHA。PowerShell5.1与7.6.6各通过165项合成断言及只读Preview，包括空值/缺失/外来token、嵌套账号JSON、大小和深度限制、64行摘要、输出隐私与报告契约。该记录仅包含合成检查；实际Inspect结果见下节。

### 已完成的实际检查

2026-10-16，用户保持客户端关闭，完成`sdk-cache-state-22b2c3b6-2450-4607-a938-34a416d1c143`。助手退出0，实际实验SID、profile、seed和归属记录均通过。当前缓存232字节、两项根键、一个六字段账号；顶层自动恢复token为空，账号列表中的手机号、密码和token仍分别匹配本地seed，没有未知字段。[脱敏记录](validation/h04-h06/local-sdk-cache-state-observation-01.json)。

Root仅从已有本地seed重建原始字节，其SHA等于初始归属记录；再仅把顶层token置空，得到的SHA与实际Inspect快照完全相同。这进一步确认本次变化只在该顶层字符串，不是依据字段长度猜测，也没有读取正式或实验profile原值。

恢复范围因此限定为这份精确的已归属退出状态。专用恢复工具必须在实际实验身份下重新校验当前SHA、seed、原归属记录和严格账号语义，先保存当前字节，再原子恢复生成的原始字节；原归属记录、初始化器和启动前Verify均保留。任何额外变化、外来身份或非预期状态均拒绝，不自动收编新状态。

### 恢复工具与本轮试跑

`tools/lab/restore-client-sdk-cache.ps1`已实现上述限定恢复，只有Preview和Restore两种模式。Restore再次校验这次Inspect报告和助手退出记录的精确SHA、原归属记录、冻结工具、实际实验身份和当前缓存；仅允许这一个顶层token清空变体。恢复前在新建的`sdk-cache-restore-UUID`目录以CreateNew保存`backup.bin`，并核对旧字节SHA；随后在固定SDK目录创建唯一的暂存文件，通过`File.Replace`原子替换，同时保留同目录`.ys_prefs.restore-rollback-UUID-UUID.bak`。完成后用冻结的`Assert-TaskOwnedCacheUnchanged`核验原始归属与账号语义。暂存文件由替换消耗，备份保留供核对，不做宽泛清理。当前尚未在实际profile执行Restore。

[恢复验证记录](validation/h04-h06/local-sdk-cache-restore-validation-01.json)绑定全部工具源码。PowerShell5.1和7.6.6各通过200项断言及源文件Preview；合成临时文件实际验证了原子替换、旧状态双份保全，以及内容不符时拒绝替换。原初始化器、原归属记录及TokenLogin启动前Verify未被修改或绕过。

首次实际Restore在创建运行目录之前被证据校验拒绝，没有请求凭据或写缓存。原因是脚本对`ConvertFrom-TaskJsonStrict`读取的`PSCustomObject`使用哈希表下标取字段；先前合成夹具是有序字典，未覆盖这一序列化边界。已改用兼容两种对象的冻结字段读取器，并增加经生产JSON读取器往返后的接受与拒绝用例；新增用例修复前失败、修复后通过。[修正验证记录](validation/h04-h06/local-sdk-cache-restore-validation-02.json)绑定新源码：两种PowerShell各203项通过，实际保存的Inspect JSON只读校验均通过，未调用Restore父子流程、读取profile缓存或请求密码。入口提前失败时现在输出阶段、行号、类别和HRESULT，不输出异常正文或账号值。

第二次实际Restore的run为`sdk-cache-restore-3d069b02-222a-43a9-a1d8-ec9abe7fa8b8`。凭据助手退出1，子流程失败在`evidence_binding`第376行，父流程`helper_wait`仅传播退出结果；没有`backup.bin`或恢复结果，尚未进入profile身份及缓存读写阶段。两个子流程引用把已定义的`taskRestoreEvidenceReceiptSHA256`误写成缺少后缀的变量，分别影响证据调用及后续归属比较。现已同时修正。[第三版恢复验证](validation/h04-h06/local-sdk-cache-restore-validation-03.json)绑定失败记录和新源码，两种PowerShell各223项通过；新增测试直接执行从生产子流程AST提取的证据调用，修复前复现失败、修复后通过，并对所有Restore前缀变量检查源码声明。实际保存的Inspect JSON经同一调用位置只读复核通过，另一次只读流程审查未发现可确认的额外缺陷。实际profile恢复仍未完成。

服务增加私有事件`sdk_mix_envelope_shape`，以恢复原观察器丢弃的封装字段结构。它只记录经过名称过滤的字段名、类型、封顶长度、编码分类，以及是否见到本地seed token/SDK ID的布尔值；不保存请求值、单个凭据哈希或原始正文。不安全字段名替换为固定占位，字段数组各至多32项、JSON深度和节点受限，事件自身至多6000字节并适配既有8192行限制。诊断不验证签名，不产生Mix身份，Mix仍返回HTTP400。账号、手机号、token或官方缓存均不需要用户输入。

本轮[准备记录](validation/h04-h06/sdk-token-login-mix-envelope-preparation-01.json)绑定：完整Python合成套件288项中287通过、1项因本机目录符号链接权限跳过；启动器两种PowerShell各135项通过；真实受控进程自检通过本地token/公共配置200、8种token拒绝、7种公共配置拒绝及4种Mix400，并证明新增事件只含限定元数据；8种运行准入负例均在监听前拒绝。自检进程已正常关闭并核验端口释放。下一次真实试跑仍须先恢复已知缓存，再由原启动器Verify后启动客户端。Mix成功、区服及10039/10043尚未通过。

实际操作顺序：客户端保持关闭，执行Restore，成功后再执行TokenLogin；两次凭据提示都只输入AGLocalLab的Windows密码。观察欢迎界面或后续404约一分钟后正常关闭，不输入SDK账号、不点击密码登录，无需保持客户端启动。返回恢复与客户端的两个Run directory。若恢复或启动失败，保留该次Run directory，不继续后一步。

本轮已启动实例`b9279d7a-b05f-4f6b-bfc1-b8bcde9247d3`，manifest为`e5cc56a033bc363a739e6d7373895ce347db89e37a41fc1e4b499d249e02735e`，仅监听loopback18183，有效期1800秒。[新计划绑定](validation/h04-h06/sdk-token-login-live-preparation-05.json)保全旧计划后更新四项实验运行制品，没有改缓存或归属记录。[实际预检](validation/h04-h06/sdk-token-login-preflight-05.json)确认两种PowerShell Preview、stdio status、三条既有防火墙规则和客户端关闭状态；实际profile恢复与客户端试跑仍待本机执行。过期或重启后需重建受控实例，不依据旧PID重启或关闭服务。

Restore字段读取修复后，[接续预检](validation/h04-h06/sdk-token-login-preflight-06.json)再次确认同一实例健康、两种PowerShell启动Preview通过；SDK运行模块和manifest均未改变。实际profile恢复仍待用户重试，上述首次失败不计为恢复完成。

子流程变量引用修复后，[当前预检](validation/h04-h06/sdk-token-login-preflight-07.json)复核原受控实例、未改变的运行模块与manifest，以及两种PowerShell启动Preview。该修复只涉及独立恢复工具和校验，不要求修改SDK运行绑定或清除原归属记录。

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\restore-client-sdk-cache.ps1' -Mode Restore
if ($LASTEXITCODE -eq 0) {
    & 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-client-token-login.ps1' -Mode TokenLogin
}
```

## Mix请求与身份实现顺序

1. 从静态SDK资料或有界请求诊断恢复唯一未知字段的角色、编码与嵌套结构。未知字段名/正文不直接输出到公共日志；已恢复的字段才进入白名单。不得以POST748字节或长度相似作为身份验证。
2. 在内存对其声明的SDK身份和token与当前本地seed做确切匹配；重复字段、冲突身份、过深JSON、超限和不支持编码均拒绝。格式校验与签名认证仍分开报告，不能声称已验证官方签名。
3. 明确本地Mix身份、token及其与SDK身份的关系，形成独立且可重复加载的本地来源制品。现有官方15字段响应形状和旧服务仅作为格式参考，禁止复制硬编码官方UID、默认接受任意输入，或在SDK缓存seed中临时塞入额外角色来绕过其九字段契约。
4. 当前Mix处理器、实际依赖、运行时、环境及当前必需制品在监听前核验哈希和语义；未来网关/认证/初始化/大厅阶段继续禁用，不要求未来LoginPlan或大厅种子占位。以本机客户端的Mix成功回调和随后的有效MixID证明这一阶段接受。
5. 再开放绑定该Mix身份的单个本地区服查询，接通H06网关。先以当前客户端在10039后发送10042验收；再开放10043，到客户端10200请求停止。区服404消失、监听READY或发出响应均不能替代这些证据。

## 当时未完成项（历史）

纯值模型`v5_server/business/local_mix_identity.py`已实现独立本地Mix身份、严格序列化和SDK seed引用绑定，[9项针对性测试通过](validation/h04-h06/local-mix-identity-model-validation-01.json)。MixID使用九位整数，与现有十八位SDK通道身份分开；token由本地随机值及该MixID组成。十五字段响应构造器的权限、通道及有效期是明确标记的实验策略。当前没有生成实际身份文件，没有接入监听处理器，也没有宣称客户端接受这些策略；模型不能替代真实请求身份匹配或后续运行制品校验。

缓存变更的具体结构、Mix未知字段、完整本地Mix响应、区服查询及H06真实接受仍未完成。当前工作没有修改正式profile、原客户端、证书、hosts或防火墙。原生SDK这一步的成功不会提升`businessReady`，也不会把H05/H06或G1记为通过。
