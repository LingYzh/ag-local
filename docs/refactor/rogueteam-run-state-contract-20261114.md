# RogueTeam Bounded Run State and Start/Settle Intents

Date: `2026-11-14`  
Modules: `h09_rogueteam_run_state.py`, `h09_rogueteam_run_actions.py`, `h09_rogueteam_intents.py`  
Tests: `tests/network/test_h09_rogueteam_run_state.py`, `tests/network/test_h09_rogueteam_run_actions.py`

## Bounded State and V1 Compatibility

Version 2 is the exact bounded DTO declared by `run_state.STATE_FIELDS`: the outside state, one current configured run, finite cumulative stats, newly illustrated items, and at most one recent settlement report. Metadata is closed to `_next_run`, `single_cast_max`, and `active`. There is no unbounded run history in the DTO.

The existing version-one outside-only DTO remains a separate closed reader. Read and validation do not upgrade it. An explicit run mutation calls `run_state.upgrade`, validates the complete V1 state, adopts finite lower bounds from the supplied current task and achievement snapshots, then writes the V2 candidate. The input stays detached. An explicit configured start always uses `force_configured=True`; its run-local `single_cast_max` starts at zero while the adopted historical maximum stays in the global metadata and stats.

The exact run-action context has seven fields: `item70`, `item71`, `indexed_points`, `owned_hero_ids`, `indexed_runs`, `task_rows`, and `achievement_rows`. It is supplied by the outer owner; this module does not look up actual balances, ownership, indexes, tasks, or achievements. IDs and rows are validated against finite rules. Ordinary heroes must be present in the supplied ownership set; each trial reference must match one of the four fixed standard-ID/hero-ID pairs. Starting a run never permanently grants its trial identity or any reward.

## Intent Boundary

`run_actions` dispatches `start` and `settle` through the existing `intents.prepare_intent` / `intents.apply_intent` API. It remains a pure transition layer: no SQLite connection, wallet/profile grant, wall clock, or replay RNG. Start preparation uses the caller's seeded RNG to record a bounded `Tape`; apply consumes that recorded tape only.

Run-action events have the original closed intent fields plus `after_sha256` and `effects_sha256`. These bind the exact resulting state and complete pure effects, so replay checks state/context/policy, exact random domains and token consumption, and the prepared outcome. The older `technology` and `point_claim` actions retain their existing envelope. Run effects expose costs, rewards, provider commands, mode frames, run receipts, and derived task/achievement targets; the outer transaction remains responsible for frame preflight, CAS, actual grants, indexed ownership proofs, and permanent receipts.

## Run Identity and Settlement

`metadata._next_run` is monotonic. The active run must be `_next_run - 1`. A recent report must use a lower run ID than any active run. Start rejects a run ID already present in the bounded `indexed_runs` snapshot and preserves an older recent report while opening a newer run.

Settlement uses the active configured run only. A non-final active run can explicitly settle as an abandonment report; an ending-plot or ready-to-settle run must use the configured ending settlement path. It creates the exact bounded wire report and a `rogueteam_run` receipt plan for `(save_id, template_id, run_id)`. The pure DTO retains only the current recent report; permanent deduplication of older reports belongs to the outer indexed receipt store.

A zero-room configured run has zero base/final score, a zero point delta, and no 70/71 grant rows. Repeating settlement is a no-op only when the current recent report's run ID appears in `indexed_runs`; it returns the report with `changed=False` and leaves state revision, state time, costs, rewards, task targets, achievement targets, and receipts unchanged. The supplied wallet snapshot is read-only and remains untouched.

An active run ID already in `indexed_runs` cannot be settled again. The caller must not use an earlier run's index entry as proof for a newer run. The newer run gets its own monotonic ID and its settlement receipt key; after settlement, only that newer report occupies `recent_report`.

## Verification Boundary

The run-action tests cover a normal owned hero and all four exact trial references, V1-to-V2 adoption from task/achievement snapshots, seeded start-Tape replay while RNG/SQL/clock/grant entry points are forbidden, strict context/body/ownership rejection, event digest and Tape tampering, zero-room settlement, indexed duplicate no-op, and monotonic run IDs/receipt keys.

These are isolated pure reducer tests. They do not register a network RPC, access the SQLite writer, prove that the caller's supplied wallet/ownership/index snapshots are genuine, or claim native client/game verification. The SQL owner still has to commit the new DTO, wallet changes, task/achievement state, and permanent run receipt atomically.

Run the focused tests with the repository interpreter:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_rogueteam_run_state tests.network.test_h09_rogueteam_run_actions
```
