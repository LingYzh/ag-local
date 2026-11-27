# Osiris SQLite and natural RPC acceptance — 2026-11-14

## Scope

`tests/network/test_h09_osiris_sql.py` exercises the schema-7 Osiris integration
through the generated disposable policy-10 account fixture. Authentication and
the `10200` initialization handshake use the normal session/account path. The
test encodes client protobuf messages with the runtime `Codec`, round-trips the
outer client/server frames, and sends battle ready/report datagrams to the real
in-process `BattleEndpoint`.

Battle results are valid synthetic opcode-132 `ModeReport` byte strings. They
are submitted only after the matching opcode-130 ready lease is accepted. This
is natural SQLite/RPC integration evidence; it is not native-client gameplay
evidence. The fixture creates its own disposable SQLite save and does not use
GM commands, seeded Osiris progress, seeded assets, a synthetic parent window,
or calls into the reducer in place of RPCs.

## Battle contract exercised

- Osiris uses battle `type=86`, activity `323801`, and the normal
  `54030 -> 54003/54007 -> UDP 130/132 -> 54032` route. Type `603` is tested as
  an invalid foreign type.
- The natural trial lineup is leader `102003` plus supports `108904` and
  `108408`, all sent as `hero_type=2`. `54003` is decoded and checked against
  the trial rows in the current catalog. The permanent `14009` hero provider is
  compared before and after natural runs to prove that battle-only trial heroes
  do not become permanent assets.
- The UDP peer is bound to the issued session, owner, player, and bid. Reports
  contain actual encoded stats `93..100`; settlement is accepted only after
  ready and report validation.
- Normal stages follow their native `pre_stage` graph. A sandbox is entered
  only after all 18 normal stages have been cleared.
- Sandbox points use the explicitly private rule
  `800000 + max(120000 - elapsed_ms, 0) * 5` for positive durations and
  `800000` at zero. Tests cover a lower score retaining the stored best, a tie
  refreshing `pass_time`, and the `0ms` floor. `68177` must carry the current
  run result for every win; a loss creates no clear.

## Provider, task, and economy contract exercised

- `68173` is emitted for a first clear only; `68175` is emitted exactly when a
  new lesson chapter completes; `68177` is emitted on every win. Unique normal
  clears increase the derived `60201` point count to 18. Replays and sandbox
  runs do not increase it.
- Each natural battle has an empty `all_drop_list` and leaves the wallet
  unchanged. Point count is derived from unique normal clears and is not spent
  by claims.
- The current fixture's parent activity `331001` must be missing or closed.
  That window must not create new limited task rows. Resident tasks `60505`–
  `60508` are checked against their native level-30 unlock: a lower-level fresh
  account receives no new resident rows; a level-30-or-higher fresh account
  receives the four rows. Role and published task owners must agree.
- All 18 point tiers are claimed in one `60054` request. The test checks the
  merged reward, permanent receipt keys
  `['osiris-point-v1', save_uuid, reward_id]`, the profile tag grant for `7020`
  (item type 22), and preservation of the existing profile sign and icon
  selections (`32012` and `32032`). A repeated batch is rejected without a
  state, wallet, receipt, settings, or SQLite frontier change.
- The existing `60201` value, including Ash activity `3639701` when present,
  remains unchanged. Osiris initialization and cold reconstruction retain both
  its independent `68171` provider and its own `60201` point payload.

## Rejection and atomicity coverage

The suite checks read-only rejection for a locked prerequisite, locked
sandbox, foreign battle type, wrong activity, foreign owner, an unowned
permanent hero, trial hero in the wrong role, duplicate resolved base hero,
unknown mixed point batch, duplicate point IDs, stale ACK, foreign peer,
foreign owner settlement, wrong bid, stale pre-cold lease, and stale report
after a cold-orphan replacement. A loss clears only the pending lease and
recent report; it grants no stage clear, point, wallet item, or reward receipt.

Entry (`54030`), settlement (`54032`), and point claim (`60054`) each inject
response-body Codec, outer-frame, and SQLite commit failures in separate fresh
fixtures. Every failure must preserve mode state, wallet, receipts, role
revision, settings revision, commit id, and all SQLite frontiers. After
re-authentication, the same natural stage or point request succeeds once; a
repeat is rejected.

The cold reconstruction guard permits only bounded tail reads of committed
history (`limit=1`, `offset=count-1`), rejects `HistoryView` iteration and
restore-time prefix fingerprinting, and requires zero records written during
cold initialization.

## Verification

Run with the pinned interpreter and unittest only:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_osiris_sql
```

The `5260131` natural smoke passed in 7.417 seconds. The final full suite ran
all 13 tests in 202.925 seconds with zero failures and zero skips. The results are
recorded in the corresponding ignored QA logs. The initial smoke exposed a
missing Osiris `ModeReport` entry in `BattleSessions.accept_report`; root fixed
that business allowlist and the smoke passed on a fresh fixture afterward.

Root independently reran the complete suite: **13 passed in200.689 seconds**,
with output preserved at `qa/resume-20261114/osiris-root-full-sql.log`.
The schema7 candidate's269 registered source hashes still exactly matched the
21.467-second formal-copy compatibility probe after this run. The actual formal
seed's omitted empty repeated68171/60201 fields are normalized under their
known schema defaults; unknown fields remain rejected. This is separately
covered by seed and bridge tests.

These checks use synthetic reports delivered to the in-process endpoint. No
native game client, live server, formal save/profile, or CUA gameplay session
was exercised.
