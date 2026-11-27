# H09 RogueTeam Exhaustion, Restock & Recruit Convergence Contract (2026-11-14)

- Preparation rules hash: `h09_rogueteam_preparation.RULES_SHA256=bd25be892eb3c4fdf76297d09e3b79eceb8c186d126aad63ce38498669a6200c`
- Engine rules hash: `h09_rogueteam_rules.RULES_SHA256=726d3dc7ec183f710b477eb0d7ae5a9e17147f60d2363ecd19fd99d2d8743107`
- Synchronized hash pins:
  - [test_h09_rogueteam_deferred_choices.py](file:///D:/ag-local/tests/network/test_h09_rogueteam_deferred_choices.py#L22-L23)
- Exhaustion test suite: [test_h09_rogueteam_exhaustion.py](file:///D:/ag-local/tests/network/test_h09_rogueteam_exhaustion.py)

## 1. Shop Exhaustion & `RunDecisions.shop_restock`

- **Fixed private slot layout & honest zero padding** ([h09_rogueteam.py](file:///D:/ag-local/v5_server/business/h09_rogueteam.py)):
  - `open_basic_shop` and `refresh_basic_shop` keep fixed `4` (`2+2`) or `8` (`4+4` with tech `10503`/`10803`) private slot `index`es and `choices` lengths via `_validate_shop_choices` / `_build_shop_offers`.
  - Category zero padding (`id == 0`) is permitted **only** when the category's actual unowned pool count (`SHOP['treasures']` / `SHOP['relics']`) is strictly smaller than its slot count: every non-zero entry in a category must be unique, in-pool, and unowned, and if any `0` is present in a category, the unowned & unoffered remainder in that category MUST be empty (fake empties rejected).
  - Zero offers strictly take `{'index': index, 'id': 0, 'sold': True, 'rare': 0, 'discount': 100, 'is_new': 0}`.
  - With `1200001` discount active on `open_basic_shop`, non-zero choices still require `50 <= discount <= 90` and zero choices strictly require `discount == 100`.
- **Validation & wire omission**:
  - `_shop_payload_valid` accepts genuine zero offers even when `allow_restock=False` (without `1310004`), verifies zero offers require non-None `state` with empty remaining unowned-unoffered category items, and preserves valid real `sold=True` slots when `allow_restock=True`.
  - Wire serialization in `initialization_notifications` (`88001.shop_info` & `88027`) omits `row['id'] == 0` entries from `param_list` while preserving original 1-based `row['index']` without renumbering.
  - `authorize_pending_action(..., 'shop_buy', ...)` and `buy_basic_shop_item` keep rejecting `sold=True` / `id=0` slots.
- **Deferred 1310004 restock** ([h09_rogueteam_preparation.py](file:///D:/ag-local/v5_server/business/h09_rogueteam_preparation.py)):
  - `RunDecisions.shop_restock(self, state, index, eligible)` checks `_check_source(state, self._tape)`, active `attrs[24] > 0`, valid `shop` payload, unsold positive `offers[index - 1]`, and exact equality of `eligible` (`all type(pid) is int`) with `sorted(pid for pid in category_pool if pid not in owned and pid not in offered)`. If empty, it returns `{'id': 0}` with **zero draws**; otherwise it draws `tape.choice(expected)` then `tape.choice([60, 70, 80, 90])`.
  - In `buy_basic_shop_item`, after real acquisition and nested gift execution (e.g. `1310006`) settle into `candidate`, `was_1310004` consumes strict `RunDecisions` via `restock.shop_restock(candidate, index, sorted_eligible)` (with `0` restocked when empty); when `not was_1310004`, strict `RunDecisions` is ignored with **zero draws** while explicit non-None invalid values remain rejected.

## 2. Configured Exhausted Primary + `RunDecisions.reward_choices`

- `RunDecisions.reward_choices(self, state, candidates, count, *, programs=False)` delegates directly to `sample_candidates(state, candidates, count, self._tape, programs=programs)`.
- `_bind_configured_primary_or_deferred` (called by `prepare_configured_battle_reward` and `enter_configured_exempt_room`):
  - When `domain['count'] > 0` or `deferred == []`: strict `RunDecisions` `deferred_head_choices` is ignored with **zero draws**, while explicit non-None values still raise `rogue-battle-reward-choices-invalid`.
  - When `domain['count'] == 0` and `deferred` is non-empty: checks explicit `mechanism_choices`/`finish_intent` first, then resolves `RunDecisions.reward_choices(candidate, f_pool, f_want, programs=(first['reward_type'] == 'program'))` at the exact first-deferred boundary before `_validate_choice_list`.

## 3. Recruit Candidates `1024`-Cap & Strict Opt-In Empty Recruit

- `open_rest_room`, `_advance_event_option` (`opt_id == 500101`), and `initialization_notifications` (`pending['kind'] == 'recruit'`) raise the recruit candidate list ceiling from `5` to `1024`, preserving all real unheld candidates without truncation.
- `authorize_pending_action(state, action, revision, value, *, allow_empty_recruit=False)` and `recruit_rest_heroes(..., allow_empty=False)` enforce strict `bool` typing (`type(...) is bool`) on the opt-in flag and accept `chosen_heroes == []` **only** when `action == 'recruit'` and `allow_empty=True` (`allow_empty_recruit=True`). `reward` and `mechanism` empty rejections remain untouched (`allow_empty_recruit=True` with non-`recruit` actions is always rejected).
- When `allow_empty=True` and `chosen_heroes == []`, owner/head/node/queue/max_pick/revision checks remain unchanged, `apply_recruit_bonus(candidate, 0)` returns `0` with zero hero additions and zero `recruited_count` / `1310041` increment, and the reducer cleanly promotes `pending['queue']` (e.g. `50011`) or completes the room.
