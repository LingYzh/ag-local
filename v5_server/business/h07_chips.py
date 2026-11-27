"""Replay chip unlocks and hero-chip slot changes against pinned client data."""
from __future__ import annotations

from copy import copy, deepcopy
from types import MappingProxyType

from v5_server.business import h07_chips_rules as rules
from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS, MINIMUM_EXP
from v5_server.network.codec import Codec, CodecError, Field

PROVIDER_COMMAND = 50001
REPLAY_KEY = (50001, "chips")
# Reserved internal values namespace: protocol command IDs are positive and
# fresh-policy markers use zero, so this private key stays JSON-sortable beside
# them and can never be rendered as a wire provider.
MIMIR_PRIVATE_KEY = -50001
TRANSACTION_KINDS = frozenset({
    "chip_unlock", "chip_install", "mimir_chip_manage", "mimir_chip_reset",
    "mimir_plan_apply",
})
RULES_SHA256 = rules.RULES_SHA256
NOTIFY_PROVIDER = False
RESULT_ONLY_RESPONSE = True
NO_TASK_EFFECT = True  # Costs only item 47; no gold, hero growth or task event.
RPC_SPECS = {
    50002: ("chip_unlock", "p50_pb.cs_50002", "p50_pb.sc_50003", {"id"}, set()),
    50018: ("chip_install", "p50_pb.cs_50018", "p50_pb.sc_50019",
            {"hero_id", "slot_id", "secondary"}, set()),
    50006: ("mimir_chip_manage", "p50_pb.cs_50006", "p50_pb.sc_50007",
            {"kernel_id", "secondary_id", "oper"}, set()),
    50014: ("mimir_plan_apply", "p50_pb.cs_50014", "p50_pb.sc_50015",
            {"kernel_chip_id", "proposal_id"}, set()),
    50016: ("mimir_chip_reset", "p50_pb.cs_50016", "p50_pb.sc_50017",
            {"kernel_id"}, set()),
}
_FIELDS = {1: "unlock_kernel_chip", 2: "unlock_secondary_chip",
           3: "unlock_hero_chip", 4: "unlock_reviser_chip"}
_HERO_SLOTS = {}
for _chip_id, _config in rules.CHIPS.items():
    if _config[0] == 3:
        _HERO_SLOTS.setdefault(_config[1], set()).add(_config[2])
_HERO_IDS = frozenset(_HERO_SLOTS)
_PROVIDER_FIELDS = frozenset((*_FIELDS.values(), "hero_chip_state"))
_MIMIR_KERNEL_IDS = frozenset(
    chip_id for chip_id, config in rules.CHIPS.items() if config[0] == 1
)
_MIMIR_SECONDARY_IDS = frozenset(
    chip_id for chip_id, config in rules.CHIPS.items() if config[0] == 2
)

# Fixed compatibility extension for the reviewed current client. Codec itself
# remains closed to unknown messages and fields; only initialization's
# controlled codec clone receives these exact descriptors.
CODEC_EXTENSIONS = MappingProxyType({
    "p50_pb.cs_50006": (
        Field("kernel_id", 1, "uint32", "required", None),
        Field("secondary_id", 2, "uint32", "required", None),
        Field("oper", 3, "uint32", "required", None),
    ),
    "p50_pb.sc_50007": (Field("result", 1, "uint32", "required", None),),
    "p50_pb.cs_50016": (Field("kernel_id", 1, "uint32", "required", None),),
    "p50_pb.sc_50017": (Field("result", 1, "uint32", "required", None),),
})


def apply_codec_extensions(codec):
    """Return a strict codec clone with only reviewed Mimir messages added."""
    if not isinstance(codec, Codec) or type(getattr(codec, "messages", None)) is not MappingProxyType:
        raise CodecError("invalid extension codec")
    messages = dict(codec.messages)
    for name, extension_fields in CODEC_EXTENSIONS.items():
        current = messages.get(name)
        if current is None:
            messages[name] = extension_fields
            continue
        if current == extension_fields:
            continue
        by_number = {field.number: field for field in current}
        by_name = {field.name: field for field in current}
        for field in extension_fields:
            if field.number in by_number or field.name in by_name:
                raise CodecError("Mimir codec extension collision")
        # A partial pre-existing definition would create a message that is
        # neither the frozen contract nor the complete reviewed extension.
        raise CodecError("Mimir codec extension collision")
    clone = copy(codec)
    clone.messages = MappingProxyType(messages)
    return clone


