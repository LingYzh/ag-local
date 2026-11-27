# Modern newbie claims: implementation contract, not acceptance

The current client supports independent legacy59001 and modern59011 providers.
New local saves will use a new, separately versioned preset/policy with modern
version3. Existing preset8/policy10, legacy activity state, rights and permanent
claim records are preserved. There is no automatic conversion of an old save.
See the raw caller evidence in `qa/resume-20261114/newbie-version-routes` and the
parent task design. Runtime/factory integration is not implemented yet.

## Original facts and chosen compatibility

- Current native `GameSetting.newbie_unlock_level_id.value == [1030007]` and
  `newbie_time_limit.value == [60]`. Raw source is
  `qa/h07/osiris-catalog-static-20261114/GameSetting.lua.bytes`; compare its
  actual SHA with the same-bundle source pins. This is not a 10100-to-10300
  legacy chapter crosswalk.
- Activation must follow the accepted clear of1030007. A separately verified
  fresh skip-prologue baseline may use its actual authenticated adoption time.
  An ordinary login, an arbitrary player level or a client-supplied timestamp
  cannot replace this fact. Legacy first-login activation remains unchanged.
- Version3 selects14 sign slots: native SignCfg IDs2001..2013,2015. Preserve
  the original row2015.day=15; its position in the configured list is slot14.
  `qa/h07/current-daily-sign-20261018-root/SignCfg.lua.bytes` has SHA
  `1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225`.
- Level rewards reuse the exact five native rows in
  `h08_newbie_level_reward_rules.REWARD_ROWS`, including servant2540999 at60.
  Granting and reserving an actual servant UID belong to the original grant
  path, outside the pure reducer. Sign heroes also need the existing original
  first-acquisition / duplicate-to-fragments policy; raw configured hero IDs
  are not wallet currencies.
- Modern fresh saves adopt frozen APC's completion-based local policy and
  `save_generator.NOOB_END_TS == 2461420799`, not the legacy60-day cutoff.
  Preserve the native60-day value as evidence and document this local override.
  Captured deadlines are never extended. Graduation can close the local
  activity earlier after earned requirements. No paid progress is fabricated.
- Frozen APC59014 uses **indices1..7**, thresholds10,20,30,45,60,75,90, and
  counts actually claimed type603 rows. Ready-but-unclaimed rows do not count.
  Main603 has91 rows; advanced604/605/606 have224 rows. Frozen graduation
  requires all315 curriculum rows,14 sign slots,5 level tiers and7 point tiers;
  it excludes paid gifts and type10 offers. Native offer-menu visibility after
  graduation is under separate review before the runtime close observer is
  finalized. This pure policy must not claim that optional UI evidence is done.

## New modules and source boundaries

New `h09_newbie_v3_data.py` imports only current static business modules and
embeds the selected native/configuration rows and source hashes. Expose
version3, main/advanced/offer task-ID sets, sign rows and slot rewards, five
level rows, seven progress tiers,1030007, native window60 and the explicit local
deadline. Bind these in DATA_SHA256. Runtime code does not open QA files or read
clocks, SQL, RNG or history. Tests may compare original inert raw tables and
frozen source without executing Lua or the upstream application.

New `h09_newbie_v3.py` is a pure finite reducer. Grant routing, actual hero
ownership, servant UID reservations, CAS, task producers, paid rights and live
notification ordering are outside this implementation step.

The exact state field list is:

`version, save_id, revision, last_time, newbie_version, trigger_time,
completed_time, phase_floor, sign_times, last_sign_time, claimed_levels,
claimed_points, origin`.

Use version1, canonical UUID4, revision uint64, timestamps uint32 and strict
ints (never bool). `newbie_version` is3. `phase_floor` preserves a captured
known unlock floor within1..7; derive the current day unlock as
`max(floor, min(7, max(1, day(now)-day(trigger)+1)))`. Game days refresh at
UTC+8 05:00: `(timestamp + 10800)//86400`. A future trigger is inactive.
Sign count is0..14; configured levels/point indices are unique ascending lists.
`sign_times/last_sign_time` are both None when their captured optional block is
absent; `claimed_levels` is None when its captured optional block is absent.
Missing repeated fields in a **present** known block mean empty lists.
An absent whole provider means unknown history, not zero unclaimed rights.

