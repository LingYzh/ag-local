# RogueTeam Window Actions Contract

Date: `2026-11-14`  
Module: `v5_server/business/h09_rogueteam_window_actions.py`  
Tests: `tests/network/test_h09_rogueteam_window_actions.py`

## Ownership and API

The module is a pure dispatcher for the native `claim`, `reroll`, `floor`, and
`plot` requests. Its public reducer is:

```python
apply(active, action, body, collection, cross_run_context, tape)
    -> (candidate, effect, frames)
```

The caller supplies the admitted active state and one exact
`h09_rogueteam_random.Tape`. Existing engine reducers own every state
transition. The helper owns no SQL, clock, history, grant, wallet, or internal
randomness. It does not mutate `active`, `body`, `collection`, or
`cross_run_context`; the caller-provided Tape records only the choices needed
for this action. `_intent_gold_gain` is passed through the reducer candidate
without being stripped or added to statistics here.

`effect` is returned unchanged from the underlying reducer. Floor navigation,
ending re-render, and plot confirmation return `None`. Successful output has
exactly one action ACK: `88201` for claim, `88203` for reroll, `88009` for
floor, and `88219 result=0` for plot. Reroll places its new `88015` and `88013`
frames before `88203`.

## Exact Native Bodies

| Action | Request body | Strict checks |
| --- | --- | --- |
| `claim` (`88200`) | `event_id`, `param_arg` | Both are exact `int` uint32 values; no extra or missing fields. `bool` is rejected. |
| `reroll` (`88202`) | `event_id` | Exact uint32 body; only event ID `1` is supported. |
| `floor` (`88008`) | `sign` | Exact uint32 body; only `1`, `2`, or `3`. |
| `plot` (`88218`) | empty object | Any field is rejected. |

`param_arg` first matches an actual ID in the currently offered candidate list.
Otherwise, a value from `1` through the current list length selects that
1-based position. No arbitrary ID or zero-index fallback is accepted.

## Claim Dispatch

The validated current pending head determines the native event ID:

| Pending head | `event_id` | Reducer |
| --- | ---: | --- |
| Treasure reward | `1` | Configured source: `claim_configured_reward`; source-less legacy: `claim_battle_treasure` |
| Relic reward | `2` | Configured source: `claim_configured_reward`; source-less legacy: `claim_battle_relic` |
| Mechanism | `11` | `claim_threshold_mechanism` |
| Recruit | `3` | Rejected here; recruit claim remains owned by the later recruit action integration |

The engine validates pending owner identity, revision, and candidate membership.
Other head kinds cannot be claimed through this request, and `recruit` is
explicitly left unsupported in this helper.

Configured reward processing prepares a relic intent once when the selected
item is a relic. It then asks `configured_followup_reward_domain` for the real
post-claim follow-up domain, samples exactly that domain through
`preparation.sample_candidates`, and calls the configured claim reducer once.
Program follow-ups use the program weighting rules; relic follow-ups use the
relic domain. Source-less legacy rewards keep their existing payload and call
their actual legacy reducers; this helper never rewrites them to add a
configured `source`.

One exact `RunDecisions(tape)` instance is supplied to the engine's
`mechanism_choices` and `finish_intent` arguments where supported. A stored
window `step_gain` is consumed by the reducer and is not drawn again.

## Reroll and Floor Boundaries

Reroll requires the current treasure reward head and a positive reset-point
balance. It samples the same number of choices as the visible window from the
complete unowned type-4 pool. A configured `primary` source keeps the room's
minimum tier: normal `1`, elite `2`, boss `3`. Configured event-program and
`tech_10399` sources use the complete unowned program pool. Source-less legacy
windows derive their floor from the actual room; ordinary event rooms use the
full unowned pool. The existing controls reducer applies the one-point cost,
new pending revision, and reset attributes.

For `88008 sign=1`, a completed ordinary floor `1` or `2` prepares the next
real floor graph with the supplied Tape, advances through `advance_floor`, and
uses `next_floor_notifications`. In `ending_plot` and `ready_settle`, sign `1`
only replays `ending_next_notifications`; state and Tape stay unchanged. Signs
`2` and `3` are passed to `switch_story_map`, which validates and consumes the
bound story-map marker and supplies the response frames.

`plot` calls `confirm_configured_ending_plot`; only the real
`ending_plot` phase is accepted. It returns `88219 result=0` once. A repeated
plot action on `ready_settle` is rejected by the engine.

## Verification

The tests construct disposable states from the repository's actual configured
and legacy run helpers. They cover exact request shapes, candidate ID/index
selection, pending owner and event-ID mismatches, configured `tech_10399` and
`relic_1310017` follow-ups, two/one/zero remaining mechanism domains, paid
elite rerolls, floor advance and story-map switch, configured plot confirmation,
input immutability, and Tape replay without external RNG.

Run the focused checks with the repository interpreter:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_rogueteam_window_actions
```

These checks establish pure reducer behavior. They do not claim live socket or
native client verification.