def _provider_with_owned_fields(base, source, *, detached):
    if type(source) is not dict:
        _fail("provider-invalid")
    result = deepcopy(base) if detached and type(base) is dict else (
        dict(base) if type(base) is dict else {}
    )
    for field in _PROVIDER_FIELDS:
        if field in source:
            result[field] = deepcopy(source[field]) if detached else source[field]
        else:
            result.pop(field, None)
    return result


def export_mimir_loadouts(projector):
    """Copy the current private loadout DTO, preserving legacy unknown state."""
    value = getattr(projector, "_mimir_loadouts", None)
    if type(value) is not dict:
        return None
    return deepcopy(value)


def fresh_mimir_loadouts(provider):
    """Mark only currently owned configured kernels known-empty on a fresh save."""
    if type(provider) is not dict or type(provider.get("unlock_kernel_chip")) is not list:
        return {}
    return {
        kernel: [] for kernel in provider["unlock_kernel_chip"]
        if _uint(kernel, 1) and kernel in _MIMIR_KERNEL_IDS
    }


def mimir_loadout_for_kernel(values, kernel_id):
    """Return an explicitly known current loadout, or None for unknown."""
    if type(values) is not dict or MIMIR_PRIVATE_KEY not in values:
        return None
    loadouts = values[MIMIR_PRIVATE_KEY]
    if type(loadouts) is not dict:
        _fail("mimir-loadouts-invalid")
    provider = values.get(PROVIDER_COMMAND)
    if type(provider) is not dict:
        _fail("mimir-provider-unavailable")
    loadouts = _validate_mimir_loadouts(loadouts, provider)
    if kernel_id not in loadouts:
        return None
    row = loadouts[kernel_id]
    return list(row)


def _fail(code):
    raise ValueError("chip-" + code)


def _uint(value, minimum=0):
    return type(value) is int and minimum <= value <= 0xFFFFFFFF


def _provider(value):
    if type(value) is not dict:
        _fail("provider-invalid")
    for chip_type, field in _FIELDS.items():
        rows = value.get(field)
        if (type(rows) is not list or any(not _uint(chip, 1) for chip in rows)
                or len(rows) != len(set(rows))):
            _fail("provider-invalid")
        for chip in rows:
            if not _uint(chip, 1) or chip not in rules.CHIPS or rules.CHIPS[chip][0] != chip_type:
                _fail("provider-invalid")
    state = value.get("hero_chip_state", [])
    if type(state) is not list:
        _fail("provider-invalid")
    seen_heroes = set()
    unlocked = set(value["unlock_hero_chip"])
    for row in state:
        if (type(row) is not dict or not {"hero_id"}.issubset(row)
                or set(row) - {"hero_id", "secondary"}
                or not _uint(row.get("hero_id"), 1) or row["hero_id"] not in _HERO_IDS
                or row["hero_id"] in seen_heroes):
            _fail("provider-invalid")
        hero_id = row["hero_id"]
        seen_heroes.add(hero_id)
        secondary = row.get("secondary", [])
        if type(secondary) is not list:
            _fail("provider-invalid")
        seen_slots = set()
        for chip_id in secondary:
            if not _uint(chip_id):
                _fail("provider-invalid")
            # The client keeps zero placeholders in this repeated field and
            # skips them while rebuilding its role-type map.
            if chip_id == 0:
                continue
            config = rules.CHIPS.get(chip_id)
            if (config is None or config[0] != 3 or config[1] != hero_id
                    or config[2] not in _HERO_SLOTS[hero_id] or config[2] in seen_slots
                    or chip_id not in unlocked):
                _fail("provider-invalid")
            seen_slots.add(config[2])
    return value


def _fresh_policy_v10(values):
    marker = values.get(0) if type(values) is dict else None
    return type(marker) is dict and marker.get("fresh_policy_version") == 10


