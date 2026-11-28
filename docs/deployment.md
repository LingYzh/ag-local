# Masurca Regulus 部署与运维指南

本文适用于 Windows x64 单机版。已拿到完整便携包的玩家从第一节开始；已有正式档的维护者先看第四节；只有 Git 源码时看第六节。下文的命令使用 PowerShell。

## 1. 准备便携包与客户端

你需要两份独立的文件：Masurca Regulus 完整便携目录，以及已经安装好资源的官服 PC 客户端。便携包随附本地服务和 Python 运行时，玩家机器无需安装 Node.js、npm 或 Python。当前版本识别 **v5.3.1、资源 321** 的客户端，支持已登记的 307 基线和显示为 308 的热修订版。选择目录后以界面实际识别结果为准。

| 手上有什么 | 应从哪里启动 |
| --- | --- |
| 完整便携包 | 将整个目录解压到本机固定位置，运行里面的 `MasurcaRegulus.exe`。同级 Electron 文件、`resources/app.asar`、`resources/local-runtime.json` 和 `resources/first-run-bundle/` 都要保留。 |
| 已发布过的开发工作区 | 双击仓库根目录的 `MasurcaRegulus.exe`。它会校验并打开 `desktop/out/latest-package.json` 指向的包。根目录 EXE 依赖这份指针和对应包，单独拷到另一台机器不能用于安装。 |
| 刚克隆的源码仓库 | Git 中没有 EXE、官服客户端、个人存档或本机发布包。可向提供方取得完整便携包；自行构建所需材料见第六节。 |

从已发布的开发工作区给另一台机器准备便携包时，可在**仓库根目录**查出要复制的目录：

```powershell
$package = Get-Content -Raw -Encoding UTF8 -LiteralPath '.\desktop\out\latest-package.json' | ConvertFrom-Json
$package.directory
Test-Path -LiteralPath (Join-Path $package.directory 'resources\first-run-bundle\bundle-manifest.json')
```

最后一行应返回 `True`。复制 `$package.directory` 的**全部内容**。目标电脑自行安装匹配的游戏客户端，并用将来玩游戏的 Windows 用户完成首配。

## 2. 第一次配置

1. 打开便携包内的 EXE。在「配置本机环境」点「选择客户端目录」，选**直接包含 `AetherGazer.exe` 的游戏目录**。如果外层是游戏下载器，请进入实际游戏子目录。确认界面显示已识别的客户端和资源版本。
2. 选择存档来源。第一次游玩选新建，输入名称。「跳过序章」默认关闭；勾选后按非新手方式进入大厅，第一章进度和关卡奖励仍按实际游玩计算。同一台机器已有完整实例时，可用「添加已有存档」选包含 `control/profile.json` 的实例根目录。持有 `.agbackup` 文件时请走第四节的恢复流程。
3. 新档默认放在 `%LOCALAPPDATA%\MasurcaRegulus`。自选数据位置时选择一个可写的父目录，程序会在其中创建 `MasurcaRegulus`。把数据放在游戏安装目录、源码和便携目录之外，后续即可独立更新程序。
4. 点「完成配置」。首次准备会检查版本和文件，为当前 Windows 用户建立本地运行环境。若出现 Windows 证书确认窗口，核对是本次首配发起的当前用户证书请求，并在系统窗口完成确认。界面回到「指挥台」后，继续第三节。

