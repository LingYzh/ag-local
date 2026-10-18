# H04 客户端用户状态隔离

本文件记录当前客户端的隔离依据与执行状态。独立测试用户已创建；真实 profile 核验与客户端运行按下文的实际记录判定。

## 已核实的路径

安装目录为 `D:\AetherGazerStarter\AetherGazer`，`AetherGazer_Data/app.info` 声明公司 `yongshi`、产品 `AetherGazer`。原用户目录之外还存在：

- `%USERPROFILE%\AppData\LocalLow\yongshi\AetherGazer`，包含 SDK 偏好、混合渠道偏好、配置、缓存和浏览器日志。
- `HKCU\Software\yongshi\AetherGazer`，包含 SDK 令牌、账号、区服选择和用户状态的键。只核对了键类别，没有导出令牌或账号值。

客户端副本本身不能隔离上述状态。未发现已证实的客户端用户目录重定向参数；单独改变 `APPDATA`、`LOCALAPPDATA` 或工作目录不能作为 Windows Known Folder 与 HKCU 隔离的证据。本机没有 `WindowsSandbox.exe`。当前代理进程没有管理员令牌。

用户已选择独立 Windows 标准用户方案，并批准创建 `AGLocalLab` 及四个实验目录的新增 ACL。账户已于 2026-10-11 23:56（UTC+8）由用户在本机完成创建；只读复核确认 Enabled 与归属报告 provisioned 均为 true。网络修改另行确认，不由账户批准扩展授权。

## 可审阅的账户准备动作

`tools/lab/prepare-client-user.ps1` 默认只输出计划，`-Apply` 才执行。脚本采用 ASCII 文件名和源码，可由系统 Windows PowerShell 5.1 执行。

拟创建新的本地标准用户 `AGLocalLab`，账户 30 天后过期，只加入本地 Users 组。密码由用户在本机提升权限的控制台输入；不使用原密码，不进入命令行、报告或仓库。脚本拒绝覆盖同名账户、已有归属报告和含 reparse point 的目标路径。

脚本新增的 Modify 授权仅落在实验副本、服务数据、实验日志、测试存档四个子目录，继承至其子目录；现有 ACL 保留。归属报告写入 `D:\ag-local-lab/isolation-user-AGLocalLab.json`，记录 SID、目录、创建时间和完成状态，不记录密码。发生失败时账户保持禁用，保留报告供定位，不自动删除账户或目录。

这不是文件系统沙箱。本机 D 盘根目录向 Authenticated Users 授予继承的 Modify 权限，新标准用户仍可能访问或修改原客户端目录。上述脚本不会撤销这些既有权限。试跑只能选择核验后的副本，必须另行核验实际进程路径及原输入哈希；如需强制禁止新 SID 写原目录，应将具体 ACL 变更、原 ACL 备份与恢复步骤加入后续批准的系统方案。当前脚本未做该变更。

账户准备脚本不启动游戏、不改 hosts、不装证书、不修改防火墙。须先完成副本逐文件核验；脚本要求实验目录已经存在。

