# RogueTeam Pure Intent Layer Contract (Package 1: `technology` & `point_claim`)

Date: `2026-11-14`
Module: `v5_server/business/h09_rogueteam_intents.py`
Tests: `tests/network/test_h09_rogueteam_intents.py`

## 1. Scope & Architectural Role

This module implements the first package of the unified pure RogueTeam intent layer with **only** two actions:

- `technology`
- `point_claim`

It is a pure deterministic transition kernel returning isolated `(event, candidate, effects)` / `(candidate, effects)`:

- **No SQL / Store**: Not a second SQL writer; does not read or write SQLite or persistent saves.
- **No Wallet / Profile Mutation**: Does not mutate `15009`/`17009`/`32009` or call `h08_item_grants`.
- **No Clock / RNG**: Does not read wall clock or draw RNG (`random_tape == []` for both actions).
- **No Run Opening / Settlement**: Future `run` actions will enter this same state/intent contract; this package does not start runs, mutate `active` runs, populate `new_items`, or forge `recent_report`.

## 2. Content & Rule Pinning (`RULES_DOCUMENT` / `RULES_SHA256`)

`event['policy']` binds the canonical JSON SHA-256 of `RULES_DOCUMENT` (`RULES_SHA256`), **not** the module file hash.

- `intents.RULES_SHA256`: `b67a7595893b7f920167bbc0c8838c831806fe7ba6b82700e470cd8a2f2c138d`
- `h09_rogueteam_intents.py` file SHA-256: `c4d26aff891c1d53d14748cca081011ac27e723cd1ca3d7a350f4e86018de637`
- Bound upstream rule content hashes:
  - `h09_rogueteam_outside.RULES_SHA256`: `0734e6032145ab872ed81bdc7858512fcfb13023fa2aa3a12c5ff668d56d5d05`
  - `h09_rogueteam_progression.RULES_SHA256`: `caee95f9f7011ede26eb9eb627dd5a34c4e733b77e139b07e0290e0910292383`
  - `h09_rogueteam_point_rules.RULES_SHA256`: `d102446b1c550c261457aec7f387d2d3f6dfb6603afae16d2b8d57eff8fae274`

## 3. Public API

- `fresh_state(save_id, now) -> state`
- `adopt_state(save_id, outside88305, points88309, now) -> state`
- `validate_state(state) -> None` (raises `ValueError` on violation)
- `prepare_intent(state, action, body, now, context) -> (event, candidate, effects)`
- `apply_intent(state, event, context) -> (candidate, effects)`

All functions validate inputs strictly (`type(...) is ...` to reject `bool`-as-`int` and non-JSON values/subclasses), fail atomically with `ValueError`, and never mutate any input container.

## 4. Exact Shapes

### 4.1 `state` (exact 8 keys)

```python
{
    'version': 1,                        # exact int 1
    'save_id': '<uuid4>',                # canonical lowercase UUID4 string
    'revision': 0,                       # uint64 starting at 0
    'last_time': now,                    # positive uint32 (1..0xffffffff)
    'outside': outside_dto,              # validated by outside.validate_outside; outside.save_id == state.save_id
    'metadata': {
        '_next_run': 1,                  # exact int 1 in package 1
        'single_cast_max': 0,            # exact int 0 in package 1
        'active': None,                  # exact None in package 1 (unvalidated run dicts rejected)
    },
    'new_items': [],                     # exact [] in package 1
    'recent_report': None,               # exact None in package 1
}
```

- `adopt_state` delegates strictly to `outside.adopt_outside(save_id, outside88305, points88309)` without clearing incompatible legacy providers or resetting `outside.legacy_active`.
- When `outside.legacy_active` is `True`, this package keeps it untouched and never injects newly unlocked tech into an active legacy run.

### 4.2 `context` (exact 3 keys)

```python
{
    'item70': int,                       # 15009 currency 70, exact int 0..0x7fffffff
    'item71': int,                       # 15009 currency 71, exact int 0..0x7fffffff
    'indexed_points': [int, ...],        # list of <= 60 unique full IDs in 110101..110160
}
```

- `event` does **not** embed wallet balances or copies; it binds only `context_sha256`, computed over canonical JSON `{'indexed_points': sorted(indexed_points), 'item70': item70, 'item71': item71}`.
- Replaying an `event` with changed `item70`, `item71`, or `indexed_points` fails `context_sha256` verification.

### 4.3 `event` (exact 9 keys)

