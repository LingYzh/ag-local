# ag-local

从 Alpha-Persei-Cluster 分离的本地服务重构工程，当前桌面产品名为 **Masurca Regulus**。工程包含 Vue 3 / Electron / TypeScript 桌面应用、隔离 Python 本地服务、协议恢复工具和 TCP codec。5.3.1 / 307 / 321 隔离客户端已通过本地 SDK、网关和游戏认证，抵达 10200 初始化请求边界；见 [H06 真实验收](docs/refactor/validation/h04-h06/client-observation-21.json)。H07 已在真实客户端验证可见大厅、多个模型、赠礼和持久化；关系网剧情尚未恢复，相关范围见 [H07 最小大厅初始化](docs/refactor/h07-minimal-hall-initialization.md)。

G1 已按当前大厅范围收口：两轮原生客户端及独立服务实例绑定已核验，用户确认已实现流程和重登／重启持久化可用。登录界面偶发 404 与未触达资源保留为范围限制。[G1 收口与证据](docs/refactor/g1-hall-acceptance.md)。桌面服务总览管理隔离 Python 服务，材料页的只读检查和 `Start-Local-Service.bat` 命令行入口继续保留。

实施依据保存在 [docs/plan](docs/plan/)，当前状态见 [业务准备进度](docs/refactor/business-progress.md)、[大厅契约](docs/refactor/hall-contract.md) 和 [H08 桌面验收记录](docs/refactor/h08-ui-acceptance.md)。桌面使用 `@lingyzh/ui` 与法式配色，左侧列表和右侧内容独立滚动，组件参考直接复用库自带文档与 demo。[换库说明](docs/refactor/h08-lingyzh-ui-migration.md)。

按 [5.3.1 大厅推进计划](docs/plan/AG-Local_531_Hall_Execution_Plan_v1.0.md) 执行。P0 的修复与可复现验证记录见 [P0 验收报告](docs/refactor/p0-validation.md)，后续按真实客户端阶段推进最小大厅链路。

## 开发

在 `D:\ag-local\desktop` 使用 Node.js 24.19.x–24.x、npm 11：

```powershell
npm ci --ignore-scripts --no-audit --no-fund
npm run runtime:install
npm run check
npm test
npm run dev
```

桌面、Python 控制面及打包命令详见 [desktop/README.md](desktop/README.md)。

2026-11-07：本机已使用当前 Windows 用户复用官服安装目录，正式按钮暖/冷大厅、运行中按钮锁定及退出恢复通过，启动免旧账户凭据。进程内重定向随退出结束，官服登录状态和原存档保留。见[实施与验收](docs/refactor/official-directory-launch-20261107.md)及[当前交接](docs/refactor/handoff-20261107-official-directory.md)。新设备首次配置、SDK 网页与新策略下的真实战斗仍待验。

双击仓库根目录的 `MasurcaRegulus.exe` 启动经过校验的最新 Windows 包，无需运行 BAT。默认只打开管理界面；“启动服务”只开服，“启动客户端”再单独打开本地游戏。游戏运行时先正常退出游戏，再关闭管理窗口。[EXE 入口与验证](docs/refactor/exe-launcher-20261107.md) · [操作步骤](docs/refactor/h08-desktop-operation.md)。首次从源码构建运行 `npm run package`，已有桌面包时可单独运行 `npm run launcher:build`；二进制不入 Git。旧 BAT 保留兼容，`Start-Local-Service.bat` 仍是独立 CLI 入口，与桌面共用独占锁。跨设备部署及取消隔离账户依赖见[迁移方案](docs/refactor/current-user-deployment-plan-20261107.md)。GM 后续范围见[能力与分期计划](docs/refactor/gm-capability-plan.md)。

Python 静态工具使用固定的 CPython 3.14.6 Windows x64 运行时和带 wheel 哈希的依赖锁。先从仓库根目录建立新环境，再运行隔离的合成测试：

```powershell
$environmentDir = Join-Path (Get-Location).Path 'qa/python-environment-local'
$systemPowerShell = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
& $systemPowerShell -NoProfile -EP Bypass -File tools/python/verify-environment.ps1 -TargetDirectory $environmentDir
if ($LASTEXITCODE -ne 0) { throw 'Python environment verification failed.' }
$pythonExe = Join-Path $environmentDir 'venv/Scripts/python.exe'
& $pythonExe -I -B tools/validation/run_python_tests.py --output qa/python-tests-new.json
```

环境目录与报告文件必须尚不存在。发行包、依赖、离线 wheelhouse 和隔离边界见 [Python 环境说明](tools/python/README.md)；证据工具见 [tools/evidence](tools/evidence/README.md)，报告绑定及 CI 范围见 [验证工具说明](tools/validation/README.md)。原始 PCAP 与客户端制品继续留在本地。

## 迁移来源

重构材料原位于 `D:\Alpha-Persei-Cluster` 的 `codex/refactor` 工作区，分支基准为 `83c03f1d75004ecb9f0ac1484676f6b5181dfa4e`。旧服务源码仍在原仓库；本工程不包含旧启动入口。迁移记录见 [目录迁移说明](docs/refactor/directory-migration.md)，许可见 [LICENSE](LICENSE)。
