# 每日任务奖励采样步骤

本流程保留作后续官方客户端差异取证工具。2026-10-20 用户表示可以补采，但要求先核对上游；核对已确认上游覆盖普通每日链路，当前优先依据当前 321 配置实现，暂不要求用户补采。脚本只完成 Preview 与纯函数验证，没有执行实际 Capture。`Preview` 不启动游戏、不采集网络、不创建 Run 目录。

采样会在正式客户端的当前账号上生效。每日任务单领、一键领取、活跃宝箱或合约任务领取都会改变官方账号状态；PCAP、Player.log 和截图以外的个人信息均不应回传。若不愿执行某一步、没有自然可领内容、合约未开启或按钮不可用，输入 `s` 跳过。不要为了补齐证据购买、消耗道具或体力、刷进度或开始战斗；若内容已领完，可等待下一自然日，无需强迫消费。每一步均可输入 `q` 结束本次流程。

## 后续需要补证时的操作

1. 在当前活动网络接口启动 Wireshark，Capture Filter 留空，开始捕获。
2. 在普通 AnnaC 会话运行：

   ```powershell
   & 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Capture -Purpose task-rewards
   ```

3. 按提示正常恢复或登录目标账号，进入目标服务器，停留大厅 30 秒。检查每日任务状态但先不要领奖；之后若自然可领，最多单领一条（优先登录任务），再视仍有可领取的每日任务而至多使用一次每日一键领取。活跃宝箱仅在自然可领时领取一次；如果一键操作已自动领取完则跳过。仅当合约已经开启且有自然完成的合约日常任务时，才可自愿领取一条；不要购买合约。
4. 回大厅重新打开任务页查看状态，再回大厅静置 30 秒并正常关闭客户端。脚本不会替你关闭客户端。
5. 停止 Wireshark，将捕获保存为该次私有 Run 目录中的 `task-rewards.pcapng`。Run 目录由脚本在终端输出；不要把文件保存到 official 安装目录或正式用户数据目录。

脚本在每一步写入 UTC 起止时间及 `done`、`skipped` 或 `aborted` 状态至 `task-rewards-timeline.json`。跳过不会记录成完成；输入 `q` 后不会产生后续步骤标记。`task-rewards-plan.json`、`capture.json`、`Player.log` 和 PCAP 均留在受限 ACL 的私有 Run 目录。Wireshark 必须由用户自行启动和停止；脚本不配置网络/信任、不读取或导入账号存档，也不自动终止客户端。

命令 Preview 示例：

```powershell
& 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Preview -Purpose task-rewards
```

Preview 只报告 purpose、登录/大厅观察标志、客户端未启动和手动抓包要求。普通每日的本地实现与边界见[任务领奖扩展](h07-task-claim-extension.md)；通行证每日仍是独立功能，不因普通每日接入而自动支持。
