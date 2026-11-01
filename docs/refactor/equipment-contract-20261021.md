# 刻印培养契约（2026-10-21）

> 本页记录首批接入时的范围。后续已根据当前客户端静态规则补齐组合突破、经验返还及配置上限内的 41–60 级一键培养，见[成长分支扩展](equipment-growth-extension-20261021.md)。赋能、重构及定向操作以[后续集中接入](h08-equipment-followup.md)为准；下文“未实现”“40级上限”为首批历史边界。

本页记录当前 321 协议下刻印装备的成功 wire 契约、静态客户端规则和已实现边界。实采进度只用于校验业务规则，不会导入本地存档，也不会按捕获到的随机结果重放。

## 证据与隐私边界

官方采样 `station-equipment-analysis-v1` 共重组 799 个业务帧。PCAP SHA-256 为 `2f0939908c869ad3691d4a361c9bdf3300fd254115b47308e3dd8c3312644550`，解码 SHA-256 为 `a4f48be8b89230a86c29a034fdb531021daef0ce67046d28349654d3950b0e93`，schema SHA-256 为 `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`。原始抓包和逐帧解码保留在本机私有采样目录；本页只记录摘要、类型、计数和静态公式。

静态规则来自冻结 bundle `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`，只做受限 Lua 字节码与配置提取，`lua_executed=false`、`client_started=false`。规则模块的 `RULES_SHA256` 为 `d3b6a0aa1c4dcbcd490611eea2dd558fdd05d758088b1ba54323a163ee208a88`。配置源哈希：`EquipCfg.lua` `a2fdf62f8287ce1a906aafab5acb7959453fab423c6a60f7f2d4c8f12c84ffad`；`EquipCfg2.lua` `197260d58908237177ae69d9c27cc50453df3fee7c87aa5bb0a2da379f591ba6`；`EquipExpCfg.lua` `84ce0dad6574f62e7429d94b9d92043f1bf2fdaa163b19e7771c5bebcb90b6cc`；`EquipMaterialCfg.lua` `2a86034142be18b96063e543a7c97e2eb1fc41b79bcfbc975ec16299b7a30dd3`；`GameSetting.lua` `42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81`；`ItemCfg.lua` `dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09`；`EquipConst.lua` `44c0183503fedf96e6cd9de45d0a073bbc611db7d751802939ee16aae4a9c55a`。

关键 trace 哈希：`EquipAction.lua` `fc00740d56ccad2293b8def464fbd6dfa0496517f7201c1712d47644b566d0fc`；`EquipData.lua` `6402ac6db9842008b9125a977754361b1f7adc93b7fb5d83257258da4db64c7f`；`EquipOneKeyCulturePopView.lua` `9ded2fdd901e2c7c93bd0f78a7753ee109e8438d0c71d1e8c9edb3483f56df52`；`EquipTools.lua` `223909b145bacd069e976e4b112573c716c0b6ecd9b1f55d57ba7173511c0b57`；`HeroAction.lua` `d6b3be6f8882b0424317c98513513c79506c655295b3415b1947c6c2c7bec6e2`；`HeroData.lua` `d39a516817e6df6b8a6d2db305e9146bc17e0557ab60d2546ff4edc56e54aecc`。

## Wire 与状态

捕获到的基本培养请求和 ACK 如下。每个 ACK 都是对应 command 加一的 `{result}`；样本中的成功结果均为 `0`。材料操作的 `17023` 绝对库存通知先于 ACK，重放不得把通知再当奖励累加。

| 请求 | 请求字段 | ACK | 成功时的状态效果 |
| --- | --- | --- | --- |
| `13012` 穿戴/替换/卸下 | `{equip_id, hero_id, pos}` | `13013 {result}` | 更新装备 `hero_id`，并同步 `14009.hero_info_list[].equip[{pos,equip_id}]`；`equip_id=0` 是卸下哨兵。 |
| `13016` 锁定 | `{equip_id, is_lock}` | `13017 {result}` | 更新 `13009.equip_list[].is_lock`，不消耗材料。 |
| `13014` 强化 | `{equip_id, equip_list, mat_list}` | `13015 {result}` | 消耗普通经验材料和金币，增加装备经验。实采 `equip_list` 为空。 |
| `13022` 突破 | `{equip_id}` | `13023 {result}` | 消耗下一阶段配置成本，`now_break_level` 增加 1。 |
| `13058` 一键培养 | `{equip_id, equip_list, mat_list, target_level, break_times}` | `13059 {result}` | 按绝对目标等级消耗经验材料和金币；捕获请求含 `break_times=0`。 |

完整初始 `13009` provider 带 `is_init=0`，样本含 1,134 条 `equip_list`。之后两条 `is_init=1` 是各一行增量通知，不能当成完整 provider 覆盖初始状态。装备行由 schema 定义为 `equip_id,prefab_id,exp,hero_id,is_lock,now_break_level,enchant_slot_list,...`。`14009` 的 `hero_info_list` 也承载每名英雄的 `equip` 槽 `{pos,equip_id}`。实采交叉检查到 57 名英雄、342 个槽引用；184 个非零 `13009.hero_id` 的装备所有者与 `14009` 侧引用相符。因此装备穿戴必须同时投影 provider 和英雄列表。

