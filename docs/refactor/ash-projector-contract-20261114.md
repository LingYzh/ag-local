# Ash Shooting (`3639701` / Type `89`) Detached Projector Contract

## 1. Scope & Module Coordinates

- **Projector bridge**: `v5_server/business/h09_ash_projector.py`
- **Pure reducer engine**: `v5_server/business/h09_ash.py` (`RULES_SHA256 = a9ce1b91d949c33e8f740947b75e067014af13824f07b21f2bc48076f62120f1`)
- **Static catalog**: `v5_server/business/h09_ash_data.py` (`DATA_SHA256 = 571373388633aacd2c2d01bdd6ab9f3f4f9d731457c33c323469e910c31298a7`)
- **Unit tests**: `tests/network/test_h09_ash_projector.py`

### Exported Projector Constants

- `PROVIDER_COMMAND = 68181`
- `REPLAY_KEY = (68181, "ash-v1")`
- `TRANSACTION_KINDS = frozenset({"ash_v1"})`
- `RPC_SPECS = {}`
- `NO_TASK_EFFECT = True`
- `RENDER_LAST = True`
- `DEPENDENCY_PROVIDER_COMMANDS = (12119, 15009)`
- `EXTRA_PROVIDER_COMMANDS = (12119,)`
- `allowed_targets(values) -> {"ash_v1": {3639701}}` (unconditional finite target capability; runtime eligibility and gating remain owned by root/adapter)
- `RULES_DOCUMENT` + `RULES_SHA256`: canonical JSON SHA-256 explicitly binding `data_sha256`, `engine_rules_sha256`, context rules, wallet routing, notice preservation, and unified `effects` shape.

This module does NOT register RPCs/runtime handlers, modify schemas/seeds/saves, touch `HistoryView`, start clocks/RNG/SQLite, permanently unlock trial `614201`, or emit `60201` / task side effects.

---

## 2. Closed Persistent Instance Layout & Cold Adoption Semantics

`Projector` exposes exact persistent fields:

```python
{
    "_provider",          # None | dict (raw 68181 before adopt; canonical rendered 68181 after adopt)
    "_notices_provider",  # None | dict (preserved raw 12119 baseline containing non-Ash IDs)
    "_fresh",             # bool (from values.get(0) == {"fresh_policy_version": 10})
    "_state",             # None | dict (validated v5_server.business.h09_ash state)
    "_provider_updates",  # {} or {12119: merged_sc_12119} on changed notice confirmation
    "_effects",           # {} before apply; unified effects dict after apply
    "_changed",           # False before apply; True iff before != after on last apply
}
```

### Construction, `current(...)`, and Read Rendering

1. `__init__(self, values)`: reads `values.get(0) == {"fresh_policy_version": 10}`, raw `68181`, and raw `12119` (preserving unknown non-Ash `momotalk_list` IDs) without adopting `_state`.
2. `current(self, values, balances, sources, now)`:
   - Validates server-only `values[-68]` and live item `79` balance/source (`_wallet_value`).
   - When `_state is None`, lazily calls `h09_ash.initial(save_id, now, provider=self._provider, fresh=self._fresh, notices=filtered_12119)` where `filtered_12119` retains only known Ash notice IDs (`92910201`, `92910301`) — allowing `fresh`, `captured`, and conservative `missing_legacy` without fabricating `fresh`.
   - When `_state is not None`, enforces `_state["save_id"] == values[-68]["save_id"]` and returns a detached deep copy.
3. `render_into(values)` / `replay_into(values)`:
   - Never adopt `_state` when `_state is None`; keep/copy raw `68181` and `12119` only where incoming keys are absent.
   - When `_state is not None`, emit canonical `68181` and merge incoming (or preserved constructor) non-Ash `12119` `momotalk_list` entries with `self._state["notices"]`, never clobbering global non-Ash notice IDs.
4. `private_response_dto() -> {"effects": ..., "changed": ..., "state": ...}` and `private_state_dto() -> state | None`.

---

## 3. Server Context (`values[-68]`), Intents & Cold Replay

### Server-Only Context

