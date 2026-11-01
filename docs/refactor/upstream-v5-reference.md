# 上游 v5.0.1 源码参考（2026-10-19）

本审查只读上游 GitHub 源码；快照下载到被 `qa/` 忽略的 `qa/upstream-20261019/`，未执行其中代码。检查点为当前 `main` commit `418332bbcd6b402f81388420dacca581e7c997d9`（tree `9b82a9b51e7ea80c1d779d750837d6066b41f154`）及 `v5.0.1` commit `041738120e53eed7228c7500e6be4c94060e8325`（tree `7341ed07b6b69606ad45e9ec3679f5c246c9bbe5`）。[latest commit](https://github.com/Mint-ARK/Alpha-Persei-Cluster/commit/418332bbcd6b402f81388420dacca581e7c997d9) · [v5.0.1 release](https://github.com/Mint-ARK/Alpha-Persei-Cluster/releases/tag/v5.0.1)

GitHub compare 显示 `v5.0.1` 到当前 `main` 有 3 个提交，但只改了 `README.md` 和 `README_EN.md`，运行时代码仍是 v5.0.1。[compare](https://github.com/Mint-ARK/Alpha-Persei-Cluster/compare/041738120e53eed7228c7500e6be4c94060e8325...418332bbcd6b402f81388420dacca581e7c997d9) issue #2 的 2026-10-19 评论称已补 `lua_proto_messages.json`、封包防漏、启动校验与网关异常日志，并通过包内解码验证。[issue comment](https://github.com/Mint-ARK/Alpha-Persei-Cluster/issues/2#issuecomment-6268135919) 发布说明同时明确：原生 GUI 安装和完整玩法回归未完成；不能把打包/协议检查当作完整客户端验收或启动性能证据。

## Web GM 宿主与能力

WinUI 页面的“管理控制台”是 WebView2。导航到 Console 才调用 `EnsureConsoleLoaded()`；服务进程启动后另以 HTTP 探针等待 GM 页面可访问。[MainPage.xaml](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/MainPage.xaml#L180-L205) · [MainPage.xaml.cs](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/MainPage.xaml.cs#L113-L127) · [探针与 WebView2 profile](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/MainPage.xaml.cs#L222-L267)

后端通过 `server_net.py` 从 `v5_server/static_web` 提供 `/web/*` 静态页面，并用 real path/common path 检查限制路径穿越。前端源码在 `v5_server/web_src`，构建产物由本地服务托管；React 前端将账号、角色、背包、邮件、抽卡、商店、设置等按功能分区。[静态路由](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/server_net.py#L113-L128) · [路由挂载](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/server_net.py#L678-L694) · [面板目录](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/web_src/src/App.tsx#L51-L60)

物品和邮件调用分离的 `/api/gm` 端点：背包读取为只读视图，数量写入校验 UID、物品 ID、正数和上限后委托 `InventoryService`；邮件界面先编辑并校验附件，再调用发送接口，服务端写邮件与 GM 审计记录，并尝试给在线连接推送红点。[API 客户端](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/web_src/src/lib/api.ts#L603-L697) · [背包端点](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/gm_api.py#L696-L756) · [邮件端点](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/gm_api.py#L871-L1015)

GM Web 导航没有任务领奖页。任务进度由 `task_listener.py` 订阅游戏事件、更新进度并发 `sc_28007`；实际领奖是游戏 TCP 操作：`operations.py` 的 `TaskSubmitOp` 校验 `progress >= need`，读取 `task_cfg.reward_json`，防重复发放并回 `sc_28011`；`TaskOneKeySubmitOp` 按 ID/类型聚合奖励并回 `sc_28015`。响应顺序及活跃度宝箱处理依赖客户端回调语义。[任务进度](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/task_listener.py#L46-L176) · [单项及一键领奖](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L830-L943) · [一键领奖与响应时序](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L946-L1135)

可借鉴分层和交互：只读查询与写入端点分开、表单先校验、邮件附件单独建草稿、写入经领域服务、在线时推对应通知。不要直接移植任务规则或数据库操作：上游基于完整 `task_cfg` 与服务端 DB；本地 `h07_task_rewards.py` 按已恢复的 protobuf、来源规则、快照投影和持久交易账本限制可领范围。扩展应逐类补当前配置/协议/重复领取和副作用证据。另需避开上游 GM 的默认 UID、通配 CORS、库存服务异常时退化为 `add_currency`、邮件后端缺失时模拟成功等宽松行为；本地 [GM 能力分期](gm-capability-plan.md) 已要求未知目标失败关闭。

## 当前用户、客户端状态与资源路径

| 目标 | 上游实际行为 |
| --- | --- |
| 当前 Windows 用户运行 | WinUI 用普通 `ProcessStartInfo` 在当前宿主进程上下文启动 Python 服务，设定明确 `WorkingDirectory`；需要证书或 hosts 操作时另走提权工具。它不是游戏启动器。[ServerSupervisor](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/ServerSupervisor.cs#L420-L475) |
| 启动游戏客户端 | 没有 `AetherGazer.exe` 启动、替代用户凭据或客户端进程生命周期实现。客户端根目录只作为 `--client-assets-dir` 交给服务端做资源版本探测；WinUI 自己只扫描快捷方式/常见硬编码路径及 `StreamingAssets` 下的 `assethash`。[参数用途](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/main.py#L112-L117) · [路径与版本扫描](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/MainPage.xaml.cs#L555-L590) · [自动探测](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/MainPage.xaml.cs#L677-L727) |
| 游戏登录态 / `ys_prefs` / HKCU / LocalLow | 完整 `LocalServer/` 源码没有游戏 profile 隔离、hook、覆写或备份恢复实现。`%LOCALAPPDATA%\\LocalServer` 下的配置/服务状态和 WebView2 profile 是宿主管理数据；前端 `localStorage` 保存 GM API 地址和所选 UID，不是游戏账号登录态。[每用户目录](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/AppConfigManager.cs#L38-L49) · [GM localStorage](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/web_src/src/lib/api.ts#L390-L417) |
| 证书与游戏数据副作用 | 代码能将根证书导入 `CurrentUser\\Root`，这是 TLS 信任设置，不是游戏 HKCU。资源版号读取客户端文件；CDN 缓存另存服务资源目录，默认还优先 `D:\\PC_DATA` 等历史专盘，不能当成便携隔离的客户端资源路径。[用户证书](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/CertificateManager.cs#L138-L145) · [CDN 目录](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/cdn_proxy.py#L64-L90) |

因此，上游不能作为 F03 所需“当前 Windows 用户启动游戏并保护现有 `ys_prefs`/SDK/登录态”的先例。这个部署/数据隔离决定仍需单独明确；不能从上游推导出覆写或恢复原 profile 是安全的。参考 [H08 当前客户端启动边界](h08-client-launch.md) 与 [业务待办 F03](business-progress.md)。

## 每日任务：上游已覆盖，但以当前客户端契约为准

2026-10-20 补查确认：上游已实现每日单领、一键领取、活跃度宝箱以及每日重置。当前无需先补采成功样本才能开始本地实现。`lazy_timer.py` 以周期水位线触发每日事件，`timer_listeners.py` 重置每日任务与活跃点；`task_listener.py` 将登录任务更新为一次完成。上游使用宿主时区，本地固定 UTC+8 的 05:00，避免换系统时区后错日。[周期水位线](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/lazy_timer.py#L77-L152) · [每日重置](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/timer_listeners.py#L41-L93) · [登录进度](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/task_listener.py#L423-L482)

本地另核对 pinned 321 资源中的 `AssignmentCfg`、`ActivityPtCfg`、`GameLevelSetting` 和客户端处理迹，限定为普通每日 type 6 的 14 项及 point 1 的五档宝箱。经验 item 12、活跃度 item 22 分别投影到账号总经验与活跃点，不能混入普通库存。当前客户端 `CurrencyAction` → `PlayerAction.EXPChange` → `PlayerData.EXPChange` 把 `17023` 的 item 12 数量直接写入 `total_exp`，因此实时通知必须发送累计总经验；等级按当前曲线重算，升级体力奖励另行结算。

当前客户端 `TaskAction.PostSubmit` 会把领取前已达标宝箱的完整奖励数组追加到一键领取展示。服务端须实际持久发放完整奖励，但 `28015.reward_list` 只返回任务奖励；不能照抄上游仅过滤宝箱 item 1 的实现，否则其他宝箱物品仍会重复显示。也不能在任务响应前额外推 `28019`，再让客户端本地追加活跃点。上游普通奖励路径还可能重复发活跃度事件，必须避免重用其事件链造成二次累计。[一键领奖及通知顺序](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L946-L1135)

上游 `ActivityPointRewardOp` 的随机装扮抽选属于自定义附加功能，本地不纳入官方宝箱规则。缺失配置时返回空奖励成功、将未知奖励降级为货币等行为也不采用。战令每日 type 7、未恢复的玩法事件推进以及每周活跃箱不因普通每日接入而自动开放。补采脚本保留为后续真实客户端差异取证工具，当前先完成配置与回调已能支持的实现。

## 启动速度：可复用点与陷阱

可复用的实现模式是：把 WebView2 初始化延迟到用户打开控制台、固定其用户数据目录、用有界异步探针等待本地页面、将服务器工作目录与可执行 Python 路径明确分开、将日志合并到 100ms 节流批次。`FindPythonPath()` 优先查包内 runtime，但也会回退到当前用户/系统安装与 `PATH`，适合开发容错，不适合作为分发包的固定运行时契约。[进程与路径解析](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/ServerSupervisor.cs#L45-L115) · [日志节流](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/LocalServer/MainPage.xaml.cs#L54-L72)

不应照搬的陷阱：`MainPage_Loaded` 每次还会同步读配置、扫描客户端/磁盘、检查端口/hosts，并等待证书检查；所以代码不能证明冷启动更快。`StartServerAsync` 在 `Process.Start` 后即回报成功，Web 页面探针是另一个 fire-and-forget 流程；其异常情况下最多约 25 × (600ms 请求超时 + 300ms 延迟)，且探针失败没有最终 UI 错误。启动前的 `KillPortHolders()` 会按端口 PID 直接杀进程，没有验证 PID 是否属于本应用，不可复制。`Arguments` 也用拼接字符串传客户端路径；新代码应使用结构化参数。源代码没有同条件启动计时，性能结论仍需本地分阶段测量。
