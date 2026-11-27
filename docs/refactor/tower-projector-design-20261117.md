# Tower original-writer Projector

Root decisions, before runtime integration. Whole20-area/200-floor type7 mode;
data/engine/grants already exist. No additional database, history scan, random
draw, fabricated ownership, account EXP, stamina charge or imported claim flags.

New pure h09_tower_projector.py. PROVIDER_COMMAND41001, TARGET_ID401 (fixed
Tower chapter-client namespace), REPLAY_KEY(41001,'tower-v1'), kind tower_v1,
NO_TASK_EFFECT=True, RENDER_LAST=True, RPC_SPECS={}.
EXTRA_PROVIDER_COMMANDS=(13009,32009,46011). Dependencies include12009 and those
three original asset providers. Root later owns real ownership and BattleSession.

Persistent fields exactly `_provider`,`_fresh`,`_state`,`_effects`,`_changed`.
`_provider_updates` is an OPTIONAL TRANSIENT carrier for the original writer;
it may exist on a preview/applied candidate but MUST be removed after the
original secondary owners accept it, before checkpoint serialization. The
module declares TRANSIENT_PROVIDER_UPDATES=True and exposes
discard_provider_updates(). Root will add the narrowly gated publication hook
and checkpoint rejection for an unpublished nonempty carrier. Do not edit
generic writer/codec/schema in this worker task.

The mode may not persist a full inventory/profile copy. Keep effects finite:
action/changed, frozen context+hash, before/after-state hashes, engine_effect,
configured_rewards, actual items, explicit allocations, bounded grant
notifications and hashes of transient secondary updates. No lifetime receipt
list, whole provider cache, wallet, roster or claimed-task mirror in its state.
Primary render/replay mutates only41001; it never reapplies secondary grants.

Initial _state=None. _fresh only trusted internal0={'fresh_policy_version':10};
an actual captured41001 overrides that fresh marker. Captured provider must
strictly roundtrip native area rows, including present stage0. Missing legacy
stays unknown and blocks first-clear awards; readonly render omits41001.
Fresh may render the detached empty known provider without materializing state.

Trusted context -76 exact version1,save_id(UUID4),initial_time(uint32 incl0),
origin(fresh/captured/missing_legacy),user_level(1..100). initial_time comes from
positive seed10503 else0; it must not exceed intent timestamp. Origin must match
the real constructor/state. Freeze context into intent; replay compares only
actual live save UUID, while durable mode state and frozen context control
time/origin/level. Begin body.user_level must equal frozen context.user_level.
Root's real writer proof separately binds this frozen level to its actual Task
owner before the accepted entry, so a caller never selects an unlock level.

Exact intent kind,target_id,items,timestamp,request. Request exact action,body,
context,allocation,before_sha256,after_sha256,effect_sha256. Actions begin/settle,
body exactly existing engine BEGIN_BODY_KEYS/SETTLE_BODY_KEYS. Allocation exact
equipment_uids,servant_uids; lists unique positive uint32/uint64 respectively.
Begin/loss has empty allocation and items. A win needs exactly the deterministic
stage instance counts from h09_tower_grants, with original grant routing rejecting
existing UID collisions. tx.items is the actual delivered reward_list, including
1139->11139x30 only when already owned. configured_rewards retains raw native
drop items. No adapter RNG/UID generation here.

Use grant_stage() for the accepted win and original preview_values_with_balances.
All wallet values are final absolute totals for their original source. Preserve
15009 signed-int32 and17009 uint32 wire bounds, source conflicts and immutable
caller inputs. Original first_hero_acquisition handles1139 own/archive/portrait;
generic grants allocate actual equipment/servants. Retain actual14007/17023
notifications, and publish complete secondary providers once in ledger order.

Expose validate_intent,allowed_targets,make_intent plus
evaluate_transition(projector,tx,own,values,balances,sources), returning
(next_projector,next_own,next_balances,next_sources) for root's receipt proof.
Projector.preview same existing5 inputs returns(next,balance,source), without
changing any caller state. apply recomputes, updates supplied own/balances/sources
in place atomically and returns actual items. Both reuse one deterministic
evaluation. Private response/state DTO and current() are detached; current()
does not materialize _state or advance clocks. validate_current validates the
closed persistent DTO plus any pending transient carrier. State/effect/intent
are bounded128KiB; transient full providers are not persisted or included as
full objects in those bounds. No floats/objects/unknown fields/bool-as-int.

Pure verification: full200-floor legit sequence/exact awards; actual equipment
and servant UID routes; first1139+duplicate conversion/portrait/own behavior;
captures/zeros/missing legacy; frozen context/identity/hash/time/body tampering;
lost/retried/stale results and atomic failure; no stale secondary rendering
after later original owner changes; publish/discard leaves only five persisted
fields; large legitimate unrelated inventories do not bloat the mode DTO;
caller detachment. Synthetic teams/outcomes here are not native or SQL victories.

Root later owns registration/schema, transient publication+codec guard, dual
Task condition440/442 facts, actual ownership/lease/UDP, permanent first-clear
and begin/result receipts, capability/UID highwater and cold/confirmed SQL.
