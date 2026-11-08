# 当前用户轻量直启实施记录

后续已完成[官服原目录复用](official-directory-launch-20261107.md)，当前默认与 r667 存档见[最新交接](handoff-20261107-official-directory.md)。本页下方为先前克隆实例阶段及 r666 时点的历史记录，不覆盖新的运行绑定。

日期：2026-11-07，UTC+8。接续[适配决定](lightweight-login-adaptation-decision-20261107.md)和[真实调用取证](login-adapter-native-verification-20261107.md)。当前用户生产管理器暖/冷大厅已通过，以下记录实现与验收边界。

## 当前实例

- 固定入口：`D:\ag-local\MasurcaRegulus.exe`。
- 实例：`D:\AGLocalInstances\CurrentUser\本地直启 20261107-r2`。
- profile v3 SHA：`daa700639eca26009b2cb6c4d69ddffefaeafaf0913fae0900674d623604996d`。
- deployment v2 SHA：`79be786a655a817907921ecb9987565ab38984fd4292c43984e19e0ccd073b6e`。
- 安装 ID：`7a78bb27-e07b-4ea6-90f8-8d2354279d17`。
- 策略：`current-user-lightweight`；游戏实际 token SID 已独立核对为 AnnaC 的 `…-1001`，不使用旧账户凭据。
- 客户端仍使用已经校验的原克隆目录；正式存档仍指向原 `settings.json`，没有另建进度副本。

私有 SDK 目录位于该实例的 `data/client-state/<安装 ID>/LocalLow/yongshi/AetherGazer`；私有 PlayerPrefs 位于 `HKCU\Software\AGLocal\Instances\<安装 ID>\PlayerPrefs`。仅明确列入策略的普通偏好可共享。初始化从本地 seed 生成缓存，不复制官服数据或旧账户的用户目录。

父目录 `D:\AGLocalInstances\CurrentUser` 已关闭权限继承，仅当前用户及 SYSTEM 可访问。应用、运行时与固定资料目录为当前用户只读；可变状态、控制记录与日志单独存放。3964 个 Python 运行文件完整迁移并逐项校验，业务模块、处理器、资料摘要和正式存档绑定保持一致。

## 实现

`tools/deploy/import_current_user_instance.py` 默认只预览，`--apply --private-parent-ready` 才生成全新目录；已有目标、路径重叠、重解析点、源绑定漂移或非完整运行时清单均拒绝。它不删除旧实例、不写存档、不启动服务/客户端、不安装证书或修改防火墙。r1 仅生成，发现首次自检时序问题后未启用；r2 使用修正后的启动引擎。

profile v3 与 deployment v2 在 Python、PowerShell、TypeScript 中同步校验，绑定 broker、适配 DLL、策略源码及客户端摘要。新策略经既有管理器按钮进入“检查 → 启动”，跳过凭据阶段；旧策略保留原行为。桌面说明已去除固定 AGLocalLab 文案。

`current_user_client.py`/`current_user_runtime.py` 负责本地状态归属、读写租约、存档备份、服务身份/健康、证书只读检查及配对生命周期。初始化和启动在任何私有写入前检查与原 SDK namespace 双向不重叠；原目录缺失时不创建它。已知本地缓存被 SDK 清空后，只能显式初始化修复，不覆盖未知身份。Preview 无写入，不要求尚未发布的 running-owner 记录；真正启动仍要求该记录并再次核对同一实例。

最终 DLL SHA 为 `a51ffc62b37244e2b4e7bce426142e6590177c743e3b591b2094333794edf493`，broker SHA 为 `5f7b2630af75ed916581cfc0dd6ce0b9432949200c2bb2cd1370bbce0360ace1`。真实 Lab 暖/冷/Logout/ClearData 依据绑定到该 DLL；发行只包含两枚原生产物及脱敏资格摘要，不依赖 QA、编译器、Detours 源码缓存或旧账户凭据。

## 已验证的实机检查

