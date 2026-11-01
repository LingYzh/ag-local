# 观测站商店 99 契约研究（2026-10-20）

本记录来自冻结的当前客户端资源、静态 LuaJIT 原型解析和已有成功样本。没有执行 Lua、客户端或服务，也没有改动账号数据。机器可读的 19 条规则与来源 hash 在 [station-shop-contract-20261020.json](../../qa/h07/station-shop-contract-20261020.json)。

当前 bundle SHA-256 为 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。主要配置资产：`ShopCfg3.lua` `23b9ab656bf22400a777519f39f563264dfd25621918930f0b215df4822fad01`；`ShopListCfg.lua` `de5391dd407548c6bb462475a7aa0bf9bea7a296b7841ee98e318cbf2445b0e0`；`ItemCfg.lua` `dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09`。相关原型记录 hash 在 JSON 的 `trace_assets` 字段。

## 配置规则

`ShopListCfg[99]` 的 `open_condition=0`、`show_in_shop=0`、`system="1"`、`display_group=17`、`initiative_refresh=0`、`refresh_num_limit=0`、`cost_id=[54,55,56]`。这份配置本身把商店标为不在普通商店列表显示；实际进入路径不由该字段证明。`ShopCfg3` 中 `99000001` 至 `99000019` 全部 `shop_id=99`、`taken_down=0`、`shop_refresh=1`、`activity_id=0`，`open_time/close_time` 为空，折扣与 cheap-cost 字段为零。

| 商品 ID | 获得物品 × 数量 | 花费物品 × 数量 | 限购 | 刷新周期 | 探测等级门槛 |
|---|---:|---:|---:|---|---:|
| 99000001 | 40802 × 1 | 54 × 300 | 15 | 每月 | 1 |
| 99000002 | 22002 × 1 | 54 × 1,000 | 10 | 每月 | 1 |
| 99000003 | 40202 × 1 | 54 × 400 | 10 | 每月 | 1 |
| 99000004 | 40102 × 1 | 54 × 400 | 10 | 每月 | 1 |
| 99000005 | 40103 × 1 | 54 × 2,000 | 8 | 每月 | 2 |
| 99000006 | 40203 × 1 | 54 × 2,000 | 8 | 每月 | 2 |
| 99000007 | 40803 × 1 | 54 × 1,500 | 10 | 每月 | 3 |
| 99000008 | 22003 × 1 | 54 × 2,500 | 5 | 每月 | 3 |
| 99000009 | 41301 × 1 | 54 × 2,500 | 10 | 每月 | 4 |
| 99000010 | 41302 × 1 | 54 × 4,500 | 10 | 每月 | 4 |
| 99000011 | 40504 × 1 | 55 × 1,000 | 20 | 每月 | 5 |
| 99000012 | 40603 × 1 | 55 × 2,000 | 10 | 每月 | 5 |
| 99000013 | 40701 × 1 | 55 × 1,600 | 20 | 每月 | 5 |
| 99000014 | 41303 × 1 | 55 × 2,400 | 10 | 每月 | 5 |
| 99000015 | 55 × 1 | 56 × 30 | 无上限 | 无倒计时 | 5 |
| 99000016 | 54 × 1 | 56 × 10 | 无上限 | 无倒计时 | 5 |
| 99000017 | 2 × 100 | 55 × 100 | 无上限 | 无倒计时 | 1 |
| 99000018 | 2 × 100 | 54 × 300 | 无上限 | 无倒计时 | 1 |
| 99000019 | 41401 × 1 | 54 × 8,000 | 20 | 每月 | 4 |

`ItemCfg` 显示 2、54、55、56 都是 `type=1, sub_type=0`；99000015/16 是币种兑换。多数产出为 `type=6`，22002/22003 为 `type=4`。名称未纳入规则，避免用乱码或非必要文本推断语义。

`level_limit=[[5,n]]` 的 5 是条件类型，不是玩家账号等级。调用链为 `ShopData` 导出 `IsGoodUnlock` → `GetLockTypeAndCondition` → `ShopData` proto 12。proto 12 的常量池含 `[1,2,3,4,5,7]`；PC 78 匹配类型 5 后，PC 80–85 调 `AdminCatExploreData.GetDataByPara("level")` 并判断该值 `>= n`。所以商品门槛分别使用表中的探测等级阈值 1–5。`ShopTools` proto 7 的 `PlayerData.userLevel` 是独立商店入口检查，不是上述 SKU 条件。

`ShopItemView` proto 2 的 number constants 明确为 `[1,2,3,4,5]`：`refresh_cycle=1` 会提前返回、不显示倒计时；值 2 调 `gameTimer.GetNextMonthFreshTime`，3 调 `GetNextWeekFreshTime`，4 调 `GetNextDayFreshTime`，5 使用 `shop.data.next_refresh_timestamp`。据此，SKU 01–14 和 19 是月刷新，SKU 15–18 无限购且没有倒计时。已有 seed 与本次样本中的月刷新时间均为 `1793480400`（2026-10-31 21:00 UTC，即 UTC+8 的 11 月 1 日 05:00），与月周期一致。这里只能确认客户端周期展示/时间计算及现有状态，服务端如何触发重置仍应由服务逻辑决定。

