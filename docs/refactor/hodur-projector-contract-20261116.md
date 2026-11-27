# Hodur original-writer projector contract

This document specifies the finite transaction adapter in
`v5_server/business/h09_hodur_projector.py`. It wraps the pure Hodur engine
without changing its catalog, state transitions, challenge scoring, or native
89421 renderer. Root's reviewed projector design is authoritative where this
summary is abbreviated.

## Registration identity

The adapter identity is fixed:

- Native provider: `89421`.
- Replay key: `(89421, "hodur-v1")`.
- Transaction kind: `hodur_v1`.
- Target: activity `3941101`.
- `NO_TASK_EFFECT = True`, `RENDER_LAST = True`, and `RPC_SPECS = {}`.
- Dependencies and extra providers are empty. This adapter does not inspect
  ownership or alter heroes, trials, wallet values, sources, or inventory.

The projector instance has exactly five stored attributes:
`_provider`, `_fresh`, `_state`, `_effects`, and `_changed`. A newly initialized
instance has `_state is None`; read-only current queries do not materialize it.
The private response DTO has exactly `effects`, `changed`, and `state`.

## Inputs, origins, and frozen context

Fresh origin is trusted only when `values[0]` is exactly
`{"fresh_policy_version": 10}` and no captured 89421 provider is present. A
present 89421 provider is validated by the engine's capture parser and starts
with `captured` origin. With no provider and no trusted fresh marker, origin is
`missing_legacy`. A missing legacy save carries no inferred clears, completed
events, scores, bests, or claims. After the first accepted action, the engine
state retains its origin durably.

The trusted adapter context is stored at `values[-75]` and has exactly these
fields:

```json
{"version":1,"save_id":"12345678-1234-4234-8234-123456789abc","initial_time":1794800000,"origin":"fresh"}
```

`version` is the strict integer `1`; `save_id` is a canonical lowercase UUID4;
`initial_time` is an integer from 1 through `0xffffffff`; and `origin` is one of
`fresh`, `captured`, or `missing_legacy`. For a cold projector, the frozen time
must not exceed the first intent timestamp. It represents the positive seed
creation time where known, or the first explicit action time otherwise. The
first intent carries that value so later live clocks cannot change cold replay.
Once materialized, the engine state's own `last_time`, revision, and generations
govern later transitions. During replay, the live context is compared only by
save UUID; the validated intent supplies the frozen time and origin. The
projector still checks that the frozen origin agrees with its actual captured,
fresh, or missing-legacy source when reconstructing a cold state.

`current(values, balances, sources, now)` returns a detached state. On a cold
projector it builds a read-only view at the trusted initial time; it does not
write `_state`, `_provider`, `_effects`, or `_changed`. On a materialized
projector it checks live save UUID and origin, then returns a detached copy.

## Intent and effect shapes

The exact transaction envelope is:

```text
kind, target_id, items, timestamp, request
```

`items` is always `[]`. `request` contains exactly:
`action`, `body`, `context`, `before_sha256`, `after_sha256`, and
`effect_sha256`. The only actions are `normal_select`, `normal_reset`,
`normal_begin`, `normal_result`, `challenge_begin`, `challenge_result`, and
`challenge_settle`. Their body key allowlists and engine validations are kept
aligned with `h09_hodur.py`.

The adapter effect has exactly `action`, `changed`, `before_sha256`,
`after_sha256`, `context_sha256`, `context`, `engine_effect`, and `items`.
`engine_effect` is the complete original Hodur engine effect, including its
exact 89421 push and its four resident task lower bounds derived only from
actual historical stage keys. The adapter does not add a task receipt, reward,
grant, inventory notification, or economic side effect.

Before and after hashes bind the exact engine state. The effect hash binds the
adapter effect, including its frozen context and complete engine effect.
Replaying recomputes the engine transition and checks all three hashes before
committing the detached projector result. Unknown keys, booleans where integers
are required, floats, arbitrary objects, non-ASCII tree values, invalid tokens,
invalid IDs, malformed HP, and data over 128 KiB are rejected. The engine's own
state, HP, attempt token, chapter, event, and challenge bounds continue to
apply.

## Adapter protocol

- `validate_intent(tx)` validates the closed transaction envelope.
- `allowed_targets(values=None)` returns only `{ "hodur_v1": {3941101} }`.
- `make_intent(projector, action, body, now, own, values, balances, sources)`
  returns a detached hash-bound transaction.
- `preview(tx, own, values, balances, sources)` returns a detached next
  projector plus detached copies of the unchanged balances and sources.
- `apply(tx, own, values, balances, sources)` applies to this projector and
  returns `[]`. It does not mutate `own`, `values`, `balances`, or `sources`.
- `private_state_dto`, `private_response_dto`, `last_effects`, and `changed`
  return validated or detached private state/effects.
- `render_into(values)` and `replay_into(values)` mutate the supplied private
  provider map in place. They write 89421 from materialized current state and
  preserve all sibling providers. While cold, they preserve the exact captured
  provider; if it was absent, they leave 89421 absent.

The engine's own `normal_entry_plan` and `challenge_entry_plan` remain the
read-only authority for entry planning. The runtime adapter is responsible for
real account ownership, trial expansion, HP aliases, battle lease, transport,
receipt, persistence, and source registration.

## Verification boundary

`tests/network/test_h09_hodur_projector.py` covers all configured ordinary
chapters and event selections, reset history semantics, task lower bounds,
four-boss challenge scoring/retry/HP carry/replay/early settlement, unchanged
Gear-style `own` and economic maps, frozen replay context, hash and identity
tampering, captured and missing-legacy behavior, and in-place rendering with
sibling providers. These are pure local fixtures; they do not establish native
client victory, runtime registration, SQL durability, reward receipts, or
network ordering. Root owns integration and final acceptance.