- 85 项后端/部署检查、76 项桌面启动检查、1069 项 PowerShell 合成检查通过；修正 WinPS 子进程环境后再次通过 17 项服务检查。另有 5 项 importer fixture 和引擎的无 owner 自检/失败生命周期 fixture，均为合成检查。
- 新实例实际初始化与启动前 Check 通过，源 SDK、私有登录键、共享偏好及正式档均未改变。
- 新管理器实际开服成功，初次自检在 owner 发布前完成。服务实例 `005d2658-f3ae-4769-8402-0be6ade72138`，manifest `8d6193de89d411d538278f7e84d36b2fd3faf99af38a2431ae211298c2f067bc`。
- 正式按钮实际拉起当前用户游戏，未出现凭据弹窗。首次测试未完成过场末尾 QTE便退出，不能算大厅验收；已得到 exit 0、Job 清空、无强制终止，官服数据和正式档未变。用户说明该圆环需要点击中心，后续按此操作。
- 当前用户原型此前已完成暖/冷大厅与真实 Mix 拒绝清理，128 次运行中原状态核对通过；不能代替此处最终管理器版本的暖/冷验收。
- 正式暖轮 `248d4f39-1853-4c93-bf83-47f8207034e0` 实际进入原 98 级大厅，角色/资源一致；协议外链尝试被拒绝，仍可返回。客户端、管理器和服务均正常退出，exit 0、Job 清空、stderr 0、监听释放。
- 最终文案包 `portable-0Qxxop` 重新打开管理器并创建冷服务 `34a20bf0-822b-4f5b-a3df-e92d8179e37d`，manifest `8f6f089e413d38d79635cf3e79240d67a03609e41614fd6aa211086fde32f5e3`。冷客户端 `32abdfb6-a6bf-4ef7-9a84-7b0edacff877` 一次进入同一大厅，无重复条款/动画/QTE；实际 token 再次独立核对为当前用户。root 复核最终管理器及两轮大厅图像，未以 ready 事件替代原生验收。最终客户端与服务配对正常退出，监听释放。
- 初始化后、运行中和退出后的原 SDK 文件、私有登录偏好、共享偏好摘要均未变，正式存档保持 r666 / 544 和 SHA `eb6f36685b6ee86da355849c46fb0cd5e22d85f1ec17a0b309e95118002246e0`。完整摘要见[验收记录](validation/h08/current-user-lightweight-20261107.json)。

完整服务启动两轮约 41.5 / 40.9 秒，含运行时完整性检查及网络/信任自检；不称为秒开。首轮圆环等待是未完成 QTE，不能归因于浏览器拒载。

实机操作由 6.1 Terra max 完成，root 独立复核图像、源摘要、存档和生命周期。所有战斗、购买、领取均不在本轮范围。

## 使用步骤与边界

双击固定 EXE，点击“启动服务”，待运行中后点击“启动客户端”。首次私有状态可能出现普通条款和过场动画；动画末尾圆圈是 QTE，点击中心后进入登录界面。结束时正常退出游戏，再停止服务或关闭管理器。

本轮只使用当前用户证书库中的两枚精确本地服务公钥；用户已手动确认安装，无私钥或 LocalMachine 写入。现有三条路径级非回环阻断规则覆盖该克隆目录的所有用户，本轮只读复核，没有改全局代理或 hosts。

这是可信固定客户端的定点适配，不是通用进程沙箱。SDK 网页/浏览器组件和外部子进程仍明确拒绝；首次 SDK 协议检查出现过 `ZFProxyWeb` 拒载日志，不能因此推断过场 QTE 卡死，也不能声称内嵌浏览器支持完成。官方安装目录复用与新设备首次信任/网络配置仍需独立验证，以免路径级规则影响官服联网。

旧实例、AGLocalLab 账户与凭据保留作回退。回退只恢复已备份的运行声明和包指针，必须先正常退出游戏并按拥有的生命周期停服；不得回滚正式存档。私有核对资料位于 `qa/h08-login-adapter-real-20261107/production-review`，不应复制进分发包。
