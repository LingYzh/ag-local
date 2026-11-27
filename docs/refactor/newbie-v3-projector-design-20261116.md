# Modern newbie claims Projector execution contract

This specifies a new isolated integration module, not a runtime registration or
SQL acceptance result. `newbie-v3-runtime-design-20261116.md` is authoritative.

## Module surface

Create `h09_newbie_v3_projector.py`, matching focused tests and a contract.
Use `PROVIDER_COMMAND=59011`, `REPLAY_KEY=(59011,'newbie-v3')`, one transaction
kind `newbie_v3`, target3, no automatic RPC specs, `RENDER_LAST=True` and
`NO_TASK_EFFECT=True`. Root will wire original task ownership explicitly.
Dependencies include original15009/17009/17007/32009/46011; provider updates may
contain only original asset owners32009/46011, never paid/task/59001 providers.

The exact six Projector attributes are `_provider,_fresh,_state,
_provider_updates,_effects,_changed`. Constructor receives trusted values:
`-72` metadata is exactly `{version:1,fresh:bool}`, absent means nonfresh.
`_provider` stores a detached modern59011 full provider, including optional paid
fields. When no modern version3 provider exists, leave it None and admit no
claims unless exact fresh metadata allows fresh creation. A version1/2 provider
must remain unmodified; it is not converted to3. Strip `newbie_recharge_reward`
only when passing owned fields to the pure claims initializer. Validate fresh
initial inputs and captured unknown blocks using the original pure API.

Expose Projector.current(values,balances,sources,now), validate_current(),
preview(tx,own,values,balances,sources)->(next_projector,next_balances,next_sources),
apply(tx,own,values,balances,sources)->actual_items, private_state_dto(),
private_response_dto()->{effects,changed,state}, render_into/replay_into(values),
plus module make_intent(projector,action,body,now,own,values,balances,sources),
validate_intent/validate_transaction and allowed_targets. Like Osiris, preview
must not mutate caller-owned own, values, wallet, state or transaction; apply
commits the fully validated candidate together. Current is a read-only detached
state accessor and does not initialize durable state as a side effect.

## Frozen intent context

Trusted values[-73] supplies exactly ten keys:
`version,save_id,receipt_signs,receipt_levels,receipt_points,main_claimed_ids,
curriculum_claimed_ids,offer_claimed_ids,user_level,activation_stage`.
Version1; canonical UUID4; user_level positive uint32; activation_stage either0
or1030007. Every ID sequence is a strictly ascending unique native subset:
sign1..14, level20/30/40/50/60, point1..7, main91, curriculum315, offers15.
The main list must equal curriculum intersect main. During historical replay
only the save identity is compared with the live context; all predicates use
the frozen intent context, never future receipts, levels or task claims.
The root adapter/proof extraction will bind these to actual source owners.

Intent exact envelope: `{kind,target_id,items,timestamp,request}`. Timestamp is
positive uint32. Request exactly `{action,body,context,before_sha256,
after_sha256,effect_sha256}`. SHA values are canonical ASCII JSON SHA256. Items
are actual granted items (including duplicate fragments), not claimed raw hero
IDs. Reject extra keys, bools, cycles/depth/size overflow and malformed lists.
Each state/effect/intent tree is bounded64KiB; provider/asset copies must stay
within their existing owner bounds. Never deep-copy the whole input values map
or read QA, disk, SQLite, history, clocks or RNG.

Actions and exact bodies:

- activate `{stage_id:1030007}`: context.activation_stage must be1030007; use
  original engine.activate, no rewards/UIDs. This is a server fact, no wire RPC.
- claim_sign `{}`: engine.claim_sign with frozen receipt_signs.
- claim_level `{level,servant_uids}`: original engine.claim_level with frozen
  actual user_level and receipt_levels. UID list contains the original router's
  exact servant count; caller owns allocation. No UID supplied by game wire.
- claim_progress `{id}`: engine.claim_progress with frozen main_claimed_ids and
  receipt_points; id is configured1..7, not threshold.
- graduate `{}`: require all fifteen frozen offer IDs actually claimed before
  invoking engine.graduate with curriculum_claimed_ids. Otherwise exact no-op.

Changing effects use the original grant_claim helper for exactly one raw claim
configuration. Activation and graduate never call the reward router. No-op
activation/graduate are read-only: make_intent rejects them rather than allowing
a durable empty business transaction. Duplicate claims fail. After every grant,
the response reward_list and envelope items are the actual helper result.
Update balances from returned wallet_rewards using original wallet_provider,
source consistency, currency int32/material uint32 bounds and overflow checks.
`_provider_updates` holds only this intent's original grant updates and is not
carried into later intents to overwrite a later profile owner.

## Effect and cold invariants

Effects exactly twelve keys: `action,changed,before_sha256,after_sha256,
context_sha256,rewards,items,sign_receipts,level_receipts,point_receipts,
response,notifications`. `rewards` is the configured pure list; `items` and
response rewards reflect actual acquisition. Receipts are the pure ordinal
results. Notifications are original grant tuples; no full59011 or ACK here.

The request binds actual before/after/effect hashes and items. Replay recomputes
the transition from the old finite state and frozen context, then compares every
binding before accepting. Persisted nonnull state requires changed=True,
nonempty exact effects, a matching after-state hash and owned provider bytes
equal to engine.render(state,state.last_time). Provider may also retain paid
sibling fields. Unknown fields/forged provider updates/effect action/ordinal
sets cannot be admitted by validate_current. A null state requires an unchanged
empty effect/update candidate. Exact schema registration will be done by root.

Rendering owns only the seven owned59011 fields (optional unknown blocks stay
omitted), merges current incoming recharge fields and never touches another
provider. Use state.last_time for the projector's canonical provider; root's
initialization renderer applies actual current server-day phase without a
write. Render must not reapply old32009/46011 updates or asset grants.

## Focused acceptance

Test actual first/duplicate sign hero, wallet sign, level60 original servant UID,
claimed-vs-ready progress and permanent receipt rejection; save mismatch,
input/provider/context/hash/items tampering, expired/rollback/missing/captured
unknown states, future receipt independence, paid/profile interleaving, input
immutability and cold checkpoint DTO round trips. No SQL/runtime/legacy/factory
changes, native launches or registration in this subtask.
