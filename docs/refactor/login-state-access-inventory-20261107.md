# 轻量直启：登录状态访问清单

> 2026-11-07 更新：本页保留早期常规启动观察。之后的真实目录/句柄、浏览器外链与失败清理取证见[原生验证](login-adapter-native-verification-20261107.md)，当前用户正式管理器暖/冷结果见[实施记录](current-user-lightweight-launch-20261107.md)。浏览器完整 profile 仍未放行。

日期：2026-11-07。对应[轻量直启方案 P0](current-user-lightweight-launch-plan-20261107.md)。已完成常规 token 恢复启动区间的真实进程访问观察，结合恢复代码形成清单，并开始自有程序的合成机制改造。完整 SDK 浏览器和失败/退出清理仍有明确缺口；当前用户真实游戏尚未放行。

## 已确认的状态

| 状态 / 逻辑键 | 读写者及证据 | 时序 / 用途 | 适配决定 |
| --- | --- | --- | --- |
| `ys_prefs.json` | 已验收启动链在实验用户 LocalLow 游戏目录核验；初始化器生成 `YS_SDK_TOKEN_KEY` 和 `YS_SDK_ACCOUNT` | SDK 通道登录前读取本地 token 和账号恢复；历史 SDK/Mix 失败曾改变缓存 | 本地专用，不能向官服原文件写 seed；实际 native reader/cleanup API 仍待动态归属 |
| `ys_mix_prefs.json` | 旧隔离运行已存在，同目录文件名盘点及 Mix 后缓存检查有记录 | Mix 会话/缓存候选；不能仅凭文件名推断完整序列化合同 | 先作为需保护的 SDK 状态；实际读写时序待捕获 |
| `UserID` | `LoginAction.lua` trace prototype14 pc1–3 写 `user_id`，prototype17 pc1–3读回 | 登录结果持久化与恢复 | 本地专用 |
| `UserPwd` | 同 trace prototype14 pc6–8写 `gstoken`，prototype17 pc5–6读回 | 票据恢复；不等于用户输入的明文密码 | 本地专用，不能当普通偏好共享 |
| `AccountID` | 恢复的 `LoginView.lua` PlayerPrefs 调用 | 登录账号输入/缓存 | 本地专用 |
| `SelectServer` / `RegionServerId` / `SERVER_DEFAULT_SELECT_INDEX` | 恢复的 `LoginView.lua` PlayerPrefs 调用 | 登录区服及默认服务器选择 | 本地专用，避免官服与本地路由选择相互影响 |
| `allowHDR` / `allowMSAA` / `text_language` | 恢复的 main/LoginView 显示设置调用 | 显示、语言偏好 | 可共享；不是完整普通键清单 |
| `Player-browser.log` | 实验用户目录盘点 | 浏览器日志 | 放入本地日志；不能由此推断 cookie/profile 路径 |
| `sys_config.ini` | 本轮 AetherGazer.exe 实际 WriteFile 成功1次，位于同一游戏 LocalLow 目录 | 配置含义未恢复，不能按名称假定不涉及 SDK | 与本地游戏数据目录一起分开，不复制官服原文件 |
| CEF cookie/local storage/cache | `zf_cef.dll` 有通用参数字符串和注册表/路径导入 | 浏览器登录页面、状态可能涉及其中 | 路径、参数转发及实际使用尚未证明，暂不放行 |

Lua 来源：`qa/h07/current-assets-20261016-b/LoginAction.lua.traces.json`、`qa/h07/current-assets-20261017-j/LoginView.lua.traces.json`、同批 `main.lua.traces.json`。它们是恢复的指令轨迹，不是本轮动态访问记录。对 `UserID` / `UserPwd` 已由 root 直接逐指令复核；其余调用定位见本轮私有 Lua 清单。

具体定位（prototype/pc）：`AccountID` 在 LoginView 16/15–18 读取、39/31–37 写入；`SelectServer` 在16/52–56读取、39/26–30写入；`RegionServerId` 在35/67–71读取；`SERVER_DEFAULT_SELECT_INDEX` 在12/0–4写入。`SetSDKId` 对应38/0–16，调用 GateWayLogin，不是新的 PlayerPrefs 键，也不是 SDK 路径 setter。当前相关恢复 trace 未见额外登录/区服键或 DeleteKey/DeleteAll；尚未解析的 `ClearTargetUser` 不能解释为已确认的清理行为。私有清单为 `qa/h08-lightweight-login-20261107/lua-inventory.md` 和 `.json`。

现有启动器只给游戏传 `-logFile`，没有已确认的 SDK 私有目录参数；修改环境变量或 CEF 参数的字符串命中不能作为已生效证据。SDK Logout/ClearData 的历史行为与 Lua `OnLogout` 清模块数据分别记录，不将二者等同。

## Native 入口盘点

