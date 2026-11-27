"""Pure integration checks for local newbie-v3 graduation.

Projector coverage uses actual reducer/projector milestone claims. Adapter
coverage uses an explicitly synthetic accepted-candidate role projection; it
does not open SQLite, start services, or claim natural SQL behavior.
"""
from __future__ import annotations

from copy import deepcopy
import json
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from v5_server.business import h07_account_snapshot as account
from v5_server.business import h08_item_grants
from v5_server.business import h09_newbie_v3 as engine
from v5_server.business import h09_newbie_v3_adapter as adapter
from v5_server.business import h09_newbie_v3_completion as completion
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business import h09_newbie_v3_projector as mode
from v5_server.business import h09_newbie_v3_tasks as tasks
from v5_server.network.codec import CodecError
from v5_server.network.framing import FramingError


_SAVE_ID = "12345678-1234-4abc-8def-1234567890ab"
_START = 1_793_000_000
_SIGN_TIMES = tuple(_START + offset * 86_400 for offset in range(data.SIGN_COUNT))
_MILESTONE_TIME = _START + data.SIGN_COUNT * 86_400
_GRADUATE_TIME = _MILESTONE_TIME + 1
_INITIAL_OWN = {
    "hero_info_list": [],
    "piece_list": [],
    "proposal_list": [],
    "archives": [],
    "favorites": [],
}


def _task_context(*, curriculum=None, offers=None, receipts=False):
    curriculum_ids = list(completion.REQUIRED_TASK_IDS if curriculum is None else curriculum)
    main_ids = sorted(set(curriculum_ids) & data.MAIN_TASK_ID_SET)
    return {
        "version": 1,
        "save_id": _SAVE_ID,
        "receipt_signs": list(data.SIGN_SLOT_NUMBERS) if receipts else [],
        "receipt_levels": list(data.LEVEL_TIERS) if receipts else [],
        "receipt_points": list(data.PROGRESS_TIER_IDS) if receipts else [],
        "main_claimed_ids": main_ids,
        "curriculum_claimed_ids": curriculum_ids,
        "offer_claimed_ids": list(data.OFFER_TASK_IDS if offers is None else offers),
        "user_level": 60,
        "activation_stage": data.UNLOCK_STAGE_ID,
    }


def _values(context, *, fresh=True, provider=None):
    result = {
        -72: {"version": 1, "fresh": fresh},
        -73: deepcopy(context),
        10503: {"timestamp": _START},
        12009: {"hero_num": 57, "user_level": 60},
        13009: {"equip_list": []},
        14009: deepcopy(_INITIAL_OWN),
        15009: {"currency_list": [{"id": 5, "num": 3}]},
        17009: {"material_list": []},
        32009: {
            "icon_list": [],
            "icon_frame_list": [],
            "all_sticker_list": [],
            "all_background_list": [],
            "poster_background_list": [],
            "tag_info_list": [],
            "information_background_list": [],
            "all_foreground_list": [],
            "chat_bubble_list": [],
        },
        46011: {"servant_list": [{
            "uid": 7001,
            "id": 2540999,
            "stage": 1,
            "is_locked": 0,
        }]},
        58001: {"furnitures": []},
    }
    if provider is not None:
        result[59011] = deepcopy(provider)
    return result


def _claim_engine_state() -> dict[str, object]:
    """Build all known claim milestones through the pure claims reducer."""
    state = engine.init(_SAVE_ID, _START, fresh=True)
    state, _ = engine.activate(state, data.UNLOCK_STAGE_ID, _START)
    sign_receipts = []
    for now in _SIGN_TIMES:
        state, effect = engine.claim_sign(state, now, receipt_signs=sign_receipts)
        sign_receipts.extend(effect["sign_receipts"])

    level_receipts = []
    for level in data.LEVEL_TIERS:
        state, effect = engine.claim_level(
            state, level, 60, _MILESTONE_TIME, receipt_levels=level_receipts,
        )
        level_receipts.extend(effect["level_receipts"])

    main_ids = sorted(set(completion.REQUIRED_TASK_IDS) & data.MAIN_TASK_ID_SET)
    point_receipts = []
    for tier_id in data.PROGRESS_TIER_IDS:
        state, effect = engine.claim_progress(
            state, tier_id, main_ids, _MILESTONE_TIME,
            receipt_points=point_receipts,
        )
        point_receipts.extend(effect["point_receipts"])
    return state


