# Modern v3 growth-fact contract

Date: 2026-11-16

This document records the current-stock and accepted-delta rules implemented by
`h09_newbie_v3_facts.py` and `h09_newbie_v3_events.py`. The new facts cover
conditions 109, 213, 215 and 216. Condition 209 is an accepted-operation
delta. Existing Task rows, assignments, task state and claim state are
unchanged.

## Stock facts

`stock_lower_bounds(values, user_level, own=None)` emits a Task row only when
the provider needed to establish that fact is present. A missing provider
leaves its conditions absent from the result. Returned values are capped at the
native `need`; zero is a lower bound and must never reset an already-claimed
row. The Task owner applies these values only to eligible unclaimed rows.

### Condition 213: completed hero rebuilds

Read `13009.equip_list[].race`. Count a row only when its prefab is in the
current equipment catalogue and `race` is an integer hero ID present in
`h07_equipment_enchant_rules.HERO_RACES`. Ordinary faction IDs in `RACE_IDS`
and `race_preview` do not count; the current pinned hero-ID keys and
`RACE_IDS` are disjoint. This known-prefab rule is conservative: an
unknown prefab is ignored for both equipment level and rebuild stock, even if
its `race` field resembles a hero ID.

The positive value matches the accepted 13046 `hero_race_roll` mutation, which
stores the selected hero ID in `race` and clears the preview field. This is
current ownership evidence only; it is not a historical rebuild counter.

### Condition 109: shared archive favor

The current row is Task 160205 with `additional_parameter=[0,3]` and `need=1`.
Build a set of owned archive IDs by matching each unlocked
`14009.hero_info_list[].hero_base_info.id` against
`h07_archive_texts.ARCHIVE_HERO_IDS`. Several unlocked battle forms can map to
the same archive ID, but the set contains that archive once. Then read the
shared value from `14009.archives[].{archive_id,exp}` and count an archive only
when its exact archive row is present and its `exp` meets
`MINIMUM_EXP[3-1] = 300`. The task's `need=1` means one qualifying owned
archive is sufficient. `hero.trust.level` is a separate field and cannot
establish this condition.

Both the hero list and the archives list must be present before this condition
is emitted. Missing provider/field data remains unknown. Archive IDs must be
unique, and `exp` must be a non-boolean uint32. This matches the frozen APC
condition-109 path: `achievement_service.py:L854-L867` builds an archive EXP map
only for deduplicated `owned_archive_ids`, then `L970-L992` derives favor level
from shared archive EXP and counts each owned archive once.

### Condition 215: equipped transition skills

For each unlocked hero whose ID has current transition rules, pass
`hero_base_info` and the hero ID to the original
`h08_transition._transition_rows` validator. Count the validated
`skill_list` entries across all configured slots. Each `{skill_id,
skill_level}` entry counts once. Do not add `skill_level` values or
`talent_points`. The current thresholds are 1, 3, 6 and 12 skills per hero;
12 is not a slot ID. Native `need` is the number of unlocked heroes that meet
the per-hero threshold. Locked heroes and heroes without a configured
transition table do not qualify.

This is a current snapshot of saved skill lists. The 14114 save can replace or
clear a list, so accumulated save-request counts cannot recover stock.

### Condition 216: complete astrolabe lines

For an unlocked hero with current astrolabe rules, obtain the validated node
set from `h07_astrolabe._hero_astrolabe_state`; it is the union of
`unlock_astrolabe` and `using_astrolabe` after the original validator's checks.
The `NODES` key is the node ID. Its tuple positions are: 0 owners, 1 group or
suit ID, 2 position, 3 predecessor node ID, 4 condition ID, 5 cost item ID,
and 6 cost amount. Allowed group IDs come from `HEROES[hero_id][4]`.

A group contributes one complete line only when its owner-matching nodes at
exact positions 1, 2 and 3 are all present in the validated node set. Nodes
from different groups cannot be combined into a line. Count complete groups
per hero, compare the native parameter (1 or 3) against that hero's line
count, then count qualifying heroes against native `need`.

