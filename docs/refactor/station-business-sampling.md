# 观测站业务采样说明

2026-10-21 更新：用户选择将缺失的观测站流程与钥从／刻印操作合并采集，现请使用新的 [station-equipment 中文步骤](station-equipment-sampling.md) 和该用途名。下文保留为原九步方案与上次采样的历史记录。

2026-10-20 原目录已出现原生文件更新：索引／脚本仍声明 307／321，DLL 与 metadata 是新的独立文件组合。采样入口按完整组合核对并记录候选标记，不表示已通过旧本地业务验收；详见[更新核对](official-native-update-20261020.md)。用途是 `station-business`，末尾没有数字 `0`。

本采样只为现有客户端和服务协议分析收集一段人工操作记录，不实现观测站业务，也不把官方账号状态复制到实验室。采样使用 AnnaC 的正常官方客户端目录、原有文件散列和网络信任配置。工具不会自动点击、领取奖励或启动 Wireshark；请由用户自行启动和停止 Wireshark。

## 一轮完成的步骤

1. 正常退出本地客户端，在服务管理窗口停服。不要同时打开原官方客户端和实验副本。
2. 打开 Wireshark，选择你当前上网的网卡（通常是正在走流量的以太网或 Wi-Fi），让 Capture Filter 保持空白，开始抓包。采样期间避免无关下载；不用下载游戏资源包，也不用等待新派遣完成。
3. 打开普通 PowerShell，运行下面这一条命令。它会启动原官方客户端，并输出本次 `Run directory`：

   ```powershell
   & 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Capture -Purpose station-business
   ```

4. 使用你打算继续导入数据的已有官方账号。脚本会自动恢复原有官方登录状态；若恢复了其他账号，通过游戏正常切换。不要输入实验账号。每看到 `Started step`，先在游戏完成该步，再切回 PowerShell 按 Enter；做不了或不愿做时输入 `s` 回车，想结束则输入 `q` 回车。

| 终端步骤 | 在游戏里操作 |
| --- | --- |
| login-hall | 进入正常大厅，等 30 秒。 |
| station-before | 打开弥弥观测站，先查看现有派遣队列、管理喵／技能、周累计状态；先不领奖。 |
| station-finish | 收取一份已经自然完成的派遣奖励；也可只点一次一键收取。没有完成队列就 `s`。最后告诉我是否用过一键。 |
| station-weekly | 若周累计奖励自然可领，领取一次，否则 `s`。 |
| station-unlock | 自愿使用已有观测站代币解锁一只符合条件的喵，最多一次；没有条件或不愿消耗就 `s`。 |
| station-skill | 自愿用已有代币升级一项技能，最多一次；不愿消耗就 `s`。 |
| station-dispatch | 如有空队列和闲置喵，自愿派遣一次，选当前最短合法时长。不加速，不改时间，不必等完成；否则 `s`。 |
| task-after | 查看每日／周常状态；如有自然达标任务，可单领一条。不要刷进度。 |
| station-reopen | 再打开观测站查看更新结果，回到大厅，正常关闭客户端。然后回终端按 Enter 结束。 |

5. 在 Wireshark 点停止，选择“文件 → 另存为”，保存到刚才的 Run 目录，文件名为 **`station-business.pcapng`**。
6. 回到聊天，发送 Run directory；补充是否用一键收取、哪些步骤跳过、实际解锁／升级的喵和技能（若执行了）。无需上传抓包或账号信息，也不用保持客户端启动。

## 操作边界

先在大厅停留 30 秒，再检查观测站队列、喵/技能和周累计状态。只领取自然完成队列的一次奖励（可使用一键领取，最多一次）、自然可领的一项周累计奖励或一项已自然完成的任务。解锁喵和升级技能均为自愿操作，最多各一次，并会消耗正式账号的观测站代币；不愿消耗时按 `s`。派遣也为自愿操作，只在有空队列和闲置喵时选择自然允许区域中的最短合法时长；不加速、不改时间、不购买，也不必等待任务返回。任何无法自然满足的条件都按 `s`，不购买、不刷进度或使用付费内容。

每步只需由用户手动执行游戏操作。`station-finish` 是否使用了一键领取不能从时间线判断，请在返回采样目录时另行说明。结束后回到大厅并正常关闭游戏，再手动停止 Wireshark。

## 输出文件

私有运行目录会包含 `station-business-plan.json`、`station-business-timeline.json`、`capture.json`、源码快照和客户端日志。Wireshark 文件由用户自行保存为该目录下的 `station-business.pcapng`。时间线中的每个标记带有 `purpose: station-business`，且只接受当前计划的步骤顺序；完成、跳过和中止分别记录为 `done`、`skipped` 和 `aborted`。准备模式只生成目录和元数据，不启动客户端，也不开始交互。

本工具的 PS5.1／PS7 各 72 项 AST／合成验证已通过；没有代替用户启动采样。`Preview`、`PrepareOnly` 保留为排查用的可选模式，正常采样无需先运行它们。

## 2026-10-20 本轮采样结果

本次 `station-business` 记录使用 `nativevariant307321hotfix`，PCAP SHA-256：`015f3fb22fc27f4fbc6f02f281093fb87aee450c54e85e36972066a8c17a80f0`。时间线中 `station-before` 于 14:23:44–14:24:43 UTC 标为 `done`，期间记录了三笔商店 99 购买；`station-finish`、`station-weekly`、`station-unlock`、`station-skill`、`station-dispatch` 与 `task-after` 均标为 `skipped`。用户确认所有管理喵派遣当时都尚未完成。

本轮没有 `67006` 成功样本；现阶段不要求重新采样。该变体的 scripts 与 schema 和旧版相同，可支持已有 wire contract 结论；这份 PCAP 不代表新 native 组合已通过完整本地 profile。
