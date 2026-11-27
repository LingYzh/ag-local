# Local PC Newbie v3 Completion Contract

This contract documents the isolated local completion policy in
[`h09_newbie_v3_completion.py`](../../v5_server/business/h09_newbie_v3_completion.py)
and its focused tests in
[`test_h09_newbie_v3_completion.py`](../../tests/network/test_h09_newbie_v3_completion.py).

## Scope

This policy applies to the local PC offline experience. Guild and joint
operations remain closed in single-player. The six social tasks below do not
block graduation, and this helper does not open, simulate, or award anything
for those modes.

The existing pure claims reducer
[`h09_newbie_v3.py`](../../v5_server/business/h09_newbie_v3.py) remains
unchanged, including its 315-task contract and
`RULES_SHA256 = 72a43fe4d983ec665b42784db8a90655a98fba48f52d54a98f379249db6dcc8f`.
The new helper wraps its `graduate` API and preserves its validation and
successful 315-task result.

## Task Policy

The curriculum remains the native 315 task IDs. This local policy excludes
exactly six IDs from its graduation requirement:

| Task ID | Native condition | Local policy |
| ---: | ---: | --- |
| 160198 | 903 | Excluded; guild creation or joining is unavailable offline |
| 172175 | 902 | Excluded; joint operation boss reward is unavailable offline |
| 172176 | 902 | Excluded; joint operation boss reward is unavailable offline |
| 172250 | 902 | Excluded; joint operation boss reward is unavailable offline |
| 172251 | 902 | Excluded; joint operation boss reward is unavailable offline |
| 172252 | 902 | Excluded; joint operation boss reward is unavailable offline |

The remaining 309 curriculum IDs are `REQUIRED_TASK_IDS`. The helper checks
the six native conditions through the existing task catalog getter and binds
its rule digest to the current task catalog and newbie-v3 data hashes. The
separate 15 offer tasks are not part of this pure helper; the outer runtime
must continue to require all 15 actual offer claims.

`completed_task_ids` means IDs that the task owner has actually claimed
(`complete_flag = 1`). A task that is only ready or has sufficient progress is
not a claim. The helper accepts only a strict ascending ID list or tuple. It
does not read task rows, infer claims from readiness, or append excluded IDs
to the caller's input.

## Graduation Behavior

`graduate(state, completed_task_ids, now)` first calls the original
`h09_newbie_v3.graduate` with the exact input. This retains the original state,
timestamp, strict integer, duplicate, ordering, expiry, rollback, and 315-task
validation. If the original reducer graduates successfully, its exact state
and effect are returned unchanged.

The local 309-task path runs only when the original call returned unchanged
and all of these conditions hold:

- Every one of the 309 required IDs is present as an actual task claim.
- The newbie activity is active at `now`, and `now > trigger_time`.
- All 14 sign claims, all five level claims, and all seven point claims are
  present. Unknown sign or level history remains unknown and cannot qualify.
- The revision is below the uint64 maximum.

On success, the helper validates and returns a detached state with
`completed_time = now - 1`, `last_time = now`, and `revision = revision + 1`.
It copies the original unchanged graduate effect and changes only
`changed = true`; rewards, receipts, and response stay empty. No input state,
task rows, task counters, or claim lists are modified. No rewards or receipts
are created.

An incomplete requirement or inactive activity returns the original reducer's
unchanged state and effect. Inputs rejected by the original reducer keep its
same exception type and message. In particular, a full 315-ID call keeps the
original reducer's exact success, no-op, or error behavior.

## Runtime Boundary and Pins

The helper performs no QA file reads, clock reads, random calls, network or
database access. It adds no state fields, does not modify task definitions or
completion flags, and does not call the original reducer with synthesized IDs.

Pinned rule inputs:

- Original newbie-v3 claims rules: `72a43fe4d983ec665b42784db8a90655a98fba48f52d54a98f379249db6dcc8f`
- Newbie-v3 data: `ef96576d47e35202f78a3269ce813270893d4f81f90f8927aaa90c4416690140`
- Task catalog: `cf08c468199674802c1b92aaad956d51ebf9166c2e07f961dbe8ffb91645056f`
- Completion helper rules: `ca2b897d571939a12247ae0c66a4dc229d491e6ae2a746f0bfd986452cf155f4`

## QA

Focused command run from `D:\ag-local`:

```powershell
& '.\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_newbie_v3_completion tests.network.test_h09_newbie_v3 tests.network.test_h09_newbie_v3_data -v
```

Result: 23 tests passed, covering the exact six exclusions and native
conditions, the 309-task completion, missing claims, unknown history, strict
validation parity, max revision, unchanged 315-task behavior, and source
contract hashes.
