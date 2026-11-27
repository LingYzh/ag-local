# Skuld SQL integration contract (2026-11-14)

## Evidence boundary

`tests/network/test_h09_skuld_sql.py` uses the policy10 disposable SQLite fixture
through `_borrow_policy10_fixture`; the test case is composed without importing
or inheriting another `TestCase`. It exercises the fixture's authenticated
10200 login, protobuf `Codec`, client and server outer frames, ordered role
transactions, unique typed receipts, and cold SQLite reconstruction.

Normal Skuld battles enter through the real TCP RPC handler. The test then
submits synthetic opcode-130 readiness and opcode-132 `ModeReport` payloads to
the real in-process `BattleEndpoint._application`, followed by the authenticated
54032 settlement callback. Story nodes use the locally supported 54034 → 54035
lease and 54032 callback with APC-compatible automatic success. These are
disposable SQL/RPC checks; they are not native-client gameplay evidence.

## Natural route and grants

The route is ordered from each node's `pre_id` dependencies. It covers all 36
configured nodes: 14 tag-2 story battles, normal type-602 nodes 1002/1006/1026,
and 19 puzzle nodes. Normal teams use the nonzero second element of each native
`hero_list` pair and current common fields (`type=602`, logical node destination,
activity 321201, one battle, index 0, battle_vs 305, default Mimir, and empty
options). Every first clear is correlated with the configured rewards and one
permanent `skuld_first` receipt keyed by
`['skuld-first-v1', save_uuid, node_id]`.

The contract checks the 100 item-76 route total, no deduction on point claims,
no trial hero IDs added to permanent ownership, and no wallet changes beyond
configured node rewards. The unrelated activity-point provider 60201 also
remains unchanged by Skuld progression and claims. Archive state is derived
from completed nodes: each
new archive is sent as a 24045 delta, initialization sends 24051/24043, and
live mark, puzzle, and settlement callbacks do not send a full 24051 snapshot.
Existing non-Skuld archive IDs remain present in 24043.

The SQLite projector replay path retains the exact Skuld private-rule allowlist
and DTO size guard. `skuld_story` leases use the story lifetime and settle via
the 54032 callback without a UDP report. Cold initialization synchronizes the
item-76 provider view from the accepted balances/sources before validating the
Skuld state; the strict provider equality check remains enabled. Repeated
settlement returns a single 54033 with an empty reward presentation list and does not
mutate the cached successful response.

All ten naturally eligible 321201 point tiers are claimed through 60054. The
response and 60107 receipt notification are checked, as are original grants to
32009 profile assets and 17009 materials. The test then selects the granted
icon and a profile sign through the supported 32032 and 32012 RPCs and confirms
later Skuld mark/entry writes preserve those profile changes. Repeated puzzle
completion may advance `times` without another first-clear grant; a repeated
mark succeeds without a durable write; cached settlement returns only 54033,
does not repeat the original reward presentation, and performs no second grant.

The default 321001 parent activity is absent or closed and does not create
limited Skuld task rows. Whenever task rows exist, role and shared task owners
must agree. Cold initialization restores the exact mode, receipt, wallet, task,
and archive state. The stale pre-cold battle lease is refused, and history
reads are guarded to the final row of each stream only.

## Read-only rejection and failure coverage

Fresh-state checks reject locked or mismatched ordinary/story destinations,
external trial IDs, invalid marks and puzzles, mixed or threshold-ineligible
point claims, and stale acknowledgements without changing the SQLite snapshot.
After a natural prerequisite clear, tests cover wrong battle bids, foreign
connection ownership, invalid battle peers, cold orphan replacement, stale
reports, and loss settlement. A loss clears only the pending lease; it creates
no mission, receipt, or reward.

For successful candidates at battle entry, battle settlement, puzzle reward,
and point reward, body codec, outer-frame, and SQLite commit failures are each
injected independently. Each failure must preserve revision, commit ID,
wallet, mode state, and receipt rows. The same natural request is retried after
authentication, and its successful result is checked once.

## Test entry point

Root independently ran the complete three-test SQL suite on 2026-11-14:
**3 passed in 117.816 seconds**. The preserved output is
`qa/resume-20261114/skuld-root-sql-final.log`. This includes the cold wallet-view
hydration and cached-settlement reward-presentation fixes. These are authenticated
TCP / synthetic UDP / disposable SQLite checks; native gameplay remains pending.
The currently supported default trial lineup is covered. Native non-default
formation variants are being audited separately and are not included in this
acceptance claim.

Run with the fixed QA interpreter:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_skuld_sql
```

