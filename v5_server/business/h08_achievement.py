"""Local achievement claims and story-read state backed by typed providers."""
from __future__ import annotations

from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from collections import Counter

from v5_server.business import h08_achievement_rules as rules
from v5_server.business import h07_character_growth_rules as growth_rules
from v5_server.business import h07_archive_texts as archive_text_rules
from v5_server.business import h07_chips_rules as chip_rules


PROVIDER_COMMAND = 53001
DEPENDENCY_PROVIDER_COMMANDS = (32009,)
EXTRA_PROVIDER_COMMANDS = (32009,)
TRANSACTION_KINDS = frozenset({"achievement_claim", "achievement_story_read"})
RPC_SPECS = {}
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
RESULT_ONLY_RESPONSE = True

_UINT32_MAX = 0xFFFFFFFF
_TARGET_ID = 1
_MAX_CLAIM_IDS = 128
CORE_NORMAL_C495_ACHIEVEMENT_IDS = (
    61001, 61002, 61003, 61004, 61005, 61006, 61007, 61008,
)
_STORY_POINTS_ITEM_ID = 33
_FRAME_PROVIDER_COMMAND = 32009
_FRAME_FIELD = "icon_frame_list"
_LASTED_ITEM_FIELDS = frozenset({"icon_list", "icon_frame_list", "information_background_list",
                                "tag_info_list", "chat_bubble_list"})
_RPC_MESSAGES = {
    53004: ("p53_pb.cs_53004", "p53_pb.sc_53005"),
    53006: ("p53_pb.cs_53006", "p53_pb.sc_53007"),
}

_MIMIR_ACHIEVEMENT_RULES = {
    12601: (260, 1, 1, "unlock_kernel_chip"),
    12602: (260, 5, 1, "unlock_kernel_chip"),
    12701: (261, 1, 2, "unlock_secondary_chip"),
    12702: (261, 10, 2, "unlock_secondary_chip"),
    12703: (261, 20, 2, "unlock_secondary_chip"),
    12704: (261, 50, 2, "unlock_secondary_chip"),
    12705: (261, 100, 2, "unlock_secondary_chip"),
}

RULES_SHA256 = rules.RULES_SHA256


def _fail(code: str) -> None:
    raise ValueError(code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (0 if not positive else 1) <= value <= _UINT32_MAX)


def _request_for(command: object, request: object) -> tuple[str, dict] | None:
    if type(command) is not int or type(request) is not dict:
        return None
    if command == 53004:
        if set(request) != {"id"}:
            return None
        ids = request["id"]
        if (type(ids) is not list or not 1 <= len(ids) <= _MAX_CLAIM_IDS
                or any(not _uint(value, positive=True) for value in ids)
                or len(ids) != len(set(ids))):
            return None
        return "achievement_claim", {"id": list(ids)}
    if command == 53006:
        if set(request) != {"id"} or not _uint(request.get("id"), positive=True):
            return None
        return "achievement_story_read", {"id": request["id"]}
    return None


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _request_for(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    kind, normalized_request = normalized
    transaction = {
        "kind": kind,
        "target_id": _TARGET_ID,
        "items": [],
        "timestamp": now,
        "request": normalized_request,
    }
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def validate_intent(transaction: object) -> None:
    required = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != required
            or transaction.get("kind") not in TRANSACTION_KINDS
            or type(transaction.get("kind")) is not str
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != _TARGET_ID
            or transaction.get("items") != []
            or type(transaction.get("items")) is not list
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("request")) is not dict):
        _fail("achievement-intent-invalid")
    kind, request = transaction["kind"], transaction["request"]
    if kind == "achievement_claim":
        if (set(request) != {"id"} or type(request.get("id")) is not list
                or not 1 <= len(request["id"]) <= _MAX_CLAIM_IDS
                or any(not _uint(value, positive=True) for value in request["id"])
                or len(request["id"]) != len(set(request["id"]))):
            _fail("achievement-claim-request-invalid")
    elif set(request) != {"id"} or not _uint(request.get("id"), positive=True):
        _fail("achievement-story-request-invalid")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is dict and type(values.get(PROVIDER_COMMAND)) is dict:
        for target in targets.values():
            target.add(_TARGET_ID)
    return targets


def _achievement_rows(provider: object) -> tuple[list[dict], dict[int, dict]]:
    if type(provider) is not dict or type(provider.get("achievement_list")) is not list:
        _fail("achievement-provider-unavailable")
    rows = provider["achievement_list"]
    by_id: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("progress"))
                or not _uint(row.get("complete_flag"))
                or not _uint(row.get("achieve_time"))):
            _fail("achievement-provider-row-invalid")
        achievement_id = row["id"]
        if achievement_id in by_id:
            _fail("achievement-provider-duplicate-id")
        by_id[achievement_id] = row
    return rows, by_id


def _core_normal_c495_achievement_difficulty(achievement_id: int) -> int:
    difficulty = achievement_id - 61000
    rule = rules.ACHIEVEMENT_RULES.get(achievement_id)
    if (achievement_id not in CORE_NORMAL_C495_ACHIEVEMENT_IDS
            or not 1 <= difficulty <= 8 or type(rule) is not dict
            or rule.get("condition") != 495 or rule.get("need") != 1
            or rule.get("parameter") != [difficulty]):
        _fail("achievement-core-normal-rule-mismatch")
    return difficulty