`ShopData` proto 2 在成功购买后给 `buy_times` 加传入的购买数量（没有数量时默认加 1）；`ShopData` proto 10 根据 `limit_num - buy_times` 计算剩余购买量。`-1` 对应无限购，不应生成限购次数扣减。

## 探测等级经验换算补充

当前配置资产实际名为 `ExploreLevelCfg.lua`，SHA-256 为 `b6da5e58f696151ee7a8a24064bc6a1c5d2f029cf83c4be877a92886a034433f`。五行 `exp` 为 2400、20000、60000、150000、0。`AdminCatExploreData` proto 2 的 `CalculateLevel` 从 `ItemTools.getItemNum(53)` 读取累计 C 值，按等级从 1 遍历配置行：若当前行 exp 大于剩余 C 就停止，否则减去该行 exp 并升一级；最后一行 exp=0 会跳过升级，因而封顶 5。对应累计门槛为：等级 1 为 0，等级 2 为 2,400，等级 3 为 22,400，等级 4 为 82,400，等级 5 为 232,400。

`AdminCatExploreData` proto 10 在初始化时从 67001 取 `total_explore_c` 保存为 `accumulateC`，随后调用 `CalculateLevel`；但该计算函数的字节码明确读取 item 53，而不是 `accumulateC`。ItemCfg 把 53 定义为 type1 探测 C 币。root 独立复核了原型 2 的 PC 0–24：`getItemNum(53)` 后逐档扣除 exp；末档 0 跳过升级。当前本地种子的 `15009.currency_list` 中物品 53 为 2,224,018，成功样本为 2,227,918，均对应等级 5；两者的 `67001.total_explore_c` 分别只有 171,085 和 171,516。两字段显然不能互换。运行判定采用有效库存中来自 15009 的物品 53；缺失或来源错误则拒绝，不能以账号等级或 total_explore_c 代替。`AdminCatExploreData.lua.traces.json` SHA-256：`538b683d655f23d96300180704ddd3f9909972275aac5f5a26333f05eca15fcf7`。

## 协议与客户端回调

静态 schema `v5_server/artifacts/app307-resource321-static/schema.json` 中，`cs_20012` 字段为 repeated `buy_goods_list`、`shop_id`、`buy_source`；`buy_goods_net_rec` 含 `buy_id`、`buy_num`、repeated `cost_items`、`buy_type`。`sc_20013` 含 `result`、repeated `give_items`、repeated `cost_items`。

`ShopAction` proto 11 在 PC 252–266 组每条购买记录：`buy_id`/`buy_num`、计算后的 `cost_items`，`buy_type` 使用调用参数，否则设为 0。PC 276–299 把这些记录放入 `buy_goods_list`，发 `20012` 并以 `20013` 回调 `ShopItemUpdate`。已有样本对 99 的三次购买均为单条记录、`buy_num=1`、`buy_type=0`。

成功回调 `ShopAction` proto 14 会检查 `result`。普通购买路径在 PC 69–78 遍历原请求的 `buy_goods_list`，每条调用 `ShopData.ShopItemUpdate(buy_id, shop_id, buy_num)`；回调内部不读取 `sc_20013.give_items` 或 `cost_items`。随后 `getReward` 负责奖励展示链。DLC/皮肤的特殊分支另有处理，不适用于本样本的普通货物。`ShopData` proto 2 只递增本地 `buy_times` 并发 `SHOP_ITEM_UPDATE` 通知。

因此，当前样本证明的库存变化来自服务端 `17023.normal_items` 绝对库存通知；不能在 `20013` 回调里再按 `give_items/cost_items` 加减库存。`getReward` 的下游实现未在本研究范围内单独闭合，故结论限定为 `ShopAction` 回调本身不消费 20013 的库存字段。

## 已有样本交叉核对

已有 `decoded.json` 共 212 帧，SHA-256 为 `8dead6b771a4fbcab3cdddb8009eb3c17cad4014860ef95f5c3cccc6ac51a838`。只摘取 99 相关购买字段：

- 99000017：55 × 100 换 2 × 100，`20013 result=0`。
- 99000005：54 × 2,000 换 40103 × 1，`20013 result=0`。
- 99000016：56 × 10 换 54 × 1，`20013 result=0`。

每次在 `20013` 前先有对应的 `17023` 绝对币种/物品库存更新，再有 `28007` 任务 6005 进度 +1，最后是含匹配 `give_items/cost_items` 的 `20013`。配置与实包价格、物品、数量一致。当前 seed 和该样本的 shop99 都有 19 条状态且 `buy_times=0`；不需要覆盖原 seed。

## 实现边界

可从这些事实直接构造商店 99 的静态 SKU 配置与 `20012` 单/多行记录校验，按 `AdminCatExploreData.level` 校验门槛、按周期字段展示/计算刷新时间，`20013` 只用于结果和本地购买次数更新，币种及物品余额继续以 `17023` 状态为准。对于未捕获的服务器刷新触发语义、特殊 skin/DLC 分支和任何新增 shop 的规则，不从本研究外推。
