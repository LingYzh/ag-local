from copy import deepcopy
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_character_growth as growth
from v5_server.business import h07_character_growth_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import MAX_SERVER_INDEX
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_TIMESTAMP = 1_797_000_000


def _hero(hero_id, *, weapon_exp, breakthrough):
    return {
        "unlock": 1,
        "hero_base_info": {
            "id": hero_id,
            "weapon": {
                "exp": weapon_exp,
                "breakthrough": breakthrough,
                "servant_uid": 0,
            },
        },
    }


def _own(*heroes):
    return {"hero_info_list": list(heroes)}


def _values(*, user_level=60, currencies=None, materials=None):
    currencies = {2: 1_000_000} if currencies is None else dict(currencies)
    if materials is None:
        materials = {
            item_id: 100_000
            for item_id, provider in rules.ITEM_SOURCES.items()
            if provider == 17009
        }
    return {
        12009: {"user_level": user_level},
        15009: {"currency_list": [
            {"id": item_id, "num": amount, "time_valid": 0}
            for item_id, amount in sorted(currencies.items())
        ]},
        17009: {"material_list": [
            {"id": item_id, "num": amount}
            for item_id, amount in sorted(materials.items())
        ]},
    }


def _wallet(values):
    balances, sources = {}, {}
    for row in values[15009]["currency_list"]:
        balances[row["id"]] = row["num"]
        sources[row["id"]] = 15009
    for row in values[17009]["material_list"]:
        balances[row["id"]] = row["num"]
        sources[row["id"]] = 17009
    return balances, sources


def _transaction(hero_id, *, level, breakthrough_times, items, timestamp=_TIMESTAMP):
    return {
        "kind": "weapon_one_key",
        "target_id": hero_id,
        "items": deepcopy(items),
        "timestamp": timestamp,
        "level": level,
        "breakthrough_times": breakthrough_times,
    }


def _inventory_notification(changed, balances, sources, _values):
    return 17023, "p17_pb.sc_17023", {
        "normal_items": [
            {"id": item_id, "num": balances[item_id]}
            for item_id in sorted(changed)
            if sources[item_id] in (15009, 17009)
        ],
    }


class _MemorySettingsStore:
    def __init__(self):
        self.state = {"revision": 0, "role_transactions": []}
        self.encode_counts_at_commit = []

    def snapshot(self):
        return deepcopy(self.state)

    def commit_role_transaction(self, transaction, *, expected_revision):
        if expected_revision != self.state["revision"]:
            raise ValueError("revision-conflict")
        self.state["role_transactions"].append(deepcopy(transaction))
        self.state["revision"] += 1


class _Plan:
    def __init__(self, codec, values, own):
        self._codec = codec
        self._values = deepcopy(values)
        self._values[14009] = deepcopy(own)
        self._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in self._values.items()
        ]}
        self._now_value = _TIMESTAMP
        self._role_transactions_enabled = True
        self._settings_store = _MemorySettingsStore()
        self._base_balances, self._base_sources = _wallet(values)

    def _now(self):
        return self._now_value

    def _daily_sign_snapshot(self, _now, _settings, *, include_role_transactions=True):
        return None, [], dict(self._base_balances), dict(self._base_sources)

    def _role_projection(self, _now, settings, balances, sources):
        own = deepcopy(self._values[14009])
        projected_balances, projected_sources = dict(balances), dict(sources)
        row_rewards = []
        for transaction in settings.get("role_transactions", []):
            row_rewards.append(growth.apply_growth_transaction(
                transaction, own, self._values, projected_balances, projected_sources,
            ) if transaction.get("kind") in growth.TRANSACTION_KINDS else [])
        return own, projected_balances, projected_sources, row_rewards

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(kind)
        transaction, revision = values
        self._settings_store.commit_role_transaction(
            transaction, expected_revision=revision,
        )


class _Connection:
    def __init__(self, plan, codec):
        self._plan = plan
        self._codec = codec
        self._next_server_index = 1
        self._last_request_index = 0
        self._last_ack = 0
        self._highest_server_index = 0
        self._events = []

    def _validate_postauth_header(self, _frame, *, heartbeat):
        if heartbeat:
            raise AssertionError("growth RPC is not a heartbeat")

    def _reject(self, _command, code):
        raise ValueError(code)

    def _encode_owned_rpc_reply(self, frame, response_command, response_message, event_code,
                                *, setting=None, response_values=None, notifications=None):
        prepared = []
        server_index = self._next_server_index
        for offset, (command, message, values) in enumerate(notifications or []):
            prepared.append(SimpleNamespace(
                command=command,
                body=self._codec.encode(message, values),
                server_index=server_index + offset,
                index=0,
            ))
        ack = SimpleNamespace(
            command=response_command,
            body=self._codec.encode(response_message, response_values),
            server_index=server_index + len(prepared),
            index=frame.index,
        )
        if setting is not None:
            kind, values = setting
            self._plan._save_setting(kind, *values)
        self._next_server_index = ack.server_index + 1
        self._last_request_index = frame.index
        self._last_ack = frame.server_index
        self._highest_server_index = ack.server_index
        self._events.append(event_code)
        return (*prepared, ack)