def _validate_mimir_secondary(chips, provider, *, require_owned):
    if (type(chips) is not list or len(chips) > 2
            or any(not _uint(chip, 1) or chip not in _MIMIR_SECONDARY_IDS for chip in chips)
            or len(chips) != len(set(chips))):
        _fail("mimir-secondary-invalid")
    unlocked = provider.get("unlock_secondary_chip", [])
    if (type(unlocked) is not list
            or any(not _uint(chip, 1) or chip not in _MIMIR_SECONDARY_IDS
                   for chip in unlocked)
            or len(unlocked) != len(set(unlocked))):
        _fail("mimir-secondary-provider-invalid")
    if require_owned and any(chip not in unlocked for chip in chips):
        _fail("mimir-secondary-unowned")
    seen_spec_chars = set()
    for chip in chips:
        # In the pinned ChipCfg projection, tuple[1] is spec_char. It is zero
        # for all currently supported type-2 chips, but remains enforced for
        # any future reviewed row with a nonzero restriction.
        spec_char = rules.CHIPS[chip][1]
        if spec_char and spec_char in seen_spec_chars:
            _fail("mimir-secondary-mutually-exclusive")
        if spec_char:
            seen_spec_chars.add(spec_char)
    return list(chips)


def _validate_mimir_loadouts(value, provider):
    if type(value) is not dict:
        _fail("mimir-loadouts-invalid")
    unlocked_kernels = provider.get("unlock_kernel_chip", [])
    if (type(unlocked_kernels) is not list
            or any(not _uint(kernel, 1) or kernel not in _MIMIR_KERNEL_IDS
                   for kernel in unlocked_kernels)
            or len(unlocked_kernels) != len(set(unlocked_kernels))):
        _fail("mimir-kernel-provider-invalid")
    result = {}
    for kernel, chips in value.items():
        if (not _uint(kernel, 1) or kernel not in _MIMIR_KERNEL_IDS
                or kernel not in unlocked_kernels):
            _fail("mimir-loadouts-invalid")
        result[kernel] = _validate_mimir_secondary(chips, provider, require_owned=True)
    return result


def _current_provider(values, stored):
    base = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    if base is None:
        base = stored
    if type(base) is not dict:
        _fail("provider-invalid")
    result = deepcopy(base)
    # The two 50001 domains have disjoint DTO fields. Keep proposal rows from
    # h07_mimir_plans while taking chip fields from this projector's state.
    if type(stored) is dict:
        for field in _PROVIDER_FIELDS:
            if field in stored:
                result[field] = deepcopy(stored[field])
    return _provider(result)


def _heroes(own):
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("heroes-invalid")
    result = {}
    for hero in own["hero_info_list"]:
        base = hero.get("hero_base_info") if type(hero) is dict else None
        hero_id = base.get("id") if type(base) is dict else None
        if not _uint(hero_id, 1) or hero_id in result:
            _fail("heroes-invalid")
        result[hero_id] = hero
    return result


def _owned_hero(heroes, hero_id):
    row = heroes.get(hero_id)
    if row is None or row.get("unlock") != 1:
        _fail("hero-unowned")
    return row


def _condition(condition_id, own, values, heroes):
    if condition_id == 0:
        return True
    rule = rules.CONDITIONS.get(condition_id)
    if rule is None:
        _fail("condition-unconfigured")
    kind, params = rule
    if kind == 1014 and len(params) == 1:
        player = values.get(12009)
        level = player.get("user_level") if type(player) is dict else None
        return _uint(level, 1) and level >= params[0]
    if kind not in (1015, 1025, 1026, 1027) or len(params) != 2:
        _fail("condition-unsupported")
    hero_id, required = params
    hero = _owned_hero(heroes, hero_id)
    base = hero["hero_base_info"]
    if kind == 1015:
        actual = base.get("level")
    elif kind == 1026:
        # HeroData.star is the internal HeroStarCfg id (SS=400, SSS=500).
        actual = base.get("star")
    elif kind == 1025:
        rows = base.get("skill_intensify_attribute_list", [])
        if type(rows) is not list:
            _fail("attribute-state-invalid")
        seen, actual = set(), 0
        for row in rows:
            if (type(row) is not dict or not _uint(row.get("index"), 1)
                    or row["index"] in seen or not _uint(row.get("level"))):
                _fail("attribute-state-invalid")
            seen.add(row["index"])
            actual += row["level"]
    else:
        # P08Support.IsConditionAchieved/1027 uses ontology archive.lv;
        # 1028, a separate condition, uses trust.level. Do not conflate them.
        archive_id = next((key for key, forms in ARCHIVE_HERO_IDS.items() if hero_id in forms), None)
        archives = own.get("archives", [])
        if type(archives) is not list:
            _fail("archive-state-invalid")
        rows = [row for row in archives if type(row) is dict and row.get("archive_id") == archive_id]
        if (archive_id is None or len(rows) != 1 or not _uint(rows[0].get("exp"))
                or rows[0]["exp"] > MINIMUM_EXP[-1]):
            _fail("archive-state-invalid")
        actual = sum(rows[0]["exp"] >= minimum for minimum in MINIMUM_EXP)
    return _uint(actual) and actual >= required


