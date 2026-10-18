# H08：独立开服与客户端启动

2026-10-19。G1 已按[大厅范围](g1-hall-acceptance.md)收口。本轮优化桌面启动和退出流程，没有扩展游戏 RPC、重新导入账号或修改 GM 数值。

“启动服务”和“启动客户端”为独立操作。打开管理器默认两者都不启动；开服只准备服务和绑定，用户随后按需打开隔离游戏。法式暖纸／酒红与深色配色保留，实心按钮白字，左侧专用列表与右侧内容继续独立滚动。

## 交互与生命周期

公共组件库新增 `ApClientLauncher`，先在真实 Vue demo 完成检查、凭据等待、运行、取消、退出和未知状态预览，再接入业务。初始视觉准入见[组件先行记录](validation/h08/client-launch-ui-preview-01.json)，最终组件状态见[最终预览](validation/h08/client-launch-ui-final-01.json)。主代理已检查浅色、深色、窄屏及实际打包窗口截图。

主进程通过两个无参数语义 IPC 提供客户端状态和启动；renderer 不能提交命令、路径、账号或密码。启动时独立刷新本窗口拥有的服务身份，重新检查固定启动脚本与 profile 哈希，再把操作 ID、实例 ID、manifest 哈希和本窗口 HWND 交给固定 PowerShell 入口。启动器在凭据输入前、创建隔离 helper 前及游戏启动前再次校验绑定。

凭据使用 Windows 原生 CredUI，只接受规范化后的本机 AGLocalLab 用户。密码由非托管缓冲区复制到 `SecureString`，完成使用后清零、释放，不进入 renderer、参数、环境变量或记录。预填凭据的打包和解包已用真实 P/Invoke 与合成数据验证，未弹出凭据窗口。[Microsoft CredUI](https://learn.microsoft.com/windows/win32/api/wincred/nf-wincred-creduipromptforwindowscredentialsw)、[CredPack](https://learn.microsoft.com/windows/win32/api/wincred/nf-wincred-credpackauthenticationbufferw)。

隔离 helper 持有实际游戏 `Process` 对象并等待退出，父启动器再持有该 helper 的实际句柄等待退出。绑定的原子 start／exit 回执与私有 JSONL 管道共同确认本轮生命周期。启动超时或错误后仍等待已创建的 helper，不丢弃仍可能启动游戏的子进程。既有证书、缓存和系统网络规则只验证，不重新 Apply。

游戏运行、等待凭据、启动中或监控未知时，主进程和界面均禁止重复启动及停服。关闭管理窗口先提示正常退出游戏；未知状态只有在父 helper 确认退出后才允许人工确认游戏已关闭。异步停服期间 `DesktopCloseGuard` 封锁新开服等变更操作，并等待两个服务控制器的退出结果；失败时保留窗口，不强杀。GUI 中已移除绕过管理器的终端复制入口；独立 CLI 只保留给原有外部流程。

## 本地验收

| 验证 | 结果与边界 |
| --- | --- |
| Vue／Node 类型检查 | 通过最终 package 构建 |
| Vitest | 113 通过，1 项外部符号链接权限跳过；覆盖身份变化、取消、重复启动、输出污染、迟到退出、helper 尚存活及关窗期间重开竞争 |
| 新原生启动验证 | PowerShell 5.1／7 均通过；真实 pack/unpack、缓冲区清零、本机账号规范化、错误凭据归类、协议与延迟 helper 退出；未调用 Prompt |
| 既有启动器回归 | PowerShell 5.1／7 各 544 项合成验证通过，旧 Preview／CLI 合约保留 |
| 公共组件预览 | 32 项通过；四种宽度、文字避让、白字、独立滚动、分离入口及生命周期锁 |
| 打包 Electron | 19 项基础检查、30 项真实服务控制检查；两次服务 READY 均未打开游戏或凭据窗口；按钮停服、完整重启与关窗停服正常 |
| 启动绑定与包 | profile `83c44eeb…b475e0`；ASAR `57399ba4…e0e3c2`；168 个 dist 文件与 ASAR 逐个相符，25 个编译源码映射条目与当前源码相符 |
| 存档 | v7／revision 104、39 条角色交易；本次前后 SHA-256 完全一致；服务实例已正常停止 |

完整哈希、源码清单、两轮控制器和报告绑定见[汇总证据](validation/h08/client-launch-01.json)。G1 仍对应此前原生试跑的业务组合；本轮新增 GUI 启动不冒充已完成新的原生试跑。

尚需用户验证一次 Windows 凭据框、实际客户端启动／退出及运行中关窗提示。实现与自动验收已交付，这一项在 handoff 中继续标记 pending；无需重做大厅全套功能测试。[按钮试跑步骤](h08-desktop-operation.md)。

## 后续

GM 已形成[能力与分期计划](gm-capability-plan.md)。优先考虑只读摘要、候选变更预览、备份和 revision，再实现类型明确的物品数量事务；角色条件和邮件消息按规则、推送及持久模型逐项扩展。本轮没有实际 GM 写入。
