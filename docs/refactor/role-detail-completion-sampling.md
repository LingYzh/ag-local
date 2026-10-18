# 角色档案剩余接口的一次补采

现有导航抓包已包含两次信赖赠礼73012及一次信赖升级73014，可继续实现这些路径。普通好感赠礼14100、心率14122、超心链71114和故事查看／奖励71108未在现有解码样本出现。客户端静态配置可证明字段和部分门槛，但不能替代未知响应值或一次性奖励的成功状态。本次按页面合并补采，避免为每条接口分别启动。

采样器已增加`role-detail-completion`用途，旧采集用途保持。Windows PowerShell5.1／7的合成验证各45项通过，实际Preview确认不交互、不启动客户端。以下Capture由用户操作正常官方账号；不会导入正式身份、修改网络规则或自动关闭游戏。

## 操作步骤

1. 正常关闭实验和官方客户端。先打开Wireshark，选择之前能抓到游戏流量的实际网卡，清空捕获过滤器并开始捕获。不要设置仅HTTP、仅TLS或固定IP的捕获过滤器。
2. 在AnnaC的普通PowerShell窗口执行：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Capture -Purpose role-detail-completion
```

3. 脚本会输出新的Run directory并启动原官方客户端。使用要恢复到本地的同一个已有账号，正常登录。每当终端显示`Started step`，先在游戏完成该组操作，再切回终端按Enter；没有入口、不满足解锁条件、不愿消耗资源时，输入`s`并回车跳过。输入`q`并回车会停止后续标记，不会强制关闭游戏。
4. 按以下九组操作，能完成的各做一次即可：

| 终端步骤 | 游戏操作 |
| --- | --- |
| login-hall | 登录目标区服，完整进入大厅并停留30秒 |
| role-information | 查看两三位已拥有角色的信息和模型 |
| heart-rate | 若有心率互动入口，使用一次；找不到就跳过，不必反复找 |
| ordinary-gift | 自愿选择一件已持有的低价值普通好感礼物，赠送一次；会消耗这件物品，不购买，不批量送 |
| ordinary-story | 播放一段已经解锁、无需战斗的普通好感剧情至结尾；可能自动发一次性奖励，记录现象，不反复播放 |
| super-heart-story | 播放已解锁的超心链／故事至结尾；没有解锁或需要战斗就跳过；可能自动发奖励 |
| trust-gift-upgrade | 自愿赠送一件已持有的信赖礼物；若自然满足升级条件，可升一次。不要补买、堆料或反复升级，不满足就跳过 |
| voice-relations | 播放一条角色语音，并浏览人际关系网；本组只浏览 |
| hall-idle-exit | 返回大厅停留60秒，正常关闭游戏，再回终端按Enter |

5. 最后一组完成后，手动停止Wireshark，将抓包保存到本次Run directory，文件名为`role-detail-completion.pcapng`。保留同目录的Player.log和navigation时间线。
6. 返回Run directory，并简单说明跳过了哪些步骤、是否发生赠礼／升级／自动奖励；不发送手机号、账号密码或token。若某项并不在目标账号界面上，说明“无入口”即可，本轮不会为制造请求去解锁账号内容。

这份样本仅用于恢复协议和业务规则；采样时发生的新增物品／进度不会自动覆盖当前本地存档。
