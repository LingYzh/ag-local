from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_h07_role_collection_rpc import (
    _FakeBaseConnection,
    _NOW as _ROLE_NOW,
    _SCHEMA_PATH,
)
from test_h07_task_reward_rpc import _TaskRewardPlan, _values as _task_values
from v5_server.business import h08_item_grant_rules, h08_item_grants
from v5_server.business import h07_gear_rpc
from v5_server.business import h08_skin_story_reward_rules as rules
from v5_server.business import h08_skin_story_rewards as skin_story
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection, OwnAccountPlan
from v5_server.business.h07_settings_store import SettingsStore
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_QA = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "skin-story"
_ASSETS = _QA / "assets"
_UINT32_MAX = 0xFFFFFFFF
_NOW = 1_793_276_528
_ITEM_ID = rules.REWARD_ITEM_ID
_SKIN_ID = rules.SUPPORTED_SKIN_ID
_T0_ROWS = {3722101, 4322101}


def _values(pending=(108502,)):
    material_rows = [
        {"id": _ITEM_ID, "num": 7},
        {"id": 40202, "num": 3},
    ]
    return {
        68155: {"skin_id": list(pending), "preserved": {"seed": 9}},
        17009: {"material_list": material_rows, "other_meta": "keep"},
    }


def _rpc_values(pending=(108502,)):
    values = _task_values()
    values[68155] = {"skin_id": list(pending), "preserved": {"seed": 9}}
    values[17009] = {"material_list": [
        {"id": _ITEM_ID, "num": 7}, {"id": 40202, "num": 3},
    ]}
    return values


def _balance_state(values):
    row = next(row for row in values[17009]["material_list"]
               if row["id"] == _ITEM_ID)
    return {_ITEM_ID: row["num"], 40202: 3}, {_ITEM_ID: 17009, 40202: 17009}


def _transaction(skin_id=_SKIN_ID):
    transaction = skin_story.make_transaction(
        68156, {"skin_id": skin_id}, _NOW,
    )
    if transaction is None:
        raise AssertionError("fixture transaction was not constructed")
    return transaction


def _gear_modules_with_skin_story():
    modules = tuple(h07_gear_rpc.modules())
    if skin_story not in modules:
        modules += (skin_story,)
    return modules


class _SkinStoryPlan(_TaskRewardPlan):
    def __init__(self, path: Path, codec: Codec, values: dict):
        bootstrap_path = path.with_name(path.stem + "-skin-bootstrap" + path.suffix)
        super().__init__(bootstrap_path, codec, values)
        previous_store = self._settings_store
        self._now_value = _ROLE_NOW
        self._role_projection = OwnAccountPlan._role_projection.__get__(self)
        self._base_balances[_ITEM_ID] = 7
        self._base_sources[_ITEM_ID] = 17009

        allowed = deepcopy(previous_store._allowed_role_targets)
        allowed.update(h07_gear_rpc.allowed_targets(values))
        previous_store.close()
        bootstrap_path.unlink(missing_ok=True)
        self._settings_store = SettingsStore(
            path,
            binding=self._settings_binding,
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=allowed,
            allowed_stories=set(),
            allowed_role_item_ids={1, 2, 40202, _ITEM_ID},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )


class _SkinStoryRpcHarness:
    def __init__(self, path: Path, codec: Codec, values=None):
        initial = _rpc_values() if values is None else values
        self.plan = _SkinStoryPlan(path, codec, initial)
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game",
        )
        self.connection._state = "initialized"

    def request(self, skin_id=_SKIN_ID):
        body = self.plan._codec.encode(
            "p68_pb.cs_68156", {"skin_id": skin_id},
        )
        frame = ClientFrame(
            68156,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            body,
            8,
        )
        with patch.object(
                h07_gear_rpc, "modules", return_value=_gear_modules_with_skin_story()):
            return frame, self.connection._handle_extension_rpc(frame)


