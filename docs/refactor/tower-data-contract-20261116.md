# Tower fixed-client catalog

This is static candidate data, not an implemented or native-accepted battle
route. `h09_tower_data.py` contains all20 native Tower areas,200 native stages,
the exact frozen APC stage graph, deterministic first-clear drop rows and all16
referenced reward identities. Runtime getters use only in-memory constants and
return detached values; boolean/string/float IDs are rejected. Unknown integer
IDs remain absent. No progress, inventory or claims are created.

Data SHA256:1bcee9332a6de0898028a8a48ccd6122e76b9aca34ce16ef3ae2556152909572.
Native bundle:d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019.
Every native source file is hash-pinned; tests verify its existing extraction
manifest's bundle, asset hash and no-Lua/no-client-execution flags. The frozen
APC inputs are qa/upstream-20261109/v5_server/{new_player_cfg.json,
new_player_service.py,drop_cfg.json}; no mutable installed upstream is used.
The generator is qa/resume-20261116/generate_tower_catalog.py and refuses to
replace an existing generated module.

Native ChapterCfg.section_id_list gives the exact ten stages per area;
BattleTowerStageCfg supplies maps/levels/drop libraries. All25 modern condition442
area/stage pairs are verified against these actual lists. The earlier audit
omitted section_id_list in its projection; the native field is present. The
frozen APC graph confirms the same membership and per-area sequential previous
stage links. Its StageAvailabilitySnapshot forbids replay of completed Tower
stages. These are explicit local-compatibility references; a future engine must
preserve captured prefix frontiers and avoid inferring clears in other areas.

All200 drop libraries have only100-percent base items, no random or weighted
drops. The catalog does not grant them. Rewards include one real hero identity,
five-star equipment and a servant, so the future bridge must use the original
hero/equipment/servant grant and permanent dedupe paths. Three known equipment
prefabs510005/520005/530005 are not in the current narrowed ItemGrant item map;
the original equipment prefab catalog already knows them. Do not misclassify
them as currency or silently omit them.

Focused tests cover exact native/frozen200-stage rows, all20 memberships,
all25 modern task pairs, source pins, deterministic drop aggregation and
strict detached getters. No SQL, service, game or formal save is used here.
