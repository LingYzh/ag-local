# 刻印成长分支扩展核对（2026-10-21）

本次补齐 321 客户端可静态闭合的刻印组合突破与普通经验溢出返还。规则仍来自冻结 bundle `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`；官方成功样本 `decoded.json` SHA-256 为 `a4f48be8b89230a86c29a034fdb531021daef0ce67046d28349654d3950b0e93`。静态提取的 `lua_executed=false`、`client_started=false`。独立核对脚本及摘要证据位于 `qa/h08-equipment-followup-20261021/`。

## 已闭合规则与证据边界

| 分支 | 可复核事实 | 实现边界 |
| --- | --- | --- |
| 一键组合突破 | `EquipOneKeyCulturePopView` trace prototype 23 根据目标等级和当前突破段计算 `upgradeTimes_`，循环读取 prefab `break_cost`，再将各段 `EquipMaterialCfg.item_list` 合并计费。`EquipAction` prototype 16 将 `break_times` 放入 13058 请求；成功回调 prototype 15 依次调用 `ApplyUpgradeEquipSuccess`、`ApplyEquipStrengthSuccess`。 | 输入等级上限为 60，实际目标仍受 prefab `max_level` 限制；按配置中第一个 `max_level>=target_level` 的阶段计算必须突破的段数，要求请求 `break_times` 与之精确相等；逐段执行当前 `equip_break_user_level` gate 并累加突破成本，再加目标经验材料和金币。目标等级超过 40 时还要求运行时装备 `race` 为 0 或属于 `RaceEffectCfg.all`。经验材料仍须精确等于目标累计经验差。 |
| 普通经验溢出 | `EquipLevelUpView` trace prototype 7 计算 `equip.exp + CountAddExp - CountNeedExp`，并以 EQUIP 子类型调用 `MaterialTools.materialGiveBack`。`MaterialTools` trace prototype 2 从高面额到低面额用 `math.modf(remaining / item_exp)` 取整数份数并递减剩余值。当前配置为 `40803=500`、`40802=100`、`40801=50`。 | 13014 经验最多记到当前突破段上限；原请求所选材料和按原始经验计算的金币先扣，再按 500、100、50 顺序对溢出经验向下取整返还材料。低于 50 的剩余溢出不返还。 |
| 单次突破 | 官方样本中 13022 对应 13023 `result=0`，库存通知和突破配置成本相符；静态 `EquipAction` trace 读取 `now_break_level`、`equip_break_user_level` 和 `GetUpgradeCost`。 | 保持原有单段行为；组合一键突破复用相同阶段 gate 和配置成本。 |

官方成功样本验证到直接突破一次，随后两条 13058 请求目标等级 31、40，均 `break_times=0`，所选经验恰好分别为 350 和 3,150，ACK 均成功。样本中 13058 正突破次数为 0，经验溢出为 0。因此组合突破与溢出返还的业务公式来自冻结客户端 trace/config 静态推导，不声称已由原生成功请求覆盖；`qa/h08-equipment-followup-20261021/equipment-growth-extension-evidence.json` 明确记录了这个缺口。

后续复核了冻结 bundle 的 `RaceEffectCfg.lua`（字节 SHA-256 `4374f77a7970bab3c0a6edf9671eec2be716abc80f412f39cfef0799a969e266`，trace SHA-256 `23c7399bcaca821a6252c7f87c19b2f1daed20fe11f00da4f905f35630190c22`）。`RaceEffectCfg.all` 为 `[1,2,3,4,5,9]`；6 个 race row 只有展示字段，不含概率、权重或等级。`CaculateUpgradeMaterial` prototype 23 pc 101–126 在 `target_level>40` 时对当前 `equip.race` 做 `race==0 || table.keyof(RaceEffectCfg.all, race)~=nil` 的门槛检查，`resetNotSatisfied` 只反映该检查。该路径没有选择 race 或计算随机效果。`EquipCfg`/`EquipCfg2` 中星 5 装备均配置到 60 级、5 段突破；四类 `EquipExpCfg` 阈值表也均覆盖到 60。因此 41–60 的经验目标和多段突破成本可以按现有确定配置重建。当前客户端规则模块仅把 40 级作为 race 检查分界，不再将其作为全局等级上限。此扩展由静态 trace/config 推导，官方样本仍没有 13058 正 `break_times` 或 `target_level>40` 的成功请求。

## 状态和账本兼容

typed intent 结构与 wire 字段均未更改。旧 `equip_exp` 成功请求和 `equip_one_key` `break_times=0` 精确材料请求仍按原始所选经验扣材料/金币，并得到相同装备经验；旧一键请求不触发突破或退款。新的普通强化溢出返还通过 `Projector.apply` 的本地候选余额与来源副本完成：先核验并扣除成本，再检查退款 item 对应 provider 存在、来源不冲突、余额不超过 uint32；所有检查通过后才提交装备、英雄、库存和来源变更。退款以 `[{"id","num"}]` 形式返回给既有 ledger 投影调用方。

请求中的零数量经验材料继续保留在规范化 request，但不会成为 ledger `items`、扣款或退款来源。非空 `equip_list` 仍拒绝。未操作的未知旧 prefab 行仍原样保留。

## 未覆盖范围

- 官方样本没有 13058 正 `break_times`、`target_level>40` 或经验溢出成功请求；完成原生验收仍需一条正突破的一键成功请求、一条 41 级以上的一键成功请求及一条普通 13014 溢出请求，连同 ACK、完整材料库存通知和操作后的 13009 状态。
- 材料返还按客户端配置的三个面额向下取整，不能将小于 50 XP 的剩余部分折算成其它资源。
