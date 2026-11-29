# Masurca Regulus 桌面应用

首次配置页和指挥台均可打开独立的「角色查看器」窗口。它可以移动到另一台显示器、调整大小或最大化。再次点击入口会激活已打开的查看器。查看器会查找上次选择的目录、启动器配置和官方安装记录。若客户端是直接复制过来的，可点「选择客户端目录」，选择游戏目录或上一级官方启动器目录。

角色和换装从客户端资源索引列出。按名称或编号选中角色，在「换装」中选择外观。启动器自带解码器，首次点选时读取本机模型和贴图，后续复用当前客户端和资源索引对应的预览缓存。拖动旋转、滚轮缩放、右键平移。同角色换装或切换版本会保留视角。

在查看器左下选择「预缓存全部外观」，确认后会一次准备当前版本收录的全部角色、换装和和谐版，并一并缓存各自可用的持武展示和战斗形态。预缓存期间查看器只显示进度。暂停或完成后可恢复浏览，退出启动器后再次打开也能续跑。完成的 GLB 位于游戏目录的「角色模型缓存」下，展开「缓存位置」可查看当前资源版本的完整路径。手动删除部分或全部预缓存后，查看器会更新数量，可继续补齐缺项。「清除预缓存」会先请求确认，只清理当前游戏版本的预缓存文件。

选好角色、换装及资源版本后，点击「导出当前模型」。查看器内可修改文件名、选择其他目录及确认覆盖。默认位置是 Windows 文档目录下的「角色模型导出」，文件名包含角色、换装和编号。GLB 可导入 Blender 等建模工具；文件保留该外观已解析的网格、材质、贴图、蒙皮骨骼和动作。

在「显示与渲染设置」的「检视与画质」中可使用省电到超清的五档查看器预设，也可以分别调整抗锯齿、阴影分辨率、贴图质量、各向异性过滤和渲染清晰度。首次使用默认为超清，按 GPU 支持选择抗锯齿和过滤档位。贴图最长边可选 512、1024、2048 像素或原始尺寸。切档即时生效，共用同一份模型缓存。已有设置会在重开查看器时恢复。「光照」中的泛光作用于武器和场景的高亮区域。

游戏动漫模式的「曲面明暗过渡」控制身体曲面转入暗部的渐变，默认 80%。发束、袖口等投下的阴影沿遮挡物形成清楚的边缘，可在「角色与地面阴影」中开关。「主光方向」选「场景默认」时，角色展示的主光跟随镜头，训练场的主光固定在场景中。也可手动指定固定或跟随。「渲染清晰度」另提供 2× 超采样，适合放大观察细节。

角色展示从当前客户端对应换装的展示预制体读取专用方向光的方向、颜色、强度和阴影覆盖范围。「主光角度偏移」为 0° 时使用该方向。查看器使用展示场景 X100 中的曝光、对比度和阈值近似其亮部响应，阴影内保留间接光。新配置的视场角为游戏角色展示相机的 28°。

首次查看时先显示基础模型，同一次解码会继续准备该外观的配套武器和形态。单个外观的按需缓存位于启动器用户目录的「角色预览」下。全量预缓存会复用当前客户端及解码器版本的按需模型。资源索引或解码器版本变化后会使用独立目录。

