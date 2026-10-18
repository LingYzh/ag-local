# G1 大厅范围收口

G1 按 5.3.1 / app 307 / resource 321 的真实客户端大厅范围关闭，覆盖两轮已实现大厅、角色详情及设置／奖励持久化。汇总证据在 [g1-hall-01.json](validation/h08/g1-hall-01.json)，由 [只读归档脚本](../../tools/evidence/record_g1_hall.py) 生成。脚本只读 profile、manifest、报告和文件哈希，不启动服务或客户端，也不写存档。

本次聊天中，用户确认两轮原生试跑的已实现流程正常，退出重登和服务完整重启后的持久化表现可接受；用户也确认登录界面偶发 404 不影响主流程。该验收明确记录为用户确认，不由客户端观察报告中的静态 `hall_passed=false` 等字段推导。controller report 的 `g1_passed=false` 同样只说明原报告没有自动替本次用户验收盖章；本报告将自动采集的绑定和生命周期证据与用户确认分开。

| §8.1 条件 | 收口证据 | 范围限制 |
| --- | --- | --- |
| 1. 目标版本与资源边界 | 两轮客户端报告绑定 5.3.1 / 307 / 321 输入；profile、base manifest、模块源和 runtime 摘要经当前哈希复核；76 项登记的报告和索引哈希固定 | 76 项共 991,553,023 字节；每项 startup、SDK、hall 相关性仍为 `unknown`。只覆盖本次流程实际触达资源，不推断其他资源可选或全量齐备 |
| 2. SDK 到大厅流程 | 用户确认两轮到达并正常使用已实现大厅流程；对应客户端 run 与服务实例／manifest 已绑定 | `client-observation.json` 的静态接受标志不作为失败或通过依据；不把自动化状态字段改写成业务 `hall_passed` |
| 3. 大厅可见、可交互 | 用户确认两轮已实现页面和交互正常；服务日志按实例与 client report 关联 | 结论限于已实现功能和用户本次操作范围 |
| 4. 重登与服务重启后的持久化 | 用户确认退出重登、服务完整重启及持久化符合预期；两个独立 controller report 均记录正常退出码 0、无强制终止、stderr 为空、独占 bind 确认监听释放 | 第一轮存档 v7/r92，第二轮 v7/r104；它们是进度变化，不能表述为跨轮字节相同。本轮未要求重新比对设置／奖励的具体数值 |
| 5. 输入保全 | 两轮启动报告均确认原目录与 clone 的 5 个关键输入已核对；本轮对已知原安装目录与隔离 clone 的五项哈希再次逐一核对一致 | 本次复核只覆盖五项受保护输入，不等于全部客户端文件闭包 |
| 6. 错误与停机失败可追溯 | 两份 client report 的实例和 probe manifest 与各自 controller report 逐字一致；控制器记录正常关闭与监听释放 | 登录界面偶发 404 保留为未归因观察：日志文本未提供可确认的 HTTP 状态行和服务请求关联；用户确认不阻塞主流程。不将配置文本中的 400/404 字样当作真实 HTTP 失败计数 |
| 7. 同一业务运行组合 | 两轮共用 profile SHA、获批 base manifest、32 模块源清单 fingerprint、runtime 锁摘要、schema、content、seed、login plan 与 settings-store config。逐轮动态 manifest 均由 controller、receipt 和 client probe 相互绑定 | 每实例 manifest 哈希不同是实例绑定结果；不以动态 manifest 哈希相同作为条件。当前 UI-only 包不是两轮原生试跑证据 |

两轮 controller 均运行于 `desktop` 模式，绑定相同的获批服务 profile。同期桌面验收记录的 ASAR 是 `7e1dd33bf7a290cbe948875e8e898f6cbbb54c38fa2a5bf2a3efb0bbc4893d3d`。controller 逐实例报告没有桌面 EXE／ASAR 哈希，因此证据只记同期受验包，不声称每个实例都直接绑定了该 ASAR。后续 UI-only 包 `3439924b116c5a80fed13847f4b0e218ea4252d41afa6316f37992cb274ea971` 的迁移验收没有启动原生客户端，未冒充这两轮试跑。

复核命令：

```powershell
python tools/evidence/record_g1_hall.py `
  --workspace D:\ag-local `
  --lab-root D:\ag-local-lab `
  --profile D:\ag-local\qa\h05\local-token-login-20261014-a\manual-service-profile-before-desktop-client-v1.json `
  --launch-verification D:\ag-local\docs\refactor\validation\h08\g1-baseline-01.json `
  --original-client-root D:\AetherGazerStarter\AetherGazer `
  --output D:\ag-local\docs\refactor\validation\h08\g1-hall-01.json
```

脚本在 profile、批准 manifest、模块、runtime、客户端绑定或生命周期证据失配时停止。原始安装根目录按已有资料显式传入，工具不搜索磁盘。

原生试跑后，客户端启动脚本增加了桌面入口。其历史哈希使用扩展前主代理独立复核生成的固定测量记录 [g1-baseline-01.json](validation/h08/g1-baseline-01.json)；该记录只证明当时的哈希测量，未保留旧启动脚本完整字节。其余六个启动文件、32 个业务模块、runtime 及业务制品仍直接核对当前文件。此例外仅适用于这一份已变化脚本，不能放宽其他输入；新版桌面启动扩展另行验收，不冒充两轮原生试跑版本。旧基线里的 `save_unchanged_during_run` 字段实际来自启动绑定回执，只表示绑定期间未改存档；当前汇总已将该字段精确命名为 `save_unchanged_during_binding`。
