# Tower finite engine

Root decisions for whole type7 Tower, not a thin SKU. New pure h09_tower.py;
data comes only from h09_tower_data.py (all20areas/200stages/native membership,
frozen APC graph and deterministic drops). Read original frozen
new_player_service.StageAvailabilitySnapshot.available and after_stage_clear.
That local compatibility policy forbids replay of completed Tower stages and
advances the per-area frontier only forward. Distinct areas are not assumed
cleared merely because a higher-numbered area was entered.

Exact finite DTO version1: save UUID4, uint64revision, uint32last_time,
origin(fresh/captured/missing_legacy), frontiers, onepending attempt and one
lastresolution. No clocks/RNG/SQL/history/roster/wallet/inventory/claimed-task
copy. State/effects bounded128KiB. Fresh frontiers={} means known new zero
progress. Absent legacy progress is frontiers=None, remains unknown and cannot
start a first-clear award. Captured sc41001 has bounded unique {area,stage}
rows. Validate native membership; stage0 may represent a present unstarted
area and must roundtrip without proving any clear. A positive frontier proves
only its own native per-area prefix, as in the frozen APC snapshot. Unknown
areas, mismatched stages, duplicates and unknown fields reject; do not erase
or reinterpret them. Missing-legacy render stays None, not a fabricated empty
provider. Valid captured progress is preserved and already-cleared stages do
not regrant anything.

Public init/validate/render/apply, detached getters and read-only entry_plan.
init accepts explicit origin/provider; readonly views do not mutate. Two actions:
begin body{stage_id,battle_id,hero_ids,user_level}, settle body{token,outcome,
elapsed_ms,dead_count}. Exact keys/types; heroes1..3 unique positive own IDs,
level1..100, original positiveuint64 battle_id. Pure engine does not establish
ownership; root's later adapter uses the original current-owned player builder.
No trial/NPC entitlement or permanent grant is inferred from a team reference.

entry_plan enforces exact native/frozen level, chapter/pre-stage dependencies,
per-area next-stage frontier, rejects completed floors, and does not unlock a
chain by walking merely available nodes. An accepted begin increments revision,
stores one pending token bound to save/revision/battle/stage/area/team/level and
frontier, and replaces an abandoned transient attempt. Settle must match that
current token. A loss(outcome3) clears pending and records the one resolution,
without clear/reward. A win(outcome1) advances exactly this area's frontier,
returns the exact deterministic frozen drop items and a domain clear fact,
and emits the new41001 snapshot. The engine itself never applies any grant.
The later original bridge will allocate actual equipment/servant UIDs and use
original hero/equipment/servant paths plus permanent first-clear and battle-ID
indices in the same CAS. Do not invent account EXP, stamina cost, star rewards,
random rolls or a repeat-clear economy from absent config fields.

One pending and one resolution are not lifetime dedupe: root later binds the
existing SQLite battle index and permanent stage reward receipt. Engine must
still reject current/last battle-ID reuse, stale tokens/results, rollback,
overflow, malformed/bool/unknown/oversized input without mutating caller data.
Effect is a closed deterministic object: action/changed/response(optional),
provider41001(optional), rewards, domain clear_fact(optional), pending_token.
Task effects are not separate ledger/claims; future Task owner derives exact
condition440/442 facts from the accepted current frontier and real clear.

Pure tests: play all200 legitimate stages in their actual area order and all
native level gates, exact reward rows; no skipped floors, area cross-contamination,
capture prefix/zero/unknown roundtrip, missing legacy block, loss/retry/abandoned
attempt replacement/stale result/duplicate, clock/ID/revision overflow and
detached inputs. Tests may provide canonical synthetic teams and outcomes;
clearly label these pure engine tests, never native victories or naturalSQL.
No runtime, source list, checkpoint schema, Task, network or factory edits here.
