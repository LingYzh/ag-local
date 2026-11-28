"""Shared atomic RPC boundary for intent-backed servant and equipment state."""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy as _deepcopy, _keep_alive
from contextvars import ContextVar
from functools import lru_cache
from hashlib import sha256
import json
import marshal


_COPY_ATOMIC_TYPES = (type(None), int, float, bool, complex, str, bytes)
_COPY_MISSING = object()
_READONLY_EQUIPMENT_PROVIDER_BORROW = ContextVar(
    "readonly_equipment_provider_borrow", default=False,
)


@contextmanager
def borrow_equipment_provider_for_readonly_lookup():
    """Borrow granted equipment only during a private, read-only lookup.

    The configured engraving purchase uses this around its pre-grant role
    projection. Its item-grant validation reads the equipment IDs, then clones
    the provider before appending. Public rendering stays detached by default.
    """
    token = _READONLY_EQUIPMENT_PROVIDER_BORROW.set(True)
    try:
        yield
    finally:
        _READONLY_EQUIPMENT_PROVIDER_BORROW.reset(token)


def copy_replay_value(value, memo=None):
    """Copy ordinary replay containers quickly, retaining deepcopy object-graph semantics."""
    value_type = type(value)
    if value_type in _COPY_ATOMIC_TYPES:
        return value
    if memo is None:
        memo = {}
    ident = id(value)
    existing = memo.get(ident, _COPY_MISSING)
    if existing is not _COPY_MISSING:
        return existing
    if value_type is list:
        result = []
        memo[ident] = result
        for item in value:
            result.append(item if type(item) in _COPY_ATOMIC_TYPES else copy_replay_value(item, memo))
    elif value_type is dict and all(type(key) in _COPY_ATOMIC_TYPES for key in value):
        result = {}
        memo[ident] = result
        for key, item in value.items():
            result[key] = item if type(item) in _COPY_ATOMIC_TYPES else copy_replay_value(item, memo)
    else:
        return _deepcopy(value, memo)
    _keep_alive(value, memo)
    return result


_PROVIDER_ATOMIC_TYPES = {type(None), bool, int, float, complex, str, bytes}
_PROVIDER_KEY_TYPES = {type(None), bool, int, str, bytes}
_PROVIDER_MIN_SIZE = 32


def clone_json_provider(value):
    """Detach a validated provider tree using bytes produced in this call only."""
    return marshal.loads(marshal.dumps(value, 4, allow_code=False), allow_code=False)


def clone_provider_value(value, memo=None):
    """Clone large pure provider graphs; retain deepcopy semantics otherwise.

    Only bytes encoded from this already checked in-memory graph are decoded.
    Mutable aliases and cycles are preserved by marshal format version 4.
    """
    value_type = type(value)
    if memo is not None or value_type not in (dict, list):
        return copy_replay_value(value, memo)
    children = value.values() if value_type is dict else value
    if len(value) < _PROVIDER_MIN_SIZE and not any(
        type(item) in (dict, list) and len(item) >= _PROVIDER_MIN_SIZE
        for item in children
    ):
        return copy_replay_value(value)
    pending = [value]
    seen = set()
    while pending:
        obj = pending.pop()
        ident = id(obj)
        if ident in seen:
            continue
        seen.add(ident)
        if type(obj) is dict:
            for key, item in obj.items():
                # Non-reflexive numeric keys rely on their original identity
                # for lookups. Keep all floating/complex keys on deepcopy's
                # atomic-key path; protocol providers use integer/string keys.
                if type(key) not in _PROVIDER_KEY_TYPES:
                    return copy_replay_value(value)
                item_type = type(item)
                if item_type is dict or item_type is list:
                    pending.append(item)
                elif item_type not in _PROVIDER_ATOMIC_TYPES:
                    return copy_replay_value(value)
        else:
            for item in obj:
                item_type = type(item)
                if item_type is dict or item_type is list:
                    pending.append(item)
                elif item_type not in _PROVIDER_ATOMIC_TYPES:
                    return copy_replay_value(value)
    try:
        return clone_json_provider(value)
    except (TypeError, ValueError, OverflowError, RecursionError):
        # Marshal has its own nesting and representation limits.
        return copy_replay_value(value)


deepcopy = copy_replay_value


