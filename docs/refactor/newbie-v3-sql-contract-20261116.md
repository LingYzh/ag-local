# Modern newbie v3 SQL acceptance contract

This document records the disposable authenticated SQL acceptance path for
modern newbie v3. The design baselines remain
[runtime design](newbie-v3-runtime-design-20261116.md) and
[claims design](newbie-v3-claims-design-20261114.md).

## Fixture and boundary

The integration fixture is generated through `build_modern_fresh_save` with
the pinned V11 policy and V9 preset. It borrows the existing offline SQL
authentication harness, but replaces its legacy builder call before generating
the save. It never converts a V10 seed into a V11 seed. The old policy10
compatibility case uses its own existing V10 fixture and keeps commands
59001/59002.

Each RPC uses the authenticated account plan, protobuf `Codec`, encoded and
decoded outer client/server frames, and the original SQLite writer. The
fixture clock advances only the application clock. Battle settlement uses a
disposable in-process `BattleEndpoint` and explicit synthetic accepted
`PrologueReport` packets; this is not evidence from a native client, live UDP
socket, production service, or real gameplay session. SQL, body, and frame
failure cases use separate generated saves and discard the failed fixture.

## Covered behavior

| Path | SQL acceptance |
| --- | --- |
| Skip-prologue login | The authenticated first-login timestamp activates 59011. It starts with zero sign, level, and point claims. The actual role and published task owners each contain 91 main tasks and one offer. Login emits 59011 before 10201. No sign, level, or point claim receipt is created. |
| Ordinary fresh save | 59011 starts dormant with `trigger_time=0`. The test begins with no chapter rows and settles stages 1030001 through 1030007 in order through 54030, accepted in-process UDP opcode 130/132, and 54032. The accepted `chapter_mainline_clear` for 1030007 supplies the activation timestamp. Its full 59011 provider push precedes 54033; cold authenticated replay preserves the active provider and owned state. |
| First sign claim | Valid profile RPCs 32012/32014 update signature and public hero selection. The first configured hero is checked against the original `h08_hero_choice.first_hero_acquisition` result, including the complete owned hero and 32009 profile projections. The actual asset notification precedes 59013 ACK and full 59011. The permanent receipt key includes save UUID, family, and ordinal; its payload, source stream sequence, and mutation provenance are checked. |
| Repeated sign | A reconnect first settles and records the one real `canteen_recovery` observe row caused by the new hero. A same-day repeated sign then returns result 2 with an empty reward and no global state or write change. Cold authenticated replay preserves the settled baseline. |
| Fourteen sign slots | The fixture clock advances by one game day per claim; no system clock or save progress is edited. All fourteen configured slots are claimed in order. Actual rewards and per-slot permanent receipts are checked. Cold replay forbids history iteration and prefix hashing, bounds tail reads to three, records zero writes, and runs offline confirmed reconstruction. |
| Eligibility failures | The authenticated task projection reports actual level 11. No main task is ready or claimed. Level 20, level 60, and progress-tier requests are rejected without state or asset writes. |
| Activation failure atomicity | Separate skip-false saves each settle real stage progress for 1030001–1030006, accept a stage-1030007 report, then inject 59011 body, frame, or SQLite commit failure. Each failed settlement leaves the saved state unchanged and the battle unsettled. |
| Adoption/sign failure atomicity | Separate fresh saves inject body, frame, or SQLite failure during initial adoption and first sign claim. The failed save is compared with its pre-operation snapshot and is not reused. |
| Legacy compatibility | A separate policy10 fixture still emits 59001, omits 59011, and accepts 59002. |

The complete test list is in
[test_h09_newbie_v3_sql.py](../../tests/network/test_h09_newbie_v3_sql.py).

## Not covered by this SQL file

- A naturally prepared duplicate sign hero was not available in the fresh
  baseline. The tested first acquisition uses the configured raw hero grant;
  duplicate-to-18-fragments remains unverified end to end here.
- The bounded fresh path reaches actual level 11 only. It verifies that
  level-20 and level-60 claims reject without writes, but it does not verify a
  successful natural level-20/60 claim or level-60 servant UID allocation.
- Only the sign receipt family is written by this SQL file. Successful level
  and progress receipt creation, typed source references, and successful
  eligibility paths for those two permanent families remain unverified here.
- This file has no claimed main-task prerequisite for a progress reward and no
  ready-but-unclaimed-only fixture. Its progress request is rejected at actual
  level 11 with no tasks ready or claimed. Do not treat this as SQL evidence
  for the separate ready-versus-claimed distinction.
- The task-to-offer route (including task 6001 and offer 110001) is not part of
  this file's assertions.
- No native client battle was run. The stage chain uses explicit synthetic
  `PrologueReport` messages in the disposable endpoint.

## Focused command

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_newbie_v3_sql -v
```
