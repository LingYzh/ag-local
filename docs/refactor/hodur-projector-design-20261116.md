# Hodur original-writer projector

Root design for the next integration layer; no native/formal acceptance.
Implement a new pure `h09_hodur_projector.py` around the existing reviewed
finite engine. Do not modify the data or engine contracts during this task.

Provider89421, replay key(89421,'hodur-v1'), kind hodur_v1, target3941101,
NO_TASK_EFFECT=True, RENDER_LAST=True, RPC_SPECS empty, no extra providers.
DEPENDENCY_PROVIDER_COMMANDS may be empty: this layer never authorizes owned
heroes/trials or modifies wallet/roster/assets. Root's later battle adapter must
validate real ownership, trial236, HP aliases, original battle lease and report.

Keep exact fields `_provider`, `_fresh`, `_state`, `_effects`, `_changed`.
Current state may be None before the first accepted explicit action. Fresh is
only the established trusted internal0={'fresh_policy_version':10}; missing
legacy provider remains unknown, never a fabricated past clear/claim.
The original89421 provider, when present, is preserved/parsed through the
engine capture API. Initial missing provider origin is fresh or missing_legacy;
present capture origin is captured. Once state exists its origin is durable.

Trusted adapter context key -75 has exactly version1,save_id,initial_time,origin.
Validate canonical UUID4, original strict integer initial_time in1..uint32 and
known origin. For an unmaterialized state initial_time must not exceed the
intent timestamp; it is the positive seed10503 creation timestamp when available,
otherwise the timestamp of the first explicit action. Freeze it into the intent
so cold reconstruction never reads future clocks. No receipt-index qualifications
exist here. Once state is materialized its own last_time/generations govern.
Origin must agree with the actual projector initialization/state. During replay
the only live context comparison is actual save UUID; the rest comes from the
validated frozen intent. A read-only current view must not materialize `_state`
or change provider/effects/clock.

Use exact transaction fields kind,target_id,items,timestamp,request. Items always
empty. Request exact action,body,context,before_sha256,after_sha256,effect_sha256.
Actions exactly the seven engine actions normal_select/reset/begin/result and
challenge_begin/result/settle, with exact per-action body field allowlists from
the engine contract. Strict canonical finite JSON; no floats/bools-as-integers,
unknown fields, arbitrary objects or unbounded histories. State/effect/intent
limit128KiB; retain original engine limits and stage/event/HP/token validators.
Hashes bind exact original state before/after and engine effect+frozen context.
Any tampering/rollback/identity mismatch fails without mutating inputs.

Expose validate_intent,allowed_targets,make_intent; Projector.current,
validate_current,preview,apply,render_into,replay_into and detached private
state/response DTOs. Follow the existing Osiris/newbie-v3 finite-mode protocol:
preview(tx,own,values,balances,sources) returns
(next_projector,unchanged_detached_balances,unchanged_detached_sources); apply has
the same arguments, returns[] and leaves own/balances/sources unchanged.
Private response uses effects/changed/state; effects contain the hashes/context
and exact engine effect, plus items=[] for original receipt proof integration.
No generic inventory notification, grants, reward receipts, paid fields or
unproven limited tasks. Original task owner will later use four finite resident
lower bounds and original task reward transactions.

Render must mutate the supplied private provider map in place, emit89421 from
current state and preserve all unrelated providers. It must not overwrite later
asset/profile owners or regenerate any rewards. With no current state preserve
the actual captured provider; missing remains absent except a detached adapter
query explicitly requesting an empty current view. Initialization/query rendering
does not activate a mode, assign historical tasks or write SQL.

Pure acceptance: normal complete path/event/reset, challenge complete/retry/HP
and early settle, original Gear preview/apply economics invariance, frozen
context replay vs future clock, identity/body/hash/unknown/bounds tampering,
captured/absent legacy behavior, unchanged renderer siblings and detached inputs.
These unit fixtures are not natural SQL or native victories. Root owns source
registration, closed checkpoint schema, network/Task/receipt/battle integration.
