# H05 本地登录态初始化与自动恢复

2026-10-14。用户已选定优先实现单个实验身份的纯本地登录态初始化与自动恢复，验证码浏览器修复后置。目标仍是 H06 的真实客户端接受：先收到 10042，再收到 10200；大厅初始化不在本阶段开放。

## 路线依据

源项目 `v5_server/server_net.py` 的 `_verify_and_create_user` 和 `_verify_token` 使用默认身份并生成或沿用 token；`/sdk-api/pass/user/loginByToken` 在请求到达后提供成功用户数据，Mix 登录随后生成其身份与 token。安装目录中的控制台及 GUI 启动器仅启动服务。已检查的路径未提供首次客户端缓存初始化工具，不能据此认定全新隔离用户可直接跳过原生 SDK。

当前客户端的官方 Token 恢复参考已恢复响应字段形状，见 [登录响应形状](validation/h04-h06/official-sdk-login-shapes-01.json)。随后获批的 [只读缓存结构参考](h05-sdk-cache-shape-reference.md) 恢复了首次缓存的序列化形状；观察12现已证实缓存读取与POST/form恢复请求，本地身份接受仍需真实试验。参考材料不作为正式账号、token、设备标识、实名认证状态或客户端缓存的复制来源。

当前 Lua 的 SDK 回调消费 `id/token/channelId/appId`，网关账号经 `tostring(id)` 生成十进制文本。现有合成 H06 入口要求 `ag-local-` 前缀，与整数 SDK id 不兼容；真实接入时应改为核验本地身份制品的确切 ID 与 token 绑定，不放宽为接受任意账号。

## 最新真实观察

2026-10-15接续：用户已完成Verify run `sdk-cache-549e1d1f-9ff6-4213-97ce-57666efa537a`，助手退出0，缓存和归属记录未变；[只读核验](validation/h04-h06/local-sdk-cache-post-observation-verify-01.json)。阶段专用SDK成功响应、受控实例和新启动计划已准备，两种PowerShell各125项校验通过，Python186通过/1权限跳过。当前操作改用 [TokenLogin](h05-local-sdk-token-login.md)，旧TokenObserve和下文Verify命令保留为历史。新阶段只对确切匹配本地seed的请求返回200，Mix观察仍400；实际SDK身份接受及H06未通过。

[观察11](validation/h04-h06/client-observation-11.json)绑定 run `3cd38a08-619d-402f-b15a-ef2c5e174d73`、实际入口及依赖哈希、三张测试用户证书核验和五项原目录/副本关键输入。客户端完成初始化与索引差异验证，captcha/init 的实际 POST/form 请求得到 HTTP 200。native SDK 的 appId 不匹配旧 Mix appId，其余三个旧格式条件在本次请求中匹配。

用户截图显示验证码页面 `ERR_UNKNOWN`，本地代理未观察到 web 角色连接，也没有密码登录、Mix 登录或本地网关认证。浏览器采用代理或信任证书的情况尚未确定，不能把缺少连接解释为某个已证实的原因。验证码 HTTP 200 不代表验证码回调或 SDK 身份接受。

本次 live-b 服务已通过自身 status/shutdown 关闭，退出码 0、独占绑定验证端口释放、stderr 0。原计划仍是已结束实例的记录，不能直接重新运行 CaptchaObserve。测试用户现有三张证书及防火墙规则保持原授权状态；无须为本次路线变更重复导入。

## 下一步与执行边界

