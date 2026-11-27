# Newbie v3 business event SQL contract

Date: 2026-11-16

## Evidence boundary

The integration checks in `tests/network/test_h09_newbie_v3_business_sql.py`
use the pinned `build_modern_fresh_save` V11 factory, a disposable authenticated
account, the real protobuf `Codec`, client/server outer frames, original RPC
previews and the sole SQLite writer. The fixture is synthetic and in-process;
it does not start a listener, manager, native client or game. It does not edit
the generated seed, balances, task progress, ownership or machine clock. The
game-day transition changes only the fixture clock.

These tests establish natural SQL evidence only for the paths that the
generated account can actually reach. They do not turn helper-level event
coverage into proof of an unavailable game path.

## Accepted natural paths

| Path | SQL/RPC result | Persisted event and task result | Replay checks |
| --- | --- | --- | --- |
| Native sign slot 1, fixture-clock advance, then slot 2 | `59012` accepts both claims; slot 2 grants item 5 × 10. | The original draw RPC `16010` accepts a 10-row `draw_execute`; task `160158` / c700 reaches 10. The durable role stream contains one `draw_execute` and, after heartbeat ACK, one `draw_confirm`. | Retransmitting the exact unacknowledged draw packet returns the same response with no additional state. ACK adds only `draw_confirm`, no receipt and no c700. Cold auth preserves tasks, assets, receipts and newbie state. Any resulting `canteen_recovery` observe is asserted as its own row. |
| Two distinct current-stock configured-shop goods | Original authenticated `20012` purchases for shop 4 / goods `4034501` and shop 5 / goods `5000007` both return success. The frozen quotes mark these goods free. | One `configured_shop_purchase` row per successful purchase; task `160146` / c600 becomes 1 on the first and remains capped at need 1 after the second. These consumable purchases add no permanent claim receipt. | Role and published task owners agree after each commit; cold auth reproduces the exact state. |
| Daily shop query / refresh | In the current fresh baseline, `20016` and `20014` return result 2. | No c600 progress, receipt or role write. The test permits a future accepted refresh result and checks the exact `daily_shop_refresh` row if one is accepted. | Rejected operations leave the full observed SQL summary unchanged. |

### Draw transaction details

The draw test measures owned hero IDs from the actual before/after `own`
projection. It checks the exact newly granted ID set against permanent
`hero_unlock` receipt payloads, including the persisted draw intent ID. It also
checks that the receipt set contains exactly one `draw_execute` receipt and no
unexpected receipt family. It does not synthesize hero ownership or treat the
later acknowledgement as another draw.

Authentication between sign slots can independently append a real
`canteen_recovery` observe. That maintenance write is kept visible in the role
frontier and checked for request `{"mode":"observe"}`; it is not attributed to
sign or draw progress.

## Positive paths blocked by the generated fresh baseline

The focused SQL fixture and `qa/resume-20261116/newbie-sql-business-path-probe.py`
record these exact entry restrictions:

- **Station dispatch / condition 9 / task 160145:** the raw V11 seed has no
  provider `67001`, no station projector is adopted, and the projected station
  has no unlocked Mimir, area or queue. There is no valid `67004` dispatch
  request in this account. No positive c9 assertion is claimed.
- **Resource clear / c405:** the raw seed has no provider `25009`. Although the
  account's actual task-derived user level is 11 and it has 170 stamina, no
  supported resource stage passes the original `entry_allowed` check because
  there is no battle-progress provider. No battle report is submitted and no
  resource sweep is attempted.
- **Engraving clear / c405, equipment acquisition c301, and five-star sweep
  c481:** this seed has no equipment rows and user level 11, below the first
  engraving-stage requirement (15). The only gear materials are item `40102`
  × 1 and `40301` × 10; they do not create a real equipment row. Every
  supported engraving stage is currently unavailable. No UID or equipment is
  fabricated.
- **Ordinary archive gift / c112 / task 160159 and archive EXP 300 / c109 / task
  160205:** all 64 supported ordinary gift item IDs are zero in the fresh
  inventory. The target gift balances `50002`, `50007` and `50017` are all
  zero; current configured shop, task, daily-sign and eligible-mail sources
  contain no supported gift. The account has no currently allowed archive
  story. Therefore the SQL suite makes no `favor_gift` call and does not forge
  archive EXP. An actual owned archive story completion for 14104 also remains
  unavailable from this baseline; ordinary heart text 14102 is not a substitute.

These are initialization/progression gaps in the generated account, not
positive event acceptance. Root is handling the fresh-provider foundation
separately. When that path exists, the natural SQL checks must still use the
same frozen factory and real owning RPCs.

## Explicit non-claims

- The existing pure business-event tests establish extractor rules but do not
  satisfy these blocked natural SQL paths.
- No positive station dispatch, resource/enchantment battle, equipment
  breakthrough/enchant, race refresh, ordinary gift, 300 archive EXP or 14104
  owned-story completion is asserted here.
- No native game/client acceptance is included.
- The query/refresh SQL path is currently rejection-only; helper-level
  zero-event coverage is separate.

