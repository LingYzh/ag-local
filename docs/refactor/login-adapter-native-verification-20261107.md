# 登录状态适配器实机验证

后续默认已升级为[官服原目录直启](official-directory-launch-20261107.md)：新网络 guard、native 308 兼容和正式按钮暖/冷验收见该页及[最新交接](handoff-20261107-official-directory.md)。以下保留登录状态适配阶段的原始验证范围。

日期：2026-11-07。接续[轻量直启适配决定](lightweight-login-adaptation-decision-20261107.md)。本轮先在 AGLocalLab 验证真实调用和清理，再完成当前用户试验及正式管理器暖/冷验收。当前默认实例见[最终实施记录](current-user-lightweight-launch-20261107.md)；下方 QA 实验入口仍不是日常启动入口。

## 已完成的旧账户验证

原始证据位于 `qa/h08-login-adapter-real-20261107/`，包括每轮请求、适配器事件、客户端日志、进程回执和 Terra 截图。根代理复核图像、产物及状态摘要；Computer Use 使用 6.1 Terra max。未进行战斗、购买或领取。

- UnityPlayer 通过 `SHGetKnownFolderPath(LocalAppDataLow, flags=0)` 获取目录；GameAssembly 的调用栈实际打开 SDK JSON 和 sys_config。其它 `SHGetFolderPathW` 调用包含系统目录，不能一并重定向。
- UnityPlayer 实际使用游戏注册表句柄及 A 版值操作。新视图返回真实私有 backing HKEY，只对明确的普通偏好白名单访问源键；登录值、未知值和子键留私有。TLS bypass 覆盖内部调用，成功 NtClose 后清除跟踪。
- 旧账户点击用户协议、隐私政策实际调用 `ShellExecuteW`，经 Windows 的 URL 处理链启动同 SID 的 `rundll32.exe`。未观察到 CEF 加载，也没有可见的新浏览器窗口。不能将此记录写成“没有浏览器请求”。
- 无效本地 SDK token 会回到 SDK 登录面板，但没有 Logout/ClearData 标记。单独的本地 Mix 400 实验才实际触发 Logout 6 处和 ClearData 1 处。测试代理只连接已有 loopback 服务，未修改运行服务或联系外网。

私有状态首轮 `lab-shadow-r1` 实际进入原存档大厅；同目录、同私有键的 `lab-shadow-cold-r1` 冷重登再次进入相同大厅，没有重复首次协议、动画或画质选择。后者与清理实验使用同一最终 DLL，SHA-256：

`75815bb41840b3524a91ab26613e0f3492e1a90e48b180cdc64f7b63bf95823a`

`lab-shadow-mix-r1` 在该私有状态中再次触发 Logout/ClearData，并正常退出。三轮的源 SDK 文件和源私有 PlayerPrefs 摘要均未改变，且没有在退出后恢复源文件；清理实际留在私有状态中。协议启动在 shadow 下明确返回拒绝，游戏仍可返回和正常退出。每轮 broker 都持有本次创建的进程/Job，已得到 exit 0、Job 清空和无强制终止的配对回执。

正式存档仍为 r666 / 544 条流水；本轮旧账户测试结束时 SHA-256 仍为 `eb6f36685b6ee86da355849c46fb0cd5e22d85f1ec17a0b309e95118002246e0`。当前用户官服文件与游戏 HKCU 的前/中快照相同。合成注入、10 个 broker 启动前负例、旧观察模式回归通过；Python 实验工具组 185 项通过。

根代理汇总准入依据见 `qa/h08-login-adapter-real-20261107/lab-admission.json`，绑定实际输入摘要。只有显式带入完整 Lab 依据的 broker 构建才打开当前用户实验；默认构建继续拒绝真实当前用户游戏。

## 当前用户真实客户端试验