1. 在 AGLocalLab 的真实 token 下只读盘点 SDK 缓存候选与游戏 HKCU。当前代理不能读取该用户的 Local/LocalLow，不更改 ACL 来绕过隔离；由用户在本机输入测试用户 Windows 密码，启动只读助手。盘点不启动游戏。
2. 依据获批结构参考确认缓存位置和字段序列化；加载顺序、时间及 token 内部语义仍保持未知。对已恢复结构生成有实际语义的本地试验数据，以拒绝响应观察是否被客户端读取；不写猜测的注册表值或占位缓存，不复制正式用户状态。
3. 为单个实验身份生成本地 ID 和 token。实际数据、入口、依赖、环境和阶段处理器在开放监听前绑定并核验。先证明缓存读取与请求路径，再补本地 SDK 成功响应和恢复验收；当前拒绝探针不沿用源项目“任意输入成功”的行为。
4. 单独试验首次初始化与退出后自动恢复，记录真实 SDK 回调与下一次请求。若本阶段未计划监听网关，区服/网关阶段明确禁用，不要求提前准备大厅种子或 LoginPlan。
5. SDK 本地身份接受后开放 H06 网关观察阶段，实际 10038 必须绑定本地生成的十进制 ID 和 token。以收到 10042 证明 10039 接受；再开放认证阶段，以收到 10200 证明 10043 接受。到该边界停止，不推送大厅数据。

只读盘点工具为 `D:\ag-local\tools\lab\inspect-client-sdk-profile.ps1`，默认 Preview；Inspect 使用固定 Windows PowerShell 5.1 的凭据子进程，验证 SID、ProfileList、已加载用户 hive、Local/LocalLow Known Folder 和普通路径。它只读取限定游戏/SDK候选位置，输出文件类型、大小和白名单字段类型/长度，不输出值或缓存内容哈希，不解密。

输出写入新的 `D:\ag-local-lab\logs\5.3.1-307-321\sdk-profile-UUID`。路径、文件名和注册表名称仅用于本地定位，不能未经脱敏进入可提交报告。遍历有根目录、深度、文件数、注册表键/值数和正文大小上限；达到上限或发生读取错误时记录未完成，不据此认定缓存不存在。

执行时客户端应已关闭，完成盘点后继续保持关闭。助手不会启动客户端或修改 profile、证书、防火墙、hosts、代理设置。后续真实客户端试验若需要保持窗口打开，会在试验步骤中明确说明。

## 本机执行

2026-10-14 首次 Inspect 在身份/profile 预检阶段退出 1，没有生成 inventory，见 [失败记录](validation/h04-h06/local-sdk-profile-inventory-failure-01.json)。旧 failure 只记录 identity 阶段，不能恢复具体失败点，也不能认定密码错误或确认 SDK 缓存已读取。

复核发现：显式访问 ProcessStartInfo.EnvironmentVariables 会物化调用者环境，而首版只移除了 PSModulePath，没有替换 profile、AppData 或临时目录。现在为凭据助手绑定实验 profile 和本次新建日志目录中的 temp，并在实际 token、ProfileList、hive、原生接口编译、Known Folder、普通路径及最终契约之间分别记录失败阶段。新增错误元数据仅含类别、HResult 和脚本行号，不含异常消息、调用文本或目标对象。该环境问题已修正，但旧记录不足以证明它就是此次失败根因。

修正后的 Preview 和 30 项校验在 Windows PowerShell 5.1.26100.9168、PowerShell 7.6.6 均通过，实际 Windows 注册表接口 smoke 只读取公开 OS ProductName 配置，未读取任何用户缓存。[当前源码绑定验证记录](validation/h04-h06/local-sdk-profile-inventory-validation-03.json)对应当前工具；01/02 保留为早先版本。独立固定 PowerShell 5.1 子进程编译同一原生接口也已通过；该检查没有使用测试用户凭据或读取 SDK 状态，未复现原始错误，不能代替实际用户重试。

首次失败目录保留。用户随后重试的 run `e31950e1-daf8-4123-9ed1-1b3c3fee6d5e` 已成功：helper_exit_code=0，实际用户、SID、ProfileList、已加载 hive 与 Local/LocalLow 全部核验通过，无 failure。2 个注册表键、39 个值，两个限定文件作用域共 3 个文件，未达到读取或遍历上限。[脱敏盘点记录](validation/h04-h06/local-sdk-profile-observation-01.json)绑定输入及当前验证源码。

其中一个 SDK 偏好候选是 60 字节的 JSON 对象，只有两项当前白名单之外的属性，没有记录其名称或值，不能据此识别登录缓存。其余主要是游戏显示/战斗设置；范围内没有恢复身份、token 或已验证缓存加载格式。此次盘点没有覆盖 Roaming、其他 vendor 或客户端目录内存储，不能断言 SDK 登录态不存在。