def allowed_targets(values):
    if type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict:
        return {}
    # Eligibility is re-evaluated at execution, using the current replayed hero.
    kernel_rows = values[PROVIDER_COMMAND].get("unlock_kernel_chip", [])
    if (type(kernel_rows) is not list
            or any(not _uint(kernel, 1) or kernel not in _MIMIR_KERNEL_IDS
                   for kernel in kernel_rows)
            or len(kernel_rows) != len(set(kernel_rows))):
        return {}
    kernels = {chip for chip in kernel_rows
               if chip in _MIMIR_KERNEL_IDS}
    return {
        "chip_unlock": set(rules.CHIPS), "chip_install": set(_HERO_IDS),
        "mimir_chip_manage": kernels, "mimir_chip_reset": kernels,
        "mimir_plan_apply": kernels,
    }


def validate_intent(transaction):
    if (type(transaction) is not dict or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS or transaction.get("items") != []
            or not _uint(transaction.get("timestamp"), 1)
            or not _uint(transaction.get("target_id"), 1)
            or type(transaction.get("request")) is not dict):
        _fail("intent-invalid")
    request = transaction["request"]
    kind = transaction["kind"]
    if kind == "mimir_chip_manage":
        if (set(request) != {"kernel_id", "secondary_id", "oper"}
                or not _uint(request.get("kernel_id"), 1)
                or request["kernel_id"] != transaction["target_id"]
                or request["kernel_id"] not in _MIMIR_KERNEL_IDS
                or not _uint(request.get("secondary_id"), 1)
                or request["secondary_id"] not in _MIMIR_SECONDARY_IDS
                or type(request.get("oper")) is not int
                or request["oper"] not in (1, 2)):
            _fail("intent-invalid")
        return
    if kind == "mimir_chip_reset":
        if (set(request) != {"kernel_id"} or not _uint(request.get("kernel_id"), 1)
                or request["kernel_id"] != transaction["target_id"]
                or request["kernel_id"] not in _MIMIR_KERNEL_IDS):
            _fail("intent-invalid")
        return
    if kind == "mimir_plan_apply":
        if (set(request) != {"kernel_chip_id", "proposal_id"}
                or not _uint(request.get("kernel_chip_id"), 1)
                or request["kernel_chip_id"] != transaction["target_id"]
                or request["kernel_chip_id"] not in _MIMIR_KERNEL_IDS
                or not _uint(request.get("proposal_id"), 1)):
            _fail("intent-invalid")
        return
    if transaction["kind"] == "chip_unlock":
        if (set(request) != {"id"} or not _uint(request.get("id"), 1)
                or request["id"] != transaction["target_id"]
                or transaction["target_id"] not in rules.CHIPS):
            _fail("intent-invalid")
        return
    if (set(request) != {"hero_id", "slot_id", "secondary"}
            or not _uint(request.get("hero_id"), 1)
            or request["hero_id"] != transaction["target_id"]
            or transaction["target_id"] not in _HERO_IDS
            or not _uint(request.get("slot_id"), 1)
            or request["slot_id"] not in _HERO_SLOTS[transaction["target_id"]]
            or not _uint(request.get("secondary"))):
        _fail("intent-invalid")
    chip_id = request["secondary"]
    if chip_id == 0:
        # The current NewHeroChipView unload callback sends
        # EnabledHeroChip(hero_id, 0, ChipCfg[curChipID].role_type_id).
        # No chip configuration is needed for the zero sentinel.
        return
    config = rules.CHIPS.get(chip_id)
    if (config is None or config[0] != 3 or config[1] != request["hero_id"]
            or config[2] != request["slot_id"]):
        _fail("intent-invalid")


