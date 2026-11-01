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
from v5_server.business import h07_gear_rpc
from v5_server.business import h08_oath_story_read_rules as rules
from v5_server.business import h08_oath_story_reads as oath_reads
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection, OwnAccountPlan
from v5_server.business.h07_settings_store import SettingsStore
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_NOW = 1_793_276_528
_ACTION_DIR = ROOT / "qa" / "h08-offline-completion-20261028" / "progression" / "contract-candidates-2"
_WEDDING_DIR = ROOT / "qa" / "h08-evidence-implementation-20261027" / "progression-remaining" / "assets-04"
_CONDITION_DIR = ROOT / "qa" / "h07" / "current-archive-unlock-cfg-20261017-a"
_P08_DIR = ROOT / "qa" / "h08-contract-completion-20261028" / "conditions" / "bundle-provider-assets"
_P08_STEM = "P08Support.lua__-3628464301320211574"
_SOURCE_ASSETS = {
    "OathCollectionContentAction.lua": _ACTION_DIR / "OathCollectionContentAction.lua.bytes",
    "OathCollectionContentAction.lua.traces.json": _ACTION_DIR / "OathCollectionContentAction.lua.traces.json",
    "OathCollectionContentData.lua": _ACTION_DIR / "OathCollectionContentData.lua.bytes",
    "OathCollectionContentData.lua.traces.json": _ACTION_DIR / "OathCollectionContentData.lua.traces.json",
    "WeddingCfg.lua": _WEDDING_DIR / "WeddingCfg.lua.bytes",
    "WeddingCfg.lua.traces.json": _WEDDING_DIR / "WeddingCfg.lua.traces.json",
    "ConditionCfg.lua": _CONDITION_DIR / "ConditionCfg.lua.bytes",
    "ConditionCfg.lua.traces.json": _CONDITION_DIR / "ConditionCfg.lua.traces.json",
    "P08Support.lua": _P08_DIR / f"{_P08_STEM}.bytes",
    "P08Support.lua.traces.json": _P08_DIR / f"{_P08_STEM}.traces.json",
}


def _row(hero_id: int, level: int, *, oath: bool = True,
         text_list=(), nick: str | None = None):
    return {
        "hero_id": hero_id,
        "oath": oath,
        "oath_level": level,
        "nick": f"nick-{hero_id}" if nick is None else nick,
        "picture_link": f"https://local.invalid/{hero_id}",
        "oath_plot": {"hero_id": hero_id, "text_list": list(text_list)},
        "time_list": [123, 456],
        "oath_time": 789,
        "fixture_extension": {"keep": [hero_id]},
    }


def _values(*, provider=None):
    values = _task_values()
    values[14501] = ({"hero_oath": [
        _row(1049, 3), _row(1095, 3), _row(1284, 3),
    ]} if provider is None else deepcopy(provider))
    return values


def _gear_modules_with_oath_reads():
    modules = tuple(h07_gear_rpc.modules())
    if oath_reads not in modules:
        modules += (oath_reads,)
    return modules


class _OathStoryPlan(_TaskRewardPlan):
    def __init__(self, path: Path, codec: Codec, values: dict):
        bootstrap_path = path.with_name(path.stem + "-oath-bootstrap" + path.suffix)
        super().__init__(bootstrap_path, codec, values)
        self._settings_store.close()
        bootstrap_path.unlink(missing_ok=True)

        allowed = deepcopy(self._settings_store._allowed_role_targets)
        allowed.update(h07_gear_rpc.allowed_targets(values))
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
        self._role_projection = OwnAccountPlan._role_projection.__get__(self)


class _OathStoryHarness:
    def __init__(self, path: Path, codec: Codec, values: dict | None = None):
        self.values = _values() if values is None else deepcopy(values)
        self.plan = _OathStoryPlan(path, codec, self.values)
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game",
        )
        self.connection._state = "initialized"

    def request(self, hero_id: int, story_ids: list[int]):
        body = self.plan._codec.encode(
            "p14_pb.cs_14510",
            {"oath_plot": {"hero_id": hero_id, "text_list": story_ids}},
        )
        frame = ClientFrame(
            14510,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            body,
            8,
        )
        with patch.object(h07_gear_rpc, "modules",
                          return_value=_gear_modules_with_oath_reads()):
            return frame, self.connection._handle_extension_rpc(frame)