静态补查绑定当前及副本 GameAssembly/global-metadata 字节一致；未找到可读加载、写入、序列化规则。metadata 的 YS_MIX 碎片处于混淆区，不能作为缓存结构依据。用户随后选择正常 profile 的一次只读结构参考，实际已完成；正式值没有转入实验用户。

在本机普通终端执行：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\inspect-client-sdk-profile.ps1' -Mode Inspect
```

凭据提示中的用户名为本机 `AGLocalLab`，只输入创建该 Windows 测试用户时设置的密码。等待命令结束后，返回 `Run directory` 路径即可；不用粘贴 inventory 内容，不用启动客户端。若出现失败，也返回同一次已打印的目录；helper-status/failure 记录只含受限状态，根代理读取该目录判断下一步。

## 当前验收结论

隔离用户盘点与正常 profile 的只读结构参考已完成。纯本地缓存已创建并验证；[观察12](validation/h04-h06/client-observation-12.json)证实当前客户端读取了该缓存并发送完全匹配本地 seed token 的恢复请求。本阶段按设计返回400，客户端显示账号输入面板；SDK/Mix身份尚未接受，10039/10043尚未尝试，H05/H06未通过。观察服务已正常关闭，旧计划不能再次试跑。

## 首份本地缓存与请求观察契约

本阶段仅核验“客户端读取本地生成 token 并请求恢复”。新入口 `v5_server.business.h05_tls_token_probe` 继续提供已验证的启动配置和本地 321 索引，仅增加固定 open 域名的 `/sdk-api/pass/user/loginByToken` GET/POST 观察，始终返回 HTTP 400。网关、游戏认证、初始化和大厅四阶段明确禁用，不要求未来 LoginPlan、Mix 身份或大厅种子提前齐备。

`local_sdk_cache_seed.py` 以安全随机数生成一个本地 SDK ID、token 和 UUID 制品标识。九项根字段中的 tuple 必须为 5.3.1/307/321。token 使用旧实现提示的 32 位十六进制前缀、点和 18 位本地 ID，长度 51；这只是受控试验假设，当前样本仅证实长度。实验手机号 `13800000000`、密码 `AGLab001` 只用于本地缓存，不向官方服务发送。时间取本机毫秒时间，`isTimeout=false`；二者语义也保留为试验假设。

初始化工具 `tools/lab/initialize-client-sdk-cache.ps1` 在实际 AGLocalLab token 下核验 SID、hive、ProfileList、Local/LocalLow Known Folder、普通路径及关闭状态；仅在 `ys_prefs.json` 不存在时 CreateNew 写入。外层两项为字符串，账号项仍为内嵌 JSON 字符串数组。现有 `ys_mix_prefs.json` 和 HKCU 不改动。工具绑定本地 seed SHA，另建归属记录绑定新文件 SHA、实际 profile、SID 和工具 SHA；不记录凭据原文。

Apply 后 Verify 才允许启动观察。已有缓存、已有归属记录、错误身份、重解析点、变更 seed 或不符归属均拒绝。写入后发生后续错误时保留本次失败目录，不自动覆盖或删除已写文件；需根据该次记录处理。Remove 只删除内容与归属完全一致的本次新建文件，保留归属和删除记录；若客户端自行改写文件，Remove 明确拒绝，不用强制参数绕过。

token 探针开放监听前校验实际入口、依赖模块、锁定运行时、九项当前制品和环境。响应健康信息绑定实例、manifest、seed SHA 和 seed UUID，全部业务接受标志仍为 false。请求只记录已知字段名、类型、限长后的长度，以及是否与当前本地 seed token 完全相等的布尔值；不保留正文、未知字段名、UID 或 token 值。HTTP 400 是本阶段的预期结果，不能把报错当作 SDK 登录成功。

## 本轮验证与下一次本机操作

[初始化验证记录](validation/h04-h06/local-sdk-cache-initializer-validation-01.json)绑定实际工具、生成器和 seed：Python 11 项 seed 测试通过；PowerShell 5.1.26100.9168、7.6.6 各43项校验通过，包括文件句柄有界读取、严格 UTF-8、CreateNew 拒绝覆盖、归属/seed 错误、缓存改写及 junction 拒绝。Preview 实际通过但未读写测试 profile。

[token 阶段准备记录](validation/h04-h06/local-sdk-token-probe-preparation-01.json)绑定新入口、10个依赖/包模块、实际 runtime 清单、8个处理器和9个制品角色。真实隔离子进程自检验证两个 TLS 角色、基础/更新正文、本地索引全量与范围重组、缺失语音清单404；7个 token 请求全为400、日志只有元数据。入口/依赖/seed/配置哈希、环境、搜索路径6项负向准入均在监听前拒绝。受控 status/shutdown 后退出0、stderr0，独占绑定核验端口释放。

新启动器在两种 PowerShell 下各90项合成/AST 校验通过，并分别用实际 manifest/config/seed 副本完成 Preview；此时健康核验为 false，因为服务已关闭。最终相关 Python 回归178项中177通过、1目录符号链接权限跳过；[最终记录](validation/h04-h06/local-token-python-regression-02.json)核验源码始终不变。01保留为测试执行中仍有工具修改、因此未通过来源一致性验收的历史报告，不作为最终验收。首次服务自检发现新入口缺少 `run(context)`，已修复并新增启动前拒绝测试；失败材料继续留本地。

以下是此前的初始化步骤，用户已经完成，不重复 Apply：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\initialize-client-sdk-cache.ps1' -Mode Apply
```

