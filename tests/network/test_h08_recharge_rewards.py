from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(NETWORK_TESTS) not in sys.path:
    sys.path.insert(0, str(NETWORK_TESTS))

from v5_server.business import h08_item_grants
from v5_server.business import h08_recharge_rewards as recharge
from v5_server.business import h08_recharge_rewards_rules as rules
from v5_server.tools.static_protocol.bytecode import KNum, KTable, parse_dump
from v5_server.network.codec import Codec


NOW = 1_798_000_000
ASSETS = ROOT / "qa" / "h08-offline-completion-20261028" / "economy" / "bundle-history-assets"
CLIENT_ASSETS = ROOT / "qa" / "h08-contract-exhaustion-20261029" / "economy-claims" / "client-ui-assets"
SCHEMA = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


def _values(*, total_num: int = 0, total_version: int = 2,
            total_received: list[int] | None = None, time_num: int = 0,
            time_version: int = 2, time_received: list[int] | None = None) -> dict:
    return {
        34007: {
            "total_recharge_num": total_num,
            "receive_total_recharge_list": [] if total_received is None else list(total_received),
            "total_recharge_version": total_version,
            "time_limit_recharge_num": time_num,
            "now_time_limit_version": time_version,
            "receive_time_limit_recharge_list": [] if time_received is None else list(time_received),
            "provider_meta": {"keep": "metadata"},
        },
        15009: {"currency_list": []},
        17009: {"material_list": []},
        32009: {
            "icon_list": [], "icon_frame_list": [], "all_sticker_list": [],
            "all_background_list": [], "poster_background_list": [],
            "tag_info_list": [], "information_background_list": [],
            "all_foreground_list": [], "chat_bubble_list": [],
            "profile_meta": {"keep": True},
        },
    }


def _own() -> dict:
    return {"hero_info_list": [], "piece_list": [], "proposal_list": [],
            "archives": [], "favorites": []}


def _wallet() -> tuple[dict[int, int], dict[int, int]]:
    return {}, {}


def _decode_constant(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "strict")
    if isinstance(value, KNum):
        return value.value
    if isinstance(value, KTable):
        result = {}
        for index, item in enumerate(value.array):
            if item is not None:
                result[index] = _decode_constant(item)
        for key, item in value.hash_entries:
            result[_decode_constant(key)] = _decode_constant(item)
        return result
    return value


def _decode_config(name: str) -> dict[int, tuple[int, int, tuple[tuple[int, int], ...]]]:
    byte_path = ASSETS / f"{name}.lua.bytes"
    trace_path = ASSETS / f"{name}.lua.traces.json"
    dump = parse_dump(byte_path.read_bytes(), name)
    instructions = json.loads(trace_path.read_text(encoding="utf-8"))[0]["instructions"]
    proto = dump.prototypes[0]
    registers = {}
    for instruction in instructions:
        op = instruction["opcode"]
        a, b, c, d = (instruction[key] for key in ("a", "b", "c", "d"))
        if op == "TDUP":
            registers[a] = _decode_constant(proto.gc_constants[len(proto.gc_constants) - 1 - d])
        elif op == "TNEW":
            registers[a] = {}
        elif op in ("KSHORT", "KNUM"):
            registers[a] = instruction["number"]
        elif op == "KPRI":
            registers[a] = {0: None, 1: False, 2: True}[c]
        elif op == "TSETB":
            registers[b][c] = registers[a]
        elif op == "TSETS":
            registers[b][instruction["literal"]] = registers[a]
        elif op == "TSETV":
            registers[b][registers[c]] = registers[a]
    rows = {key: value for key, value in registers[0].items() if type(key) is int}
    decoded = {}
    for reward_id, row in rows.items():
        rewards = tuple((item[1], item[2]) for _, item in sorted(row["reward"].items()))
        decoded[reward_id] = (row["version"], row["num"], rewards)
    return decoded


