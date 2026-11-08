# 2026-11-07 独立部署与同用户样机交接

> 后续路线已调整：以[轻量直启方案 v1](current-user-lightweight-launch-plan-20261107.md)为实现依据。下文记录的部署/实验结果不变，但完整 AppContainer 隔离不再是默认下一步；先恢复必要登录状态并选择参数或定点适配，普通偏好允许共享。

用户目标：先消除固定路径和开发机依赖，再验证客户端脱离隔离账户，保留本地存档与官服配置。实际仓库为 `D:\ag-local`。本轮完成独立部署及旧账户模式的真实暖/冷验收；同用户 AppContainer 合成隔离成立，但普通 HKCU 兼容未通过，真实游戏仍使用 AGLocalLab。不能把本轮称为免账户迁移全部完成。

## 当前可用入口与状态

- 双击 `D:\ag-local\MasurcaRegulus.exe`，先启动服务，再启动客户端；仍通过 Windows 凭据管理器免输入。
- 当前实例：`D:\AGLocalInstances\本地部署 20261107-r3`。profile 为 `control\profile.json`；应用、独立 Python、参考资料、数据、控制文件及客户端日志分离，应用目录已设只读。
- profile SHA-256：`36fae4a20fdc1b97e8a30ad481c69c40b9845785be1d8f48a1eaa6d6a194f405`；deployment SHA-256：`172efa3cb0bd472d3fbfb946b01c237fba8c42c628a2c9dfa6dfbecfaec1bcb2`。
- 正式存档保持原位置，r663 / 544 条流水，暖/冷后字节完全不变：`ed7938cb4ec51ec0792aedac9f73ad18521dc5004a576ebf99f7058329c957e9`。官服 6 个配置文件及游戏 HKCU 摘要在迁移前、运行中、结束后及最终探针后均一致。
- 游戏、管理器、服务均已正常关闭。没有本轮购买、消耗、战斗或官服采样。没有提交或推送。

## 实现和验证

v2 profile 通过摘要绑定部署配置；Python、PowerShell、Electron 统一解析实例根目录，旧 v1 兼容。导入工具生成独立应用和运行时、批准清单与初始 DATA，保留单写者协议，不删除内容校验。资源缓存改为存档旁的位置。修复失败启动时 stdin daemon 退出竞态，真实 Popen 回归覆盖延迟关闭管道。

6.1 Terra xhigh 完成两次实际大厅及正常退出。root 直接检查截图、151 个实际加载模块、客户端/helper 回执、服务退出及监听释放。暖轮 88、冷轮 86 请求，业务失败均为 0；每轮仍有 18 条既有 HTTP 400 拒绝，不算本轮已修复。

桌面 139 通过/1 跳过；双版 PowerShell 加载器各16、只读验证各13、既有客户端合成1069。独立 Python 完整2216项中4跳过、1项要求开发venv而失败；该7项环境组改用原venv全通过，保留原报告及分运行时复核，不能表述为一次全绿调用。最终修复后的 lab 174项全部通过，源码快照稳定。

细节见[部署记录](deployment-instance-20261107.md)、[验收摘要](validation/h08/deployment-instance-20261107.json)。私有原始证据在 `qa/h08-deployment-20261107`；暖/冷分别见 `warm-review.json`、`cold-review.json`，图片在 `native`。

## 同用户实验结论和下一步

最终合成 run：`9ea5b7cb-6e99-4f92-8d7d-716102b8eec8`。父子进程 TokenUser 与当前用户相同，AppContainer SID 正确；Local/LocalLow 指向容器 AC；受保护合成文件/注册表拒绝访问且不变；容器文件及专用注册表 API 读写通过；父进程先退出后子进程仍受限，最终 Job 内进程为零。

普通 HKCU 创建在本探针中返回 Access Denied 5，即使合成 GUID 基键已授予该 AppContainer 权限；没有证明普通 HKCU 能透明转到私有 hive。`syntheticContainmentPass=true`，`ordinaryHkcuWriteReadPass=false`，`profileIsolationPass=false`。宿主可读自己的容器文件不是失败条件。不要将此扩大为所有 HKCU 场景一概不可写，也不要直接套用到实际 Unity 兼容性。

下一步先恢复 Unity/SDK 的实际注册表与浏览器访问范围，决定有界私有注册表重定向或打包机制，并先用合成程序验证；不得靠改环境变量、放宽官服 ACL 或运行前覆盖/退出后恢复实现。然后才验证 SDK/TLS/回环/浏览器子进程、真实同用户客户端、干净设备首次部署。尚无这些阶段的成功证据。当前没有新增 hook、用户信任、网络豁免或当前用户真实游戏启动。

## 后续维护注意

运行的是应用发布副本，修改源码不会自动生效；要重新生成准入清单及部署绑定，不能继续更新旧 QA profile。当前桌面包为 `desktop\out\portable-pcV2gu\Masurca Regulus-win32-x64`。旧 QA profile 相对新源码已过期，不直接回切。

导入前备份在 `D:\AGLocalInstances\audit-a214eb959c6346a9b94fc2cd99f697f5`。早期失败候选、GUID 合成 profile/注册表/文件保留，不批量清理。一个含合成 junction 的临时目录清理曾被自动审批拒绝，已停止该清理：`C:\Users\AnnaC\AppData\Local\Temp\ag-deployment-test-aeb3e3b119ac46c7baca3d478902e260`。不要绕过拒绝重试。

工作区仍包含此前业务与启动器改动，不能把这些当本轮新增或回退。经济调度继续沿用；Computer Use 用 6.1 Terra xhigh/max，涉及完成战斗交给用户。完整迁移目标及门槛见[实施方案](current-user-deployment-plan-20261107.md)。
