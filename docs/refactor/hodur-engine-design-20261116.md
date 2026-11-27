# Hodur bounded pure engine design

Root decisions for the next PC family; not runtime or native acceptance.
Sources: current h09_hodur_data, hodur-runtime-evidence-20261116.md, frozen
APC503 hodur_service/hodur_challenge. Preserve the data module and its pins.

## Scope and source policy

Implement the whole three normal chapters/eight stages and four-boss challenge
as one finite pure engine. All12 stages are type92; ordinary player standard236
is battle-only. NPC boss IDs are never player heroes or permanent grants.
Only four native resident tasks60529..60532 exist. Missing22 limited task rows
and absent point rewards stay absent. Mode transitions never award inventory.

Normal chapter-level unlock checks historical stage keys, while same-run stage
and event checks require result1. Reset retains historical keys with result0
and the finite events-ever set, clears current options/HP and invalidates the
current attempt. This matches APC and the native complete/cur-complete split.

Use the frozen APC private_reward_calibrated_v1 scoring formula as an explicit
local compatibility rule, never an official formula: four parts per win, each
base ceil(800000/16)=50000, time/hit bonuses from the contract, affix efficiency
100+sum(points), integer arithmetic. No invented combo/mechanism telemetry.
There are no native challenge score rewards in this catalog; score alone grants
nothing. Affix selection initially follows APC: unique known IDs only; do not
invent an unproven special-affix exclusion rule.

Challenge selection supports known trial236 and actual owned heroes through a
later original player adapter. The pure engine handles positive unique numeric
references only. It does not establish ownership, expand arbitrary trial
catalogs, decode skin aliases or mutate a roster. The later adapter must reject
two references mapping to the same underlying hero and supply normalized HP.

## Finite state and boundary

New module h09_hodur.py. Exact version1 JSON-like DTO, canonical save UUID,
strict integer revision/last_time, origin fresh/captured/missing_legacy, three
normal records, one challenge record, one current pending attempt and one last
resolution at most. No journal, unbounded battle-ID set, clock/RNG/SQL/network,
QA import, wallet, task copy or player roster. State and effects bounded128KiB.
Expose RULES_DOCUMENT/SHA, init/validate/render/apply and detached getters.
Root will register the Projector, source lists and schema later.

Each normal record has chapter ID, current options, native HP rows, clears
(only configured stage IDs to0/1), events-ever and generation. Challenge keeps
active/generation, affixes, HP rows, current score map, four stage bests,
best settled total, best completed affix count, last-status/last-stage/result,
four score parts. Normal reset does not clear history; challenge settlement
clears only current run and retains all bests. All counts/config domains finite.

An absent provider may describe an empty *new local current run* only when an
explicit action is accepted; origin missing_legacy retains historical
uncertainty. Init/render themselves do not award, claim or write. Captured
normal keys/result/options/HP and challenge bests are preserved. Never infer
missing task rows or unclaimed rewards from an empty mode. A captured challenge
with observable current team/affixes/positive scores is current-run evidence;
preserve those facts. If a captured partial run cannot establish a resumable
team/prefix, reject resume with a concrete reason; explicit settlement may
retain its known total/bests and clear it before a new first-stage run.

## Actions and attempts

apply(state, action, body, now) returns detached state/effect; all inputs remain
unchanged. Reject malformed, unknown, bool-as-int, timestamp rollback, duplicate
IDs, impossible catalog relations, overflow and stale tokens. Non-mutating
outcomes return changed=False and no award. Effect exposes actual action,
changed flag, native response, optional89421 push, finite task lower bounds and
current pending token; root owns transport ACK ordering and durable receipts.

Actions cover normal select/reset/begin/result, challenge begin/result/settle.
Expose read-only entry-plan helpers for both domains. Caller supplies original
positive uint64 battle_id; never allocate it inside the engine. Each accepted
begin binds one pending attempt to save/generation/stage/team/affixes and the
current state revision. A new entry can replace an abandoned transient attempt;
result must match the current token exactly. Reset/settle invalidates it. Keep
only the last resolution; old lifetime IDs will use the original SQLite battle
index in later integration. Cold replay must not consult future receipt indices.

Normal entry enforces chapter history, exact previous stage result1 and event
selection. Options must belong to that chapter/event, exact configured event
condition stage must have current result1, and one choice per event/run. A win
sets the stage result1 and optional normalized HP; a loss adds no clear fact.
Native resident task lower bounds use actual historical key presence, including
reset0 keys, exactly as the native/APC history contract; no task claim flags.

Challenge starts at stage1. Active runs lock affixes and use the current living
team; next stage is the current score-prefix length. Retrying the most recent
failed or last successful stage uses last_status and drops that stage's old
current score before replaying it. Results require the exact pending token and
one HP row for every active team reference; preserve dead bench HP. On win,
update the actual current stage score, stage best and last score parts; full
four-stage success updates best completed affix count. Settlement permits an
early active exit, retains max(best_total,current_sum), clears current run and
returns only89425 ACK: do not erase the client's cached score with89421.

Native89421 rendering has all three normal chapters and chapter4 challenge in
the exact source shape. Ordinary boss keys with result0 remain visible. Challenge
always renders four boss score/max_score rows, whose ID-list presence does not
prove a win. Event select/reset ACKs rely on native local callbacks; result and
challenge entry push89421 before the generic battle callback. Failed bodies,
frames and commits will be atomic in later original coordinator integration.

## Pure acceptance

Exercise complete normal paths and both choices for all seven events, reset
history vs current-gate distinction, four-boss challenge with affixes/HP carry,
failure/retry/last-stage replay/early settlement/new generation, stale results,
captured roundtrip, bounds/strict inputs/overflow/rollback and input immutability.
Use actual static data/getters and contract scoring; no stage-clear mocks or
asset grants. These are pure fixture checks, not natural SQL or native victory.