class ReplayCheckpoint:
    """Bounded plan-local ledger-prefix branches; never a save cache.

    The fingerprint binds every projection input except the ledger/revision.
    Restore chooses the longest typed prefix matching that context and clock,
    so an uncommitted candidate cannot evict its still-valid committed branch.
    Each entry is frozen before publication. Durable writes and revision CAS
    remain mandatory.
    """

    _MAX_ENTRIES = 4

    def __init__(self):
        self._entries = []
        # Keep the most recently remembered entry visible for existing tests
        # and diagnostics; lookup always considers the bounded entry set.
        self._entry = None

    @staticmethod
    def _fingerprint(context):
        raw = json.dumps(context, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return sha256(raw.encode("ascii")).digest()

    @staticmethod
    def _readonly_memo(state):
        memo = {}
        def borrow(value):
            if type(value) in (dict, list, tuple):
                # deepcopy returns a memoized root without walking its children.
                # Registering the entire provider tree repeats that traversal
                # on every candidate, even though the root is borrowed intact.
                memo[id(value)] = value
        projectors = list(state.get("gear_projectors", {}).values())
        for key in ("task_projector", "projector"):
            task = state.get(key)
            if task is not None:
                # These are frozen seed values; previews borrow them read-only.
                # The entire seed map is one read-only reference. Traversing
                # all unrelated providers here would itself become a full
                # account walk on every sequential batch request.
                memo[id(task._growth_values)] = task._growth_values
                # Growth previews replace their shadow account; they never
                # mutate either previous root. These private snapshots can
                # share the frozen checkpoint just like provider roots do.
                borrow(task._growth_own)
                borrow(task._growth_seed_own)
                projectors.extend(task._gear_projectors.values())
        for projector in projectors:
            # Every gear mutation replaces this provider with a candidate.
            borrow(getattr(projector, '_provider', None))
            # Secondary grants and story fatigue are replaced by previews,
            # not edited in place. Some grants contain the whole equipment
            # inventory, so recopying stale grants dominates warm requests.
            borrow(getattr(projector, "_provider_updates", None))
            borrow(getattr(projector, "_fatigue_provider", None))
        mail = state.get("mail_projector")
        if mail is not None:
            # Mail claims mutate only their claimed-id set and caller wallets.
            # The bound catalog and seed-provider capabilities remain read-only.
            memo[id(mail._values)] = mail._values
            memo[id(mail._catalog)] = mail._catalog
        return memo

    def restore(self, context, ledger, now, *, read_only=False):
        fingerprint = self._fingerprint(context)
        selected = None
        selected_length = -1
        for entry in self._entries:
            entry_context, prefix, prefix_fingerprint, _state, _readonly = entry
            if (entry_context == fingerprint
                    and len(prefix) <= len(ledger)
                    and prefix_fingerprint == self._fingerprint(ledger[:len(prefix)])
                    and (not prefix or prefix[-1]["timestamp"] <= now)
                    and len(prefix) >= selected_length):
                selected = entry
                selected_length = len(prefix)
        if selected is None:
            return None
        _fingerprint, _prefix, _prefix_fingerprint, state, readonly = selected
        return (state if read_only else deepcopy(state, dict(readonly))), selected_length

    def remember(self, context, ledger, state):
        fingerprint = self._fingerprint(context)
        stored_ledger = deepcopy(ledger)
        ledger_fingerprint = self._fingerprint(stored_ledger)
        # Reuse frozen references only from a same-context checkpoint whose
        # typed ledger is a prefix of this state. Candidate branches therefore
        # cannot lend references to a divergent or unrelated projection.
        compatible = []
        for entry in self._entries:
            old_context, old_prefix, old_hash, _old_state, old_readonly = entry
            if (old_context == fingerprint
                    and len(old_prefix) <= len(stored_ledger)
                    and old_hash == self._fingerprint(stored_ledger[:len(old_prefix)])):
                compatible.append((len(old_prefix), old_readonly))
        memo = {} if not compatible else dict(max(compatible, key=lambda item: item[0])[1])
        frozen = deepcopy(state, memo)
        entry = (fingerprint, stored_ledger, ledger_fingerprint,
                 frozen, self._readonly_memo(frozen))
        # Re-remembering an exact context/prefix moves that branch to the end
        # of remember-order. New candidates coexist with the committed prefix
        # until bounded oldest-remembered eviction is necessary.
        self._entries = [old for old in self._entries
                         if not (old[0] == fingerprint
                                 and old[2] == ledger_fingerprint
                                 and len(old[1]) == len(stored_ledger))]
        self._entries.append(entry)
        if len(self._entries) > self._MAX_ENTRIES:
            self._entries = self._entries[-self._MAX_ENTRIES:]
        self._entry = entry


# These exact, known requests remain unavailable until their reward/random or
# unlock contracts are restored. A business rejection keeps the session alive
# and does not pretend that state or rewards changed.
PENDING_RPC_FIELDS = {}


def handle_pending_rpc(connection, frame):
    fields = PENDING_RPC_FIELDS.get(frame.command)
    if fields is None or not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    namespace = "p67_pb" if frame.command >= 67000 else "p13_pb"
    connection._decode_owned_rpc(
        frame, f"{namespace}.cs_{frame.command}", "pending-rpc-payload-invalid", fields,
    )
    return connection._encode_owned_rpc_reply(
        frame, frame.command + 1, f"{namespace}.sc_{frame.command + 1}",
        "business_contract_pending", response_values={"result": 2},
    )


@lru_cache(maxsize=1)
def modules():
    from v5_server.business import (
        h07_equipment, h07_servants, h07_station, h07_equipment_enchant, h07_chips,
        h07_astrolabe, h07_mimir_plans, h07_equipment_plans, h07_formations, h07_battle_target,
        h08_seizure_rewards, h08_story_replay, h08_expired_materials,
        h08_chapter_rewards, h08_battle_preferences, h08_resource_battles, h08_captured_selections,
        h08_equip_battles, h08_joint_rotation, h08_profile, h08_gm, h08_story_chat,
        h08_hall_interaction, h08_item_use, h08_achievement, h08_weekly_mode_rules,
        h08_daily_shop, h08_configured_shop, h08_polyhedron_redpoint, h08_draw_queries,
        h08_hero_trial, h07_hero_fragment_exchange, h07_trust_exchange,
        h07_weapon_modules, h07_servant_exchange, h08_shop_read_marks, h08_transition,
        h08_dorm_preferences, h08_item_exchange, h08_race_collect,
        h08_dance_sequences, h08_rogue_collection, h08_letter_read_marks,
        h08_accumulate_sign, h08_month_card_tip,
        h08_equipment_decompose, h08_weekly_read_marks, h08_diamond_exchange,
        h08_recharge_rewards,
        h08_loading_preferences,
        h08_relation_story_rewards,
        h08_combo_skill_upgrade,
        h08_newbie_level_rewards,
        h08_activity_point_rewards,
        h08_skin_story_rewards,
        h08_oath_story_reads,
        h08_unclaimed_tips, h08_dorm_layout, h08_idol_pve, h08_canteen_claim,
        h08_normal_guides, h08_canteen_business, h08_chapter19_map, h08_chapter_v2_map, h09_hero_appearance, h09_resident_music, h09_warchess, h09_newbie_sign,
        h09_polyhedron_projector,
        h09_pinball_projector,
        h09_vehicle_ball_projector, h09_summer_pub_projector, h09_autochess_projector, h09_summer_board_projector, h09_kadas_projector, h09_quanzhou_projector,
        h09_rogue_card_projector,
        h09_rogueteam_projector,
        h09_ash_projector,
        h09_skuld_projector,
        h09_osiris_projector,
        h09_hodur_projector,
        h09_tower_projector,
        h09_newbie_v3_projector,
        h09_core_normal_projector,
        h09_core_challenge_projector,
        h09_sphero_projector, h08_return_rewards, h09_pt_scroll, h09_limited_draw, h08_idol_rank,
        h09_cultivate_hero,
    )
    return (h07_equipment, h07_servants, h07_station, h07_equipment_enchant, h07_chips,
            h07_astrolabe, h07_mimir_plans, h07_equipment_plans, h07_formations, h07_battle_target,
            h08_seizure_rewards, h08_story_replay, h08_expired_materials,
            h08_chapter_rewards, h08_battle_preferences, h08_resource_battles, h08_captured_selections,
            h08_equip_battles, h08_joint_rotation, h08_profile, h08_gm, h08_story_chat,
            h08_hall_interaction, h08_item_use, h08_achievement, h08_weekly_mode_rules,
            h08_daily_shop, h08_configured_shop, h08_polyhedron_redpoint, h08_draw_queries,
            h08_hero_trial, h07_hero_fragment_exchange, h07_trust_exchange,
            h07_weapon_modules, h07_servant_exchange, h08_shop_read_marks, h08_transition,
            h08_dorm_preferences, h08_item_exchange, h08_race_collect,
            h08_dance_sequences, h08_rogue_collection, h08_letter_read_marks,
            h08_accumulate_sign, h08_month_card_tip, h08_equipment_decompose,
            h08_weekly_read_marks, h08_diamond_exchange, h08_recharge_rewards,
            h08_loading_preferences, h08_relation_story_rewards, h08_combo_skill_upgrade,
            h08_newbie_level_rewards, h08_activity_point_rewards, h08_skin_story_rewards,
            h08_oath_story_reads, h08_unclaimed_tips, h08_dorm_layout, h08_idol_pve, h08_canteen_claim,
            h08_normal_guides, h08_canteen_business, h08_chapter19_map, h08_chapter_v2_map, h09_hero_appearance, h09_resident_music, h09_warchess, h09_newbie_sign,
            h09_polyhedron_projector, h09_pinball_projector, h09_vehicle_ball_projector, h09_summer_pub_projector, h09_autochess_projector, h09_summer_board_projector, h09_kadas_projector, h09_quanzhou_projector, h09_rogue_card_projector, h09_rogueteam_projector, h09_ash_projector, h09_skuld_projector, h09_osiris_projector, h09_hodur_projector, h09_tower_projector, h09_newbie_v3_projector,
            h09_core_normal_projector, h09_core_challenge_projector, h09_sphero_projector, h08_return_rewards, h09_pt_scroll, h09_limited_draw, h08_idol_rank, h09_cultivate_hero)



def module_for_kind(kind):
    if type(kind) is not str:
        return None
    return next((module for module in modules() if kind in module.TRANSACTION_KINDS), None)


def projector_key(module):
    """Keep independent domains sharing one wire provider in separate caches."""
    return getattr(module, "REPLAY_KEY", module.PROVIDER_COMMAND)


def observe_legacy_shop(projectors, values, transaction):
    """Carry old accepted purchases into the shared current shop counters."""
    if transaction.get("kind") not in {
            "station_shop_purchase", "general_shop_purchase", "fixed_shop_purchase"}:
        return
    from v5_server.business import h08_configured_shop
    key = projector_key(h08_configured_shop)
    projector = projectors.get(key)
    if projector is None:
        if not any(h08_configured_shop.allowed_targets(values).values()):
            return
        projector = h08_configured_shop.Projector(values)
        projectors[key] = projector
    projector.observe_legacy_transaction(transaction)


def next_instance_ids(plan, settings, count, namespace="servant"):
    """Reserve from durable acquisition history, including consumed instances."""
    store = getattr(plan, '_settings_store', None)
    indexed = getattr(store, 'next_instance_ids', None)
    if callable(indexed):
        return indexed(namespace, count)
    from v5_server.business.h07_settings_store import _extend_granted_role_targets
    if (type(count) is not int or not 0 <= count <= 4096
            or namespace not in ("servant", "equip") or type(settings) is not dict
            or type(settings.get("role_transactions")) is not list):
        raise ValueError("instance-reservation-invalid")
    store = getattr(plan, "_settings_store", None)
    initial = getattr(store, "_allowed_role_targets", None)
    if type(initial) is not dict:
        raise ValueError("instance-capabilities-unavailable")
    targets = {kind: set(ids) for kind, ids in initial.items()}
    for transaction in settings["role_transactions"]:
        _extend_granted_role_targets(targets, transaction)
    maximum = (1 << (64 if namespace == "servant" else 32)) - 1
    first = max(targets.get(namespace + "_lock", set()), default=0) + 1
    if first + count - 1 > maximum:
        raise ValueError("instance-reservation-overflow")
    return list(range(first, first + count))


def merge_shop_provider(base, patch, shop_ids, *, detached=True):
    """Merge only an explicitly owned set of shop rows into provider 20009.

    Private replay can borrow immutable rows. Public output always detaches
    the result so a later purchase cannot mutate another projector or seed.
    """
    if (type(shop_ids) not in (set, frozenset) or not shop_ids
            or any(type(item) is not int or item <= 0 for item in shop_ids)
            or type(patch) is not dict or set(patch) != {"shop_item_list"}
            or type(patch["shop_item_list"]) is not list):
        raise ValueError("shop-provider-patch-invalid")
    patches = {}
    for row in patch["shop_item_list"]:
        ident = row.get("shop_id") if type(row) is dict else None
        if type(ident) is not int or ident not in shop_ids or ident in patches:
            raise ValueError("shop-provider-patch-invalid")
        patches[ident] = row
    if base is None:
        base = {"shop_item_list": []}
    if type(base) is not dict or type(base.get("shop_item_list")) is not list:
        raise ValueError("shop-provider-base-invalid")
    result = dict(base)
    rows = []
    seen = set()
    for row in base["shop_item_list"]:
        ident = row.get("shop_id") if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in seen:
            raise ValueError("shop-provider-base-invalid")
        seen.add(ident)
        rows.append(patches.get(ident, row))
    rows.extend(row for ident, row in patches.items() if ident not in seen)
    result["shop_item_list"] = rows
    return deepcopy(result) if detached else result


def allowed_targets(values):
    targets = {}
    for module in modules():
        targets.update(module.allowed_targets(values))
    return targets


def validate_transaction(transaction):
    if type(transaction) is not dict:
        raise ValueError("gear-transaction-invalid")
    module = module_for_kind(transaction.get("kind"))
    if module is None:
        raise ValueError("gear-transaction-kind-invalid")
    module.validate_intent(transaction)


def resident_activity_provider(plan, provider, now):
    """Compose the four activity catalogs on one detached provider tree."""
    from . import h09_ash_adapter, h09_skuld_adapter, h09_osiris_adapter, h09_hodur_adapter
    # Both projections start from the same validated seed. A request may
    # preview several candidate transactions at the same observation time.
    cached = getattr(plan, '_resident_activity_cache', None)
    if cached is not None and cached[0] is provider and cached[1] == now:
        return marshal.loads(cached[2], allow_code=False)
    result = h09_ash_adapter.activity_overlay(provider, now)
    for adapter in (h09_skuld_adapter, h09_osiris_adapter, h09_hodur_adapter):
        result = adapter.activity_overlay(result, now, owned=True)
    from .h09_pt_scroll_rules import activity_overlay as pt_scroll_activities
    result = pt_scroll_activities(result, now)
    plan._resident_activity_cache = (provider, now, marshal.dumps(result, 4, allow_code=False))
    return result


def _seed_values(plan):
    # Read-only seed view for inventory metadata and candidate/task projectors.
    records = getattr(plan, '_provider_records', plan._seed['records'])
    values = {row["command"]: row["values"] for row in records}
    from .h08_activity_point_rewards import select_seed_provider
    from .h09_summer_board_projector import captured_claims
    values[-85035] = captured_claims(plan._seed['records'])
    point = select_seed_provider(plan._seed['records'])
    if point is None:
        values.pop(60201, None)
    else:
        values[60201] = point
    from v5_server.business.h07_account_snapshot import (
        configured_fresh_policy, FRESH_POLICY_V13, MODERN_FRESH_POLICIES,
    )
    configured = configured_fresh_policy(plan._seed)
    if configured is not None:
        values[0] = {'fresh_policy_version': 10}
        values.setdefault(60201, {'activity_id': 3639701, 'point': 0, 'reward_list': []})
    if configured is FRESH_POLICY_V13:
        from .h08_seizure_rewards import LOCAL_SCHEDULE_SEED_KEY
        values[LOCAL_SCHEDULE_SEED_KEY] = True
    modern = values.get(59011)
    if type(modern) is dict and type(modern.get('version_id')) is int and modern['version_id'] == 3:
        values[-72] = {'version': 1, 'fresh': configured in MODERN_FRESH_POLICIES}
    from .h09_osiris_seed import SEED_KEY, metadata as osiris_seed
    values[SEED_KEY] = osiris_seed(plan._seed['records'])
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is not None:
        if -72 in values:
            values[-74] = {'save_id': runtime.store.save_id}
        values[17027] = runtime.actual_login_provider()
        # The generic response preview must use the same resident activity
        # context as the authoritative role preview, including fresh Ash.
        from . import h09_pt_scroll as pt_scroll
        values[pt_scroll.SEED_KEY] = pt_scroll.seed_context(
            records, values.get(11001, {'activity_list': []}))
        now = plan._now()
        values[11001] = resident_activity_provider(plan, values.get(11001, {'activity_list': []}), now)
    from v5_server.business import h07_chips
    role_state = getattr(runtime, 'role_state', None) if runtime is not None else None
    gear_projectors = role_state.get('gear_projectors') if type(role_state) is dict else None
    chip_projector = (next((projector for projector in gear_projectors.values()
                            if isinstance(projector, h07_chips.Projector)), None)
                      if type(gear_projectors) is dict else None)
    if chip_projector is not None:
        loadouts = h07_chips.export_mimir_loadouts(chip_projector)
        if loadouts is not None:
            values[h07_chips.MIMIR_PRIVATE_KEY] = loadouts
    elif configured is not None and type(values.get(50001)) is dict:
        values[h07_chips.MIMIR_PRIVATE_KEY] = h07_chips.fresh_mimir_loadouts(
            values[50001],
        )
    from v5_server.business.h08_backhome_details import enrich_replay_values
    from .h09_teaching_adapter import seed_overlays as teaching_seed_overlays
    return teaching_seed_overlays(enrich_replay_values(plan, with_chapter_progress(values, plan._seed["records"])))


def with_chapter_progress(values, records):
    """Merge chunked chapter and resource progress for internal replay only.

    This merged view is only for rule evaluation, not for wire initialization.
    Each provider remains immutable to its caller.
    """
    result = dict(values)
    for command, field in ((24009, "user_chapter_list"), (25009, "daily_battle_list")):
        chunks = [record["values"] for record in records if record["command"] == command]
        if not chunks:
            continue
        rows, by_id = [], {}
        for chunk in chunks:
            if type(chunk) is not dict or type(chunk.get(field, [])) is not list:
                raise ValueError("chapter-progress-provider-invalid")
            for row in chunk.get(field, []):
                if type(row) is not dict or type(row.get("id")) is not int:
                    raise ValueError("chapter-progress-row-invalid")
                stage_id = row["id"]
                if stage_id in by_id:
                    if by_id[stage_id] != row:
                        raise ValueError("chapter-progress-conflict")
                else:
                    by_id[stage_id] = row
                    rows.append(row)
        result[command] = {field: rows}
    return result


def preview_values_with_balances(values, balances, sources=None):
    """Synchronize read-only inventory views with the preceding ledger wallet."""
    if sources is None:
        # Existing domains only needed station EXP. Preserve that inexpensive
        # path; asset grants explicitly supply their complete source map.
        balances = {53: balances[53]} if 53 in balances else {}
    result = dict(values)
    for command, field, id_field in ((15009, "currency_list", "id"),
                                      (17009, "material_list", "id")):
        provider = values.get(command)
        if type(provider) is not dict or type(provider.get(field)) is not list:
            continue
        relevant = {row.get(id_field) for row in provider[field] if type(row) is dict}
        additions = (set() if sources is None else
                     {item_id for item_id in balances if sources.get(item_id) == command} - relevant)
        if not additions and not relevant.intersection(balances):
            continue
        copied = deepcopy(provider)
        for row in copied[field]:
            if type(row) is dict and row.get(id_field) in balances:
                row["num"] = balances[row[id_field]]
        for item_id in sorted(additions):
            row = {id_field: item_id, "num": balances[item_id]}
            copied[field].append(row)
        result[command] = copied
    home = values.get(58001)
    if sources is not None and type(home) is dict:
        from v5_server.business.h08_canteen_claim_rules import INGREDIENT_IDS
        ingredients = home.get("ingredients", [])
        furniture = home.get("furnitures", [])
        if type(ingredients) is not list or type(furniture) is not list:
            raise ValueError("backhome-inventory-invalid")
        if (any(type(row) is not dict or type(row.get("id")) is not int for row in ingredients)
                or any(type(row) is not dict or type(row.get("furniture_id")) is not int for row in furniture)):
            raise ValueError("backhome-inventory-invalid")
        ingredient_ids = set(INGREDIENT_IDS) | {row["id"] for row in ingredients}
        furniture_ids = {row["furniture_id"] for row in furniture}
        if ingredient_ids & furniture_ids:
            raise ValueError("backhome-inventory-namespace-conflict")
        present = ingredient_ids | furniture_ids
        additions = {item_id for item_id in balances if sources.get(item_id) == 58001}
        if any(51000 <= item_id <= 51099 and item_id not in present for item_id in additions):
            raise ValueError("backhome-unknown-ingredient")
        if additions or any(row["id"] in balances for row in ingredients) or any(row["furniture_id"] in balances for row in furniture):
            copied = deepcopy(home)
            for row in copied.get("ingredients", []):
                if row["id"] in balances:
                    row["num"] = balances[row["id"]]
            for row in copied.get("furnitures", []):
                if row["furniture_id"] in balances:
                    row["num"] = balances[row["furniture_id"]]
            ingredient_existing = {row["id"] for row in ingredients}
            new_ingredients = additions & ingredient_ids - ingredient_existing
            if new_ingredients:
                copied.setdefault("ingredients", []).extend(
                    {"id": item_id, "num": balances[item_id]} for item_id in sorted(new_ingredients))
            new_furniture = additions - present
            if new_furniture:
                copied.setdefault("furnitures", []).extend(
                    {"furniture_id": item_id, "num": balances[item_id], "give_num": 0}
                    for item_id in sorted(new_furniture))
            result[58001] = copied
    return result


def ordered_projectors(projectors):
    """Render independent field overlays after projectors owning whole rows."""
    rows = tuple(projectors.items())
    return (*((key, value) for key, value in rows if not getattr(value, "RENDER_LAST", False)),
            *((key, value) for key, value in rows if getattr(value, "RENDER_LAST", False)))


def replay_provider_values(values, projectors):
    """Borrow read-only provider views inside one private replay.

    Each projector previews into its own candidate before committing. Historical
    rows therefore need no detached copy of every unrelated inventory provider.
    Public render_into and preview outputs retain their detached-copy contract.
    These borrowed values must never escape the replay or be mutated by callers.
    """
    result = dict(values)
    for command, projector in ordered_projectors(projectors):
        merge = getattr(projector, "replay_into", None)
        if merge is not None:
            merge(result)
        elif projector._provider is not None:
            result[command] = projector._provider
    return result


def replay_projector(module, values):
    """Use the existing equipment copy-on-write constructor in private replay."""
    from v5_server.business import h07_equipment
    if module is h07_equipment:
        return module.Projector(values, shared=True)
    return module.Projector(values)


class _GrantedProvider:
    """Detached secondary provider replaced by a later domain projector."""

    def __init__(self, command, provider, *, shared=False):
        self._command = command
        self._provider = provider if shared else clone_provider_value(provider)

    def render_into(self, values):
        if self._command == 13009 and _READONLY_EQUIPMENT_PROVIDER_BORROW.get():
            values[self._command] = self._provider
        else:
            values[self._command] = clone_provider_value(self._provider)
        return values


def accept_provider_updates(module, projector, projectors, *, transfer_updates=False):
    """Publish secondary grants in ledger order without stale render overlays.

    The next mutation in that domain rebuilds its normal projector from this
    complete provider. Primary projectors must not render these grants again.
    """
    updates = getattr(projector, "_provider_updates", {})
    allowed = getattr(module, "EXTRA_PROVIDER_COMMANDS", ())
    if type(transfer_updates) is not bool:
        raise ValueError("gear-secondary-provider-transfer-invalid")
    if (type(updates) is not dict or type(allowed) not in (tuple, frozenset)
            or any(type(command) is not int or command == module.PROVIDER_COMMAND
                   or command not in allowed or type(provider) is not dict
                   for command, provider in updates.items())):
        raise ValueError("gear-secondary-provider-invalid")
    transient = getattr(module, 'TRANSIENT_PROVIDER_UPDATES', False) is True
    discard = getattr(projector, 'discard_provider_updates', None)
    if transient and not callable(discard):
        raise ValueError('gear-transient-provider-protocol-invalid')
    if transfer_updates and (not transient or not callable(discard)):
        raise ValueError('gear-transient-provider-transfer-invalid')
    for command, provider in updates.items():
        # The default contract detaches externally supplied providers. A
        # private caller may transfer a freshly built update only when it will
        # immediately discard the producer's update map.
        projectors[command] = _GrantedProvider(
            command, provider, shared=transfer_updates,
        )
    if transient:
        # The actual asset owners above retain the accepted values. A finite
        # mode must not checkpoint another whole inventory/profile snapshot.
        discard()


def _decode_request(connection, frame, message, fields, repeated):
    from v5_server.business.h07_account_snapshot import MAX_SERVER_INDEX
    from v5_server.network.codec import CodecError
    connection._validate_postauth_header(frame, heartbeat=False)
    if not 1 <= frame.index <= MAX_SERVER_INDEX or frame.index <= connection._last_request_index:
        connection._reject(frame.command, "invalid-owned-rpc-request-index")
    try:
        request = connection._plan._codec.decode(message, frame.body)
    except CodecError:
        connection._reject(frame.command, "gear-rpc-payload-invalid")
    optional = ({"duration"} if frame.command == 58102 else
                {"sell_num"} if frame.command == 58114 else
                {"cost_uid"} if frame.command == 46012 else
                {"picture_link"} if frame.command == 58010 else
                {"host_info"} if frame.command == 58040 else set())
    required = set(fields) - set(repeated) - optional
    if (type(request) is not dict or not required.issubset(request)
            or set(request) - set(fields) - optional):
        connection._reject(frame.command, "gear-rpc-payload-invalid")
    if frame.command == 58114:
        request.setdefault("sell_num", 0)
    for field in repeated:
        request.setdefault(field, [])
    return request


def _handle_formation_multi_chess_push(connection, frame):
    if frame.command != 63006 or frame.index != 0:
        return None
    connection._validate_auxiliary_push_header(frame)
    from v5_server.network.codec import CodecError
    try:
        request = connection._plan._codec.decode("p63_pb.cs_63006", frame.body)
    except CodecError:
        event_code = "formation_push_payload_unrecognized"
    else:
        # The frozen client has two 63006 callers: ReserveAction uses the
        # ordered cs_63006/sc_63007 contract, while BattleFieldAction Pushes a
        # legacy stage/activity/teams table. Without a captured wire schema for
        # that Push, zero-index data is diagnostic-only; never guess a mapping
        # into the global formation provider.
        event_code = (
            "formation_push_standard_shape_unsupported"
            if type(request) is dict and set(request) == {"team_type", "cont_team", "data"}
            else "formation_push_payload_unrecognized"
        )
    return connection._accept_auxiliary_push(frame, event_code)


def _handle_joint_query(connection, frame):
    if frame.command != 42002:
        return None
    connection._decode_owned_rpc(frame, 'p42_pb.cs_42002', 'joint-query-payload-invalid', set(),
                                 allow_push=True)
    from v5_server.business import h08_joint_rotation
    from v5_server.business.h07_account_snapshot import InitializationError
    plan = connection._plan
    settings = plan._settings_store.snapshot()
    try:
        now = plan._now()
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False)
        overlays = {}
        plan._role_projection(now, settings, balances, sources,
                              provider_overlays=overlays, provider_commands={42001})
        provider = overlays.get(42001, _seed_values(plan).get(42001))
        h08_joint_rotation._provider(provider)
    except (ValueError, InitializationError):
        connection._reject(frame.command, 'joint-rotation-state-invalid')
    # The client's resync request has no sc42003; it consumes the ordinary
    # sc42001 state message. This read never changes the ledger or candidates.
    return connection._encode_owned_rpc_reply(
        frame, 42001, 'p42_pb.sc_42001', 'joint_rotation_read', response_values=provider)


