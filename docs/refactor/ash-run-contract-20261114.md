# Ash Shooting (`3639701` / Type `89`) Pure Run-State Contract

## 1. Scope & Architectural Boundary

- **Reducer module**: `v5_server/business/h09_ash.py`
- **Static catalog**: `v5_server/business/h09_ash_data.py` (`DATA_SHA256 = "571373388633aacd2c2d01bdd6ab9f3f4f9d731457c33c323469e910c31298a7"`)
- **Unit test suite**: `tests/network/test_h09_ash.py`

`h09_ash` is a strict, zero-I/O pure current-state reducer for the Ash shooting activity (`activity_id = 3639701`, battle type `89`).

### Root Responsibilities vs. Pure Reducer Responsibilities

| Concern | Owned By | Notes |
| --- | --- | --- |
| SQLite persistence / projector / transactions | Root | Pure reducer never touches DB, files, clock, or RNG |
| Battle session owner / peer / active `BattleSessions` validation | Root | Pure reducer only enforces battle identity match against `pending` |
| Item `79` (type `1`, `wallet_provider = 15009`) wallet balance & grant | Root | Pure reducer accepts trusted `film` context and emits `rewards` / `film_after` without mutating or caching wallet state |
| Bounded first-clear receipt index (`receipt_stages`, max 13 sorted unique) | Root | Pure reducer emits `first_receipts` on genuine first clears and honors `receipt_stages` when records are absent |
| Derived protocol frames (`54033`, `17023`, `12121` ACK, task conditions) | Root | Pure reducer only emits `(68183, 'p68_pb.sc_68183', ...)` in `effects['notifications']` |
| Same-session ACK idempotence replay cache | Root | Cold reducer rejects `settle` when `pending is None` |

All validation errors raise `ValueError("ash-...")`. All functions treat inputs as immutable and return detached state/payload objects.

---

## 2. Canonical Rules Policy (`RULES_DOCUMENT` / `RULES_SHA256`)

`h09_ash.RULES_DOCUMENT` explicitly captures:

- Source `data_sha256` pinned to `h09_ash_data.DATA_SHA256`
- Closed state field set, origins, bounded capacity limits (`13` stages, `2` notices, `1` pending, `1` recent report), monotonic counters, and `bid` bounds (`1 <= bid < 2**52`)
- Item `79` non-consumption (`consumed_on_skill_or_notice = False`, `mirrored_grants_allowed = False`, `stored_in_state = False`)
- `opts` protobuf omission policy (`[]`, at most 1 row with `key == 1` and `len(value) <= 1`, thresholds `404101 -> 5`, `404102 -> 60`)
- First-reward eligibility (`granted`, `indexed`, `inherited`, `unknown`, `none`) and conservative `missing_legacy` rules
- Flower (`404401`) scoring (`points_per_enemy = 100`, missing `enemy_dead_num -> 0`, capped at `UINT32_MAX`, state stores `max`, `68183` emits current `actual_point`)
- Notice thresholds (`92910201 -> 30`, `92910301 -> 60`), read-only repeat behavior, and cold purity guarantees

`h09_ash.RULES_SHA256` is the hex SHA-256 of `json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True)`.

---

## 3. Closed State Schema

Every valid state returned by `initial`, `validate`, `begin`, `settle`, and `read_notice` has exact keys:

```python
{
    "version": 1,
    "save_id": "<canonical lowercase RFC-4122 UUID4>",
    "revision": <uint64>,
    "last_time": <uint32>,
    "next_attempt": <positive uint64>,
    "pending": None | {
        "attempt": <positive uint64 < next_attempt>,
        "logical_stage_id": <int in 404xxx>,
        "real_stage_id": <int in 52803xx matching logical_stage_id>,
        "activity_id": 3639701,
        "opts": [] | [{"key": 1, "value": []}] | [{"key": 1, "value": [404101 | 404102]}],
        "bid": <int in [1, 2**52)>,
        "hero_ids": [614201],
    },
    "stages": {
        "<canonical str(logical_id)>": {"point": <uint32>}  # 0 forced for type==1 normal stages
    },  # max 13 entries
    "notices": [<sorted unique int notice_id in {92910201, 92910301}>],  # max 2 entries
    "origin": "fresh" | "captured" | "missing_legacy",
    "recent_report": None | {
        "attempt": <positive uint64 < pending.attempt (if any) < next_attempt>,
        "bid": <int in [1, 2**52), != pending.bid (if any)>,
        "logical_stage_id": <int>,
        "real_stage_id": <int>,
        "outcome": 1 | 3,
        "point": <uint32>,
        "best_point": <uint32>,
        "film_granted": <0 or cfg.film>,
        "first_reward_status": "none" | "granted" | "indexed" | "inherited" | "unknown",
    },
}
```

Strict type enforcement applies throughout: `bool` is rejected wherever `int` is required (including inside `request`, `identity`, `report`, `receipt_stages`, and `validate`).

---

## 4. State Construction & Cold Render APIs

### `initial(save_id, now, *, provider=None, fresh=False, notices=None) -> state`

