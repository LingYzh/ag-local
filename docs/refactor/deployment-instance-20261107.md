# 独立部署实例与当前用户隔离验证

日期：2026-11-07。承接 [当前用户部署方案](current-user-deployment-plan-20261107.md)，本轮先迁移运行路径与资料，再验证同 SID 隔离机制。

## 部署结构

新增 service profile v2，在原 profile 中增加带 SHA-256 的 `deployment_instance`。部署文件固定为 19 个字段，统一绑定应用、Python 运行时、控制记录、只读资料、客户端、日志、账户归属及证书目录。路径必须规范、已存在、不含重解析点；未通过验证的 `current-user-profile` 策略会直接拒绝。

桌面、Python 服务、PowerShell 客户端 helper 共同校验部署文件与启动源码。每次服务输出位于实例的 control 目录；新旧配置共享正式存档时，还争用存档旁的同一 `settings.json.service.lock`，避免两个控制目录各自取得锁后同时写入。

`tools/deploy/import_legacy_instance.py` 默认仅预演。显式 `--apply --private-parent-ready` 才会写入全新的目标目录；调用方须先核验父目录 ACL。导入器核验并复制声明中的运行时及业务资料，不复制整个 QA，不改写正式存档，也不发布桌面绑定。`--copy-application` 同时复制已批准的业务模块、bootstrap、启动工具与 schema，并按新应用位置重新生成清单。

修复并发布的实例位于 `D:\AGLocalInstances\本地部署 20261107-r3`：

- `application`：独立源码与 schema，无 QA、Node 或开发环境；已设置用户只读/执行权限。
- `runtime`：3964 个受哈希保护的 Python 文件，直接使用此处的 `python.exe`。
- `reference`：迁移后的业务输入、证书与必要的历史归属证据。
- `control`：profile、部署配置、批准清单及每次服务的控制记录。
- `data`：本地 SDK seed 与每次运行绑定。
- `client-logs`：客户端、证书和 SDK 验证回执。

正式存档仍是 `D:\ag-local-lab\saves\5.3.1-307-321\h07-settings-v1\settings.json`；客户端副本仍是原副本。这两个位置是实例明确选择的保留位置，不是新模式中的源码常量。旧 v1 路径分支暂留作兼容。

资源下载缓存改为正式存档旁的 `settings.json.resources-v1`，不再固定访问开发机资源目录。此前的资源缓存保留，未删除。

## 保留与回退边界

导入前备份位于 `D:\AGLocalInstances\audit-a214eb959c6346a9b94fc2cd99f697f5`。备份包括旧 profile、manifest、模板、桌面绑定和正式存档。迁移前后存档均为 r663，SHA-256 为 `ed7938cb4ec51ec0792aedac9f73ad18521dc5004a576ebf99f7058329c957e9`；实际游戏测试后以最终验收记录为准，不回滚测试期间正常获得的进度。

没有删除 AGLocalLab、Windows 凭据、现有信任或防火墙规则。新实例的 legacy-account 模式只读核验这些既有归属。官服配置仅记录文件和注册表摘要用于前后对照，不导出官服注册表值。

应用副本是发布快照。后续只修改 `D:\ag-local` 源码不会自动更新运行副本；应生成新的部署/清单和桌面绑定，不能继续刷新旧 QA profile 后误认为新实例已更新。不要直接覆盖只读应用文件或关闭哈希校验。

## 当前用户模式的验收口径

`tools/lab/profile-probe` 与 `tools/validation/test_current_user_profile.ps1` 仅用于合成 AppContainer 探针，不加载游戏。验证当前 SID、AppContainer 身份、Known Folder、文件/注册表隔离及子进程边界。仅证明 SID 相同不代表 Unity/SDK 使用私有 profile；结果未满足所有边界时，真实客户端继续使用旧账户，不回落到官服 profile。

干净设备首次部署、实例专属信任/网络配置与当前用户真实游戏验收仍按原方案分阶段处理。独立应用副本与 EXE 入口并不等于免账户模式已经完成。

这里导入的是本机既有本地实例，不是可公开分发的数据包：其中的本地 seed、证书私钥、账户归属与存档绑定不得随公共发行包携带到别人的设备。跨设备首次部署仍需生成本设备的实例身份、信任与网络归属。

