# Teaching owner delegation contract

Date: 2026-11-18

This contract adds the pure delegation module `h09_teaching_owner`. It is
intended to be called by the existing `h08_hero_trial.Projector` integration
when dispatching the new `teaching_clear_v1` kind. It does not register a
route, define another Projector, write SQLite, or change the legacy
`hero_trial_first_clear` transaction.

## State ownership

- The exact accepted owner type is `h08_hero_trial.Projector`.
- Its original `_provider` remains the 47003 hero-teaching provider.
- `bootstrap(projector, values)` attaches optional `_base_provider` state for
  47001. If the attribute already exists, bootstrap validates and preserves
  it. An older owner with no attribute reads the live `values[47001]` provider
  as a fallback.
- Only the exact original marker
  `values[0] == {"fresh_policy_version": 10}` proves a fresh baseline. For
  that marker, bootstrap may hold detached zero providers for all 11 base and
  84 hero members in memory. Rendering the baseline grants nothing and does
  not create a progress receipt. Missing inherited providers remain unknown.
- `render_into` renders both providers from this owner. It never writes
  `None` over a value when the owner has no authoritative provider. A clear
  changes only the provider for that stage's catalog route.
- Existing legal positive rows, including unknown rows such as an existing
  6020304 row, are retained. New clears are limited to the 95 native members;
  6020304 is never a target.

## Clear transaction

`make_transaction(projector, stage_id, battle_id, now, own, values)` is pure.
It accepts a native member from the pinned catalog, a positive u32 timestamp,
a non-bool battle id in `1 <= battle_id < 2**52`, a live canonical UUID4 save
marker at `values[-77]`, and actual `values[12009]["user_level"]` in 5..100.

The new transaction has kind `teaching_clear_v1`, target equal to the native
stage id, and exactly these request fields:

```text
battle_id, save_id, user_level, before_sha256, after_sha256, rules_sha256
```

`items` come from `h09_teaching_progress.apply_win`: a zero count gets the
catalog's exact guaranteed currency drops; a positive count gets `[]` and
still increments the finite u32 clear counter. The request level and save id
must match the live values again during preview.

The before and after hashes cover only the normalized 47001 and 47003 progress
providers. The hash DTO uses the string keys `47001` and `47003`, canonical
JSON separators, and sorted semantic rows. An inherited missing provider is
represented as `null`; a trusted fresh missing provider is represented by its
catalog zero baseline. Own-account data, wallets, and history are not hashed.
`rules_sha256` pins the teaching data catalog, progress helper rules, and the
explicit transaction structure in this module.

## Projection and apply

`preview` validates the complete transaction against the current owner, both
progress hashes, the current save UUID, the current account level, and the
deterministic item plan. It calls the original `h08_item_grants` router to
validate the item provider and returns:

```text
(next_owner, detached_own_or_shared_own, {}, wallet_deltas)
```

`apply` performs the same validation before changing any caller-owned state.
It applies only routed currency deltas whose source is 15009, rejects a
source-map mismatch, and rejects a resulting currency balance above signed
int32. It advances the original owner's applicable progress field and leaves
`own` untouched. All validation failures leave the owner, own, balances, and
sources unchanged.

No account EXP, stamina, NPC ownership, RNG, task/history effects, or
lifetime journal is introduced here.

## Verification scope

`tests/network/test_h09_teaching_owner.py` exercises all 95 native members for
first and repeat clears; catalog drops; fresh and inherited-missing behavior;
unknown-row retention and orphan rejection; request, pin, hash, UUID, level,
bool, wallet-source, signed-int32, and atomicity failures; and both orders of
new hero clears interleaved with the original 4031170 Projector path.

The interleaving is a pure helper simulation against the original class. It
does not claim that a new dispatcher, Role replay, SQLite persistence, service
route, or native game flow has been connected or accepted. Those checks remain
with the root integration and final acceptance.