`current-user-r3`、`current-user-cold-r1` 已在 AnnaC 的真实 token 下进入相同大厅，复用原后端和正式存档，不读取旧账户凭据。私有 SDK 缓存由绑定的本地 seed 生成；冷轮复用同一私有目录和注册表键，`stateRewritten=false`，没有重复首次协议、动画或画质提示。两轮正常退出，broker 配对回执均为 exit 0、Job 清空、无强制终止。

`current-user-mix-r1` 在当前用户下真实触发 Logout 6 处 / ClearData 1 处，仍能正常退出。三轮累计 128 次运行中源状态检查，原 SDK 文件、私有登录偏好和共享偏好摘要未改变；退出后未恢复源文件。正式存档保持 r666 / 544 及上述 SHA。root 另作独立运行中核对并复核大厅图像。私有状态最后被 SDK 清空，需要显式的本地缓存修复后才能再用，不能把它当成完整暖缓存。

两枚本地服务公钥已在用户手动确认 Windows 安全警告后安装到 AnnaC 的 `CurrentUser\\Root`，无私钥：`B3D4A7023FDF454E7261EE4420EF96CB69597D9C`、`ECF960484B1E2AC14EA7F9E246C3CCB0BC0A87F6`。已有三条按客户端克隆路径生效的非回环阻断规则覆盖 Any user，本轮只读复核，没有新建规则或修改全局代理。

最初两次启动前失败记录保留：源目录含 83.6MB 宣传视频，快照上限由 64MiB 调到 512MiB；PowerShell 7 传入的 `PSModulePath` 使 Windows PowerShell 5.1 找不到 `Get-FileHash`，改为仅在该子进程环境中去除继承变量。两次均未创建游戏进程。

## 最终原生产物复验

生产命名空间、缺失源目录、状态互斥租约和 SDK 浏览器 DLL 加载前拒绝补齐后，冻结 DLL 为 `a51ffc62b37244e2b4e7bce426142e6590177c743e3b591b2094333794edf493`。对应 `lab-release-warm-r2`、`lab-release-cold-r2`、`lab-release-mix-r2` 三轮重新完成真实旧账户暖/冷/清理验证，全部源 SDK 和两类偏好摘要未变，正式存档未变，配对正常退出。暖轮首次点击曾回到入口，稳定后再点一次成功；无 SDK 错误、Lua 错误或浏览器库拒绝事件，原因未判定；冷轮一次进入成功。此异常按原样保留，不将三轮描述成零重试。

最终依据 `qa/h08-login-adapter-real-20261107/lab-release-admission.json` 对每一份输入绑定 SHA；`broker-release-current-r1` 由该依据打开当前用户分支。测试专用可执行文件和私有 Lab 取证资料不进入生产部署。管理器使用 profile v3、deployment v2 明确选择当前用户策略，不再进入凭据阶段；独立新实例的完整暖/冷启动已通过。

## 实现边界

这是针对可信客户端实际调用的定点适配，不是恶意进程沙箱。8.3、卷 GUID、重解析点、硬链接别名及直接原生注册表访问尚未全面虚拟化；32 位注册表视图和若干未实现 flags 会明确拒绝。尚未支持的外部浏览器/子进程入口也会拒绝。后续按真实客户端证据处理必要路径，不能用 ready 事件单独证明所有状态都隔离。

当前用户原型及独立新实例的正式管理器暖/冷大厅均已通过，运行绑定已更新；见[最终实施记录](current-user-lightweight-launch-20261107.md)。首个正式客户端在动画/QTE阶段正常退出，未算大厅通过；用户澄清圆圈需点击中心，不能将它误判为浏览器异常造成卡死。SDK 首次条款链仍出现一次 ZFProxyWeb 拒载日志，内嵌网页支持不在已通过范围。

跨设备首次配置仍待独立验证。当前仅验证客户端克隆目录，复用官服安装目录的规则需另行设计，以免其路径级防火墙规则影响官服联网。旧账户、凭据、正式存档和官服登录缓存保持保留。
