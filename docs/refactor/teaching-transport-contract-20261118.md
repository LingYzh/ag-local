# Teaching battle transport contract — 2026-11-18

## Scope

Connect the existing teaching catalog, NPC player builder, shared 47001/47003 progress owner, and SQLite transaction path to the battle TCP/UDP transport. The native catalog contains 95 chapter members: 11 base-teaching stages and 84 hero-teaching stages. The existing 4031170 first-clear route remains the captured hero-trial route.

## Entry and session

- `teaching.reserved` is checked before the generic seizure entry. It reserves native member requests while deliberately leaving 4031170 on the legacy branch.
- Teaching sessions use mode `teaching`, accept only the catalog member IDs, require an explicit selection snapshot, and bind ready/report messages to the issued player, battle, and UDP peer.
- The first 4031170 clear keeps the existing `hero_trial` session, captured NPC card, `PrologueReport`, first-clear transaction, task progress, rewards, and replay behavior.
- In SQLite mode, the 4031170 repeat path checks the current projected 47003 value before the legacy entry validator. A confirmed positive clear count delegates to teaching. Unknown inherited progress is rejected; only a trusted fresh-account projection may supply zero. Non-SQL sessions keep the legacy route.

## UDP result and settlement

- Mode `teaching` uses the bounded `ModeReport` parser. The session accepts wins and losses only after the matching UDP peer is ready.
- Teaching win settlement goes through `teaching.settle`, which writes progress and first-clear rewards using the shared progress owner and receipt path. NPC cards remain transient and are never added to owned heroes.
- A loss returns zero clear and no rewards without creating a persistent entry or result transaction. Settlement responses remain replayable from the in-memory session cache.

## Initialization

- SQLite initialization renders the current teaching-owned 47001 and 47003 providers once, replacing same-command seed records before the final response batch is encoded.
- Missing inherited legacy providers remain omitted. They are not synthesized as zero-progress rows; a fresh-account marker is the only zero-baseline source.
- The encoder validates the complete response batch before exposing it, and the teaching initialization path adds no save transaction.

## Verification boundary

`tests/network/test_h09_teaching_transport.py` uses a disposable SQLite fixture and synthetic bounded battle reports to check session registration, ModeReport parsing, the preserved legacy first clear, the SQLite repeat/loss path, and initialization provider replacement. It does not start the game client or a service and is not native-gameplay evidence.
