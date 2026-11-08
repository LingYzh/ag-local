# 原生 EXE 启动入口

日期：2026-11-07，UTC+8。

用户要求直接启动 EXE，并规划取消游戏对隔离 Windows 账户的依赖。本轮新增固定入口 `D:\ag-local\MasurcaRegulus.exe`；账户迁移的范围、技术路线和验收顺序见[当前用户部署方案](current-user-deployment-plan-20261107.md)。游戏仍沿用现有 AGLocalLab 与凭据管理器链路。

## 使用与构建

双击根目录 `MasurcaRegulus.exe` 打开管理器，依次点击“启动服务”和“启动客户端”。重复打开沿用 Electron 已有单实例机制。正常退出游戏后再停服。原来的 `Start-Masurca-Regulus.bat` 保留兼容。

根 EXE 是 .NET Framework 4 的 Windows x64 GUI 程序，manifest 使用 `asInvoker`。正常运行直接创建经过验证的 Electron 进程，不调用 BAT、PowerShell 或 Node，也不弹出控制台。此结论只适用于打开管理器；管理器后续启动游戏仍使用现有 PowerShell helper。

在 `desktop` 目录运行：

```powershell
npm run launcher:build
```

已有桌面包时仅重建入口即可。`npm run package` 也调用同一构建器；编译器取 Windows 自带 .NET Framework 目录，不需要下载新依赖。EXE、构建候选及本机摘要记录不入 Git，分别位于根目录和 `desktop/out`。运行时仍需要已绑定的 Electron 包、服务环境和游戏资源；不能单独复制这个 EXE 到另一台机器当作完整部署。

## 校验与失败处理

入口从自身位置定位 `desktop/out/latest-package.json`，不依赖当前工作目录。验证产品名、固定程序名、包必须位于 `desktop/out` 下、绝对本地路径、目录与文件不得经过 reparse point，以及 EXE、ASAR、外置运行配置三个 SHA-256。文件句柄在检查和创建子进程期间保持打开。

JSON 限制为 64 KiB、有限嵌套深度，拒绝重复字段、错误字段类型、尾随内容和无效 UTF-8。未知参数不转发；仅支持静默的 `--verify`，以退出码返回结果且不启动管理器。默认失败显示中文错误与错误码。子进程工作目录固定为包目录，并移除 `ELECTRON_RUN_AS_NODE`、`NODE_OPTIONS`。

构建先生成候选，再验证旧入口的构建记录与摘要，保留替换备份。发布构建记录失败时恢复原 EXE；若检测到外部修改则保留恢复说明，不覆盖未知文件。构建脚本显式加载 Windows PowerShell 5.1 内置模块，避免从 PowerShell 7 经 npm 继承模块路径时找不到命令。

## 验证记录

- Windows PowerShell 5.1 隔离测试通过：有效启动与只校验、中文/空格路径、无关工作目录、子进程工作目录/参数/环境、缺文件、三个文件各自篡改、越界和相对路径、无效 JSON/重复键/数值字段/过深嵌套/过大输入。生产 WinExe 的 `--verify` 成功与失败均实跑；失败无子进程。
- 构建测试通过：首次发布、已归属入口替换、锁住构建记录导致第二步失败后的回滚，以及回滚后再次构建。
- `npm run launcher:build` 实际生成根 EXE；从 `C:\Windows` 工作目录校验真实包返回 0，本次耗时约 493 ms。JavaScript 构建入口语法检查通过。
- 本轮没有修改业务源文件或运行绑定；未重跑历史全业务套件，也未重新打包 Electron。

可复现入口：`tools/validation/test_desktop_launcher.ps1`、`tools/validation/test_desktop_launcher_build.ps1`。本地证据位于 `qa/h08-exe-launcher-20261107/`；可移交摘要见[验证 JSON](validation/h08/exe-launcher-20261107.json)。

## 原生验证与最终状态

gpt-6.1-terra xhigh 通过资源管理器双击根 EXE，管理器显示已停止，未观察到终端或 UAC。第二次双击复用同一管理窗口。随后正常开服，通过现有凭据管理器免输入启动游戏，进入完整大厅；root 已查看脱敏截图，并核对本次 151 个模块、205 个认证处理器与批准绑定相同。

游戏正常 Alt+F4 后，root 两次核对 started/exited/helper/owner 回执，实例、操作、manifest 和时间绑定一致，客户端及 helper 均 exit 0。之后通过管理器正常停服并关闭窗口；服务 exit 0、stderr 0、监听已释放，没有强杀。

本次实例 `8ed250ed-95db-4eb2-82b5-636266b771ab`，客户端 run `7e95bf57-9433-425d-8ab0-785677051b71`。正式档 r660 → r663，544 条业务事务全部保留、无新增；仅 `daily_sign_claims`、`monthly_card_claims`、`seven_day_sign_claims` 和 revision 变化。登录自动展示了 2、90、20 数量的物品，操作仅关闭展示，没有手动购买或进入战斗。最终存档 SHA-256 为 `ed7938cb4ec51ec0792aedac9f73ad18521dc5004a576ebf99f7058329c957e9`。

游戏请求未出现失败；98 条完成记录中仍有 17 条 HTTP 400 拒绝，包括旧有遥测 content-length 拒绝路径。上一实例也有这类记录，本轮没有修改 HTTP 行为，不将其包装为“全请求零错误”。profile、运行配置、Electron 包记录均与启动前逐字节相同。

根 EXE SHA-256：`78b48efc29734f2fac58af78b660554e6ad6a1afa3697166377285acce8b7a19`。实际 PE 校验为 x64 / Windows GUI，20,480 字节。截图和完整回执留在本地 QA；代码和可移交摘要已经落盘，本轮未提交、推送或迁移 Windows 账户。