```python
{
    'policy': RULES_SHA256,
    'save_id': state['save_id'],
    'revision': state['revision'],
    'state_sha256': canonical_sha256(state),
    'context_sha256': canonical_sha256(normalized_context),
    'timestamp': now,                    # positive uint32, >= state['last_time']
    'action': action,                    # 'technology' | 'point_claim'
    'body': deepcopy(body),
    'random_tape': [],                   # strictly []; checked via random.Tape(tokens=...).finish()
}
```

- `apply_intent` validates `policy`, `save_id`, `revision`, `state_sha256`, `context_sha256`, monotonic `timestamp >= state['last_time']`, strict `body`, and `random_tape`, rejecting extra `event` fields (such as injected `result`/`rewards`), non-empty `random_tape`, or stale replay, and recomputes `(candidate, effects)` identically to `prepare_intent`.

### 4.4 `effects` (exact 7 keys, isolated deep copies)

```python
{
    'action': str,
    'changed': bool,
    'costs': list,
    'rewards': list,
    'point_receipts': list,
    'provider_commands': list,
    'response': dict,
}
```

## 5. Action Semantics

### 5.1 `technology`

- Request `body`: exact `{'template_id': 100001, 'tree_id': <real node ID>}`.
- Calls `progression.unlock_node(outside['unlocked_tech'], tree_id, context['item71'])`.
- **New unlock (`changed=True`)**:
  - Rejects on `revision == UINT64_MAX` (`revision-overflow`), insufficient `item71`, or missing prerequisite (no fallback node substitution).
  - Updates `candidate['outside']['unlocked_tech']`, sets `candidate['revision'] += 1` and `candidate['last_time'] = now`.
  - `effects`: `changed=True`, `costs=[{'id': 71, 'num': cost}]` (`cost > 0`, not deducted here), `rewards=[]`, `point_receipts=[]`, `provider_commands=[88305]`, `response={'result': 0}`.
- **Duplicate already-unlocked (`changed=False`)**:
  - Succeeds idempotently with `costs=[]`, `rewards=[]`, `point_receipts=[]`, `provider_commands=[88305]`, `response={'result': 0}`.
  - Leaves the entire `candidate` state unchanged (including `revision` and `last_time`), while still enforcing `now >= state['last_time']` and `Tape(tokens=...).finish()`.

### 5.2 `point_claim`

- Request `body`: exact `{'point_reward_id_list': [<full ID 110101..110160>, ...]}` (`list`, 1..60 unique ints).
- Calls `point_rules.preview_claim(outside['point_claims'], request, context['item70'], indexed_ids=context['indexed_points'])`.
- **Atomic whole-batch rejection**: rejects if any ID is in legacy `outside.point_claims` (e.g., 9 legacy full flags `110101..110109`; short ordinal `9` is never valid), in `context.indexed_points`, mixed with Ash (`32120101`), unknown, duplicate, bool, or has `item70 < need`.
- **Threshold & points preservation**: uses `context.item70` without decrementing it; ignores `outside.points` / `88309.point` as a threshold and preserves `outside.points` unchanged (e.g., `315`).
- **Accepted transition (`changed=True`)**:
  - Updates `candidate['outside']['point_claims']` to the returned sorted union of legacy flags, `indexed_points`, and requested IDs.
  - Advances `candidate['revision'] += 1` (rejecting overflow) and `candidate['last_time'] = now`.
  - `effects`: `changed=True`, `costs=[]`, `rewards=preview['reward_list']` (exact aggregate rewards including real profile item IDs `2916`, `8015`, `9011`, `2200011` rather than fake materials), `point_receipts=preview['permanent_ids']`, `provider_commands=[88309]`, `response={'result': 0, 'reward_list': preview['reward_list']}` (deepcopied independently from `effects['rewards']`).

## 6. Outer Projector / CAS Responsibility

This pure layer produces deterministic transition plans only and does **not** perform atomic SQL deduplication or item granting. The outer CAS/projector must:

1. Atomically compare-and-swap `(save_uuid, revision)` when `effects['changed']` is `True`.
2. Commit `effects['costs']` (item 71) and real `effects['rewards']` through `h08_item_grants` (routing currencies to `15009`, materials to `17009`, and profile entitlements `2916`/`8015`/`9011`/`2200011` to `32009`).
3. Record permanent point claim receipts `(save_uuid, 1101, reward_id)` for every ID in `effects['point_receipts']` inside the same transaction as the state CAS and actual grant commit.
