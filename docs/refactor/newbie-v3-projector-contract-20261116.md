# Newbie v3 Projector contract

This module implements the detached finite claims boundary for provider 59011,
version 3. It is not registered with a runtime and does not write SQL, receipts,
task state, payment state, or external providers.

## Surface and owned state

`Projector` has exactly six instance attributes: `_provider`, `_fresh`,
`_state`, `_provider_updates`, `_effects`, and `_changed`. The provider snapshot
is the complete modern 59011 provider, including `newbie_recharge_reward` when
present. The pure reducer receives only the owned fields. Version 1 and 2
providers stay in the caller's values map and do not become version 3.

The trusted `values[-72]` capability is absent or exactly
`{"version": 1, "fresh": bool}`. Fresh creation without a v3 provider is
allowed only when this capability says `fresh: true`. Every intent freezes the
exact ten-field `values[-73]` context described by the runtime design. Replay
rechecks the live `save_id`; receipt lists, levels, and task claims are read
only from the frozen intent context.

The only actions are `activate`, `claim_sign`, `claim_level`,
`claim_progress`, and `graduate`. Activation requires the accepted stage
1030007 fact. A level claim supplies the exact external servant UID list.
Progress eligibility uses claimed main task IDs. Graduation checks all fifteen
claimed offers before calling the pure curriculum reducer. The role owner still
controls all qualification and receipt extraction.

`make_intent` accepts one exact action/body and returns the closed envelope
`{kind,target_id,items,timestamp,request}`. It rejects no-op transitions.
Rewards pass through the existing one-row `grant_claim` helper and original
`grant_rewards`/first-hero/duplicate-fragment paths. The envelope `items` and
response reward list contain actual granted items; duplicate sign heroes yield
the original 18-fragment output.

`preview` returns exactly `(next_projector, next_balances, next_sources)` and
does not mutate `own`, `values`, wallet maps, or the current projector. Its
internal evaluation also produces a candidate own map. `apply` evaluates once,
validates every candidate, then commits candidate own, balances, sources, and
projector state together; it returns actual granted items. Candidate own is
transient and is not stored on the projector.

The exact effect has twelve fields:
`action, changed, before_sha256, after_sha256, context_sha256, rewards, items,
sign_receipts, level_receipts, point_receipts, response, notifications`.
Intent hashes bind the before state, after state, effects, and actual items.
Cold validation rejects invalid action/ordinal/reward/effect combinations,
forged profile or servant updates, state/provider mismatches, and extra fields.

## Provider and size boundaries

The projector owns the seven 59011 claims fields rendered by the pure reducer.
It merges the current incoming `newbie_recharge_reward` sibling and does not
award it. `render_into` and `replay_into` return a shallow copy of `values`
with only 59011 replaced. Historical 32009/46011 grant updates are not replayed
or carried into a later intent; `_provider_updates` contains only the current
grant's original updates.

State, effect, intent, context, and notification trees stay bounded at 64 KiB.
Asset provider and `own` copies use the existing 1 MiB account-record bound,
`h07_account_snapshot.MAX_RECORD_CODEC_BYTES`; they do not inherit the smaller
pure-state budget. This keeps a legal long servant list usable for a level-60
claim while preserving the owner codec limit.

Wallet deltas use `h08_item_grants.wallet_provider` and existing 15009/17009
provider rows, source matching, and currency/material overflow limits. The
projector invents no UID, wallet source, payment namespace, or provider update.

## Source pins

The module's `RULES_DOCUMENT` pins the finite reducer, catalog, hero conversion,
portrait rules, and original item grant catalog:

| Dependency | Pinned value |
| --- | --- |
| `h09_newbie_v3_data.DATA_SHA256` | `ef96576d47e35202f78a3269ce813270893d4f81f90f8927aaa90c4416690140` |
| `h09_newbie_v3.RULES_SHA256` | `72a43fe4d983ec665b42784db8a90655a98fba48f52d54a98f379249db6dcc8f` |
| `h07_hero_fragment_exchange.RULES_SHA256` | `4a69ea89cd7a2b5ee06ac1c474144fa557f7d6b96b49b9500458822b84dafa82` |
| `h08_hero_choice_rules.RULES_SHA256` | `ae46cf0b35cf5998233d3151e489a2893dcb0456dd98a1090caa7d2d7eb3dc71` |
| `h08_item_grant_rules.RULES_SHA256` | `ff33a8b77fabbe83a175bded6604196b46868322609e9dad8898ff89576e70b4` |

The bridge and router call sites are `h09_newbie_v3_grants.grant_claim` and
`h08_item_grants.grant_rewards`; the latter's servant count and wallet routing
are consulted directly. This projector does not define a parallel grant
catalog.

## Verification

Focused validation is recorded in
`qa/resume-20261116/newbie-projector-focused.md`. It covers detached preview,
apply ownership, first and duplicate hero paths, multiple distinct hero/profile
updates, wallet rewards, claimed-task progress, receipt rejection and replay,
external servant UID conflict/success, a greater-than-64-KiB legal servant
provider, paid sibling preservation, hash/item tampering, and cold DTO
detachment. Runtime registration and authenticated SQL acceptance remain
outside this module contract.
