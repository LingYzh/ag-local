# 当前用户轻量直启交接

后续交接已转至[官服原目录直启](handoff-20261107-official-directory.md)。下方描述的是旧克隆实例阶段，不是当前默认；当前正式档为 r667，不得恢复为下述 r666。

日期：2026-11-07（UTC+8）。实际仓库 `D:\ag-local`。本轮已接通当前用户正式管理器启动，6.1 Terra max 完成暖/冷原生大厅，root 核验通过。游戏、管理器和服务均已正常关闭，不能根据旧交接恢复为旧账户默认绑定。

先读[实施与验收](current-user-lightweight-launch-20261107.md)、[原生调用取证](login-adapter-native-verification-20261107.md)和[最终证据](validation/h08/current-user-lightweight-20261107.json)。早期计划与访问清单保留历史观察，最新默认以本页为准。

## 当前运行

- 固定入口 `D:\ag-local\MasurcaRegulus.exe`，包以 `desktop/out/latest-package.json` 为准；当前为 `portable-0Qxxop`。
- 独立实例 `D:\AGLocalInstances\CurrentUser\本地直启 20261107-r2`，安装 ID `7a78bb27-e07b-4ea6-90f8-8d2354279d17`。
- profile SHA `daa700639eca26009b2cb6c4d69ddffefaeafaf0913fae0900674d623604996d`；deployment SHA `79be786a655a817907921ecb9987565ab38984fd4292c43984e19e0ccd073b6e`。
- 最后冷服务 `34a20bf0-822b-4f5b-a3df-e92d8179e37d` 已 stopped，manifest `8f6f089e413d38d79635cf3e79240d67a03609e41614fd6aa211086fde32f5e3`；正常退出、stderr 0、监听释放。
- 正式存档仍是原 `D:\ag-local-lab\saves\5.3.1-307-321\h07-settings-v1\settings.json`，r666 / 544，SHA `eb6f36685b6ee86da355849c46fb0cd5e22d85f1ec17a0b309e95118002246e0`。本轮未改业务、购买、领取或战斗，151 模块 / 205 认证处理器 / 24 UDP / v38 不变。
- 当前 Windows 用户实际 SID 已重复独立核对为 AnnaC `…-1001`；启动阶段为检查→启动，未请求旧账户凭据。

私有状态按安装 ID 位于 `data/client-state/<ID>/LocalLow` 和 `HKCU\Software\AGLocal\Instances\<ID>\PlayerPrefs`，仅普通偏好白名单共享。官服 SDK 文件、登录键和共享偏好摘要在初始化后、运行中与退出后均未变，不靠退出后恢复原文件。

## 改动与关键陷阱

部署 v2 / profile v3 与 native manifest 已在 Python/PowerShell/TypeScript 接通。`current_user_client.py`/`current_user_runtime.py`/`start-current-user-client.ps1` 为正式引擎；旧启动脚本按策略分派。原 SDK namespace 缺失也只推导路径，不创建它；初始化和启动在写入前拒绝私有状态与原目录重叠。

`tools/deploy/import_current_user_instance.py` 默认 preview，Apply 必须显式指定全新私有目标；保留正式档原路径及业务摘要，完整搬迁 3964 项 runtime。它不处理 OS 首次设置，不删除旧资料。目标 r1 在真实开服前被时序修正后的 r2 取代，未删除。

首次服务 Preview 发生在 running-owner 发布前，必须通过已安装 phase/route、私有健康身份及当前 profile 绑定做只读验证；不能要求 owner 已 running。真正拉游戏仍严格要求 running-owner 并再次核验。WinPS5 子进程去掉继承的 PS7 `PSModulePath`，不改父进程或系统环境。

用户明确说明首次动画末尾有 QTE，**直接点击圆圈中心**。本轮初次运行误将圆环当加载并正常退出，未算大厅通过；SDK ZFProxyWeb 拒载日志不能证明它导致圆环停滞。第二次正式暖轮和完整冷轮进入大厅通过；冷态无重复首次提示。此说明已加入根 `AGENTS.md`。

## 后续优先级与边界

1. SDK 内嵌浏览器/外部 Shell 和子进程仍明确拒绝；已验证协议按钮拒绝后可返回、客户端正常退出。若要支持网页，先离线确认 `ZFProxyWeb → ZFGameBrowser → zf_cef` 的实际 profile/IPC 配置与子进程归属，再在旧账户验证；不能单纯删 guard。已有 exports/imports/首次协议调用栈可用，不必新增官服业务采样。
2. 当前验证的是既有客户端克隆目录。原官服安装目录复用需解决路径级网络阻断对官服联网的影响，再实机验收；当前不得给官方原路径直接套这三条防火墙规则。
3. 新设备首次证书/网络/部署引导仍待完整验收。当前 runtime 已脱离旧账户运行，导入工具仍以已固定的旧 v2 实例为迁移来源；不要称为全新设备的一键完整发行包。
4. 两轮完整开服约 41 秒，主要为 runtime 完整性校验和网络自检；后续若优化，应以 `startup-timings.json` 的具体阶段为依据。

两枚公钥已由用户手动确认安装到当前用户 Root，精确 thumbprint 见实施记录；勿重复安装/删除。旧账户、凭据及旧实例保留回退，回退只换运行声明和包指针，绝不回滚正式档。旧声明备份位于私有 QA 的 `production-review/legacy-runtime.json` 和 `legacy-package.json`。

沿用经济调度；Computer Use 使用 6.1 Terra，复杂冷态/跨域 max。用户负责通关战斗。根代理最终核验实际 diff、状态摘要、图像及拥有的生命周期后才交付；不要通过 PID/进程名强制停服。当前工作区包含此前未提交的业务/部署变更，本轮未执行提交推送。