The current static table has 89 hero entries and 765 node IDs; all 267
configured hero/group pairs have exactly positions 1, 2 and 3 with a complete
predecessor chain. Runtime counting still follows group and position values;
it does not infer a line from any arbitrary three nodes.

## Accepted delta

### Condition 209: successful servant refinement

`servant_refine_increments(transaction, before_values, after_values)` is a
read-only fact helper for the trusted caller after the original
`h07_servants.Projector.preview` has accepted a 46012 `servant_refine`. It
accepts only the original validated transaction shape and provider 46011
before/after snapshots. The request UID must match the transaction target and
identify the same configured non-sleep servant row in both snapshots. A
result is emitted only when the target stage changes by exactly one.

Both accepted `refined_type` values produce one increment. For type 0, the
configured same-ID donor must be present before and consumed after. The donor's
stage does not produce additional increments; a stage-5 donor consumed for a
single target promotion still produces one c209 delta. Current stage alone
cannot reconstruct the number of historical refinements, so this module never
uses `sum(stage - 1)` as a substitute.

The function does not preview or authorize a transaction, inspect balances,
modify providers, or keep a counter. The caller must invoke it once for the
accepted operation and apply the returned row deltas to the existing assigned
Task rows.

## Rule-hash bindings

The facts hash includes the current Task catalogue, growth/equipment rules,
the equipment enchant hero-race table, transition slot rules and validator
metadata, astrolabe node rules and validator metadata, plus the archive text
bundle/source pins, `ARCHIVE_HERO_IDS`, `MINIMUM_EXP` and stock semantics above.
The event hash includes the current Task catalogue, growth and servant rule and
validator metadata, equipment and enchant rule metadata, and accepted event
semantics, including servant refinement. Current runtime values:

- `h09_newbie_v3_facts.RULES_SHA256`:
  `178f174c9e876deffb2b10d4ff623f3415b70a013464b801aec35537c0aa9b30`
- `h09_newbie_v3_events.RULES_SHA256`:
  `1b3f3820a819440d5e056420b625002248a0be32237f78ba8f991b9c72f71ca8`
- Archive-text rules fingerprint:
  `6c3cd69f5f926f26024d1700da820e05aefa4579445d6170d9851357ae01bddc`
- Archive-text bundle:
  `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`
- Frozen APC `achievement_service.py`:
  `8dac2dfe9c35c31ea4d4c49176adc69bf0a472e9f3ea7385162c18b9f058eed5`
- Archive text source pins include `HeroRecordCfg.lua`:
  `d4dd9c9016b12bf4fc3d7f7a331305f74c6c8e543bf2b5c2d4f06e2f49eaad0c`,
  `ArchiveData.lua`:
  `64e5b99ab21f0eb609ae9836e6b95ad0912ae579ac54b07c6f9e246c217a8be7`, and
  `LvTools.lua`:
  `1acc6c0f655ba265a548bc1ba0c76805aa2cf02e6df5e40a5dd2cb3ddc5310a0`
- Task rules:
  `77f45080994336047b71149f6a5d911340a30f31e1cea69e29a2ed4bfbf57c47`
- Equipment enchant rules:
  `720259a90ec06caed08427ce37005f80189a32149844374dc2fbb860410680e2`
- Transition rules / validator:
  `bb9fb328a9305c85a461b0da513b14ffadef1f8dd8634ca64bc3de33b1988903` /
  `b1f653aa1fd6b801599b83243bd371230be31e3137d2dff455a1e3a50eaaf51b`
- Astrolabe rules / validator:
  `ce65fe081540bc20fa4af1af41357949ca6356bf94fee7aefce2ffd88188da49` /
  `d2e34514e63508e4d2f999654df899f800b96d18ad39efc322d694c06362a3b4`
- Servant refinement rules / validator:
  `3361fb3874b37cf4315b86588bf491a9783a0e0b61342629d8e12d6186a2fbfb`

The stock catalogue now has 121 rows: the existing 96 plus one condition-109,
9 condition-213, 9 condition-215 and 6 condition-216 rows. The 8 condition-209
rows are emitted by the accepted-delta helper and are not stock rows.
