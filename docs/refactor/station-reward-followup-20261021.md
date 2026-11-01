# 321 弥弥观测站结算公式复核（2026-10-21）

## 结论

旧结论对“不能用五笔结果硬编码通用奖励、不能提前结算、完整公式未证实”保持拒绝是正确的；但若把它理解成“当前配置和五笔实采没有可恢复的算法信息”，则限制过头了。当前 321 配置、返回的 `event_id` 和五笔奖励可以恢复一段可交叉验证的基础奖励模型，并能确定事件 ID 的区域池映射。用户现已明确批准配置驱动的本地结算，因此本地实现开放派遣与到期结算；它只生成配置内基础奖励，仍不宣称复原了官方完整 `reward_list`。

在五笔同为 20h、技能 10 级且管理喵均派往推荐区域的条件下，候选配置基础算法为：

```text
base_i = ExploreAreaCfg.reward[item_i] × hour_time
bonus_i = inborn_percent
        + (skill_percent, if skill_type=3, hour_time>8, and item is an explore token)
        + (event_percent, if event effect type applies to this item)
candidate_i = base_i × (1 + bonus_i / 100)
```

这里是从当前 321 配置语义构造的候选，用来对实采做独立比较；它没有被用来重放或替换五笔奖励。推荐区域天赋为 +30%；type 3 技能在时长超过 8h 时增加代币收益，10 级为 +50%；事件效果 type 1 是代币收益、type 2 是探索经验收益。样本的非零事件 `30004` 和 `50003` 各自按其 type 增加 10%。

## 五笔交叉核对

输入样本 SHA-256 与指定值一致。脚本只选取 67001/67004/67005/67006/67007 业务帧的必要字段，并只读解析已提取的当前 321 配置；没有输出账号字段或完整 provider。详细白名单结果见 [station-reward-audit.json](../../qa/h08-equipment-followup-20261021/station-reward-audit.json)，复现脚本见 [analyze_station_rewards.py](../../qa/h08-equipment-followup-20261021/analyze_station_rewards.py)。

| 区域 | 事件结果 | 配置基础项：候选 → 实得 | 不在该区 `ExploreAreaCfg.reward` 的实得 item ID |
|---:|---|---|---|
| 10001 | 无事件 | 53: 1300→1300；54: 2160→2160；56: 288→288 | 2、39、55、40102、40502 |
| 10002 | 无事件 | 53: 1300→1300；55: 432→504；56: 432→432 | 2、39、54、40102、40802 |
| 10003 | 30004，代币 +10% | 53: 1300→1300；54: 3040→3135；55: 684→779 | 2、40102 |
| 10004 | 无事件 | 53: 1300→1300；54: 3600→3600 | 2、55、40102、40103、41701 |
| 10005 | 50003，经验 +10% | 53: 1400→1400；55: 792→846 | 2、39、54、40102、40103、40802、41701 |

候选式对 `ExploreAreaCfg.reward` 的 13 个配置项命中 9 项：经验 item 53 五笔全中，代币配置项命中 4/8。其余 4 项分别是 area 10002 的 item 55（差 72）、area 10003 的 item 54/55（各差 95）、area 10005 的 item 55（差 54）。此外五笔都含有区域基础奖励表未列出的实得物品。额外物品是否来自另一张掉落配置、预存时间轴或另一个结算来源，当前选出的配置和静态客户端调用链都没有给出映射，因此不应替它们编造规则。

配置输入的 SHA-256：`ExploreAreaCfg` `4fd03d736e329606b4607ce855074b73dcda5c26025c1cf16f37b93f0364c3ba`，`ExploreEventCfg` `3c8f330c77d4d9454b8468e37d351031d69607eaa4f8c330acb580be7d140678`，`ExploreMeowSkillCfg` `54a3568e24598c76913e033003fac7e646fe6b1fbb6dc3009b63a9577aa5e2aa`，`ExploreMeowCfg` `04387dac90e46a7e824c46a77e84862804818bbdb56e024764bcb4ab3d015464`，`ExploreMeowInbornCfg` `7be8de3d67ee170487ec1d23d247255010c27cc1c6d27106dac944a7e66f2b9e`。

## 事件映射与 `explore_event`

`ExploreAreaCfg.event` 将 `30004` 列在区域 10003 的候选池中，将 `50003` 列在区域 10005 的候选池中；两者也分别在 `ExploreEventCfg` 中映射到 type 1 代币 +10% 与 type 2 经验 +10%。这部分映射已经闭合。区域配置还给出了各区事件概率（18/21/24/27/30），但本样本只有三笔 `event_id=0` 和两笔非零事件，不能据此验证随机数生成或抽样顺序。

五条初始队列各有 40 条 `explore_event`。实际时间轴只包含 `address_id` 101–110 和 `content_id` 201–306；奖励响应的非零事件 ID 是 30004、50003，既不出现在这些字段中，也能直接在区域候选池中找到。客户端静态调用链还把队列 `explore_event` 转成展示数据 `time/address/content`，而 `67007.event_id` 与 `reward_list` 被单独交给完成态更新。因此，现有证据把 `explore_event` 定义为展示时间轴，不支持把它当成奖励事件种子或 ID 映射。此处没有证明服务端绝不会读取它，只是当前没有这种用法的证据。

