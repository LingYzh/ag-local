from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch


from v5_server.business.h09_sqlite_store import StoreError
from v5_server.business.h07_initialization import InitializationError
from tests.network.test_h09_vehicle_ball_sql import sql_fixture_namespace
from v5_server.business import h09_autochess_projector as mode
from v5_server.network.framing import ClientFrame


class AutoChessSQLiteTests(unittest.TestCase):
    def test_stage_101_current_v13(self):
        self.exercise(13)

    def test_stage_101_legacy_v10(self):
        self.exercise(10)

    def exercise(self, policy):
        old_cwd = Path.cwd()
        self.addCleanup(os.chdir, old_cwd)
        os.chdir(Path(__file__).resolve().parents[2])
        ns = sql_fixture_namespace()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        ns["OUT"] = Path(temp.name)
        auth = ns["auth"]
        self.addCleanup(setattr, auth, "NOW", auth.NOW)
        auth.NOW = ns["NOW"]
        if policy == 13:
            fresh = ns["fresh"]

            class CurrentPreset:
                FRESH_POLICY = fresh.FRESH_POLICY_V13
                FRESH_PRESET = fresh.FRESH_PRESET_V10

                def __getattr__(self, name):
                    return getattr(fresh, name)

                def build_fresh_save(self, _preset, *args, **kwargs):
                    return fresh.build_sqlite_fresh_save(*args, **kwargs)

            with patch.dict(ns, fresh=CurrentPreset()):
                path, ident, inputs, config = ns["prepare"](True)
        else:
            path, ident, inputs, config = ns["prepare"](True)

        def open_game():
            plan, session = auth.make_plan(inputs, config, path / "save.sqlite3")
            self.assertEqual(
                ns["fresh"].configured_fresh_policy(plan._seed)["format_version"],
                policy,
            )
            plan._clock = lambda: auth.NOW
            game, broker = auth.authenticate(plan, session)
            frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
            game.responses_sent(frames)
            cmds = [f.command for f in frames]
            self.assertLess(cmds.index(89201), cmds.index(10201))
            self.assertLess(cmds.index(89125), cmds.index(10201))
            activities = [
                row
                for f in frames
                if f.command == 11001
                for row in plan._codec.decode("p11_pb.sc_11001", f.body)[
                    "activity_list"
                ]
            ]
            for aid, template in ((3740601, 406), (3740701, 407)):
                self.assertEqual(
                    [
                        (row["template"], row["state"])
                        for row in activities
                        if row["activity_id"] == aid
                    ],
                    [(template, 1)],
                )
            return plan, game, broker

        plan, game, broker = open_game()
        self.addCleanup(lambda: plan.close())
        self.addCleanup(lambda: game.close())
        idx = 0

        def call(cmd, **req):
            nonlocal idx
            idx += 1
            if cmd // 1000 == 89 and cmd != 89138:
                req["game_type"] = 0
            payload = plan._codec.encode(f"p{cmd // 1000}_pb.cs_{cmd}", req)
            frames = game.handle(
                ClientFrame(cmd, idx, game._highest_server_index, payload, 8)
            )
            game.responses_sent(frames)
            response = next(f for f in frames if f.command == cmd + 1)
            return plan._codec.decode(
                f"p{cmd // 1000}_pb.sc_{cmd + 1}", response.body
            ), [f.command for f in frames]

        reply, order = call(89116, other_param=101)
        self.assertEqual((reply["result"], order), (0, [89125, 89101, 89117]))

        def current():
            return plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]

        for turn in range(6):
            for index in range(1, 6):
                run = current()._run
                if not run["shop_items"] or run["gold"] < 3:
                    break
                if any(p["index"] == index for p in run["board_chess"]):
                    continue
                result, _ = call(
                    89102,
                    shop_type=0,
                    to_index=index,
                    shop_unique_id=run["shop_items"][0]["shop_unique_id"],
                )
                self.assertEqual(result["result"], 0)
            self.assertEqual(call(89144)[0]["result"], 0)
            if turn == 0:
                rev = plan._sqlite_runtime.store.revision
                before = current().private_response_dto()
                with patch.object(
                    plan._sqlite_runtime.store,
                    "commit",
                    side_effect=StoreError("test-round-write-failed"),
                ):
                    with self.assertRaises(InitializationError):
                        call(89108)
                self.assertEqual(plan._sqlite_runtime.store.revision, rev)
                self.assertEqual(current().private_response_dto(), before)
                game.close()
                plan.close()
                plan, game, broker = open_game()
                idx = 0
                self.assertEqual(current().private_response_dto(), before)
            result, order = call(89108)
            self.assertEqual(order, [89109, 89125, 89113])
            replay = result["replay_info"]
            game.close()
            plan.close()
            plan, game, broker = open_game()
            idx = 0
            self.assertEqual(call(89142)[0]["replay_info"], replay)
            self.assertEqual(call(89126)[0]["result"], 0)
            rev = plan._sqlite_runtime.store.revision
            self.assertEqual(call(89126)[0]["result"], 2)
            self.assertEqual(plan._sqlite_runtime.store.revision, rev)
            if current()._run["state"] == 0:
                break
        task_id = 40502001
        self.assertEqual(
            plan._sqlite_runtime.task_state["projector"].tasks[task_id]["progress"], 1
        )
        first_claim = call(28010, id=task_id)[0]
        self.assertEqual(first_claim["result"], 0)
        self.assertCountEqual(
            [(row["id"], row["num"]) for row in first_claim["reward_list"]],
            [(1, 60), (40301, 300), (2, 30000)],
        )
        game.close()
        plan.close()
        plan, game, broker = open_game()
        idx = 0
        revision = plan._sqlite_runtime.store.revision
        again = call(28010, id=task_id)[0]
        self.assertFalse(again.get("reward_list"))
        self.assertEqual(plan._sqlite_runtime.store.revision, revision)
        self.assertIn(101, {r["id"] for r in current()._provider["stage_list"]})
        self.assertEqual(
            plan._sqlite_runtime.store._conn.execute(
                "SELECT count(*) FROM claim_receipts WHERE family='autochess_first'"
            ).fetchone()[0],
            1,
        )


if __name__ == "__main__":
    unittest.main()