本轮对现有客户端副本运行 MSVC `dumpbin /imports`，只读输出保存在 `qa/h08-lightweight-login-20261107/*-imports.txt`。

| 模块 | 路径相关导入 | 注册表相关导入 |
| --- | --- | --- |
| GameAssembly.dll | CreateFileW、SHGetKnownFolderPath、SHGetFolderPathW | 本次导入表未见 Reg*；不排除动态解析或其他模块 |
| UnityPlayer.dll | CreateFileA/W、SHGetKnownFolderPath、SHGetFolderPathW | RegOpenKeyExW、RegCreateKey(W/ExW)、RegQueryValueExA/W、RegSetValueExA/W、RegDeleteValueA、RegCloseKey |
| zf_cef.dll | CreateFileA/W、SHGetKnownFolderPath、SHGetFolderPathW | 多项 Reg*，包括 query/set/enum/delete |
| ZFGameBrowser.exe / ZFProxyWeb.dll | CreateFile、GetProcAddress | 本次未见对应直接导入，不排除所载 DLL |

导入表只能证明模块可调用这些入口，不能证明它读取某个文件，不能据此选定只 hook 某一个 API。metadata 使用非标准头，现有字符串检索没有恢复出可配置 SDK 根目录。

## 动态观察结果

微软 Procmon 使用用户保存的目标进程过滤器有界捕获。PML 为94,925,646字节，SHA-256 `0a282916e6fe1da3afbd11dbe35f3e8e0d22a50e4d62fb97b227d813f4fcc254`；CSV 为41,138,984字节，SHA-256 `382cc2660c381cd2f382924a016f723e171dee98c6cbe8b6657d5cd10eeb7247`。原始数据仅放私有 QA，Detail/值未进入摘要。

捕获15:49:04–15:53:04，实际游戏事件15:52:19.3599832–15:53:03.9953582，共135,587条，均为 AetherGazer.exe。服务准备占用了前段，完整大厅和正常退出在捕获结束后；不称它覆盖整段登录/退出。以后同类观察先准备好服务再开始捕获。

| 目标 | 捕获内实际操作 | 证据边界 |
| --- | --- | --- |
| 实验用户 LocalLow 游戏目录 `ys_prefs.json` | 7次成功打开、1次成功读、1次成功写；另1次读为 EOF | 游戏主进程访问已确认；原始内容不导出 |
| 同目录 `ys_mix_prefs.json` | 同样7次成功打开、1次成功读、1次成功写；另1次 EOF | 已证明不是只读残留文件，完整字段语义未恢复 |
| 同目录 `sys_config.ini` | 1次成功写 | 作为本地专用配置处理 |
| `UserID` / `UserPwd` / `RegionServerId` | 各1次 RegSetValue 成功 | 证明真实 token 登录路径也会改这些状态 |
| `AccountID` | 2次查询，NAME NOT FOUND | 确认查询发生，不虚报读回值成功 |
| 普通偏好 | text_language 19次成功查询、2次写；allowHDR 1次写；allowMSAA 1次成功查询；还有窗口/分辨率/显示器键 | 策略已列明确共享白名单，其他键不会仅凭外观当作共享项 |
| 浏览器 | ZFGameBrowser 0事件，已导出 Load Image 未见 zf_cef/ZFProxyWeb；唯一 Process Create 为 UnityCrashHandler64 | 仅描述此区间，不能推广为整个会话没有浏览器或所有 SDK 功能不需要浏览器 |

离线摘要见 `qa/h08-lightweight-login-20261107/login-access-summary-final.json`。SDK 文件的调用栈归属另行核对，不能把 GameAssembly 的导入表当作实际调用栈。游戏 HKCU 中还有未恢复用途及动态名称；生产设计将它们留在本地私有视图，只有已确认普通偏好才共享。

## 机制选择与实施决定

已排除“删掉 AGLocalLab 账户检查即可”的实现：除了 SDK JSON，登录逻辑还会读写少量 PlayerPrefs 身份/路由键。需要适配的粒度是 SDK 状态文件和这些逻辑键，不需要完整 HKCU 或整个 Windows 用户 profile。

客户端已有入口仍优先，但本轮未找到有效参数/初始化 setter 的证据。首版实施选用 **启动前生效的进程内数据目录与 PlayerPrefs 适配**：以本地专用的游戏 LocalLow 目录承载 SDK JSON、sys_config 和相邻数据；仅对游戏自身注册表视图分流，登录/路由及未分类状态留在本地，明确列出的普通偏好共享。无需全 HKCU 或整个用户 profile 虚拟化。

Known Folder 入口优先作为目录适配点，使用固定版本 Microsoft Detours 在程序入口前装载；它比为每次读写/替换单独拼路径规则更容易保持文件操作一致。具体 Known Folder flags、缓存/直接路径和真实句柄识别必须先在旧实验账户客户端中验证；若 SDK 仍走原路径，再补精确文件层覆盖，不直接切当前用户冒险试错。不能以合成 Known Folder 成功代替这些验证。实现接口、缺口和下一项见[适配决定](lightweight-login-adaptation-decision-20261107.md)。

