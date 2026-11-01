from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_h07_role_collection_rpc import _FakeBaseConnection, _SCHEMA_PATH
from test_h07_task_reward_rpc import _TaskRewardPlan, _values as _task_values
from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h07_gear_rpc, h08_relation_story_reward_rules as rules
from v5_server.business import h08_relation_story_rewards as relation_rewards
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    OwnAccountConnection,
    OwnAccountPlan,
)
from v5_server.business.h07_settings_store import SettingsStore
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_RULE_TABLE_DIR = ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-tables"
_SOURCE_ASSETS = {
    "ArchiveAction.lua": ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-candidates-2" / "ArchiveAction.lua.bytes",
    "ArchiveAction.lua.traces.json": ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-candidates-2" / "ArchiveAction.lua.traces.json",
    "ArchiveData.lua": ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-candidates-5" / "ArchiveData.lua.bytes",
    "ArchiveData.lua.traces.json": ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-candidates-5" / "ArchiveData.lua.traces.json",
    "HeroRelationCfg.lua": ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-support-assets" / "HeroRelationCfg.lua.bytes",
    "HeroRelationCfg.lua.traces.json": ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-support-assets" / "HeroRelationCfg.lua.traces.json",
    "HeroRelationNetCfg.lua": ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-support-assets" / "HeroRelationNetCfg.lua.bytes",
    "HeroRelationNetCfg.lua.traces.json": ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-support-assets" / "HeroRelationNetCfg.lua.traces.json",
    "ConditionCfg.lua": ROOT / "qa" / "h07" / "current-archive-unlock-cfg-20261017-a" / "ConditionCfg.lua.bytes",
    "ConditionCfg.lua.traces.json": ROOT / "qa" / "h07" / "current-archive-unlock-cfg-20261017-a" / "ConditionCfg.lua.traces.json",
}
_P08_COPIES = (
    ROOT / "qa" / "h07" / "current-condition-dispatch-20261018-a",
    ROOT / "qa" / "h07" / "astrolabe-condition-source-20261022-static",
    ROOT / "qa" / "h08-contract-completion-20261028" / "conditions" / "bundle-provider-assets",
)
_NOW = 1_793_276_528
_REWARD_ID = 109502  # HeroRelationCfg.id; main hero 1095, related 1020, trust index 2.
_RECEIPT_BEFORE = (111105,)
_CURRENCY_BEFORE = 3446
_UINT32_MAX = 0xFFFFFFFF


def _gear_modules_with_relation_story():
    modules = tuple(h07_gear_rpc.modules())
    if relation_rewards not in modules:
        modules += (relation_rewards,)
    return modules


def _relation_values(*, receipts=_RECEIPT_BEFORE, trust=2, unlock=1,
                     currency=_CURRENCY_BEFORE):
    values = _task_values()
    hero = next(
        row for row in values[14009]["hero_info_list"]
        if row["hero_base_info"]["id"] == 1095
    )
    hero["unlock"] = unlock
    hero["trust"]["level"] = trust
    values[73007] = ({} if receipts is None else
                     {"got_reward_id_list": list(receipts)})
    values[15009] = {"currency_list": [
        {"id": 1, "num": currency}, {"id": 2, "num": 10},
    ]}
    values[17009] = {"material_list": [{"id": 40202, "num": 3}]}
    return values


def _normalize_lua_tables(value):
    if type(value) is list:
        return {
            str(index): _normalize_lua_tables(item)
            for index, item in enumerate(value, 1)
        }
    if type(value) is dict:
        return {key: _normalize_lua_tables(item) for key, item in value.items()}
    return value


class _RelationStoryPlan(_TaskRewardPlan):
    def __init__(self, path: Path, codec: Codec, values: dict):
        bootstrap_path = path.with_name(path.stem + "-task-bootstrap" + path.suffix)
        super().__init__(bootstrap_path, codec, values)
        self._settings_store.close()
        bootstrap_path.unlink(missing_ok=True)

        allowed = deepcopy(self._settings_store._allowed_role_targets)
        allowed.update(h07_gear_rpc.allowed_targets(values))
        allowed.update(relation_rewards.allowed_targets(values))
        self._settings_store = SettingsStore(
            path,
            binding=self._settings_binding,
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=allowed,
            allowed_stories=set(),
            allowed_role_item_ids={1, 2, 40202},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )
        self._now_value = _NOW
        self._base_balances = {1: values[15009]["currency_list"][0]["num"], 2: 10,
                               40202: 3}
        self._base_sources = {1: 15009, 2: 15009, 40202: 17009}
        self._role_projection = OwnAccountPlan._role_projection.__get__(self)


