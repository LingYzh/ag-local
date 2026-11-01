# Local test mail material: Expansion Chip Dock

The current 307/321 `ItemCfg.lua` identifies the usable elemental Expansion Chip Dock materials as IDs `40302`–`40309`. All eight are type 6, subtype 603 materials; each has `use=0`, `param=[1]`, rarity 5, and source `[[520]]`. The current growth rules map each ID to provider `17009`, the normal `material_list` inventory. The pinned ItemCfg SHA-256 is `dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09`; the generated growth-rule SHA-256 is `48f7afe37107ed5c764665c51d3a36faacf65df01b1cc9961e2007aea5a27ae6`.

The IDs and configured names are:

| ID | ItemCfg name | Type / provider | Use |
| --- | --- | --- | --- |
| 40302 | 拓展芯片坞·物理 | 6 / 17009 | Attribute enhancement material |
| 40303 | 拓展芯片坞·风 | 6 / 17009 | Attribute enhancement material |
| 40304 | 拓展芯片坞·火 | 6 / 17009 | Attribute enhancement material |
| 40305 | 拓展芯片坞·冰 | 6 / 17009 | Attribute enhancement material |
| 40306 | 拓展芯片坞·水 | 6 / 17009 | Attribute enhancement material |
| 40307 | 拓展芯片坞·暗 | 6 / 17009 | Attribute enhancement material |
| 40308 | 拓展芯片坞·光 | 6 / 17009 | Attribute enhancement material |
| 40309 | 拓展芯片坞·雷 | 6 / 17009 | Attribute enhancement material |

`h07_character_growth_rules.ATTRIBUTE_UPGRADE_RULES` uses the matching elemental material for each attribute upgrade. Its target-level costs for levels 1–3 are 10, 10, and 12 units; one attribute upgraded from level 0 through level 15 costs 322 units. The current candidate recommendation is 2,000 units per material. That supports one character using five matching-element attribute slots from level 0 through level 15 (`5 × 322 = 1,610`), with 390 units remaining. The earlier 100-per-material amount was only a minimum short-test batch: three characters taking one matching attribute through levels 1–3 use 96 total, leaving four. It is no longer the current recommendation.

Do not include ID `40310`: ItemCfg describes it as a display-only representation with no practical effect, its source is empty, and it is absent from the growth rule provider map. Do not include selectable boxes `30091`–`30093`: they are type 5 usable choice boxes whose `param` lists alternative materials; direct mail delivery would bypass the client's selection/use flow.

The synthetic candidate mail is recorded at [mail-material-candidate-20261021-b.json](../../qa/h07/mail-material-candidate-20261021-b.json). It is not in the navigation catalog. Its proposed ID `900000000004` follows local-test fixture IDs `900000000001`–`900000000003`; root must still check it against the current catalog, immutable seed, and known captures before adding. If accepted, it should be added as a new fixture mail and preserve previously claimed entries. The candidate contains 2,000 of each ID `40302`–`40309` in the current `id`/`number` mail shape with `local-test-fixture` source binding. It excludes display-only ID `40310` and selectable boxes `30091`–`30093`.

Sources: `qa/h07/current-assets-20261016-d/ItemCfg.lua.bytes` (parsed inertly with `tools/research/current_config_tables.py`); `v5_server/business/h07_character_growth_rules.py` (`SOURCE_SHA256`, `ITEM_SOURCES`, and `ATTRIBUTE_UPGRADE_RULES`); `v5_server/business/h07_character_growth.py` (`_preview_hero_attribute`). No Lua was executed and no business rules, catalog, profile, or store were changed.