def make_transaction(command, request, now):
    if command == 50002:
        kind = "chip_unlock"
        target_id = request.get("id") if type(request) is dict else None
    elif command == 50018:
        kind = "chip_install"
        target_id = request.get("hero_id") if type(request) is dict else None
    elif command == 50006:
        kind = "mimir_chip_manage"
        target_id = request.get("kernel_id") if type(request) is dict else None
    elif command == 50014:
        kind = "mimir_plan_apply"
        target_id = request.get("kernel_chip_id") if type(request) is dict else None
    elif command == 50016:
        kind = "mimir_chip_reset"
        target_id = request.get("kernel_id") if type(request) is dict else None
    else:
        return None
    candidate = {"kind": kind, "target_id": target_id, "items": [],
                 "timestamp": now, "request": deepcopy(request)}
    try:
        validate_intent(candidate)
    except ValueError:
        return None
    return candidate


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY

    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None
        if type(values) is dict and MIMIR_PRIVATE_KEY in values:
            if type(values[MIMIR_PRIVATE_KEY]) is not dict:
                _fail("mimir-loadouts-invalid")
            self._mimir_loadouts = deepcopy(values[MIMIR_PRIVATE_KEY])
        else:
            self._mimir_loadouts = {}
            if (_fresh_policy_v10(values) and type(self._provider) is dict
                    and type(self._provider.get("unlock_kernel_chip")) is list):
                self._mimir_loadouts = {
                    kernel: [] for kernel in self._provider["unlock_kernel_chip"]
                    if kernel in _MIMIR_KERNEL_IDS
                }
        if type(self._provider) is dict:
            _provider(self._provider)
            self._mimir_loadouts = _validate_mimir_loadouts(
                self._mimir_loadouts, self._provider,
            )

    def replay_into(self, values):
        if self._provider is not None:
            base = values.get(PROVIDER_COMMAND)
            if type(base) is not dict:
                base = self._provider
            values[PROVIDER_COMMAND] = _provider_with_owned_fields(
                base, self._provider, detached=False,
            )
        values[MIMIR_PRIVATE_KEY] = deepcopy(
            getattr(self, "_mimir_loadouts", {}),
        )
        return values

    def private_response_dto(self):
        return {"mimir_loadouts": deepcopy(getattr(self, "_mimir_loadouts", {}))}

    def preview(self, transaction, own, values, *, shared=False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        trial = copy(self)
        provider = _current_provider(values, getattr(self, "_provider", None))
        loadouts = _validate_mimir_loadouts(
            getattr(self, "_mimir_loadouts", values.get(MIMIR_PRIVATE_KEY, {})),
            provider,
        )
        trial._mimir_loadouts = deepcopy(loadouts)
        own_candidate = own if shared else deepcopy(own)
        if transaction["kind"] in {"mimir_chip_manage", "mimir_chip_reset", "mimir_plan_apply"}:
            request = transaction["request"]
            kernel_id = request.get("kernel_id", request.get("kernel_chip_id"))
            if kernel_id not in provider["unlock_kernel_chip"]:
                _fail("mimir-kernel-unowned")
            current = loadouts.get(kernel_id)
            if transaction["kind"] == "mimir_chip_manage":
                if current is None:
                    _fail("mimir-loadout-unknown-clear-first")
                oper, secondary = request["oper"], request["secondary_id"]
                if oper == 1 and secondary not in provider["unlock_secondary_chip"]:
                    _fail("mimir-secondary-unowned")
                desired = list(current)
                if oper == 1:
                    if secondary not in desired:
                        desired.append(secondary)
                elif secondary in desired:
                    desired.remove(secondary)
                _validate_mimir_secondary(desired, provider, require_owned=True)
                trial._mimir_loadouts[kernel_id] = desired
            elif transaction["kind"] == "mimir_chip_reset":
                trial._mimir_loadouts[kernel_id] = []
            else:
                from v5_server.business import h07_mimir_plans
                h07_mimir_plans.validate_apply_request(provider, request)
                proposal = next(row for row in provider.get("proposals", [])
                                if row["id"] == request["proposal_id"])
                trial._mimir_loadouts[kernel_id] = _validate_mimir_secondary(
                    list(proposal.get("secondary", [])), provider, require_owned=True,
                )
            trial._provider = provider
            return trial, own_candidate, {}, {}
        if transaction["kind"] == "chip_install":
            hero_id = transaction["target_id"]
            request = transaction["request"]
            heroes = _heroes(own)
            _owned_hero(heroes, hero_id)
            chip_id, slot_id = request["secondary"], request["slot_id"]
            if chip_id and chip_id not in provider["unlock_hero_chip"]:
                _fail("chip-unowned")
            state = provider.get("hero_chip_state", [])
            row = next((item for item in state if item["hero_id"] == hero_id), None)
            current = [] if row is None else row.get("secondary", [])
            current_index = next((index for index, item in enumerate(current)
                                  if item and rules.CHIPS[item][2] == slot_id), None)
            if chip_id == 0:
                desired = list(current)
                if current_index is not None:
                    desired[current_index] = 0
            elif current_index is not None:
                desired = list(current)
                if desired[current_index] != chip_id:
                    desired[current_index] = chip_id
            elif 0 in current:
                desired = list(current)
                desired[desired.index(0)] = chip_id
            else:
                desired = [*current, chip_id]
            if desired != current:
                if desired:
                    if row is None:
                        state = [*state, {"hero_id": hero_id, "secondary": desired}]
                    else:
                        row["secondary"] = desired
                    provider["hero_chip_state"] = state
            trial._provider = provider
            return trial, own_candidate, {}, {}

        chip = transaction["target_id"]
        chip_type, subject, role_type, condition, fees, modules = rules.CHIPS[chip]
        field = _FIELDS[chip_type]
        if chip in provider[field]:
            trial._provider = provider
            return trial, own_candidate, {}, {}
        heroes = _heroes(own)
        if chip_type == 3:
            _owned_hero(heroes, subject)
        elif chip_type == 4:
            if role_type == 5:
                _owned_hero(heroes, subject)
            elif role_type == 6:
                base = rules.CHIPS.get(subject)
                if base is None or base[0] != 4 or base[2] != 5 or subject not in provider[field]:
                    _fail("base-module-locked")
                _owned_hero(heroes, base[1])
                # ChipTools.GetNextCharChipIDToUnlock exposes the first locked
                # extra in the configuration's order, never a later module.
                extras = [key for key, cfg in rules.CHIPS.items()
                          if cfg[0] == 4 and cfg[1] == subject and cfg[2] == 6]
                next_extra = next((key for key in extras if key not in provider[field]), None)
                if chip != next_extra:
                    _fail("module-order-invalid")
            else:
                _fail("module-type-unsupported")
        if not all(_condition(condition_id, own, values, heroes) for condition_id in (condition, *modules)):
            _fail("condition-unmet")
        costs = {}
        for item_id, amount in fees:
            if item_id != 47 or not _uint(amount, 1):
                _fail("cost-unconfigured")
            costs[item_id] = costs.get(item_id, 0) + amount
        provider[field].append(chip)
        if chip_type == 1:
            # A genuinely acquired kernel starts with an explicitly empty
            # list. Duplicate unlock RPCs above never create a known state.
            trial._mimir_loadouts[chip] = []
        trial._provider = provider
        return trial, own_candidate, costs, {}

    def apply(self, transaction, own, values, balances, sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("inventory-invalid")
        trial, _own, costs, _refunds = self.preview(transaction, own, values, shared=True)
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in costs.items():
            current, source = balances.get(item_id, 0), sources.get(item_id)
            if (not _uint(current) or current < amount or source not in (None, 15009)
                    or (item_id in balances and source != 15009)
                    or type(values.get(15009)) is not dict):
                _fail("inventory-insufficient-or-invalid")
            next_balances[item_id], next_sources[item_id] = current - amount, 15009
        self._provider = trial._provider
        self._mimir_loadouts = trial._mimir_loadouts
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return []

    def render_into(self, values):
        if self._provider is not None:
            base = values.get(PROVIDER_COMMAND)
            if type(base) is not dict:
                base = self._provider
            values[PROVIDER_COMMAND] = _provider_with_owned_fields(
                base, self._provider, detached=True,
            )
        return values
