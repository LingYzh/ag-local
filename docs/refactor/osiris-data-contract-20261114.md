# Osiris static data contract — 2026-11-14

## Purpose and boundary

The module v5_server/business/h09_osiris_data.py is a self-contained, in-memory catalog for the frozen Osiris tactical-study contract and selected current configuration rows. Importing it reads no QA files, database, account state, or service. Its public getters enforce strict integer arguments and return deep copies.

The frozen contract is the exact qa/upstream-20261109/v5_server/osiris_contract.json file, pinned by SHA-256 c9a6a62cd0f2c70a49316ecc646cc6f73663441f1ea8cd1b483e34706f0572bd. The JSON shape and historical values are retained unchanged, including limited task ids, native record names, source hashes, and scoring.kind.

## Current native row closure

The static extraction used bundle D:/ag-local-lab/clients/5.3.1-307-321/AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys, SHA-256 d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019. The extraction manifest records lua_executed=false and client_started=false.

The catalog includes full current rows keyed by integer identity:

- NATIVE_STAGES: 24 rows keyed by stage_id; the frozen projection matches all 18 normal and 6 rank-sandbox stages.
- NATIVE_CHAPTERS: 7 full rows keyed by chapter id.
- NATIVE_HEROES: 16 full rows keyed by charactor_id.

The frozen stage, chapter, and hero projections have no differences from these current rows. The three local activity_generality GameSetting values also match the frozen numeric values 800000, 120000, and 5. The frozen scoring.kind remains private_time_bonus_v1; this static local scoring configuration is not evidence of official server scoring behavior.

## Tasks, activities, and rewards

TASKS contains 29 complete AssignmentCfg rows:

- 25 frozen limited ids, including 150395, 150396, and 40108001 even though some rows point to activity ids outside the four limited activity ids.
- 4 current resident rows: 60505–60508, each condition 340001 and activity_id=0, referencing an Osiris stage.

The full current AssignmentCfg has 23 rows with conditions 340001–340009: 11 with condition 340001, 6 with 340002, none with 340003, and one each with 340004–340009. Nineteen are already in the frozen limited set; the remaining four are the resident rows above. The condition 340004–340009 mapping to native records 93–98 is preserved exactly as frozen.

ACTIVITY_ROWS contains the six-row family slice {331001, 323801, 330043, 330044, 330045, 330046}. The full parent row 331001 is retained, including its cross-activity child list, but that list is not recursively expanded. The Osiris branch is retained exactly: 323801 lists 330043, and 330043 lists 330044–330046; those limited leaves have no additional children.

POINT_REWARDS contains all 18 current rows for activity 323801. Each row retains the native reward_item_list field; the catalog does not invent a rewards alias.

## Trial data

TRIAL_DATA contains the 16 referenced current standard rows and current hero rows, the level rows needed at levels 60 and 80, and the referenced equipment closure:

- 30 equipment rows, with 24 resolved through EquipCfg and 6 through the same-bundle EquipCfg2.
- 9 equipment pools, 9 referenced suit rows, and 9 referenced equipment-effect rows.
- The complete EquipExpCfg row for equipment level 60.

The EquipCfg table was parsed statically with the same 1,000,000 table-entry VM budget used by the Skuld catalog generator. It was expanded without executing Lua or truncating the table. The trial builder test creates temporary trial_hero dictionaries and encodes all 16 against the fixed sc_54003 codec schema; it does not persist trial heroes.

## Native record evidence limitation

The frozen contract records 93–100 are preserved exactly. The locally trusted archive/enemy_illustration_20261023/native_config.bytes file is absent, so those native record rows were not revalidated against local raw bytes. The original hash remains in CONTRACT.sources; it is deliberately not added to SOURCE_PINS as if the raw file were available.

## ItemCfg coverage report

The same-bundle current ItemCfg snapshot contains all 12 item ids referenced by these task and point-reward rows. Their (type, sub_type) counts are:

- (1, 0): 3
- (4, 402): 1
- (6, 601): 2
- (6, 603), (6, 606), (6, 613), and (6, 624): 1 each
- (12, 1201): 1
- (22, 0): 1

Every used type value is already listed by h08_item_grant_rules.SUPPORTED_TYPES; no new type value was found. This check is report-only and does not modify the grant catalog.

## Integrity and verification

SOURCE_PINS hashes each locally available input used for this catalog. BUNDLE_EVIDENCE records the fixed client bundle path and hash. DATA_SHA256 is the canonical JSON SHA-256 of CONTRACT, all native row maps, TASKS, ACTIVITY_ROWS, POINT_REWARDS, and TRIAL_DATA. The test compares every included native row directly with its inert raw-table source, verifies these hashes and getters, and checks all 16 temporary trial heroes with the fixed codec.

## Repeated point-provider isolation

`h09_osiris_seed.py` selects only activity 323801 from the finite captured
60201 records. It rejects duplicate Osiris rows, retains an absent row as
unknown, and returns a detached canonical reward list. It never merges or
replaces Ash's activity 3639701. Server-only seed metadata uses key -71;
it is separate from the future receipt context and is not a wire field.
Four isolation tests and the ten catalog tests passed together in 5.262 seconds.
The runtime integration registers eight Osiris modules in the 269-module
candidate. The real legacy formal seed contains `68171: {}` and
an Osiris 60201 with only `activity_id` and `point: 0`. These are valid omitted
empty repeated fields. The selector now fills only the known `pass_stages`,
`pass_chapters`, and `reward_list` empty defaults before the canonical reducer
validation. An absent provider remains `None`; unknown fields, missing required
point/activity fields, and malformed lists still fail. A dedicated regression
keeps this present-empty snapshot distinct from unknown history.
