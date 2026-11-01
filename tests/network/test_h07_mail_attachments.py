from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_mail_attachments as mail
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame
from tools.research.current_config_tables import plain, read_constant_return


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_MAIL_ID = (1 << 48) + 123
_NOW = 1792506000
_REWARD_ROWS = [
    {"id": 20002, "number": 3},
    {"id": 1, "number": 7},
    {"id": 2, "number": 9},
    {"id": 47, "number": 1000},
    {"id": 40104, "number": 20},
    {"id": 40203, "number": 30},
    {"id": 40301, "number": 100},
    {"id": 40302, "number": 200},
    {"id": 40411, "number": 10},
    {"id": 40504, "number": 20},
    {"id": 40601, "number": 5},
    {"id": 40701, "number": 2},
    {"id": 40803, "number": 50},
    {"id": 41201, "number": 10},
]


class _Catalog:
    def __init__(self, *, attach_flag=1, date=_NOW - 100, timeout=_NOW + 100, rows=None):
        self.rows = deepcopy(rows) if rows is not None else {
            _MAIL_ID: {
                "id": _MAIL_ID,
                "attach_flag": attach_flag,
                "date": date,
                "timeout_timestamp": timeout,
                "attachment_list": deepcopy(_REWARD_ROWS),
            },
        }

    def attachment_claim_rule(self, mail_id):
        row = self.rows.get(mail_id)
        return None if row is None else deepcopy(row)

    @property
    def allowed_mail_ids(self):
        return set(self.rows)


def _values():
    return {
        10503: {"timestamp": _NOW},
        15009: {"currency_list": [
            {"id": 1, "num": 100, "time_valid": 0},
            {"id": 2, "num": 500, "time_valid": 0},
            {"id": 47, "num": 0, "time_valid": 0},
        ]},
        17009: {"material_list": [
            {"id": item_id, "num": 0}
            for item_id in (20002, 40104, 40203, 40301, 40302, 40411,
                            40504, 40601, 40701, 40803, 41201)
        ]},
    }


def _inventory():
    return {1: 100, 2: 500, 20002: 0}, {1: 15009, 2: 15009, 20002: 17009}


class _MemoryStore:
    def __init__(self, *, transactions=None):
        self.state = {"revision": 0, "role_transactions": deepcopy(transactions or [])}
        self.commit_count = 0
        self.fail_commit = False

    def snapshot(self):
        return deepcopy(self.state)

    def commit_role_transactions(self, transactions, *, expected_revision):
        if self.fail_commit or expected_revision != self.state["revision"]:
            raise SettingsStoreError("settings-store-role-revision-conflict")
        self.state["role_transactions"].extend(deepcopy(transactions))
        self.state["revision"] += 1
        self.commit_count += 1

    def commit_role_transaction(self, transaction, *, expected_revision):
        self.commit_role_transactions([transaction], expected_revision=expected_revision)


class _Plan:
    def __init__(self, codec, *, catalog=None, transactions=None):
        self._codec = codec
        self._navigation_catalog = catalog or _Catalog()
        self._role_transactions_enabled = True
        self._settings_store = _MemoryStore(transactions=transactions)
        self._now_value = _NOW
        self._seed_values = _values()
        self._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in self._seed_values.items()
        ]}

    def _now(self):
        return _NOW

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        balances, sources = _inventory()
        return None, [], balances, sources

    def _role_projection(self, now, settings, balances, sources):
        projector = mail.MailProjector(self._seed_values, self._navigation_catalog)
        out_balances, out_sources = dict(balances), dict(sources)
        row_rewards = []
        for transaction in settings.get("role_transactions", []):
            if transaction.get("kind") == "mail_attachment_claim":
                row_rewards.append(projector.apply(transaction, out_balances, out_sources))
            else:
                row_rewards.append([])
        return {}, out_balances, out_sources, row_rewards

    def _save_setting(self, kind, transaction, revision):
        if kind == "role_transaction":
            self._settings_store.commit_role_transaction(
                transaction, expected_revision=revision,
            )
            return
        if kind != "role_transactions":
            raise AssertionError(kind)
        self._settings_store.commit_role_transactions(
            transaction, expected_revision=revision,
        )