准备命令的形式为：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\prepare-client-user.ps1'
```

实际创建需要在提升权限的控制台追加 `-Apply`，由用户在本机完成密码输入。不得在聊天中提供密码。账户启用不等于试跑准入通过。

首次用户执行在 `New-LocalUser` 参数验证时因 Description 超过 48 字符失败，未创建账户或报告。已将描述缩短至 35 字符，并直接核对本机 cmdlet 的 `ValidateLengthAttribute`（上限 48）；Windows PowerShell 5.1 预览通过。密码对象在创建失败时也会释放。该修正不需要增加系统授权。

## 首次试跑前仍要验证

`tools/lab/start-client-observation.ps1` 默认只做 `Probe`：用户在本机输入新账户密码，脚本以明确账户及 `LoadUserProfile=true` 启动检查子进程，在其真实 token 下调用 `SHGetKnownFolderPath`，核对实际 SID、Windows ProfileList、LocalLow 与 HKCU 游戏状态。输出只落在新的实验 run 目录。Known Folder ID 依据 [微软定义](https://learn.microsoft.com/en-us/windows/win32/shell/knownfolderid)。`Observe` 需先核验已经应用的副本网络规则，再以同一 token 启动副本；日志参数使用 [Unity Player 的 -logFile](https://docs.unity3d.com/2022.3/Documentation/Manual/PlayerCommandLineArguments.html)。

2026-10-12 00:28（UTC+8）首次真实 Probe 的 `7325314b-93b9-4f1f-9394-a4c1e36db0a9/profile-probe.json` 已写出：实际 SID 匹配归属，profile 为 `C:\Users\AGLocalLab`，LocalLow 为该用户的 `AppData\LocalLow`，HKCU 与游戏目录均不存在，client_started=false，未写 failure.json。父脚本随后在退出状态判定处报错；旧版未保存 ExitCode，因此本次具体退出值无法事后复核。该记录证明子进程完成了 profile 检查，不作为父子完整生命周期已通过的证据。

同机 Windows PowerShell 5.1 的 `Start-Process -NoNewWindow -PassThru` 已复现：子进程执行 `exit 7` 后 HasExited=true，但 ExitCode 为 null。PowerShell [相关问题记录](https://github.com/PowerShell/PowerShell/issues/5421) 和 [当前句柄管理实现](https://github.com/PowerShell/PowerShell/blob/master/src/Microsoft.PowerShell.Commands.Management/commands/management/Process.cs) 支持进程包装器的退出状态问题；原 Probe 的具体成因仍属据此推断。修复改用直接创建并持有 `System.Diagnostics.Process` 的创建句柄，仍使用本机输入的 SecureString、新用户及 LoadUserProfile；不将 null 解释为成功。真实退出 0 / 7、空状态拒绝、超时拒绝四项回归通过。新 run 将保存 helper-status.json 或 parent-failure.json；需用户本机重新 Probe 核验跨账户的完整链。该回归未使用凭据，也未启动游戏。

修复后用户重新执行的 `7200b5e3-4de5-4b27-b33a-b0008769236e` 已完成父子完整 Probe：helper_exit_code=0、mode=Probe，实际 SID 匹配，profile / LocalLow 属于 AGLocalLab，HKCU / 游戏目录不存在，无 failure.json 或 parent-failure.json，client_started=false。此次完成记录取代此前“完整生命周期待重跑”的当前状态；首次失败记录仍保留。三条网络规则再次通过只读 Verify。下一步为已批准的 Observe，需用户在本机输入测试账户密码，尚未启动客户端。

用户同时安装了 PowerShell 7，本机实际版本为 7.6.5。当前隔离脚本仍固定系统 Windows PowerShell 5.1 子进程，首次观察沿用已通过的完整路径；一般后续命令可使用已安装的 PowerShell 7。更换子进程解释器需重新核验跨账户、Known Folder、NetSecurity 与生命周期行为。

首次 Observe run `d851516e-6db7-408d-b1bd-05e7dbc2419b` 随后完成，helper_exit_code=0，profile 记录匹配测试用户，client-observation.json 记录从核验子进程启动副本。客户端显示 40014 / -1009，日志证明停在 SDK 启动网关信息连接；未输入正式身份。日志含退出通知和 SDK UnInit，读取时三个副本 EXE 均未运行。该实际启动结果替代此前“客户端尚未启动”的当前状态；网络有效流量验证仍不能仅凭连接失败宣称完成。详见 [观察记录](validation/h04-h06/client-observation-01.json)。

脚本不保存密码、不修改用户代理或原 profile、不自动停止客户端。其 PID/启动时间只作为观察数据，不能授权终止进程。首次入口观察不输入游戏账号或令牌；需要关闭时走实际客户端的正常退出。它不是防御恶意本地用户的沙箱，D 盘继承权限限制仍适用。

1. 明确经当前版本调用点证实的启动入口；如果是独立用户下直接启动游戏，必须加载该用户的真实 Windows profile，不能使用 `/netonly`。
2. 核验实际进程用户 SID、该 profile 的 Known Folder 与 HKCU 归属；客户端日志显式写入实验日志目录。不得复制原用户的 SDK 偏好或注册表值来取得本地身份。
3. 按 H05 证据确定本地路由与阻止官方流量的具体措施。所有会联网的客户端进程及其可执行路径均须纳入观察。固定 HTTPS 名称若不可避免，应另外列出域名、SAN、仅测试用户的信任范围、所有权标记与撤销步骤，再确认所需系统改动。
4. 先完成阶段服务的入口、模块、运行时、环境和数据准入验证，再开放本阶段声明的监听。后续阶段禁用。
5. 记录本次假设、接受证据和停止条件；出现未解决的资源错误、官方目标连接或身份路径偏离时停止，不宣布 H06 通过。

## 撤销边界

账户、ACL、未来网络规则均须按归属报告中的 SID 和准确目标撤销。先确认受控客户端及服务都已正常退出，再撤销实验目录中该 SID 的授权、移除独立账户及其专用 profile。目录和实验记录是否删除另行决定，不自动清除。不得依据名字相似、临时 PID 或 WMI 查询结果删除用户、目录或终止服务。

此方案只解决用户状态的归属边界；完整副本、路由、运行制品准入和真实客户端接受结果各有自己的验收证据。

## 后续 RouteObserve 的状态和环境边界

首次无账号启动已生成测试用户自己的 HKCU / LocalLow 状态，因此不能再次声称状态为空。`RouteObserve` 仅复用 run `d851516e-6db7-408d-b1bd-05e7dbc2419b` 的匿名失败启动状态：核验脱敏摘要、三份原始输入记录的哈希和实际 SID / profile / Known Folder；不从正式用户导入文件或注册表值。客户端 profile 之后若被手工用于账号登录，此记录不再足够，须停止并重新检查。该复用不是全量 profile 内容哈希或恶意用户隔离。

当前非 Probe 启动把 USERPROFILE、APPDATA、LOCALAPPDATA、HOMEDRIVE、HOMEPATH 解析到验证后的测试用户，并把 TEMP / TMP 指向当次实验目录，避免跨用户创建进程继承原用户目录。RouteObserve 只在游戏进程环境设置 http_proxy / https_proxy / all_proxy 为已核验的 loopback 探针、no_proxy 为空。没有系统代理、hosts、证书变更，也不允许该探针转发流量。

父进程在请求凭据前、子进程在启动副本前分别验证探针实例、清单哈希、模式和未通过 SDK / hall 的状态。探针离线或绑定失效则拒绝启动，需重新准备有效运行记录，不使用占位文件。更新后的辅助进程和路由计划十项回归在 PowerShell 5.1 / 7.6.5 均通过；实际 loopback 健康验收由 `tools/validation/check_sdk_route_health.ps1` 核对有效实例及错误实例 / 清单拒绝路径。回归不输入密码、不启动游戏。

## 首次离线入口观察的网络方案（已批准，三条规则已应用）

用户已批准下述三条副本程序规则及独立用户下首次无账号入口观察。2026-10-12 00:20（UTC+8）首次应用创建游戏规则后校验误报而停止。修复后用户已接续应用，当前报告 applied=true；只读 Verify 已核验三条实际 ActiveStore 规则一致。完整 Probe 生命周期复核、有效流量隔离和客户端启动仍等待执行结果。新增系统配置不扩展到 hosts、证书或全机默认策略。

`tools/lab/client-network-guard.ps1` 默认 `Preview`，已由 Windows PowerShell 5.1 完成只读预览。`Apply` 需要提升权限，拟为核验副本中的三个 EXE（游戏、ZFGameBrowser、UnityCrashHandler64）分别创建一条全 profile、全协议出站阻断规则。路径及 SHA 固定到本次副本，不影响原客户端路径。阻断目标地址是 IPv4 中 127/8 以外的地址，以及 IPv6 中 ::1 以外的地址。

不能先阻断 Any 再添加 loopback Allow；显式 Block 优先于冲突的 Allow，因此规则直接排除 loopback。微软资料：[规则优先级](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/rules)、[New-NetFirewallRule 地址范围和程序过滤器](https://learn.microsoft.com/en-us/powershell/module/netsecurity/new-netfirewallrule)。

脚本核验防火墙服务与 profile，在变更前写归属报告，应用后核对 ActiveStore。没有归属报告的同名规则一律拒绝。已有报告时，仅允许精确匹配本次计划且未撤销的部分应用继续执行：先核验全部已有规则，再补齐缺失规则，不删除或改写已存在规则。已报告 applied=true 却缺失规则时拒绝自动修补。`Verify` 只读核验三条规则；`Remove` 只按报告中的准确规则名、组、程序路径撤销。失败时保留阻断和报告供复核。它不改全机默认策略、hosts 或证书，也不启动客户端。规则写入成功仍不等于有效流量隔离，必须保留受控验证记录。

首次校验失败原因是 NetSecurity 把单地址 IPv6 范围 `::/128` 保存为等价的 `::`，原脚本按文本比较误判。修复仅接受这一个等价表示，仍逐项核验地址范围、数量、程序、组、启用状态、方向、动作、profile、协议和端口；没有放宽到 `::/0` 或 `Any`。Windows PowerShell 5.1 下 13 项只读回归通过；实际已有游戏规则通过修正后的校验，`Verify` 准确拒绝尚缺浏览器规则的状态。恢复只需在管理员控制台重新执行 `-Mode Apply`，不删除归属报告、不先 Remove；三条全部核验通过后才更新 applied=true。

覆盖范围有限：程序外委托的系统 DNS、系统浏览器或其他新进程不在这三条规则之内；loopback 上也可能存在其他代理。首次观察不得输入正式账号、密码或令牌，不配置系统代理，需同时观察实际进程路径及连接。若启动外部进程、代理转发或规则不生效，停在入口观察，不继续认证。未知 HTTPS 的返回值不得用通用成功替代。任何后续路由、证书或范围扩展都需具体列明。

审核/撤销命令形式：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\client-network-guard.ps1' -Mode Preview
# Apply / Remove require the elevated console and their respective authorization.
```
