# 教学静态目录数据契约（2026-11-17，root trace 复核后）

## 范围与 API

`v5_server.business.h09_teaching_data` 是内存中的有限配置目录，不运行时读取 QA/客户端/文件/时钟/账户或存档，不执行 Lua，也不接入业务路由、Task、schema、progression 或发奖。公开 getter 只返回深拷贝；未知整数 ID 返回 `None`，非精确 `int`（包括 `bool`）抛 `TypeError`。

- `get_stage(id)`：96 个原生 stage 的完整配置，包括原始 native 行、dest、numeric teaching family type、template、逐方法绑定结果、章节成员、NPC 引用、DropCfg 和原始 reward 行。
- `get_stage_npcs(id)` / `get_stage_player(id, slot)`：按有效 `hero_list` 槽位解析完整 trial player。
- `get_npc(standard_system_id)`：84 个 HeroStandardSystemCfg、对应 84 个 HeroCfg、504 个主动 HeroSkillCfg 行、hero/weapon level XP 行和配置来源。
- `get_chapter(402|403)` / `get_chapter_client(402)`、`get_drop(id)`、`get_trial_level(60|80)`、`get_stage_id_for_hero(id)`、`get_source_pins()`、`get_catalog()`：有限目录读取。

## 原生 stage 字段与模板 API

`stage.type` 保存教学 family type（base=12、hero=13）。它与模板方法 `GetType` 返回的 enum symbol 分开。`stage.dest` 与 `GetDest` / `GetStageId` 都取构造对象的 `self.id`。`stage.level` 保留 native `monster_level`；模板 API 中 `GetAILevel` 取 `cfg.ai_level`，`GetEnemyLevel` 取 `cfg.monster_level`。`GetMap` 返回 `cfg.map` 以及额外的 `false` 返回值。

根因是 LuaJIT 的 FNEW 在 TSETS 之前把函数放入寄存器。绑定以同寄存器的 FNEW→TSETS→`child_prototype_index` 为准；不能把方法名配给后一个方法的 FNEW。对 base / hero teaching template，固定 trace 中 parent prototype 9 的绑定为：

| 方法 | FNEW pc | TSETS pc | 寄存器 | child | 方法体 |
| --- | ---: | ---: | ---: | ---: | --- |
| GetDest | 8 | 9 | r1 | 2 | `self.id` |
| GetStageId | 10 | 11 | r1 | 3 | `self.id` |
| GetType | 12 | 13 | r1 | 4 | 对应 `STAGE_TYPE_BASE_TEACHING` / `STAGE_TYPE_HERO_TEACHING` enum |
| GetMap | 14 | 15 | r1 | 5 | `cfg.map`，并返回 `false` |
| GetAILevel | 16 | 17 | r1 | 6 | `cfg.ai_level` |
| GetEnemyLevel | 18 | 19 | r1 | 7 | `cfg.monster_level` |

trace 来源分别为 `capture-4/BattleBaseTeachStageTemplate.lua.traces.json` 与 `capture-4/BattleHeroTeachStageTemplate.lua.traces.json`。两者的 parent prototype 9 pc 2 都引用 `BattleBaseStageTemplate`；它们没有声明自己的 `GetCost`，所以静态继承关系指向 base template。这个关系来自模板原型引用，不代表已观察到运行时调用方。

## cost 语义的修正

native teaching stage 行没有 `cost` 字段，模块仍将每关 `cost` 保持为 `None`，状态为 `native-field-absent`。这与已证实的父模板 getter 返回值分开：

- `capture-4/BattleBaseStageTemplate.lua.traces.json` 的 parent prototype 59：pc 49 的 FNEW 与 pc 50 的 TSETS `GetCost` 都使用 r1，`child_prototype_index=23`。child 23 的方法体是 `KSHORT 0` / `RET1`，所以继承的 `GetCost()` 静态返回 0。
- 同一个 parent 的 pc 51 FNEW 与 pc 52 的 TSETS `GetAttributeFactor` 都使用 r1，绑定 child 24。该方法体读取 `attribute_factor` 并构造 Vector3；它不是 `GetCost`。
- trace 明确支持两个各自的方法名绑定：`GetCost → child 23`，`GetAttributeFactor → child 24`。没有把 `GetCost` 映射到 `attribute_factor` 的绑定证据；两者的相邻位置不能作为这种映射的证据。静态 trace 也没有建立任何业务侧运行时调用点或经济扣除路径。
- 每条 stage 同时保存 `cost=None`（native 字段缺失）和 `template_getters.GetCost.value=0`（继承模板方法结果）。前者不被后者覆盖，也不据此建立体力/货币扣除规则。

先前生成的契约把 pc 51 / child 24 错配给 `GetCost`，并由此误称 cost 语义未绑定。现已按原始 trace 更正。原始 `teaching-catalog-evidence.json`、capture 与 manifest 未修改，仍以 SHA pin 固定；其 `templates_default_zero` 摘要不是方法绑定表。根复核说明与独立绑定 JSON 固定在来源 pin 中，原始 evidence 保留为此前的静态工件。

## 来源与 pin

固定 bundle：

`D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys`

SHA-256：`d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。`capture-4/manifest.json` 为 37/37 assets，`lua_executed=false`、`client_started=false`。catalog 固定 88 个路径 SHA，包括 37 个 `.lua.bytes`、manifest 提供的 36 个 trace、原始 evidence/manifest、抽取和惰性解析工具、frozen upstream 数据以及 root method review / binding JSON。`get_source_pins()` 返回全部映射；测试逐文件验证哈希。

- 原始 `teaching-catalog-evidence.json` SHA-256：`234cf057908b1bd70ff09cf3e85f5997650fac4fbdb78ec5cc22288fed6a6b89`
- root review：`32393b2ff685ad58dfb88357083fac980253ad0d9ae1ec130f484d3a5237791b`
- root method bindings JSON：`3292e241484ab4043e5bfafd3c8a006e5d4042b226d7ce73b4c5d63ddc81717f`
- catalog `DATA_SHA256`：`fa21fe2629c300ad429979c5a2d69a3f59b38c3d3b2c7228a68a4dc1624d133c`

数据由固定 capture 的惰性静态表读取构建；测试使用 `tools/research/current_config_tables.py` 的 `read_constant_return` / `plain` 重新读取原生常量表，不执行 Lua。

## 已保留的其他边界

- 84 个 hero stage、12 个 base stage、103 个有效 `hero_list` 引用、84 个唯一 NPC / owner、504 个主动技能行。
- 11 个 base stage 属于 ChapterCfg 402，84 个 hero stage 属于 403；6020304 在 type-12 base 配置表中，但缺席 pinned native ChapterCfg 的所有 section，`drop_lib_id=0`，不参与 `c405[402]` 成员计数。
- ChapterCfg 402/403 的 level 都是 1；ChapterClientCfg 402 的 UI 解锁 level 是 5。
- DropCfg 250001/250002 的完整行及各 stage 原始奖励行被保留。NPC native hero level 80 / weapon level 60 分别关联 level 80 / 60 XP 数据。84 个教学 NPC 的七个装备引用字段为空；avoid 技能配置行缺失时不补造。
- native NPC 117001 的 `skill_lv=25` 与既有 h08 路线的逐技能 `[35,35,35,35,35,1]` 差异继续保留；旧路线未修改。

## 验证

```powershell
& 'qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_teaching_data -v
```

回归包含完整目录与交叉关系、固定来源 pin、方法注册寄存器与 child body、native cost 缺失与继承 getter 零值区分、严格 ID、深拷贝及 JSON 序列化。