class _Connection:
    def __init__(self, plan, codec):
        self._plan = plan
        self._next_server_index = 1
        self._last_request_index = 0
        self._last_ack = 0
        self._highest_server_index = 0
        self._events = []

    def _decode_owned_rpc(self, frame, message, code, fields):
        request = self._plan._codec.decode(message, frame.body)
        if set(request) != fields:
            raise ValueError(code)
        return request

    def _reject(self, command, code):
        raise ValueError((command, code))

    @staticmethod
    def _server_frame(command, body, server_index, *, index):
        return SimpleNamespace(
            command=command, body=body, server_index=server_index, index=index,
        )


class H07MailAttachmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_rules_are_narrow_and_reward_validation_is_canonical(self):
        self.assertEqual(len(mail.RULES_SHA256), 64)
        self.assertEqual(mail.TRANSACTION_KINDS, frozenset({"mail_attachment_claim", "mail_delete"}))
        self.assertEqual(mail.allowed_mail_targets(_Catalog()), {_MAIL_ID})
        self.assertEqual(mail.validate_mail_rewards(_REWARD_ROWS), [
            {"id": 1, "num": 7}, {"id": 2, "num": 9}, {"id": 47, "num": 1000},
            {"id": 20002, "num": 3}, {"id": 40104, "num": 20},
            {"id": 40203, "num": 30}, {"id": 40301, "num": 100},
            {"id": 40302, "num": 200}, {"id": 40411, "num": 10},
            {"id": 40504, "num": 20}, {"id": 40601, "num": 5},
            {"id": 40701, "num": 2}, {"id": 40803, "num": 50},
            {"id": 41201, "num": 10},
        ])

    def test_supported_reward_providers_match_current_itemcfg_types(self):
        item_cfg_path = ROOT / "qa" / "h07" / "current-assets-20261016-d" / "ItemCfg.lua.bytes"
        raw = item_cfg_path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), mail._ITEM_CONFIG_SHA256)
        item_cfg = plain(read_constant_return("ItemCfg.lua", raw))
        self.assertEqual(mail._PROVIDER_BY_ITEM[1], 15009)
        self.assertEqual(mail._PROVIDER_BY_ITEM[2], 15009)
        self.assertEqual(mail._PROVIDER_BY_ITEM[47], 15009)
        for item_id in (30, 31, 32):
            self.assertEqual(item_cfg[str(item_id)]["type"], 1)
            self.assertEqual(mail._PROVIDER_BY_ITEM[item_id], 15009)
        self.assertEqual(item_cfg["33"]["type"], 1)
        self.assertEqual(mail._PROVIDER_BY_ITEM[33], 15009)
        for item_id, provider_id in mail._PROVIDER_BY_ITEM.items():
            item = item_cfg[str(item_id)]
            self.assertIn(item["type"], (1, 4, 5, 6, 10))
            self.assertEqual(provider_id, 15009 if item["type"] == 1 else 17009)
            self.assertFalse(item.get("time"))
        self.assertEqual(len(mail._PROVIDER_BY_ITEM), 623)

    def test_rpc_transfer_flower_currencies_use_currency_push_and_claim_once(self):
        flower_rows = [
            {"id": 30, "number": 7},
            {"id": 31, "number": 9},
            {"id": 32, "number": 11},
        ]
        catalog = _Catalog()
        catalog.rows[_MAIL_ID]["attachment_list"] = deepcopy(flower_rows)
        self.assertEqual(mail.allowed_mail_targets(catalog), {_MAIL_ID})

        plan = _Plan(self.codec, catalog=catalog)
        initial = {30: 400, 31: 500, 32: 600}
        seed_rows = [
            {"id": item_id, "num": amount, "time_valid": 0}
            for item_id, amount in initial.items()
        ]
        plan._seed_values[15009]["currency_list"].extend(deepcopy(seed_rows))
        seed_record = next(
            row for row in plan._seed["records"] if row["command"] == 15009
        )
        seed_record["values"]["currency_list"].extend(deepcopy(seed_rows))
        initial_sources = {item_id: 15009 for item_id in initial}
        plan._daily_sign_snapshot = lambda now, settings, include_role_transactions=False: (
            None, [], dict(initial), dict(initial_sources),
        )

        connection, frame = self._request(plan)
        frames = mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual([row.command for row in frames], [17023, 30005])
        self.assertEqual(self._decode(frames[0])["normal_items"], [
            {"id": 30, "num": 407}, {"id": 31, "num": 509},
            {"id": 32, "num": 611},
        ])
        self.assertEqual(self._decode(frames[1]), {
            "result": 0,
            "attachment_list": [
                {"id": 30, "num": 7}, {"id": 31, "num": 9},
                {"id": 32, "num": 11},
            ],
            "success_mail_ids": [_MAIL_ID],
        })
        self.assertEqual(plan._settings_store.commit_count, 1)

        _, duplicate_request = self._request(plan, index=2)
        duplicate_frames = mail.handle_mail_rpc(connection, duplicate_request, _NOW)
        self.assertEqual([row.command for row in duplicate_frames], [30005])
        self.assertEqual(self._decode(duplicate_frames[0]), {
            "result": 0, "success_mail_ids": [_MAIL_ID],
        })
        self.assertEqual(plan._settings_store.commit_count, 1)
        self.assertEqual(len(plan._settings_store.state["role_transactions"]), 1)

    def test_projector_updates_known_providers_and_is_idempotence_guarded(self):
        balances, sources = _inventory()
        projector = mail.MailProjector(_values(), _Catalog())
        rewards = projector.apply({
            "kind": "mail_attachment_claim", "target_id": _MAIL_ID,
            "items": [], "timestamp": _NOW,
        }, balances, sources)
        self.assertEqual(rewards, mail.validate_mail_rewards(_REWARD_ROWS))
        self.assertEqual(balances, {
            1: 107, 2: 509, 47: 1000, 20002: 3, 40104: 20, 40203: 30,
            40301: 100, 40302: 200, 40411: 10, 40504: 20, 40601: 5,
            40701: 2, 40803: 50, 41201: 10,
        })
        self.assertEqual(sources, {
            1: 15009, 2: 15009, 47: 15009, 20002: 17009, 40104: 17009,
            40203: 17009, 40301: 17009, 40302: 17009, 40411: 17009,
            40504: 17009, 40601: 17009, 40701: 17009, 40803: 17009,
            41201: 17009,
        })
        before = (deepcopy(balances), deepcopy(sources))
        with self.assertRaisesRegex(ValueError, "already-claimed"):
            projector.apply({
                "kind": "mail_attachment_claim", "target_id": _MAIL_ID,
                "items": [], "timestamp": _NOW,
            }, balances, sources)
        self.assertEqual((balances, sources), before)

    def test_unknown_duplicate_expired_and_overflow_fail_atomically(self):
        for bad_rows in (
            [{"id": 99999, "number": 1}],
            [{"id": 12, "number": 1}],
            [{"id": 1, "number": 1}, {"id": 1, "number": 2}],
        ):
            with self.subTest(bad_rows=bad_rows):
                catalog = _Catalog()
                catalog.rows[_MAIL_ID]["attachment_list"] = bad_rows
                with self.assertRaises(ValueError):
                    mail.validate_mail_rewards(bad_rows)
                self.assertEqual(mail.allowed_mail_targets(catalog), set())

        expired = _Catalog(timeout=_NOW)
        balances, sources = _inventory()
        before = (deepcopy(balances), deepcopy(sources))
        with self.assertRaisesRegex(ValueError, "source-expired"):
            mail.MailProjector(_values(), expired).apply({
                "kind": "mail_attachment_claim", "target_id": _MAIL_ID,
                "items": [], "timestamp": _NOW,
            }, balances, sources)
        self.assertEqual((balances, sources), before)

        balances, sources = _inventory()
        balances[2] = 0xFFFFFFFF - 8
        before = (deepcopy(balances), deepcopy(sources))
        with self.assertRaisesRegex(ValueError, "inventory-overflow"):
            mail.MailProjector(_values(), _Catalog()).apply({
                "kind": "mail_attachment_claim", "target_id": _MAIL_ID,
                "items": [], "timestamp": _NOW,
            }, balances, sources)
        self.assertEqual((balances, sources), before)

    def _request(self, plan, mail_id=_MAIL_ID, *, codec=None, index=1):
        codec = codec or self.codec
        body = codec.encode("p30_pb.cs_30004", {"id": mail_id})
        return _Connection(plan, codec), ClientFrame(30004, index, 0, body, 8)

    def _decode(self, frame):
        if frame.command == 17023:
            return self.codec.decode("p17_pb.sc_17023", frame.body)
        return self.codec.decode("p30_pb.sc_30005", frame.body)

    def test_rpc_preencodes_inventory_then_commits_and_reopen_is_duplicate(self):
        plan = _Plan(self.codec)
        connection, frame = self._request(plan)
        frames = mail.handle_mail_rpc(connection, frame)
        self.assertEqual([row.command for row in frames], [17023, 30005])
        inventory = self._decode(frames[0])["normal_items"]
        self.assertEqual(inventory, [
            {"id": 1, "num": 107}, {"id": 2, "num": 509},
            {"id": 47, "num": 1000}, {"id": 20002, "num": 3},
            {"id": 40104, "num": 20}, {"id": 40203, "num": 30},
            {"id": 40301, "num": 100}, {"id": 40302, "num": 200},
            {"id": 40411, "num": 10}, {"id": 40504, "num": 20},
            {"id": 40601, "num": 5}, {"id": 40701, "num": 2},
            {"id": 40803, "num": 50}, {"id": 41201, "num": 10},
        ])
        response = self._decode(frames[1])
        self.assertEqual(response["result"], 0)
        self.assertEqual(response["success_mail_ids"], [_MAIL_ID])
        self.assertEqual(response["attachment_list"], [
            {"id": 1, "num": 7}, {"id": 2, "num": 9},
            {"id": 47, "num": 1000}, {"id": 20002, "num": 3},
            {"id": 40104, "num": 20}, {"id": 40203, "num": 30},
            {"id": 40301, "num": 100}, {"id": 40302, "num": 200},
            {"id": 40411, "num": 10}, {"id": 40504, "num": 20},
            {"id": 40601, "num": 5}, {"id": 40701, "num": 2},
            {"id": 40803, "num": 50}, {"id": 41201, "num": 10},
        ])
        transaction = plan._settings_store.state["role_transactions"][0]

        reopened = _Plan(self.codec, transactions=[transaction])
        connection, frame = self._request(reopened, index=2)
        repeat = mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual([row.command for row in repeat], [30005])
        self.assertEqual(self._decode(repeat[0]), {
            "result": 0, "success_mail_ids": [_MAIL_ID],
        })
        self.assertEqual(reopened._settings_store.commit_count, 0)

    def test_rpc_batch_claim_merges_rewards_and_second_batch_is_empty(self):
        second_id = _MAIL_ID + 1
        second_rows = [
            {"id": 1, "number": 5}, {"id": 47, "number": 50},
            {"id": 20002, "number": 2}, {"id": 40502, "number": 10},
            {"id": 40604, "number": 3}, {"id": 41201, "number": 2},
        ]
        catalog = _Catalog(rows={
            _MAIL_ID: {
                "id": _MAIL_ID, "attach_flag": 1, "date": _NOW - 50,
                "timeout_timestamp": _NOW + 50,
                "attachment_list": deepcopy(_REWARD_ROWS),
            },
            second_id: {
                "id": second_id, "attach_flag": 1, "date": _NOW - 40,
                "timeout_timestamp": _NOW + 60,
                "attachment_list": second_rows,
            },
        })
        plan = _Plan(self.codec, catalog=catalog)
        connection, frame = self._request(plan, 0)
        frames = mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual([row.command for row in frames], [17023, 30005])
        self.assertEqual(self._decode(frames[0])["normal_items"], [
            {"id": 1, "num": 112}, {"id": 2, "num": 509},
            {"id": 47, "num": 1050}, {"id": 20002, "num": 5},
            {"id": 40104, "num": 20}, {"id": 40203, "num": 30},
            {"id": 40301, "num": 100}, {"id": 40302, "num": 200},
            {"id": 40411, "num": 10}, {"id": 40502, "num": 10},
            {"id": 40504, "num": 20}, {"id": 40601, "num": 5},
            {"id": 40604, "num": 3}, {"id": 40701, "num": 2},
            {"id": 40803, "num": 50}, {"id": 41201, "num": 12},
        ])
        self.assertEqual(self._decode(frames[1]), {
            "result": 0,
            "attachment_list": [
                {"id": 1, "num": 12}, {"id": 2, "num": 9},
                {"id": 47, "num": 1050}, {"id": 20002, "num": 5},
                {"id": 40104, "num": 20}, {"id": 40203, "num": 30},
                {"id": 40301, "num": 100}, {"id": 40302, "num": 200},
                {"id": 40411, "num": 10}, {"id": 40502, "num": 10},
                {"id": 40504, "num": 20}, {"id": 40601, "num": 5},
                {"id": 40604, "num": 3}, {"id": 40701, "num": 2},
                {"id": 40803, "num": 50}, {"id": 41201, "num": 12},
            ],
            "success_mail_ids": [_MAIL_ID, second_id],
        })
        self.assertEqual(plan._settings_store.state["role_transactions"], [
            {"kind": "mail_attachment_claim", "target_id": _MAIL_ID,
             "items": [], "timestamp": _NOW},
            {"kind": "mail_attachment_claim", "target_id": second_id,
             "items": [], "timestamp": _NOW},
        ])
        self.assertEqual(plan._settings_store.commit_count, 1)

        connection, frame = self._request(plan, 0, index=2)
        repeat = mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual([row.command for row in repeat], [30005])
        self.assertEqual(self._decode(repeat[0]), {"result": 0})
        self.assertEqual(plan._settings_store.commit_count, 1)

    def test_rpc_batch_skips_expired_mail_and_empty_batch_does_not_write(self):
        expired_id = _MAIL_ID + 1
        catalog = _Catalog(rows={
            _MAIL_ID: {
                "id": _MAIL_ID, "attach_flag": 1, "date": _NOW - 50,
                "timeout_timestamp": _NOW + 50,
                "attachment_list": deepcopy(_REWARD_ROWS),
            },
            expired_id: {
                "id": expired_id, "attach_flag": 1, "date": _NOW - 100,
                "timeout_timestamp": _NOW,
                "attachment_list": [{"id": 1, "number": 999}],
            },
        })
        plan = _Plan(self.codec, catalog=catalog)
        connection, frame = self._request(plan, 0)
        frames = mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual(self._decode(frames[-1])["success_mail_ids"], [_MAIL_ID])
        self.assertEqual(len(plan._settings_store.state["role_transactions"]), 1)

        connection, frame = self._request(plan, 0, index=2)
        frames = mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual(self._decode(frames[-1]), {"result": 0})
        self.assertEqual(plan._settings_store.commit_count, 1)

    def test_rpc_batch_overflow_rejects_the_entire_claim(self):
        second_id = _MAIL_ID + 1
        catalog = _Catalog(rows={
            _MAIL_ID: {
                "id": _MAIL_ID, "attach_flag": 1, "date": _NOW - 50,
                "timeout_timestamp": _NOW + 50,
                "attachment_list": [{"id": 1, "number": 3_000_000_000}],
            },
            second_id: {
                "id": second_id, "attach_flag": 1, "date": _NOW - 40,
                "timeout_timestamp": _NOW + 60,
                "attachment_list": [{"id": 1, "number": 1_300_000_000}],
            },
        })
        plan = _Plan(self.codec, catalog=catalog)
        plan._daily_sign_snapshot = lambda now, settings, include_role_transactions=False: (
            None, [], {1: 0}, {1: 15009},
        )
        connection, frame = self._request(plan, 0)
        frames = mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual([row.command for row in frames], [30005])
        self.assertEqual(self._decode(frames[0])["result"], 2)
        self.assertEqual(plan._settings_store.state["role_transactions"], [])
        self.assertEqual(plan._settings_store.commit_count, 0)

    def test_rpc_unknown_expired_and_originally_claimed_return_no_award(self):
        cases = (
            (_Plan(self.codec), _MAIL_ID + 1, _NOW, 2),
            (_Plan(self.codec, catalog=_Catalog(timeout=_NOW)), _MAIL_ID, _NOW, 2),
            (_Plan(self.codec, catalog=_Catalog(attach_flag=2)), _MAIL_ID, _NOW, 0),
        )
        for plan, mail_id, now, expected_result in cases:
            with self.subTest(mail_id=mail_id, now=now):
                connection, frame = self._request(plan, mail_id)
                frames = mail.handle_mail_rpc(connection, frame, now)
                self.assertEqual([row.command for row in frames], [30005])
                reply = self._decode(frames[0])
                self.assertEqual(reply["result"], expected_result)
                self.assertEqual(plan._settings_store.commit_count, 0)

    def test_rpc_encode_or_cas_failure_does_not_commit_or_award(self):
        class FailingCodec(Codec):
            def encode(self, message, values):
                if message == "p30_pb.sc_30005":
                    raise CodecError("fixture-encode-failure")
                return super().encode(message, values)

        failing_codec = FailingCodec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        plan = _Plan(failing_codec)
        connection, frame = self._request(plan, codec=failing_codec)
        with self.assertRaisesRegex(ValueError, "mail-attachment-response-invalid"):
            mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual(plan._settings_store.commit_count, 0)
        self.assertEqual(plan._settings_store.state["role_transactions"], [])

        plan = _Plan(self.codec)
        plan._settings_store.fail_commit = True
        connection, frame = self._request(plan, 0)
        frames = mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual([row.command for row in frames], [30005])
        self.assertEqual(self._decode(frames[0])["result"], 2)
        self.assertEqual(plan._settings_store.state["role_transactions"], [])

        class FailingInventoryCodec(Codec):
            def encode(self, message, values):
                if message == "p17_pb.sc_17023":
                    raise CodecError("fixture-inventory-encode-failure")
                return super().encode(message, values)

        inventory_codec = FailingInventoryCodec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        plan = _Plan(inventory_codec)
        connection, frame = self._request(plan, 0, codec=inventory_codec)
        frames = mail.handle_mail_rpc(connection, frame, _NOW)
        self.assertEqual([row.command for row in frames], [30005])
        self.assertEqual(self._decode(frames[0])["result"], 2)
        self.assertEqual(plan._settings_store.commit_count, 0)
        self.assertEqual(plan._settings_store.state["role_transactions"], [])

    def test_v2_catalog_real_plan_and_settings_store_claim(self):
        network_tests = str(ROOT / "tests" / "network")
        if network_tests not in sys.path:
            sys.path.insert(0, network_tests)
        import test_h07_continuous_rewards_rpc as continuous_fixtures
        import test_h07_navigation as navigation_fixtures
        import test_h07_progression as progression_fixtures
        from v5_server.business.h07_account_snapshot import OwnAccountConnection
        from v5_server.business.h07_continuous_rewards import (
            OFFICIAL_REWARD_CAPTURE_SHA256, SEVEN_DAY_ACTIVITY_ASSET_SHA256,
        )
        from v5_server.business.h07_role_transactions import RULES_SHA256 as ROLE_RULES_SHA256

        harness = continuous_fixtures.H07ContinuousRewardsRpcTests("runTest")
        harness.setUp()
        self.addCleanup(harness.doCleanups)
        base = harness.base
        base.now[0] = _NOW
        base.plan.close()

        # Add only inert, synthetic inventory rows needed by this claim test.
        values = {row["command"]: row["values"] for row in base.fixture.seed["records"]}
        currencies = values[15009]["currency_list"]
        for item_id, amount in ((1, 100), (2, 500), (47, 1000)):
            existing = next((row for row in currencies if row["id"] == item_id), None)
            if existing is None:
                currencies.append({"id": item_id, "num": amount, "time_valid": 0})
            else:
                existing.update(num=amount, time_valid=0)
        materials = values[17009]["material_list"]
        if not any(row["id"] == 20002 for row in materials):
            materials.append({"id": 20002, "num": 0})

        base.fixture.plan = base.fixture.make_plan(
            seed=base.fixture.seed, plan=base.fixture.plan_value,
        )
        binding = base.fixture.plan._settings_binding
        nav_value = navigation_fixtures._catalog_value(
            base.codec,
            session_sha256=binding["session_config_sha256"],
            seed_sha256=binding["seed_sha256"],
        )
        nav_value["format_version"] = 2
        fixture_mails = []
        second_rows = [
            {"id": 1, "number": 5}, {"id": 47, "number": 50},
            {"id": 20002, "number": 2}, {"id": 40502, "number": 10},
            {"id": 40604, "number": 3}, {"id": 41201, "number": 2},
        ]
        for ordinal, mail_id, reward_rows in (
            (10, _MAIL_ID, _REWARD_ROWS),
            (11, _MAIL_ID + 1, second_rows),
        ):
            summary = navigation_fixtures._mail_item(base.codec, mail_id, 1, ordinal)
            summary.update({
                "attach_flag": 1,
                "date": _NOW - 100,
                "timeout_timestamp": 0 if mail_id == _MAIL_ID else _NOW + 100,
                "attachment_list": deepcopy(reward_rows),
            })
            detail = navigation_fixtures._mail_detail(mail_id, ordinal)
            detail["attachment_list"] = deepcopy(reward_rows)
            fixture = json.dumps(
                {"summary": summary, "detail": detail},
                sort_keys=True, separators=(",", ":"), ensure_ascii=True,
            ).encode("ascii")
            fixture_mails.append({
                "source": "local-test-fixture",
                "fixture_sha256": hashlib.sha256(fixture).hexdigest(),
                "summary": summary,
                "detail": detail,
            })
        nav_value["additional_mails"] = fixture_mails
        nav_raw = navigation_fixtures._json_bytes(nav_value)
        base.fixture.plan.configure_navigation(nav_raw, hashlib.sha256(nav_raw).hexdigest())
        source_catalog = base.fixture.plan._navigation_catalog
        self.assertEqual(
            source_catalog.attachment_claim_rule(_MAIL_ID)["timeout_timestamp"], 0
        )
        before_list = base.codec.decode(
            "p30_pb.sc_30003",
            base.codec.encode(
                "p30_pb.sc_30003",
                source_catalog.render_inbox({"mail_reads": [], "role_transactions": []}),
            ),
        )
        before_wire_mail = next(
            row for row in before_list["mail_list"] if row["id"] == _MAIL_ID
        )
        self.assertEqual(before_wire_mail["timeout_timestamp"], 0xFFFFFFFF)
        self.assertEqual(
            source_catalog.attachment_claim_rule(_MAIL_ID)["attachment_list"],
            _REWARD_ROWS,
        )

        progression = progression_fixtures.H07ProgressionTests("runTest")
        progression.setUpClass()
        progression.setUp()
        progression_value = deepcopy(progression.value)
        progression_value["session_config_sha256"] = binding["session_config_sha256"]
        progression_value["seed_sha256"] = binding["seed_sha256"]
        progression_raw = json.dumps(
            progression_value, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        base.fixture.plan.configure_progression(
            progression_raw, hashlib.sha256(progression_raw).hexdigest(),
        )

        config = json.loads(base.settings_config)
        config.update({
            "format_version": 7,
            "binding": binding,
            "navigation_catalog_sha256": base.fixture.plan._navigation_catalog.sha256,
            "progression_catalog_sha256": base.fixture.plan._progression_catalog.sha256,
            "seven_day_activity_asset_sha256": SEVEN_DAY_ACTIVITY_ASSET_SHA256,
            "reward_capture_sha256": OFFICIAL_REWARD_CAPTURE_SHA256,
            "role_gift_rules_sha256": ROLE_RULES_SHA256,
        })
        config["archive_text_policy"]["seed_sha256"] = binding["seed_sha256"]
        settings_dir = tempfile.TemporaryDirectory()
        self.addCleanup(settings_dir.cleanup)
        config["path"] = str(Path(settings_dir.name) / "mail-claims.json")
        config_raw = json.dumps(config, separators=(",", ":"), allow_nan=False).encode("utf-8")
        base.fixture.plan.configure_settings(config_raw)
        self.addCleanup(base.fixture.plan.close)

        initial_balances = {}
        for item_id, provider_id in mail._PROVIDER_BY_ITEM.items():
            provider = values[provider_id]
            field = "currency_list" if provider_id == 15009 else "material_list"
            match = next((row for row in provider[field] if row["id"] == item_id), None)
            if match is not None:
                initial_balances[item_id] = match["num"]
        expected_totals = {}
        for reward in (*_REWARD_ROWS, *second_rows):
            expected_totals[reward["id"]] = (
                expected_totals.get(reward["id"], 0) + reward["number"]
            )
        expected_attachment_list = [
            {"id": item_id, "num": expected_totals[item_id]}
            for item_id in sorted(expected_totals)
        ]
        expected_inventory_push = [
            {"id": item_id, "num": initial_balances.get(item_id, 0) + expected_totals[item_id]}
            for item_id in sorted(expected_totals)
        ]

        game, initial_frames = base._initialized_game()
        self.assertIsInstance(game, OwnAccountConnection)
        request = ClientFrame(
            30004, 1, initial_frames[-1].server_index,
            base.codec.encode("p30_pb.cs_30004", {"id": 0}), 8,
        )
        frames = game.handle(request)
        self.assertEqual([row.command for row in frames], [17023, 30005])
        self.assertEqual(self.codec.decode("p17_pb.sc_17023", frames[0].body), {
            "normal_items": expected_inventory_push,
        })
        reply = self.codec.decode("p30_pb.sc_30005", frames[1].body)
        self.assertEqual(reply["result"], 0)
        self.assertEqual(reply["success_mail_ids"], [_MAIL_ID, _MAIL_ID + 1])
        self.assertEqual(reply["attachment_list"], expected_attachment_list)
        state = base.fixture.plan._settings_store.snapshot()
        self.assertEqual(state["role_transactions"], [
            {"kind": "mail_attachment_claim", "target_id": _MAIL_ID,
             "items": [], "timestamp": _NOW},
            {"kind": "mail_attachment_claim", "target_id": _MAIL_ID + 1,
             "items": [], "timestamp": _NOW},
        ])
        self.assertEqual(state["revision"], 1)

        # Reopen the real settings store and replay its historical zero-timeout
        # claims through OwnAccountPlan. The wire projection must stay fixed and
        # replay must award each immutable source exactly once.
        base.fixture.plan.close()
        reopened_plan = base.fixture.make_plan(
            seed=base.fixture.seed, plan=base.fixture.plan_value,
        )
        base.fixture.plan = reopened_plan
        self.addCleanup(reopened_plan.close)
        reopened_plan.configure_navigation(nav_raw, hashlib.sha256(nav_raw).hexdigest())
        reopened_plan.configure_progression(
            progression_raw, hashlib.sha256(progression_raw).hexdigest(),
        )
        reopened_plan.configure_settings(config_raw)

        reopened_state = reopened_plan._settings_store.snapshot()
        self.assertEqual(reopened_state["role_transactions"], state["role_transactions"])
        self.assertEqual(reopened_state["revision"], state["revision"])
        _day, _days, replay_balances, replay_sources = reopened_plan._daily_sign_snapshot(
            _NOW, reopened_state, include_role_transactions=False,
        )
        _own, replayed, _replayed_sources, replay_rewards = reopened_plan._role_projection(
            _NOW, reopened_state, replay_balances, replay_sources,
        )
        self.assertEqual(replay_rewards[-2:], [
            mail.validate_mail_rewards(_REWARD_ROWS),
            mail.validate_mail_rewards(second_rows),
        ])
        for item_id, amount in expected_totals.items():
            self.assertEqual(replayed[item_id], replay_balances.get(item_id, 0) + amount)

        after_list = reopened_plan._navigation_catalog.render_inbox(reopened_state)
        after_mail = next(
            row for row in after_list["mail_list"] if row["id"] == _MAIL_ID
        )
        self.assertEqual(after_mail["timeout_timestamp"], 0xFFFFFFFF)
        self.assertEqual(after_mail["attach_flag"], 2)
        self.assertEqual(
            reopened_plan._navigation_catalog.attachment_claim_rule(_MAIL_ID)[
                "timeout_timestamp"
            ],
            0,
        )

        reopened_game, reopened_frames = base._initialized_game()
        duplicate_request = ClientFrame(
            30004, 1, reopened_frames[-1].server_index,
            base.codec.encode("p30_pb.cs_30004", {"id": 0}), 8,
        )
        duplicate_frames = reopened_game.handle(duplicate_request)
        self.assertEqual([row.command for row in duplicate_frames], [30005])
        self.assertEqual(
            self.codec.decode("p30_pb.sc_30005", duplicate_frames[0].body),
            {"result": 0},
        )
        self.assertEqual(reopened_plan._settings_store.snapshot(), reopened_state)


if __name__ == "__main__":
    unittest.main()
