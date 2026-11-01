# 钥从与权钥契约（2026-10-21）

本页整理官方 H08 采样中钥从和权钥操作的 wire 请求、客户端成功回调与可重放存档状态。服务端只接受可从绑定账号及固定客户端规则重新计算的意图；不把捕获到的 hero/UID 清单当作全局白名单。

## 证据边界

官方样本 `station-equipment-analysis-v1` 的 decoded 数据 SHA-256 为 `a4f48be8b89230a86c29a034fdb531021daef0ce67046d28349654d3950b0e93`；PCAP SHA-256 为 `2f0939908c869ad3691d4a361c9bdf3300fd254115b47308e3dd8c3312644550`；schema SHA-256 为 `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`。提取 manifest 绑定当前 bundle SHA-256 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`，并标记 `lua_executed=false`、`client_started=false`。规则模块 `h07_servants_rules.py` 的 `RULES_SHA256` 为 `2b3e1ffa87966809117ec5f23d6acfce580c5707a8a88fadd6378c889c8bf359`。

操作帧数为 46020/46021 两组、46014/46015 四组、46012/46013 三组和 46034/46035 一组。所有 ACK 的 `result` 都是 0。样本只包含一个账号和这些成功操作；未捕获拒绝路径，因此不把未观察到的规则标成失败样本。

## 钥从装备和锁定

| 命令 | 精确请求 | 成功后的客户端状态 | 样本观察 |
| --- | --- | --- | --- |
| 46020 / 46021 | `{hero_id, servant_id}` | HeroAction.ServantReplace 改 14009 中目标英雄的 `hero_base_info.weapon.servant_uid`。若该钥从原先装备在另一名英雄身上，先解除原装备，再装备到目标。 | hero 1156 先装 uid 1290，随后恢复 uid 1304；两次 ACK 都为 0。无钥从消耗或金币变化。 |
| 46014 / 46015 | `{uid, is_lock}`，`is_lock` 为 0 或 1 | WeaponServantData.ServantLock 改 46011 `servant_list[].is_locked`。 | uid 1304 与 1290 各执行锁定和解锁，四次 ACK 都为 0。 |

捕获数据只出现初始化 14009（ordinal 33）和 46011（ordinal 75），没有操作后的 14007、14009 或 46011 服务端状态推送。因而装备和锁定的本地可见变化来自 ACK 成功回调；本地存档重放分别投影 14009 和 46011。重复装备同一 UID 或重复设置相同锁定值时，投影状态不变，RPC 层可返回成功而不新增 ledger 行。

当前客户端 `ServantTools.GetServantList` 从 `HeroCfg[hero_id].race` 取得英雄派系，并对照 `WeaponServantCfg[servant.id].race` 枚举可选钥从；`IsSleepServant`（proto 6）读取钥从 `type`。对应固定表 SHA 分别为 `HeroCfg.lua=a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f`、`WeaponServantCfg.lua=9d2ed512ed7d18939dc107d5a17069711c562eeb50622789f9e1f0a1c4e9b9fa`，列表逻辑来自 `ServantTools.lua` trace `6d508faf659bf315775071dfdd9a9c659179e301269f08bd3747189b00e731eb`。实现只允许派系相同且非 type 3 的已持有钥从；配置 type 3 按沉眠钥从处理并排除穿戴，当前也不开放其超越路径。专属关联目前用于识别专属成本和角色推荐，未观察到它作为硬性穿戴拒绝条件，因此不额外限制同派系英雄。没有 `servant_id=0` 的成功卸下样本，所以 46020 的 `servant_id` 必须为正数。

`allowed_targets(values)` 依据当前 46011 与 14009 内容动态产生候选 UID/hero：锁定目标是当前 provider UID，穿戴目标是已解锁且有同派系非沉眠钥从可用的英雄，超越目标仅含当前支持成本的 UID；它不固定样本 hero 1156 或所列 UID。两个 fixture 任一缺失时返回 `{}`。provider 的旧快照行仅要求为字典且 UID 正且唯一；未知配置、阶段值或缺少锁定字段的非目标行原样保留，具体操作再验证目标行。投影器延迟到实际事务才严格验证 provider。

## 钥从超越（46012）

请求 schema 为 `refined_type:uint32`、`uid:uint64` 和可选 `cost_uid:uint64`。样本三次请求如下：

| ordinal | 请求 | ACK 前库存变化 | 客户端成功回调 |
| --- | --- | --- | --- |
| 110 / 325 | `refined_type=0, uid=1669, cost_uid=585` | 金币减少 1,000；`weapon_list` 将 uid 585、id 2350001 置为数量 0。 | `WeaponServantData.ServantPromote(uid, cost_uid)` 更新阶段并移除材料 UID。 |
| 111 / 329 | `refined_type=0, uid=1669, cost_uid=586` | 金币减少 2,000；`weapon_list` 将 uid 586、id 2350001 置为数量 0。 | 同上。 |
| 117 / 337 | `refined_type=1, uid=1309`，wire 上省略 `cost_uid` | 金币减少 2,000；41201 从 118 减少到 88。 | `WeaponServantData.ServantPromote(uid, nil)` 更新阶段，不移除材料 UID。 |

初始 46011 中 uid 1669、585、586 都是 id 2350001、stage 1；uid 1309 是 id 2550010、stage 1。`WeaponServantCfg[2550010]` 是五星，effect 102001；`WeaponEffectCfg[102001].spec_char` 指向 hero 1020。客户端 `GetServantSpecHero` 因而为该钥从选择专属成本，`weapon_promote_cost_exclusive` 为 41201×30。`ServantTools` 的非专属成本 helper 按当前阶段从 `weapon_promote_cost` 取材，静态表仅有阶段 1、2 的 41201×1、41201×10；`weapon_servant_gold_cost` 按星级和当前阶段取金，`weapon_promote_max` 是四次突破，状态阶段从 1 开始，因此最高阶段为 5。

实现范围：46012 的 `refined_type=1` 不接受 `cost_uid`。专属钥从按配置扣 41201×30；非专属钥从仅在静态成本表覆盖的阶段 1、2 扣对应普通材料；金币按星级/阶段扣除。阶段已满、成本未配置、材料不足或余额来源不符时整笔拒绝。`allowed_targets` 只列出当前持有且该路径有配置成本的 UID。

`refined_type=0` 的成功抓包已证明副本 UID 会被消耗，并观察到同一 UID 物品的样例；但当前证据还没有充分界定所有目标与 donor UID 的兼容关系。因此本地 ledger/RPC 实现暂拒绝 type 0，不把单次样例扩大成同 ID 白名单或任意 donor 规则。实现前还需恢复客户端选材 view 的过滤条件，尤其是 donor 的星级/类型关系及已装备、锁定、目标自身的排除条件。wire 仍注册 46012，精确拒绝未支持请求并返回业务失败。

`cost_uid` 是依 `refined_type` 约束的 wire 可选字段：type 0 样例要求其存在；当前支持的 type 1 要求其省略。持久化的 `servant_refine` intent 保留精确规范 request，不将成本或奖励写入 intent；成本由静态规则和重放时的 46011 阶段重新计算。

## 权钥一键升级（46034）

捕获请求为 `hero_id=1012`、`target_level=35`、`breakthrough_times=1`、`material_list=[{id:40202,num:50}]`，省略 `servant_list`；ACK 46035 的 `result=0`，没有 `mat_list`。`WeaponAction` 成功回调按当前权钥状态调用 WeaponStr/WeaponBreak 更新 14009；本样本证明 `breakthrough_times` 是本次要执行的增量次数。普通材料不足、请求材料列表为空/重复、非空 `servant_list`、目标或突破次数与当前状态不符时拒绝。超额经验按现有 WEAPON_EXP 材料面额策略返还，消耗与返还在一个投影中原子计算。

46034 规则仍由 `h07_character_growth.py` / `h07_character_growth_rules.py` 实现；钥从 provider 规则在 `h07_servants.py` / `h07_servants_rules.py`。共同的 `h07_gear_rpc.py` 负责 RPC 解码、存档提交与库存/钥从通知；装备 provider 由独立模块提供。
