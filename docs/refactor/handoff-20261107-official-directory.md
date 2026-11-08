# 官服原目录直启交接

日期：2026-11-07（UTC+8），实际仓库 `D:\ag-local`。当前用户复用官服原目录已完成，6.1 Terra max 通过正式按钮暖/冷大厅和按钮状态验收，root 独立核验完成。游戏、管理器和服务正常关闭。先读[实施与验收](official-directory-launch-20261107.md)及[证据](validation/h08/official-directory-launch-20261107.json)；此前克隆实例的交接为历史，不要恢复成默认。

## 默认绑定

- 固定入口 `D:\ag-local\MasurcaRegulus.exe`；最新包 `portable-JETGrB`，以 `desktop/out/latest-package.json` 为准。
- 实例 `D:\AGLocalInstances\CurrentUser\官服目录直启 20261107-r4`，安装 ID `f8b92d94-d246-405b-888e-92f2a8e42eb7`。
- profile v3 SHA `74856879d4c4e31d757f510b659870932e463a61be48381fa0458bb1c20a7c91`；deployment v2 SHA `6fab6e2c8ebc2b8111c4bb3b6aaca71fcd48e25fbcd9d9d0dadfd50c47cb225e`。
- 客户端实际为 `D:\AetherGazerStarter\AetherGazer\AetherGazer.exe`，当前用户 SID `…-1001`，无需 AGLocalLab 凭据。
- DLL SHA `7d9f08a0e376b70020e05d2c8b85db669f9fe0be10ed20c47eb2b11317baa358`，broker SHA `e1d867856449509870480c8e332e54ca62588c44729a561554cb0750ba4199f5`；native manifest v2、ABI 不变。
- 最后冷服务 `53459a6a-feb3-4cbe-a567-d9c11c608442` 已 stopped，manifest `4ba25ff5f99e09cd793431be9601a51ccc7323038e2955f8a0c66ddab505e33c`；退出码 0、stderr 0、监听释放。
- 正式存档仍为原 `D:\ag-local-lab\saves\5.3.1-307-321\h07-settings-v1\settings.json`，当前 r667 / 545，SHA `47a29a064b1ec527141f0b5dce121ec8c95c7d9a357f04a21a86ac460faa02c3`。Lab 轮新增一条无物品变化的大厅互动，原 544 条流水和其它状态完整保留；最终暖/冷轮字节未变。不得回滚到 r666。

## 实现与陷阱

只对子进程设置 loopback 代理，DLL 在 SDK 前安装 `process-loopback-v1` Winsock guard。退出即移除该进程环境/hooks，不写全局代理、hosts、防火墙。原目录没有套克隆目录的持久阻断规则；克隆的旧规则保持原状。

manifest v2 回执绑定客户端目录及 11 项文件。运行中只锁 9 项原生/脚本文件，两条确切索引允许独占读取；启动前、正常退出成功事件前都检查全部 11 项。不可重新锁住 `AssetHash_Info.bytes`：r2 已实机证明会造成“分析文件差异”阶段 IOException 循环。

历史 hotfix 标签中的 307/321 表示资源族，native 实际 base/server 请求为 308，10042 实测 `client_vs=308 / resource_vs=321`。启动网关和认证都已精确兼容 308；账号、票据、资源版本、TTL 和重放校验仍保留。不可只改 base 查询，也不可改 manifest/schema 的 307/321 资源族来凑版本。

导入仍以固定旧 v2 实例为来源，`--client-root ... --process-network` 必须成对；默认 preview。通过重复 `--module-update 模块=SHA` 明确批准 `h06_local_login`、`h06_session` 两项差异，其它模块仍拒绝漂移；完整复制校验 3964 项 runtime，正式档不复制/写入。原目录 r1/r2/r3 是保留的失败证据，不是可用回退。

私有 SDK/PlayerPrefs 按安装 ID 独立，只从本地 seed 初始化，不复制官服身份。两枚当前用户 Root 公钥已由用户确认安装，本轮只读复核，不要重复安装或删除。SDK 网页、Shell 和子进程仍明确拒绝；用户同意延后。此机制是可信固定客户端的定点适配，不是 AFD 通用沙箱。

## 后续

1. 新设备首次部署和证书信任引导尚未完整验收；现有导入器是迁移工具，不能称为新设备的一键发行。先把这条流程产品化，再考虑 SDK 网页。
2. 开服耗时本机暖/冷约 33.1 / 49.3 秒，完整性校验仍是主要阶段之一；优化看 `startup-timings.json`，不能省略验证。本轮没有新增官服采样。
3. SDK 网页如继续，先离线查 `ZFProxyWeb → ZFGameBrowser → zf_cef` 的 profile/IPC 和进程归属。普通官服在线登录周期未实测；目前只确认本地运行前中后官服登录数据未变。
4. 新原目录/网络策略下战斗胜利尚未测，交给用户：例如“作战 → 黑区净化”，用现有队伍完成一个已解锁难度，返回核对进度与积分/奖励。无需为此新增官服采样；UDP 回环目前只有注入探针通过，不能冒称真实战斗通过。其它业务余项沿用[业务盘点](h08-remaining-business-20261106.md)。

当前用户克隆回退保留，备份在私有 QA `official-route-review/previous-clone-runtime.json` 和 `previous-clone-package.json`；先正常退出、停服，再换运行声明和包指针，并运行 EXE `--verify`。`previous-clone-launcher.json` 仅作旧元数据证据，不要单独恢复为当前 EXE 的所有权记录。永远不回滚正式档。

沿用经济子代理调度；实机 Computer Use 仍为 6.1 Terra，复杂冷态用 max。用户负责完成战斗。当前工作区包含此前未提交的业务和部署变更，本轮未提交推送；不要广泛暂存或还原。