def core_normal_rows(provider: object) -> list[dict] | None:
    """Return existing c495 achievement rows by identity, or None if absent."""
    if provider is None:
        return None
    if type(provider) is not dict:
        _fail("achievement-provider-unavailable")
    _rows, existing = _achievement_rows(provider)
    return [existing[ident] for ident in CORE_NORMAL_C495_ACHIEVEMENT_IDS
            if ident in existing]


def _story_ids(provider: object) -> tuple[list[int], set[int]]:
    if type(provider) is not dict or type(provider.get("story_line")) is not list:
        _fail("achievement-story-provider-unavailable")
    rows = provider["story_line"]
    if (any(not _uint(value, positive=True) for value in rows)
            or len(rows) != len(set(rows))):
        _fail("achievement-story-provider-invalid")
    return rows, set(rows)


def _owned_heroes(own: object) -> list[tuple[int, dict, dict]]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("achievement-hero-provider-unavailable")
    heroes = []
    seen = set()
    for row in own["hero_info_list"]:
        if type(row) is not dict:
            _fail("achievement-hero-row-invalid")
        unlock = row.get("unlock")
        if type(unlock) is not int or unlock not in (0, 1):
            _fail("achievement-hero-unlock-invalid")
        if unlock != 1:
            continue
        base = row.get("hero_base_info")
        if type(base) is not dict or not _uint(base.get("id"), positive=True):
            _fail("achievement-hero-base-invalid")
        hero_id = base["id"]
        if hero_id in seen:
            _fail("achievement-hero-duplicate-id")
        seen.add(hero_id)
        level = base.get("level")
        if level is not None and not _uint(level):
            _fail("achievement-hero-level-invalid")
        heroes.append((hero_id, base, row))
    return heroes


def _star_value(base: dict) -> int | None:
    if "star" not in base:
        return None
    value = base["star"]
    if not _uint(value):
        _fail("achievement-hero-star-invalid")
    return value


def _configured_skill_ids(hero_id: int) -> tuple[int, ...]:
    hero_rule = growth_rules.HERO_RULES.get(hero_id)
    if hero_rule is None:
        return ()
    configured = hero_rule.get("skills")
    if type(configured) not in (list, tuple):
        _fail("achievement-skill-config-invalid")
    skill_ids = configured[:5]
    if (any(not _uint(skill_id, positive=True) for skill_id in skill_ids)
            or len(skill_ids) != len(set(skill_ids))):
        _fail("achievement-skill-config-invalid")
    return tuple(skill_ids)


def _base_skill_level_sum(hero_id: int, base: dict) -> int:
    eligible = set(_configured_skill_ids(hero_id))
    if "skill" not in base:
        return 0
    skill_rows = base["skill"]
    if type(skill_rows) is not list:
        _fail("achievement-skill-list-invalid")
    seen_positive_ids = set()
    levels: dict[int, int] = {}
    for row in skill_rows:
        if type(row) is not dict:
            _fail("achievement-skill-row-invalid")
        if "skill_id" not in row:
            if ("skill_level" in row
                    and (not _uint(row["skill_level"])
                         or row["skill_level"] > growth_rules.SKILL_LEVEL_MAX)):
                _fail("achievement-skill-level-invalid")
            continue
        skill_id = row["skill_id"]
        if not _uint(skill_id):
            _fail("achievement-skill-id-invalid")
        skill_level = None
        if "skill_level" in row:
            skill_level = row["skill_level"]
            if (not _uint(skill_level)
                    or skill_level > growth_rules.SKILL_LEVEL_MAX):
                _fail("achievement-skill-level-invalid")
        if skill_id == 0:
            continue
        if skill_id in seen_positive_ids:
            _fail("achievement-skill-duplicate-id")
        seen_positive_ids.add(skill_id)
        if skill_id in eligible and skill_level is not None:
            levels[skill_id] = skill_level
    return sum(levels.values())


