# Version 3 newbie reward grant bridge

`h09_newbie_v3_grants.grant_claim(own, values, rewards, timestamp, *, servant_uids=())`
routes exact version 3 sign, level, and progress reward configuration rows to
the existing ownership and item grant paths. It returns exactly `own`,
`provider_updates`, `wallet_rewards`, `notifications`, and `reward_list`.

## Input contract

- A single claim uses the reducer's raw reward list, such as
  `[{"id": 11084, "num": 12}]`.
- The flat list must exactly match one current complete sign slot, level tier,
  or point tier reward row. IDs and quantities are strict integers; bools,
  unknown rows, edited quantities, empty lists, nested lists, and concatenated
  reward rows are rejected.
- The bridge does not track claim receipts or infer whether an outer caller has
  already granted a row.

## Routing and effects

- The five configured raw sign hero IDs (1037, 1011, 1019, 1027, and 1080) use
  the original hero acquisition path. First acquisition keeps its portrait,
  archive, skin, and notification behavior. An already-unlocked hero instead
  grants exactly 18 fragments from `HERO_FRAGMENT_RULES`; `reward_list` reports
  those actual fragments.
- Every non-hero configured reward, including level 60's servant 2540999, uses
  one call to `h08_item_grants.grant_rewards`. The caller supplies servant UIDs.
  The original grant path validates UID count, range, uniqueness, and
  collisions; this bridge does not reserve or invent IDs.
- The hero branch calls the original grant router with an empty reward list to
  validate the zero-servant UID count and timestamp before acquisition. The
  helper does not copy the full provider map or synthesize wallet balances.
- Invalid input or a failed grant raises `ValueError` without changing `own`,
  `values`, `rewards`, or `servant_uids`.

Qualification, claim deduplication, provider receipts, paid newbie rights,
task ownership, SQL, persistence, and runtime wiring remain outside this
helper. The module performs no clock reads, RNG, or QA file I/O.

## Source pins

The v3 row catalog is bound to `h09_newbie_v3_data.DATA_SHA256`:
`ef96576d47e35202f78a3269ce813270893d4f81f90f8927aaa90c4416690140`.
Its selected source bundle pin is
`d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`;
`SignCfg.lua.bytes` is pinned to
`1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225`, and
`GameSetting.lua.bytes` to
`42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81`.
Its upstream task-data pin is
`cf08c468199674802c1b92aaad956d51ebf9166c2e07f961dbe8ffb91645056f`, and its
level-rule pin is
`c580f4f833cc98ad790bd6dbe72beb4c5c9b85b385ffea234f4f8dcb2348919d`.
The hero-fragment policy pin is
`4a69ea89cd7a2b5ee06ac1c474144fa557f7d6b96b49b9500458822b84dafa82`.

The routed implementation files were pinned during this verification:

| File | SHA-256 |
| --- | --- |
| `v5_server/business/h08_item_grants.py` | `2aa7f797f073f2551f5bac9ca072551149d5c728ebbde2c72e2a4a201abe7fea` |
| `v5_server/business/h08_hero_choice.py` | `a46a002cd5d68113b3cb28fb7b262e7e1ceaa6efa7b783cce1dc195137e2cb3e` |
| `v5_server/business/h08_hero_choice_rules.py` | `b0814d0fbf94f9c1e6b50473aa005002c30606c53651d3a54b7e542107e699f0` |
| `v5_server/business/h07_hero_fragment_exchange.py` | `b82a9f0bd10d59914e55ffc8edd3feb2f75cd19b1f927df904bab4ab06dca625` |

## Focused verification

The test command and result are recorded in
[`qa/resume-20261116/newbie-grants-focused.md`](../../qa/resume-20261116/newbie-grants-focused.md).