def _ready_projector(*, receipts=False):
    """Apply actual Projector actions and cross-check each reducer state."""
    context = _task_context(receipts=receipts)
    values = _values(context)
    own = deepcopy(_INITIAL_OWN)
    balances, sources = {5: 3}, {5: 15009}
    projected = mode.Projector(values)
    state = engine.init(_SAVE_ID, _START, fresh=True)

    def apply(action, body, now, direct_call, receipt_field, effect_field):
        nonlocal state
        intent = mode.make_intent(projected, action, body, now, own, values, balances, sources)
        items = projected.apply(intent, own, values, balances, sources)
        state, pure_effect = direct_call(state)
        if projected._state != state:
            raise AssertionError(f"projector state diverged after {action}")
        if items != intent["items"]:
            raise AssertionError(f"projector items diverged after {action}")
        context[receipt_field].extend(pure_effect[effect_field])
        values[-73][receipt_field] = list(context[receipt_field])
        values.update(deepcopy(projected._provider_updates))

    apply(
        mode.ACTION_ACTIVATE,
        {"stage_id": data.UNLOCK_STAGE_ID},
        _START,
        lambda before: engine.activate(before, data.UNLOCK_STAGE_ID, _START),
        "receipt_signs",
        "sign_receipts",
    )
    for now in _SIGN_TIMES:
        apply(
            mode.ACTION_CLAIM_SIGN,
            {},
            now,
            lambda before, now=now: engine.claim_sign(
                before, now, receipt_signs=context["receipt_signs"],
            ),
            "receipt_signs",
            "sign_receipts",
        )

    for index, level in enumerate(data.LEVEL_TIERS):
        reward_count = h08_item_grants.servant_reward_count(data.get_level_reward(level))
        uids = list(range(9001 + index * 10, 9001 + index * 10 + reward_count))
        apply(
            mode.ACTION_CLAIM_LEVEL,
            {"level": level, "servant_uids": uids},
            _MILESTONE_TIME,
            lambda before, level=level: engine.claim_level(
                before, level, 60, _MILESTONE_TIME,
                receipt_levels=context["receipt_levels"],
            ),
            "receipt_levels",
            "level_receipts",
        )

    main_ids = sorted(set(completion.REQUIRED_TASK_IDS) & data.MAIN_TASK_ID_SET)
    for tier_id in data.PROGRESS_TIER_IDS:
        apply(
            mode.ACTION_CLAIM_PROGRESS,
            {"id": tier_id},
            _MILESTONE_TIME,
            lambda before, tier_id=tier_id: engine.claim_progress(
                before, tier_id, main_ids, _MILESTONE_TIME,
                receipt_points=context["receipt_points"],
            ),
            "receipt_points",
            "point_receipts",
        )

    if projected._state != _claim_engine_state():
        raise AssertionError("projector milestone path differs from direct reducer path")
    return projected, values, own, balances, sources, state


def _captured_unknown_projector(field):
    state = _claim_engine_state()
    state["origin"] = "captured"
    if field == "sign_times":
        state["sign_times"] = None
        state["last_sign_time"] = None
    elif field == "claimed_levels":
        state["claimed_levels"] = None
    else:
        raise AssertionError(field)
    state = engine.validate(state)
    provider = engine.render(state, state["last_time"])
    context = _task_context()
    values = _values(context, fresh=False, provider=provider)
    return mode.Projector(values), values


class _TaskRows(dict):
    """Synthetic owner rows with observable finite catalog membership probes."""

    def __init__(self, values=()):
        super().__init__(values)
        self.membership_probes = 0

    def __contains__(self, key):
        self.membership_probes += 1
        return dict.__contains__(self, key)

    def __iter__(self):
        raise AssertionError("lifetime task iteration is forbidden")

    def items(self):
        raise AssertionError("lifetime task iteration is forbidden")


def _task_owner():
    claimed = set(completion.REQUIRED_TASK_IDS) | set(data.OFFER_TASK_IDS)
    ready_only = set(completion.EXCLUDED_TASK_IDS)
    rows = {}
    for ident in sorted(tasks.ALL_IDS):
        need = tasks.TASK_RULES[ident][1]
        complete = 1 if ident in claimed else 0
        progress = need if complete or ident in ready_only else 0
        rows[ident] = {
            "id": ident,
            "progress": progress,
            "complete_flag": complete,
            "expired_timestamp": 0,
        }
    return _SyntheticTaskOwner(_TaskRows(rows))


class _SyntheticTaskOwner:
    def __init__(self, task_rows):
        self.tasks = task_rows
        self.user_level = 60
        self._growth_values = {}
        self._gear_projectors = {}
        self.adoptions = []

    def adopt_modern_newbie(self, projected, own, now, user_level):
        self._gear_projectors[mode.REPLAY_KEY] = deepcopy(projected)
        self.adoptions.append((deepcopy(projected._state), deepcopy(own), now, user_level))


