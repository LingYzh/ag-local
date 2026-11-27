# RogueTeam Transient Run Facts

Date: `2026-11-14`  
Modules: `v5_server/business/h09_rogueteam_run_facts.py`,
`h09_rogueteam_pool301.py`, `h09_rogueteam_events.py`  
Tests: `tests/network/test_h09_rogueteam_run_facts.py`

## Candidate-Only Gold Accumulator

`run_facts.begin(active)` deep-copies one active run and adds the private
`_intent_gold_gain` field at zero. The field is accepted only inside this
isolated operation candidate. `_add_attr`, `_apply_attr_mod`, and
`_apply_signed_attr_mod` record the actual positive attr 6 delta immediately
before committing the corresponding wallet write. `_add_gold` reaches this
through `_add_attr`, so one gain is counted once. A guarded or clamped write
contributes only the amount that actually reached attr 6; spends and later
clears do not subtract from prior gains.

When an input dictionary does not contain the key, `record_gold_gain` leaves
the legacy helper state shape unchanged. When the key exists, both the
accumulator and increment use exact Python integers in the uint32 range, and
overflow raises before changing the accumulator. `strip(candidate)` returns a
detached state without the key and the validated accumulated amount. The
transient field is never a wallet, a run history row, or persisted mode state.

Local cumulative-gold policy counts real positive in-run acquisitions, excludes
the configured starting balance, and keeps past acquisition totals after
spending or the native disaster-node gold wipe. APC settlement of remaining
gold is not an acquisition fact.

## Derived Facts

`facts(before, after, frames, gold_gain, tactic_facts)` requires matching save
and run identities and an after-state with no transient gold key. It reads
only true `88021` `opt=1` acquisition rows. Reacquisitions remain repeated in
the program list for cumulative counters; rare upgrades (`opt=3`), removals
(`opt=2`), and presentation-only `88205` frames are not acquisitions. Empty
protobuf repeated fields may be omitted in cold decoded output. Unknown row
fields, unknown item IDs, malformed frames, and bool-as-int values fail closed
without mutating inputs.

Illustrated permanent item facts include only native type 1, 3, and 4 item IDs.
Type 5 tactics stay in the run bag. Event facts include only newly entered
native 49 event roots. The trusted tactic helper must provide the one genuine
first-activation camp/item pair; this parser does not infer activation from
inventory or from an already active camp. Task/achievement claim flags and
wallet writes remain owned by the outer transaction writer.

## Verification Boundary

The focused tests use actual pool301 helpers for immediate and room-entry gold,
real event option effects for event gold, and the existing configured-reward
Tape driver plus Codec-decoded frames for cold acquisition parsing. These are
deterministic reducer fixtures; they do not claim live client or native-game
verification. The reducer core and facade are integrated separately: the
facade owns candidate creation, stripping, strict active admission, and the
single task-fact reducer call.

Run the focused tests with the repository interpreter:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_rogueteam_run_facts tests.network.test_h09_rogueteam_pool301 tests.network.test_h09_rogueteam_events tests.network.test_h09_rogueteam_configured_rewards
```
