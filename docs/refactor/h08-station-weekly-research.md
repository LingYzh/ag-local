# 观测站周奖的公式与时间边界

2026-10-25 核对实例 `4eef2168…`：`67008` 请求为空，本地已识别该协议，但尚处于明确的待接分支，返回 `67009 result=2`，没有修改库存。该记录来自本地尝试，不能当作官方成功领取证据。

## 已证实部分

当前客户端 `sc67009` 包含 result 与 reward_list。成功回调展示服务端返回的奖励，并把本地 exploreDay 归零、getWeeklyReward 设为 1。客户端配置的累计倍率为第 0～7 天 `[0,1,2,3,4,6,8,10]`，以当前探索等级对应的基础奖励乘倍率：

| 探索等级 | 物品 55 基数 | 物品 54 基数 |
| --- | ---: | ---: |
| 1 | 100 | 300 |
| 2 | 300 | 600 |
| 3 | 400 | 800 |
| 4 | 600 | 1000 |
| 5 | 800 | 1200 |

来源：GameSetting 的 `explore_accumulation_multiplying_power` 与 ExploreLevelCfg 的 `accumulate_rewards`，均为冻结客户端的惰性解析结果，没有执行 Lua。

## 尚待确定的时间口径

客户端以登录／校时的 verify_timestamp 为锚点，周日序号公式中的周期偏移为 18,000 秒。当前锚点 316800 对应 UTC+8 的周一零时，因此逻辑周从周一 05:00 开始。`CheckCanGetWeeklyReward` 只在逻辑周第 1 天返回真；奖励页据此切换显示状态，但这段代码本身不足以证明网络请求会被严格禁止。

固定上游 8caf1863 的实现则允许 weekly_time 大于 0 且尚未领取时结算当周一次，周一 05:00 懒重置周计数／领取状态，没有跨周未领补偿。它与客户端的周奖时间提示不完全一致，不能称为官方时间规则的还原。

用户随后已确认采用并记录上游的本地周奖规则；实现与验收见 [周累计奖励接入](h08-station-weekly-integration.md)。本研究保留官方成功样本缺失和时间差异的证据边界，不将本地口径宣称为官方规则。

## 未来如需还原官方领取时间

等正式账号的周奖按钮自然可领时，在 Wireshark 活动网卡开始无过滤抓包，使用已有 `station-business` 采样流程。只需完成登录、大厅、观测站前状态、周累计领奖、重新打开状态及退出；其余培养／派遣步骤可按 s 跳过。周奖操作会对正式账号生效，无须购买或调整系统时间。正常关闭游戏并停止抓包，保存到该 Run directory 的 station-business.pcapng，再返回目录即可。

详细现有流程见 [观测站业务采样](station-business-sampling.md)。此前采样中 station-weekly 被跳过；本地拒绝日志也不能替代这段成功响应。

精确原型、PC 与来源哈希保存在 `qa/h08-task-station-perf-20261025/research/weekly-reward-client-branch-trace.txt`，其中 RewardView 相关分支为 prototype 9，不是 prototype 19。
