# Newbie v3 battle and acquisition event contract

Version 6 of `v5_server/business/h09_newbie_v3_events.py` adds pure fact
extractors for station dispatch, battle clears, and equipment acquisition. The
helpers only consume a transaction after its owning original projector has
accepted the preview. They do not authorize cost, stock, access, grants, or
wallet changes, and do not write event state.

## Contract

| Helper | Native fact | Accepted original intent | Fact returned |
| --- | --- | --- | --- |
| `station_dispatch_increments(tx)` | condition 9, native task 160145, empty `additional_parameter`, need 1 | `h07_station.validate_intent`; caller first accepts `h07_station.Projector.preview` | `{160145: 1}` only for `station_dispatch` |
| `battle_clear_increments(tx)` | condition 405 | Resource battle/sweep, equipment battle/sweep, or Joint Operation battle/sweep; caller first accepts the corresponding projector | One increment of `request.battle_times` for each native c405 row whose parameter contains the stage's supported chapter |
| `equipment_acquisition_increments(tx, before_values, after_values)` | condition 301 with parameter `[5]`; condition 481 with parameter `[0]` | Equipment battle/sweep or `daily_shop_assets_buy`; caller first accepts that original projector and passes its exact 13009 provider result | c301 increments by actual newly added, known-prefab 5-star equipment UIDs. c481 increments once only for an `equip_sweep` in chapter 202 that added at least one 5-star item. |

The helpers validate transaction shape through the original domain validators.
They read only the bounded current intent, stage rules, and (for acquisition)
the supplied before/after 13009 providers. They never scan a ledger or infer
facts from balances, reward text, experience, or historical ownership.

### Station dispatch

The only current modern condition-9 station row is task 160145. The accepted
`station_dispatch` intent contributes exactly one. Valid `station_finish`,
`station_skill`, `station_unlock`, and `station_weekly_reward` intents
contribute nothing. The station domain has no read transaction kind; reads do
not enter this helper and cannot create a fact.

### Battle clear chapter mapping

The supported mapping is deliberately fixed to chapters present in these
original battle sources:

| Chapter | Original accepted kind(s) | c405 parameter match |
| --- | --- | --- |
| 2011–2016 | `resource_battle`, `resource_sweep` | Exact chapter ID |
| 202 | `equip_battle`, `equip_sweep` | Exact chapter ID |
| 203 | `joint_battle`, `joint_sweep` | Exact chapter ID |
| 204 | `resource_battle`, `resource_sweep` | Exact chapter ID |

Each matching task row receives `battle_times` once, even when a native
parameter list contains several chapter IDs. Chapter 205 and parameter 402
remain unhandled because no accepted source kind in this helper maps to them.
The resource stage catalog also contains type-8 chapter-203 rows, but those
are accepted through the Joint Operation owner; a resource kind for a type-8
stage is rejected by the helper. Unaccepted reports, generic queries, and
other battle modes do not count.

### Equipment acquisition

For accepted `equip_battle`, `equip_sweep`, and `daily_shop_assets_buy`, the
provider rows are parsed through `h07_equipment._provider_rows`, which rejects
malformed or duplicate UIDs. Existing UIDs must remain present. The exact set
difference `after_uids - before_uids` must equal the UID list in the validated
original request (`new_equip_ids` or `equipment_uids`). Each added row is
checked with `h07_equipment._equip_config`; only its configured prefab star
determines c301.

`asset_item_use` is validated and explicitly returns no equipment fact. In
the current frozen `h08_item_use` contract, every output in
`ASSET_CHOICE_PACKAGES` resolves to a non-equipment reward type; no output is
type 7 and the original preview creates no equipment UID. Do not manufacture
an equipment UID for this source. If a later catalog adds a type-7 output, the
source rule pin must be reviewed before changing this no-op.

Condition 481's native task 160223 description is “累计在刻印关-战场清扫中获得1件5星刻印”. Its parameter is `[0]`, need is 1. The current local
condition therefore matches one actual five-star UID acquisition from the
chapter-202 `equip_sweep` path only. A regular equipment battle cannot satisfy
c481; a sweep with no newly acquired five-star equipment also cannot satisfy
it. The description was checked against the native task row and has no
chapter/sweep conflict.

## Source and rule pins

`RULES_DOCUMENT.version` is 6. Its `RULES_SHA256` binds the local task rows,
original station/battle/item validators, and the frozen chapter whitelist.

| Source | SHA-256 |
| --- | --- |
| `h09_newbie_v3_tasks.RULES_SHA256` | `77f45080994336047b71149f6a5d911340a30f31e1cea69e29a2ed4bfbf57c47` |
| `h07_station.RULES_SHA256` | `a62fb8145159e03261c1385dd923f871e96a34da3a76b93ba11c78b9f5216c24` |
| `h08_resource_battles.RULES_SHA256` | `dda032992ab2959341e0bebb34fd03f338971ef500cd328e5cd6732907975e78` |
| `h08_equip_battles.RULES_SHA256` | `944927c352c86339463eea5bb2c716ce924872d5f90ccf4f19924c48e5550e51` |
| `h08_joint_rotation.RULES_SHA256` | `4843fa2678a4492cf9dc19e116d3b1c4e6205c7dbfec9f2bc172e0741d1b5a4c` |
| `h08_daily_shop.RULES_SHA256` | `28a52fc47d7e60917e6b6c4514d7902269b93fd0728ed9a0964206bcc8770cea` |
| `h08_item_use.RULES_SHA256` | `8ebac5cce30c60290aa803fa4cf7062b1736f116c423828b9ae927bd81237940` |
| `h08_item_grant_rules.RULES_SHA256` | `ff33a8b77fabbe83a175bded6604196b46868322609e9dad8898ff89576e70b4` |
| `h07_equipment.RULES_SHA256` | `f9c7ff5b6b869833ea305c3212a83845f1cbe25b9a32a06952d80ff607b91d1d` |

The resulting `h09_newbie_v3_events.RULES_SHA256` is
`4875941e739681927752b2c0ad66d812e7b478a540f5ca64835360e930cb967f`.

APC evidence is pinned in `RULES_DOCUMENT.business_source_pins`:

- `qa/upstream-20261109/v5_server/admin_cat_dispatch_progress.py` (`d4cbb524dac3927b7963f73c5501a2a8a9737152a4db055c622ba5c5c27c9892`) records the native condition-9 dispatch fact and identifies tasks 6014 and 160145 as condition 9 rows.
- `qa/upstream-20261109/v5_server/task_listener.py` (`421429f47f1fbf4f168edf66373adae4272deaff78a084191a720ba04023bc4d`) routes successful stage-pass events to condition 405 using `times`; the local chapter mapping remains bounded by the original validators and stage catalogs above.
- `qa/upstream-20261109/v5_server/achievement_service.py` is pinned as the existing achievement-condition source used by this event module.

## Caller boundary

The caller must complete the original owner preview first, then invoke one
matching event helper against that same accepted transaction. For equipment
acquisition, `before_values` and `after_values` must be the actual provider
snapshots from the same accepted preview. The helper returns only increments;
the task owner remains responsible for applying those increments once to its
pre-existing assigned rows.

No caller wiring, Task/Role behavior, SQL, wallet writer, service, or runtime
adapter is changed by this contract addition.
