# Newbie v3 business events contract

Date: 2026-11-16

## Scope

This document specifies three additional pure fact extractors in
`v5_server/business/h09_newbie_v3_events.py`. They complement the existing
growth, equipment, servant-refinement, task-claim, and user-action facts.
Task rows and provider state are unchanged.

The owning caller must first accept the original business preview and invoke
the fact extractor once inside that same accepted transition. These functions
do not authorize purchases, draws, or gifts; they do not apply costs or grants,
scan history, read balances to infer behavior, or persist counters.

## Event rules

| Function | Accepted original operation | Native task event | Fact |
| --- | --- | --- | --- |
| `draw_increments(tx)` | `h08_draw_queries.Projector.preview` accepted `draw_execute` | c700, task 160158, parameter `[0]`, need 10 | Number of persisted intent rows, exactly 1 or 10 |
| `shop_increments(tx)` | Owning shop/resource projector accepted a recognized transaction | c600, task 160146, parameter `[0, 0]`, need 1 | One per accepted purchase intent, regardless of item quantity or batch rows |
| `favor_gift_increments(tx, before_archive, after_archive)` | Original role preview accepted `favor_gift` | c112, task 160159, parameter `[0]`, need 1 | Increase in validated `gift_list` counts |

### Draws

`draw_increments` calls the original `h08_draw_queries.validate_intent`.
Only `draw_execute` yields a fact, equal to `len(tx['request']['rows'])`.
`draw_confirm`, UP selection, and new-tag read intents validate as original
draw operations and return `{}`. The fact function does not re-sample rows,
consult draw history, or use wallet state.

`h08_draw_queries.make_transaction` intentionally returns `None` for these
contextual requests; its seed-aware builder only creates selection/read
intents. The actual RPC constructs `draw_execute` after sampling and before
preview. Tests therefore use fixed, replay-valid rows in that exact intent
shape and pass the transaction through the original validator and projector.

### Shop purchases

`shop_increments` recognizes only these purchase kinds:

- `station_shop_purchase`, `general_shop_purchase`, and
  `fixed_shop_purchase`, validated by `h07_station_shop`;
- `configured_shop_purchase`, validated by `h08_configured_shop`;
- `daily_shop_assets_buy` and `daily_shop_buy`, validated by
  `h08_daily_shop`.

Each recognized accepted transaction contributes one c600 increment because
the current native c600 row has need 1 and parameter `[0, 0]`. A multi-SKU
fixed-shop batch remains one transaction and contributes once. Quantity is
not used as an event count.

`daily_shop_refresh`, `shop_read_mark`, `gold_purchase`, and
`stamina_purchase` are checked with their owning validators and return `{}`.
Unknown kinds and malformed purchase shapes raise `ValueError`; no general
“kind contains shop” fallback is permitted.

### Favor gifts

`favor_gift_increments` calls the original
`h07_favor_gifts.favor_gift(archive_id, before_archive, items)`, then requires
the complete projected archive to match `after_archive` with exact value
types. In particular, booleans cannot masquerade as integer counters.
Condition 112 uses the validated increase in gift counts, not EXP growth.
Consequently, a gift batch still reports its actual consumed quantity when
archive EXP reaches the 1000 cap. `trust_gift` and malformed gifts are outside
this event.

## Rule bindings and source pins

`RULES_SHA256` binds the native task rules and the local source-rule hashes for
draws, station/general/fixed shops, configured shop, daily shop, local resource
purchases, shop-read marks, and ordinary favor gifts. It also pins the APC
source files used to identify the corresponding native event semantics:

- `qa/upstream-20261109/v5_server/achievement_service.py`: condition 112
  aggregates gift counts from owned canonical archive `gift_list` rows;
  condition 700 consumes `DRAW_PERFORM.draw_count`.
- `qa/upstream-20261109/v5_server/draw_service.py`: the draw execution path
  emits the executed draw count used by the achievement callback.
- `qa/upstream-20261109/v5_server/task_listener.py`: condition 600 listens to
  `SHOP_BUY` and forwards its count and shop id to task progress.
- `qa/upstream-20261109/v5_server/shop_service.py`: after completing the
  purchase and updating `store_purchase`, the shop path emits `SHOP_BUY` with
  the purchased owner's shop id and purchased count.

Frozen APC SHA-256 pins:

| Source | SHA-256 |
| --- | --- |
| `achievement_service.py` | `8dac2dfe9c35c31ea4d4c49176adc69bf0a472e9f3ea7385162c18b9f058eed5` |
| `draw_service.py` | `c2eee22808542d3837db4d6a37216ef569573ae769c9bf1926fdf28db328d973` |
| `task_listener.py` | `421429f47f1fbf4f168edf66373adae4272deaff78a084191a720ba04023bc4d` |
| `shop_service.py` | `9737285b1235043cb9f8383234cd9568e88ece519a674b84782f21efe5aff45d` |

Runtime event-rule fingerprint: `077d98d509658405d111d673c2f2703e850471930396d8ded652bae0c37ea8df`.

The pins are provenance only. No APC or game file is imported at runtime or
modified by this contract.