「资源版本」默认跟随游戏。每次打开查看器都会读取 `%USERPROFILE%\AppData\LocalLow\yongshi\AetherGazer\sys_config.ini` 的 JSON 字段 `isLocalization`。`true` 使用默认外观，`false` 优先使用和谐版。仅和谐版会显示额外标注。手动切换只影响本次预览。也可打开以角色或时装编号命名的本地 GLB，和谐版以 `-naive.glb` 结尾。选择「动作」后点击播放，可查看该模型附带的动画，点击停止会回到初始姿态。打开外观时会自动列出配套动作，动作标签旁显示总数。展开可按普攻、技能、受击等分类选择，点击播放才会解码。支持切换的外观在「换装」旁显示「战斗形态」。导出的 GLB 保留当前形态和刚载入的战斗动作。「动作声音」可选中文、日文或关闭。查看器按客户端战斗时间线触发音效与配音，并按原表处理播放概率、候选台词权重和声音起始偏移。缺少音库或时间线时仍可播放动作。声音从本机已安装且与当前角色或换装匹配的音库按需读取，可按中日文互动语音、战斗语音和角色音效分类试听，实际条目取决于本机已安装的音库。声音解码使用随便携包提供的 [vgmstream](https://github.com/vgmstream/vgmstream/releases/tag/r2168)。

安装到新电脑、从已有便携包启动或从源码打包，请从 [Windows 单机部署指南](../docs/deployment.md) 开始。下文保留桌面实现与各阶段的验收记录。

2026-11-08：星枢仪原型已获用户验收，生产 tokens、Ag/Ap 组件和真实 demo 先完成复核，再接入现有业务并通过 root 业务验收。指挥台、环境与存档、GM 工作台、观测与诊断统一使用四项水平导航；独立诊断与游戏服务保持分开。根 `MasurcaRegulus.exe` 已更新，真实游戏启动/正常退出和最终包服务启停已验。[组件与迁移说明](../docs/frontend-redesign/component-migration.md)、[验收记录](../docs/frontend-redesign/acceptance-and-migration.md)。

2026-11-08：应用图标统一使用 Argon 原型的深底红环/天青菱形。SVG、512px PNG 和 16～256px 多尺寸 ICO 位于 `src/renderer/public/`；执行 `npm run icons:build` 重新生成，`npm run smoke:icons` 核对打包 EXE、根启动器与内嵌资源。`npm run smoke:redesign` 可复现设计组件及生产页面业务回归，布局检查使用 `node scripts/redesign-layout-smoke.mjs [预览服务URL]`。

2026-11-08：此前已修复导航草稿/筛选保留、最小窗口 GM 布局、配置失败恢复、待保存目录与切档隔离、错误归属和刷新交互。新增 `npm run smoke:interactions`，这些约束继续保留。见[修复与验收](../docs/refactor/ui-interaction-fixes-20261108.md)。

2026-11-08：首次配置只选环境并添加或新建一个存档，“完成配置”后回指挥台，服务与游戏均需手动启动。日常客户端目录、添加/新建/切换存档均在“环境与存档”操作；列表显示实际等级、昵称和文件更新时间。版本按所选客户端识别，当前官服目录为308/资源321。[实现与验收](../docs/refactor/setup-separation-20261108.md)。

2026-11-07：根目录原生 `MasurcaRegulus.exe` 已绑定 profile v3 / deployment v2 当前用户实例，复用官服原目录，正式按钮暖/冷大厅及运行/退出按钮状态通过，启动免凭据。进程内重定向随退出结束；应用、Python、固定资料与可写数据分离。旧当前用户克隆及旧账户模式保留回退。[实施与验收](../docs/refactor/official-directory-launch-20261107.md)。新设备首配、SDK 网页及新策略真实战斗待验；下方带日期的旧记录保留历史范围。

2026-10-19：G1 已按当前大厅范围收口。桌面新增独立“启动客户端”入口，开服不会自动启动游戏；Windows 凭据由系统窗口处理，游戏运行时先正常退出再关闭管理器。最终包 19 项基础／30 项真实服务控制、113 项单元测试及双 PowerShell 验证通过；新按钮的原生凭据／游戏启动试跑待用户完成。[本轮交付](../docs/refactor/h08-client-launch.md)与[操作步骤](../docs/refactor/h08-desktop-operation.md)。

本工程位于独立 `ag-local` 仓库，产品名为 **Masurca Regulus**，采用 Vue 3 + Electron + TypeScript 与 `@lingyzh/ui@0.6.4`。保留法式配色、专用左侧列表和左右独立滚动；组件参考复用库内文档与 demo。服务总览管理经过准入校验的隔离 Python 服务，材料页保留独立只读检查。

H07 已在真实客户端验证可见大厅、多个模型、赠礼和持久化；关系网剧情尚未实现，相关进度见 [业务准备进度](../docs/refactor/business-progress.md) 和 [大厅契约证据](../docs/refactor/hall-contract.md)。材料页的 bundle 角色规则和历史独立 CLI 兼容进程探针仍保留，和服务总览的本地游戏服务控制互相独立。

当前 scripts 的静态恢复已生成 3,061 条限定名消息、6,889 个字段和 1,368 个闭合消息引用；两次结果一致，桌面 schema loader 验证通过。恢复方法、候选路径与边界见 [静态协议恢复](../docs/refactor/static-protocol-recovery.md)。官方登录抓包已留在本机离线分析，原始 payload 不进入仓库。

## 启动

使用 Node.js 24.19.x–24.x、npm 11。命令在 `D:\ag-local\desktop` 执行：

```powershell
npm ci
npm run runtime:install
node scripts/prepare-character-runtime.mjs
npm run dev
```

源码开发时，上述准备命令把解码器放入 `desktop/out/character-runtime`。更改导出器后加 `--replace` 刷新。正式打包会自动把同一组件放入便携包的 `resources/character-runtime`。换机时复制整个便携包目录即可。

双击仓库根目录的 `MasurcaRegulus.exe` 可启动最新 Windows 包。它校验可执行文件、ASAR 和外置运行时配置的摘要，然后打开桌面界面；默认不开启本地游戏服务。构建机运行 `npm run launcher:build` 可单独生成此入口，`npm run package` 也会自动生成；运行入口本身不需要 Node、PowerShell 或编译器。服务 profile v2（旧账户）/v3（当前用户）绑定独立实例内的应用、Python 和准入制品，不要求源码或 QA 目录作为运行输入。当前用户策略不读取旧账户凭据；干净设备的首次证书与网络配置尚待独立验收。旧 `Start-Masurca-Regulus.bat` 和 `Start-Local-Service.bat` 保留兼容；桌面和 CLI 共用独占锁。

`runtime:install` 显式下载锁定的 Electron；不能依赖本机 npm 的生命周期脚本许可配置。`dev` 先执行类型检查并构建，再打开实际 Electron 窗口；界面修改后重新运行此命令。单独调整组件时使用 `npm run dev:ui`，浏览器预览默认显示组件 demo。

界面采用暖纸色、深墨色和酒红操作色的法式编辑风格，浅色／深色语义 tokens 通过 `@lingyzh/ui` 的主题配置提供。左侧使用 `UList` / `UListItem`；导航和右侧内容分别滚动。组件参考直接装载包内 `@lingyzh/ui/preview`，无需维护第二份通用文档。公共组件及样式先在 `src/renderer/ui` 与服务台预览修改和验收，再供功能界面使用；见 [换库与视觉验收](../docs/refactor/h08-lingyzh-ui-migration.md)。

本机忽略文件 `desktop/runtime.local.json` 仅包含 `version`、`profilePath`、`profileSha256`、`entryPoint` 四个字段。主进程在启动服务前校验该配置、profile、Python 解释器、固定入口、完整准入制品、绑定清单和存档摘要。打包时 `resources/local-runtime.json` 位于 ASAR 外，指向已准备好的安装实例，不携带账号令牌、私钥或存档正文。v1 旧工作区 profile 继续兼容，v2 实例规则见[部署文档](../docs/refactor/deployment-instance-20261107.md)。

## 验证与打包

```powershell
npm run check
npm test
npm run smoke:ui
npm run smoke:console
npm run smoke
npm run smoke:local-service
npm run package
npm run smoke:package
```

- `check`：Vue 与 Node 两侧 strict TypeScript 检查。
- `test`：协议、清单、路径边界与服务生命周期单测。基础 Electron smoke 保持 19 项；当前 TypeScript 全套为 85 项通过、1 项权限限制 skip，Python 关联用例 44 项通过。
- `smoke:ui`：真实构建产物的 Chrome 检查，覆盖 1280 / 960 / 390 宽度、浅深主题、输入、页签和键盘焦点。测试直接从磁盘响应浏览器请求，不经过本机杀毒软件改写的 HTTP 传输。
- `smoke:console`：检查服务总览组件和控制交互。
- `smoke`：隐藏 Electron 窗口中的端到端基础验证，使用独立 QA profile、离屏渲染、只读 fixture 与测试服务实例。崩溃注入仅在两次私有响应验证实例身份后执行。
- `smoke:local-service`：执行桌面本地游戏服务的真实按钮／IPC检查；第二次开服后直接退出应用，父启动器再核对两个controller正常退出和存档字节。底层入口为 `node scripts/launch.mjs --local-game-smoke`，可加 `--packaged` 检查便携包路径。该检查不替代大厅或原生重登验收。
- `package`：创建 Windows x64 便携目录、ASAR 和许可证副本，并生成根目录原生 EXE 入口；不制作安装器、不签名、不发布。每次使用新的 `out/portable-*`，实际路径和 ASAR SHA-256 写入 `out/latest-package.json`。
- `launcher:build`：用 Windows .NET Framework 编译器构建原生 WinExe，保留来源摘要与替换备份；覆盖现有根入口前验证其构建归属。只更新入口，不重新打包 Electron 或变更运行绑定。
- `smoke:package`：启动最新便携包，从仓库根目录工作目录验证，确认不依赖 npm 开发环境或当前目录寻找制品。
- `inventory:client`：只读识别指定客户端目录。完整报告只写入明确指定、位于客户端目录之外且尚不存在的绝对路径。
- `preflight:python`：历史独立兼容进程探针，核对 Python 可执行文件 SHA-256 和完整准入制品包，再启动受控进程检查私有身份、状态、关闭确认和正常退出；报告写到制品目录之外的新文件。它不控制桌面服务总览中的真实本地游戏服务。
- `smoke:python`：使用合成的十类制品 fixture 验证两次 Python 启停及不同实例身份，不连接真实游戏。

示例参数须替换为实际绝对路径；不要覆盖既有报告：

    npm run inventory:client -- --client <客户端绝对路径> --output <新报告绝对路径>
    npm run preflight:python -- --python <python.exe绝对路径> --python-sha256 <python.exe的SHA-256> --entry <controlled_service.py绝对路径> --bundle <完整准入制品目录> --output <新报告绝对路径>
    npm run smoke:python -- --python <python.exe绝对路径>

临时 QA 输出在 `qa/`，打包产物在 `out/`，两者均被 Git 忽略。已记录的视觉与验证结果在 `../docs/refactor/`。

G1 的两轮原生大厅、重登和服务重启持久化已按用户确认收口；本轮新增按钮仍单独等待原生交互验收。当前包的 168 个 dist 文件和 25 个源码映射条目均已核对，见本轮交付记录。

## 模块边界

| 模块 | 职责 |
| --- | --- |
| `src/renderer` | Vue 界面，通过窄 IPC bridge 控制服务并检查材料 |
| `src/renderer/ui`、`demo` | 项目语义 tokens、可复用组件和真实组件预览 |
| `src/preload` | sandbox 下的窄 `contextBridge`，不暴露通用 IPC 或文件 API |
| `src/main` | 窗口、调用来源校验、本机配置准入、Python controller 所有权与原生目录选择 |
| `src/shared` | 请求、响应、错误和状态的 TS 契约与入参校验 |
| `src/service` | 独立诊断服务与纯 TS 校验器；不拥有本地游戏服务生命周期 |

Electron 窗口启用 context isolation、sandbox 和 web security，关闭 Node integration，拒绝外部资源、导航、网页弹窗、webview 和权限请求。主进程按窗口校验 IPC 调用来源。启动器负责诊断、部署、服务控制及客户端启动。角色查看器通过独立权限读取本机模型、动作和声音，并执行预缓存与导出。

服务总览启动前由主进程校验外置配置及完整运行绑定，再通过私有 stdin/stdout 管道启动固定 Python controller。机器协议包含版本、owner UUID、request UUID 和 status/shutdown 两种命令；controller 在启动阶段完成模块、运行时、制品、环境、监听、客户端绑定和 Preview 准入。READY 后主进程再次核对 status。停止服务会等待 phase 正常关闭、监听释放、controller 正常退出和报告写入；协议或关闭失败保留失败状态，不通过 PID、进程名或端口猜测所有权。

`businessReady` 与 `hallPassed` 在当前阶段保持为 `false`。READY 仅表示本地服务通过准入并运行，不代表客户端已进入大厅、业务测试通过或 H08 / G1 已完成。客户端由独立按钮启动；普通界面不显示账号令牌、原始协议正文或存档正文。历史 G1 结论与 READY 状态分开记录。

## 制品检查输入

选择的目录需包含 `manifest.json`，服务器制品位于 `server/`、客户端制品位于 `client/`。示例结构：

```json
{
    "manifest_version": 1,
    "tuple_id": "candidate-5.3.1-unverified",
    "state": "observed",
    "identity": {
        "platform": "unknown",
        "channel": "unknown",
        "architecture": "unknown",
        "app_version": "unknown",
        "resource_version": "unknown"
    },
    "capabilities": { "hall": "unverified" },
    "artifacts": []
}
```

清单状态支持 `observed / imported / static_passed / hall_passed / flows_passed / quarantined`。observed 允许未知身份并返回待补齐项；其他状态拒绝 `unknown` 等占位身份。artifact 结构为 `{ "role": "schema", "root": "server", "path": "schema.json", "sha256": "64 位十六进制摘要" }`；不得使用绝对路径、父目录、ADS、设备名或指向目录外的链接。

齐全判定要求十种 role：`schema / protocol_overlay / runtime_lock / content / seed / login_plan / client_exe / client_sdk / client_index / client_scripts`。每项均流式核验 SHA-256；schema 还校验 JSON 重复键、规范消息全名冲突、字段编号/名称冲突、字段类型、label 和 message 引用闭包，保留限定消息名及字段的 enum 类型/ref，并冻结注册表。当前注册表尚不承载完整来源映射、默认值或枚举取值范围；这些原始元数据应保存在 schema 制品中。全量哈希通过也只说明清单齐全；`declaredHallPassed` 仅反映清单声明，不能替代实际业务测试。

桌面服务现已启动已批准的 Python 初始化阶段，并监听本机 SDK、gateway 和 authentication 接口；TypeScript 侧独立恢复的 TCP 分帧工具仍用于离线检查，没有作为桌面服务的数据通路。bundle 检查继续只读核验清单和十种 role，不会因为摘要齐全就声明大厅通过。protobuf 完整业务编解码、更多业务阶段和存档迁移仍待后续实现。清单最大 1 MiB、schema 最大 32 MiB；文件检查使用只读快照，导入期间应保持制品不变。

## 锁定版本

Vue 3.5.43、@lingyzh/ui 0.6.4、Electron 44.7.0、TypeScript 5.9.3、Vite 8.3.4。依赖使用精确版本和 `package-lock.json`。构建机 Node 版本与 Electron 内置 Node 版本分开；界面展示运行进程的实际版本。

原安装与旧项目仅作基线参考。详细边界见 `../docs/refactor/foundation-scope.md`，安装目录审计见 `installed-baseline.md`。打包会从锁定的生产依赖重建 `THIRD_PARTY_NOTICES.txt`，缺少正文即停止；Electron 自带许可证随便携包保留。