def _derived_progress(
    rule: dict,
    heroes: list[tuple[int, dict, dict]],
    own: object,
    values: object,
    achievement_id: int,
) -> int | None:
    condition = rule["condition"]
    parameter = rule["parameter"]
    if condition == 101:
        if (type(parameter) is not list or len(parameter) != 1
                or type(parameter[0]) is not int):
            _fail("achievement-race-parameter-invalid")
        race = parameter[0]
        if race not in {1, 2, 3, 4, 5, 9}:
            _fail("achievement-race-unsupported")
        return sum(1 for hero_id, _base, _row in heroes
                   if rules.HERO_RACE.get(hero_id) == race)
    if condition == 102:
        if type(parameter) is not list or len(parameter) < 2:
            _fail("achievement-level-parameter-invalid")
        selector, threshold = parameter[0], parameter[1]
        if type(selector) is not int or type(threshold) is not int or threshold <= 0:
            _fail("achievement-level-parameter-invalid")
        if selector != 0:
            return None
        return sum(1 for _hero_id, base, _row in heroes
                   if base.get("level") is not None and base["level"] >= threshold)
    if condition == 105:
        if (type(parameter) is not list or len(parameter) != 2
                or type(parameter[0]) is not int or type(parameter[1]) is not int
                or parameter[1] <= 0):
            _fail("achievement-star-parameter-invalid")
        if parameter[0] != 0:
            return None
        threshold = parameter[1]
        return sum(1 for _hero_id, base, _row in heroes
                   if (star := _star_value(base)) is not None and star >= threshold)
    if condition == 106:
        if (type(parameter) is not list or len(parameter) != 2
                or type(parameter[0]) is not int or type(parameter[1]) is not int
                or parameter[1] <= 0):
            _fail("achievement-skill-parameter-invalid")
        if parameter[0] != 0:
            return None
        threshold = parameter[1]
        return sum(1 for hero_id, base, _row in heroes
                   if _base_skill_level_sum(hero_id, base) >= threshold)
    if condition == 109:
        if (type(parameter) is not list or len(parameter) != 2
                or type(parameter[0]) is not int or type(parameter[1]) is not int
                or not 1 <= parameter[1] <= 5):
            _fail("achievement-archive-level-parameter-invalid")
        selector, threshold = parameter
        if selector != 0:
            return None
        if type(own) is not dict:
            _fail("achievement-archive-state-invalid")
        if "archives" not in own:
            return None
        archive_rows = own["archives"]
        if type(archive_rows) is not list:
            _fail("achievement-archive-state-invalid")
        # A missing EXP field is incomplete state. Keep the typed provider's
        # progress as a lower bound instead of treating unknown affection as 0.
        seen_archive_ids = set()
        for archive in archive_rows:
            if type(archive) is not dict:
                _fail("achievement-archive-state-invalid")
            archive_id = archive.get("archive_id")
            if (not _uint(archive_id, positive=True)
                    or archive_id not in archive_text_rules.ARCHIVE_HERO_IDS
                    or archive_id in seen_archive_ids):
                _fail("achievement-archive-state-invalid")
            seen_archive_ids.add(archive_id)
            if "exp" not in archive:
                return None
            if not _uint(archive["exp"]):
                _fail("achievement-archive-state-invalid")
        try:
            archive_levels = archive_text_rules.eligible_archive_texts(own)
        except ValueError:
            _fail("achievement-archive-state-invalid")
        return sum(1 for levels in archive_levels.values() if threshold in levels)
    if condition == 110:
        if (type(parameter) is not list or len(parameter) != 2
                or type(parameter[0]) is not int or type(parameter[1]) is not int
                or not 1 <= parameter[1] <= 100):
            _fail("achievement-proficiency-parameter-invalid")
        selector, threshold = parameter
        if selector != 0:
            return None
        clear_times = []
        for _hero_id, _base, hero in heroes:
            if "clear_times" not in hero:
                return None
            value = hero["clear_times"]
            if not _uint(value):
                _fail("achievement-proficiency-value-invalid")
            clear_times.append(value)
        return sum(1 for value in clear_times if min(value, 100) >= threshold)
    if condition in (260, 261):
        expected = _MIMIR_ACHIEVEMENT_RULES.get(achievement_id)
        if (expected is None or expected[:2] != (condition, rule["need"])
                or parameter != [0]):
            return None
        if type(values) is not dict:
            return None
        provider = values.get(50001)
        if type(provider) is not dict:
            return None
        field, chip_type = expected[3], expected[2]
        rows = provider.get(field)
        if rows is None:
            return None
        if (type(rows) is not list
                or any(not _uint(chip_id, positive=True)
                       or chip_rules.CHIPS.get(chip_id, (None,))[0] != chip_type
                       for chip_id in rows)
                or len(rows) != len(set(rows))):
            _fail("achievement-mimir-owned-state-invalid")
        return len(rows)
    return None


def advance_provider(values: object, own: object, now: object) -> dict:
    """Refresh supported owned-hero metrics without lowering typed progress.

    The incoming typed progress is an authoritative lower bound. This keeps
    older or externally advanced progress intact while allowing current hero
    ownership, levels, star thresholds, base skill levels, canonical archive
    affection levels, and hero proficiency to advance 101, 102, 105, 106, 109,
    and 110. Missing archive/proficiency fields do not erase or lower progress.
    """
    if type(values) is not dict or not _uint(now, positive=True):
        _fail("achievement-advance-input-invalid")
    provider = values.get(PROVIDER_COMMAND)
    if type(provider) is not dict:
        _fail("achievement-provider-unavailable")
    result = deepcopy(provider)
    rows, _by_id = _achievement_rows(result)
    heroes = _owned_heroes(own)
    for row in rows:
        rule = rules.ACHIEVEMENT_RULES.get(row["id"])
        if rule is None or rule["condition"] not in (101, 102, 105, 106, 109, 110, 260, 261):
            continue
        derived = _derived_progress(rule, heroes, own, values, row["id"])
        if derived is None:
            continue
        progress = max(row["progress"], derived)
        if progress > _UINT32_MAX:
            _fail("achievement-progress-overflow")
        if progress != row["progress"]:
            row["progress"] = progress
        if progress >= rule["need"] and row["achieve_time"] == 0:
            row["achieve_time"] = now
    return result


def advance_mimir_provider(values: object, now: object) -> dict:
    """Advance only configured Mimir ownership counters from the live 50001 view."""
    if type(values) is not dict or not _uint(now, positive=True):
        _fail("achievement-advance-input-invalid")
    provider = values.get(PROVIDER_COMMAND)
    if type(provider) is not dict:
        _fail("achievement-provider-unavailable")
    result = deepcopy(provider)
    rows, _by_id = _achievement_rows(result)
    for row in rows:
        rule = rules.ACHIEVEMENT_RULES.get(row["id"])
        if rule is None or rule["condition"] not in (260, 261):
            continue
        derived = _derived_progress(rule, [], None, values, row["id"])
        if derived is None:
            continue
        progress = max(row["progress"], derived)
        if progress > _UINT32_MAX:
            _fail("achievement-progress-overflow")
        if progress != row["progress"]:
            row["progress"] = progress
        if progress >= rule["need"] and row["achieve_time"] == 0:
            row["achieve_time"] = now
    return result


