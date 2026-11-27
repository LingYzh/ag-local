# RogueTeam run SQL/RPC integration contract

Date: `2026-11-14`

Test: `tests/network/test_h09_rogueteam_run_sql.py`

## Scope

The current RogueTeam adapter and role transaction CAS now include actual
`88100` start and `88306` settle RPCs. The source closure currently covers 236
modules and 268 handlers. This contract verifies only the configured run
boundary described here; the remaining in-run p88 RPCs are still being
connected, so this is not a claim of complete RogueTeam gameplay.

The test borrows the existing `RogueTeamOutsideSqlTests` disposable policy10
fixture by composition. It uses that fixture's generated SQLite save, real
authentication, real p88 Codec, actual `OwnAccountConnection` preflight, role
transaction writer, and permanent SQL receipt store. All balances and rows
belong to a disposable synthetic account. No formal save, service, native
client, live battle, or earned player progress is used.

## Start and zero-room settlement

`88100` starts configured run 1 with each of the four exact standard-ID / hero
trial pairs in sequence. Each run is immediately abandoned through `88306`
before entering a room. For every run, the test checks:

- The exact trial reference is accepted without adding its hero to permanent
  ownership.
- A zero-room report has zero score and no item 70 / 71 rewards.
- Settlement writes one immutable `rogueteam_run` receipt under
  `["rogueteam-run-v1", save_id, 100001, run_id]`, with the exact report and an
  empty item list.
- A repeated settlement returns the same report without changing the SQLite
  revision, mode state, wallet, task rows, achievements, or receipt rows.
- The next run receives the next monotonic run ID, and earlier permanent run
  receipts remain available when `recent_report` advances.

The first settled report is cold-reconstructed and repeated after reconnect;
that old recent settlement is read-only and does not add another receipt.

## Rejections, preflight, and CAS failures

Unknown or mismatched trial identities, an unowned ordinary hero, locked
difficulty, an unknown affix, and a second start while active must return
failure with no save mutation.

The test injects a start response-body Codec failure, an outer mode-frame
encoding failure, and a SQL commit failure. Each failure must preserve the
mode DTO and run counters, permanent run receipt rows, wallet, 77 RogueTeam
task rows, achievements, and settings revision. It then submits a valid start
and captures the prepared event: the durable target and effects SHA256 values
must match that candidate, one RNG instance must supply exactly its prepared
tape, and all intent replays must consume that same unchanged event.

## Cold active projection and task ownership

With a run active, cold reconstruction is guarded against history iteration
and prefix fingerprint scans. It permits at most three bounded one-row reads:
one latest login fact and up to two latest role facts. Each read must target
the last row of its stream; full-history replay remains forbidden. The new
store must report zero records written during this cold path. Hot and cold
projections must match for the complete mode DTO, wallet, task owners, and
achievements.
The role-side `task_projector` and published `task.projector` must each expose
all 77 finite RogueTeam task rows with identical values.

The actual cold login response must include Codec-decodable `88001`, `88013`,
`88019`, and `88211` bodies. Each corresponding outer server frame must also
round-trip through the production frame encoder and decoder.

## Verification command and boundary

Run only this focused integration test with the repository interpreter:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_rogueteam_run_sql
```

Passing evidence is limited to the real RPC / Codec / SQLite path on this
disposable generated account. It does not verify battle reports, other p88
in-run commands, native-client visuals, or a formal save.