```python
values[-68] = {
    "version": 1,
    "save_id": "<canonical lowercase RFC-4122 UUID4>",
    "receipt_stages": [<strictly ascending <= 12 normal logical stage IDs>],
}
```

- Wire input (`body["context"]`) is strictly rejected.
- `HistoryView` is never scanned.

### Role Transaction Envelope & Replay Integrity

`make_intent(projector, action, body, now, own, values, balances, sources) -> tx` supports `action in {"begin", "settle", "notice"}` with exact payload schemas:

- `begin`: `body == engine.begin` request dict (`{"real_stage_id", "activity_id", "opts", "bid", "hero_ids"}`)
- `settle`: `body == {"identity": pending_dict, "report": {"outcome", "elapsed_ms", "enemy_dead_num"}}`
- `notice`: `body == {"notice_id": int}`

Produced durable transaction:

```python
{
    "kind": "ash_v1",
    "target_id": 3639701,
    "items": [],
    "timestamp": <positive uint32>,
    "request": {
        "action": "begin" | "settle" | "notice",
        "body": <strictly typed action dict>,
        "context": {"version": 1, "save_id": <UUID4>, "receipt_stages": [...]},
        "before_sha256": <64-hex>,
        "after_sha256": <64-hex>,
        "effect_sha256": <64-hex>,
    },
}
```

- **`make_intent`** captures `values[-68]` into `request["context"]`, executes `h09_ash`, records canonical digests (`before_sha256`, `after_sha256`, `effect_sha256`), validates the envelope (`validate_intent` / `validate_transaction`), and calls `projector.preview(...)` before returning.
- **Cold replay (`preview` / `apply`)**:
  1. Checks external `values[-68]["save_id"] == before["save_id"] == req["context"]["save_id"]`.
  2. Verifies `req["before_sha256"] == sha256(before)` (rejects stale/out-of-order states with `"ash-stale-state"`).
  3. Re-executes `h09_ash` deterministically using the actual item `79` balance and the durable frozen `req["context"]["receipt_stages"]` (never re-reading future `values[-68]["receipt_stages"]`), then verifies `after_sha256` and `effect_sha256` (rejecting any body/context/digest forgery with `"ash-intent-tamper"`).

---

## 4. Unified `effects` Shape & Wallet Routing

All actions (`begin`, `settle`, `notice`) emit a uniform `effects` dict covered by `effect_sha256`:

```python
{
    "action": "begin" | "settle" | "notice",
    "changed": <bool>,
    "before_sha256": <64-hex>,
    "after_sha256": <64-hex>,
    "context_sha256": <64-hex>,
    "rewards": [] | [{"id": 79, "num": <uint>}],
    "items": <equal to rewards>,
    "first_receipts": [] | [<logical_stage_id>],
    "notifications": [] | [{"cmd": 68183, "schema": "p68_pb.sc_68183", "body": {"pass_stage": ...}}],
    "film_after": <uint32 <= 0x7FFFFFFF>,
}
```

### Wallet & Reward Grants

- Only item `79` (`type == 1`, `wallet_provider == 15009`, currency limit `INT32_MAX = 0x7FFFFFFF`) may be minted on a settled genuine first normal clear.
- Missing item `79` in `balances`/`sources`/`values[15009]` is treated strictly as `0`; non-zero seed `values[15009]` entries absent from `balances` or diverging from `balances` are rejected (`ash-wallet-balance-missing` / `ash-wallet-provider-mismatch`).
- Positive item `79` grants route through `h08_item_grants.grant_rewards(own, preview_values_with_balances(values, next_balances, next_sources), rewards, ts)`, verifying `result.own == own` (never granting trial `614201`), empty secondary provider updates/notifications, and no `int32` overflow.
- `apply(tx, own, values, balances, sources)` runs detached `preview(...)` first, mutating `self`, `balances`, and `sources` only on complete validation success, and returns `deepcopy(effects["items"])`.
- For `notice`: confirming a new threshold-eligible notice emits `_provider_updates = {12119: merged_12119}` (`changed=True`); re-reading an already-confirmed notice leaves `revision` and `last_time` untouched (`changed=False`, `_provider_updates={}`).