def progress_notification(before: object, after: object) -> tuple[int, str, dict] | None:
    """Build a minimal sc_53003 update for changed achievement protocol rows."""
    _before_rows, before_by_id = _achievement_rows(before)
    _after_rows, after_by_id = _achievement_rows(after)
    changed = []
    for achievement_id in sorted(after_by_id):
        after_row = after_by_id[achievement_id]
        before_row = before_by_id.get(achievement_id)
        fields = ("id", "progress", "achieve_time", "complete_flag")
        if before_row is not None and all(before_row.get(field) == after_row.get(field)
                                          for field in fields):
            continue
        changed.append({field: after_row[field] for field in fields})
    if not changed:
        return None
    return 53003, "p53_pb.sc_53003", {"achievement_progress": changed}


def _wallet_balance_from_values(values: object, item_id: int) -> int:
    provider_id = rules.WALLET_PROVIDERS.get(item_id)
    provider = values.get(provider_id) if type(values) is dict and provider_id is not None else None
    if type(provider) is not dict or type(provider.get("currency_list")) is not list:
        _fail("achievement-wallet-provider-unavailable")
    matches = [row for row in provider["currency_list"]
               if type(row) is dict and row.get("id") == item_id]
    if len(matches) > 1:
        _fail("achievement-wallet-duplicate-item")
    if matches:
        amount = matches[0].get("num")
        if not _uint(amount):
            _fail("achievement-wallet-value-invalid")
        return amount
    return 0


def _values_with_wallet_balances(values: object, balances: object,
                                item_ids: tuple[int, ...] = (_STORY_POINTS_ITEM_ID,)) -> dict:
    if type(values) is not dict or type(balances) is not dict:
        _fail("achievement-wallet-preview-invalid")
    result = dict(values)
    for item_id in item_ids:
        provider_id = rules.WALLET_PROVIDERS.get(item_id)
        if provider_id not in (15009, 17009):
            _fail("achievement-wallet-provider-unavailable")
        balance = balances.get(item_id, 0)
        if not _uint(balance):
            _fail("achievement-wallet-value-invalid")
        current = result.get(provider_id)
        if type(current) is not dict:
            _fail("achievement-wallet-provider-unavailable")
        provider = deepcopy(current)
        field = "currency_list" if provider_id == 15009 else "material_list"
        rows = provider.get(field)
        if type(rows) is not list:
            _fail("achievement-wallet-provider-unavailable")
        matches = [row for row in rows if type(row) is dict and row.get("id") == item_id]
        if len(matches) > 1:
            _fail("achievement-wallet-duplicate-item")
        if matches:
            matches[0]["num"] = balance
        else:
            rows.append({"id": item_id, "num": balance})
        result[provider_id] = provider
    return result


def _story_points(values: object) -> int:
    return _wallet_balance_from_values(values, _STORY_POINTS_ITEM_ID)


def _reward_groups(reward: object) -> tuple[dict[int, int], dict[int, int]]:
    if type(reward) is not list or not reward:
        _fail("achievement-reward-invalid")
    wallets: Counter[int] = Counter()
    profile_assets: Counter[int] = Counter()
    for pair in reward:
        if (type(pair) is not list or len(pair) != 2
                or not _uint(pair[0], positive=True) or not _uint(pair[1], positive=True)):
            _fail("achievement-reward-invalid")
        item_id, amount = pair
        provider_id = rules.WALLET_PROVIDERS.get(item_id)
        if provider_id in (15009, 17009):
            wallets[item_id] += amount
        elif (item_id in rules.FRAME_REWARD_ITEMS
              or item_id in rules.ASSET_REWARD_ROUTES) and amount == 1:
            profile_assets[item_id] += amount
        else:
            _fail("achievement-reward-unsupported")
    if any(amount > _UINT32_MAX for amount in wallets.values()):
        _fail("achievement-reward-overflow")
    if any(amount != 1 for amount in profile_assets.values()):
        _fail("achievement-profile-asset-reward-invalid")
    return dict(wallets), dict(profile_assets)


def _frame_rows(provider: object, timestamp: int | None = None) -> tuple[list[dict], dict[int, dict]]:
    if type(provider) is not dict or type(provider.get(_FRAME_FIELD)) is not list:
        _fail("achievement-frame-provider-unavailable")
    rows = provider[_FRAME_FIELD]
    by_id = {}
    for row in rows:
        if (type(row) is not dict or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("obtain_time"))
                or not _uint(row.get("lasted_time"))
                or (timestamp is not None and row.get("obtain_time") > timestamp)):
            _fail("achievement-frame-row-invalid")
        if row["id"] in by_id:
            _fail("achievement-frame-duplicate-id")
        by_id[row["id"]] = row
    return rows, by_id


def _grant_frames(values: object, frame_ids: set[int], timestamp: int) -> dict | None:
    result, _gained = _grant_profile_assets(values, frame_ids, timestamp)
    return result


def _profile_asset_route(item_id: int) -> tuple[str, str] | None:
    if item_id in rules.FRAME_REWARD_ITEMS:
        return _FRAME_FIELD, "lasted_item_info"
    route = rules.ASSET_REWARD_ROUTES.get(item_id)
    if type(route) is not dict or route.get("provider_command") != _FRAME_PROVIDER_COMMAND:
        return None
    field, wire = route.get("field"), route.get("wire")
    if type(field) is not str or wire not in ("uint32", "lasted_item_info"):
        return None
    return field, wire


