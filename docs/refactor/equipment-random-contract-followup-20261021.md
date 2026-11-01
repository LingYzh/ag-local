# 刻印赋能、重构与定向赋能契约补充（2026-10-21）

本页补齐首份[刻印装备契约](equipment-contract-20261021.md)和[后续接入记录](h08-equipment-followup.md)中赋能、重构、定向赋能的配置规则、费用及状态转移。实现位于 `h07_equipment_enchant.py`，纯配置和显式本地策略位于 `h07_equipment_enchant_rules.py`。本轮没有修改共享 `h07_equipment.py`、RPC 注册、绑定或真实存档；集成由 root 接线并验收。

## 证据边界

配置来自冻结 bundle `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`，协议 schema SHA-256 为 `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`，官方解码 capture SHA-256 为 `a4f48be8b89230a86c29a034fdb531021daef0ce67046d28349654d3950b0e93`。静态数据和 trace 的逐源哈希随 `qa/h08-equipment-followup-20261021/enchant_rule_data.json` 保存；派生规则 SHA-256 为 `219db64a3b114fd5dc603dae19befc80aa10fd05d39a33a5dc763a023d39c3f1`。提取器只解析受限 Lua 字节码和静态 trace，没有执行 Lua 或启动客户端。

官方 capture 有 50 组 `13028` 请求/ACK，ACK 均为成功。成本审计脚本按 wire 顺序连接请求和 ACK，并将该 ACK 前最后一条 `17023` 库存绝对值通知与上一个绝对值比较。20 组 `pool_id=3, lock_type=1` 均精确扣金币 2×2,500 和 `40603×5`，证明锁定费用替代普通池费用；不是叠加。未锁定 pool3 的 28 组均扣金币 2×500；其中 27 组可测得 `40603×1`，首组在 capture 中没有旧绝对值，材料差额无法测量。pool1、pool2 各一组的金币扣款是 2×500，材料首差同样缺少前值。详见 `qa/h08-equipment-followup-20261021/enchant_cost_audit.json`。

官方样本没有确定服务端随机数算法。用户已明确允许配置驱动的本地随机规则；以下随机实现是可重放的本地策略，不宣称复原官方 RNG 或精确概率分布。

## 命令与状态转移

除列出的字段外，请求不接受额外字段。所有 ACK 都有 `result`；生成赋能预览的 `13029` 另带 `enchant_preview.effect_list`，生成重构预览的 `13033` 另带 `race_preview`。候选以标准 `{id,level}` 写回 provider；随机赋能的 `id` 是技能 ID，级别来自配置候选。定向请求的裸 `id` 也是技能 ID。

| 请求 / ACK | 请求字段 | 状态和费用 |
| --- | --- | --- |
| `13028 / 13029` | `{equip_id,enchant_slot_id,pool_id,lock_type}` | 生成候选并追加到指定槽的 `preview_list`；最多五份。候选数由池配置决定。正常池收费见下表；已采到的 `lock_type=1` 必须用 pool3，保留第一个已有词条，并改收锁定费用。 |
| `13030 / 13031` | `{equip_id,enchant_slot_id,confirm,preview_index}` | `preview_index` 从 1 开始。移除该项；`confirm=true` 时将该项应用为完整 `effect_list`，`false` 时仅丢弃该项。其他预览保留，均不退款。 |
| `13032 / 13033` | `{equip_id}` | 从合法种族配置产生 `race_preview`，收费；当前种族不变。 |
| `13034 / 13035` | `{equip_id,confirm}` | `true` 要求预览有效并将其应用到 `race`；`false` 只清空 `race_preview`。两种情况都清预览，不额外收费。 |
| `13044 / 13045` | `{equip_id,enchant_slot_id}` | 清空该槽整个 `preview_list`，不影响已生效词条、不退款。 |
| `13046 / 13047` | `{equip_id,hero_id}` | 要求英雄已拥有、静态英雄种族合法且与装备现种族不同；直接改写 `race`、清除旧种族预览并收费。 |
| `13060 / 13061` | `{equip_id,enchant_slot_id,seq,id}` | 指定槽位和 1 起始序号写入技能 ID。相同 ID 增一级，不同 ID 从一级替换；超过该技能配置等级上限拒绝且不扣费。既有预览保留。 |

