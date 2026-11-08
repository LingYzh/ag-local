# 当前 Windows 用户运行：独立 profile 准入

> 2026-11-07 路线替代：用户已选择[当前用户轻量直启](current-user-lightweight-launch-plan-20261107.md)。本文完整 profile 隔离门槛保留为历史机制研究，不再约束新路线；新路线只要求本地身份/会话及必要路由有明确归属，普通偏好可以共享。

> 2026-11-07 实验更新：同 SID AppContainer 合成样机已经运行，Known Folder、私有文件/专用注册表 API、受保护哨兵与父子进程隔离通过；普通 HKCU 创建在本探针中仍返回 Access Denied 5，因此透明私有 profile 准入为 false。宿主能读自己的容器文件不作为失败。尚未运行同用户游戏、SDK/TLS/回环或浏览器兼容测试。独立部署旧账户模式已通过暖/冷实机，详见[最新交接](handoff-20261107-deployment-instance.md)与[部署记录](deployment-instance-20261107.md)。下方保留历史调查。

> 2026-11-07：用户要求规划取消隔离账户依赖、降低跨设备自部署成本。新的实施顺序见[当前用户运行与跨设备自部署方案](current-user-deployment-plan-20261107.md)。本文件保留历史调查；目前实际游戏仍使用已验收的 AGLocalLab 链路，同 SID 私有 profile 尚未实现。

> 2026-10-26 决定更新：用户已选择保留 `AGLocalLab`，采用 [Windows 凭据管理器免输入启动](credential-manager-login.md)，已通过两次实际启动及正常退出验证。其余同用户 profile 隔离研究继续保留；不要清空账户口令，也不要把仅改环境变量当作已经完成 profile 隔离。

2026-10-19。用户已选择：保留官方登录和本地设置，先验证独立 profile 隔离，再取消 AGLocalLab 账户。当前版本继续使用原隔离流程；本文件不是已实现的直启能力，也没有授权改写 AnnaC 的 SDK 配置或证书。

## 已查清的边界

现有启动器依赖实际 Windows SID、Known Folder、已加载的 HKCU、LocalLow、SDK 缓存及该用户的证书信任。仅设置 `USERPROFILE`／`LOCALAPPDATA` 环境变量不能重定向这些操作。当前没有已确认有效的客户端 profile 命令行参数。

上游 v5.0.1 的客户端路径参数用于资源版本探测；WinUI 启动的是 Python 服务，没有游戏 profile 隔离或原登录态备份／恢复实现。[源码核对](upstream-v5-reference.md)。因此不采用“运行前覆盖官方配置、退出时恢复”的过渡模式；即使有备份，客户端或管理器异常退出时也不能保证官方状态保持。

## 实现顺序与停止条件

1. **恢复实际访问入口。** 在隔离客户端副本中确认 Unity persistent data、`ys_prefs.json`、游戏 HKCU、CEF/ZFGameBrowser 数据路径及 SDK 登录回调的实际调用链。现有恢复的 Lua、插件和只读结构资料先用足；不能把环境变量重定向当成 Known Folder 或注册表重定向的证明。
2. **先做无游戏的原生隔离样机。** 当前用户令牌下启动受控测试程序，验证私有文件目录、私有注册表配置以及子进程继承。比较原目录／注册表前后结果；模拟启动失败、父进程退出和子进程迟退。若需要进程内 API 重定向，先验证完整调用范围及不支持路径的拒绝方式，再确定实现依赖；不修改原游戏二进制，不直接把未验证的 hook 接入用户游戏。
3. **独立处理 TLS 信任和网络隔离。** 当前用户现有证书和实验用户证书不能互相冒用。需要证明 SDK/浏览器可在选定隔离机制下使用实验信任；若必须新增真实用户信任或系统规则，先列出实际作用域和撤销方式，另行取得对应授权。进程代理仍只设置到被启动的进程，不改系统代理。
4. **生成安装实例配置。** 安装根、客户端副本、内置 Python、data/logs/saves、证书材料及 manifest 由安装实例绑定，不携带开发机的 D 盘路径或私有 QA 目录。保留内容摘要和单一存档所有者；不能靠删除绑定来获得便携性。
5. **最后接入现有启动按钮。** 新模式要求当前 SID 与实例 profile 匹配，明确显示使用的本地存档。服务和客户端仍为两个入口。取消密码提示必须发生在隔离通过之后，不能先放开身份校验。

## 完成口径

- 当前用户下首次启动、正常退出、异常退出、重登及完整服务重启均正常；不再要求创建 AGLocalLab 或输入其他 Windows 用户密码。
- 使用专用 profile 的游戏和浏览器不会读取／写入官方 SDK 登录态；官方 `ys_prefs`、游戏注册表及已有本地设置在整个运行期间保持，不只在退出后恢复。
- 原生进程测试覆盖所有需要的子进程；隔离不能建立时拒绝启动，不回退到官方 profile。
- 分发包在新根目录和另一台干净机器上可生成自己的绑定；没有开发机盘符、私有快照、token 或证书私钥泄漏。
- 本地存档和原有 G1 业务能力保持；新增模式单独完成原生验收，历史实验账户验收不自动继承。

本阶段的下一项是访问入口和原生样机验证。F02 的退出监控修复、F04 的重复校验优化可独立交付；它们不代表 F03 已完成。[检查点后待办](business-progress.md)。

## 入口调查（2026-10-20，只读）