def handle_gear_rpc(connection, frame):
    if not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    if getattr(connection._plan, "_settings_store", None) is None:
        return None
    formation_push = _handle_formation_multi_chess_push(connection, frame)
    if formation_push is not None:
        return formation_push
    joint_query = _handle_joint_query(connection, frame)
    if joint_query is not None:
        return joint_query
    from v5_server.business.h07_battle_target import handle_query
    query = handle_query(connection, frame)
    if query is not None:
        return query
    module = next((m for m in modules() if frame.command in m.RPC_SPECS), None)
    if module is None:
        return None
    from v5_server.business import h07_chips
    is_mimir_chips = module is h07_chips
    kind, request_message, response_message, fields, repeated = module.RPC_SPECS[frame.command]
    request = _decode_request(connection, frame, request_message, fields, repeated)
    plan = connection._plan

    def reply(result, *, transaction=None, revision=None, notifications=None, response_values=None):
        if response_values is None:
            build_failure = getattr(module, "failure_response", None)
            response_values = ({"result": result} if build_failure is None else
                               build_failure(frame.command, request, result))
        return connection._encode_owned_rpc_reply(
            frame, frame.command + 1, response_message,
            {13009: "equipment_decomposed" if kind == "equip_decompose" else "equipment_updated",
             46011: "servant_updated", 67001: "station_updated",
             50001: "mimir_plan_updated" if kind.startswith("mimir_plan_") else
                    "mimir_chip_updated" if kind == "mimir_chip_manage" else
                    "mimir_chip_cleared" if kind == "mimir_chip_reset" else
                    "chip_installed" if kind == "chip_install" else "chip_unlocked",
             14009: "module_material_resolved" if kind == "module_material_resolve" else
                    "weapon_module_upgraded" if kind == "weapon_module_upgrade" else
                    "transition_updated" if kind.startswith("transition_") else "astrolabe_updated",
             63005: "formation_updated",
             43001: "battle_target_updated", 35011: "seizure_reward_claimed",
             58191: "idol_rank_claimed",
             62011: kind,
             17007: "expired_materials_claimed", 24017: "chapter_reward_claimed",
             13057: "battle_preference_updated",
             44019: "weekly_read_mark_updated" if kind in {
                 "mythic_difficulty_read_mark", "mythic_hot_level_read_mark"
             } else "mythic_difficulty_updated",
             42001: "joint_rotation_updated",
             18001: "polyhedron_redpoint_cleared",
             20009: "shop_read_mark_updated",
             58001: "canteen_slot_unlocked" if kind == "canteen_slot_unlock" else
                    "canteen_task_claimed" if kind == "canteen_task_claim" else
                    "canteen_tasks_dispatched" if kind in ("canteen_task_batch_dispatch", "canteen_task_batch_dispatch_v2") else
                    "canteen_task_dispatched" if kind in ("canteen_task_dispatch", "canteen_task_dispatch_v2") else
                    "canteen_task_cancelled" if kind == "canteen_task_cancel" else
                    "canteen_job_set" if kind == "canteen_business_job" else
                    "canteen_menu_set" if kind == "canteen_business_menu" else
                    "canteen_business_started" if kind == "canteen_business_start" else
                    "canteen_business_claimed" if kind == "canteen_business_claim" else
                    "canteen_furniture_upgraded" if kind == "canteen_furniture_upgraded" else
                    "dorm_room_positions_updated" if kind == "dorm_room_positions" else
                    "dorm_hero_skin_updated" if kind == "dorm_hero_skin" else "dorm_hero_lock_updated",
             12011: "normal_guide_finished",
             17009: "materials_exchanged",
             52025: "race_collection_reward_claimed",
             30017: "letter_read_mark_updated",
             58195: "dance_sequence_saved" if kind == "dance_diy_sequence_save" else "dance_sequence_deleted",
             88305: "rogue_collection_viewed",
             17027: "accumulate_sign_opened" if kind == "accumulate_sign_open" else "accumulate_sign_reward_claimed",
             34101: "month_card_expiry_tip_cleared",
             15009: "diamonds_exchanged",
             34007: "recharge_reward_claimed",
             52021: "loading_preferences_updated",
             73007: "relation_story_reward_claimed",
             73001: "combo_skill_updated",
             59001: "newbie_level_reward_claimed",
             60201: "activity_point_reward_claimed",
             68155: "skin_story_reward_claimed",
             14501: "oath_story_read",
             12023: "unclaimed_tip_read",
             58003: "dorm_template_saved" if kind == "dorm_template_mutation" else "dorm_layout_saved",
             58189: "idol_camp_deployed" if kind == "idol_camp_deploy" else "idol_pve_updated",
             16015: "draw_up_selection_updated",
             73005: "trust_gifts_exchanged",
             32009: "hall_interaction_recorded" if kind == "hall_interaction" else "profile_updated",
             76151: "pt_scroll_updated", 64077: "cultivate_hero_claimed",
             91001: "story_chat_updated", 83016: "sphero_state_updated"}[module.PROVIDER_COMMAND]
            if result == 0 else "local_gear_rejected",
            response_values=response_values,
            notifications=notifications or [],
            setting=None if transaction is None else (
                "role_transactions" if type(transaction) is list else "role_transaction",
                (transaction, revision)),
        )

    from v5_server.business.h07_account_snapshot import InitializationError, role_wallet_inputs
    from v5_server.business.h07_role_transactions import inventory_notification
    from v5_server.business.h07_task_rewards import task_progress_notifications
    settings = plan._settings_store.snapshot()
    try:
        now = plan._now()
        plan_factory = getattr(module, "make_transaction_for_plan", None)
        contextual_factory = getattr(module, "make_transaction_from_seed", None)
        if plan_factory is not None:
            transaction = plan_factory(frame.command, request, now, plan, settings)
        elif contextual_factory is not None:
            transaction = contextual_factory(frame.command, request, now, _seed_values(plan))
        else:
            transaction = module.make_transaction(frame.command, request, now)
        if transaction is None:
            return reply(2)
        # 58102 represents either dispatch or cancellation on the same wire.
        if frame.command in (58100, 58102, 58104, 58106, 58108, 58114, 58116, 58120, 58138, 58164, 58186):
            kind = transaction["kind"]
        validate_transaction(transaction)
        initial, sources = role_wallet_inputs(plan, now, settings)
        before_providers, after_providers = {}, {}
        required_providers = {module.PROVIDER_COMMAND,
                              *getattr(module, "DEPENDENCY_PROVIDER_COMMANDS", ())}
        if kind in ('hall_interaction', 'dorm_deploy', 'dorm_gift'):
            required_providers.add(14503)
        if kind == 'profile_special_view':
            required_providers.update((14501, 32011))
        if kind == 'chip_unlock':
            required_providers.add(53001)
        if kind.startswith('canteen_human_'):
            required_providers.add(58169)
        private_before = ({projector_key(module): None} if is_mimir_chips else None)
        before_own, before, _sources, _rewards = plan._role_projection(
            now, settings, initial, sources, provider_overlays=before_providers,
            provider_commands=required_providers,
            **({"private_projectors": private_before} if private_before is not None else {}),
        )
        if kind == "astrolabe_equip_by_list" and module.already_equipped(before_own, transaction["request"]):
            return reply(0, response_values={"result": 0})
        if kind == "dance_diy_sequence_save":
            provider = before_providers.get(58195)
            if provider is None:
                provider = _seed_values(plan).get(58195, {})
            if module.already_saved(provider, request["sequence"]):
                return reply(0, response_values={"result": 0})
        if kind == "sticker_suit_reward":
            provider = before_providers.get(32009)
            if provider is None:
                provider = _seed_values(plan).get(32009)
            due = module.pending_suits(provider, transaction["request"]["reward_id_list"])
            if not due:
                return reply(0, response_values={"result": 0, "reward_list": []})
            # Each permanent receipt identifies one newly earned suit even when
            # the native request mixes an old claim with a newly completed set.
            transaction["request"]["reward_id_list"] = due
        candidate = deepcopy(settings)
        extra_factory = getattr(module, "supplemental_transactions", None)
        extras = (extra_factory(frame.command, request, transaction, _seed_values(plan), now)
                  if extra_factory is not None else [])
        if type(extras) is not list or len(extras) > 1:
            raise ValueError("gear-supplemental-transactions-invalid")
        pt_supplement = (frame.command == 76154 and module.PROVIDER_COMMAND == 76151
                         and kind == "pt_scroll_ticket_claim")
        cultivate_supplement = (module.__name__ == "v5_server.business.h09_cultivate_hero"
                               and frame.command in (64078, 64084))
        if extras and (not (pt_supplement or cultivate_supplement)
                       or type(extras[0]) is not dict
                       or extras[0].get("kind") != "timed_material_grant"):
            raise ValueError("gear-supplemental-transaction-scope-invalid")
        transactions = [transaction, *extras]
        candidate["role_transactions"].extend(transactions)
        private = ({projector_key(module): None}
                   if hasattr(module, "response_for_transition") or is_mimir_chips else None)
        after_own, after, final_sources, _rewards = plan._role_projection(
            now, candidate, initial, sources, provider_overlays=after_providers,
            provider_commands=required_providers,
            **({"private_projectors": private} if private is not None else {}),
        )
        runtime = getattr(plan, '_sqlite_runtime', None)
        if runtime is not None:
            runtime.role_checkpoint.mark_role_preview(candidate, now)
        values = _seed_values(plan)
        command = module.PROVIDER_COMMAND
        before_provider = before_providers.get(command, values.get(command))
        after_provider = after_providers.get(command, values.get(command))
        wallet_sources = (_sources if kind in {
            "module_material_resolve", "weapon_module_upgrade", "servant_decompose", "servant_merge",
            "item_exchange",
            "accumulate_sign_reward", "canteen_task_claim", "return_sign_claim", "return_resource_retrieve",
            "equip_decompose",
            "diamond_exchange",
            "total_recharge_claim", "total_recharge_append", "version_recharge_claim",
            "relation_story_reward",
            "newbie_level_reward",
            "activity_point_reward",
            "skin_story_reward", "sticker_suit_reward", "canteen_furniture_upgraded",
        } else None)
        preview_values = preview_values_with_balances(values, before, wallet_sources)
        preview_values.update(before_providers)
        if module.__name__ == "v5_server.business.h09_cultivate_hero":
            from .h09_cultivate_adapter import activity_overlay as cultivate_activity_overlay
            preview_values[11001] = cultivate_activity_overlay(plan, preview_values.get(11001, {}), now)
            if kind == module.DAILY_KIND:
                from .h09_cultivate_adapter import daily_point_provider
                runtime = getattr(plan, "_sqlite_runtime", None)
                task_projector = runtime.role_state.get("task_projector") if runtime is not None else None
                preview_values[12119] = daily_point_provider(task_projector)
        if kind == "canteen_task_claim":
            # The provider overlay carries current entrust rows but can still
            # contain seed wallet values; replay absolute balances afterward.
            preview_values = preview_values_with_balances(preview_values, before, wallet_sources)
        preview_values[14009] = before_own
        if module.PROVIDER_COMMAND == 67001:
            clock = preview_values.get(10503)
            if type(clock) is dict:
                # before_providers has already advanced to now. Keep the
                # response preview from replaying a period reset with a stale
                # seed clock while it evaluates that current provider overlay.
                preview_values[10503] = dict(clock, timestamp=now)
        # The after projection already validates and applies this transaction.
        # Result-only modules need no third preview against seed-time levels.
        grant_notifications = []
        if private is not None and hasattr(module, "response_for_transition"):
            dto = private[projector_key(module)]
            response_values = module.response_for_transition(frame.command, request, transaction, dto)
            if hasattr(module, "notifications_for_transition"):
                grant_notifications = module.notifications_for_transition(frame.command, transaction, dto)
                allowed = {(17023, "p17_pb.sc_17023")} if frame.command == 58018 else {(58027, "p58_pb.sc_58027")}
                if (module.__name__ == "v5_server.business.h08_canteen_business"):
                    allowed = {(17023, "p17_pb.sc_17023")}
                    if (frame.command not in (58106, 58116, 58120) and grant_notifications):
                        raise ValueError("canteen-business-notification-invalid")
                elif module.__name__ == 'v5_server.business.h08_idol_pve':
                    allowed = {(58171, 'p58_pb.sc_58171')}
                    if frame.command != 58166 and grant_notifications:
                        raise ValueError('idol-training-notification-invalid')
                elif module.__name__ != "v5_server.business.h08_canteen_claim":
                    raise ValueError("gear-private-notification-invalid")
                if (type(grant_notifications) is not list
                        or any(type(note) is not tuple or len(note) != 3
                               or (note[0], note[1]) not in allowed or type(note[2]) is not dict
                               for note in grant_notifications)):
                    raise ValueError("gear-private-notification-invalid")
                if module.__name__ == "v5_server.business.h08_canteen_business":
                    wallet = dto.get("wallet")
                    item_id = 2 if transaction.get("kind") == "canteen_furniture_upgraded" else 39
                    expected = ([] if wallet is None else [(17023, "p17_pb.sc_17023",
                        {"normal_items": [{"id": item_id, "num": wallet}]})])
                    if (wallet is not None and (type(wallet) is not int or not 0 <= wallet <= 0x7FFFFFFF)) or grant_notifications != expected:
                        raise ValueError("canteen-business-notification-invalid")
                if frame.command in (58100, 58102):
                    expected_fatigue = [
                        {"archives_id": row["archives_id"], "fatigue": row["fatigue"]}
                        for row in after_provider["backhome_hero"]
                    ]
                    if (len(grant_notifications) != 1
                            or grant_notifications[0][2] != {"fatigue_list": expected_fatigue}
                            or len({row["archives_id"] for row in expected_fatigue}) != len(expected_fatigue)):
                        raise ValueError("canteen-fatigue-notification-invalid")
        elif (getattr(module, "RESULT_ONLY_RESPONSE", False)
              and frame.command not in getattr(module, "DYNAMIC_RESPONSE_COMMANDS", ())):
            response_values = {"result": 0}
        else:
            current, _own, _costs, _refunds = module.Projector(preview_values).preview(
                transaction, before_own, preview_values, shared=True,
            )
            response_values = getattr(current, "_response", {"result": 0})
            if getattr(module, "USE_ITEM_GRANT_NOTIFICATIONS", False):
                grant_notifications = getattr(current, "_notifications", [])
                if (type(grant_notifications) is not list or any(
                        type(note) is not tuple or len(note) != 3
                        or note[0] != 17023 or note[1] != "p17_pb.sc_17023"
                        or type(note[2]) is not dict for note in grant_notifications)):
                    raise ValueError("gear-grant-notification-invalid")
        private_changed = False
        if is_mimir_chips:
            dto = private[projector_key(module)]
            before_dto = private_before[projector_key(module)]
            if (type(dto) is not dict or set(dto) != {"mimir_loadouts"}
                    or type(dto["mimir_loadouts"]) is not dict
                    or type(before_dto) is not dict
                    or set(before_dto) != {"mimir_loadouts"}
                    or type(before_dto["mimir_loadouts"]) is not dict):
                raise ValueError("mimir-private-projector-invalid")
            private_changed = (
                before_dto["mimir_loadouts"] != dto["mimir_loadouts"]
            )
        elif module.__name__ == "v5_server.business.h09_sphero_projector":
            # Schedule edits change the private projector while the 83016
            # summary provider and wallet can remain identical.
            dto = private[projector_key(module)]
            private_changed = (type(dto) is dict and dto.get("changed") is True)
        validate_response = getattr(module, "validate_response", None)
        valid_response = (type(response_values) is dict and response_values.get("result") == 0
                          if validate_response is None else
                          validate_response(frame.command, request, response_values))
        if not valid_response:
            raise ValueError("gear-response-invalid")
        provider_notifications = []
        if getattr(module, "USE_PROVIDER_UPDATE_NOTIFICATION", False):
            # Combo upgrades are delivered through their frozen incremental
            # state push, before the result callback reads the new level.
            note = module.provider_update_notification(transaction, after_provider)
            if (module.PROVIDER_COMMAND != 73001 or type(note) is not tuple
                    or len(note) != 3 or note[0] != 73003
                    or note[1] != "p73_pb.sc_73003" or type(note[2]) is not dict):
                raise ValueError("gear-provider-notification-invalid")
            provider_notifications.append(note)
        unchanged = (before_own == after_own and before == after and all(
            before_providers.get(provider, values.get(provider))
            == after_providers.get(provider, values.get(provider))
            for provider in required_providers
        ) and not private_changed)
        changed = sorted(item for item in set(before) | set(after)
                         if before.get(item, 0) != after.get(item, 0))
        notifications = [*grant_notifications, *provider_notifications]
        if command == 76151:
            notifications.extend(module.state_notifications(before_provider, after_provider,
                request['activity_id'], values[11001]['activity_list'], now))
            notifications.extend(module.material_notifications(plan, extras, before_own, preview_values))
        if kind.startswith('canteen_human_'):
            fatigue = [{'archives_id': row['archives_id'], 'fatigue': row['fatigue']}
                       for row in after_provider['backhome_hero']]
            if (any(type(row['archives_id']) is not int or type(row['fatigue']) is not int
                    or row['archives_id'] <= 0 or not 0 <= row['fatigue'] <= 140 for row in fatigue)
                    or len({row['archives_id'] for row in fatigue}) != len(fatigue)):
                raise ValueError('canteen-human-fatigue-notification-invalid')
            notifications.append((58027, 'p58_pb.sc_58027', {'fatigue_list': fatigue}))
            # This narrow home overlay may still carry seed inventory rows.
            # The authoritative wallet also includes pantry acquired later.
            ingredients = {ident for recipe in module.RULES_DOCUMENT['recipes'].values()
                           for ident in recipe['ingredients'] if final_sources.get(ident) == 58001}
            if ingredients:
                notifications.append(inventory_notification(ingredients, after, final_sources, values))
        elif kind == "canteen_furniture_upgraded":
            old_heroes = {row.get("archives_id"): row for row in before_provider.get("backhome_hero", [])
                          if type(row) is dict}
            changed_fatigue = [
                {"archives_id": row["archives_id"], "fatigue": row["fatigue"]}
                for row in after_provider.get("backhome_hero", [])
                if type(row) is dict and row.get("archives_id") in old_heroes
                and old_heroes[row["archives_id"]].get("fatigue") != row.get("fatigue")
            ]
            if changed_fatigue:
                notifications.append((58027, "p58_pb.sc_58027", {"fatigue_list": changed_fatigue}))
        if kind == 'chip_unlock':
            before_achievement = before_providers.get(53001, values.get(53001))
            after_achievement = after_providers.get(53001, values.get(53001))
            if type(before_achievement) is dict and type(after_achievement) is dict:
                from v5_server.business import h08_achievement
                achievement_note = h08_achievement.progress_notification(
                    before_achievement, after_achievement,
                )
                if achievement_note is not None:
                    notifications.append(achievement_note)
        if kind in ('hall_interaction', 'dorm_deploy', 'dorm_gift'):
            previous_oath = before_providers.get(14503, values.get(14503))
            current_oath = after_providers.get(14503, values.get(14503))
            if current_oath is not None and current_oath != previous_oath:
                notifications.append((14503, 'p14_pb.sc_14503', current_oath))
        if not hasattr(plan, "_task_replay_checkpoint"):
            plan._task_replay_checkpoint = ReplayCheckpoint()
        from . import h08_idol_weekly as weekly_tasks
        task_effects = (kind == 'idol_train' or kind in weekly_tasks.HOME_EVENTS or
            not getattr(module, "NO_TASK_EFFECT", False)
            or getattr(module, "REPLAY_TASK_STATE", False)
            or kind in getattr(module, "TASK_TRANSACTION_KINDS", ())
        )
        progress = (task_progress_notifications(
            values, settings, candidate, now,
            checkpoint=plan._task_replay_checkpoint,
        ) if task_effects else None)
        if progress is not None:
            notifications.append(progress)
        inventory_values = dict(values) if kind == 'dorm_open' else values
        if kind == 'dorm_open':
            inventory_values[58001] = after_provider
        inventory = (inventory_notification(changed, after, final_sources, inventory_values)
                     if changed and (not getattr(module, "CUSTOM_INVENTORY_NOTIFICATIONS", False)
                                  or kind == "rhythm_game_settlement") else None)
        if command == 46011:
            old_servants = {r["uid"]: r for r in before_provider["servant_list"]}
            new_servants = {r["uid"]: r for r in after_provider["servant_list"]}
            removed = [{"uid": uid, "item": {"id": old_servants[uid]["id"], "num": 0}}
                       for uid in sorted(set(old_servants) - set(new_servants))]
            added = [{"uid": uid, "item": {"id": new_servants[uid]["id"], "num": 1}}
                     for uid in sorted(set(new_servants) - set(old_servants))]
            # The merge callback dereferences its new UID. Publish the inventory
            # removal and insertion first, using the client's zero/delete branch.
            if removed or added:
                if inventory is None:
                    inventory = (17023, "p17_pb.sc_17023", {})
                inventory[2]["weapon_list"] = removed + added
        if command == 13009:
            old_equips = {r["equip_id"]: r for r in before_provider["equip_list"]}
            new_equips = {r["equip_id"]: r for r in after_provider["equip_list"]}
            removed = [{"equip_id": uid, "prefab_id": old_equips[uid]["prefab_id"], "num": 0}
                       for uid in sorted(set(old_equips) - set(new_equips))]
            if removed:
                if inventory is None:
                    inventory = (17023, "p17_pb.sc_17023", {})
                inventory[2]["equip_list"] = removed
        if inventory is not None:
            notifications.append(inventory)
        if ((getattr(module, "NOTIFY_HERO", False) or kind in getattr(module, 'NOTIFY_HERO_KINDS', ()))
                and kind not in getattr(module, "HERO_NOTIFY_EXCLUDED_KINDS", ())):
            old_heroes = {row["hero_base_info"]["id"]: row for row in before_own["hero_info_list"]}
            for row in after_own["hero_info_list"]:
                if old_heroes.get(row["hero_base_info"]["id"]) != row:
                    notifications.append((14007, "p14_pb.sc_14007", {"hero": row}))
        if ((command == 67001 and kind not in ("station_skill", "station_unlock"))
                or getattr(module, "NOTIFY_PROVIDER", False)
                or kind in getattr(module, "NOTIFY_PROVIDER_KINDS", ()) or kind == "equip_inherit"):
            if kind == "idol_rank_claim":
                from . import h08_idol_weekly as weekly
                from .h07_task_rewards import project_task_state
                task_values = _seed_values(plan)
                task = project_task_state(task_values, settings, now, checkpoint=plan._task_replay_checkpoint)
                after_provider = dict(after_provider, point=weekly.points(task.tasks, task_values, now))
            notifications.append((command, f"p{command // 1000}_pb.sc_{command}", after_provider))
    except (ValueError, InitializationError):
        return reply(2)
    # Some accepted actions advance only tasks. They still require the same
    # atomic ledger/CAS commit as inventory and provider changes. Repeated
    # touches after the daily task is complete remain genuine no-ops.
    must_commit = (kind in getattr(module, "MUST_COMMIT_KINDS", ())
                   and private is not None and private[projector_key(module)].get("private_state_changed") is True)
    if unchanged and progress is None and not must_commit:
        return reply(0, response_values=response_values)
    try:
        return reply(0, transaction=(transactions if extras else transaction), revision=settings["revision"],
                     notifications=notifications, response_values=response_values)
    except InitializationError as error:
        if error.code in ("settings-store-role-revision-conflict", "settings-store-role-ledger-limit"):
            return reply(2)
        raise