池配置的 33 个 pool1 行、40 个 pool2 行都各含一个效果；808 个 pool3 行各含两个效果。权重总和分别为 99,986、99,977、99,565。每次按配置行权重抽取整行，保留表内重复 ID 记录；跨候选重复允许。种子由服务端 `secrets.token_hex(16)` 生成并保存在意图，wire 不能传种子；重放通过 SHA-256 域分离抽样，避免 Python `random` 版本差异。`lock_type=1` 只从 pool3 中筛选第一位置 ID 与当前第一词条匹配的行；用户已同意的本地对称扩展 `lock_type=2` 保留第二位置。已采样验证只有 lock1；lock2 尚无 native 成功样本。

## 静态费用与限制

| 操作 | 配置费用 |
| --- | --- |
| pool1 / pool2 / pool3 普通赋能 | `2×500 + 40601×1` / `2×500 + 40602×1` / `2×500 + 40603×1` |
| 任一锁词条赋能 | `2×2500 + 40603×5`，替代正常池费用 |
| 普通种族重构 `13032` | `2×1000 + 40701×1` |
| 显析重构 `13046` | `2×10000 + 40701×20` |
| 定向赋能 `13060` | `40604×1` |

普通重构候选范围来自 `RaceEffectCfg.all` 的合法种族 ID `{1,2,3,4,5,9}`。该配置确定合法范围，不含官方概率。已拥有英雄到种族的配置映射共 122 项，显析重构直接采用目标英雄的静态种族，不抽选。

`13060` 的 40 个允许技能 ID 和每个技能等级上限取自 `EquipSkillCfg`；上限分布为等级 2 有 1 项、等级 3 有 2 项、等级 4 有 18 项、等级 6 有 12 项、等级 8 有 7 项。可用刻印槽数量及每槽开放等级按目标装备 prefab 的静态 `EquipCfg`/`EquipCfg2` 条目判断。序号不得跳过缺失槽；同一序号原地升级或替换时不清理该槽未选中的效果。装备 `is_lock` 是保护消费锁，不阻挡培养操作。

`EquipCultureView` 的页面 trace 使用 prefab 星级和当前种族控制重构入口，没有在重构可用性判断中要求装备达到某一经验等级。当前本地门槛将低于 5 星且无合法种族的装备视为不可重构；5 星及以上或已有合法种族时允许。它是对页面可见性条件的保守实现推断，native 成功样本不足以证明所有边界。显析列表只展示已解锁英雄且种族与当前装备不同；后端 additionally 校验英雄已拥有及 `HeroCfg` 种族映射。

所有操作先在 provider/英雄副本上计算候选和费用，再验证货币余额、库存来源、退款溢出等条件，最后统一提交。失败不修改 provider、英雄、余额、来源或基础 projector；`preview()` 仅重置副本 ACK，避免错误请求改动已有 projector 状态。`13052` 熔铸/继承仍不纳入此 helper：尽管能提取部分 `EquipSuitCfg`，完整 UID/prefab 转移与消费约束尚未闭合，不能据此定义安全状态转移。

## 文件与验证

`qa/h08-equipment-followup-20261021/extract_enchant_rules.py` 生成规则模块、完整脱敏配置数据及摘要；`analyze_enchant_costs.py` 从 capture 自动核对实采费用。`directional_spec.json` 保存定向操作的静态字段与页面规则。受控 Python 环境运行 `python -m unittest tests.network.test_h07_equipment_enchant -v`：11 项通过。覆盖成本替代关系、候选确认/取消、preview 清理、固定 seed 重放、定向升级/替换/满级、锁词、门槛、来源冲突和失败原子性；跨模块回归及实际副本验收由 root 执行。
