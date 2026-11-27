from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch


from collections import deque
from v5_server.business import (
    h09_summer_board_board as board,
    h09_summer_board_movement as movement,
)
from v5_server.business.h09_summer_board_adapter import current

from v5_server.business.h09_sqlite_store import StoreError
from v5_server.business.h07_initialization import InitializationError
from tests.network.test_h09_vehicle_ball_sql import sql_fixture_namespace
from v5_server.network.framing import ClientFrame


def toward(chapter, state, start, goal):
    todo = deque([(start, None)])
    seen = {start}
    while todo:
        position, first = todo.popleft()
        hero = {"pos": dict(x=position[0], z=position[1])}
        for x, z, _ in movement.neighbors(chapter, state, hero):
            dest = (x, z)
            if dest in seen:
                continue
            step = first or dest
            if dest == goal:
                return step
            todo.append((dest, step))
            seen.add(dest)
    raise AssertionError(("unreachable", start, goal))


class SummerBoardSQLiteTests(unittest.TestCase):
    def test_board_first_chapter_current_v13(self):
        self.exercise(13)

    def test_board_first_chapter_legacy_v10(self):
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
            self.assertLess(cmds.index(85035), cmds.index(10201))
            activities = [
                row
                for f in frames
                if f.command == 11001
                for row in plan._codec.decode("p11_pb.sc_11001", f.body)[
                    "activity_list"
                ]
            ]
            board_row = next(row for row in activities if row["activity_id"] == 283011)
            self.assertEqual(
                (board_row["template"], board_row["sub_activity_id_list"]),
                (301, list(range(283021, 283026))),
            )
            history = [
                r
                for f in frames
                if f.command == 51001
                for r in plan._codec.decode("p51_pb.sc_51001", f.body).get(
                    "data_list", []
                )
            ]
            if 4080101 in current(plan)._state["completed"]:
                self.assertIn(dict(id=1150101, data=1), history)
            return plan, game, broker

        plan, game, broker = open_game()
        self.addCleanup(lambda: plan.close())
        self.addCleanup(lambda: game.close())
        idx = 0
        saw_history = False

        def call(cmd, **req):
            nonlocal idx, saw_history
            idx += 1
            payload = plan._codec.encode(f"p{cmd // 1000}_pb.cs_{cmd}", req)
            frames = game.handle(
                ClientFrame(cmd, idx, game._highest_server_index, payload, 8)
            )
            game.responses_sent(frames)
            saw_history |= any(f.command == 51001 for f in frames)
            response = next(f for f in frames if f.command == cmd + 1)
            return plan._codec.decode(
                f"p{cmd // 1000}_pb.sc_{cmd + 1}", response.body
            ), [f.command for f in frames]

        chapter = 4080101
        self.assertEqual(call(85000, chapter_id=chapter)[0]["result"], 0)
        before = current(plan).private_response_dto()
        revision = plan._sqlite_runtime.store.revision
        with patch.object(
            plan._sqlite_runtime.store,
            "commit",
            side_effect=StoreError("test-board-write-failed"),
        ):
            with self.assertRaises(InitializationError):
                call(85012)
        game.close()
        plan.close()
        plan, game, broker = open_game()
        idx = 0
        self.assertEqual(current(plan).private_response_dto(), before)
        goals = [(12, 12), (6, 9), (8, 3)]
        for n in range(600):
            if n == 9:
                expected = current(plan).private_response_dto()
                game.close()
                plan.close()
                plan, game, broker = open_game()
                idx = 0
                self.assertEqual(current(plan).private_response_dto(), expected)
            state = current(plan)._state
            active = state["active"]
            m = active["map"]
            h = board.player(m)
            chance = h["chance"]
            cid = chance["chance_id"]
            ready = next(
                (
                    r["id"]
                    for r in m["task"]
                    if r["progress"] >= board.CFG["tasks"][str(r["id"])]["need"]
                ),
                None,
            )
            if ready:
                call(85026, task_id=ready)
                revision = plan._sqlite_runtime.store.revision
                self.assertNotEqual(call(85026, task_id=ready)[0]["result"], 0)
                self.assertEqual(plan._sqlite_runtime.store.revision, revision)
            elif state["completed"]:
                break
            elif h["tmp_item"]:
                call(85036, prop_id=h["tmp_item"][0])
            elif cid:
                cfg = board.CFG["chances"][str(cid)]
                if not chance["is_unlock"] and board.attribute(h, 4) >= cfg["cost"]:
                    call(85020, chance_id=cid)
                else:
                    result = (
                        0 if chance["is_unlock"] and cfg["type"] in (2, 5, 6) else 1
                    )
                    call(85022, chance_id=cid, result=result, score=0)
            elif board.attribute(h, 8) == 0:
                call(85012)
            elif board.attribute(h, 5) == 0:
                call(85014)
            else:
                goal = goals[len(state["finished_tasks"])]
                x, z = h["pos"]["x"], h["pos"]["z"]
                if (x, z) == goal:
                    goal = (5, 6)
                a, b = toward(chapter, m, (x, z), goal)
                call(85010, next_pos=dict(x=a, z=b))
        self.assertEqual(state["completed"], [chapter])
        self.assertEqual(state["finished_tasks"], [10101, 10102, 10103])
        self.assertTrue(saw_history)
        call(85028)
        self.assertEqual(call(85000, chapter_id=4080102)[0]["result"], 0)

        from v5_server.business.h08_seizure_battle import _account_state

        def wallet():
            _values, balances, _sources = _account_state(
                plan, plan._settings_store.snapshot(), plan._now()
            )
            return (balances.get(54065, 0), balances.get(40414, 0))

        prior_points, prior_materials = wallet()
        first = call(28010, id=210001)[0]
        self.assertEqual(first["result"], 0)
        self.assertEqual(
            [(r["id"], r["num"]) for r in first["reward_list"]], [(54065, 10)]
        )
        self.assertNotEqual(
            call(60054, point_reward_id_list=[24190001, 24190002])[0]["result"], 0
        )
        result, frames = call(60054, point_reward_id_list=[24190001])
        self.assertEqual(result, dict(result=0, reward_list=[dict(id=40414, num=5)]))
        self.assertLess(frames.index(17023), frames.index(60055))
        self.assertEqual(wallet(), (prior_points + 10, prior_materials + 5))

        def receipts():
            return plan._sqlite_runtime.store._conn.execute(
                "select count(*) from claim_receipts where family='summer_board_first'"
            ).fetchone()[0]

        self.assertEqual(receipts(), 1)
        before = current(plan).private_response_dto()
        game.close()
        plan.close()
        plan, game, broker = open_game()
        idx = 0
        revision = plan._sqlite_runtime.store.revision
        self.assertEqual(current(plan).private_response_dto(), before)
        self.assertFalse(call(28010, id=210001)[0].get("reward_list"))
        self.assertNotEqual(
            call(60054, point_reward_id_list=[24190001])[0]["result"], 0
        )
        self.assertEqual(wallet(), (prior_points + 10, prior_materials + 5))
        self.assertEqual(
            plan._sqlite_runtime.store._conn.execute(
                "select count(*) from claim_receipts where family='summer_board_point'"
            ).fetchone()[0],
            1,
        )
        self.assertEqual(plan._sqlite_runtime.store.revision, revision)
        self.assertEqual(receipts(), 1)

        from v5_server.business.h08_battle_session import BattleSessions
        from v5_server.network.battle_endpoint import BattleEndpoint
        from tests.network.test_h09_skuld_sql import SkuldSqlTests

        plan._battle_sessions = BattleSessions(lambda owner: owner is game)
        plan._battle_udp_port = 32100
        self.endpoint = BattleEndpoint(plan._battle_sessions)
        from v5_server.business.h08_seizure_battle import _account_state

        values, _, _ = _account_state(
            plan, plan._settings_store.snapshot(), plan._now()
        )
        hero = next(
            r["hero_base_info"]["id"]
            for r in values[14009]["hero_info_list"]
            if r.get("unlock") == 1
        )
        common = dict(
            type=70,
            dest=1,
            activity_id=283011,
            battle_times=1,
            hero_list=[dict(hero_id=hero, hero_type=1)],
            mimir_info=[dict(hero_id=0, mimir_id=0)],
            cooperate_unique_skill_id=0,
            cooperate_unique_skill_level=1,
        )
        self.assertNotEqual(
            call(54030, common_info=common, is_restarted_battle=0)[0]["result"], 0
        )
        for _ in range(320):
            state = current(plan)._state
            m = state["active"]["map"]
            h = board.player(m)
            cid = h["chance"]["chance_id"]
            if h["tmp_item"]:
                result, _ = call(85036, prop_id=h["tmp_item"][0])
            elif (
                cid
                and not h["chance"]["is_unlock"]
                and board.attribute(h, 4) >= board.CFG["chances"][str(cid)]["cost"]
            ):
                result, _ = call(85020, chance_id=cid)
            elif cid == 102111 and h["chance"]["is_unlock"]:
                break
            elif cid:
                cfg = board.CFG["chances"][str(cid)]
                result, _ = call(
                    85022,
                    chance_id=cid,
                    result=0
                    if h["chance"]["is_unlock"] and cfg["type"] in (2, 5, 6)
                    else 1,
                    score=0,
                )
            elif board.attribute(h, 8) == 0:
                result, _ = call(85012)
            elif board.attribute(h, 5) == 0:
                result, _ = call(85014)
            else:
                here = (h["pos"]["x"], h["pos"]["z"])
                goal = (12, 9) if here != (12, 9) else (11, 8)
                x, z = toward(4080102, m, here, goal)
                result, _ = call(85010, next_pos=dict(x=x, z=z))
            self.assertEqual(result["result"], 0, (cid, h["pos"]))
        self.assertEqual((cid, h["chance"]["is_unlock"]), (102111, 1))
        self.assertNotEqual(
            call(85022, chance_id=cid, result=0, score=0)[0]["result"], 0
        )
        self.assertEqual(
            call(54030, common_info=common, is_restarted_battle=0)[0]["result"], 0
        )
        lease = plan._battle_sessions.current()
        self.assertEqual((lease.stage_id, lease.wire_dest), (5190201, 1))
        key, peer = SkuldSqlTests._ready(self, lease)
        SkuldSqlTests._report(self, lease, key=key, peer=peer)
        result, _ = call(54032, battle_id=lease.battle_id)
        self.assertEqual(result["battle_result"]["result"], 1)
        self.assertFalse(result["battle_result"].get("all_drop_list"))
        rev = plan._sqlite_runtime.store.revision
        self.assertEqual(call(54032, battle_id=lease.battle_id)[0]["result"], 0)
        self.assertEqual(rev, plan._sqlite_runtime.store.revision)
        game.close()
        plan.close()
        plan, game, broker = open_game()
        idx = 0
        self.assertNotEqual(call(54032, battle_id=lease.battle_id)[0]["result"], 0)
        self.assertEqual(call(85022, chance_id=cid, result=0, score=0)[0]["result"], 0)
        self.assertEqual(call(85026, task_id=10201)[0]["result"], 0)
        self.assertNotEqual(
            call(85022, chance_id=cid, result=0, score=0)[0]["result"], 0
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