def _profile_rows(provider: dict, field: str, wire: str,
                  timestamp: int) -> tuple[list, dict[int, object]]:
    if field not in provider:
        provider[field] = []
    rows = provider[field]
    if type(rows) is not list:
        _fail("achievement-profile-asset-list-invalid")
    by_id: dict[int, object] = {}
    for row in rows:
        if wire == "uint32":
            if not _uint(row, positive=True):
                _fail("achievement-profile-asset-id-invalid")
            item_id = row
        else:
            if (type(row) is not dict or not _uint(row.get("id"), positive=True)
                    or not _uint(row.get("lasted_time"))
                    or not _uint(row.get("obtain_time"))
                    or row["obtain_time"] > timestamp):
                _fail("achievement-profile-asset-row-invalid")
            item_id = row["id"]
        if item_id in by_id:
            _fail("achievement-profile-asset-duplicate-id")
        by_id[item_id] = row
    return rows, by_id


def _grant_profile_assets(values: object, item_ids: set[int] | Counter[int],
                          timestamp: int) -> tuple[dict | None, set[int]]:
    if not item_ids:
        return None, set()
    if not _uint(timestamp, positive=True):
        _fail("achievement-profile-asset-time-invalid")
    provider = values.get(_FRAME_PROVIDER_COMMAND) if type(values) is dict else None
    if type(provider) is not dict:
        _fail("achievement-profile-asset-provider-unavailable")
    grouped: dict[tuple[str, str], set[int]] = {}
    for item_id in item_ids:
        route = _profile_asset_route(item_id)
        if route is None:
            _fail("achievement-profile-asset-unsupported")
        grouped.setdefault(route, set()).add(item_id)
    result = deepcopy(provider)
    changed = False
    gained: set[int] = set()
    for (field, wire), route_ids in grouped.items():
        rows, by_id = _profile_rows(result, field, wire, timestamp)
        for item_id in sorted(route_ids):
            existing = by_id.get(item_id)
            if wire == "uint32":
                if existing is not None:
                    continue
                rows.append(item_id)
                by_id[item_id] = item_id
                gained.add(item_id)
                changed = True
                continue
            if existing is not None and existing["lasted_time"] == 0:
                # Permanent ownership remains byte-for-byte stable.
                continue
            if existing is not None:
                existing["obtain_time"] = timestamp
                existing["lasted_time"] = 0
            else:
                row = {"id": item_id, "lasted_time": 0, "obtain_time": timestamp}
                rows.append(row)
                by_id[item_id] = row
            gained.add(item_id)
            changed = True
    return (result if changed else None), gained


def _client_reward_list(rewards: Counter[int]) -> list[dict]:
    # The captured 53005 response orders reward rows by descending item id.
    return [{"id": item_id, "num": rewards[item_id]}
            for item_id in sorted(rewards, reverse=True)]


def _provider_for_preview(self: "Projector", values: dict, own: dict,
                          transaction: dict) -> dict:
    if type(self._provider) is not dict:
        _fail("achievement-provider-unavailable")
    if transaction["kind"] == "achievement_claim":
        source_values = dict(values)
        source_values[PROVIDER_COMMAND] = self._provider
        return advance_provider(source_values, own, transaction["timestamp"])
    provider = deepcopy(self._provider)
    _achievement_rows(provider)
    _story_ids(provider)
    return provider