class RechargeRewardTests(unittest.TestCase):
    def test_source_hashes_wire_contract_and_static_config_rows_are_exact(self):
        self.assertEqual(hashlib.sha256((ASSETS / "PayAction.lua.bytes").read_bytes()).hexdigest(),
                         rules.PAY_ACTION_SHA256)
        self.assertEqual(hashlib.sha256((ASSETS / "RechargeData.lua.bytes").read_bytes()).hexdigest(),
                         rules.RECHARGE_DATA_SHA256)
        self.assertEqual(hashlib.sha256((ASSETS / "TotalRechargeCfg.lua.bytes").read_bytes()).hexdigest(),
                         rules.TOTAL_RECHARGE_CFG_SHA256)
        self.assertEqual(hashlib.sha256((ASSETS / "VersionRechargeCfg.lua.bytes").read_bytes()).hexdigest(),
                         rules.VERSION_RECHARGE_CFG_SHA256)
        self.assertEqual(hashlib.sha256(SCHEMA.read_bytes()).hexdigest(), rules.SCHEMA_SHA256)
        self.assertEqual(hashlib.sha256((ASSETS / "PayAction.lua.traces.json").read_bytes()).hexdigest(),
                         rules.PAY_ACTION_TRACE_SHA256)
        self.assertEqual(hashlib.sha256((ASSETS / "RechargeData.lua.traces.json").read_bytes()).hexdigest(),
                         rules.RECHARGE_DATA_TRACE_SHA256)
        for asset, byte_hash, trace_hash in (
            ("RechargeTotalRechargeView", rules.TOTAL_RECHARGE_VIEW_SHA256,
             rules.TOTAL_RECHARGE_VIEW_TRACE_SHA256),
            ("RechargeAppendPopView", rules.RECHARGE_APPEND_POP_SHA256,
             rules.RECHARGE_APPEND_POP_TRACE_SHA256),
        ):
            self.assertEqual(hashlib.sha256((CLIENT_ASSETS / f"{asset}.lua.bytes").read_bytes()).hexdigest(),
                             byte_hash)
            self.assertEqual(hashlib.sha256((CLIENT_ASSETS / f"{asset}.lua.traces.json").read_bytes()).hexdigest(),
                             trace_hash)
        for asset, expected in (("TotalRechargeCfg", rules.TOTAL_RECHARGE_CFG_TRACE_SHA256),
                                ("VersionRechargeCfg", rules.VERSION_RECHARGE_CFG_TRACE_SHA256)):
            self.assertEqual(hashlib.sha256((ASSETS / f"{asset}.lua.traces.json").read_bytes()).hexdigest(),
                             expected)
        self.assertEqual(_decode_config("TotalRechargeCfg"), rules.TOTAL_RECHARGE_ROWS)
        self.assertEqual(_decode_config("VersionRechargeCfg"), rules.VERSION_RECHARGE_ROWS)
        self.assertEqual(len(rules.TOTAL_RECHARGE_ROWS), 25)
        self.assertEqual(len(rules.VERSION_RECHARGE_ROWS), 12)
        self.assertFalse(set(rules.TOTAL_IDS_BY_VERSION[1]) & set(rules.TOTAL_IDS_BY_VERSION[2]))
        self.assertFalse(set(rules.VERSION_IDS_BY_VERSION[1]) & set(rules.VERSION_IDS_BY_VERSION[2]))
        self.assertEqual(recharge.RPC_SPECS[34012][3:], ({"id_list"}, {"id_list"}))
        self.assertEqual(recharge.RPC_SPECS[34118][3:], ({"id_list"}, {"id_list"}))
        self.assertEqual(recharge.DEPENDENCY_PROVIDER_COMMANDS, (15009, 17009, 32009))
        self.assertEqual(recharge.EXTRA_PROVIDER_COMMANDS, (32009,))
        self.assertTrue(recharge.USE_ITEM_GRANT_NOTIFICATIONS)

    def test_client_wire_fields_append_predicate_and_request_id_bookkeeping(self):
        pay = json.loads((ASSETS / "PayAction.lua.traces.json").read_text(encoding="utf-8"))
        total_request = pay[22]["instructions"]
        self.assertTrue(any(row["opcode"] == "KNUM" and row.get("number") == 34012
                            for row in total_request))
        # isAppend is stored on the local receiver (register 2); the request
        # table itself is the TDUP in register 6 and gets only id_list.
        local_append_store = [row for row in total_request
                              if row["opcode"] == "TSETS" and row.get("literal") == "isAppend"]
        self.assertEqual(len(local_append_store), 1)
        self.assertEqual(local_append_store[0]["b"], 2)
        wire_fields = [row.get("literal") for row in total_request
                       if row["opcode"] == "TSETS" and row.get("b") == 6]
        self.assertEqual(wire_fields, ["id_list"])
        self.assertTrue(any(row["opcode"] == "KNUM" and row.get("number") == 34118
                            for row in pay[24]["instructions"]))
        total_callback = pay[23]["instructions"]
        self.assertIn("MarkBonusGet", [row.get("literal") for row in total_callback])
        self.assertIn("reward_list", [row.get("literal") for row in total_callback])
        self.assertNotIn("receive_total_recharge_list",
                         [row.get("literal") for row in total_callback])

        data = json.loads((ASSETS / "RechargeData.lua.traces.json").read_text(encoding="utf-8"))
        mark = data[10]["instructions"]
        self.assertIn("receiveTotalRechargeList", [row.get("literal") for row in mark])
        self.assertTrue(any(row["opcode"] == "CALL" for row in mark))

        view = json.loads((CLIENT_ASSETS / "RechargeTotalRechargeView.lua.traces.json")
                          .read_text(encoding="utf-8"))[13]["instructions"]
        by_pc = {row["pc"]: row for row in view}
        self.assertEqual(by_pc[36]["opcode"], "ISNEV")
        self.assertEqual(by_pc[37]["opcode"], "JMP")
        # LuaJIT tests skip the following JMP when values are equal. The empty
        # append-list guard below independently fixes the polarity: equal zero
        # skips the JMP to the popup and reaches RET0.
        self.assertEqual(by_pc[54]["opcode"], "ISNEN")
        self.assertEqual(by_pc[55]["opcode"], "JMP")
        self.assertEqual(by_pc[56]["opcode"], "RET0")
        self.assertEqual(by_pc[57].get("literal"), "JumpTools")
        jump_target = 37 + 1 + (by_pc[37]["d"] - 0x8000)
        self.assertEqual(jump_target, 51)
        self.assertEqual(by_pc[43].get("literal"), "reward")
        self.assertEqual(by_pc[62].get("literal"), "appendRewardIdList")

        append = json.loads((CLIENT_ASSETS / "RechargeAppendPopView.lua.traces.json")
                            .read_text(encoding="utf-8"))[6]["instructions"]
        self.assertIn("appendRewardIdList", [row.get("literal") for row in append])
        self.assertTrue(any(row["opcode"] == "KPRI" and row.get("c") == 2
                            for row in append))  # KPRI0=nil, 1=false, 2=true.

    def test_v2_total_batch_claim_returns_full_state_and_preserves_unowned_metadata(self):
        values = _values(total_num=500, total_version=2)
        request = {"id_list": [11, 12, 13, 14, 15]}
        transaction = recharge.make_transaction_from_seed(34012, request, NOW, values)
        self.assertEqual(transaction["kind"], "total_recharge_claim")
        self.assertEqual(recharge.allowed_targets(values)["total_recharge_claim"],
                         set(rules.TOTAL_IDS_BY_VERSION[2]))
        projector = recharge.Projector(values)
        own = _own()
        balances, sources = _wallet()
        rewards = projector.apply(transaction, own, values, balances, sources)
        expected = [
            {"id": item_id, "num": amount}
            for reward_id in request["id_list"]
            for item_id, amount in rules.TOTAL_RECHARGE_ROWS[reward_id][2]
        ]
        self.assertEqual(rewards, expected)
        self.assertTrue(recharge.validate_response(34012, request, projector._response))
        self.assertEqual(projector._response["receive_total_recharge_list"], request["id_list"])
        self.assertEqual(projector._provider["total_recharge_version"], 2)
        self.assertEqual(projector._provider["provider_meta"], {"keep": "metadata"})
        self.assertEqual(set(balances), {5, 38, 30025, 40902})
        self.assertEqual(set(sources.values()), {15009, 17009})
        self.assertEqual(projector._provider_updates, {})
        self.assertEqual(projector._notifications, [])
        self.assertEqual(values[34007]["receive_total_recharge_list"], [])
        self.assertEqual(own, _own())

        rendered = {34007: {**values[34007], "outside_meta": "new"}}
        projector.render_into(rendered)
        self.assertEqual(rendered[34007]["receive_total_recharge_list"], request["id_list"])
        self.assertEqual(rendered[34007]["outside_meta"], "new")
        cold = recharge.Projector(rendered)
        self.assertIsNone(recharge.make_transaction_from_seed(34012, request, NOW + 1, rendered))
        with self.assertRaisesRegex(ValueError, "already-claimed"):
            cold.apply(transaction, own, rendered, balances, sources)

    def test_settings_store_rpc_replays_append_then_current_claim_and_rejects_repeats(self):
        from test_h07_gear_rpc import GearAtomicRpcTests

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        support = GearAtomicRpcTests("runTest")
        support.codec = Codec(SCHEMA.read_bytes(), rules.SCHEMA_SHA256)
        self.addCleanup(support.doCleanups)

        seed = _values(total_num=30, total_version=1, total_received=[1])
        extra = {command: deepcopy(seed[command]) for command in (34007, 15009, 17009, 32009)}
        extra[15009] = {"currency_list": [{"id": 2, "num": 10000}]}
        extra[17009] = {"material_list": [{"id": 41201, "num": 40}]}
        path = Path(temporary.name) / "recharge-settings.json"

        plan = support._plan(path, extra)
        connection = support._connection(plan)
        append_response, _append_frames = support._send(connection, 34012, {"id_list": [11]})
        self.assertEqual(append_response["result"], 0)
        self.assertEqual(append_response["receive_total_recharge_list"], [1, 11])
        self.assertEqual(append_response["reward_list"], [{"id": 38, "num": 1}])

        ordinary_response, _ordinary_frames = support._send(connection, 34012, {"id_list": [12]})
        self.assertEqual(ordinary_response["result"], 0)
        self.assertEqual(ordinary_response["receive_total_recharge_list"], [1, 11, 12])
        self.assertEqual(ordinary_response["reward_list"], [{"id": 30025, "num": 1}])
        committed = plan._settings_store.snapshot()
        committed_bytes = plan._settings_store._path.read_bytes()
        self.assertEqual([row["kind"] for row in committed["role_transactions"]],
                         ["total_recharge_append", "total_recharge_claim"])

        self.assertEqual(support._send(connection, 34012, {"id_list": [11]})[0]["result"], 2)
        self.assertEqual(support._send(connection, 34012, {"id_list": [12]})[0]["result"], 2)
        self.assertEqual(plan._settings_store.snapshot(), committed)
        self.assertEqual(plan._settings_store._path.read_bytes(), committed_bytes)
        plan._settings_store.close()

        reopened = support._plan(path, extra)
        settings = reopened._settings_store.snapshot()
        now = reopened._now()
        _day, _days, balances, sources = reopened._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        overlays = {}
        reopened._role_projection(
            now, settings, balances, sources, provider_overlays=overlays,
            provider_commands={34007},
        )
        self.assertEqual(overlays[34007]["total_recharge_version"], 2)
        self.assertEqual(overlays[34007]["receive_total_recharge_list"], [1, 11, 12])
        self.assertEqual(settings["role_transactions"], committed["role_transactions"])

        connection = support._connection(reopened)
        cold_append = support._send(connection, 34012, {"id_list": [11]})[0]
        cold_ordinary = support._send(connection, 34012, {"id_list": [12]})[0]
        self.assertEqual((cold_append["result"], cold_ordinary["result"]), (2, 2))
        self.assertEqual(reopened._settings_store.snapshot(), committed)
        self.assertEqual(reopened._settings_store._path.read_bytes(), committed_bytes)

    def test_settings_store_caps_exist_below_threshold_but_rpc_rejects_claim(self):
        from test_h07_gear_rpc import GearAtomicRpcTests

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        support = GearAtomicRpcTests("runTest")
        support.codec = Codec(SCHEMA.read_bytes(), rules.SCHEMA_SHA256)
        self.addCleanup(support.doCleanups)

        seed = _values(total_num=5, total_version=2)
        extra = {command: deepcopy(seed[command]) for command in (34007, 15009, 17009, 32009)}
        extra[15009] = {"currency_list": [{"id": 2, "num": 10000}]}
        extra[17009] = {"material_list": [{"id": 41201, "num": 40}]}
        plan = support._plan(Path(temporary.name) / "below-threshold.json", extra)
        cap = set(rules.TOTAL_IDS_BY_VERSION[2])
        self.assertEqual(plan._settings_store._allowed_role_targets["total_recharge_claim"], cap)
        self.assertEqual(plan._settings_store._allowed_role_targets["total_recharge_append"], cap)
        self.assertIn(11, recharge.allowed_targets({34007: seed[34007]})["total_recharge_claim"])

        connection = support._connection(plan)
        before = plan._settings_store.snapshot()
        before_bytes = plan._settings_store._path.read_bytes()
        response, _frames = support._send(connection, 34012, {"id_list": [11]})
        self.assertEqual(response["result"], 2)
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(plan._settings_store._path.read_bytes(), before_bytes)

    def test_v1_append_is_exact_threshold_migration_with_full_reward_and_cold_replay(self):
        values = _values(total_num=500, total_version=1, total_received=[1, 3, 4])
        request = {"id_list": [11, 13, 15]}
        transaction = recharge.make_transaction_from_seed(34012, request, NOW, values)
        self.assertEqual(transaction["kind"], "total_recharge_append")
        targets = recharge.allowed_targets(values)
        self.assertEqual(targets["total_recharge_append"], set(rules.TOTAL_IDS_BY_VERSION[2]))
        self.assertEqual(targets["total_recharge_claim"], set(rules.TOTAL_IDS_BY_VERSION[2]))
        projector = recharge.Projector(values)
        balances, sources = _wallet()
        rewards = projector.apply(transaction, _own(), values, balances, sources)
        expected = [
            {"id": item_id, "num": amount}
            for reward_id in request["id_list"]
            for item_id, amount in rules.TOTAL_RECHARGE_ROWS[reward_id][2]
        ]
        self.assertEqual(rewards, expected)
        self.assertEqual(projector._response["receive_total_recharge_list"], [1, 3, 4, 11, 13, 15])
        self.assertEqual(projector._provider["total_recharge_version"], 2)
        rendered = {34007: deepcopy(values[34007])}
        projector.render_into(rendered)
        cold = recharge.Projector(rendered)
        self.assertIsNone(recharge.make_transaction_from_seed(34012, request, NOW + 1, rendered))
        with self.assertRaisesRegex(ValueError, "already-claimed"):
            cold.apply(transaction, _own(), rendered, balances, sources)

    def test_stale_or_mixed_total_claims_are_rejected_before_any_write(self):
        invalid = [
            (_values(total_num=500, total_version=1), {"id_list": [11]}),
            (_values(total_num=500, total_version=1, total_received=[1, 3]),
             {"id_list": [11]}),
            (_values(total_num=500, total_version=1, total_received=[1, 3]),
             {"id_list": [11, 13, 15, 16]}),
            (_values(total_num=30000, total_version=1, total_received=[1, 11]),
             {"id_list": [11]}),
            (_values(total_num=500, total_version=2), {"id_list": [11, 11]}),
            (_values(total_num=500, total_version=2), {"id_list": [11, 1]}),
            (_values(total_num=5, total_version=2), {"id_list": [11]}),
        ]
        for values, request in invalid:
            with self.subTest(version=values[34007]["total_recharge_version"], request=request):
                self.assertIsNone(recharge.make_transaction_from_seed(34012, request, NOW, values))
        self.assertIsNone(recharge.make_transaction(34012, {"id_list": [11], "isAppend": True}, NOW))

        values = _values(total_num=5, total_version=2)
        tx = recharge.make_transaction(34012, {"id_list": [11]}, NOW)
        projector = recharge.Projector(values)
        own = _own()
        balances, sources = _wallet()
        before = deepcopy((values, own, balances, sources, projector._provider,
                           projector._response, projector._touched_fields))
        with self.assertRaisesRegex(ValueError, "qualification-insufficient"):
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual((values, own, balances, sources, projector._provider,
                          projector._response, projector._touched_fields), before)
        self.assertEqual(recharge.failure_response(34012, {}, 2), {
            "result": 2, "receive_total_recharge_list": [], "reward_list": [],
        })

    def test_time_limited_claim_uses_active_version_and_persists_all_ids(self):
        values = _values(time_num=500, time_version=2, time_received=[1, 2])
        request = {"id_list": [7, 8, 9, 10, 11]}
        transaction = recharge.make_transaction_from_seed(34118, request, NOW, values)
        self.assertEqual(transaction["kind"], "version_recharge_claim")
        self.assertEqual(recharge.allowed_targets(values)["version_recharge_claim"],
                         set(rules.VERSION_RECHARGE_ROWS))
        projector = recharge.Projector(values)
        balances, sources = _wallet()
        rewards = projector.apply(transaction, _own(), values, balances, sources)
        self.assertEqual(rewards, [
            {"id": item_id, "num": amount}
            for reward_id in request["id_list"]
            for item_id, amount in rules.VERSION_RECHARGE_ROWS[reward_id][2]
        ])
        self.assertEqual(projector._response["receive_time_limit_recharge_list"], [1, 2, 7, 8, 9, 10, 11])
        self.assertTrue(recharge.validate_response(34118, request, projector._response))
        self.assertEqual(projector._provider["now_time_limit_version"], 2)
        self.assertEqual(projector._provider["receive_total_recharge_list"], [])
        self.assertEqual(projector._provider_updates, {})

    def test_permanent_profile_rewards_use_existing_32009_grants_and_notification(self):
        values = _values(total_num=30000, total_version=2)
        request = {"id_list": [22, 24, 25]}
        transaction = recharge.make_transaction_from_seed(34012, request, NOW, values)
        projector = recharge.Projector(values)
        balances, sources = _wallet()
        projector.apply(transaction, _own(), values, balances, sources)
        profile = projector._provider_updates[32009]
        self.assertEqual(profile["profile_meta"], {"keep": True})
        self.assertEqual(profile["information_background_list"], [
            {"id": 8012, "lasted_time": 0, "obtain_time": NOW},
        ])
        self.assertEqual(profile["chat_bubble_list"], [
            {"id": 9101, "lasted_time": 0, "obtain_time": NOW},
        ])
        self.assertEqual({row["id"] for row in profile["icon_frame_list"]}, {2720})
        self.assertEqual({row["id"] for row in profile["icon_list"]}, {2200102})
        self.assertEqual(len(projector._notifications), 1)
        command, message, body = projector._notifications[0]
        self.assertEqual((command, message), (17023, "p17_pb.sc_17023"))
        self.assertEqual({row["id"] for row in body["normal_items"]}, {8012, 9101, 2720, 2200102})
        self.assertTrue(all(row["time_valid"] == 0 for row in body["normal_items"]))
        self.assertEqual(set(sources.values()), {17009})

        already_owned = deepcopy(values)
        already_owned[32009] = deepcopy(profile)
        already_owned[34007]["receive_total_recharge_list"] = list(request["id_list"])
        tx_owned = recharge.make_transaction_from_seed(34012, request, NOW, already_owned)
        # The same role ledger cannot replay a claimed request; test the grant
        # router's permanent-item guard independently of recharge claim state.
        grant = h08_item_grants.grant_rewards(
            _own(), already_owned,
            [{"id": item_id, "num": amount}
             for reward_id in request["id_list"]
             for item_id, amount in rules.TOTAL_RECHARGE_ROWS[reward_id][2]],
            NOW,
        )
        self.assertFalse(grant.provider_updates)
        self.assertFalse(grant.notifications)
        self.assertIsNone(tx_owned)

    def test_version_one_and_two_profile_reward_rows_are_supported(self):
        for version, reward_id, threshold in ((1, 6, 1000), (2, 12, 1000)):
            with self.subTest(version=version):
                values = _values(time_num=threshold, time_version=version)
                request = {"id_list": [reward_id]}
                transaction = recharge.make_transaction_from_seed(34118, request, NOW, values)
                projector = recharge.Projector(values)
                projector.apply(transaction, _own(), values, *_wallet())
                profile = projector._provider_updates[32009]
                self.assertEqual(len(profile["icon_frame_list"]), 1)
                self.assertEqual(len(profile["icon_list"]), 1)
                self.assertEqual(len(projector._notifications), 1)

    def test_every_current_total_and_both_version_tables_claimable_row_routes(self):
        for reward_id in rules.TOTAL_IDS_BY_VERSION[2]:
            with self.subTest(domain="total", reward_id=reward_id):
                values = _values(total_num=30000, total_version=2)
                request = {"id_list": [reward_id]}
                transaction = recharge.make_transaction_from_seed(34012, request, NOW, values)
                self.assertIsNotNone(transaction)
                projector = recharge.Projector(values)
                rewards = projector.apply(transaction, _own(), values, *_wallet())
                self.assertEqual(rewards, [
                    {"id": item_id, "num": amount}
                    for item_id, amount in rules.TOTAL_RECHARGE_ROWS[reward_id][2]
                ])
                self.assertTrue(recharge.validate_response(34012, request, projector._response))

        for version, ids in rules.VERSION_IDS_BY_VERSION.items():
            for reward_id in ids:
                with self.subTest(domain="version", version=version, reward_id=reward_id):
                    values = _values(time_num=1000, time_version=version)
                    request = {"id_list": [reward_id]}
                    transaction = recharge.make_transaction_from_seed(34118, request, NOW, values)
                    self.assertIsNotNone(transaction)
                    projector = recharge.Projector(values)
                    rewards = projector.apply(transaction, _own(), values, *_wallet())
                    self.assertEqual(rewards, [
                        {"id": item_id, "num": amount}
                        for item_id, amount in rules.VERSION_RECHARGE_ROWS[reward_id][2]
                    ])
                    self.assertTrue(recharge.validate_response(34118, request, projector._response))

    def test_cold_replay_overlay_preserves_unrelated_34007_and_32009_fields(self):
        values = _values(total_num=6, total_version=1, total_received=[1])
        del values[34007]["receive_time_limit_recharge_list"]
        request = {"id_list": [11]}
        transaction = recharge.make_transaction_from_seed(34012, request, NOW, values)
        projector = recharge.Projector(values)
        projector.apply(transaction, _own(), values, *_wallet())
        future_values = {34007: {**values[34007], "external_meta": "preserved"}}
        projector.replay_into(future_values)
        self.assertEqual(future_values[34007]["total_recharge_version"], 2)
        self.assertEqual(future_values[34007]["receive_total_recharge_list"], [1, 11])
        self.assertEqual(future_values[34007]["external_meta"], "preserved")
        self.assertNotIn("receive_time_limit_recharge_list", future_values[34007])
        self.assertEqual(values[34007]["total_recharge_version"], 1)

    def test_natural_seed_has_no_positive_claim_candidate(self):
        # Captured 34007 provider: total=618, version=2, all reached v2 rows
        # through threshold 500 already received; time-limited total=0/version=2.
        natural = _values(total_num=618, total_version=2,
                          total_received=[4, 3, 2, 1, 15, 13, 12, 11, 14],
                          time_num=0, time_version=2)
        targets = recharge.allowed_targets(natural)
        self.assertEqual(targets["total_recharge_claim"], set(rules.TOTAL_IDS_BY_VERSION[2]))
        self.assertEqual(targets["total_recharge_append"], set(rules.TOTAL_IDS_BY_VERSION[2]))
        self.assertEqual(targets["version_recharge_claim"], set(rules.VERSION_RECHARGE_ROWS))


if __name__ == "__main__":
    unittest.main()