class _RelationStoryRpcHarness:
    def __init__(self, path: Path, codec: Codec, values: dict | None = None):
        self.plan = _RelationStoryPlan(
            path, codec, _relation_values() if values is None else values,
        )
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game",
        )
        self.connection._state = "initialized"

    def request(self, reward_id: int):
        body = self.plan._codec.encode(
            "p73_pb.cs_73022", {"id": reward_id},
        )
        frame = ClientFrame(
            73022,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            body,
            8,
        )
        with patch.object(h07_gear_rpc, "modules",
                          return_value=_gear_modules_with_relation_story()):
            return frame, self.connection._handle_extension_rpc(frame)


class H08RelationStoryRewardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, temporary, values=None):
        harness = _RelationStoryRpcHarness(
            Path(temporary.name) / "relation-story-settings.json",
            self.codec,
            values,
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _decode(self, message, frame):
        return self.codec.decode(message, frame.body)

    def _assert_rejected_rpc(self, harness, reward_id):
        path = harness.plan._settings_store._path
        state_before = harness.plan._settings_store.snapshot()
        bytes_before = path.read_bytes()
        seed_before = deepcopy(harness.plan._seed)
        _request, frames = harness.request(reward_id)
        self.assertEqual([frame.command for frame in frames], [73023])
        response = self._decode("p73_pb.sc_73023", frames[-1])
        self.assertEqual(response.get("result"), 2)
        self.assertEqual(response.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), state_before)
        self.assertEqual(path.read_bytes(), bytes_before)
        self.assertEqual(harness.plan._seed, seed_before)
        self.assertEqual(harness.connection._state, "initialized")

    def test_config_bytes_match_static_tables_and_all_73_relation_mappings(self):
        self.assertEqual(hashlib.sha256(_SCHEMA_PATH.read_bytes()).hexdigest(),
                         rules.SOURCE_SHA256["schema"])
        self.assertEqual(SCHEMA_SHA256, rules.SOURCE_SHA256["schema"])
        for source_name, path in _SOURCE_ASSETS.items():
            with self.subTest(source=source_name):
                expected_hash_name = source_name
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    rules.SOURCE_SHA256[expected_hash_name],
                )

        cfg_bytes = _SOURCE_ASSETS["HeroRelationCfg.lua"].read_bytes()
        net_bytes = _SOURCE_ASSETS["HeroRelationNetCfg.lua"].read_bytes()
        cfg = _normalize_lua_tables(
            plain(read_constant_return("HeroRelationCfg", cfg_bytes)),
        )
        net = _normalize_lua_tables(
            plain(read_constant_return("HeroRelationNetCfg", net_bytes)),
        )
        stored_cfg = json.loads(
            (_RULE_TABLE_DIR / "HeroRelationCfg.lua.json").read_text(encoding="utf-8"),
        )
        stored_net = json.loads(
            (_RULE_TABLE_DIR / "HeroRelationNetCfg.lua.json").read_text(encoding="utf-8"),
        )
        self.assertEqual(cfg, stored_cfg)
        self.assertEqual(net, stored_net)
        cfg_rows = {
            key: row for key, row in cfg.items()
            if key.isdigit() and type(row) is dict
        }
        net_rows = {
            key: row for key, row in net.items()
            if key.isdigit() and type(row) is dict
        }
        self.assertEqual(len(cfg_rows), 145)
        self.assertEqual(len(net_rows), 135)
        self.assertEqual(len(rules.STORY_RULES), 73)

        reward_rows = {
            int(key): row for key, row in cfg_rows.items()
            if row.get("story_id", 0) > 0 and row.get("story_reward")
        }
        self.assertEqual(set(reward_rows), set(rules.SUPPORTED_REWARD_IDS))
        for reward_id, rule in rules.STORY_RULES.items():
            row = reward_rows[reward_id]
            self.assertEqual(row["main_hero_id"], rule.main_hero_id)
            self.assertEqual(row["relate_hero_id"], rule.related_hero_id)
            self.assertEqual(row["story_id"], rule.story_id)
            self.assertEqual(row["story_condtion_id"], rule.condition_id)
            self.assertEqual(row["story_reward"], {"1": {"1": 1, "2": 30}})
            self.assertEqual(rule.condition_id, 0)

            relation_matches = []
            for net_row in net_rows.values():
                intimate = net_row.get("intimate")
                if (net_row.get("hero_id") == rule.main_hero_id
                        and type(intimate) is dict
                        and rule.related_hero_id in intimate.values()):
                    relation_matches.append(net_row.get("index"))
            self.assertEqual(relation_matches, [rule.relation_index], reward_id)
            self.assertNotEqual(rule.relation_index, 0)

    def test_condition_zero_kpri_path_is_pinned_to_original_bytes_and_trace_pcs(self):
        p08_raw = []
        p08_traces = []
        for directory in _P08_COPIES:
            if directory.name == "bundle-provider-assets":
                raw_path = directory / "P08Support.lua__-3628464301320211574.bytes"
                trace_path = directory / "P08Support.lua__-3628464301320211574.traces.json"
            else:
                raw_path = directory / "P08Support.lua.bytes"
                trace_path = directory / "P08Support.lua.traces.json"
            raw = raw_path.read_bytes()
            trace = trace_path.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),
                             rules.SOURCE_SHA256["P08Support.lua"])
            self.assertEqual(hashlib.sha256(trace).hexdigest(),
                             rules.SOURCE_SHA256["P08Support.lua.traces.json"])
            p08_raw.append(raw)
            p08_traces.append(trace)
        self.assertTrue(all(raw == p08_raw[0] for raw in p08_raw[1:]))
        self.assertTrue(all(trace == p08_traces[0] for trace in p08_traces[1:]))

        condition_table = plain(read_constant_return(
            "ConditionCfg", _SOURCE_ASSETS["ConditionCfg.lua"].read_bytes(),
        ))
        self.assertEqual(len(condition_table), 1379)
        self.assertNotIn("0", condition_table)

        traces = json.loads(p08_traces[0].decode("utf-8"))
        prototype = next(row for row in traces if row["prototype"] == 24)
        instructions = {row["pc"]: row for row in prototype["instructions"]}
        expected = (
            (0, "GGET", 4975),
            (1, "TGETV", 4979),
            (2, "ISNEP", 4983),
            (3, "JMP", 4987),
            (4, "KPRI", 4991),
            (5, "KSHORT", 4995),
            (6, "KSHORT", 4999),
            (7, "RET", 5003),
            (8, "KPRI", 5007),
        )
        self.assertEqual(tuple(
            (pc, instructions[pc]["opcode"], instructions[pc]["byte_offset"])
            for pc, _opcode, _offset in expected
        ), expected)
        self.assertEqual(instructions[0]["literal"], "ConditionCfg")
        self.assertEqual(
            (instructions[2]["a"], instructions[2]["b"], instructions[2]["c"]),
            (2, 0, 0),
        )
        self.assertEqual(
            (instructions[3]["a"], instructions[3]["b"], instructions[3]["c"]),
            (3, 128, 4),
        )
        self.assertEqual(instructions[4]["c"], 2)  # LuaJIT KPRI c=2 is true.
        self.assertEqual((instructions[5]["number"], instructions[6]["number"]),
                         (0, 0))
        self.assertEqual(instructions[7]["a"], 3)
        self.assertEqual(instructions[8]["c"], 1)  # LuaJIT KPRI c=1 is false.

        action_traces = json.loads(_SOURCE_ASSETS[
            "ArchiveAction.lua.traces.json"
        ].read_text(encoding="utf-8"))
        gate = next(row for row in action_traces if row["prototype"] == 25)
        gate_ops = {row.get("literal") for row in gate["instructions"]}
        self.assertIn("IsConditionAchieved", gate_ops)
        self.assertIn("GetRelationStoryRead", gate_ops)

    def test_archive_action_sender_callback_and_binding_are_captured(self):
        traces = json.loads(_SOURCE_ASSETS[
            "ArchiveAction.lua.traces.json"
        ].read_text(encoding="utf-8"))
        by_proto = {row["prototype"]: row for row in traces}
        sender = {row["pc"]: row for row in by_proto[13]["instructions"]}
        self.assertEqual(sender[4]["number"], 73022)
        self.assertEqual(sender[6]["literal"], "id")
        self.assertEqual(sender[7]["number"], 73023)
        self.assertEqual(sender[9]["literal"], "OnRelationStoryRewardBack")
        callback = {row["pc"]: row for row in by_proto[14]["instructions"]}
        self.assertEqual(callback[5]["literal"], "id")
        self.assertEqual(callback[8]["literal"], "UpdateRelationStory")
        self.assertEqual(callback[13]["literal"], "getReward2")
        self.assertEqual(callback[14]["literal"], "reward_list")
        bindings = {row["pc"]: row for row in by_proto[30]["instructions"]}
        self.assertEqual(bindings[43]["literal"], "QueryRelationStoryReward")
        self.assertEqual(bindings[45]["literal"], "OnRelationStoryRewardBack")

        gate = {row["pc"]: row for row in by_proto[25]["instructions"]}
        self.assertEqual(gate[1]["literal"], "GetHeroIsUnlock")
        self.assertEqual(gate[48]["literal"], "intimate")
        self.assertEqual(gate[53]["literal"], "index")
        self.assertEqual(gate[58]["literal"], "GetTrustLevel")
        self.assertEqual(gate[61]["opcode"], "ISEQN")
        self.assertEqual(gate[63]["opcode"], "ISGT")
        self.assertEqual(gate[65]["literal"], "story_condtion_id")
        self.assertEqual(gate[66]["literal"], "story_id")
        self.assertEqual(gate[69]["literal"], "IsConditionAchieved")
        self.assertEqual(gate[78]["literal"], "GetRelationStoryRead")

        archive_data = json.loads(_SOURCE_ASSETS[
            "ArchiveData.lua.traces.json"
        ].read_text(encoding="utf-8"))
        trust_reader = next(row for row in archive_data if row["prototype"] == 28)
        self.assertEqual(trust_reader["instructions"][5]["literal"], "trust")
        self.assertEqual(trust_reader["instructions"][6]["literal"], "level")

    def test_preview_checks_main_unlock_trust_index_and_receipt_once(self):
        values = _relation_values()
        own = values[14009]
        transaction = relation_rewards.make_transaction(
            73022, {"id": _REWARD_ID}, _NOW,
        )
        self.assertEqual(transaction["kind"], "relation_story_reward")
        self.assertEqual(transaction["items"], [])
        self.assertNotIn(1020, {
            row["hero_base_info"]["id"] for row in own["hero_info_list"]
        })
        projector = relation_rewards.Projector(values)
        balances, sources = {1: _CURRENCY_BEFORE, 2: 10, 40202: 3}, {
            1: 15009, 2: 15009, 40202: 17009,
        }
        reward_list = projector.apply(transaction, own, values, balances, sources)
        overlay = projector.render_into({})
        self.assertEqual(reward_list, [{"id": 1, "num": 30}])
        self.assertEqual(overlay[73007]["got_reward_id_list"], [111105, _REWARD_ID])
        self.assertEqual(balances[1], _CURRENCY_BEFORE + 30)
        self.assertEqual(values[73007]["got_reward_id_list"], [111105])

        cases = (
            ("unowned", _relation_values(), "main-hero-not-owned"),
            ("locked", _relation_values(unlock=0), "main-hero-not-owned"),
            ("trust", _relation_values(trust=1), "main-hero-trust-insufficient"),
            ("claimed", _relation_values(receipts=(111105, _REWARD_ID)),
             "reward-already-claimed"),
            ("unknown", _relation_values(), "reward-unknown"),
        )
        cases[0][1][14009]["hero_info_list"].clear()
        for label, test_values, expected_code in cases:
            reward_id = 999999 if label == "unknown" else _REWARD_ID
            test_transaction = relation_rewards.make_transaction(
                73022, {"id": reward_id}, _NOW,
            )
            trial = relation_rewards.Projector(test_values)
            test_own = test_values[14009]
            test_balances = {1: _CURRENCY_BEFORE, 2: 10, 40202: 3}
            test_sources = {1: 15009, 2: 15009, 40202: 17009}
            before_values = deepcopy(test_values)
            before_balances = deepcopy(test_balances)
            with self.subTest(gate=label), self.assertRaisesRegex(
                    ValueError, expected_code):
                trial.apply(test_transaction, test_own, test_values,
                            test_balances, test_sources)
            self.assertEqual(test_values, before_values)
            self.assertEqual(test_balances, before_balances)
            self.assertEqual(test_sources, {1: 15009, 2: 15009, 40202: 17009})

    def test_zero_relation_index_is_not_eligible_and_wallet_overflow_is_atomic(self):
        values = _relation_values()
        transaction = relation_rewards.make_transaction(73022, {"id": _REWARD_ID}, _NOW)
        zero_index_rule = rules.RelationStoryRule(1095, 1020, 0, 711090101, 0)
        with patch.object(rules, "STORY_RULES", {_REWARD_ID: zero_index_rule}):
            with self.assertRaisesRegex(ValueError, "static-rule-invalid"):
                relation_rewards.Projector(values).preview(
                    transaction, values[14009], values,
                )

        overflow_values = _relation_values(currency=_UINT32_MAX - 10)
        overflow_transaction = relation_rewards.make_transaction(
            73022, {"id": _REWARD_ID}, _NOW,
        )
        balances = {1: _UINT32_MAX - 10, 2: 10, 40202: 3}
        sources = {1: 15009, 2: 15009, 40202: 17009}
        before_values = deepcopy(overflow_values)
        before_balances = deepcopy(balances)
        projector = relation_rewards.Projector(overflow_values)
        with self.assertRaisesRegex(ValueError, "wallet-overflow"):
            projector.apply(overflow_transaction, overflow_values[14009],
                            overflow_values, balances, sources)
        self.assertEqual(overflow_values, before_values)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, {1: 15009, 2: 15009, 40202: 17009})
        self.assertEqual(projector.render_into({})[73007]["got_reward_id_list"],
                         [111105])

    def test_real_codec_claim_pushes_wallet_then_exact_ack_and_preserves_seed(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        seed_before = deepcopy(harness.plan._seed)
        targets = harness.plan._settings_store._allowed_role_targets
        self.assertEqual(targets["relation_story_reward"],
                         set(rules.SUPPORTED_REWARD_IDS))
        _request, frames = harness.request(_REWARD_ID)
        self.assertEqual([frame.command for frame in frames], [17023, 73023])
        self.assertEqual(
            self._decode("p17_pb.sc_17023", frames[0]),
            {"normal_items": [{"id": 1, "num": _CURRENCY_BEFORE + 30}]},
        )
        self.assertEqual(
            self._decode("p73_pb.sc_73023", frames[1]),
            {"result": 0, "reward_list": [{"id": 1, "num": 30}]},
        )
        state = harness.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(state["role_transactions"], [{
            "kind": "relation_story_reward",
            "target_id": _REWARD_ID,
            "items": [],
            "timestamp": _NOW,
            "request": {"id": _REWARD_ID},
        }])
        self.assertEqual(harness.plan._seed, seed_before)
        self.assertEqual(harness.connection._state, "initialized")

    def test_cold_replay_keeps_initial_receipt_and_duplicate_is_zero_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        path = harness.plan._settings_store._path
        harness.request(_REWARD_ID)
        committed = harness.plan._settings_store.snapshot()
        committed_bytes = path.read_bytes()
        harness.plan._settings_store.close()

        reopened = self._harness(temporary)
        with patch.object(h07_gear_rpc, "modules",
                          return_value=_gear_modules_with_relation_story()):
            overlays = {}
            _own, balances, sources, rewards = reopened.plan._role_projection(
                _NOW,
                reopened.plan._settings_store.snapshot(),
                reopened.plan._base_balances,
                reopened.plan._base_sources,
                provider_overlays=overlays,
                provider_commands={73007},
            )
        self.assertEqual(reopened.plan._settings_store.snapshot(), committed)
        self.assertEqual(path.read_bytes(), committed_bytes)
        self.assertEqual(overlays[73007]["got_reward_id_list"], [111105, _REWARD_ID])
        self.assertEqual(balances, {1: _CURRENCY_BEFORE + 30, 2: 10, 40202: 3})
        self.assertEqual(sources, {1: 15009, 2: 15009, 40202: 17009})
        self.assertEqual(rewards, [[{"id": 1, "num": 30}]])

        duplicate_bytes = path.read_bytes()
        _request, duplicate = reopened.request(_REWARD_ID)
        self.assertEqual([frame.command for frame in duplicate], [73023])
        duplicate_response = self._decode("p73_pb.sc_73023", duplicate[-1])
        self.assertEqual(duplicate_response.get("result"), 2)
        self.assertEqual(duplicate_response.get("reward_list", []), [])
        self.assertEqual(reopened.plan._settings_store.snapshot(), committed)
        self.assertEqual(path.read_bytes(), duplicate_bytes)
        self.assertEqual(reopened.connection._state, "initialized")

    def test_empty_repeated_receipt_baseline_accepts_first_claim_and_cold_replays(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _relation_values(receipts=None)
        harness = self._harness(temporary, values)
        self.assertEqual(values[73007], {})
        self.assertEqual(
            relation_rewards.allowed_targets(values)["relation_story_reward"],
            set(rules.SUPPORTED_REWARD_IDS),
        )
        seed_before = deepcopy(harness.plan._seed)
        _request, frames = harness.request(_REWARD_ID)
        self.assertEqual([frame.command for frame in frames], [17023, 73023])
        self.assertEqual(
            self._decode("p73_pb.sc_73023", frames[-1]),
            {"result": 0, "reward_list": [{"id": 1, "num": 30}]},
        )
        self.assertEqual(harness.plan._seed, seed_before)
        committed = harness.plan._settings_store.snapshot()
        path = harness.plan._settings_store._path
        committed_bytes = path.read_bytes()
        harness.plan._settings_store.close()

        reopened = self._harness(temporary, values)
        with patch.object(h07_gear_rpc, "modules",
                          return_value=_gear_modules_with_relation_story()):
            overlays = {}
            _own, balances, _sources, _rewards = reopened.plan._role_projection(
                _NOW,
                reopened.plan._settings_store.snapshot(),
                reopened.plan._base_balances,
                reopened.plan._base_sources,
                provider_overlays=overlays,
                provider_commands={73007},
            )
        self.assertEqual(overlays[73007]["got_reward_id_list"], [_REWARD_ID])
        self.assertEqual(balances[1], _CURRENCY_BEFORE + 30)
        self.assertEqual(reopened.plan._settings_store.snapshot(), committed)
        self.assertEqual(path.read_bytes(), committed_bytes)
        self.assertEqual(reopened.plan._seed, seed_before)

    def test_omitted_empty_receipts_are_valid_but_explicit_malformed_values_are_not(self):
        valid_omission = {73007: {}}
        valid_empty = {73007: {"got_reward_id_list": []}}
        for values in (valid_omission, valid_empty):
            self.assertEqual(
                relation_rewards.allowed_targets(values)["relation_story_reward"],
                set(rules.SUPPORTED_REWARD_IDS),
            )
        invalid_values = (
            {73007: None},
            {73007: {"got_reward_id_list": None}},
            {73007: {"got_reward_id_list": "not-a-list"}},
            {73007: {"got_reward_id_list": [True]}},
            {73007: {"got_reward_id_list": [_UINT32_MAX + 1]}},
        )
        for values in invalid_values:
            with self.subTest(provider=values[73007]):
                self.assertEqual(
                    relation_rewards.allowed_targets(values)["relation_story_reward"],
                    set(),
                )

    def test_unknown_id_and_real_rpc_overflow_return_soft_failure_without_writes(self):
        for label, values, reward_id in (
                ("unknown", _relation_values(), 999999),
                ("overflow", _relation_values(currency=_UINT32_MAX - 10), _REWARD_ID)):
            with self.subTest(case=label):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary, values)
                self._assert_rejected_rpc(harness, reward_id)


if __name__ == "__main__":
    unittest.main()