候选应覆盖文件读写、临时文件/替换/删除、必要枚举与子进程；PlayerPrefs 同时考虑 A/W 入口、Unity 实际存储名称和删除操作。普通偏好走原位置；未知键先分类。若实际 SDK/CEF 具备可设目录入口，应采用该入口缩小适配范围。

## 本轮新增工具与尚缺证据

已开始合成机制改造：`tools/lab/login-adapter-probe` 使用固定 Microsoft Detours v4.0.1 源码，验证当前用户非提升进程在自身入口前装载适配、LocalLow 定点返回、指定注册表值 A/W 读写删除及 size/error 语义。实际进程测试通过，源 UserID/UserPwd 合成哨兵不变，共享 allowHDR 更新；错误配置在入口前失败。原始首轮结果保留，最终可复现复跑结果为 `qa/h08-lightweight-login-20261107/adapter-probe-a741f627-8771-4cd7-bbe3-cd845f401609/result.json`，root复核源码/产物摘要和源哨兵通过。它依赖自有 probe 配合提供句柄，未覆盖真实句柄识别、子进程、枚举/整键删除、直接文件路径，也未建立生产启动身份绑定，因此不是游戏可用的适配器。

- `tools/research/login_state_access.py`：只读整理已保存 Procmon CSV，丢弃 Detail、数据值、命令行和个人根路径，保留进程/操作/结果/顺序及目标分类。没有事件不等于没有访问，需同时复核过滤器和捕获区间。
- `tools/lab/login_state_policy.py`：可执行状态规则，区分6个逻辑登录键、明确普通偏好白名单、2个 SDK 文件和 sys_config.ini；未知项保持 unclassified，并指定 private-until-classified。它没有修改注册表/文件，没有接入真实启动，不能生成当前用户准入成功。
- 两模块11项定向检查通过，覆盖敏感数据不导出、权限拒绝不误判读写、UTF16、原子替换、路径穿越和未知状态不默认共享。最终 lab 组185项全部通过、0跳过、源码快照稳定；报告 `qa/h08-lightweight-login-20261107/lab-release-final.json`。中间报告保留。

仍需动态确认：SDK 文件实际读写模块/顺序；Mix 缓存与失败清理；浏览器实际 profile、子进程和参数；PlayerPrefs 物理键名及登录相关实际访问；当前用户信任与进程路由。完成后才能冻结 native adapter 的 API 覆盖和就绪合同，再接新启动策略。

## 保护与当前状态

运行前正式存档备份 SHA-256：`ed7938cb4ec51ec0792aedac9f73ad18521dc5004a576ebf99f7058329c957e9`，r663 / 544。旧模式实际大厅和正常退出后为 r666 / 544，旧544条流水完整，变化仅正常七日/每日/月卡领取及revision；不回滚。最终 SHA-256 `eb6f36685b6ee86da355849c46fb0cd5e22d85f1ec17a0b309e95118002246e0`。

官服6个文件及游戏 HKCU 摘要在 before、暂停、运行中和退出后均相同。root直接复核大厅截图、151实际模块与退出回执后允许停服；服务实例 `f95f6a09-bf21-4e73-9d15-1beab287513f`，客户端run `650c1dbb-a76a-4388-80c2-4bc628d9fef6`。100条请求无业务失败，另17条既有HTTP400拒绝；服务exit0、stderr0、监听释放，管理器关闭。详见私有 `native-review.json`。这轮没有加载新适配DLL到游戏。

Procmon 来自微软官方 Live，Authenticode 为 Microsoft Valid；SHA-256 为 `aa0b10e936feea464348695f8a85a2dcafd2cb3dabd1d47d8a57e7594783b27b`。用户保存 `login-access.pmc`（SHA-256 `33a322c66262d564b28dd877e7efeb5bc9cc17d0b1777fcde78c44d32aef1b27`）并确认所需 UAC。配置期间 Escape 曾触发停止，已在用户明确恢复后继续。离线CSV导出无需额外提权。未修改运行绑定或官服配置。

旧模式仍可用，正式绑定未改。后续不应根据本页将 current-user 判为可用，也不需要重做 AppContainer 探针。

可选的离线PML堆栈查看器持续加载无响应，未获得调用模块；正常关闭超时后，root对准确程序摘要/微软签名、本轮OpenLog路径、无捕获/导出参数、重复创建时间及持有进程句柄核验，再结束这一个离线查看进程。PML/CSV重新摘要一致，未影响游戏/服务，未遗留本轮Procmon进程。证据 `viewer-close.json`；调用模块仍保持unknown。