静态调用点来自 `AdminCatExploreData.lua` 的 `InitExploreData`（prototype 10，读取 `explore_event` 后设置 `eventData`）和 `UpdateFinishExploreData`（prototype 13，分别写入 `eventId` 与 `reward`），以及 `AdminCatExploreAction.lua` 的 `AdminCatExploreFinishCallBack`（prototype 11，读取响应 `area_id/event_id/reward_list`）。对应的受限字段检查保存在 [inspect_station_client_traces.py](../../qa/h08-equipment-followup-20261021/inspect_station_client_traces.py)。

## 当前实现：用户批准的配置驱动本地结算

本地规则只计算 `ExploreAreaCfg.reward` 列出的 item 53/54/55/56。对每个物品分别计算：

```text
bonus_i = recommended_inborn_percent
        + skill_percent (only when skill_type=3, hour_time>8, item in 54/55/56)
        + event_percent (only when event effect type applies to item)
reward_i = floor(per_hour_i × hour_time × (100 + bonus_i) / 100)
```

推荐区的 `ExploreMeowInbornCfg` 加成为 +30%，只对该喵的推荐区域生效并作用于该区域每个基础项。技能按 `ExploreMeowSkillCfg` 等级取值，当前配置的 type 3 只作用于 54/55/56，且仅在探索超过 8 小时时触发。事件 type 1 作用于代币项，type 2 作用于 item 53 经验。所有适用百分比先相加，再对每项单独向下取整；area 10001、20h、推荐喵 10 级、无事件的 item 54 为 `60×20×(1+30%+50%)=2160`，与样本吻合，顺次相乘的 2340 不吻合。

事件按明确的本地确定性算法生成：使用接收端生成、持久化在事务中的 128-bit 小写十六进制 `rng_seed`；以 `SHA256(RNG_DOMAIN || 0x00 || seed_bytes || counter_u64_be)` 的前 64 bit 作为计数流，每个范围用 rejection sampling 去除模偏差。每次结算先对 `[0,100)` 抽一次，低于区域配置概率则从配置事件池等概率抽一个 ID，否则返回 0。相同事务 seed 和规则版本会产生相同事件与奖励。`explore_event` 继续作为 UI 展示时间轴：新派遣写合法空列表，既有队列的时间轴保留；不把它用作奖励种子，也不复用样本事件。

派遣按 item 53 的当前非期限持有量及 `ExploreLevelCfg.exp` 阈值计算探索等级；`AdminCatExploreData.lua` prototype 2 的 trace 显示 `ItemTools.getItemNum(53)` 后遍历同一组 `exp` 阈值。`total_explore_c` 是另一项历史累计字段，不能作为等级门槛。可派区域、喵数和队列容量取当前等级配置；`hour_time` 必须是正整数且不超过等级 `time`，不推断静态配置未证实的离散 UI 选项。派遣验证已解锁喵、区域可用、队列未满、区域和喵均未重复；推荐区域只影响奖励，不是硬门槛。`ExploreMeowCfg.consume` 是解锁消耗，本模块不在派遣时扣除。

结算必须找到对应队列且服务器时间达到 `stop_time`。成功移除队列、`daily_time` 增 1；当天第一次完成时 `weekly_time` 增 1。UTC+8 每日 05:00 清零 `daily_time`；周一同刻清零 `weekly_time`、`weekly_reward_state` 和 `weekly_scene_open`。周期推进只重置这些计数/标记，不删除仍在进行的队列。完成奖励中的 item 56 数量同时增加 `total_explore_c`。库存来源必须是 `15009`，所有来源冲突、余额不足或 uint32 溢出均在候选副本中校验，成功后再原子提交。

模块只向响应写 `event_id` 和配置内 `reward_list`；没有为区域表外的 item 2、39、40102、40103、40502、40802、41701 等制造掉落。ID 6014 的派遣任务进度为 +1；ID 100016 仅按实际预览奖励中的 item 39 数量计进度，所以本配置模型当前返回 0，不会凭空补入 item 39。技能升级、喵解锁和周领奖仍保持拒绝。

这是用户批准的本地近似模式，不是官方 321 完整奖励复原。它解释了配置项和事件 ID 映射，并已用固定 seed、自然到期、typed modifiers、逐项 floor 与库存原子性做单测；五笔样本中偏差的四项以及区域外掉落仍无规则来源。官方实现或分项审计证据仍是完整重现这些掉落的最小缺证。旧上游副本继续排除：它强制 `force_finish`、固定 +10% 推荐加成，并把效果套在所有奖励上。

实际账号副本还发现一条历史队列：目标 12 小时，但导入的有效起止时间只相差 34,560 秒。不能用“每条已有队列必须精确等于目标小时数”阻断整组队列。现在保留已绑定来源中正时长、且不超过目标小时数的有效结束时间，仍以该结束时间检查是否可领取；新本地派遣继续生成精确目标时长。该兼容行为不修改源队列或提前完成正在进行的派遣。

11 项单测通过：`python -B -m unittest -v tests.network.test_h07_station`（受控项目 venv），包括历史缩短队列不阻断其他区域。测试同时核验六个配置源文件与五个客户端 trace 的本地 SHA-256。当前规则摘要 SHA-256：`7b35d2ca81e31ef19e9adabf58ca303f64336e37d5b38bc179773d830ccbaa8e`。
