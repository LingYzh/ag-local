# RogueTeam Role Projector Contract (Package 1: `technology` & `point_claim`)

Date: `2026-11-14`
Module: `v5_server/business/h09_rogueteam_projector.py`
Tests: `tests/network/test_h09_rogueteam_projector.py`

## 1. Registration Metadata & Scope

- `PROVIDER_COMMAND = 88305`
- `REPLAY_KEY = (88305, 'rogueteam-v1')`
- `TRANSACTION_KINDS = frozenset({'rogueteam_v1'})`
- `RPC_SPECS = {}` (dedicated adapter owns RPC routing later)
- `DEPENDENCY_PROVIDER_COMMANDS = (88309, 11001, 15009, 17009, 32009)`
- `EXTRA_PROVIDER_COMMANDS = (32009,)`
- `NO_TASK_EFFECT = True`
- `RENDER_LAST = True`

This detached projector is now registered with the existing role transaction coordinator (`h07_gear_rpc`), current schema3 and the sole SQL receipt extractor for `technology` and `point_claim`. `h09_rogueteam_adapter` prepares the outer RPC; the connection owns frame preflight and the CAS. The projector itself opens no SQL connection, writes no permanent receipt, and does not modify `own` hero/fragment ownership. Full run actions and final formal/native acceptance remain pending.

## 2. Content & Rule Pinning (`RULES_DOCUMENT` / `RULES_SHA256`)

- `projector.RULES_SHA256`: `41643cf1289f08932556726be8dfdd0240df25bb9d75af8ef2addf43939e07b5`
- `h09_rogueteam_projector.py` file SHA-256: `d7a4a1fb16bbb6713109def491a4a4cefe60502a5f9a62e9e9e92c95b6cfd542`
- Bound rule content hashes:
  - `h09_rogueteam_intents.RULES_SHA256`: `b67a7595893b7f920167bbc0c8838c831806fe7ba6b82700e470cd8a2f2c138d`
  - `h09_rogueteam_outside.RULES_SHA256`: `0734e6032145ab872ed81bdc7858512fcfb13023fa2aa3a12c5ff668d56d5d05`
  - `h09_rogueteam_progression.RULES_SHA256`: `caee95f9f7011ede26eb9eb627dd5a34c4e733b77e139b07e0290e0910292383`
  - `h09_rogueteam_point_rules.RULES_SHA256`: `d102446b1c550c261457aec7f387d2d3f6dfb6603afae16d2b8d57eff8fae274`
  - `h08_item_grant_rules.RULES_SHA256`: `063be37ff9a91371588671f666e2f69423ef3ed67f6f1ec2e764c83ba24acba3`

## 3. `Projector` State, Adoption & Server-Only Context

### 3.1 Exact 7 Instance Attributes

- `_provider`: `dict | None` (raw `88305` snapshot preserved from `__init__`)
- `_points_provider`: `dict | None` (raw `88309` snapshot preserved from `__init__`)
- `_fresh`: `bool` (`values.get(0) == {'fresh_policy_version': 10}` with exact `int` `10`)
- `_state`: `dict | None` (strict 8-key `intents` state; only `technology`/`point_claim` and `metadata['active'] is None`)
- `_provider_updates`: `dict` (`{}` or `{32009: ...}`)
- `_effects`: `dict` (`{}` before `apply`, 9 keys after `apply`)
- `_changed`: `bool`

`__init__(values)` preserves raw `88305`/`88309` without forcing adoption or clearing incompatible legacy archives; partial or unknown old saves construct and render raw on read, while `allowed_targets` returns `{'rogueteam_v1': set()}` and `current`/`make_intent`/`preview`/`apply` reject mutation. Only `(88305 is None, 88309 is None, _fresh is True)` calls `intents.fresh_state`; otherwise `current` calls `intents.adopt_state(save_id, _provider, _points_provider, now)`.

### 3.2 Server-Only Context (`values[-88]`)

`values[-88]` is required in `current`, `make_intent`, and `_apply`:

```python
{
    'version': 1,
    'save_id': '<canonical lowercase UUID4>',
    'indexed_points': [int, ...],  # <= 60 unique IDs in 110101..110160
}
```

It is never sourced from wire providers or `tx` payloads, and combines with actual `15009` item `70` and `71` balances to construct the `intents` context.