### 实际查到

- 复用了已恢复的 UnityFS/LuaJIT 静态结果，没有执行 Lua 或客户端。完整脚本报告由 `tools/research/current_client_static.py` 生成，绑定脚本包 SHA-256 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`；报告记录 `lua_execution=false`、`client_launch=false`、`packet_capture_read=false`。[H05 报告与范围](h05-sdk-entry-contract.md) · [静态报告](../../qa/h05/current-client-static-stream-final.json) · [静态提取器](../../tools/research/current_client_static.py)
- 已有登录 Lua traces 中，`LoginAction.lua` 含 `PlayerPrefs.GetString/SetString`，`main.lua` 含 `GetInt/SetInt/SetString`，`PlayerData.lua` 含 `GetInt/SetInt`，`LoginView.lua` 含 `GetString/SetString`。对应清单绑定同一脚本包 SHA，并标记未执行 Lua／客户端。[LoginAction 与 main](../../qa/h07/current-assets-20261016-b/manifest.json) · [LoginView](../../qa/h07/current-assets-20261017-j/manifest.json)
- 隔离客户端的 `AetherGazer_Data/app.info` 标识 `yongshi` / `AetherGazer`。Unity 文档说明 Windows PlayerPrefs 位于 `HKCU\Software\<company>\<product>`；Windows `Application.persistentDataPath` 通常位于 `%USERPROFILE%\AppData\LocalLow\<company>\<product>`，由 `SHGetKnownFolderPath(FOLDERID_LocalAppDataLow)` 解析。[PlayerPrefs](https://docs.unity3d.com/ru/2019.3/ScriptReference/PlayerPrefs.html) · [persistentDataPath](https://docs.unity3d.com/kr/current/ScriptReference/Application-persistentDataPath.html)。本地 H04 记录已确认相应的游戏 HKCU 键与 LocalLow 路径；没有导出注册表值。[H04 路径核对](h04-client-profile-isolation.md#L5)
- 只对隔离副本 `D:\ag-local-lab\clients\5.3.1-307-321` 下 9 个入口／SDK／浏览器二进制和 IL2CPP metadata 做了有界 ASCII 字符串检索（另对目标路径词作 UTF-16LE 检索），没有递归扫描资源目录。结果：`GameAssembly.dll` 和 `UnityPlayer.dll` 都命中 `persistentDataPath`、`PlayerPrefs`、`SHGetKnownFolderPath`、`RegOpenKeyExW`；`taptap_api.dll` 命中 `RegOpenKeyExW`。这是二进制内符号文本证据，尚未反汇编到调用点。工作区和 PATH 均未发现专用 `strings.exe`，检索使用已有 `rg -a -o`；未下载或安装扫描／hook 依赖。
- 只枚举了实验用户 `C:\Users\AGLocalLab\AppData\LocalLow\yongshi\AetherGazer` 的文件名，没有打开任何 prefs 文件。该目录可见 `ys_prefs.json`、`ys_mix_prefs.json`、`Player-browser.log`；说明实验用户的 SDK 相关文件实际落在 LocalLow，但不证明哪个模块读写它们。脱敏盘点报告没有导出 prefs 内容、值名或私有名称；其 `sdk_candidate` 也明确标记文件名和 loader path 未被证明。[实验 profile 脱敏盘点](validation/h04-h06/local-sdk-profile-observation-01.json)
- `AetherGazer_Data\Plugins\zf_cef.dll` 包含通用 CEF 的 `user-data-dir`、`profile-directory` 字符串，并命中 Known Folder／注册表符号；相同检索在 `GameAssembly.dll`、`ZFGameBrowser.exe` 和 `ZFProxyWeb.dll` 没找到这些 profile 参数。现有启动脚本对游戏只传 `-logFile` 并设置明确工作目录；跨用户实验以 `AGLocalLab` 和 `LoadUserProfile=true` 建立真实 Windows profile，不是同 SID 的路径隔离。[客户端启动参数](../../tools/lab/start-client-observation.ps1#L248) · [Unity Player 参数说明](https://docs.unity3d.com/2019.4/Documentation/Manual/PlayerCommandLineArguments.html)

### 尚未知与下一步边界

当前静态材料没有证明 `ys_prefs.json` 的调用者、loader 或构造路径；也未把 `SHGetKnownFolderPath`、`RegOpenKeyExW` 的二进制命中归属到具体调用点。CEF 的通用 profile switch 不证明 ZFGameBrowser 会接受游戏命令行转发，更不能替代 Unity LocalLow、PlayerPrefs/HKCU 或 SDK JSON 的隔离。未发现游戏 profile/prefs 路径参数；这个结论限定于静态检索和已读到的启动代码，不排除自定义或运行时拼接参数。调查没有启动游戏，也没有读取正式用户的 `ys_prefs`／HKCU 原值。

若目标是在同一 Windows SID 下把这些 Known Folder、HKCU 和 SDK 文件改投到独立 profile，当前没有已证实的普通环境变量或客户端参数方案；必须由 root 决定评估 OS 级虚拟化还是进程 API 重定向／hook。接下来的最小验证应先用无游戏受控程序覆盖 Known Folder 查询、HKCU 打开、直接文件访问及子进程继承，并验证无法完整隔离时拒绝启动；该样机只证明 Windows API 隔离能力，不代表游戏兼容性。涉及新增 hook 依赖或接入时停止，另行完成架构决策与安全边界评审。
