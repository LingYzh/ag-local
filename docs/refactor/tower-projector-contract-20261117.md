# Tower original-writer Projector contract

This document defines the pure Tower Projector adapter for the existing
`h09_tower` reducer and `h09_tower_grants` grant bridge. It does not define
runtime registration, task facts, ownership proof, UID allocation policy, or
database receipt handling.

## Public metadata

- Primary provider: `41001`; target ID: `401`.
- Replay key: `(41001, "tower-v1")`; transaction kind: `tower_v1`.
- Dependencies: `12009`, `13009`, `32009`, and `46011`.
- Secondary update commands: `13009`, `32009`, and `46011`.
- `NO_TASK_EFFECT=True`, `RENDER_LAST=True`, `RPC_SPECS={}`, and
  `TRANSIENT_PROVIDER_UPDATES=True`.
- `allowed_targets()` returns `{"tower_v1": {401}}`.

## Persistent and transient state

The persistent Projector object has exactly five attributes:

```text
_provider, _fresh, _state, _effects, _changed
```

`_provider_updates` is an optional transient carrier containing complete
secondary owner values from one accepted deterministic grant. It is not part
of the private state or response DTO. The original writer publishes it through
`h07_gear_rpc.accept_provider_updates`; that hook then calls
`discard_provider_updates()`, which removes the attribute. The state codec
rejects encoding while the attribute exists, including when it is `{}`.

The primary `41001` provider is the only value rendered or replayed by this
Projector. Secondary providers are published once to their original owners and
are never overlaid again by `render_into` or `replay_into`.

## Trusted context and progress origins

The caller supplies trusted context at key `-76` with exactly these fields:

```text
version, save_id, initial_time, origin, user_level
```

`version` is integer `1`; `save_id` is a canonical UUID4 string;
`initial_time` is uint32; `origin` is `fresh`, `captured`, or
`missing_legacy`; and `user_level` is an integer from 1 through 100. The
intent freezes this context. Replay checks the live save ID; the frozen context
and durable reducer state determine the transition. A begin body must repeat
the frozen user level.

Fresh origin is trusted only with marker `0={"fresh_policy_version": 10}`
and no primary provider. An actual `41001` provider takes precedence over that
marker. Captured providers are validated and round-trip native area frontiers,
including explicit stage-zero rows. Missing legacy progress stays unknown and
does not render a fabricated `41001` value. The current reducer forbids actions
on a `missing_legacy` state, so this adapter rejects begin and settlement until
an actual captured provider or trusted fresh origin is available.

`current(values, balances, sources, now)` returns a detached reducer state and
does not materialize `_state` or advance its clock. Fresh read-only rendering
may expose a detached empty provider without changing the Projector.

## Intent, hashes, and transitions

An intent has exactly `kind`, `target_id`, `items`, `timestamp`, and `request`.
The request has exactly `action`, `body`, `context`, `allocation`,
`before_sha256`, `after_sha256`, and `effect_sha256`. Actions are `begin` and
`settle`; their body key sets are the reducer's `BEGIN_BODY_KEYS` and
`SETTLE_BODY_KEYS`. Timestamps are positive uint32 values, at least the frozen
initial time, and accepted transitions must also satisfy the reducer's
monotonic `last_time` check.

Hashes are SHA-256 over canonical compact ASCII JSON with sorted keys. They
bind the reducer state before and after the action, and the complete bounded
effects object. `validate_intent` checks the closed envelope and basic shape;
`evaluate_transition` recomputes the transition, rewards, and hashes against
the live inputs.

`allocation` has exactly `equipment_uids` and `servant_uids`. Both are unique
positive integer lists; equipment UIDs are uint32 and servant UIDs are uint64.
Begin and loss intents require empty lists. A win requires the exact instance
counts for that native stage, and the original grant bridge rejects UID
collisions.

The public call shapes are:

```text
make_intent(projector, action, body, allocation, now,
            own, values, balances, sources)
evaluate_transition(projector, tx, own, values, balances, sources)
    -> (next_projector, next_own, next_balances, next_sources)
projector.preview(tx, own, values, balances, sources)
    -> (next_projector, next_balances, next_sources)
projector.apply(tx, own, values, balances, sources)
    -> delivered reward rows
```

`make_intent` and `preview` do not mutate caller inputs or the live Projector.
`apply` recomputes the same transition and updates the supplied `own`,
`balances`, and `sources` dictionaries only after validation succeeds. Failed,
duplicate, stale, or tampered requests leave caller values and Projector state
unchanged.

## Grants and bounded effects

Only a win invokes `h09_tower_grants.grant_stage`. Configured stage drops remain
in `configured_rewards`; `items` contains the actual delivered rows. The
original first-hero acquisition handles the first 1139 award, including hero
ownership and portrait profile updates. If the hero is already owned, that
drop becomes `11139 × 30`, with no second hero notification or profile update.
Equipment and servant instances use caller-supplied UIDs and their original
provider routes. Wallet rewards are final absolute balances from the original
15009/17009 sources, with source-conflict and signed-int32/uint32 wire-bound
checks.

Effects retain the action, frozen context and context hash, before/after state
hashes, reducer effect, configured rewards, delivered items, allocation,
bounded original notifications, and SHA-256 hashes of secondary provider
updates. They do not retain full secondary provider values, inventory/profile
snapshots, wallets, rosters, or task-claim state. Private state, response, and
intent data are bounded to 128 KiB; individual transient providers are bounded
to 1 MiB. Booleans are not accepted as integer IDs, timestamps, levels, counts,
or UIDs.

The projector declares only the reducer's deterministic Tower drops. It does
not grant task rewards, invent account EXP, charge stamina, generate UIDs, or
claim that a synthetic test outcome was a native battle or SQL-confirmed clear.
