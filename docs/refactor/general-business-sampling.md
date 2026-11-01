# 官服一般业务合并分段采样

本计划用一轮正常官服客户端采集，补充一般商店、成就与成就物语、已有礼包、抽卡只读查询、观测站两个待证操作，以及尚未成功采样的单人模式分支。采样器用途固定为 `general-business`，会分别生成 `general-business-plan.json`、`general-business-timeline.json`、`general-business.pcapng` 和 `capture.json`。每段由用户操作后输入 Enter 记为完成；输入 `s` 跳过该段；输入 `q` 记录中止段并结束后续采样。

## 运行命令

先查看只读预览：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -EP Bypass -NoProfile -File 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Preview -Purpose general-business
```

确认 `purpose` 为 `general-business`，产物名为上述专用文件名，且预览显示 `client_started=false`、`network_or_trust_changes=false`。然后运行 PrepareOnly，核对输入哈希、客户端变体、计划和 `capture.json`：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -EP Bypass -NoProfile -File 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Capture -Purpose general-business -PrepareOnly
```

PrepareOnly 会在当前用户的私有采样目录写入计划、空时间线、记录和 sampler 副本，并明确报告客户端未启动。`capture.json` 会记录目的、计划哈希以及时间线和抓包文件名。若输入哈希或变体检查失败，停止，不要继续。检查完成后，先在 Wireshark 选择当前活动网卡并开始无捕获过滤器的抓取，再运行正式 Capture：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -EP Bypass -NoProfile -File 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Capture -Purpose general-business
```

Capture 会重新读取固定客户端输入并创建新的私有 Run 目录，然后启动正常官服客户端。它不会复用 PrepareOnly 的 Run 目录。按控制台显示的步骤操作；结束时正常关闭客户端、手动停止 Wireshark，并把抓包保存到控制台给出的 Run 目录，文件名用 `general-business.pcapng`。采样器不自动抓包、不终止客户端、不改网络或信任设置，也不导入官服账号进度。客户端退出后，记录会保存输入文件后检哈希及结果。

## 游戏内步骤

使用自己要采样的现有官服账号，通过正常方式登录并进入目标服务器。每一步的 Enter 只记录该段已完成，不代表每条协议都成功；请记下实际选择、结果和状态变化，之后会按帧与业务身份分析抓包。

商店A可优先找普通兑换页中用**共鸣辉芒**购买的**本源尘埃×2**，冻结配置对应5个共鸣辉芒、月限购10。它只是便于识别的候选；若当前页面没有、价格不同或不愿消费，可以换另一件低价普通商品或输入 `s`。B店选择使用另一种已有普通货币的不同商店家族，不需为了凑样本购买货币或刷进度。商品、价格和数量以当前官服页面实际显示为准。

| 段 | 游戏内操作 |
| --- | --- |
| `login-hall` | 登录并进入目标服务器，在完整显示的主界面停留约 30 秒。 |
| `shop-a-before` | 浏览一个不同于已覆盖弥弥观测站的普通商店家族 A。记录商店名称、候选普通商品、价格、现有货币、库存和限购。 |
| `shop-a-buy` | 如果有只用已有普通货币购买的低价普通商品，买一件一次并记录回包及变化；否则输入 `s`。不买稀有材料、付费货币、DLC 或礼包。 |
| `shop-a-after` | 重开商店 A 页面，记录余额、库存和限购变化，不再购买。 |
| `shop-b-before` | 浏览与 A 不同的第二个普通商店家族 B，记录与 A 相同的基线信息。 |
| `shop-b-buy` | 满足 A 段同样的普通货币和低价条件时买一件一次；条件不清楚就输入 `s`。 |
| `shop-b-after` | 重开商店 B 页面，记录购买后的余额、库存和限购。 |
| `shop-refresh` | 仅在有免费刷新或明确低价、且只花已有普通货币时最多刷新一次；记录前后货币和目录。需要付费或稀有资源、价格不清楚时输入 `s`。 |
| `achievement-before` | 打开成就页，记录 `53001` 状态、自然进度和已经可领取的成就，不为采样刷进度。 |
| `achievement-single` | 有自然完成的成就时单领一个，记录 `53004→53005`、奖励和库存变化；否则输入 `s`。 |
| `achievement-batch` | 若还有自然完成的成就且页面提供批量领取，再批领一次；否则输入 `s`。不要把活动或通行证奖励混进来。 |
| `story-reading` | 只在成就页阅读一条已解锁的成就物语，记录 `53006→53007`、标题和结果，直到自然结束。不要进入角色档案或剧情通讯，也不要进入战斗或重复一次性奖励；入口不符或未解锁就输入 `s`。 |
| `fixed-package` | 背包已有普通固定内容礼包时使用一个并记录物品数与奖励；没有就输入 `s`。不为采样购买礼包。 |
| `choice-package` | 背包已有且清楚展示选项的自选礼包时开一个，记录所有选项、所选内容和奖励；不清楚就输入 `s`。 |
| `gacha-readonly` | 浏览卡池列表、一个卡池详情、保底状态和抽卡历史。记录可见池标识与历史；不设 UP、不抽取、不花票券或货币。 |
| `mimir-skill-67002` | 只有技能升级资格明确且费用全为已有普通资源时，升级一个观测站管理喵技能一次，并记录前后状态。否则输入 `s`。不派遣、不重复领取派遣奖励。 |
| `mimir-unlock-67010` | 只有解锁资格明确且费用全为已有普通资源时，解锁一只管理喵，并记录前后状态。否则输入 `s`。不派遣、不重复领取派遣奖励。 |
| `solo-mode-a` | 优先从“梦境再构”或“黑区净化”选一个尚未成功采样的低难单人分支，记录可见模式名、入口和资源状态，正常入场并完成一局。本地尚未接入这两项完整玩法；无需根据本地源码判断覆盖情况，后续会按帧确认实际路径。若入口与候选不符、分支或条件不清楚，或需要非已有普通资源，输入 `s`。 |
| `solo-mode-b` | 可从另一候选模式再选一个不同且尚未成功采样的低难单人分支并正常完成一局，最多两局；入口不符或条件不清楚就输入 `s`。不重采已完成资源本全套，也不为采样强刷。 |
| `solo-mode-menu-exit` | 若所选模式有明确、安全且不会重置进度或消耗长线次数的正常菜单退出路径，可单独使用一次；否则输入 `s`。不要强制结束客户端。 |
| `state-after` | 重看商店、成就及其成就物语页、背包、卡池、观测站和已选模式页面，记录余额、库存、限购、进度和持有状态；不再操作。 |
| `hall-idle-exit` | 返回主界面停留约 30 秒，正常关闭客户端。随后手动停止抓包并保存文件。 |

普通货币、普通材料、少量体力或普通门票可按正常体验消耗。任何段都可跳过。禁止现实支付、购买稀有材料、抽卡、清空或重置长线进度；不重复派遣或领取观测站队列奖励。单人模式优先选择“梦境再构”或“黑区净化”的低难分支；这两个完整玩法尚未在本地接入，本轮只从官服界面正常进入并结算。若显示入口与候选名称不符、玩法分支/条件/费用无法确认，就跳过；后续按帧核对实际入口和结算。采集形成的官服进度和奖励不会自动导入本地存档。