class _ReceiptStore:
    save_id = _SAVE_ID

    def __init__(self, *, full=True, forbid_reads=False):
        self.rows = {}
        self.lookups = []
        self.writes = 0
        self.forbid_reads = forbid_reads
        if full:
            for ident in data.SIGN_SLOT_NUMBERS:
                self.add("newbie_v3_sign", "newbie-v3-sign-v1", ident,
                         adapter._receipt_results("newbie_v3_sign", ident)[0])
            for ident in data.LEVEL_TIERS:
                self.add("newbie_v3_level", "newbie-v3-level-v1", ident,
                         data.get_level_reward(ident))
            for ident in data.PROGRESS_TIER_IDS:
                self.add("newbie_v3_point", "newbie-v3-point-v1", ident,
                         data.get_progress_reward(ident))

    def add(self, family, prefix, ident, items):
        self.rows[(prefix, self.save_id, ident)] = {
            "family": family,
            "result": {"items": deepcopy(items)},
        }

    def receipts_by_key(self, keys):
        if self.forbid_reads:
            raise AssertionError("authenticated completion must not read future receipts")
        found = {}
        for key in keys:
            parts = tuple(json.loads(key))
            self.lookups.append(parts)
            if parts in self.rows:
                found[key] = deepcopy(self.rows[parts])
        return found


class _Settings:
    def __init__(self, settings):
        self._settings = deepcopy(settings)

    def snapshot(self):
        return deepcopy(self._settings)


