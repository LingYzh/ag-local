from unittest import TestCase
from tests.network import test_h09_warchess_battle_sql as fixtures
from tests.network.test_h09_warchess_seal_sql import reach_north_seal
from v5_server.business import h09_warchess as chess
from v5_server.network.framing import ClientFrame


class MultiChessRoute(TestCase):
    def test_two_waves_and_native_teams(self):
        fx = fixtures.WarChessBattleSqlTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        cid = 4040501
        point = (9, 3)
        def rpc(command, request, expected=0):
            fx.index += 1
            body = fx.plan._codec.encode(f"p{command//1000}_pb.cs_{command}", request)
            frames = fx.handle(ClientFrame(command, fx.index, fx.game._highest_server_index, body, 8))
            fx.game.responses_sent(frames)
            reply = next(frame for frame in frames if frame.command == command+1)
            self.assertEqual(fx.plan._codec.decode(f"p{command//1000}_pb.sc_{command+1}", reply.body)["result"], expected)

        reach_north_seal(fx)
        rpc(49006, {"pos":chess.pos(*point), "type":1, "param":0})
        common = fx.common()
        common["index"] = point[1]*chess.rules.MAPS[str(cid)]["width"]+point[0]+1
        lineup = [{"team_index":i, "hero_list":common["hero_list"], "cooperate_unique_skill_id":0,
                   "mimir_info":common["mimir_info"][0]} for i in (1,2)]
        saved = {"team_type":105, "cont_team":{"cont_id":0,"teams":lineup},
                 "data":{"chess_data_info_1":[{"cont_id":0,"x":9,"z":3}]}}
        rpc(63006,saved)
        fx.cold()
        from v5_server.business import h07_formations
        def formations():
            login = dict((meta[0], body) for meta,body in zip(fx.plan._items, fx.plan._provider_values(fx.plan._now()), strict=True))
            wire = fx.plan._codec.encode("p63_pb.sc_63005",login[h07_formations.PROVIDER_COMMAND])
            return fx.plan._codec.decode("p63_pb.sc_63005",wire)["chess_teams_info_list"]
        self.assertEqual(formations()[0]["cont_teams"][0]["teams"][1]["team_index"],2)
        rpc(63006,saved)
        self.assertEqual(len(formations()[0]["cont_teams"]),1)
        def fight(stage, outcome):
            common["dest"] = stage
            rpc(54030, {"common_info":common, "is_restarted_battle":0})
            battle = fx.report(outcome)
            rpc(54032, {"battle_id":battle.battle_id})
            rpc(54032, {"battle_id":battle.battle_id})
        fight(40405101,1)
        fx.cold()
        self.assertEqual(fx.projector()._run["pending"]["stage_id"],40405103)
        fight(40405103,3)
        self.assertIsNotNone(fx.projector()._run["pending"])
        fight(40405103,1)
        fx.cold()
        self.assertIsNone(fx.projector()._run["pending"])
        self.assertIn([10207,*point,0],fx.projector()._run["events"])