class H07WeaponOneKeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _rpc(self, request, *, own=None, values=None):
        own = _own(_hero(1012, weapon_exp=4800, breakthrough=1)) if own is None else own
        values = _values() if values is None else values
        plan = _Plan(self.codec, values, own)
        frame = ClientFrame(46034, 1, 0, self.codec.encode("p46_pb.cs_46034", request), 8)
        connection = _Connection(plan, self.codec)
        isolated_role_transactions = SimpleNamespace(inventory_notification=_inventory_notification)
        with patch.dict(sys.modules, {
            "v5_server.business.h07_role_transactions": isolated_role_transactions,
        }):
            frames = growth.handle_growth_rpc(connection, frame)
        return plan, connection, frames

    def _decode(self, command, frame):
        if command == 17023:
            message = "p17_pb.sc_17023"
        elif command == 46035:
            message = "p46_pb.sc_46035"
        else:
            raise AssertionError(command)
        return self.codec.decode(message, frame.body)

    def test_sample_contract_rules_and_exact_growth_cost(self):
        self.assertEqual(len(growth.WEAPON_ONE_KEY_RULES_SHA256), 64)
        self.assertEqual(growth.WEAPON_ONE_KEY_RULE_METADATA["evidence"]["capture_sha256"],
                         rules.WEAPON_ONE_KEY_CAPTURE_SHA256)
        own = _own(
            _hero(1012, weapon_exp=4800, breakthrough=1),
            _hero(1156, weapon_exp=0, breakthrough=0),
        )
        tx = _transaction(1012, level=35, breakthrough_times=1,
                          items=[{"id": 40202, "num": 50}])
        self.assertTrue(growth.validate_intent_shape(tx))
        self.assertFalse(growth.validate_intent_shape(dict(tx, extra=1)))
        self.assertFalse(growth.validate_intent_shape(dict(tx, breakthrough_times=True)))
        self.assertFalse(growth.validate_intent_shape(dict(
            tx, items=[{"id": 40202, "num": 1}, {"id": 40202, "num": 1}],
        )))
        self.assertEqual(growth.allowed_growth_targets(own)["weapon_one_key"], {1012, 1156})

        values = _values(user_level=40)
        balances, sources = _wallet(values)
        before = deepcopy((own, balances, sources))
        preview_own, costs = growth.preview_growth_transaction(tx, own, values)
        self.assertEqual(costs, {2: 11500, 40202: 50, 40501: 25, 40502: 15})
        selected = preview_own["hero_info_list"][0]["hero_base_info"]["weapon"]
        untouched = preview_own["hero_info_list"][1]["hero_base_info"]["weapon"]
        self.assertEqual((selected["exp"], selected["breakthrough"]), (14800, 2))
        self.assertEqual((untouched["exp"], untouched["breakthrough"]), (0, 0))
        self.assertEqual((own, balances, sources), before)

        self.assertEqual(growth.apply_growth_transaction(tx, own, values, balances, sources), [])
        updated = own["hero_info_list"][0]["hero_base_info"]["weapon"]
        self.assertEqual((updated["exp"], updated["breakthrough"]), (14800, 2))
        self.assertEqual((balances[2], balances[40202], balances[40501], balances[40502]),
                         (988500, 99950, 99975, 99985))
        self.assertEqual((own["hero_info_list"][1]["hero_base_info"]["weapon"]["exp"],
                          own["hero_info_list"][1]["hero_base_info"]["weapon"]["breakthrough"]),
                         (0, 0))

    def test_multistage_breakthrough_and_zero_break_with_exp_refund(self):
        own = _own(_hero(1012, weapon_exp=0, breakthrough=0))
        values = _values(user_level=50)
        balances, sources = _wallet(values)
        multi = _transaction(
            1012, level=45, breakthrough_times=3,
            items=[{"id": 40202, "num": 4}, {"id": 40203, "num": 34}],
        )
        preview_own, costs = growth.preview_growth_transaction(multi, own, values)
        self.assertEqual(costs, {2: 39300, 40202: 4, 40203: 34,
                                 40501: 40, 40502: 40, 40503: 15})
        self.assertEqual((preview_own["hero_info_list"][0]["hero_base_info"]["weapon"]["exp"],
                          preview_own["hero_info_list"][0]["hero_base_info"]["weapon"]["breakthrough"]),
                         (34800, 3))
        growth.apply_growth_transaction(multi, own, values, balances, sources)
        self.assertEqual(balances[2], 960700)

        own = _own(_hero(1012, weapon_exp=4800, breakthrough=1))
        values = _values(user_level=1)
        balances, sources = _wallet(values)
        zero_break = _transaction(
            1012, level=22, breakthrough_times=0, items=[{"id": 40202, "num": 6}],
        )
        preview_own, costs = growth.preview_growth_transaction(zero_break, own, values)
        self.assertEqual(costs, {2: 1000, 40202: 6})
        self.assertEqual(preview_own["hero_info_list"][0]["hero_base_info"]["weapon"]["exp"], 5800)
        growth.apply_growth_transaction(zero_break, own, values, balances, sources)
        self.assertEqual((balances[2], balances[40202]), (999000, 99995))

    def test_invalid_break_count_materials_and_affordability_are_atomic(self):
        base_own = _own(_hero(1012, weapon_exp=4800, breakthrough=1))
        values = _values(user_level=40)
        cases = [
            (_transaction(1012, level=35, breakthrough_times=0,
                          items=[{"id": 40202, "num": 50}]), "breakthrough-times-mismatch"),
            (_transaction(1012, level=35, breakthrough_times=1,
                          items=[{"id": 40202, "num": 49}]), "exp-insufficient"),
            (_transaction(1012, level=35, breakthrough_times=1,
                          items=[{"id": 40202, "num": 50}]), "inventory-insufficient"),
        ]
        low_materials = _values(user_level=40, materials={
            **{item_id: 100_000 for item_id, source in rules.ITEM_SOURCES.items() if source == 17009},
            40502: 14,
        })
        for transaction, expected in cases:
            with self.subTest(expected=expected):
                own = deepcopy(base_own)
                use_values = low_materials if expected == "inventory-insufficient" else values
                balances, sources = _wallet(use_values)
                before = deepcopy((own, balances, sources))
                with self.assertRaisesRegex(ValueError, expected):
                    growth.apply_growth_transaction(transaction, own, use_values, balances, sources)
                self.assertEqual((own, balances, sources), before)

    def test_rpc_accepts_sample_wire_shape_and_replays_exact_target(self):
        request = {
            "hero_id": 1012,
            "material_list": [{"id": 40202, "num": 50}],
            "target_level": 35,
            "breakthrough_times": 1,
        }
        plan, _connection, frames = self._rpc(
            request,
            values=_values(user_level=40, currencies={2: 6_111_330}),
        )
        self.assertEqual([frame.command for frame in frames], [17023, 46035])
        notification = self._decode(17023, frames[0])
        self.assertEqual({row["id"]: row["num"] for row in notification["normal_items"]}[2],
                         6_099_830)
        self.assertEqual(self._decode(46035, frames[-1]), {"result": 0})
        saved = plan._settings_store.snapshot()["role_transactions"]
        self.assertEqual(saved, [_transaction(
            1012, level=35, breakthrough_times=1, items=[{"id": 40202, "num": 50}],
        )])
        replay_own, replay_balances, _sources, _rewards = plan._role_projection(
            plan._now(), plan._settings_store.snapshot(), *_wallet(plan._values),
        )
        weapon = replay_own["hero_info_list"][0]["hero_base_info"]["weapon"]
        self.assertEqual((weapon["exp"], weapon["breakthrough"]), (14800, 2))
        self.assertEqual(replay_balances[2], 6_099_830)
        self.assertEqual(replay_balances[40202], _wallet(plan._values)[0][40202] - 50)

    def test_rpc_rejects_nonempty_servant_list_duplicates_and_zero_items(self):
        common = {
            "hero_id": 1012,
            "material_list": [{"id": 40202, "num": 50}],
            "target_level": 35,
            "breakthrough_times": 1,
        }
        cases = [
            ({**common, "servant_list": [1290]}, "servant-list"),
            ({**common, "material_list": [
                {"id": 40202, "num": 25}, {"id": 40202, "num": 25},
            ]}, "duplicate"),
            ({**common, "material_list": []}, "empty"),
        ]
        for request, case in cases:
            with self.subTest(case=case):
                plan, _connection, frames = self._rpc(request, values=_values(user_level=40))
                self.assertEqual([frame.command for frame in frames], [46035])
                self.assertEqual(self._decode(46035, frames[0]), {"result": 2})
                self.assertEqual(plan._settings_store.snapshot(),
                                 {"revision": 0, "role_transactions": []})
                self.assertEqual(plan._settings_store.encode_counts_at_commit, [])


if __name__ == "__main__":
    unittest.main()