凭据提示只输入 AGLocalLab 的 Windows 密码，不是实验游戏密码或正式账户密码。成功结果应为 `cache_created=true`、`cache_verified=true`、`ownership_receipt_created=true`；`sdk_acceptance_confirmed=false` 是正确状态。返回打印的 `Run directory` 即可，不粘贴 seed 或缓存内容。如失败，保留同次目录并返回，不反复 Apply、删文件或覆盖已有记录。

准备时的 `sdk-token-probe.json` 曾绑定已关闭的自检实例；原计划和副本已保留。用户随后完成 Apply，root 已新建真实受控实例并更新计划，不能把旧自检实例与当前实例混用。现有证书及防火墙无需重新 Apply，本轮未修改其状态，未修改原客户端或正式 profile。

## Apply 完成后的首次自动恢复观察

Apply run `sdk-cache-0922c334-82be-4e58-a335-8f9809e313a2` 的助手退出0，无失败记录；创建、内容验证和归属记录均成功，未启动客户端。root 核验归属 SID/profile 与实验用户一致，seed 与已生成制品一致，工具 SHA 与已验证源码一致，记录的缓存 SHA 与本地生成 payload 一致。[脱敏结果](validation/h04-h06/local-sdk-cache-applied-01.json)不包含实际 SID、账号或 token。root 没有绕过 ACL 读取实验用户 profile，下一次启动仍强制由实际 AGLocalLab token 再做 Verify。

本次实例 `9941b6e1-37cf-44bd-8e95-0af56dc85666`，manifest SHA `40ec25e7aefb93760870afe7bc70b43b6f4d2eafdef319775000e2a812d88ec0`，仅监听 SDK loopback 18183。启动准入、私有 READY/status 已核对；入口及依赖仍与最终验证哈希一致，stderr为空。实际 manifest/config 原样复制到实验 data，旧计划保存在私有 run 中；[实例准备记录](validation/h04-h06/local-sdk-token-live-preparation-01.json)。两种 PowerShell 的实际 Preview 均确认静态绑定与活跃健康匹配，三条已归属防火墙规则只读 Verify 通过；[执行前记录](validation/h04-h06/local-sdk-token-live-preflight-01.json)。该实例已于观察12结束后受控关闭；准备记录保留当时的准入状态，不是当前活跃保证或客户端登录接受。