class _Codec:
    def __init__(self):
        self.calls = []

    def encode(self, message, values):
        body = json.dumps(
            {"message": message, "values": values},
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("ascii")
        self.calls.append((message, deepcopy(values), body))
        return body


class _SyntheticPlan:
    """In-memory plan stub for an accepted candidate projection only."""

    def __init__(self, runtime, settings, projected, own, balances, sources, values):
        self._sqlite_runtime = runtime
        self._seed = {"records": [
            {"command": 12009, "values": {"user_level": 60}},
            {"command": 59011, "values": {"version_id": 3}},
        ]}
        self._settings_store = _Settings(settings)
        self._codec = _Codec()
        self._projected = projected
        self._own = deepcopy(own)
        self._balances = deepcopy(balances)
        self._sources = deepcopy(sources)
        self._values = deepcopy(values)
        self._projection_calls = 0
        self._snapshot_calls = 0
        self._replay_value_calls = 0
        self._last_candidate = None
        self.saved_settings = []

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        self._snapshot_calls += 1
        return (None, [], deepcopy(self._balances), deepcopy(self._sources))

    def _role_projection(self, now, candidate, initial, initial_sources, **kwargs):
        self._projection_calls += 1
        self._last_candidate = deepcopy(candidate)
        overlays = kwargs.get("provider_overlays")
        if overlays is not None:
            overlays[59011] = deepcopy(self._projected._provider)
        return (
            deepcopy(self._own),
            deepcopy(self._balances),
            deepcopy(self._sources),
            {},
        )

    def _role_replay_values(self, candidate, now):
        self._replay_value_calls += 1
        result = deepcopy(self._values)
        result[59011] = deepcopy(self._projected._provider)
        return result

    def _save_setting(self, kind, *values):
        self.saved_settings.append((kind, deepcopy(values)))


def _synthetic_runtime(projected, owner, *, receipts=None):
    settings = {"revision": 17, "role_transactions": []}
    role = {
        "gear_projectors": {mode.REPLAY_KEY: deepcopy(projected)},
        "task_projector": owner,
    }
    runtime = SimpleNamespace(
        store=_ReceiptStore() if receipts is None else receipts,
        role_state={"gear_projectors": {mode.REPLAY_KEY: deepcopy(projected)}},
        role_checkpoint=SimpleNamespace(_entry=(None, None, None, role)),
        task_checkpoint=SimpleNamespace(_entry=(None, None, None, {})),
    )
    return runtime, settings, role


def _last_task_claim(now):
    return {
        "kind": "task_reward",
        "target_id": completion.REQUIRED_TASK_IDS[-1],
        "items": [{"id": 990001, "num": 1}],
        "timestamp": now,
        "request": {"source": "synthetic-accepted-candidate"},
    }


class NewbieV3CompletionProjectorIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.projected, cls.values, cls.own, cls.balances, cls.sources, cls.state = _ready_projector()

    def test_projector_graduates_from_exact_309_actual_claims_and_15_offers(self):
        projected = deepcopy(self.projected)
        values = deepcopy(self.values)
        own, balances, sources = deepcopy(self.own), deepcopy(self.balances), deepcopy(self.sources)
        before = (deepcopy(own), deepcopy(balances), deepcopy(sources))

        intent = mode.make_intent(
            projected, mode.ACTION_GRADUATE, {}, _GRADUATE_TIME,
            own, values, balances, sources,
        )
        self.assertEqual(intent["request"]["context"]["curriculum_claimed_ids"],
                         list(completion.REQUIRED_TASK_IDS))
        self.assertEqual(intent["request"]["context"]["offer_claimed_ids"],
                         list(data.OFFER_TASK_IDS))
        self.assertEqual(intent["items"], [])

        self.assertEqual(projected.apply(intent, own, values, balances, sources), [])
        effects = projected.private_response_dto()["effects"]
        self.assertEqual(effects["action"], mode.ACTION_GRADUATE)
        self.assertTrue(effects["changed"])
        self.assertEqual(effects["rewards"], [])
        self.assertEqual(effects["items"], [])
        self.assertEqual(effects["sign_receipts"], [])
        self.assertEqual(effects["level_receipts"], [])
        self.assertEqual(effects["point_receipts"], [])
        self.assertIsNone(effects["response"])
        self.assertEqual(effects["notifications"], [])
        self.assertEqual((own, balances, sources), before)
        self.assertEqual(projected._state["completed_time"], _GRADUATE_TIME - 1)
        self.assertEqual(projected._state["revision"], self.state["revision"] + 1)

    def test_309_completion_at_trigger_time_is_a_noop(self):
        state = deepcopy(self.state)
        boundary = state["last_time"]
        state["trigger_time"] = boundary
        state["last_sign_time"] = boundary
        state = engine.validate(state)
        state_before = deepcopy(state)

        expected = engine.graduate(
            state, list(completion.REQUIRED_TASK_IDS), boundary,
        )
        actual = completion.graduate(
            state, list(completion.REQUIRED_TASK_IDS), boundary,
        )

        self.assertEqual(actual, expected)
        self.assertFalse(actual[1]["changed"])
        self.assertEqual(actual[0], state_before)

    def test_projector_preserves_original_315_claim_path(self):
        projected = deepcopy(self.projected)
        values = deepcopy(self.values)
        all_315 = list(data.CURRICULUM_TASK_IDS)
        values[-73]["curriculum_claimed_ids"] = all_315
        values[-73]["main_claimed_ids"] = sorted(data.MAIN_TASK_IDS)
        own, balances, sources = deepcopy(self.own), deepcopy(self.balances), deepcopy(self.sources)

        intent = mode.make_intent(
            projected, mode.ACTION_GRADUATE, {}, _GRADUATE_TIME,
            own, values, balances, sources,
        )
        expected, original_effect = engine.graduate(self.state, all_315, _GRADUATE_TIME)
        self.assertTrue(original_effect["changed"])
        self.assertEqual(projected.apply(intent, own, values, balances, sources), [])
        self.assertEqual(projected._state, expected)
        self.assertEqual(projected._effects["rewards"], [])
        self.assertEqual(projected._effects["sign_receipts"], [])
        self.assertEqual(projected._effects["level_receipts"], [])
        self.assertEqual(projected._effects["point_receipts"], [])

    def test_projector_rejects_incomplete_claims_offers_and_unknown_history(self):
        incomplete = _task_context(
            curriculum=completion.REQUIRED_TASK_IDS[:-1],
        )
        incomplete_values = deepcopy(self.values)
        incomplete_values[-73] = incomplete
        cases = [("actual-task-claim", self.projected, incomplete_values)]
        missing_offer = _task_context(offers=data.OFFER_TASK_IDS[:-1])
        missing_offer_values = deepcopy(self.values)
        missing_offer_values[-73] = missing_offer
        cases.append(("offer-claim", self.projected, missing_offer_values))

        for field in ("sign_times", "claimed_levels"):
            unknown_projector, unknown_values = _captured_unknown_projector(field)
            cases.append((field, unknown_projector, unknown_values))

        for label, source_projector, source_values in cases:
            with self.subTest(requirement=label):
                candidate = deepcopy(source_projector)
                values = deepcopy(source_values)
                own, balances, sources = deepcopy(self.own), deepcopy(self.balances), deepcopy(self.sources)
                with self.assertRaises(ValueError):
                    mode.make_intent(
                        candidate, mode.ACTION_GRADUATE, {}, _GRADUATE_TIME,
                        own, values, balances, sources,
                    )
                self.assertEqual((own, balances, sources),
                                 (deepcopy(self.own), deepcopy(self.balances), deepcopy(self.sources)))

    def test_frozen_graduate_context_ignores_later_claim_and_receipt_projection(self):
        projected = deepcopy(self.projected)
        values = deepcopy(self.values)
        values[-73]["receipt_signs"] = []
        values[-73]["receipt_levels"] = []
        values[-73]["receipt_points"] = []
        own, balances, sources = deepcopy(self.own), deepcopy(self.balances), deepcopy(self.sources)
        before = (deepcopy(own), deepcopy(balances), deepcopy(sources))
        intent = mode.make_intent(
            projected, mode.ACTION_GRADUATE, {}, _GRADUATE_TIME,
            own, values, balances, sources,
        )
        frozen = deepcopy(intent["request"]["context"])

        values[-73]["curriculum_claimed_ids"] = list(data.CURRICULUM_TASK_IDS)
        values[-73]["main_claimed_ids"] = sorted(data.MAIN_TASK_IDS)
        values[-73]["receipt_signs"] = list(data.SIGN_SLOT_NUMBERS)
        values[-73]["receipt_levels"] = list(data.LEVEL_TIERS)
        values[-73]["receipt_points"] = list(data.PROGRESS_TIER_IDS)
        self.assertNotEqual(values[-73], frozen)

        self.assertEqual(projected.apply(intent, own, values, balances, sources), [])
        self.assertEqual(projected._effects["context_sha256"], mode._sha256(frozen))
        self.assertEqual((own, balances, sources), before)
        self.assertEqual(projected._effects["items"], [])
        self.assertEqual(projected._effects["rewards"], [])
        self.assertEqual(projected._effects["sign_receipts"], [])
        self.assertEqual(projected._effects["level_receipts"], [])
        self.assertEqual(projected._effects["point_receipts"], [])


class NewbieV3CompletionAdapterIntegrationTests(unittest.TestCase):
    def _plan(self, projected, owner, settings, values, *, receipts=None):
        runtime, _settings, role = _synthetic_runtime(projected, owner, receipts=receipts)
        plan = _SyntheticPlan(
            runtime, settings, projected, self._own, self._balances, self._sources, values,
        )
        runtime.plan = plan
        return runtime, plan

    def setUp(self):
        self.projected, self.values, self._own, self._balances, self._sources, _state = _ready_projector()
        self.owner = _task_owner()
        self.owner._gear_projectors[mode.REPLAY_KEY] = deepcopy(self.projected)

    def test_final_claim_cas_appends_graduate_and_root_hook_orders_ack_before_final_59011(self):
        now = _GRADUATE_TIME
        claim = _last_task_claim(now)
        setting = ("role_transaction", (claim, 17))
        notifications = [
            (17023, "p17_pb.sc_17023", {"normal_items": [{"id": 5, "num": 1}]}),
            (59011, "p59_pb.sc_59011", {"trigger_time": 0}),
        ]
        original_setting = deepcopy(setting)
        original_notifications = deepcopy(notifications)
        original_owner_rows = dict(self.owner.tasks)
        original_projection = deepcopy(self.projected)
        receipt_store = _ReceiptStore(full=True)
        settings = {"revision": 17, "role_transactions": []}
        runtime, plan = self._plan(
            self.projected, self.owner, settings, self.values, receipts=receipt_store,
        )

        # Drive the actual root reply hook over synthetic in-memory role inputs.
        connection = object.__new__(account.OwnAccountConnection)
        connection._plan = plan
        connection._next_server_index = 100
        connection._last_request_index = 0
        connection._last_ack = 0
        connection._highest_server_index = 99
        connection._events = []
        connection._request_frame_preflight = False
        connection._server_frame = lambda command, body, server_index, index=0: SimpleNamespace(
            command=command, body=body, server_index=server_index, index=index,
        )
        connection._reject = lambda command, code: (_ for _ in ()).throw(AssertionError(code))
        plan._now = lambda: now
        plan._save_setting = lambda kind, *values: plan.saved_settings.append(
            (kind, deepcopy(values)),
        )
        frame = SimpleNamespace(command=59014, index=41, server_index=9)

        frames = connection._encode_owned_rpc_reply(
            frame, 59015, "p59_pb.sc_59015", "newbie-v3-claimed",
            setting=setting,
            response_values={"result": 0, "reward_list": []},
            notifications=notifications,
        )

        self.assertEqual([item.command for item in frames], [17023, 59015, 59011])
        self.assertEqual([item.server_index for item in frames], [100, 101, 102])
        self.assertEqual(frames[1].index, frame.index)
        self.assertEqual(connection._last_ack, frame.server_index)
        self.assertEqual(connection._highest_server_index, 102)
        self.assertEqual(connection._next_server_index, 103)
        self.assertEqual(plan._projection_calls, 1)
        self.assertEqual(plan._snapshot_calls, 1)
        self.assertEqual(plan._replay_value_calls, 1)
        self.assertEqual(len(receipt_store.lookups), 26)
        self.assertEqual(len(set(receipt_store.lookups)), 26)
        self.assertEqual(receipt_store.writes, 0)
        self.assertGreater(self.owner.tasks.membership_probes, 0)
        self.assertLessEqual(self.owner.tasks.membership_probes, 2 * len(tasks.ALL_IDS))
        self.assertEqual(setting, original_setting)
        self.assertEqual(notifications, original_notifications)
        self.assertEqual(dict(self.owner.tasks), original_owner_rows)
        self.assertEqual(self.projected._state, original_projection._state)
        self.assertEqual(self.projected._effects, original_projection._effects)
        self.assertEqual(plan._own, self._own)
        self.assertEqual(plan._balances, self._balances)
        self.assertEqual(plan._sources, self._sources)

        saved_kind, (saved_transactions, saved_revision) = plan.saved_settings[-1]
        self.assertEqual(saved_kind, "role_transactions")
        self.assertEqual(saved_revision, 17)
        self.assertEqual(saved_transactions[0], claim)
        graduation = saved_transactions[-1]
        self.assertEqual(graduation["kind"], "newbie_v3")
        self.assertEqual(graduation["request"]["action"], "graduate")
        self.assertEqual(graduation["items"], [])
        self.assertEqual(graduation["timestamp"], now)
        self.assertEqual(frames[-1].command, 59011)
        provider_message, provider_values, provider_body = next(
            row for row in plan._codec.calls if row[0] == "p59_pb.sc_59011"
        )
        expected_state, _ = completion.graduate(
            original_projection._state, list(completion.REQUIRED_TASK_IDS), now,
        )
        self.assertEqual(provider_message, "p59_pb.sc_59011")
        self.assertEqual(provider_values, engine.render(expected_state, now))
        self.assertEqual(frames[-1].body, provider_body)
        for ident in completion.EXCLUDED_TASK_IDS:
            self.assertEqual(self.owner.tasks[ident]["complete_flag"], 0)
            self.assertEqual(self.owner.tasks[ident]["progress"], tasks.TASK_RULES[ident][1])
        self.assertEqual(graduation["request"]["context"]["curriculum_claimed_ids"],
                         list(completion.REQUIRED_TASK_IDS))
        self.assertTrue(set(completion.EXCLUDED_TASK_IDS).isdisjoint(
            graduation["request"]["context"]["curriculum_claimed_ids"],
        ))

    def test_final_provider_encode_or_frame_failure_does_not_commit_cas(self):
        claim = _last_task_claim(_GRADUATE_TIME)
        setting = ("role_transaction", (claim, 17))
        notifications = [(17023, "p17_pb.sc_17023", {"normal_items": []})]

        for failure in ("provider-encode", "provider-frame"):
            with self.subTest(failure=failure):
                owner = _task_owner()
                receipt_store = _ReceiptStore(full=True)
                settings = {"revision": 17, "role_transactions": []}
                runtime, plan = self._plan(
                    self.projected, owner, settings, self.values, receipts=receipt_store,
                )
                input_setting = deepcopy(setting)
                input_notifications = deepcopy(notifications)
                task_rows_before = dict(owner.tasks)
                mode_before = deepcopy(self.projected)
                previous_before = deepcopy(
                    runtime.role_state["gear_projectors"][mode.REPLAY_KEY],
                )
                candidate_before = deepcopy(
                    runtime.role_checkpoint._entry[3]["gear_projectors"][mode.REPLAY_KEY],
                )
                own_before = deepcopy(plan._own)
                balances_before = deepcopy(plan._balances)
                sources_before = deepcopy(plan._sources)

                connection = object.__new__(account.OwnAccountConnection)
                connection._plan = plan
                connection._next_server_index = 100
                connection._last_request_index = 0
                connection._last_ack = 0
                connection._highest_server_index = 99
                connection._events = []
                connection._request_frame_preflight = False

                def build_frame(command, body, server_index, index=0):
                    if failure == "provider-frame" and command == 59011:
                        raise FramingError("synthetic-final-provider-frame-failure")
                    return SimpleNamespace(
                        command=command, body=body, server_index=server_index, index=index,
                    )

                connection._server_frame = build_frame
                connection._reject = lambda command, code: (_ for _ in ()).throw(
                    AssertionError(code),
                )
                if failure == "provider-encode":
                    encode = plan._codec.encode

                    def fail_final_provider(message, values):
                        if message == "p59_pb.sc_59011":
                            raise CodecError("synthetic-final-provider-encode-failure")
                        return encode(message, values)

                    plan._codec.encode = fail_final_provider

                frame = SimpleNamespace(command=59014, index=41, server_index=9)
                expected_error = AssertionError if failure == "provider-encode" else FramingError
                with self.assertRaises(expected_error):
                    connection._encode_owned_rpc_reply(
                        frame, 59015, "p59_pb.sc_59015", "newbie-v3-claimed",
                        setting=setting,
                        response_values={"result": 0, "reward_list": []},
                        notifications=notifications,
                    )

                self.assertEqual(plan.saved_settings, [])
                self.assertEqual(setting, input_setting)
                self.assertEqual(notifications, input_notifications)
                self.assertEqual(dict(owner.tasks), task_rows_before)
                self.assertEqual(self.projected._state, mode_before._state)
                self.assertEqual(self.projected._effects, mode_before._effects)
                self.assertEqual(
                    runtime.role_state["gear_projectors"][mode.REPLAY_KEY]._state,
                    previous_before._state,
                )
                self.assertEqual(
                    runtime.role_checkpoint._entry[3]["gear_projectors"][mode.REPLAY_KEY]._state,
                    candidate_before._state,
                )
                self.assertEqual(plan._own, own_before)
                self.assertEqual(plan._balances, balances_before)
                self.assertEqual(plan._sources, sources_before)
                self.assertEqual(receipt_store.writes, 0)
                self.assertEqual(connection._last_request_index, 0)
                self.assertEqual(connection._last_ack, 0)
                self.assertEqual(connection._highest_server_index, 99)
                self.assertEqual(connection._next_server_index, 100)

    def test_incomplete_path_skips_projection_and_128_transaction_batch_is_returned_unchanged(self):
        context = _task_context()
        values = _values(context)
        own = deepcopy(_INITIAL_OWN)
        balances, sources = {5: 3}, {5: 15009}
        incomplete = mode.Projector(values)
        activation = mode.make_intent(
            incomplete, mode.ACTION_ACTIVATE, {"stage_id": data.UNLOCK_STAGE_ID}, _START,
            own, values, balances, sources,
        )
        incomplete.apply(activation, own, values, balances, sources)
        owner = _task_owner()
        runtime, settings, role = _synthetic_runtime(incomplete, owner)
        plan = _SyntheticPlan(runtime, settings, incomplete, own, balances, sources, values)
        runtime.plan = plan
        claim = _last_task_claim(_GRADUATE_TIME)
        original_setting = ("role_transaction", (claim, settings["revision"]))
        notifications = [(17023, "p17_pb.sc_17023", {})]

        result = adapter.complete_claim_setting(plan, original_setting, notifications)

        self.assertIs(result[0], original_setting)
        self.assertIs(result[1], notifications)
        self.assertFalse(result[2])
        self.assertEqual(plan._projection_calls, 0)
        self.assertEqual(plan._snapshot_calls, 0)

        batch = [{"kind": "unrelated"} for _ in range(127)] + [claim]
        bounded_setting = ("role_transactions", (batch, settings["revision"]))
        returned = adapter.complete_claim_setting(plan, bounded_setting, notifications)
        self.assertIs(returned[0], bounded_setting)
        self.assertIs(returned[1], notifications)
        self.assertFalse(returned[2])
        self.assertEqual(plan._projection_calls, 0)

    def test_authenticated_adoption_only_graduates_for_current_thread_candidate(self):
        from v5_server.business.h09_runtime_state import SQLiteRuntimeState

        now = _GRADUATE_TIME
        owner = self.owner
        published = _task_owner()
        for task_owner in (owner, published):
            task_owner._gear_projectors[mode.REPLAY_KEY] = deepcopy(self.projected)
        seed_values = deepcopy(self.values)
        seed_values[59011] = deepcopy(self.projected._provider)
        seed_records = [
            {"command": command, "values": value}
            for command, value in seed_values.items()
            if type(command) is int and command > 0
        ]
        runtime = object.__new__(SQLiteRuntimeState)
        runtime.plan = SimpleNamespace(_seed={"records": seed_records})
        runtime.store = _ReceiptStore(full=True, forbid_reads=True)
        runtime._actual_login_candidate = object()
        runtime._actual_login_candidate_owner = threading.get_ident()
        role = {
            "gear_projectors": {mode.REPLAY_KEY: deepcopy(self.projected)},
            "task_projector": owner,
            "own": deepcopy(self._own),
            "balances": deepcopy(self._balances),
            "sources": deepcopy(self._sources),
        }
        task = {"projector": published}
        role_before = deepcopy(role["gear_projectors"][mode.REPLAY_KEY]._state)
        own_before = deepcopy(role["own"])
        balances_before = deepcopy(role["balances"])
        sources_before = deepcopy(role["sources"])
        flags_before = {ident: row["complete_flag"] for ident, row in dict(owner.tasks).items()}

        with patch.object(adapter, "complete_authenticated_role",
                          wraps=adapter.complete_authenticated_role) as finish:
            self.assertTrue(runtime._prepare_modern_newbie_login(role, task, now))
            finish.assert_called_once()

        self.assertEqual(len(runtime.store.lookups), 0)
        final_projector = role["gear_projectors"][mode.REPLAY_KEY]
        self.assertEqual(final_projector._state["completed_time"], now - 1)
        self.assertEqual(final_projector._effects["action"], mode.ACTION_GRADUATE)
        self.assertEqual(final_projector._effects["rewards"], [])
        self.assertEqual(final_projector._effects["items"], [])
        self.assertEqual(final_projector._effects["sign_receipts"], [])
        self.assertEqual(final_projector._effects["level_receipts"], [])
        self.assertEqual(final_projector._effects["point_receipts"], [])
        self.assertEqual(role["own"], own_before)
        self.assertEqual(role["balances"], balances_before)
        self.assertEqual(role["sources"], sources_before)
        self.assertEqual(owner.adoptions[-1][0], final_projector._state)
        self.assertEqual(published.adoptions[-1][0], final_projector._state)
        self.assertEqual({ident: row["complete_flag"] for ident, row in dict(owner.tasks).items()},
                         flags_before)
        self.assertEqual(self.projected._state, role_before)

    def test_ordinary_or_wrong_thread_adoption_does_not_graduate(self):
        from v5_server.business.h09_runtime_state import SQLiteRuntimeState

        for candidate, owner_thread in ((None, None), (object(), threading.get_ident() + 1)):
            with self.subTest(candidate_present=candidate is not None, owner_thread=owner_thread):
                projected = deepcopy(self.projected)
                owner = _task_owner()
                published = _task_owner()
                for task_owner in (owner, published):
                    task_owner._gear_projectors[mode.REPLAY_KEY] = deepcopy(projected)
                seed_values = deepcopy(self.values)
                seed_values[59011] = deepcopy(projected._provider)
                runtime = object.__new__(SQLiteRuntimeState)
                runtime.plan = SimpleNamespace(_seed={"records": [
                    {"command": key, "values": value}
                    for key, value in seed_values.items()
                    if type(key) is int and key > 0
                ]})
                runtime.store = _ReceiptStore(full=False, forbid_reads=True)
                runtime._actual_login_candidate = candidate
                runtime._actual_login_candidate_owner = owner_thread
                role = {
                    "gear_projectors": {mode.REPLAY_KEY: deepcopy(projected)},
                    "task_projector": owner,
                    "own": deepcopy(self._own),
                    "balances": deepcopy(self._balances),
                    "sources": deepcopy(self._sources),
                }
                task = {"projector": published}

                with patch.object(adapter, "complete_authenticated_role",
                                  wraps=adapter.complete_authenticated_role) as finish:
                    self.assertFalse(runtime._prepare_modern_newbie_login(role, task, _GRADUATE_TIME))
                    finish.assert_not_called()
                self.assertEqual(role["gear_projectors"][mode.REPLAY_KEY]._state["completed_time"],
                                 data.NOOB_END_TS)
                self.assertEqual(runtime.store.lookups, [])

    def test_authenticated_completion_is_noop_after_time_rollback_or_expiry(self):
        for now in (self.projected._state["last_time"] - 1, data.NOOB_END_TS):
            with self.subTest(now=now):
                projected = deepcopy(self.projected)
                owner = _task_owner()
                projected_before = deepcopy(projected._state)
                role = {
                    "gear_projectors": {mode.REPLAY_KEY: projected},
                    "task_projector": owner,
                    "own": deepcopy(self._own),
                    "balances": deepcopy(self._balances),
                    "sources": deepcopy(self._sources),
                }
                runtime = SimpleNamespace(
                    store=_ReceiptStore(full=False, forbid_reads=True),
                    plan=SimpleNamespace(_seed={"records": []}),
                )
                self.assertFalse(adapter.complete_authenticated_role(runtime, role, {}, now))
                self.assertEqual(role["gear_projectors"][mode.REPLAY_KEY]._state, projected_before)
                self.assertEqual(owner.tasks.membership_probes, 0)
                self.assertEqual(runtime.store.lookups, [])


if __name__ == "__main__":
    unittest.main()