class H08OathStoryReadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, temporary, values=None):
        harness = _OathStoryHarness(
            Path(temporary.name) / "oath-story-settings.json",
            self.codec,
            _values() if values is None else values,
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _decode(self, message, frame):
        return self.codec.decode(message, frame.body)

    def _assert_rejected_rpc(self, harness, hero_id, story_ids):
        path = harness.plan._settings_store._path
        state_before = harness.plan._settings_store.snapshot()
        bytes_before = path.read_bytes()
        seed_before = deepcopy(harness.plan._seed)
        _request, frames = harness.request(hero_id, story_ids)
        self.assertEqual([frame.command for frame in frames], [14511])
        self.assertEqual(self._decode("p14_pb.sc_14511", frames[-1]), {"result": 2})
        self.assertEqual(harness.plan._settings_store.snapshot(), state_before)
        self.assertEqual(path.read_bytes(), bytes_before)
        self.assertEqual(harness.plan._seed, seed_before)
        self.assertEqual(harness.connection._state, "initialized")

    def test_schema_static_tables_and_all_six_story_mappings_match_pinned_assets(self):
        self.assertEqual(hashlib.sha256(_SCHEMA_PATH.read_bytes()).hexdigest(),
                         rules.SOURCE_SHA256["schema"])
        self.assertEqual(SCHEMA_SHA256, rules.SOURCE_SHA256["schema"])
        for source_name, path in _SOURCE_ASSETS.items():
            with self.subTest(source=source_name):
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                                 rules.SOURCE_SHA256[source_name])

        schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
        messages = {row["name"]: row for row in schema["messages"]}
        fields = lambda message: {
            row["name"]: (row["type"], row["label"], row.get("ref"))
            for row in messages[message]["fields"]
        }
        self.assertEqual(fields("p14_pb.cs_14510"), {
            "oath_plot": ("message", "required", "p14_pb.oath_plot"),
        })
        self.assertEqual(fields("p14_pb.oath_plot"), {
            "hero_id": ("uint32", "required", None),
            "text_list": ("uint32", "repeated", None),
        })
        self.assertEqual(fields("p14_pb.sc_14511"), {
            "result": ("uint32", "required", None),
        })
        self.assertEqual(fields("p14_pb.sc_14501"), {
            "hero_oath": ("message", "repeated", "p14_pb.hero_oath_net_rec"),
        })
        self.assertEqual(fields("p14_pb.hero_oath_net_rec"), {
            "hero_id": ("uint32", "required", None),
            "oath": ("bool", "required", None),
            "oath_level": ("uint32", "required", None),
            "nick": ("string", "required", None),
            "picture_link": ("string", "required", None),
            "oath_plot": ("message", "required", "p14_pb.oath_plot"),
            "time_list": ("uint32", "repeated", None),
            "oath_time": ("uint32", "required", None),
        })

        wedding = plain(read_constant_return(
            "WeddingCfg", _SOURCE_ASSETS["WeddingCfg.lua"].read_bytes(),
        ))
        condition = plain(read_constant_return(
            "ConditionCfg", _SOURCE_ASSETS["ConditionCfg.lua"].read_bytes(),
        ))
        numeric_wedding = {
            int(key): row for key, row in wedding.items()
            if str(key).isdigit() and type(row) is dict
        }
        self.assertEqual(set(numeric_wedding), set(rules.SUPPORTED_HERO_IDS))
        condition_ids = set()
        for hero_id, story_ids in rules.HERO_STORY_IDS.items():
            row = numeric_wedding[hero_id]
            expected_ids = list(story_ids)
            self.assertEqual(row["wedding_plot"], expected_ids)
            actual_conditions = row["plot_condition"]
            self.assertEqual(len(actual_conditions), len(expected_ids))
            for story_id, condition_id in zip(expected_ids, actual_conditions, strict=True):
                rule = rules.STORY_RULES[story_id]
                self.assertEqual(rule.hero_id, hero_id)
                self.assertEqual(rule.condition_id, condition_id)
                condition_ids.add(condition_id)
                cfg = condition[str(condition_id)]
                self.assertEqual(cfg["type"], 330002)
                self.assertEqual(cfg["params"], [hero_id, rule.minimum_oath_level])
        self.assertEqual(len(condition_ids), 6)
        self.assertEqual(set(rules.STORY_RULES), {
            210490111, 210490112, 210950111, 210950112, 210840111, 210840112,
        })

    def test_action_callback_and_p08_oath_level_comparison_paths_are_pinned(self):
        action = json.loads(_SOURCE_ASSETS[
            "OathCollectionContentAction.lua.traces.json"
        ].read_text(encoding="utf-8"))
        action_by_proto = {row["prototype"]: row for row in action}
        sender = {row["pc"]: row for row in action_by_proto[13]["instructions"]}
        self.assertEqual(sender[2]["literal"], "hero_id")
        self.assertEqual(sender[3]["literal"], "text_list")
        self.assertEqual(sender[4]["literal"], "oath_plot")
        self.assertEqual(sender[8]["literal"], "SendWithLoadingNew")
        self.assertEqual(sender[9]["number"], 14510)
        self.assertEqual(sender[11]["number"], 14511)
        callback = {row["pc"]: row for row in action_by_proto[14]["instructions"]}
        self.assertEqual(callback[1]["literal"], "result")
        self.assertEqual(callback[6]["literal"], "oath_plot")
        self.assertEqual(callback[7]["literal"], "text_list")
        self.assertEqual(callback[12]["literal"], "ReadPlotStory")

        p08 = json.loads(_SOURCE_ASSETS[
            "P08Support.lua.traces.json"
        ].read_text(encoding="utf-8"))
        gate = next(row for row in p08 if row["prototype"] == 24)
        ins = {row["pc"]: row for row in gate["instructions"]}
        self.assertEqual((ins[2222]["opcode"], ins[2222]["literal"]),
                         ("TGETS", "params"))
        self.assertEqual((ins[2223]["opcode"], ins[2223]["c"]), ("TGETB", 1))
        self.assertEqual((ins[2224]["opcode"], ins[2224]["literal"]),
                         ("TGETS", "params"))
        self.assertEqual((ins[2225]["opcode"], ins[2225]["c"]), ("TGETB", 2))
        self.assertEqual((ins[2231]["opcode"], ins[2231]["literal"]),
                         ("TGETS", "GetOathLevel"))
        self.assertEqual(ins[2233]["opcode"], "CALL")
        self.assertEqual((ins[2234]["opcode"], ins[2234]["c"]), ("MOV", 8))
        self.assertEqual((ins[2235]["opcode"], ins[2235]["c"]), ("MOV", 7))
        self.assertEqual((ins[2236]["opcode"], ins[2236]["a"], ins[2236]["c"]),
                         ("ISLE", 5, 4))
        # LuaJIT comparison instructions skip the following JMP when the
        # threshold comparison is false. The taken branch reaches KPRI c=2
        # (true); the fallthrough reaches KPRI c=1 (false).
        branch = ins[2237]
        self.assertEqual((branch["opcode"], branch["c"]), ("JMP", 2))
        self.assertEqual(branch["pc"] + 1 + branch["c"], 2240)
        self.assertEqual((ins[2238]["opcode"], ins[2238]["c"]), ("KPRI", 1))
        self.assertEqual((ins[2239]["opcode"], ins[2239]["c"]), ("JMP", 1))
        self.assertEqual((ins[2240]["opcode"], ins[2240]["c"]), ("KPRI", 2))
        self.assertEqual(ins[2241]["opcode"], "JMP")

        data = json.loads(_SOURCE_ASSETS[
            "OathCollectionContentData.lua.traces.json"
        ].read_text(encoding="utf-8"))
        getter = next(row for row in data if row["prototype"] == 15)
        getter_ins = {row["pc"]: row for row in getter["instructions"]}
        self.assertEqual(getter_ins[1]["literal"], "GetOathState")
        self.assertEqual(getter_ins[5]["number"], 1)
        self.assertEqual(getter_ins[7]["number"], 0)
        self.assertEqual(getter_ins[9]["literal"], "oathData")
        self.assertEqual(getter_ins[11]["literal"], "oath_level")
        self.assertEqual(getter_ins[12]["opcode"], "CALL")
        self.assertNotIn("oath", {row.get("literal") for row in getter["instructions"]})

    def test_static_capability_and_projector_apply_only_fresh_read_ids(self):
        empty = {14501: {}}
        self.assertEqual(oath_reads.allowed_targets(empty)["oath_story_read"],
                         set(rules.SUPPORTED_HERO_IDS))
        values = _values(provider={"hero_oath": [
            _row(1049, 2, oath=False, text_list=[999, 999]),
            _row(1095, 3),
            _row(1284, 3),
        ]})
        before = deepcopy(values)
        own = {}
        balances, sources = {1: 20, 40202: 7}, {1: 15009, 40202: 17009}
        txn = oath_reads.make_transaction(
            14510, {"oath_plot": {"hero_id": 1049, "text_list": [210490111]}}, _NOW,
        )
        self.assertEqual(txn["kind"], "oath_story_read")
        self.assertEqual(txn["items"], [])
        projector = oath_reads.Projector(values)
        rewards = projector.apply(txn, own, values, balances, sources)
        self.assertEqual(rewards, [])
        overlay = projector.render_into({14501: values[14501]})
        self.assertEqual(overlay[14501]["hero_oath"][0]["oath_plot"]["text_list"],
                         [999, 999, 210490111])
        self.assertFalse(overlay[14501]["hero_oath"][0]["oath"])
        self.assertEqual(overlay[14501]["hero_oath"][0]["oath_level"], 2)
        self.assertEqual(overlay[14501]["hero_oath"][0]["nick"], "nick-1049")
        self.assertEqual(overlay[14501]["hero_oath"][0]["picture_link"],
                         "https://local.invalid/1049")
        self.assertEqual(overlay[14501]["hero_oath"][0]["time_list"], [123, 456])
        self.assertEqual(overlay[14501]["hero_oath"][0]["oath_time"], 789)
        self.assertEqual(overlay[14501]["hero_oath"][0]["fixture_extension"],
                         {"keep": [1049]})
        self.assertEqual(overlay[14501]["hero_oath"][1:], values[14501]["hero_oath"][1:])
        self.assertEqual(values, before)
        self.assertEqual(balances, {1: 20, 40202: 7})
        self.assertEqual(sources, {1: 15009, 40202: 17009})

    def test_level_three_batch_preserves_history_and_wrong_story_is_atomic(self):
        values = _values(provider={"provider_extension": "keep", "hero_oath": [
            _row(1049, 3, text_list=[777, 210490112]),
            _row(1095, 3), _row(1284, 3),
        ]})
        txn = oath_reads.make_transaction(
            14510, {"oath_plot": {"hero_id": 1049,
                                  "text_list": [210490111, 210490112]}}, _NOW,
        )
        projector = oath_reads.Projector(values)
        projector.apply(txn, {}, values, {}, {})
        result = projector.render_into({})
        self.assertEqual(result[14501]["provider_extension"], "keep")
        self.assertEqual(result[14501]["hero_oath"][0]["oath_plot"]["text_list"],
                         [777, 210490112, 210490111])

        cases = (
            (1049, [210490111, 999999], "story-unknown"),
            (1049, [210490111, 210950112], "story-hero-mismatch"),
            (1049, [210490111, 210490111], "intent-invalid"),
        )
        for hero_id, story_ids, expected in cases:
            with self.subTest(hero=hero_id, stories=story_ids):
                transaction = oath_reads.make_transaction(
                    14510,
                    {"oath_plot": {"hero_id": hero_id, "text_list": story_ids}},
                    _NOW,
                )
                instance = oath_reads.Projector(values)
                before = deepcopy(instance.__dict__)
                if transaction is None:
                    with self.assertRaisesRegex(ValueError, expected):
                        oath_reads.validate_intent({
                            "kind": "oath_story_read", "target_id": hero_id,
                            "items": [], "timestamp": _NOW,
                            "request": {"oath_plot": {"hero_id": hero_id,
                                                      "text_list": story_ids}},
                        })
                else:
                    with self.assertRaisesRegex(ValueError, expected):
                        instance.apply(transaction, {}, values, {}, {})
                self.assertEqual(instance.__dict__, before)

    def test_low_level_empty_provider_missing_row_and_malformed_rows_reject(self):
        transaction = oath_reads.make_transaction(
            14510, {"oath_plot": {"hero_id": 1049, "text_list": [210490111]}}, _NOW,
        )
        cases = (
            ("low", _values(provider={"hero_oath": [
                _row(1049, 1), _row(1095, 3), _row(1284, 3),
            ]}), "oath-level-insufficient"),
            ("empty", _values(provider={}), "hero-row-missing"),
            ("absent-row", _values(provider={"hero_oath": [_row(1095, 3)]}),
             "hero-row-missing"),
            ("duplicate-row", _values(provider={"hero_oath": [
                _row(1049, 3), _row(1049, 3),
            ]}), "hero-row-invalid"),
            ("nested-id", _values(provider={"hero_oath": [
                dict(_row(1049, 3), oath_plot={"hero_id": 1095, "text_list": []}),
            ]}), "hero-oath-plot-invalid"),
            ("bad-history-type", _values(provider={"hero_oath": [
                dict(_row(1049, 3), oath_plot={"hero_id": 1049, "text_list": [True]}),
            ]}), "hero-oath-read-list-invalid"),
        )
        for label, values, expected in cases:
            with self.subTest(provider=label):
                instance = oath_reads.Projector(values)
                before = deepcopy(instance.__dict__)
                with self.assertRaisesRegex(ValueError, expected):
                    instance.apply(transaction, {}, values, {}, {})
                self.assertEqual(instance.__dict__, before)
        self.assertEqual(oath_reads.allowed_targets({14501: {}})["oath_story_read"],
                         set(rules.SUPPORTED_HERO_IDS))
        self.assertEqual(oath_reads.allowed_targets({14501: {"hero_oath": [
            _row(1049, 3), _row(1049, 2),
        ]}})["oath_story_read"], set())

    def test_result_ack_is_exact_and_already_read_is_a_true_zero_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values(provider={"hero_oath": [
            _row(1049, 3), _row(1095, 3), _row(1284, 3),
        ]})
        harness = self._harness(temporary, values)
        targets = harness.plan._settings_store._allowed_role_targets
        self.assertEqual(targets["oath_story_read"], set(rules.SUPPORTED_HERO_IDS))

        _request, frames = harness.request(1049, [210490111])
        self.assertEqual([frame.command for frame in frames], [14511])
        self.assertEqual(self._decode("p14_pb.sc_14511", frames[-1]), {"result": 0})
        state = harness.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(state["role_transactions"], [{
            "kind": "oath_story_read", "target_id": 1049, "items": [],
            "timestamp": _NOW,
            "request": {"oath_plot": {"hero_id": 1049,
                                      "text_list": [210490111]}},
        }])
        committed_bytes = harness.plan._settings_store._path.read_bytes()
        seed_before = deepcopy(harness.plan._seed)

        _request, duplicate_frames = harness.request(1049, [210490111])
        self.assertEqual([frame.command for frame in duplicate_frames], [14511])
        self.assertEqual(self._decode("p14_pb.sc_14511", duplicate_frames[-1]),
                         {"result": 0})
        self.assertEqual(harness.plan._settings_store.snapshot(), state)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), committed_bytes)
        self.assertEqual(harness.plan._seed, seed_before)
        self.assertEqual(harness.connection._state, "initialized")

    def test_invalid_batches_are_business_rejected_without_writes(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values(provider={"hero_oath": [
            _row(1049, 2), _row(1095, 3), _row(1284, 3),
        ]})
        harness = self._harness(temporary, values)
        for hero_id, story_ids in (
            (1049, [210490112]),
            (1049, [210490111, 999999]),
            (1049, [210490111, 210950112]),
            (1049, [210490111, 210490111]),
            (777, [210490111]),
        ):
            with self.subTest(hero=hero_id, story_ids=story_ids):
                self._assert_rejected_rpc(harness, hero_id, story_ids)

    def test_cold_replay_retains_every_non_read_field_and_no_other_effects(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        provider = {
            "provider_extension": {"unrelated": ["keep", 1]},
            "hero_oath": [
                _row(1049, 3, oath=False, text_list=[700001], nick="saved-nick"),
                _row(1095, 2, text_list=[800001]),
                _row(1284, 3, text_list=[]),
            ],
        }
        values = _values(provider=provider)
        harness = self._harness(temporary, values)
        seed_before = deepcopy(harness.plan._seed)
        wallet_before = (
            deepcopy(harness.plan._base_balances),
            deepcopy(harness.plan._base_sources),
        )
        _request, frames = harness.request(1049, [210490111, 210490112])
        self.assertEqual([frame.command for frame in frames], [14511])
        self.assertEqual(self._decode("p14_pb.sc_14511", frames[-1]), {"result": 0})
        committed = harness.plan._settings_store.snapshot()
        committed_bytes = harness.plan._settings_store._path.read_bytes()
        self.assertEqual(harness.plan._seed, seed_before)
        self.assertEqual((harness.plan._base_balances, harness.plan._base_sources), wallet_before)
        harness.plan._settings_store.close()

        reopened = self._harness(temporary, values)
        with patch.object(h07_gear_rpc, "modules",
                          return_value=_gear_modules_with_oath_reads()):
            overlays = {}
            own, balances, sources, rewards = reopened.plan._role_projection(
                _NOW,
                reopened.plan._settings_store.snapshot(),
                reopened.plan._base_balances,
                reopened.plan._base_sources,
                provider_overlays=overlays,
                provider_commands={14501},
            )
        self.assertEqual(reopened.plan._settings_store.snapshot(), committed)
        self.assertEqual(reopened.plan._settings_store._path.read_bytes(), committed_bytes)
        self.assertEqual(overlays[14501]["provider_extension"], provider["provider_extension"])
        self.assertEqual(overlays[14501]["hero_oath"][0]["oath_plot"]["text_list"],
                         [700001, 210490111, 210490112])
        self.assertEqual(overlays[14501]["hero_oath"][0]["oath"], False)
        self.assertEqual(overlays[14501]["hero_oath"][0]["oath_level"], 3)
        self.assertEqual(overlays[14501]["hero_oath"][0]["nick"], "saved-nick")
        self.assertEqual(overlays[14501]["hero_oath"][0]["picture_link"],
                         provider["hero_oath"][0]["picture_link"])
        self.assertEqual(overlays[14501]["hero_oath"][0]["time_list"], [123, 456])
        self.assertEqual(overlays[14501]["hero_oath"][0]["oath_time"], 789)
        self.assertEqual(overlays[14501]["hero_oath"][0]["fixture_extension"],
                         {"keep": [1049]})
        self.assertEqual(overlays[14501]["hero_oath"][1:], provider["hero_oath"][1:])
        self.assertEqual(balances, reopened.plan._base_balances)
        self.assertEqual(sources, reopened.plan._base_sources)
        self.assertEqual(rewards, [[]])
        self.assertIsInstance(own, dict)


if __name__ == "__main__":
    unittest.main()