基本操作的实采次数为 `13012` 两次、`13016` 五次、`13014` 一次、`13022` 一次、`13058` 两次。采样恢复了装备/锁定状态后还在退出阶段进行了额外赋能、词条锁定、确认、重构、显析和熔铸；这些操作单列在随机缺口中。

## 成本与公式

静态配置解析覆盖 `EquipCfg` 与 `EquipCfg2` 共 4,920 个不重复 prefab，包含 `pos`、星级、各突破段 `max_level` 和 `break_cost`。规则只在实际操作目标上查 prefab，未识别的旧账号未操作行会原样保留，不会因其阻断整份 provider。

`EquipData.GetLevel` 按星级 `EquipExpCfg.exp_sum` 累积阈值求当前等级；`GetMaxLv` 读取当前突破段对应 `max_level`。普通经验材料来自 `40801=50`、`40802=100`、`40803=500`。`EquipAction.OnStrengthEquip` 的金币成本是 `floor(所选经验 / GameSetting.equip_strengthen_gold_cost.value[1])`；当前系数为 1。成功回调将所选经验加到装备上。实采材料请求中出现零数量材料行，实现会将其保留在规范化请求中，而意图消耗只保存正数量材料。

突破成本由目标 prefab 的下一条 `break_cost` 指向 `EquipMaterialCfg`。已解析的表项如下（货币 `2` 为金币）：

| 成本 ID | 配置消耗 |
| --- | --- |
| `1001` | `2×500`, `40501×9` |
| `1002` | `2×1,000`, `40501×12`, `40502×9` |
| `1003` | `2×1,500`, `40502×12`, `40503×9` |
| `1004` | `2×2,000`, `40504×6` |
| `1005` | `2×3,000`, `40504×18` |

`EquipData.GetUpgradeCost` 从 `now_break_level+1` 取突破成本；`EquipAction.OnUpgrateEquip` 成功回调增加一次突破。用户等级门槛取 `GameSetting.equip_break_user_level`。`13022` 样本对应金币进度增量 1,500；具体其他材料仍以当前目标装备的配置成本为准。

`EquipOneKeyCulturePopView.CaculateExpMaterial` 先求 `target_level` 的累计阈值与当前 `exp` 的差，并只提交能精确组成该差值的经验材料。服务端不强制特定面额选择策略：实采目标等级 31 使用 `40801×7`，目标等级 40 使用 `40801×63`，尽管客户端也有 100/500 经验面额；两次 `break_times` 都为 0，零数量的 40802/40803 行仍出现在 wire 请求。相应金币/任务进度增量分别为 350 和 3,150。`CaculateUpgradeMaterial` 根据突破配置计算所需阶段数并汇总成本，但超过 40 级会进入 `RaceEffectCfg` 特殊分支。普通强化样本对应金币增量 50，突破样本对应 1,500。所有这些增量都与 `17023` 绝对库存变化交叉核对。

## 已实现范围

`h07_equipment.py` 将成功请求保存为 `{kind,target_id,items,timestamp,request}` 意图，目标为 `13012` 的 `hero_id` 或其它四类操作的 `equip_id`。成本不写入 ledger；重放按绑定账号当前 `13009`、`14009`、静态规则和库存重新计算，并在 provider、英雄、余额、来源全部验证后原子提交。

- 支持装备在已拥有英雄间互换：目标槽原装备移至被换装备的原英雄、原槽；若新装备原在背包，目标槽旧装备回到背包。支持 `equip_id=0` 卸下。两侧 `13009.hero_id` 与 `14009.equip` 引用一起更新。
- 支持普通锁定、普通材料强化、配置成本的一次突破。
- 支持 `13058` 中 `break_times=0` 且目标等级不高于 40 的一键强化；材料必须精确匹配累计经验差。本路径没有材料退款。
- `13014` 和 `13058` 拒绝非空 `equip_list`，不把装备 UID 当经验饲料。普通强化拒绝超过当前等级上限的经验输入；溢出/退款路径尚未由成功实采确定。
- provider 初始化要求完整 `is_init=0` 状态；`allowed_targets` 在旧测试 fixture 缺少 `13009` 或 `14009` 时返回空映射。

## 尚未实现的随机操作

实采还包含 `13028/13030` 赋能、词条锁定及确认，`13044/13034` 重构及确认，以及 `13032/13046/13052` 显析或熔铸相关操作。成功帧只能证明捕获到的输入和结果，无法还原词条概率、候选池分布、锁定影响、取消/失败退款、跨装备转移限制或全部费用分支。当前 `h07_gear_rpc.py` 对这些命令保留精确解码并业务拒绝；不会重放样本中的随机产物，也不据样本估计分布。

一键突破组合和 `target_level>40` 的 `RaceEffectCfg` 路径同样拒绝。需要补充当前客户端成功/失败、候选确认/取消和绝对库存变化样本后，才可扩展这些分支。观测站、钥从与权钥不属于本契约。
