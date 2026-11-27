# 教学 NPC player fixture 契约（2026-11-17）

## 范围

`v5_server.business.h09_teaching_player` 是纯 player fixture 层。它只根据已固定的 `h09_teaching_data` 构造临时战斗卡片或 `p54_pb.sc_54003` 响应体；不注册运行时路由，不读 QA/客户端/文件/存档，不写数据库，不授权关卡，不永久拥有 NPC，也不连接 Task、progression、schema 或发奖。

目录来源固定为教学静态目录 `DATA_SHA256=fa21fe2629c300ad429979c5a2d69a3f59b38c3d3b2c7228a68a4dc1624d133c`。模块在导入时只比较内存常量，不做文件读取。

## API

- `native_cards(stage_id)`：返回该目录 stage 的 detached NPC battle-card 列表，按 native `hero_list` 的真实 1-based slot 顺序。支持完整 96-stage 配置目录，包括可以构造卡片但不属于 ChapterCfg section 的 `6020304`。未知整数 ID 返回 `None`；bool/非精确整数沿用 data getter 的 `TypeError`。此函数只构造数据，不构成 entry 授权。
- `build_player(values, common, player_id, channel, server)`：只接受 ChapterCfg 402/403 section 的 95 个真实成员（11 base + 84 hero）。所有其他目录行都拒绝，特别是 `6020304`。普通新 entry 返回 `p54_pb.sc_54003` body；未知 stage、非成员、common 不匹配或身份/等级非法时抛 `TeachingPlayerError`。Legacy 4031170 由既有 builder 校验，错误类型仍是其 `BattlePlayerError`。

## NPC 卡片来源

每个 NPC 从对应 stage 的真实 `npc_refs` 按 slot 排序，并用 `standard_system_id` 查目录 NPC。临时卡直接委派 `h08_chapter19_map.trial_hero(standard_id, normalized_data)`：

- `normalized_data.standard[str(standard_id)]` 是完整的 native `HeroStandardSystemCfg` 行；`heroes[str(hero_id)]` 使用对应 `HeroCfg`；`levels[str(hero_lv)]` / `levels[str(weapon_level)]` 分别使用目录关联的 XP 行。
- 84 个 teaching NPC 的七类装备/刻印引用全空。适配数据把 equipment、pool 和 equip-XP 查表设为空映射，任何意外的非空装备引用都会 fail closed；不会补造装备、pool、技能或 ownership。
- 卡片技能 ID 来自 native `HeroCfg.skills`；保留 native `skill_lv`，并按 native `HeroCfg.avoid` 将 avoid skill 置 level 1。临时卡固定 `hero_type=2`；`trial_hero` 的兼容默认 `dorm_level=0`、`main_damage_type=0`。
- NPC owner `hero_id` 仅作配置关联；entry `common.hero_list[].hero_id` 和响应卡 `hero_base_info.id` 都使用 `standard_system_id`，`hero_type=2`、`owner_id=0`。不读取玩家拥有英雄代替 NPC。
- `native_cards(4031170)` 按当前 native `skill_lv=25` 构造展示卡片；实际 legacy entry 不使用这张通用卡，而委派既有 `h08_battle_player.build_hero_trial_player`，保留旧 captured `[35,35,35,35,35,1]`、`battle_using_skin=0`、`main_damage_type=4`。

## Entry 校验与返回

对非 legacy entry：

- `common` 只接受 `dest,type,activity_id,battle_times,index,battle_vs,cooperate_unique_skill_id,cooperate_unique_skill_level,hero_list,mimir_info,opts`。除 `opts` 外均须提供，拒绝未知字段或其他缺项。固定 `p54_pb.enter_battle_common_info` schema 将 `opts` 定义为 repeated；空数组没有 wire entry，所以 Codec 解码结果允许省略该 key。
- `dest` 必须是已收录且实际属于 ChapterCfg 402/403 的 ID；`type` 必须与 native kind 相符（base=12，hero=13）。固定项为 `activity_id=0,battle_times=1,index=0,battle_vs=305`。
- `hero_list` 必须逐项等于 stage 的真实 slot 顺序：`{hero_id: standard_system_id, hero_type: 2, owner_id: 0}`。拒绝 owner 归属、owner hero ID、重复/缺项/额外项、错序和 bool。
- `cooperate_unique_skill_id` 来自 native `combo_skill_id`，native 缺字段时取 0；`cooperate_unique_skill_level=1` 是此本地兼容规则。4020007 的 native combo 为 2，其余按 native 值。Mimir 必须是 `[{mimir_id: 0, hero_id: 0}]`；`opts` 缺省或显式为空数组都接受，非空或坏类型拒绝。
- `player_id` 是严格 uint64 且大于 0；`channel` / `server` 是严格 uint32（允许 0）。新 entry 使用 `values[12009].user_level`，范围为 ChapterClientCfg 402 UI 解锁 level 5 至本层固定上限 100，含边界；bool 不作为整数接受。
- 响应顶层为 `player_info`，包含请求身份、channel/server/user level 和上述临时卡片。输入不被修改；每次调用返回独立对象。

Legacy 4031170 在 stage membership 确认后直接把原始 `values/common/player_id/channel/server` 委派给旧 builder，不先套用新 entry 的 5–100 门槛，不重写捕获卡片。旧 builder 自有校验和输出保持原样。

## 证据边界与验证

这是固定配置驱动的离线 player fixture，不是自然 SQL、客户端实战或玩法接线证据。测试以 `_common` 构造 `p54_pb.cs_54030` 请求，经固定 schema Codec 编码再解码；空 repeated `opts` 因而缺席，再将请求传给 builder。95 个有效成员都完成请求往返及 `p54_pb.sc_54003` 响应往返。这是纯 Codec synthetic 证据，不是 native 证据，也不证明卡片在真实战斗中可用或产生关卡清除、章节计数及奖励。

目录中的 `BattleBaseStageTemplate.GetCost` 静态绑定到 child 23，方法体 `KSHORT 0; RET1` 返回 0；每条 stage 的 raw `cost` 字段仍为 `None`。两种证据分别记录，不把模板 getter 结果写成 stage 原始字段或消费规则。

测试使用固定解释器：

```powershell
& 'qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_teaching_player tests.network.test_h09_teaching_data -v
```

覆盖全 96 stage / 103 引用 / 84 NPC 闭包、配置字段来源和空装备、95 个有效成员的固定 schema 请求及响应 Codec 往返、6020304 静态构造与 entry 拒绝、strict ID/type/team/order/combo/Mimir/opts/等级/bool 检查、调用者深拷贝，以及 legacy 输出与旧 builder 的对象和编码字节一致性。纯 Codec synthetic 结果单独记录在 `qa/resume-20261117/teaching-player-codec-evidence.json`。