工厂创建的 SQLite 新档使用独立 ID。默认布局中，存档实例在 `MasurcaRegulus\saves\<存档ID>\`，数据库在实例的 `data\save.sqlite3`。从旧版迁入的正式档可能沿用原数据库路径。查找当前正式库时，以活动 profile 的 `store_path` 为准，读取方法见第五节。

## 3. 开服、登录与正常退出

1. 在「指挥台」核对活动存档，点 **启动服务**。等服务显示已就绪、**启动客户端** 按钮可用后，再点该按钮。日常游玩从这里进入本地服。
2. 首次游戏过场结尾会出现圆圈 QTE，点击**圆心**进入登录界面。进入大厅后应能看到菜单并打开入口。服务就绪表示服务已可接受连接，客户端是否成功进入大厅要看游戏画面。
3. 检验进度保存时，可以读一条已解锁但未读的角色档案。正常退出游戏，等指挥台显示客户端「已关闭」，再点 **停止服务**。重新开服、登录同一存档，确认已读标记仍在。这比只看进程是否启动更能验证部署结果。
4. 日常结束也遵循「退出游戏 → 客户端已关闭 → 停止服务」。切档、改客户端目录、恢复备份前先完成这个顺序。

客户端启动时，如果标准设置文件 `%USERPROFILE%\AppData\LocalLow\yongshi\AetherGazer\sys_config.ini` 存在，启动器会将其内容同步到该实例的客户端状态目录。显示与操作设置可在标准客户端中调整；同步发生在下次启动时。角色、道具、任务和已读进度由服务端存档保存。

## 4. 备份、换机与版本更新

| 目的 | 操作与验收 |
| --- | --- |
| 备份当前进度 | 在「环境与存档 → 备份与恢复」核对活动存档，点 **导出当前备份**，选择 `.agbackup` 的位置，等界面提示导出并通过校验。更新前可记下昵称、等级及修订号。 |
| 恢复到独立档 | 退出客户端并停服。在同一面板点 **选择备份**，核对备份时间、角色信息和兼容结果，再点 **恢复并切换**。程序生成新 ID 和数据库，原档仍在列表里。用新条目登录并核对进度。 |
| 换一台电脑 | 带上完整便携包与导出的 `.agbackup`。在目标电脑安装匹配客户端、用目标 Windows 用户完成首配；若向导需要活动档，先建一个新档。随后在「环境与存档」恢复备份。目标机的运行路径和设备证书由首配生成。 |
| 更新桌面包 | 先导出备份并正常停服，再关闭管理器。将新版便携包解压到独立目录，打开后核对活动档。新包与已登记实例的服务版本可以不同，已有实例仍跟随自己的运行绑定。要在新版运行时上验证旧数据，可从新版恢复备份为独立档，先测登录、业务操作与冷重开。 |
| 正式实例原位升级 | 需要保留原存档 ID 和数据库路径时，由维护者准备对应的 SQLite 运行版本切换。先在正式档副本上验收，再检查并激活新版；记录正式库修订、提交标识及领取凭证数，两次仅开服和停服后重新核对。若切换中断，使用该次发布的恢复流程保全旧绑定与正式库。已有发布实例见[正式升级验收](refactor/sqlite-release-acceptance-20261127.md)。 |

`.agbackup` 是可校验的数据备份。裸 `settings.json`、运行中的单个 `.sqlite3` 文件和桌面的目录索引都不能替代它。备份检查提示「完整但规则不兼容」时，请保留原文件，换用支持该存档版本的包。备份格式与恢复行为见[存档备份说明](refactor/save-backup-inventory-20261110.md)。

## 5. 用 CLI 找到活动档并诊断开服

以下命令适用于已完成配置、使用默认桌面用户目录的实例。可在任意目录运行。先从目录索引取得**当前活动档**，并校验其运行描述与 profile 的摘要：

```powershell
$ErrorActionPreference = 'Stop'
$catalogPath = Join-Path $env:APPDATA 'Masurca Regulus\deployment-catalog-v1.json'
$catalog = Get-Content -Raw -Encoding UTF8 -LiteralPath $catalogPath | ConvertFrom-Json
$entries = @($catalog.entries | Where-Object { $_.id -eq $catalog.active_id })
if ($entries.Count -ne 1) { throw 'Active save not found or ambiguous' }
$entry = $entries[0]
if ((Get-FileHash -LiteralPath $entry.runtimePath -Algorithm SHA256).Hash -ne $entry.runtimeSha256) {
    throw 'Runtime descriptor hash mismatch'
}
$runtime = Get-Content -Raw -Encoding UTF8 -LiteralPath $entry.runtimePath | ConvertFrom-Json
if ((Get-FileHash -LiteralPath $runtime.profilePath -Algorithm SHA256).Hash -ne $runtime.profileSha256) {
    throw 'Profile hash mismatch'
}
$activeProfile = Get-Content -Raw -Encoding UTF8 -LiteralPath $runtime.profilePath | ConvertFrom-Json
$activeProfile.store_path
$servicePython = $activeProfile.python.path
$serviceArgs = @('-B', '-I', '-X', 'utf8', $runtime.entryPoint, '--profile', $runtime.profilePath)
& $servicePython @serviceArgs status
```

如需 CLI 开服，先确认桌面没有在开服。在**同一个 PowerShell 窗口**执行：

```powershell
& $servicePython @serviceArgs check
if ($LASTEXITCODE -ne 0) { throw 'Service preflight failed' }
& $servicePython @serviceArgs start
```

出现 `ready` 后保持此窗口打开。在开服进程内输入 `status` 查看当前修订和监听，输入 `diagnostics` 查看阶段耗时与运行目录，输入 `stop` 正常停服。以 `stopped` 事件与退出码 0 为准。单独诊断最近一次失败时，在已载入上述变量的另一个终端执行 `& $servicePython @serviceArgs diagnostics`。旧 BAT 的 profile 支持范围与当前 SQLite CLI 不同；正式 SQLite 实例使用上面的活动配置入口。[CLI 命令与回执](refactor/local-service-cli.md)

## 6. 从源码构建可部署的桌面包

构建机使用 Windows x64、Node.js `>=24.19.0 <25` 和项目声明的 npm `11.17.0`。**生成桌面代码和生成可首配的发行包需要不同的输入**。后者还需要经过校验的 first-run bundle，其中包含固定 Python 运行时、服务模块、启动文件和客户端配套资料。

1. 在仓库根目录打开 PowerShell，准备桌面依赖：

   ```powershell
   Set-Location -LiteralPath '.\desktop'
   node --version
   npm.cmd --version
   npm.cmd ci --ignore-scripts --no-audit --no-fund
   if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
   npm.cmd run runtime:install
   if ($LASTEXITCODE -ne 0) { throw 'Electron installation failed' }
   npm.cmd run check
   if ($LASTEXITCODE -ne 0) { throw 'Desktop checks failed' }
   ```

2. 准备与**要部署的服务版本**相符、根目录含 `bundle-manifest.json` 的 bundle。沿用现有正式服务版本时，可使用对应完整便携包的 `resources\first-run-bundle`。若改动了服务代码，需要从已准入的 profile、对应摘要、原生适配器构建产物及配套资料重新生成 bundle。仓库中的 [bundle 构建工具](../tools/deploy/build_portable_bundle.py) 接受 `--profile`、`--profile-sha`、`--adapter-build`、`--output` 和显式的文件更新清单，默认预演，`--apply` 才写入。只有干净的 Git 检出、没有这些发布输入时，可构建桌面代码，但不能复现完整首配包。
3. 仍在 `desktop` 目录中，生成可实测的候选包：

   ```powershell
   $bundlePath = (Resolve-Path -LiteralPath (Read-Host 'First-run bundle directory')).Path
   npm.cmd run package -- "--first-run-bundle=$bundlePath" --candidate
   if ($LASTEXITCODE -ne 0) { throw 'Candidate packaging failed' }
   $candidate = Get-Content -Raw -Encoding UTF8 -LiteralPath '.\out\latest-setup-package.json' | ConvertFrom-Json
   $candidate.directory
   ```

4. 用候选目录里的 EXE 和独立存档完成第三节验收。候选包生成后，根启动器仍指向先前发布版。维护者发布时需同步校验桌面包与正式服务实例；仅发布便携包时，包中应包含第一节列出的完整目录结构。省略 `--first-run-bundle` 的打包模式会读取本机 `desktop/runtime.local.json`，适用于已有本机绑定，不能作为新电脑的首配包。[桌面构建说明](../desktop/README.md)

## 7. 常见问题

| 现象 | 先检查什么 |
| --- | --- |
| 克隆后找不到 EXE，或根启动器提示包无效 | 检查 `desktop/out/latest-package.json` 和其中的目录。新电脑使用完整便携包；开发机已有发布包时可在仓库根目录运行 `.\MasurcaRegulus.exe --verify` 校验入口。 |
| 首配一直等待确认 | 查看任务栏里的 Windows 系统确认窗口，处理后回到向导。目录选择错误时，重新选择包含游戏 EXE 的目录并检查识别版本。 |
| 指挥台显示绑定预检失败，启动客户端按钮不可用 | 先看「观测与诊断」及 CLI 的 `check`、`diagnostics`，核对活动档、客户端目录和首个具体错误。目录移动后，在停服状态下通过「环境与存档」重新选择并保存。 |
| 游戏提示「40014 连接版本服务器失败」 | 先确认本次服务已就绪，且游戏是从当前实例启动，再核对客户端版本和同一时刻的服务日志。该提示本身不足以判断是存档还是连接问题。 |
| 停服返回 `stop-blocked` | 先从游戏内正常退出，等管理器确认客户端已关闭，再回到原开服窗口输入 `stop`。保留诊断回执可区分客户端尚在退出和服务仍在运行。 |
| 重登后像是新号，或恢复后进度与预期不同 | 核对活动存档的名称、等级、ID、数据库路径和修订号。恢复会切换到独立副本，旧条目仍可在「环境与存档」中选择。 |