## 4. Wallet Validation, Activity Gate, and Grants

### 4.1 `_wallet_value` & Synchronized Projection

- Both `70` and `71` are `15009` currencies (wire limit `0x7fffffff`); APC `set_material(71)` / `17009` placement is rejected.
- `_wallet_value(values, balances, sources, ident)` validates:
  - `balances is not sources` and both are `dict`
  - bidirectional membership consistency `(ident in balances) == (ident in sources)`
  - `sources[ident] == grants.wallet_provider(ident)` (`15009` for `1, 2, 70, 71`; `17009` for `40104, 40603, 91001, 91002, 91003`)
  - wire limit (`0x7fffffff` for `15009`, `0xffffffff` for `17009`)
  - synchronized `values` provider rows (`preview_values_with_balances`): rejects duplicate rows, non-zero/bool `time_valid`, cross-provider conflicts (e.g. `15009` currency inside `17009` or vice versa), non-zero rows missing from `balances`, and row `num != balances[ident]`.

### 4.2 Activity Gate (`11001`)

- Only `point_claim` in `_apply` (and thus `make_intent` -> `preview` and typed replay) validates `values[11001]['activity_list']`:
  - exactly one row with `activity_id == 1101`
  - valid `uint32` scalars (`activity_id`, `start_time`, `stop_time`, `state`, optional `theme`/`template`/`sub_activity_id_list`)
  - `state == 1`, `start_time <= tx['timestamp']`, and `stop_time == 0 or tx['timestamp'] < stop_time`
- `technology` does not inspect `11001`.

### 4.3 `effects`, Costs, Rewards & Grants

- Transaction envelope (`validate_intent` / `validate_transaction`):
  `{'kind': 'rogueteam_v1', 'target_id': 100001, 'items': [], 'timestamp': now, 'request': {'intent': event}}`
  where `event['timestamp'] == tx['timestamp']`, `event['policy'] == intents.RULES_SHA256`, `event['random_tape'] == []`.
- `make_intent` prepares once via `intents.prepare_intent` and validates economy/profile/activity via `projector.preview` before returning `tx`.
- `preview` clones `self` and returns `(trial, next_balances, next_sources)` without mutating inputs; `apply` publishes `self`, `balances`, `sources` only after full success and returns `deepcopy(_effects['items'])`.
- Costs (`technology`, `changed=True` only): deducts positive item `71` from `15009` (`balances`/`sources`). Duplicate `technology` sets `_changed=False`, `costs=[]`, keeps `revision`/`last_time` untouched, and publishes `{}` updates so the outer adapter skips CAS.
- Rewards (`point_claim`): validates source/overflow on all wallet rewards, then calls `h08_item_grants.grant_rewards(own, preview_values_with_balances(values, next_balances, next_sources), rewards, timestamp)`. Requires `result.own == own` and `set(result.provider_updates) <= {32009}`; applies `result.wallet_rewards` to `next_balances`/`next_sources` and retains `32009` profile additions (`2916`, `8015`, `9011`, `2200011`) in `_provider_updates` for `h07_gear_rpc.accept_provider_updates`.
- `_effects` closed 9-key schema: the 7 `intents` keys (`action`, `changed`, `costs`, `rewards`, `point_receipts`, `provider_commands`, `response`) plus `'items'` (exact configured `reward_list`, matching `apply()` return) and `'notifications'` (`list` of `result.notifications`, e.g. `sc_17023`, without mode wire frames).

## 5. `render_into` / `replay_into` & External Ownership

- `_state is None`: preserves incoming `values[88305]` / `values[88309]` or falls back to raw `_provider` / `_points_provider` without inventing `fresh` over old saves or generating absent fresh providers.
- `_state is not None`: renders `88305` via `outside.render_outside(_state['outside'], incoming_88305 or _provider, current_difficulty=_provider['difficult'] if legacy_active else 0)` and `88309` via `outside.render_points(_state['outside'])`.
- Always merges incoming `view_collection` from `values[88305]` without caching a duplicate viewed set or overwriting `h08_rogue_collection`; never publishes `88305`/`88309` in `_provider_updates` and never re-publishes stale `32009` on later actions or renders.
- Permanent receipt `(save_uuid, 1101, reward_id)`, CAS persistence, adapter wiring, and SQL schema registration remain the responsibility of the outer coordinator/adapter layer.
