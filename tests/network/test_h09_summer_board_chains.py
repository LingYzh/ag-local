"""Exercise fixed PC events for every map. Positions and chance triggers are fixtures."""

from pathlib import Path
import unittest
import json
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.business import h09_summer_board_projector as mode
from v5_server.business import h09_summer_board_chance as chance
from v5_server.business import h09_summer_board_movement as movement
from v5_server.business.h09_summer_board_support import random_stream

board = mode.board


class MapChains(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = (
            Path(__file__).resolve().parents[2]
            / "v5_server/artifacts/app307-resource321-static/schema.json"
        )
        cls.codec = Codec(schema.read_bytes(), SCHEMA_SHA256)

    def test_task_history_all_maps(self):
        actor = mode.Projector({})
        operations, events, encounters = [], set(), set()

        def wire(code, rows):
            name = f"p{code // 1000}_pb.sc_{code}"
            self.codec.decode(name, self.codec.encode(name, rows))

        def request(code, body):
            ev = dict(
                sequence=actor._state["sequence"] + 1,
                user_id=33,
                command=code,
                body=body,
            )
            tx = dict(
                kind=mode.KIND,
                target_id=mode.ACTIVITY,
                items=[],
                timestamp=1234,
                request=ev,
            )
            mode.validate_intent(tx)
            new, frames = actor.simulate(ev)
            if new != actor._state:
                actor.apply(tx, {}, {}, {}, {})
            for c, r in frames:
                wire(c, r)
            mode.session.validate(json.loads(json.dumps(actor._state)))
            return frames

        for chapter in sorted(board.LEVELS):
            request(85000, dict(chapter_id=chapter))
            board.set_attribute(board.player(actor._state["active"]["map"]), 4, 500)
            for tid in board.CFG["map_tasks"][str(chapter)]:
                m = actor._state["active"]["map"]
                engine = movement.Engine(chapter, m)
                cid = next(
                    (
                        int(k)
                        for k, r in board.CFG["chances"].items()
                        if r["chance_event"]
                        and any(
                            isinstance(row, list) and row[:2] == [10013, tid]
                            for row in board.CFG["events"][str(r["chance_event"])][
                                "player_params"
                            ]
                        )
                    ),
                    None,
                )
                if cid is None:
                    self.assertEqual(tid, 50103)
                    npc = next(
                        h for h in m["hero"] if h["type"] == 5019 and h["id"] > 0
                    )
                    engine.entity(0)["pos"] = dict(npc["pos"])
                    engine.buff_effect(0, 4, npc["id"])
                else:
                    with random_stream(cid):
                        chance.open_chance(engine, cid)
                    for row in engine.frames:
                        c, r = row if isinstance(row, tuple) else (85031, row)
                        wire(c, r)
                    if not board.player(m)["chance"]["is_unlock"]:
                        request(85020, dict(chance_id=cid))
                    score = 0
                    spec = board.CFG["nested"].get(str(cid))
                    if spec and spec["type"]:
                        encounters.add(cid)
                        active = actor._state["active"]
                        ctx = dict(
                            run_id=active["run_id"],
                            chance_id=cid,
                            token=active["map"]["nested_token"],
                            battle_id=2**32 + cid,
                        )
                        with self.assertRaises(ValueError):
                            request(85022, dict(chance_id=cid, result=0, score=0))
                        request(54030, ctx)
                        request(54032, dict(ctx, outcome=1))
                    elif board.CFG["chances"][str(cid)]["type"] == 14:
                        for attempt in range(15):
                            h = board.player(actor._state["active"]["map"])
                            remaining, total, _ = h["chance"]["choose_list"]
                            if total >= board.CFG["chances"][str(cid)]["params"][0]:
                                break
                            if remaining == 0:
                                request(
                                    85022, dict(chance_id=cid, result=1, score=total)
                                )
                                with random_stream(cid + attempt):
                                    chance.open_chance(
                                        movement.Engine(
                                            chapter, actor._state["active"]["map"]
                                        ),
                                        cid,
                                    )
                                if not board.player(actor._state["active"]["map"])[
                                    "chance"
                                ]["is_unlock"]:
                                    request(85020, dict(chance_id=cid))
                            request(85038, {})
                        score = board.player(actor._state["active"]["map"])["chance"][
                            "choose_list"
                        ][1]
                    request(85022, dict(chance_id=cid, result=0, score=score))
                    events.add(cid)
                request(85026, dict(task_id=tid))
                operations.append(tid)
                with self.assertRaises(ValueError):
                    request(85026, dict(task_id=tid))
            request(85028, {})
            self.assertIn(chapter, actor._state["completed"])
        self.assertEqual(set(actor._state["completed"]), set(board.LEVELS))
        self.assertEqual(set(operations), {int(k) for k in board.CFG["tasks"]})
        self.assertEqual(len(encounters), 13)
