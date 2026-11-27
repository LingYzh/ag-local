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

from test_h07_role_collection_rpc import (
    _FakeBaseConnection,
    _NOW,
    _SCHEMA_PATH,
    _values as role_values,
)
from v5_server.business import h07_gear_rpc, h07_role_transactions, h07_settings_store
from v5_server.business import h07_hero_fragment_exchange as exchange
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountConnection
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_UINT32_MAX = 0xFFFFFFFF
_RULES_PATH = ROOT / "qa" / "h08-evidence-implementation-20261027" / "fragment-exchange" / "source-table.json"
_RULES_SHA256 = "eee3e2b43f828035168006187d3babca90e8d5a29e221c8041a450760ef18643"
_BINDING = {
    "session_config_sha256": "1" * 64,
    "seed_sha256": "2" * 64,
    "content_config_sha256": "3" * 64,
}


def _transaction(timestamp: int = _NOW):
    return {
        "kind": "hero_fragment_exchange",
        "target_id": 1,
        "items": [],
        "timestamp": timestamp,
    }


def _own_rows(hero_specs, *, base_piece_value=None):
    template = role_values()[14009]["hero_info_list"][0]
    heroes = []
    pieces = []
    for hero_id, unlock, star, piece_count in hero_specs:
        row = deepcopy(template)
        row["hero_base_info"]["id"] = hero_id
        row["hero_base_info"]["star"] = star
        row["unlock"] = unlock
        if base_piece_value is not None:
            row["hero_base_info"]["piece"] = base_piece_value
        heroes.append(row)
        pieces.append({"id": hero_id, "num": piece_count})
    return {"hero_info_list": heroes, "piece_list": pieces, "archives": []}


def _projector_values(*, material_rows=None):
    return {17009: {"material_list": deepcopy(material_rows or [])}}


class _Plan:
    """Local RPC fixture using the production ledger projector and store."""

    def __init__(self, path: Path, codec: Codec, values: dict):
        self._codec = codec
        self._now_value = _NOW
        self._role_transactions_enabled = True
        self._content = {"starter": {"skin_id": 1}}
        self._values = deepcopy(values)
        self._seed = {
            "records": [
                {"command": command, "values": deepcopy(provider)}
                for command, provider in values.items()
            ]
        }
        self._base_balances = {}
        self._base_sources = {}
        for command, field in ((15009, "currency_list"), (17009, "material_list")):
            for row in values.get(command, {}).get(field, []):
                self._base_balances[row["id"]] = row["num"]
                self._base_sources[row["id"]] = command
        targets = h07_role_transactions.allowed_role_targets(values[14009])
        targets.update(h07_gear_rpc.allowed_targets(values))
        self._settings_store = h07_settings_store.SettingsStore(
            path,
            binding=_BINDING,
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=targets,
            allowed_role_item_ids=set(self._base_balances),
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )

    def _now(self):
        return self._now_value

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return None, [], dict(self._base_balances), dict(self._base_sources)

    def _role_projection(self, now, settings, balances, sources, *, values=None, **kwargs):
        projection_values = deepcopy(self._values) if values is None else values
        try:
            return h07_role_transactions.project_role_transactions(
                projection_values, settings, now, balances, sources, **kwargs,
            )
        except ValueError as error:
            raise InitializationError(str(error)) from None

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(f"unexpected setting kind: {kind}")
        transaction, revision = values
        try:
            self._settings_store.commit_role_transaction(
                transaction, expected_revision=revision,
            )
        except h07_settings_store.SettingsStoreError as error:
            raise InitializationError(error.code) from None


class _Harness:
    def __init__(self, path: Path, codec: Codec, values: dict):
        self.plan = _Plan(path, codec, values)
        self.connection = OwnAccountConnection(self.plan, _FakeBaseConnection(), "game")
        self.connection._state = "initialized"

    def request(self, index: int, server_index: int):
        body = self.plan._codec.encode("p14_pb.cs_14032", {})
        frame = ClientFrame(14032, index, server_index, body, 8)
        return frame, self.connection._handle_extension_rpc(frame)