以下 TokenObserve 已由用户执行，作为历史步骤保留；服务已关闭，不重复运行：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-client-token-observation.ps1' -Mode TokenObserve
```

输入 AGLocalLab 的 Windows 密码。启动器先在实际实验 token 下核验缓存、两张已有证书及 profile/FW/制品归属，再启动副本。本轮走自动恢复，不输入游戏账号、手机号、密码或验证码。若出现语音更新失败，点击取消继续；标题界面可点击一次进入游戏。随后观察约一分钟，记录是否自动登录、出现错误或停在账号输入面板，再正常关闭客户端；不要求保持窗口打开。返回 `Run directory` 和界面变化即可。账户输入面板出现时无需提交登录；本轮到此结束观察。

HTTP400是本探针预期的拒绝结果；缓存 token 匹配只能证明被读取并送到当前实例，不证明 SDK 接受、Mix 身份成功、10039/10043或大厅通过。服务设1800秒TTL，超时后启动器会拒绝失效计划；届时需 root 建立新实例并更新绑定，不修改缓存或重新 Apply。客户端退出时可能改变缓存；在核验本次记录前不重复 TokenObserve 或强制恢复旧文件。

## 观察12：缓存消费与真实 Token 请求已证实

run `98fb4be0-f820-4934-9aca-328dffba117f` 的助手退出0；实际 SID/profile/hive、此前实验 profile、两张证书 Verify、五份原目录/副本输入及网络规则均核验通过。启动前 SDK cache Verify run `420fa91c-5cd0-40fa-9699-1b44ad913988` 确认缓存与归属一致。Player.log 为169856字节、4340条物理 LF 行；第428行的初始化缓存记录包含本次绑定 token，第3794行发起固定 token URL，第3828行记录对应请求结果。

同一受控实例的 connection27 收到实际 POST，正文为176字节 `application/x-www-form-urlencoded`，无查询字段，无未知字段。已知字段均为字符串：appId长度32、timestamp长度13、nonce长度6、signature长度32、token长度51。解析状态parsed，token完整值与本次本地 seed 完全一致，服务发送HTTP400。报告只保留元数据和匹配布尔值，不保存或导出正文/身份/token。该结果补齐了先前缺失的当前SDK方法和正文编码，并证明新建 `ys_prefs.json` 被实际消费；不再需要重复猜测缓存位置。

用户观察到账号输入面板，等待约一分钟后关闭；日志进入 LoginModule 路径，第3958行有 NotifyEXEExit。读取时无活动游戏进程，但没有客户端退出码凭证，不据此记录客户端退出0。未观察到Mix登录、验证码、网关或游戏认证。账号面板与本轮预定400后的恢复失败回退一致；不能据此认定缓存加载失败。

root 对服务再次核验私有status、再发送shutdown；controller退出0、stderr0、独占绑定确认18183释放，无强制终止。脱敏输入/源码/制品/日志哈希、两张证书与缓存 Verify 结果均绑定到 [观察12](validation/h04-h06/client-observation-12.json)。本次没有新的证书、FW、hosts、原客户端或正式profile改动。

接下来只向确切匹配本地身份的实际 POST/form 恢复请求提供阶段专用成功响应，以观察下一条原生Mix请求；其它身份、编码、字段及后续业务阶段仍拒绝。成功响应结构使用既有官方字段类型参考，身份/token全部来自当前本地seed；旧服务25字段及固定枚举只作为试验线索，不能将旧源码的任意token成功逻辑或硬编码UID沿用。Mix、区服与10038的实现需依据实际下一条请求和回调补齐，不与这一步的HTTP200混记。

在下一次启动前，需要核验原生SDK在400和退出后是否改写缓存。当前代理不能直接读取实验profile；用已验证的只读Verify助手取得当前状态，不覆盖文件、不重做Apply：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\initialize-client-sdk-cache.ps1' -Mode Verify
```

输入AGLocalLab的Windows密码；保持客户端关闭，返回Run目录。Verify失败只说明当前状态需要检查，不自动认定缓存损坏；如SDK改写了已归属文件，停止并先恢复其受限结构/本地seed关联证据，不能将固定400重复试验或覆盖旧文件作为修复。
