"""Exercise 32058 against actual wallet, profile, login and SQLite receipt owners."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_vehicle_ball_sql import sql_fixture_namespace
from v5_server.business import h08_profile as profile
from v5_server.business.h07_account_snapshot import OwnAccountPlan
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.framing import ClientFrame


class StickerSuitSQLiteTests(TestCase):
    def test_foreground_set_currency_wire_limit_is_atomic(self):
        values = {32009: {"all_background_list": [4006], "all_foreground_list": [11001],
                          "all_sticker_list": [3044, 3045, 3046, 3047, 3048]}}
        actor = profile.Projector(values)
        tx = profile.make_transaction(32058, {"reward_id_list": [31001]}, 100)
        balances, sources = {1: 0x7fffffff - 24}, {1: 15009}
        old = deepcopy(vars(actor))
        with self.assertRaisesRegex(ValueError, "suit-currency"):
            actor.apply(tx, {}, values, balances, sources)
        self.assertEqual(vars(actor), old)
        self.assertEqual(balances[1], 0x7fffffff - 24)
        balances[1] -= 1
        self.assertEqual(actor.apply(tx, {}, values, balances, sources), [{"id": 1, "num": 25}])
        self.assertEqual(balances[1], 0x7fffffff)
        self.assertEqual(actor.render_into(deepcopy(values))[32009]["admitted_suit_reaward_list"], [31001])

    def test_batch_history_wallet_receipts_and_cold_retry(self):
        ns = sql_fixture_namespace()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        ns["OUT"] = Path(temp.name)
        auth = ns["auth"]
        self.addCleanup(setattr, auth, "NOW", auth.NOW)
        auth.NOW = ns["NOW"]
        path, _, inputs, config = ns["prepare"](True)
        sessions = ExitStack()
        self.addCleanup(sessions.close)
        configure = OwnAccountPlan.configure_settings

        def owned_fixture(plan, *args, **kwargs):
            # Model an imported collection. Suit 31001 lacks only its foreground.
            profile = {"all_background_list": [4004, 4006, 4007, 4008, 4009],
                       "all_sticker_list": [3038, 3039, 3040, 3041, 3042, 3044, 3045, 3046,
                                            3047, 3048, 3051, 3052, 3053, 3054, 3055, 3057,
                                            3058, 3059, 3060, 3061, 3063, 3064, 3065, 3066],
                       "all_foreground_list": [], "admitted_suit_reaward_list": [40301, 99999]}
            plan._provider_records = tuple(
                dict(r, values={**r["values"], **profile}) if r["command"] == 32009 else r
                for r in plan._provider_records)
            return configure(plan, *args, **kwargs)

        def login():
            sessions.close()
            with patch.object(OwnAccountPlan, "configure_settings", owned_fixture):
                plan, session = auth.make_plan(inputs, config, path / "save.sqlite3")
            sessions.callback(plan.close)
            game, _ = auth.authenticate(plan, session)
            sessions.callback(game.close)
            frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
            game.responses_sent(frames)
            packet, = [f for f in frames if f.command == 32009]
            return plan, game, plan._codec.decode("p32_pb.sc_32009", packet.body)

        plan, game, initial = login()
        seq = 0
        def claim(*ids):
            nonlocal seq
            seq += 1
            body = plan._codec.encode("p32_pb.cs_32058", {"reward_id_list": list(ids)})
            frames = game.handle(ClientFrame(32058, seq, game._highest_server_index, body, 8))
            game.responses_sent(frames)
            ack, = [f for f in frames if f.command == 32059]
            return plan._codec.decode("p32_pb.sc_32059", ack.body), [f.command for f in frames]

        def state():
            runtime = plan._sqlite_runtime
            receipts = runtime.store._conn.execute(
                "SELECT count(*) FROM claim_receipts WHERE family='sticker_suit_reward'").fetchone()[0]
            return runtime.role_state["balances"].get(1, 0), receipts, runtime.store.revision

        before = state()
        for invalid in ((30601, 31001), (40001, 12345)):
            self.assertNotEqual(claim(*invalid)[0]["result"], 0)
            self.assertEqual(state(), before)
        self.assertEqual(claim(40301)[0], {"result": 0})
        self.assertEqual(state(), before)
        reply, notes = claim(30601, 30601, 40301)
        self.assertEqual(reply, {"result": 0, "reward_list": [{"id": 1, "num": 25}]})
        self.assertIn(17023, notes)
        self.assertEqual(state()[:2], (before[0] + 25, 1))
        with patch.object(plan._sqlite_runtime.store, "commit", side_effect=StoreError("test-suit-write-fault")):
            with self.assertRaises(InitializationError):
                claim(30601, 40001, 40801)
        plan, game, restored = login()
        self.assertEqual(restored["admitted_suit_reaward_list"], [*initial["admitted_suit_reaward_list"], 30601])
        self.assertEqual(state()[:2], (before[0] + 25, 1))
        self.assertEqual(claim(40001, 30601, 40801)[0],
                         {"result": 0, "reward_list": [{"id": 1, "num": 50}]})
        plan, game, final = login()
        self.assertEqual(final["admitted_suit_reaward_list"], [40301, 99999, 30601, 40001, 40801])
        after = state()
        self.assertEqual(after[:2], (before[0] + 75, 3))
        self.assertEqual(claim(30601, 40301, 40001, 40801)[0], {"result": 0})
        self.assertEqual(claim()[0], {"result": 0})
        self.assertEqual(state(), after)