def _rpc_values(*, piece_count: int = 17, with_locked_default: bool = True,
                material_rows=None):
    values = role_values()
    hero = values[14009]["hero_info_list"][0]
    hero["hero_base_info"]["id"] = 1095
    hero["hero_base_info"]["star"] = 600
    hero["unlock"] = 1
    owned = deepcopy(hero)
    heroes = [owned]
    pieces = [{"id": 1095, "num": piece_count}]
    if with_locked_default:
        locked = deepcopy(hero)
        locked["hero_base_info"]["id"] = 99999
        locked["hero_base_info"]["star"] = 0
        locked["unlock"] = 0
        heroes.append(locked)
        pieces.append({"id": 99999, "num": 73})
    values[14009]["hero_info_list"] = heroes
    values[14009]["piece_list"] = pieces
    values[17009] = {"material_list": deepcopy(material_rows or [
        {"id": 100, "num": 12},
        {"id": 12345, "num": 6, "time_valid": 1_900_000_000},
    ])}
    values[15009] = {"currency_list": []}
    return values


class HeroFragmentExchangeEvidenceTests(unittest.TestCase):
    def test_fragment_outputs_follow_bytecode_array_indices_not_constant_pool_order(self):
        from tools.research import current_client_static as static
        folder = ROOT / 'qa/h08-evidence-implementation-20261027/progression-remaining/assets-01'
        raw = (folder / 'GameSetting.lua.bytes').read_bytes()
        trace_raw = (folder / 'GameSetting.lua.traces.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), exchange.SOURCE_EVIDENCE_SHA256['GameSetting.lua.bytes'])
        self.assertEqual(hashlib.sha256(trace_raw).hexdigest(), exchange.SOURCE_EVIDENCE_SHA256['GameSetting.lua.traces.json'])
        prototype = static._parse_dump_with_nested('GameSetting.lua', raw, static.BytecodeLimits()).prototypes[0]
        instructions = json.loads(trace_raw)[0]['instructions']
        self.assertEqual(instructions[74]['literal'], 'fragment_break_num')
        recovered = []
        for load_pc, store_pc, index in ((67, 68, 1), (69, 70, 2), (71, 72, 3)):
            load, store = instructions[load_pc], instructions[store_pc]
            self.assertEqual((load['opcode'], store['opcode'], store['c']), ('TDUP', 'TSETB', index))
            self.assertEqual(load['a'], store['a'])
            table = prototype.gc_constants[-1 - load['d']]
            self.assertEqual(table.array[0], None)
            recovered.append(tuple(table.array[1:]))
        self.assertEqual(recovered, [(40901, 5), (40901, 5), (40902, 5)])
        self.assertEqual(tuple(recovered), exchange.FRAGMENT_BREAK_REWARDS)

    def test_frozen_static_mapping_and_all_inclusive_star_reserves_match_evidence(self):
        raw = _RULES_PATH.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), _RULES_SHA256)
        evidence = json.loads(raw.decode("utf-8"))
        policy = json.loads((_RULES_PATH.parent / "policy.json").read_text(encoding="utf-8"))
        self.assertEqual(policy["source_table_sha256"], _RULES_SHA256)
        self.assertEqual(policy["source_bundle_sha256"], evidence["bundle_sha256"])
        self.assertEqual(policy["rules"]["fragment_break_outputs_by_rare"], {
            "3": {"item_id": 40901, "count_per_piece": 5},
            "4": {"item_id": 40901, "count_per_piece": 5},
            "5": {"item_id": 40902, "count_per_piece": 5},
        })
        self.assertEqual(exchange.SOURCE_TABLE_SHA256, _RULES_SHA256)
        self.assertEqual(len(exchange.HERO_FRAGMENT_RULES), 122)
        expected = {}
        for row in evidence["hero_to_fragment"]:
            fragment = row["fragment"]
            expected[row["hero_id"]] = (
                row["hero_rare"], row["private"],
                None if fragment is None else fragment["item_id"],
                None if fragment is None else fragment["item_rare"],
            )
        self.assertEqual(exchange.HERO_FRAGMENT_RULES, expected)
        self.assertEqual(sum(row[1] == 0 and row[2] is not None for row in expected.values()), 84)
        self.assertEqual(sum(row[1] == 1 and row[2] is None for row in expected.values()), 38)
        self.assertEqual(exchange.FRAGMENT_BREAK_REWARDS, ((40901, 5), (40901, 5), (40902, 5)))
        self.assertEqual(exchange.SOURCE_BUNDLE_SHA256, evidence["bundle_sha256"])
        self.assertEqual(exchange.SOURCE_EVIDENCE_SHA256, {
            **{source["asset"] + ".bytes": source["sha256"] for source in evidence["sources"]},
            **{source["asset"] + ".traces.json": source["trace_sha256"]
               for source in evidence["sources"]},
        })
        expected_reserves = {
            int(stage): amount
            for stage, amount in evidence["retain_piece_cost_by_current_cfg_id_inclusive"].items()
        }
        self.assertEqual(
            {stage: exchange.reserve_for_star(stage) for stage in expected_reserves},
            expected_reserves,
        )
        self.assertEqual(exchange.reserve_for_star(402), 250)
        self.assertEqual(exchange.reserve_for_star(600), 0)
        self.assertEqual(
            exchange.RULES_DOCUMENT["star_reserve"]["retain_piece_cost_by_current_cfg_id_inclusive"],
            [[stage, expected_reserves[stage]] for stage in sorted(expected_reserves)],
        )

    def test_allowed_target_and_intent_are_fixed_and_strict(self):
        values = {
            14009: {"hero_info_list": [], "piece_list": []},
            17009: {"material_list": []},
        }
        targets = exchange.allowed_targets(values)
        self.assertEqual(targets["hero_fragment_exchange"], {1})
        self.assertEqual(targets["hero_fragment_unlock"], exchange.unlockable_heroes())
        self.assertIn(1012, targets["hero_fragment_unlock"])
        self.assertEqual(exchange.allowed_targets({14009: values[14009]}), {})
        self.assertEqual(exchange.make_transaction(14032, {}, _NOW), _transaction())
        self.assertIsNone(exchange.make_transaction(14032, {"items": []}, _NOW))
        for altered in (
            {**_transaction(), "target_id": True},
            {**_transaction(), "items": [1]},
            {**_transaction(), "untrusted_reward": 5},
            {**_transaction(), "timestamp": True},
        ):
            with self.assertRaises(ValueError):
                exchange.validate_intent(altered)

    def test_partial_star_keeps_all_future_upgrade_cost(self):
        own = _own_rows([(1095, 1, 402, 260)])
        values = _projector_values()
        balances, sources = {}, {}
        rewards = exchange.Projector(values).apply(
            _transaction(), own, values, balances, sources,
        )
        self.assertEqual(own["piece_list"], [{"id": 1095, "num": 250}])
        self.assertEqual(rewards, [{"id": 40902, "num": 50}])
        self.assertEqual(balances, {40902: 50})
        self.assertEqual(sources, {40902: 17009})

    def test_max_star_exchanges_every_piece_and_piece_list_is_authoritative(self):
        own = _own_rows([(1095, 1, 600, 17)], base_piece_value=999999)
        values = _projector_values()
        projector = exchange.Projector(values)
        trial, candidate, costs, refunds = projector.preview(_transaction(), own, values)
        self.assertEqual(own["piece_list"], [{"id": 1095, "num": 17}])
        self.assertEqual(candidate["piece_list"], [{"id": 1095, "num": 0}])
        self.assertEqual((costs, refunds), ({}, {40902: 85}))
        self.assertIsNone(trial._provider)
        self.assertEqual(projector.apply(_transaction(), own, values, {}, {}), [
            {"id": 40902, "num": 85},
        ])
        self.assertEqual(own["hero_info_list"][0]["hero_base_info"]["piece"], 999999)

    def test_locked_star_zero_and_exact_reserve_are_unspent(self):
        own = _own_rows([
            (1095, 1, 402, 250),
            (99999, 0, 0, 900),
            (1001, 0, 0, 500),
        ])
        values = _projector_values(material_rows=[
            {"id": 100, "num": 12, "time_valid": 1_900_000_000},
        ])
        balances, sources = {100: 12}, {100: 17009}
        before = deepcopy((own, values, balances, sources))
        rewards = exchange.Projector(values).apply(
            _transaction(), own, values, balances, sources,
        )
        self.assertEqual(rewards, [])
        self.assertEqual((own, values, balances, sources), before)

    def test_multiple_heroes_aggregate_by_output_currency_and_preserve_unrelated_timed_rows(self):
        own = _own_rows([
            (1095, 1, 600, 12),   # rare 5 -> 40902 x 5
            (1011, 1, 600, 7),    # rare 4 -> 40901 x 5
            (1084, 1, 600, 2),    # rare 3 -> 40901 x 5
            (99999, 0, 0, 33),
        ])
        timed_row = {"id": 12345, "num": 6, "time_valid": 1_900_000_000}
        values = _projector_values(material_rows=[timed_row])
        balances, sources = {}, {}
        rewards = exchange.Projector(values).apply(
            _transaction(), own, values, balances, sources,
        )
        self.assertEqual(rewards, [
            {"id": 40901, "num": 45},
            {"id": 40902, "num": 60},
        ])
        self.assertEqual(balances, {40901: 45, 40902: 60})
        self.assertEqual(sources, {40901: 17009, 40902: 17009})
        self.assertEqual(own["piece_list"][-1], {"id": 99999, "num": 33})
        self.assertEqual(values[17009]["material_list"], [timed_row])
        self.assertIsNot(values[17009]["material_list"][0], timed_row)

    def test_duplicate_invalid_and_unknown_unlocked_rows_fail_closed(self):
        values = _projector_values()
        valid = _own_rows([(1095, 1, 600, 17)])
        broken = []
        duplicate_hero = deepcopy(valid)
        duplicate_hero["hero_info_list"].append(deepcopy(duplicate_hero["hero_info_list"][0]))
        broken.append(duplicate_hero)
        duplicate_piece = deepcopy(valid)
        duplicate_piece["piece_list"].append(deepcopy(duplicate_piece["piece_list"][0]))
        broken.append(duplicate_piece)
        unknown_unlocked = _own_rows([(99999, 1, 600, 0)])
        broken.append(unknown_unlocked)
        malformed_piece = deepcopy(valid)
        malformed_piece["piece_list"][0]["num"] = True
        broken.append(malformed_piece)
        for invalid_unlock in (2, True):
            invalid_ownership = deepcopy(valid)
            invalid_ownership["hero_info_list"][0]["unlock"] = invalid_unlock
            broken.append(invalid_ownership)
        for own in broken:
            balances, sources = {}, {}
            before = deepcopy((own, balances, sources))
            with self.assertRaises(ValueError):
                exchange.Projector(values).apply(
                    _transaction(), own, values, balances, sources,
                )
            self.assertEqual((own, balances, sources), before)

    def test_wallet_conflict_mismatch_and_overflow_are_atomic(self):
        values = _projector_values()
        cases = [
            ({40902: 3}, {40902: 15009}, "source conflict"),
            ({40902: 3}, {}, "source map mismatch"),
            ({40902: _UINT32_MAX - 10}, {40902: 17009}, "overflow"),
        ]
        for balances, sources, _label in cases:
            own = _own_rows([(1095, 1, 600, 10)])
            before = deepcopy((own, balances, sources))
            with self.assertRaises(ValueError):
                exchange.Projector(values).apply(
                    _transaction(), own, values, balances, sources,
                )
            self.assertEqual((own, balances, sources), before)

    def test_nonpermanent_output_and_render_replay_contract_are_atomic(self):
        own = _own_rows([(1095, 1, 600, 3)])
        values = _projector_values(material_rows=[
            {"id": 40902, "num": 9, "time_valid": 123},
        ])
        balances, sources = {40902: 9}, {40902: 17009}
        before = deepcopy((own, values, balances, sources))
        with self.assertRaises(ValueError):
            exchange.Projector(values).apply(_transaction(), own, values, balances, sources)
        self.assertEqual((own, values, balances, sources), before)
        projector = exchange.Projector(values)
        detached = deepcopy(values)
        self.assertIs(projector.render_into(values), values)
        self.assertIs(projector.replay_into(values), values)
        self.assertEqual(values, detached)
        self.assertIsNone(projector._provider)


class HeroFragmentExchangeRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, temporary, values):
        harness = _Harness(Path(temporary) / "settings.json", self.codec, values)
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _decode(self, command, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def test_registered_custom_rpc_order_callbacks_and_no_repeat_write(self):
        self.assertIn(exchange, h07_gear_rpc.modules())
        self.assertIs(h07_gear_rpc.module_for_kind("hero_fragment_exchange"), exchange)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(Path(temporary.name), _rpc_values())
        first_request, first = harness.request(1, 0)
        self.assertEqual([frame.command for frame in first], [14019, 17023, 14033])
        self.assertEqual(self._decode(14019, first[0]), {"piece_list": [{"id": 1095, "num": 0}]})
        self.assertEqual(self._decode(17023, first[1]), {"normal_items": [{"id": 40902, "num": 85}]})
        self.assertEqual(self._decode(14033, first[-1]), {"result": 0})
        self.assertNotIn(14007, [frame.command for frame in first])
        self.assertNotIn(28007, [frame.command for frame in first])
        self.assertEqual(harness.connection.events[-1].code, "hero_fragments_exchanged")
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(committed["role_transactions"], [_transaction()])

        _second_request, second = harness.request(2, first[-1].server_index)
        self.assertEqual([frame.command for frame in second], [14033])
        self.assertEqual(self._decode(14033, second[-1]), {"result": 0})
        self.assertEqual(harness.connection.events[-1].code, "hero_fragment_exchange_empty")
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

        # Reopen a cold store and replay through the registered role projector.
        store_path = harness.plan._settings_store._path
        harness.plan._settings_store.close()
        reopened = _Harness(store_path, self.codec, _rpc_values())
        self.addCleanup(reopened.plan._settings_store.close)
        settings = reopened.plan._settings_store.snapshot()
        own, balances, sources, rewards = reopened.plan._role_projection(
            _NOW, settings, dict(reopened.plan._base_balances),
            dict(reopened.plan._base_sources),
        )
        self.assertEqual(own["piece_list"][0], {"id": 1095, "num": 0})
        self.assertEqual(balances[40902], 85)
        self.assertEqual(sources[40902], 17009)
        self.assertEqual(rewards, [[{"id": 40902, "num": 85}]])
        _reopen_request, empty = reopened.request(1, 0)
        self.assertEqual([frame.command for frame in empty], [14033])
        self.assertEqual(reopened.plan._settings_store.snapshot()["revision"], 1)

    def test_locked_default_star_and_unrelated_timed_material_succeed_unchanged(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _rpc_values()
        timed_before = deepcopy(values[17009]["material_list"][1])
        harness = self._harness(Path(temporary.name), values)
        _request, frames = harness.request(1, 0)
        self.assertEqual([frame.command for frame in frames], [14019, 17023, 14033])
        self.assertEqual(
            harness.plan._values[17009]["material_list"][1], timed_before,
        )
        self.assertEqual(harness.plan._values[14009]["piece_list"][1], {"id": 99999, "num": 73})
        self.assertEqual(harness.connection.events[-1].code, "hero_fragments_exchanged")

    def test_empty_exchange_returns_success_without_ledger_or_file_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _rpc_values(piece_count=0)
        harness = self._harness(Path(temporary.name), values)
        path = harness.plan._settings_store._path
        raw_before = path.read_bytes()
        settings_before = harness.plan._settings_store.snapshot()
        _request, frames = harness.request(1, 0)
        self.assertEqual([frame.command for frame in frames], [14033])
        self.assertEqual(self._decode(14033, frames[-1]), {"result": 0})
        self.assertEqual(harness.connection.events[-1].code, "hero_fragment_exchange_empty")
        self.assertEqual(harness.plan._settings_store.snapshot(), settings_before)
        self.assertEqual(path.read_bytes(), raw_before)

    def test_cas_rejection_has_no_notifications_or_persisted_change(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(Path(temporary.name), _rpc_values())
        path = harness.plan._settings_store._path
        raw_before = path.read_bytes()
        settings_before = harness.plan._settings_store.snapshot()
        with patch.object(
            harness.plan._settings_store,
            "commit_role_transaction",
            side_effect=h07_settings_store.SettingsStoreError("settings-store-role-revision-conflict"),
        ):
            _request, frames = harness.request(1, 0)
        self.assertEqual([frame.command for frame in frames], [14033])
        self.assertEqual(self._decode(14033, frames[-1]), {"result": 2})
        self.assertEqual(harness.connection.events[-1].code, "hero_fragment_exchange_rejected")
        self.assertEqual(harness.plan._settings_store.snapshot(), settings_before)
        self.assertEqual(path.read_bytes(), raw_before)
        self.assertEqual(harness.connection.state, "initialized")


if __name__ == "__main__":
    unittest.main()
