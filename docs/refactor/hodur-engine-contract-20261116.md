# Hodur pure engine contract (version 1)

This document specifies the bounded pure business engine in
`v5_server/business/h09_hodur.py`. The implementation follows the root
decisions in `hodur-engine-design-20261116.md`, the static runtime evidence in
`hodur-runtime-evidence-20261116.md`, the static catalog contract in
`hodur-data-contract-20261114.md`, and the frozen APC503 behavior where those
decisions explicitly retain it. The engine imports only the in-memory static
catalog API in `h09_hodur_data.py` and the Python standard library.

## Public API

- `init(save_id, now, *, origin="fresh", captured=None)` returns a detached
  version 1 state. `save_id` must be a canonical lowercase UUID string and
  `now` a strict integer from 1 through `0xffffffff`.
- `validate(state)` validates the exact finite DTO and returns `True`.
- `render(state)` returns a detached native `sc_89421` data object.
- `normal_entry_plan(state, activity_id, stage_id)` and
  `challenge_entry_plan(state, activity_id, stage_id, team, affixes)` return
  read-only entry plans.
- `apply(state, action, body, now)` returns
  `(detached_new_state, detached_effect)`. Invalid inputs raise `HodurError`;
  no input is modified.
- `get_contract`, `get_native_projections`, chapter/stage/event/option/battle/
  buff/affix getters, and `get_resident_tasks` return detached catalog data.

`RULES_DOCUMENT` and `RULES_SHA256` identify the versioned local policy and the
static catalog data digest it was built against.

## State shape and limits

The exact top-level keys are `version`, `save_id`, `revision`, `last_time`,
`origin`, `normal`, `challenge`, `pending`, and `last_resolution`. Version is
1; `origin` is `fresh`, `captured`, or `missing_legacy`. Revisions, timestamps,
generations, HP, and scores are strict unsigned 32-bit integers (Python bools
are rejected as integers). Battle IDs are caller supplied positive unsigned
64-bit integers. State and each effect are limited to 128 KiB of canonical
JSON.

There are exactly three ordinary records keyed by chapter strings `"1"` to
`"3"`. Each stores its integer chapter ID, generation, current option IDs,
normalized HP rows, configured stage ID to result (`0` or `1`) map, and
`events_ever`. A clear map key records historical presence even when its value
is zero. Each current option is a configured option for the chapter and at
most one option per event is selected in a run.

The single challenge record stores `active`, generation, an optional bounded
`resume_blocked` reason, affix IDs, normalized HP rows, the current score map,
four-stage best scores, best settled total, best completed affix count,
last pre-battle status, last stage/result, four score parts, and a retry-stage
marker for an abandoned retry entry. The score map is a positive-score prefix
of the four configured stage IDs unless an imported partial run is explicitly
blocked from resuming.

`pending` is either null or one attempt record. It binds a SHA-256 token to the
save UUID, current state revision, caller battle ID, activity/chapter/stage,
domain generation, team references, affixes, pre-battle HP, and retry flag.
Starting another accepted entry replaces the pending attempt. Only the current
token may resolve it. `last_resolution` retains at most the most recent normal
or challenge result; the engine does not keep a battle-ID journal.

## Capture inputs

Normalized capture input is an object with optional `normal` and `challenge`
members. `normal` is keyed by chapter string and accepts the same normal record
fields, except `chapter_id` may be omitted. `challenge` accepts the challenge
record fields; legacy `run_id` and `revision` may also be present and are not
used as engine tokens. Missing normalized fields receive finite defaults.
Captured stage keys, result values, options, HP, event history, scores, and bests
are validated against the native catalog before state is returned.

The exact data object returned by `render` is also accepted as `captured`. The
native response preserves all ordinary chapter keys/results, options and HP,
plus challenge team, affixes, scores, per-boss bests and settled best total.
Because native `sc_89421` does not expose private challenge generation,
active/run identity or last attempted stage, any captured challenge showing
current team, affixes, or positive current scores is retained as current-run
evidence and marked with
`captured-challenge-private-attempt-context-unavailable`. Entry planning
rejects that run with this concrete reason. `challenge_settle` remains allowed
and preserves the known current total and bests before clearing the run.