Origins are fresh/captured/missing_legacy. Fresh state has known zero claims;
captured state preserves provided claims and its deadline. Missing legacy
state cannot activate or claim. A captured nonzero sign count with zero last
sign time has unknown sign-day provenance: keep the count but deny sign claims,
without blocking unrelated proven level or progress rights. Never invent a
past sign day. At initialization the last-time watermark may include a trusted
known last sign timestamp, so cold construction does not erase that bound.

Canonical state/effect trees must be acyclic, strictly typed, finite and within
64KiB. Keep no transaction history, owned-hero copy,315-task copy, wallet or
second task counter in this reducer.

## Pure APIs

- `init(save_id, now, *, provider=None, fresh=False)`: accepts the modern
  **owned-field projection** of59011, excluding the separately owned
  `newbie_recharge_reward`. Required captured keys are completed_time,
  max_phase,version_id; optional own keys are trigger_time,newbie_sign,
  newbie_level_reward,got_pt_id_list. Unknown keys or non-version3 fail.
  Fresh input must be dormant, phase1 and unclaimed; `None` is a valid empty
  fresh input. Captured omitted sign/level blocks remain unknown. Missing
  nonfresh provider produces missing_legacy. A captured max_phase0 normalizes
  to floor1; captured values above7 are rejected. Fresh inputs require phase1.
  Construction may use time0.
- `validate(state)`: returns a detached canonical state. Fresh dormant state
  cannot contain earned claims. Preserve captured claims even when inactive.
- `render(state, now)`: returns owned59011 fields with derived max_phase.
  Omit unknown optional blocks. Return None for missing_legacy; never emit a
  new modern activity solely because a legacy save exists. The outer projector
  merges this partial view with the current separately owned recharge fields.
- `activate(state, stage_id, now)`: server-only accepted-fact API, fresh only,
  exact1030007, positive monotonic now below the frozen local deadline. First
  activation writes trigger=now,completed=2461420799 and advances revision.
  An already positive trigger is an exact no-op, including after graduation;
  it cannot reopen or retime the activity.
- `claim_sign(state, now, *, receipt_signs=())`: only active known state, next
  configured slot, and no actual claim on this game day. No skipped-day
  backfill. Reject a permanent indexed next slot as a read-only failure.
- `claim_level(state, level, user_level, now, *, receipt_levels=())`: only an
  active known level set and one configured tier not in either source of
  dedupe; actual supplied user level must qualify. Unknown level history stays
  ineligible. This returns native configured rewards, not an allocated UID.
- `claim_progress(state, tier_id, main_claimed_ids, now, *, receipt_points=())`:
  active state, known index1..7, sufficient actual claimed main IDs, neither
  state nor permanent receipt already claimed. The supplied main list is a
  strict unique ascending subset of91 known main IDs. No point spending.
- `graduate(state, completed_task_ids, now)`: hidden observer API. A strict
  ascending subset of315 curriculum IDs is supplied from the sole task owner.
  Missing prerequisites or already inactive state are an exact no-op. Only
  all315 IDs plus all sign/level/progress claims close completed_time to now-1
  and advance revision. Do not infer actual claims from levels or readiness.

Every changing transition checks positive monotonic server time and uint64
overflow. Claim duplicates are rejected without mutation; the outer wire
adapter must not return a success that blindly increments native local counts.
Native callbacks are being reviewed before deciding ACK versus full59011 live
updates. Every transition returns `(new_state, effect)`; the effect's exact
fields are `action, changed, rewards, sign_receipts, level_receipts,
point_receipts, response`. Activation/graduate effects have no rewards or receipts;
claim effects return raw configured rewards and `{reward_list: ...}`. The outer
grant bridge may replace a hero reward with its actually earned duplicate
fragment result and must record that actual result separately.

## Required pure validation

Verify native data pins/rows, exactly14 selected sign slots, five levels,
seven thresholds,91/224/15 task sets; actual activation gate;14 distinct game
days and05:00 boundaries; no missed-day backfill; level eligibility; claimed
versus ready progress; complete-only graduation; repeated/expired/rollback
claims; permanent index rejection; captured floors/deadlines/unknown optional
blocks; strict fields and types; overflow; detached input; deterministic JSON
cold round trips and no I/O. These checks do not replace natural authenticated
SQL or native-client acceptance.