- `fresh=True`: sets `origin = "fresh"`. Only accepts `provider=None` or an empty `68181` dict (`{}` / `{"pass_stages": []}`), and `notices=None` or an empty `12119` dict (`{}` / `{"momotalk_list": []}`). Any non-empty provider or notices is rejected.
- `fresh=False` and `provider is not None`: sets `origin = "captured"`. Validates complete `p68_pb.sc_68181` shape (allowing omitted empty repeated `pass_stages`, rejecting extra fields, unknown/duplicate `stage_id`, or `bool`/overflow values). Preserves flower (`404401`) `point` max, records normal stage clears with `point` normalized to `0` (frozen APC compatibility without granting film for historical `8000` points), and preserves known unique configured `notices` sorted from `12119`.
- `fresh=False` and `provider is None`: sets `origin = "missing_legacy"` with empty `stages` (and parsed `notices` if supplied, else `[]`). Progress stays playable via `begin`/`settle`, while unindexed first-clear rewards are withheld conservatively (`"unknown"`).

### `validate(state) -> state`

Strictly validates schema, exact key sets, RFC-4122 UUID4 canonical lowercase format, counter/cross-field invariants, normal `point == 0`, sorted `notices`, `pending`, and `recent_report`, returning a detached deep copy.

### `render(state) -> {"pass_stages": [...]}` / `render_notices(state) -> {"momotalk_list": [...]}`

Both are strictly read-only: they do not clear `pending`, alter `revision`, bump `next_attempt`, or mutate `state`. `render` outputs sorted ascending `{"stage_id": logical_id, "point": point}` rows with normal stage points always `0`.

---

## 5. Gameplay & Notice Transition Semantics

### `entry(state, real_stage_id, activity_id, opts, film) -> logical_stage_id`

Read-only admission check:
- Unique reverse lookup from `real_stage_id` (`52803xx`) via `h09_ash_data.REAL_TO_LOGICAL`
- Requires `activity_id == 3639701`
- Requires `front_unlock_id` cleared when non-zero; requires all 12 normal stages (`type == 1`) cleared for flower stage `404401`
- Requires `opts` to be a `list` matching protobuf repeated `opts_rec`: `[]` or `[{"key": 1, "value": [] | [skill_id]}]`, where `skill_id in {404101, 404102}` and `film >= threshold` (`5` or `60`)

### `begin(state, request, now, film) -> state`

- Requires exact `request` keys `{"real_stage_id", "activity_id", "opts", "bid", "hero_ids"}`, `hero_ids == [614201]`, `1 <= bid < 2**52`, monotonic `now >= last_time`, and `uint64` headroom for `revision` and `next_attempt`.
- Runs `entry(...)` validation first.
- Explicitly allows replacing an existing cold `pending` slot, while rejecting `bid` equal to `pending["bid"]` or `recent_report["bid"]`.
- Sets `pending` with `attempt = old_next_attempt`, increments `next_attempt` and `revision`, and updates `last_time = now`.

### `settle(state, identity, report, now, film, *, receipt_stages=()) -> (state, effects)`

- Requires `pending is not None`, exact strict-typed full match `identity == pending`, valid `report` (`outcome in (1, 3)`, `uint32 elapsed_ms`, `None | uint32 enemy_dead_num`), monotonic `now >= last_time`, `revision < UINT64_MAX`, and strictly sorted unique `receipt_stages` (max 13 valid logical IDs).
- **Normal stage (`type == 1`)**:
  - `outcome == 3`: clears `pending`, updates `recent_report` (`first_reward_status = "none"`, `film_granted = 0`), does not add a clear record or emit `68183`.
  - `outcome == 1`: stores `stages[str(logical_id)] = {"point": 0}`.
    - Not previously in `stages`: emits `sc_68183` (`point: 0`).
      - If `logical_id in receipt_stages`: `first_reward_status = "indexed"`, grants `0`.
      - Else if `origin == "missing_legacy"`: `first_reward_status = "unknown"`, grants `0`.
      - Else (`fresh` / `captured`): `first_reward_status = "granted"`, grants `[{"id": 79, "num": cfg["film"]}]` and `first_receipts = [logical_id]`.
    - Previously in `stages`: emits no `68183` and grants `0` (`"inherited"` for `captured`, `"indexed"` if in `receipt_stages`, `"unknown"` for `missing_legacy`, `"none"` otherwise).
- **Flower stage (`404401`, `type == 2`)**:
  - Accepted on both `outcome == 1` and `outcome == 3`.
  - `actual_point = min(UINT32_MAX, (0 if enemy_dead_num is None else enemy_dead_num) * 100)`.
  - State stores `best_point = max(prev_best, actual_point)`; `sc_68183` notification carries current `actual_point`.
  - `rewards = []`, `first_receipts = []`, `film_granted = 0`, `first_reward_status = "none"`.
- `effects` exact schema:
  `{"rewards": [...], "first_receipts": [...], "notifications": [...], "film_after": film + film_granted}` (overflowing `UINT32_MAX` raises `ValueError("ash-film-overflow")`).

### `read_notice(state, notice_id, now, film) -> (state, effects)`

- Validates `notice_id in {92910201, 92910301}`, monotonic `now >= last_time`, and `film >= threshold` (`30` / `60`).
- Already-confirmed `notice_id`: returns detached unchanged `state` without advancing `revision` or `last_time` and emits empty `rewards` / `first_receipts` / `notifications` (`film_after = film`).
- Newly confirmed `notice_id`: appends sorted unique `notice_id`, increments `revision`, sets `last_time = now`, and emits empty rewards/notifications (`film_after = film`).

---

## 6. Verification Scope

Verified with the pure unit suite (`tests.network.test_h09_ash`) using `qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe -B -X utf8 -m unittest tests.network.test_h09_ash -v` without live game clients, SQLite projectors, or APC scripts; native client/server end-to-end integration stays owned by root.