class Projector:
    """Replay claims into 53001 and permanent frame grants into 32009."""

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._provider_updates: dict[int, dict] = {}
        self._response = {"result": 0, "reward_list": []}

    def observe_owned(self, own: object, timestamp: object) -> bool:
        """Advance owned-derived metrics on a detached 53001 provider copy."""
        if type(self._provider) is not dict or not _uint(timestamp, positive=True):
            _fail("achievement-observer-input-invalid")
        source = deepcopy(self._provider)
        advanced = advance_provider({PROVIDER_COMMAND: source}, own, timestamp)
        changed = advanced != self._provider
        if changed:
            self._provider = advanced
        return changed

    def observe_draw(self, rows: object, timestamp: object) -> bool:
        """Advance only recorded draw events, preserving imported progress."""
        from collections import Counter
        from v5_server.business import h09_draw_rules as draw, h07_servants_rules
        if type(self._provider) is not dict or not _uint(timestamp, positive=True) or type(rows) is not list or len(rows) not in (1, 10):
            _fail('achievement-draw-invalid')
        provider = deepcopy(self._provider)
        achievements, existing = _achievement_rows(provider)
        # A fresh provider may have no rows. Introduce only configured draw
        # counters, with no inferred history; this event supplies their first
        # observed increment. Existing rows remain authoritative baselines.
        for ident, rule in sorted(rules.ACHIEVEMENT_RULES.items()):
            if rule['condition'] in (700, 780, 80001, 80002, 80003, 80004, 80005) and ident not in existing:
                row = {'id': ident, 'progress': 0, 'complete_flag': 0, 'achieve_time': 0}
                achievements.append(row)
                existing[ident] = row
        heroes = [row['id'] for row in rows if row['id'] in draw.STANDARD_S + draw.LIMITED_S + draw.A_HEROES + draw.B_HEROES]
        servants = [row['id'] for row in rows if row['id'] >= 2000000]
        races = Counter(h07_servants_rules.HERO_RACE.get(ident, 0) for ident in heroes)
        races.pop(0, None)
        hero_counts, servant_counts = Counter(heroes), Counter(servants)
        rarity_heroes = Counter(row['rarity'] for row in rows if row['id'] in heroes)
        rarity_servants = Counter(row['rarity'] for row in rows if row['id'] in servants)
        changed = False
        for achievement in achievements:
            rule = rules.ACHIEVEMENT_RULES.get(achievement['id'])
            if rule is None:
                continue
            condition, param = rule['condition'], rule['parameter']
            delta = 0
            if condition == 700 and param == [0]:
                delta = len(rows)
            elif condition == 780 and len(param) == 1:
                delta = sum(1 for ident in servants if ident in draw.SERVANT_S and
                            (param[0] == 0 or (ident // 10000) % 10 == param[0]))
            elif len(rows) == 10:
                if condition == 80001 and len(param) == 2:
                    delta = int(rarity_heroes.get(param[1] + 2, 0) >= param[0])
                elif condition == 80002 and len(param) == 1:
                    delta = int(any(n >= param[0] for n in hero_counts.values()))
                elif condition == 80003 and len(param) == 2 and param[1] == 0:
                    delta = int(any(n >= param[0] for n in races.values()))
                elif condition == 80004 and len(param) == 2:
                    delta = int(rarity_servants.get(param[1], 0) >= param[0])
                elif condition == 80005 and len(param) == 1:
                    delta = int(any(n >= param[0] for n in servant_counts.values()))
            if delta:
                if achievement['progress'] > _UINT32_MAX - delta:
                    _fail('achievement-progress-overflow')
                achievement['progress'] += delta
                if achievement['progress'] >= rule['need'] and achievement['achieve_time'] == 0:
                    achievement['achieve_time'] = timestamp
                changed = True
        if changed:
            self._provider = provider
        return changed

    def observe_mimir_owned(self, values: object, timestamp: object) -> bool:
        """Refresh only Mimir achievement counters after a confirmed chip unlock."""
        if type(values) is not dict or type(self._provider) is not dict:
            _fail("achievement-observer-input-invalid")
        source_values = dict(values)
        source_values[PROVIDER_COMMAND] = self._provider
        advanced = advance_mimir_provider(source_values, timestamp)
        changed = advanced != self._provider
        if changed:
            self._provider = advanced
        return changed

    def observe_core_normal_transition(self, transaction, proof) -> bool:
        """Advance existing c495 achievements from one proved Alpha result."""
        from v5_server.business import h09_core_normal_projector as mode
        from v5_server.business.h09_sqlite_store import canonical
        if type(transaction) is not dict or type(proof) is not dict:
            _fail("achievement-core-normal-transition-invalid")
        after_projector = proof.get("after_projector")
        proof_values = proof.get("values")
        if (canonical(proof.get("transaction")) != canonical(transaction)
                or type(after_projector) is not mode.Projector
                or type(proof_values) is not dict):
            _fail("achievement-core-normal-transition-invalid")
        difficulty = mode.accepted_alpha_difficulty(transaction, after_projector)
        if difficulty is None:
            return False
        if type(difficulty) is not int or not 1 <= difficulty <= 8:
            _fail("achievement-core-normal-difficulty-invalid")
        if type(self._provider) is not dict:
            return False
        timestamp = transaction["timestamp"]
        provider = deepcopy(self._provider)
        _rows, existing = _achievement_rows(provider)
        changed = False
        for achievement_id in CORE_NORMAL_C495_ACHIEVEMENT_IDS:
            row = existing.get(achievement_id)
            if row is None:
                continue
            threshold = _core_normal_c495_achievement_difficulty(achievement_id)
            rule = rules.ACHIEVEMENT_RULES[achievement_id]
            if (difficulty < threshold or row["complete_flag"] != 0
                    or row["progress"] >= rule["need"]):
                continue
            row["progress"] = rule["need"]
            if row["achieve_time"] == 0:
                row["achieve_time"] = timestamp
            changed = True
        if changed:
            self._provider = provider
        return changed

    def observe_rogueteam_transition(self, transaction, after_projector):
        """Observe proved mode facts without changing any existing claim flag."""
        from v5_server.business import h09_rogueteam_projector as mode
        from v5_server.business import h09_rogueteam_shared_progress as shared_progress
        from v5_server.business import h09_rogueteam_task_data as progress_catalog
        from v5_server.business import h09_rogueteam_task_rules as progress_rules
        mode.validate_intent(transaction)
        if type(after_projector) is not mode.Projector:
            _fail('achievement-rogueteam-transition-invalid')
        after_projector.validate_current()
        state = after_projector._state
        if state is None or state['version'] != 2 or not after_projector._changed:
            return False
        timestamp = transaction['timestamp']
        if type(self._provider) is not dict or not _uint(timestamp, positive=True):
            _fail('achievement-rogueteam-provider-unavailable')
        progress = progress_rules.evaluate_achievements(state['outside'], state['stats'])
        planned = after_projector._effects.get('achievement_targets')
        if planned is not None and progress != planned:
            _fail('achievement-rogueteam-plan-mismatch')
        provider = deepcopy(self._provider)
        rows, existing = _achievement_rows(provider)
        rogue_rows = [
            {field: row[field] for field in (
                'id', 'progress', 'complete_flag', 'achieve_time')}
            for row in rows if row['id'] in progress_catalog.ACHIEVEMENT_IDS
        ]
        projected_rows = shared_progress.project_achievements(
            state['outside'], state['stats'], rogue_rows, timestamp,
        )
        changed = False
        for projected in projected_rows:
            ident = projected['id']
            row = existing.get(ident)
            if row is None:
                rows.append(deepcopy(projected))
                row = rows[-1]
                existing[ident] = row
                changed = True
                continue
            if (row['progress'] != projected['progress']
                    or row['achieve_time'] != projected['achieve_time']):
                row['progress'] = projected['progress']
                row['achieve_time'] = projected['achieve_time']
                changed = True
        if changed:
            self._provider = provider
        return changed

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("achievement-projection-invalid")
        trial = deepcopy(self)
        trial._provider_updates = {}
        trial._response = {"result": 0, "reward_list": []}
        provider = _provider_for_preview(trial, values, own, transaction)
        rows, by_id = _achievement_rows(provider)
        request = transaction["request"]
        wallet_rewards: Counter[int] = Counter()
        profile_asset_rewards: set[int] = set()

        if transaction["kind"] == "achievement_claim":
            validated = []
            for achievement_id in request["id"]:
                row = by_id.get(achievement_id)
                rule = rules.ACHIEVEMENT_RULES.get(achievement_id)
                if row is None or rule is None:
                    _fail("achievement-not-local")
                if row["complete_flag"] != 0:
                    validated.append((row, None, None))
                    continue
                if row["progress"] < rule["need"]:
                    _fail("achievement-not-ready")
                wallet, profile_assets = _reward_groups(rule["reward"])
                validated.append((row, wallet, profile_assets))

            for row, wallet, profile_assets in validated:
                if wallet is None:
                    continue
                for item_id, amount in wallet.items():
                    wallet_rewards[item_id] += amount
                profile_asset_rewards.update(profile_assets)
                row["complete_flag"] = 1
                if row["achieve_time"] == 0:
                    row["achieve_time"] = transaction["timestamp"]
            if any(amount > _UINT32_MAX for amount in wallet_rewards.values()):
                _fail("achievement-reward-overflow")

            configured_rewards: Counter[int] = Counter()
            for row, wallet, _profile_assets in validated:
                if wallet is None:
                    continue
                for item_id, amount in rules.ACHIEVEMENT_RULES[row["id"]]["reward"]:
                    configured_rewards[item_id] += amount

            trial._provider = provider
            trial._response = {"result": 0, "reward_list": _client_reward_list(
                configured_rewards
            )}
            profile_provider, _gained = _grant_profile_assets(
                values, profile_asset_rewards, transaction["timestamp"],
            )
            if profile_provider is not None:
                trial._provider_updates[_FRAME_PROVIDER_COMMAND] = profile_provider
            refunds = dict(wallet_rewards)
        else:
            story_id = request["id"]
            story_rows, read_ids = _story_ids(provider)
            if story_id in read_ids:
                trial._provider = provider
                return trial, own if shared else deepcopy(own), {}, {}
            unlock_point = rules.STORY_UNLOCK_POINTS.get(story_id)
            if unlock_point is None or _story_points(values) < unlock_point:
                _fail("achievement-story-locked")
            story_rows.append(story_id)
            trial._provider = provider
            refunds = {}

        return trial, own if shared else deepcopy(own), {}, refunds

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("achievement-inventory-invalid")
        preview_values = _values_with_wallet_balances(values, balances)
        trial, own_candidate, costs, refunds = self.preview(
            transaction, own, preview_values, shared=False,
        )
        if costs:
            _fail("achievement-cost-unexpected")
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in sorted(refunds.items()):
            provider_id = rules.WALLET_PROVIDERS.get(item_id)
            if provider_id not in (15009, 17009) or not _uint(amount, positive=True):
                _fail("achievement-wallet-reward-invalid")
            if item_id in next_sources and next_sources[item_id] != provider_id:
                _fail("achievement-wallet-source-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current) or current > _UINT32_MAX - amount:
                _fail("achievement-wallet-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = provider_id

        self.__dict__.update(trial.__dict__)
        if own_candidate is not own:
            own.clear()
            own.update(own_candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return deepcopy(self._response.get("reward_list", []))

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("achievement-render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values


def _permanent_frame_ids(provider: object, timestamp: int) -> set[int]:
    rows, by_id = _frame_rows(provider, timestamp)
    return {frame_id for frame_id, row in by_id.items()
            if row["lasted_time"] == 0 and frame_id in rules.FRAME_REWARD_ITEMS}


def _permanent_profile_asset_ids(provider: object, timestamp: int,
                                 item_ids: set[int]) -> set[int]:
    if type(provider) is not dict:
        _fail("achievement-profile-asset-provider-unavailable")
    source = deepcopy(provider)
    grouped: dict[tuple[str, str], set[int]] = {}
    for item_id in item_ids:
        route = _profile_asset_route(item_id)
        if route is None:
            _fail("achievement-profile-asset-unsupported")
        grouped.setdefault(route, set()).add(item_id)
    owned = set()
    for (field, wire), route_ids in grouped.items():
        _rows, by_id = _profile_rows(source, field, wire, timestamp)
        for item_id in route_ids:
            row = by_id.get(item_id)
            if row is not None and (wire == "uint32" or row["lasted_time"] == 0):
                owned.add(item_id)
    return owned


def _reply(connection: object, frame: object, result: int, response: dict | None = None,
           *, setting: tuple | None = None, notifications: list | None = None):
    _request_message, response_message = _RPC_MESSAGES[frame.command]
    response_values = response if response is not None else {"result": result}
    if frame.command == 53004 and "reward_list" not in response_values:
        response_values = dict(response_values, reward_list=[])
    return connection._encode_owned_rpc_reply(
        frame, frame.command + 1, response_message,
        "achievement_updated" if result == 0 else "achievement_rejected",
        setting=setting, response_values=response_values,
        notifications=[] if notifications is None else notifications,
    )


def handle_achievement_rpc(connection: object, frame: object):
    """Handle 53004/53006 with preflight encoding and one role-ledger CAS."""
    command = getattr(frame, "command", None)
    plan = getattr(connection, "_plan", None)
    if (command not in _RPC_MESSAGES
            or not getattr(plan, "_role_transactions_enabled", False)):
        return None
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_role_transactions import inventory_notification
    from v5_server.business.h07_settings_store import SettingsStoreError

    request_message, _response_message = _RPC_MESSAGES[command]
    fields = {"id"}
    repeated_fields = {"id"} if command == 53004 else set()
    request = connection._decode_owned_rpc(
        frame, request_message, "achievement-rpc-payload-invalid", fields,
        repeated_fields=repeated_fields,
    )
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return _reply(connection, frame, 2)

    try:
        settings = store.snapshot()
        now = plan._now()
        transaction = make_transaction(command, request, now)
        if transaction is None:
            return _reply(connection, frame, 2)
        _day, _days, initial, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        provider_commands = {PROVIDER_COMMAND, *DEPENDENCY_PROVIDER_COMMANDS}
        before_overlays, after_overlays = {}, {}
        before_own, before_balances, before_sources, _rewards = plan._role_projection(
            now, settings, initial, sources, provider_overlays=before_overlays,
            provider_commands=provider_commands,
        )
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        after_own, after_balances, after_sources, _rewards = plan._role_projection(
            now, candidate, initial, sources, provider_overlays=after_overlays,
            provider_commands=provider_commands,
        )

        from v5_server.business import h07_gear_rpc as gear_rules
        values = gear_rules._seed_values(plan)
        before_values = gear_rules.preview_values_with_balances(values, before_balances)
        before_values = _values_with_wallet_balances(before_values, before_balances)
        before_values.update(before_overlays)
        before_values[14009] = before_own
        preview, _own, costs, refunds = Projector(before_values).preview(
            transaction, before_own, before_values, shared=True,
        )
        if costs:
            _fail("achievement-cost-unexpected")
        response_values = deepcopy(preview._response)
        if command == 53006:
            response_values = {"result": 0}
        if type(response_values) is not dict or response_values.get("result") != 0:
            _fail("achievement-response-invalid")

        unchanged = (before_own == after_own and before_balances == after_balances
                     and before_sources == after_sources and all(
            before_overlays.get(provider, values.get(provider))
            == after_overlays.get(provider, values.get(provider))
            for provider in provider_commands
        ))
        if unchanged:
            return _reply(connection, frame, 0, response_values)

        changed = sorted(item_id for item_id in set(before_balances) | set(after_balances)
                         if before_balances.get(item_id, 0) != after_balances.get(item_id, 0))
        notifications = []
        inventory = inventory_notification(changed, after_balances, after_sources, values) if changed else None
        if command == 53004:
            profile_item_ids = {
                row["id"] for row in response_values.get("reward_list", [])
                if (type(row) is dict and type(row.get("id")) is int
                    and (row["id"] in rules.FRAME_REWARD_ITEMS
                         or row["id"] in rules.ASSET_REWARD_ROUTES))
            }
            before_profile = before_overlays.get(
                _FRAME_PROVIDER_COMMAND, values.get(_FRAME_PROVIDER_COMMAND),
            )
            after_profile = after_overlays.get(
                _FRAME_PROVIDER_COMMAND, values.get(_FRAME_PROVIDER_COMMAND),
            )
            if profile_item_ids and type(before_profile) is dict and type(after_profile) is dict:
                before_owned = _permanent_profile_asset_ids(before_profile, now, profile_item_ids)
                after_owned = _permanent_profile_asset_ids(after_profile, now, profile_item_ids)
                gained = sorted(after_owned - before_owned)
            else:
                gained = []
            if gained:
                if inventory is None:
                    inventory = (17023, "p17_pb.sc_17023", {"normal_items": []})
                normal_items = inventory[2].setdefault("normal_items", [])
                normal_items.extend({"id": item_id, "num": 1, "time_valid": 0}
                                    for item_id in gained)
        if inventory is not None:
            notifications.append(inventory)
    except (ValueError, InitializationError, SettingsStoreError,
            TypeError, KeyError, IndexError, AttributeError, OverflowError):
        return _reply(connection, frame, 2)

    try:
        return _reply(
            connection, frame, 0, response_values,
            setting=("role_transaction", (transaction, settings["revision"])),
            notifications=notifications,
        )
    except (SettingsStoreError, InitializationError):
        return _reply(connection, frame, 2)


__all__ = [
    "CORE_NORMAL_C495_ACHIEVEMENT_IDS",
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "RPC_SPECS", "RESULT_ONLY_RESPONSE",
    "RULES_SHA256", "TRANSACTION_KINDS", "Projector", "advance_mimir_provider",
    "advance_provider", "core_normal_rows",
    "allowed_targets", "handle_achievement_rpc", "make_transaction",
    "validate_intent", "validate_transaction",
]
