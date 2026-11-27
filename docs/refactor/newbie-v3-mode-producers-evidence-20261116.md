# Newbie v3 mode producer evidence — 2026-11-16

This is a bounded, read-only audit of Tower, Core Verification, hero/base teaching, and seizure evidence for modern Newbie v3 task conditions. The machine-readable evidence is in `qa/resume-20261116/newbie-mode-producers-evidence-20261116.json`.

Native LuaJIT assets were parsed as inert bytecode only. The Tower/Core/teaching capture and the later seizure/ChapterCfg capture both pin to source bundle SHA-256 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`; both manifests say `lua_executed=false` and `client_started=false`.

## Route inventory

| Modern condition | Native fact needed | APC 503 evidence | Current local route at final review |
| --- | --- | --- | --- |
| `c440` | A successful Tower clear; task parameter `[0]`; thresholds 1 and 3 | `sc_41001.info_list` is a saved Tower progress query. The generic APC c405 listener is restricted to regular stages or stage IDs 100000–199999. No Tower clear task event was found in the bounded sources. | Missing. No local type-7 Tower battle handler or c440 event extraction. |
| `c442` | A successful clear of the exact `[area, stage]` pair; 25 first-clear rows, each need 1 | Same 41001 query supplies `area` and `stage`, but it is not an accepted-clear event. | Missing. No local type-7 Tower battle handler or c442 event extraction. |
| `c495` | Accepted Core Verification clear; resolve `difficult` from `CoreVerificationInfoCfg[dest]`; thresholds 1–8 and above | `sc_75009` reflects saved signed stages and reward/reset/affix operations. The inspected APC sources have no 75015 handler or modern c495 battle event. | Missing. No local type-67 handler, 750xx business route, or c495 event extraction. |
| `c406` | A successful teaching clear for a distinct hero owner; thresholds 2 and 6 | `TeachService` persists a teaching clear and emits `TEACH_STAGE_CLEAR` with hero owner. The old APC c406 listener is a monster-kill race counter. | Missing as a general route. Existing `h08_hero_trial.py` only covers hero 1170 / stage 4031170 and has `NO_TASK_EFFECT=True`. |
| `c405 [402]` | Successful base teaching clear; need 5 across the base-teaching stage family | `TeachService` supports type 12 and returns refreshed 47001 state. The generic c405 listener does not match teaching IDs or type 12. | Missing. No local base-teaching type-12 route or c405[402] fact. |
| `c405 [205]` | One successful seizure clear in chapter 205; each accepted entry is one battle | APC static catalog assigns the 26 type-53 stages to chapter 205. Old generic APC c405 logic does not include these 3070xxx IDs. | Now wired in the shared branch: the TaskProjector consumes an accepted, battle-id-keyed seizure Role transaction and increments only outcome 1. Failure outcome 3 remains score-only. |

The previous audit’s association of Tower task targets in the 4010xxx range with local Mythic normal stages in the 3026xxx/3027xxx range is incorrect. Native Tower returns type 7 and uses stage IDs 4010001–4010200. Local Mythic normal enters type 11 and uses stage IDs 3026001–3026013 or 3027001–3027039. The native stage families and type IDs are disjoint.

## Exact modern task rows

The rows below are selected from the static `_CATALOG_JSON` in `h09_newbie_task_data.py`, restricted to modern types 10 and 603–606. The evidence JSON stores every row’s exact description, phase, source, need, parameter, and reward.

| Condition | Task rows and thresholds | Task rewards (item ID × quantity) |
| --- | --- | --- |
| `c440` | 160169 need 1; 160170 need 3; both `[0]`, any Tower stage | Both `(1×50, 40501×10, 2×1000)` |
| `c442` | 25 rows, each need 1: `[4010101,4010010]`, `[4010103,4010030]`; areas 4010104–4010109 each have two targets (stages 4010035/40, 45/50, 55/60, 65/70, 75/80, 85/90); areas 4010110–4010120 target stages 4010100, 4010110, …, 4010200 | 160171: `(1×50, 40101×10, 2×1000)`; 160196: `(1×50, 40502×20, 2×1000)`; 172116–172127: `(1×10, 40203×1, 2×500)`; 172177–172182 and 172253–172257: `(1×10, 40203×2, 2×500)` |
| `c495` | 172206–172207 and 172289–172294; parameters `[1]`–`[8]`; each need 1, described as α difficulty N or above | Difficulties 1–2: `(1×10, 40301×100, 2×500)`; 3–4: `(1×10, 41302×4, 2×500)`; 5–8: `(1×10, 41303×1, 2×500)` |
| `c406` | 160160 need 2 and 160225 need 6, both `[0]`; descriptions say distinct modifier-character teachings | 160160: `(1×50, 22002×16, 2×1000)`; 160225: `(1×50, 41101×1, 2×1000)` |
| `c405 [402]` | 160173 need 5 base-teaching clears | `(1×50, 40411×12, 2×1000)` |
| `c405 [205]` | 172143 need 1; 172144 need 7; 172201 need 15; 172202 need 30; 172287 need 50; 172288 need 100 | 172143–172144: `(1×10, 40803×3, 2×500)`; 172201–172202: `(1×10, 40301×100, 2×500)`; 172287: `(1×10, 41301×12, 2×500)`; 172288: `(1×10, 41302×4, 2×500)` |

The exact c442 parameter pairs are also in `qa/resume-20261116/newbie-mode-producers-evidence-20261116.json`. The list has 25 pairs, all present as IDs in native `BattleTowerStageCfg.lua`; a sample stage 4010010 uses map 4010010, drop library 4010010, level 20, and monster level 25. Native `ChapterCfg` rows confirm every targeted area ID is a type-7 Tower chapter and provide groups 1–20. Root's subsequent full-row check also confirms each area's `section_id_list`: all20 areas have exact ten-stage membership. This field was omitted by the initial bounded projection, not absent from the native source. Root probe: `qa/resume-20261116/probe_tower_membership.py`.

## Tower: c440 and c442

Native evidence comes from `qa/h07/newbie-core-producers-static-20261116`:

- `TowerAction.lua` binds command 41001; `TowerData.lua` consumes `info_list` entries containing `area` and `stage`.
- `BattleTowerStageCfg.lua` has 200 rows, IDs 4010001–4010200. All 25 c442 stage IDs exist in it.
- `BattleTowerStageTemplate.lua` constructs from `id`, loads `BattleTowerStageCfg[id]`, returns `id` for both `GetDest` and `GetStageId`, and returns `BattleConst.STAGE_TYPE_NEW.STAGE_TYPE_TOWER` (7).
- The captured `ChapterCfg.lua` shows Tower areas as `type=7`, with the relevant group number and exact `section_id_list`. Root checked full raw rows:4010101 contains4010001..4010010;4010102 contains4010011..4010020;4010120 contains4010191..4010200.

APC 503’s `generator.py:1774-1785` reads the saved `tower` table and returns only `sc_41001 {info_list:[{area,stage}]}`. For legacy stored values below 1000, it normalizes them with `area=4010100+a` and `stage=4010000+s`. This is a progress read route, not evidence that a battle clear increments the modern tasks. `task_listener.py:265-283` handles c405 for regular or 100000–199999 stages; Tower’s type 7 and IDs 4010xxx do not enter that branch.

There is no current local 41001 or type-7 Tower battle handler in the business package, and `h09_newbie_v3_events._EVENT_ROWS` excludes conditions 440 and 442. A future accepted fact needs a successful type-7 result plus the target stage identity; c442 also needs the native area's exact membership. The captured full `section_id_list` already supplies that direct association; no invented grouping or Mythic mapping is needed.

## Core Verification: c495

Native evidence establishes two different identities on a Core Verification battle:

- `BattleCoreVerificationTemplate.lua` stores `id` and `infoID`; `GetDest()` returns `infoID`, `GetStageId()` returns `id`, and `GetType()` returns `CORE_VERIFICATION` (67).
- `BattleCoreVerificationCfg.lua` has 32 battle-stage IDs: 3090001–3090009, 3090011–3090018, and 3091001–3091015.
- `CoreVerificationInfoCfg.lua` has 256 information rows. Each row has `id`, `cycle`, `boss_type`, `difficult`, and `stage_id`. Native ids and the 256 cycle rows in APC’s `core_verification_catalog.json` match exactly; all APC `stage_id` values exist in native `BattleCoreVerificationCfg`.
- Cycle 1 boss 1 uses info IDs 1101–1108, all mapping to stage 3090008 with difficulties 1–8. Boss 2 uses 1201–1208, all mapping to stage 3091014 with difficulties 1–8. Thus `dest` is not the map-stage ID, and the difficulty is resolved from `CoreVerificationInfoCfg[dest].difficult`.

`CoreVerificationAction.lua` binds 75009 and 75015, sends reset 75010→75011, reward claim 75006→75007, and affix selection 75012→75013. APC `generator.py:2083-2085` returns `sc_75009` from `weekly_challenge_service.get_core_verification_data`; that provider’s stage rows include only signed clears with `{id, sign, min_time, score}`. APC `operations.py:6825-6978` handles claim/reset/affix and refreshes 75009 where applicable. No 75015 APC handler or accepted battle-clear task event was found in the inspected source set.

For c495, the task row parameter is difficulty 1–8 and the description says “difficulty N and above.” An implementable event therefore needs a successful accepted type-67 clear, the `infoID` carried as `dest`, and `difficult` resolved through the matching info row. The current local tree has no Core Verification handler, 750xx route, or c495 event fact. No more static catalog extraction is needed for this mapping; the missing work is local accepted battle/result support.

## Teaching: c406 and c405 [402]

Native `BattleTeachAction.lua` binds 47001 and 47003. `BattleTeachData.lua` consumes:

- `base_stage_list`: rows `{id, clear_times}`;
- `hero_teaching_list`: rows `{hero_id, stage_list:[{id, clear_times}]}`.

`BattleHeroTeachStageCfg.lua` contains 84 stages; `teach_stage_cfg.json` contains 84 hero owners with one stage each, and the stage-ID sets match exactly. Owner 1170 maps to stage 4031170. `BattleBaseTeachStageCfg.lua` and `teach_stage_cfg.json` both contain 12 base stages: 4020001–4020011 and 6020304. Native battle types are hero teaching 13 and base teaching 12.

APC `teach_service.py:16-22` resolves stage type and owner; `:24-38` returns the provider payload; `:40-51` validates the stage/type and persists through `StageService.pass_stage` before emitting `TEACH_STAGE_CLEAR`; `:57-70` pushes refreshed sc_47003 for hero teaching or sc_47001 for base teaching. The native provider has an owner-shaped hero list, so c406’s “different characters” threshold must count distinct hero owners once after an accepted successful clear. It must not count repeated stage clears as additional owners.

The old APC `task_listener.py:514-520` uses condition 406 for monster-kill race progress. Its generic c405 branch at `:265-283` only admits regular or 100000–199999 stage clears, so it does not cover teaching. Local `h08_hero_trial.py` is a separate bounded flow for only hero 1170/stage 4031170, awards `[1×30, 2×3000]`, and declares `NO_TASK_EFFECT=True`. It does not establish general c406 coverage or base teaching. The current local event table omits condition 406 and its c405 chapter allowlist omits 402.

The next native capture, if required for independent battle-wire proof, is `BattleHeroTeachStageTemplate.lua` and `BattleBaseTeachStageTemplate.lua`; the current client data, owner map, APC acceptance event, and provider shape are already evidenced.

## Seizure: c405 [205]

The later `qa/h07/newbie-seizure-static-20261116` capture adds `BattleEquipSeizureStageCfg.lua`, `BattleEquipSeizureStageTemplate.lua`, `EquipSeizureAction.lua`, `EquipSeizureData.lua`, and `ChapterCfg.lua`, on the same bundle pin and with Lua/client execution disabled.

- Native `ChapterCfg[205]` has `type=53`. `BattleEquipSeizureStageCfg.lua` contains exactly 26 rows, 3070101–3070126; `BattleEquipSeizureStageTemplate.lua` returns `id` as both dest and stage ID and returns `EQUIP_SEIZURE` (53).
- APC’s pinned `equip_seizure_catalog.json` assigns `chapter_id=205`, `stage_type=53`, and those same 26 IDs. Each native seizure stage row itself only carries `id`, `map`, and `monster_level`, so the explicit stage-to-chapter association is from the APC catalog, corroborated by native ChapterCfg/type and the matching native stage list.
- APC `weekly_challenge_service.py:908-927` rotates through the 26 seizure IDs for the daily stage. That selection/query is not a clear event.
- The local entry at `h08_seizure_battle.py:155-165` accepts type 53, requires `dest` to equal the provider stage ID, and requires `battle_times` 1 (an omitted field defaults to 1). Settlement at `:239-265` can persist score for report outcomes 1 or 3, but only outcome 1 yields result 1 and `clear_times=1`; outcome 3 yields result 2 and `clear_times=0`.
- The shared branch now counts c405[205] through `h09_newbie_v3_events.py:333-351`. It validates the seizure transaction and the before/after projector ledger signature keyed by battle ID, then returns one increment only for outcome 1. `h07_task_rewards.py:3062-3076` consumes that before/after proof; `h08_seizure_battle.py:264-272` inserts the projected 28007 task-progress notification before the 54033 battle result. The seizure score projector still has `NO_TASK_EFFECT=True`; the separate TaskProjector owns the task fact.

The bounded seizure capture does not include the native entry-view caller that sets `battle_times`; the local server acceptance contract is exact, but a direct native client literal for that field would require `EquipSeizureView.lua` or its relevant caller plus the shared entry builder.

## Evidence files and limits

`qa/resume-20261116/newbie-mode-producers-evidence-20261116.json` records the exact selected task rows, rewards, all c442 pairs, native stage/config IDs and sampled config rows, teaching owner map, source/asset hashes, upstream APC hashes, local coverage state at final review, and targeted optional extractions.

This audit did not change runtime or source code and did not run tests. Root’s concurrent c405[205] implementation is recorded as current shared-branch evidence; Tower, Core Verification, general hero teaching, and base teaching remain unsupported in the local business routes inspected here.