最终合成 run `9ea5b7cb-6e99-4f92-8d7d-716102b8eec8` 的 containment 检查通过：当前 SID、AppContainer 身份、Known Folder、哨兵保护、容器文件/专用注册表读写和父子进程边界均成立，最终 Job 无活动进程。普通 HKCU 创建仍返回 Access Denied 5，未证明普通注册表调用透明转到私有 hive，因此 `profileIsolationPass=false`。这只是该合成探针的结果，不推断所有 HKCU 场景；SDK/TLS/回环/CEF 与真实客户端未测。后续路径见[交接](handoff-20261107-deployment-instance.md)。

## 自动验证

- 部署文件加载器：Windows PowerShell 5.1、PowerShell 7 各 16 项；覆盖中文/空格路径、摘要、字段、重复键、路径越界与重解析拒绝。
- 只读证书/SDK 验证模块：13 项合成用例；原客户端启动脚本：1069 项合成用例。
- 桌面类型检查通过，完整测试 139 项通过、1 项跳过，重新打包及根 EXE `--verify` 成功。
- 独立运行时执行 2216 项 Python 测试：4 项权限跳过，唯一失败是开发环境合同明确要求 venv。该组改用原有开发 venv 重跑，7 项通过。业务与 Python 源码在运行期间未变化；同期变化仅为 4 个 PowerShell 探针/测试脚本。保留首轮非绿报告与复核记录，不称为一次全绿的完整调用。
- 新应用在中文、空格路径下，既能直接调用随实例的 Python，也能由 Windows PowerShell 5.1 从 `C:\Windows` 工作目录启动检查；PATH 仅保留系统目录时同样通过，不需要全局 Python/Node。
- 应用目录只读验证成功；写入探针被拒绝，未创建文件。数据和日志目录仍可写。

原生启动发现并修复两个导入缺口：批准清单的 SDK probe 配置必须位于自身运行目录，以及新 DATA 必须先建立完整初始绑定与静态输入，后续运行才能执行既有 CAS 更新。前两次失败证据保留，游戏未启动，未改写正式存档；第二次实际服务已按绑定身份正常退出。

同时修复 Python desktop failure 路径的 stdin daemon 退出竞态：父端收到 failure 后关闭管道，控制进程最多等待 reader 2 秒释放缓冲锁，避免 CPython 致命退出导致管理器无法确认失败收尾。实际 Popen 回归确认退出码 1、stderr 为空；父端不响应时仍不伪造已正常退出。修复后 lab 组 174 项全部通过，源码快照稳定。

私有证据在 `qa/h08-deployment-20261107`，首轮测试复核见 `python-reconciled.json`，修复后见 `lab-r3.json`。当前用户隔离探针与真实客户端结果分别记录，不相互替代。

## 实际客户端结果

6.1 Terra xhigh 完成从根目录 `MasurcaRegulus.exe` 启动、进入大厅、游戏内正常退出、停止服务和关闭管理器。随后从固定 EXE 重开，完成第二次冷启动相同流程。两轮都没有 UAC 或口令输入，没有购买、消耗或战斗。

| 项目 | 暖轮 | 冷轮 |
| --- | --- | --- |
| 服务实例 | `64ee66dd-a86c-44b1-a65d-6e2b14c71681` | `c9175133-3c0d-4f9a-80df-120845656563` |
| 客户端 run | `5eff26ea-6e90-4c5f-8553-a0c764b25bb5` | `018af777-cb41-489f-bef6-7ffb0afe040f` |
| 请求数 / 业务失败 | 88 / 0 | 86 / 0 |
| 正式存档 | r663 / 544 条流水，字节不变 | 与暖轮字节完全一致 |
| 客户端 / helper 退出码 | 0 / 0 | 0 / 0 |

root 直接核对了两张大厅截图、实际加载的 151 个模块、实例/manifest/客户端 run 配对与重复读取的退出回执，再允许 UI 正常停服。两轮服务均确认退出码 0、stderr 为空、监听释放。每轮仍有 18 条既有 HTTP 400 拒绝，不称本轮已修复这些旧路径。

官服 6 个配置文件及游戏 HKCU 的摘要在迁移前、暖轮运行中和冷轮结束后保持一致。最终游戏、管理器与服务均关闭。当前运行 profile SHA-256 为 `36fae4a20fdc1b97e8a30ad481c69c40b9845785be1d8f48a1eaa6d6a194f405`，部署配置 SHA-256 为 `172efa3cb0bd472d3fbfb946b01c237fba8c42c628a2c9dfa6dfbecfaec1bcb2`。
