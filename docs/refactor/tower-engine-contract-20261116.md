# Tower finite engine contract

## Boundary

`v5_server/business/h09_tower.py` is a deterministic, in-memory reducer for
the fixed-client type-7 Tower catalog in `h09_tower_data.py`: 20 native areas
and 200 native floors. It imports no service, database, runtime state, RNG,
files, or clock. A caller supplies the save UUID, initial timestamp, and each
action timestamp. A later battle owner supplies the settlement outcome; this
module neither runs combat nor verifies that outcome.

Team IDs are syntactically checked only. Ownership, trial/NPC eligibility,
battle leases, actual item/hero/equipment/servant grants, permanent battle-ID
indices, first-clear receipts, task progress, and atomic save commits belong to
their future owners. Reward rows in an effect are copied exactly from the
frozen deterministic drop catalog. They are declarations, not grants. The
engine does not invent currency, inventory, EXP, stamina, stars, random rewards,
or a repeat-clear economy.

## Public API

```python
init(origin, provider41001=None, *, save_id, last_time=0) -> state
validate(state) -> detached_state
render(state) -> detached_41001_provider | None
entry_plan(state, stage_id, user_level) -> detached_plan
apply(state, action, body, now) -> (state, effect)
get_frontiers(state) -> detached_frontiers | None
get_pending(state) -> detached_attempt | None
get_last_resolution(state) -> detached_resolution | None
```

`save_id` is canonical lowercase UUID4 text supplied by the caller. The
reducer does not generate UUIDs. `last_time` is an exact uint32; its initial
value may be zero. For `apply`, `now` must be an exact positive uint32 and must
be greater than or equal to the state's `last_time`. Equality is allowed. Every
accepted begin and settle stores `now` in `last_time`; rejected calls leave
inputs unchanged. The pending token includes the accepted begin time, and a
resolution records the accepted settlement time as `settled_time`.

All integer fields reject bool. IDs and revisions use their declared unsigned
widths. State, action bodies, provider input, and each emitted effect are
bounded to 128 KiB.

## Progress DTO

The `41001` provider is the full object:

```python
{"info_list": [{"area": 4010101, "stage": 4010001}]}
```

Each row has exactly `area` and `stage`, is unique by area, and has native
membership. `stage == 0` represents an existing but unstarted area and
round-trips as zero; it proves no clear. A positive stage represents its
complete native per-area prefix. Unknown areas, foreign stages, duplicate
rows, extra keys, and oversized inputs reject. Output rows are emitted in
ascending area order.

The finite state's `frontiers` field is a dictionary keyed by canonical
decimal area strings:

| Origin | `provider41001` at init | State `frontiers` | `render` result |
| --- | --- | --- | --- |
| `fresh` | `None` | `{}` (known zero progress) | `{"info_list": []}` |
| `captured` | required full provider object, possibly empty | captured string-key dictionary | full provider object |
| `missing_legacy` | `None` | `None` (unknown) | `None` |

Unknown legacy progress cannot enter a stage or produce a first-clear effect.
It is never projected as an empty provider. A captured zero row is preserved
without being treated as cleared. Existing positive frontiers are preserved,
and completed floors cannot be replayed.

## State DTO version 1

The exact state keys are `version`, `save_id`, `revision`, `last_time`,
`origin`, `frontiers`, `pending`, and `last_resolution`. Version is exactly 1;
revision is uint64; `last_time` is uint32. Validation returns a detached copy
and rejects unknown fields rather than dropping or reinterpreting them.

There is at most one pending attempt and one most recent resolution. Begin
increments revision and binds its pending SHA-256 correlation token to the
save ID, revision, battle ID, stage, area, hero IDs, user level, frontier
before entry, and `begin_time`. The token is a correlation value, not proof of
a battle or an authentication secret. A new begin may replace an abandoned
pending attempt; its old token then becomes stale. A pending battle ID and the
immediately last resolved battle ID cannot be reused. Older battle IDs are
outside this bounded reducer's memory; the later adapter must consult the
permanent SQLite battle index and first-clear receipt in its atomic CAS.

Revision increments are checked before mutation. Begin reserves room for its
following settlement revision. A pending attempt cannot be created if
settlement would overflow uint64. External rollback cannot be detected without
the caller's current revision/CAS; the reducer prevents its own frontier
rollback and rejects stale tokens, while the persistence adapter owns external
rollback detection.

## Actions and effects

`apply` takes the action name and exact body as separate arguments. `action`
is exactly `"begin"` or `"settle"`.

Begin body keys are exactly `stage_id`, `battle_id`, `hero_ids`, and
`user_level`. Stage ID and battle ID are positive; battle ID is uint64. Heroes
are one to three unique positive uint64 own IDs, and level is 1 through 100.
This is syntax validation only; it does not establish hero ownership.

Settle body keys are exactly `token`, `outcome`, `elapsed_ms`, and `dead_count`.
Only outcome 1 (win) and outcome 3 (loss) are accepted. Elapsed milliseconds
and dead count are uint32. Settlement must match the active token. A loss
clears the pending attempt and records the resolution without progress,
provider, clear fact, or rewards. A win advances exactly the next floor in
that area's frontier and emits the exact deterministic drops, a domain clear
fact, and the updated full provider:

```python
{
    "action": "settle",
    "changed": True,
    "pending_token": None,
    "provider41001": {"info_list": [{"area": 4010101, "stage": 4010001}]},
    "rewards": [...],  # exact frozen deterministic drop rows
    "clear_fact": {
        "kind": "tower_stage_clear",
        "area_id": 4010101,
        "stage_id": 4010001,
        "battle_id": 1,
    },
}
```

Begin effects contain `action`, `changed`, `pending_token`, and an empty
`rewards` list. Loss effects contain `action`, `changed`, `pending_token=None`,
and empty `rewards`. `response` is omitted because this pure contract defines
no response payload. Inputs remain unchanged; state, provider, frontier,
effect, and getter outputs are detached.

## Entry policy

`entry_plan` uses the exact native stage level and frozen APC graph level,
chapter prerequisites, pre-stage prerequisites, and availability edges. It
also requires the stage to be exactly the next floor in its own area's
`section_id_list`; completed floors are rejected. Clearing one area does not
clear or unlock another area's frontier. The frozen
`StageAvailabilitySnapshot.available` / `after_stage_clear` implementation
confirms this local policy: cleared Tower stages are unavailable for replay,
and a stored per-area frontier advances only forward. The reducer does not
walk through merely available graph nodes to unlock their successors.

For a well-typed known stage and level, a denied plan is a value with
`allowed` false and stable `reason` (`level-too-low`, `progress-unknown`,
`stage-already-cleared`, `frontier-gap`, or `dependency-not-cleared`). Unknown
or malformed identifiers raise `ValueError`. `apply(..., "begin", ...)` uses
the same plan and rejects denied entry.

## QA boundary

`tests/network/test_h09_tower.py` plays all 200 floors in native per-area order
with synthetic hero IDs and synthetic outcomes. It also covers captured and
unknown progress, stage-zero rows, duplicate/failed/retry/stale results,
clock/token/revision boundaries, and detached inputs. These are pure reducer
checks, not native battles, ownership checks, actual rewards, or natural
SQLite receipts. `test_h09_tower_data.py` separately verifies native source
pins, native memberships, frozen graph rows, and deterministic drop rows.