When the provider is absent, initialize with `origin="missing_legacy"`. The
engine leaves history and bests empty, keeps that origin, and does not treat
unknown history as complete. The first accepted action can create new local
current-run facts; `init` and `render` themselves do not award, claim, or
persist anything.

## Action contract

All IDs and result fields require exact integers; unknown body keys are
rejected.

| Action | Body | State transition and effect |
| --- | --- | --- |
| `normal_select` | `activity_id`, `chapter_id`, `option_id` | Enforces historical chapter access, event ownership, one choice per event/run, and configured condition-stage result `1`; appends the choice and event-ever fact. Returns local ACK data `{result: 0, round: current_option_count}` without a `89421` push. |
| `normal_reset` | `activity_id`, `chapter_id` | Clears current options and HP, changes each existing stage key to result `0`, preserves those keys and `events_ever`, increments generation, and invalidates the pending attempt. Returns `{result: 0}` without a `89421` push. |
| `normal_begin` | `activity_id`, `stage_id`, `battle_id`, optional `team` | Checks chapter history by previous-stage key presence, same-run previous result `1`, and event option/condition gates. Normal stages use the configured battle-only trial references (currently standard `236`). Saves a pending token; it does not create progress. |
| `normal_result` | `token`, `result` (`0`/`1`), optional normalized `hp` rows | Requires the pending token. A win records result `1`, updates optional normalized HP, and pushes `89421` only if visible progress/HP changed. A loss records no stage clear and sends no Hodur push. |
| `challenge_begin` | `activity_id`, `stage_id`, `battle_id`, `team`, `affixes` | Requires all eight ordinary stage keys before a new challenge. Challenge begins at boss 1; an active run locks affixes and accepts the score-prefix next stage, most recent failure, or most recent successful stage replay. Team references are positive unique numbers; ownership, trial expansion, roster aliasing and hero identity are adapter work. Stores the attempt and pushes `89421` before generic battle entry. |
| `challenge_result` | `token`, `result` (`0`/`1`), `hp` rows, optional `battle_time`, `total_hitted_num` | Requires one normalized HP row for each attempt team reference. Carries HP and preserves dead bench rows. A win records current score, boss best and score parts; a loss records no score. Both update last status and push `89421`. |
| `challenge_settle` | `activity_id` | Allows early settlement of an active run, sets best total to max(previous best, current score sum), retains boss bests and completed-affix best, clears current-run data and invalidates the token. Returns `{result: 0}` with no `89421` push, matching the client's cached score behavior. |

The effect object always contains `action`, `changed`, `response`,
`push_89421`, `task_lower_bounds`, and `pending_token`. A push is the native
89421 payload data object, not an encoded transport frame. The caller controls
frame ordering, durable receipts and transaction boundaries.

`task_lower_bounds` contains only lower bounds derived from actual resident
task rows 60529–60532 and historical normal stage-key presence. In particular,
a retained reset key with result `0` still supplies the native history-based
lower bound. The engine never returns grants, claims, invented limited tasks,
or point rewards.

## Rendering and scoring

`render` emits all three native ordinary chapter rows and one chapter 4
challenge row. Ordinary boss rows appear only for configured keys already
present, including result `0`. Challenge always emits the four configured
boss rows, with current `score` and retained `max_score`; row presence does not
mean the boss was cleared. Current score parts are exactly four integers.

Challenge scoring deliberately reproduces the frozen
`private_reward_calibrated_v1` local compatibility rule, not an official
formula: each dimension starts at `ceil(800000 / 16) = 50000`; time and hit
bonuses follow the frozen contract limits; the four-part sum is multiplied by
`100 + sum(affix points)` and integer-divided by 100. Only `battle_time` and
`total_hitted_num` are inputs. No combo/mechanism telemetry or reward
threshold behavior is invented. Score alone never grants inventory.

## Verification boundary

`tests/network/test_h09_hodur.py` exercises pure fixture transitions against
the pinned in-memory catalog: all eight ordinary stages and seven event
choices, reset/history split, resident lower bounds, four-boss scoring and HP
carry, failure/retry/replay, early settlement, captured-state handling, stale
tokens, strict inputs and detached results. These tests do not run the game,
Lua, SQLite, the runtime service, native client victory, or transport framing.
Runtime registration, source lists, schema, persistence integration and final
native acceptance remain root-owned.