class H08SkinStoryRewardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_wire_contract_and_result_only_ack(self):
        request = {"skin_id": _SKIN_ID}
        encoded = self.codec.encode("p68_pb.cs_68156", request)
        self.assertEqual(self.codec.decode("p68_pb.cs_68156", encoded), request)
        response = {"result": 0}
        encoded_response = self.codec.encode("p68_pb.sc_68157", response)
        self.assertEqual(self.codec.decode("p68_pb.sc_68157", encoded_response), response)
        self.assertEqual(skin_story.RPC_SPECS[68156][1:],
                         ("p68_pb.cs_68156", "p68_pb.sc_68157", {"skin_id"}, set()))
        self.assertTrue(skin_story.RESULT_ONLY_RESPONSE)
        self.assertTrue(skin_story.NO_TASK_EFFECT)
        self.assertFalse(skin_story.NOTIFY_PROVIDER)
        self.assertFalse(skin_story.NOTIFY_HERO)
        self.assertTrue(skin_story.validate_response(68156, request, response))
        self.assertFalse(skin_story.validate_response(
            68156, request, {"result": 0, "reward_list": [{"id": _ITEM_ID, "num": 1}]},
        ))
        self.assertEqual(skin_story.failure_response(68156, request, 0), {"result": 2})

    def test_static_t0_mapping_is_complete_and_reward_route_is_frozen(self):
        decoded = json.loads((_QA / "skin-story-configs-decoded.json").read_text(
            encoding="utf-8",
        ))
        self.assertEqual(decoded["source_bundle_sha256"], rules.BUNDLE_SHA256)
        self.assertFalse(decoded["lua_executed"])
        t0_rows = decoded["T0SkinDrawCfg"]["rows"]
        actual_rows = {key: row for key, row in t0_rows.items() if key != "all"}
        self.assertEqual(len(actual_rows), 10)
        positive = {
            int(key): row["story_item"]
            for key, row in actual_rows.items() if row.get("story_item", 0) > 0
        }
        self.assertEqual(positive, {3722101: 10009, 4322101: 10009})

        pool_map = json.loads((_QA / "t0-pool-map.json").read_text(encoding="utf-8"))
        self.assertFalse(pool_map["lua_executed"])
        self.assertEqual(pool_map["T0SkinDrawCfg"]["sha256"],
                         rules.SOURCE_SHA256["T0SkinDrawCfg.lua.bytes"])
        selected = pool_map["selected_pool_rows"]
        for row_id in positive:
            pool_ids = actual_rows[str(row_id)]["poolList"].values()
            linked_ids = set()
            for pool_id in pool_ids:
                pool = selected[str(pool_id)]
                linked_ids.update(
                    int(value)
                    for pair in pool["main_icon_info"].values()
                    for value in pair.values()
                    if type(value) is int
                )
            self.assertIn(_SKIN_ID, linked_ids)
        self.assertEqual(rules.STORY_ROW_TO_SKIN,
                         {3722101: _SKIN_ID, 4322101: _SKIN_ID})
        self.assertEqual(rules.REWARDS_BY_SKIN, {_SKIN_ID: ((10009, 1),)})
        self.assertEqual(h08_item_grant_rules.RULES_SHA256,
                         rules.ITEM_GRANT_RULES_SHA256)
        item_rule = h08_item_grants.ITEM_RULES[_ITEM_ID]
        self.assertEqual((item_rule["type"], item_rule["sub_type"], item_rule["use"],
                          item_rule["param"]["1"], item_rule["time_configured"]),
                         (4, 408, 1, 928051001, False))

    def test_raw_source_hashes_and_pending_kpri_values_are_pinned(self):
        for filename, digest in rules.SOURCE_SHA256.items():
            actual = hashlib.sha256((_ASSETS / filename).read_bytes()).hexdigest()
            self.assertEqual(actual, digest, filename)
        for filename, digest in rules.TRACE_SHA256.items():
            actual = hashlib.sha256((_ASSETS / filename).read_bytes()).hexdigest()
            self.assertEqual(actual, digest, filename)
        for filename, digest in rules.QA_EVIDENCE_SHA256.items():
            actual = hashlib.sha256((_QA / filename).read_bytes()).hexdigest()
            self.assertEqual(actual, digest, filename)
        self.assertEqual(SCHEMA_SHA256, rules.SCHEMA_SHA256)
        self.assertEqual(len(rules.RULES_SHA256), 64)
        self.assertEqual(len(skin_story.RULES_SHA256), 64)

        action = json.loads((_ASSETS / "ActivitySkinDrawAction.lua.traces.json").read_text(
            encoding="utf-8",
        ))
        data = json.loads((_ASSETS / "ActivitySkinDrawData.lua.traces.json").read_text(
            encoding="utf-8",
        ))
        kpri = {0: None, 1: False, 2: True}
        add = action[0]["instructions"][13]
        consume = action[11]["instructions"][31]
        self.assertEqual((add["pc"], add["opcode"], kpri[add["c"]]), (13, "KPRI", True))
        self.assertEqual((consume["pc"], consume["opcode"], kpri[consume["c"]]),
                         (31, "KPRI", False))
        self.assertEqual(action[0]["instructions"][11]["literal"], "UpdatePopListData")
        self.assertEqual(action[11]["instructions"][29]["literal"], "UpdatePopListData")
        self.assertEqual((data[19]["instructions"][6]["pc"],
                          data[19]["instructions"][6]["opcode"]), (6, "TSETV"))
        self.assertEqual(data[20]["instructions"][7]["literal"], "SendFinishPop")
        self.assertEqual((data[20]["instructions"][2]["opcode"],
                          data[20]["instructions"][3]["opcode"]), ("IST", "JMP"))

    def test_static_cap_does_not_depend_on_pending_and_bad_provider_has_no_cap(self):
        empty = _values(pending=())
        self.assertEqual(
            skin_story.allowed_targets(empty)["skin_story_reward"], {_SKIN_ID},
        )
        self.assertIsNotNone(skin_story.make_transaction_from_seed(
            68156, {"skin_id": _SKIN_ID}, _NOW, empty,
        ))
        self.assertEqual(skin_story.allowed_targets(
            {68155: {"skin_id": [_UINT32_MAX + 1]}}
        )["skin_story_reward"], set())
        self.assertEqual(skin_story.allowed_targets(
            {68155: {"skin_id": "bad"}}
        )["skin_story_reward"], set())
        self.assertIsNone(skin_story.make_transaction(68156, {"skin_id": 0}, _NOW))
        self.assertIsNone(skin_story.make_transaction(
            68156, {"skin_id": _UINT32_MAX + 1}, _NOW,
        ))
        self.assertIsNone(skin_story.make_transaction(
            68156, {"skin_id": _SKIN_ID, "unexpected": True}, _NOW,
        ))

    def test_pending_entitlement_grants_once_and_preserves_other_provider_state(self):
        values = _values(pending=(301, _SKIN_ID, _SKIN_ID, 402))
        original = deepcopy(values)
        balances, sources = _balance_state(values)
        projector = skin_story.Projector(values)
        transaction = _transaction()
        result = projector.apply(transaction, {}, values, balances, sources)
        self.assertEqual(result, [{"id": _ITEM_ID, "num": 1}])
        self.assertEqual(balances[_ITEM_ID], 8)
        self.assertEqual(sources[_ITEM_ID], 17009)
        rendered = projector.render_into(deepcopy(original))
        self.assertEqual(rendered[68155], {
            "skin_id": [301, 402], "preserved": {"seed": 9},
        })
        self.assertEqual(rendered[17009], original[17009])
        self.assertEqual(values, original)
        self.assertEqual(projector._response, {"result": 0})

    def test_missing_empty_unknown_and_duplicate_claims_are_atomic_failures(self):
        for pending in ((), (301,), (301, 301)):
            with self.subTest(pending=pending):
                values = _values(pending=pending)
                before_values = deepcopy(values)
                balances, sources = _balance_state(values)
                before_balances, before_sources = deepcopy(balances), deepcopy(sources)
                projector = skin_story.Projector(values)
                with self.assertRaisesRegex(ValueError, "skin-story-reward-skin-not-pending"):
                    projector.apply(_transaction(), {}, values, balances, sources)
                self.assertEqual(values, before_values)
                self.assertEqual(balances, before_balances)
                self.assertEqual(sources, before_sources)

        values = _values()
        balances, sources = _balance_state(values)
        projector = skin_story.Projector(values)
        unknown = _transaction(_UINT32_MAX)
        before_values, before_balances = deepcopy(values), deepcopy(balances)
        with self.assertRaisesRegex(ValueError, "skin-story-reward-skin-unsupported"):
            projector.apply(unknown, {}, values, balances, sources)
        self.assertEqual(values, before_values)
        self.assertEqual(balances, before_balances)

        target_provider = {"skin_id": [_SKIN_ID, _SKIN_ID]}
        target_values = {68155: target_provider, 17009: deepcopy(values[17009])}
        target_balances, target_sources = _balance_state(target_values)
        successful = skin_story.Projector(target_values)
        successful.apply(_transaction(), {}, target_values, target_balances, target_sources)
        after_values = successful.render_into({})
        after_balances, after_sources = deepcopy(target_balances), deepcopy(target_sources)
        with self.assertRaisesRegex(ValueError, "skin-story-reward-skin-not-pending"):
            successful.apply(_transaction(), {}, target_values, target_balances, target_sources)
        self.assertEqual(successful.render_into({}), after_values)
        self.assertEqual(target_balances, after_balances)
        self.assertEqual(target_sources, after_sources)

    def test_wallet_overflow_and_malformed_provider_do_not_partially_consume(self):
        values = _values()
        values[17009]["material_list"][0]["num"] = _UINT32_MAX
        balances, sources = _balance_state(values)
        balances[_ITEM_ID] = _UINT32_MAX
        before_values, before_balances, before_sources = (
            deepcopy(values), deepcopy(balances), deepcopy(sources)
        )
        projector = skin_story.Projector(values)
        with self.assertRaisesRegex(ValueError, "item-grant-wallet-balance-overflow"):
            projector.apply(_transaction(), {}, values, balances, sources)
        self.assertEqual(projector.render_into({}), {68155: before_values[68155]})
        self.assertEqual(values, before_values)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)

        for pending in ([0], [_UINT32_MAX + 1], "invalid"):
            malformed = {68155: {"skin_id": pending}}
            self.assertEqual(skin_story.allowed_targets(malformed)["skin_story_reward"], set())
            malformed_projector = skin_story.Projector(malformed)
            with self.assertRaisesRegex(ValueError, "skin-story-reward-provider-pending-invalid"):
                malformed_projector.apply(
                    _transaction(), {}, malformed, {}, {},
                )

    def test_fresh_projector_cold_replay_matches_warm_projection_and_rejects_repeat(self):
        values = _values(pending=(77, _SKIN_ID))
        transaction = _transaction()
        warm_values = deepcopy(values)
        warm_balances, warm_sources = _balance_state(values)
        warm = skin_story.Projector(values)
        warm.apply(transaction, {}, values, warm_balances, warm_sources)

        cold_values = deepcopy(values)
        cold_balances, cold_sources = _balance_state(cold_values)
        cold = skin_story.Projector(cold_values)
        cold.apply(transaction, {}, cold_values, cold_balances, cold_sources)
        self.assertEqual(cold.render_into({}), warm.render_into({}))
        self.assertEqual(cold_balances, warm_balances)
        self.assertEqual(cold_sources, warm_sources)

        committed = cold.render_into({})
        committed_balances, committed_sources = deepcopy(cold_balances), deepcopy(cold_sources)
        with self.assertRaisesRegex(ValueError, "skin-story-reward-skin-not-pending"):
            cold.apply(transaction, {}, cold_values, cold_balances, cold_sources)
        self.assertEqual(cold.render_into({}), committed)
        self.assertEqual(cold_balances, committed_balances)
        self.assertEqual(cold_sources, committed_sources)
        self.assertEqual(warm_values, values)

    def _rpc_harness(self, temporary, values=None):
        harness = _SkinStoryRpcHarness(
            Path(temporary.name) / "skin-story-settings.json",
            self.codec,
            _rpc_values() if values is None else values,
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def test_real_rpc_settings_store_claim_and_cold_replay_are_idempotent(self):
        import tempfile

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._rpc_harness(temporary)
        seed_before = deepcopy(harness.plan._seed)
        targets = harness.plan._settings_store._allowed_role_targets
        self.assertEqual(targets["skin_story_reward"], {_SKIN_ID})
        path = harness.plan._settings_store._path

        request, frames = harness.request()
        self.assertEqual(request.command, 68156)
        self.assertEqual([frame.command for frame in frames], [17023, 68157])
        self.assertEqual(
            self.codec.decode("p17_pb.sc_17023", frames[0].body),
            {"normal_items": [{"id": _ITEM_ID, "num": 8}]},
        )
        self.assertEqual(
            self.codec.decode("p68_pb.sc_68157", frames[1].body), {"result": 0},
        )
        committed = harness.plan._settings_store.snapshot()
        committed_bytes = path.read_bytes()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(committed["role_transactions"], [{
            "kind": "skin_story_reward",
            "target_id": _SKIN_ID,
            "items": [],
            "timestamp": _ROLE_NOW,
            "request": {"skin_id": _SKIN_ID},
        }])
        self.assertEqual(harness.plan._seed, seed_before)
        harness.plan._settings_store.close()

        reopened = self._rpc_harness(temporary)
        self.assertEqual(reopened.plan._settings_store.snapshot(), committed)
        overlays = {}
        with patch.object(
                h07_gear_rpc, "modules", return_value=_gear_modules_with_skin_story()):
            _own, balances, sources, rewards = reopened.plan._role_projection(
                _ROLE_NOW,
                reopened.plan._settings_store.snapshot(),
                reopened.plan._base_balances,
                reopened.plan._base_sources,
                provider_overlays=overlays,
                provider_commands={68155, 17009},
            )
        self.assertEqual(overlays[68155]["skin_id"], [])
        self.assertEqual(balances[_ITEM_ID], 8)
        self.assertEqual(sources[_ITEM_ID], 17009)
        self.assertEqual(rewards, [[{"id": _ITEM_ID, "num": 1}]])
        self.assertEqual(path.read_bytes(), committed_bytes)

        _request, duplicate = reopened.request()
        self.assertEqual([frame.command for frame in duplicate], [68157])
        self.assertEqual(
            self.codec.decode("p68_pb.sc_68157", duplicate[0].body), {"result": 2},
        )
        self.assertEqual(reopened.plan._settings_store.snapshot(), committed)
        self.assertEqual(path.read_bytes(), committed_bytes)

    def test_real_rpc_empty_pending_keeps_static_cap_but_returns_result_two(self):
        import tempfile

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._rpc_harness(temporary, _rpc_values(pending=()))
        self.assertEqual(
            harness.plan._settings_store._allowed_role_targets["skin_story_reward"],
            {_SKIN_ID},
        )
        path = harness.plan._settings_store._path
        before = harness.plan._settings_store.snapshot()
        before_bytes = path.read_bytes()
        _request, frames = harness.request()
        self.assertEqual([frame.command for frame in frames], [68157])
        self.assertEqual(
            self.codec.decode("p68_pb.sc_68157", frames[0].body), {"result": 2},
        )
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(path.read_bytes(), before_bytes)


if __name__ == "__main__":
    unittest.main()
