# Modern newbie v3 receipt adapter contract

## Scope

`h09_newbie_v3_receipts.py` validates one already-built v3 transaction proof
and produces its permanent receipt specification. It is a standalone adapter:
it does not register a runtime or schema route, mutate the claims projector,
read old receipts or history, or introduce another task store.

## Transition proof

`validate_transition(transaction, proof, event_result)` first applies the v3
projector's strict intent validator. The proof must carry the exact same
transaction, exact `Projector` instances for its before and after checkpoints,
and a values dict containing these six dicts:

- `newbie_before_own`, `newbie_before_balances`, `newbie_before_sources`
- `newbie_after_own`, `newbie_after_balances`, `newbie_after_sources`

It deep-copies the before projector and own provider, copies the balance and
source maps, then calls `apply` once on those detached candidates. Canonical
JSON equality must hold for the replayed projector attributes, own provider,
balance map, source map, and returned actual item list. That list must also
equal the supplied `event_result`. The caller's before snapshots remain
untouched.

The original values dict is passed through for grant rules and is not changed.
This proof is transition-local: it does not consult future receipts or scan
history.

## Task and profile evidence

`receipt_specs` requires `newbie_before_tasks` and `newbie_after_tasks` to be
lists of exact current rows from the original task projector's fixed 330-ID
course subset. Main, curriculum, and offer claims are derived only from
`newbie_before_tasks` and must equal the frozen intent context. The frozen
`newbie_before_user_level` must be a positive uint32 equal to context
`user_level`.

Expected after rows are recomputed with the original task helper from the
replayed state, ID-sorted before rows, transaction timestamp, frozen level,
the projector's exact fresh provenance, and stock lower bounds derived from
the actual after-own provider. The canonical sorted result must exactly equal
`newbie_after_tasks`. This accounts for activation assigning eligible main and
offer rows and for real source-derived progress changes. The synchronizer
preserves `complete_flag`; the newbie claim itself never claims a course task.

`newbie_final_role_task_owner` and
`newbie_final_published_task_owner` must each be an exact
`h07_task_rewards.TaskProjector`. Their rows are compared by lookup over only
the fixed 330 IDs. These final owners must agree with each other, but need not
match the transaction's earlier task snapshot because later accepted events in
the same batch may have advanced them.

`newbie_after_profile` must equal this transition's `32009` provider update,
when present, or the original `32009` provider otherwise.

## Permanent keys

Each successful claim action must have exactly one native integer receipt
ordinal in its matching pure effect list and empty lists in the other two
families. The resulting one spec records all actual granted items, including
duplicate-hero fragments, under that ordinal's permanent key:

| Action | Family | Key |
| --- | --- | --- |
| `claim_sign` | `newbie_v3_sign` | `['newbie-v3-sign-v1', save_id, ordinal]` |
| `claim_level` | `newbie_v3_level` | `['newbie-v3-level-v1', save_id, level]` |
| `claim_progress` | `newbie_v3_point` | `['newbie-v3-point-v1', save_id, id]` |

Each spec input is `{save_id, claim_id, revision}` for the post-state revision;
its result is `{items: event_result}`. `activate` and `graduate` require zero
items and zero receipts and return an empty spec list.

## Focused acceptance

The matching unit suite uses actual reducer/projector/grant/task implementations
and detached in-memory snapshots. It covers activation assigning the 91 main
rows and first eligible offer, rejection of missing rows, fabricated completion
and extra progress, first and duplicate sign-hero results, the level-60 servant
result, all three key families, tampered economic, hash, item, task-context,
user-level, profile, and task-owner proofs, and cold-input immutability. It does
not claim SQL or native-client acceptance.
