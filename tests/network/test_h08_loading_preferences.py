from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT / "tests/network"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import test_h07_gear_rpc as helpers
from v5_server.business import h08_loading_preferences as loading
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


def values(count=3):
    return {52021: {}, 52001: {"inbetweening_info": [
        {"id": ident, "is_view": 0, "is_receive": 0}
        for ident in loading.PICTURE_IDS[:count]]}}


class LoadingPreferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(helpers._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _plan(self, path, extra):
        return helpers.GearAtomicRpcTests._plan(self, path, extra)

    def _connection(self, plan):
        return helpers.GearAtomicRpcTests._connection(self, plan)

    def _send(self, connection, command, request):
        return helpers.GearAtomicRpcTests._send(self, connection, command, request)

    @staticmethod
    def _project(plan):
        overlays = {}
        state = plan._role_projection(plan._now(), plan._settings_store.snapshot(),
            plan._base_balances, plan._base_sources, provider_overlays=overlays)
        return state, overlays

    def test_frozen_config_limit_and_real_cold_wire_are_exact(self):
        spec = importlib.util.spec_from_file_location("loading_test_static_reader",
            ROOT / "qa/h08-loadout-implementation-20261022/astrolabe/read_static_tables.py")
        reader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reader)
        base = ROOT / "qa/h08-offline-completion-20261028/progression"
        paths = {"CollectPictureCfg.lua": base / "contract-assets/CollectPictureCfg.lua.bytes",
            "GameSetting.lua": base / "contract-support-assets/GameSetting.lua.bytes",
            "IllustratedAction.lua": base / "contract-candidates-5/IllustratedAction.lua.bytes",
            "IllustratedData.lua": base / "contract-candidates-5/IllustratedData.lua.bytes",
            "IlluIllustrationDetailPopView.lua": ROOT / "qa/h08-contract-exhaustion-20261029/followup-ui-assets/IlluIllustrationDetailPopView.lua.bytes"}
        for name, path in paths.items():
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), loading.SOURCE_SHA256[name])
        table = reader.plain(reader.read_static_table(paths["CollectPictureCfg.lua"]))
        ids = sorted(int(k) for k, row in table.items()
            if k.isdecimal() and type(row) is dict and row.get("id") == int(k))
        self.assertEqual(tuple(ids), loading.PICTURE_IDS)
        settings = reader.plain(reader.read_static_table(paths["GameSetting.lua"]))
        self.assertEqual(settings["loading_pic_max"]["value"], {"1": loading.MAX_PICTURES})
        trace = json.loads((base / "contract-candidates-5/IllustratedAction.lua.traces.json").read_bytes())
        binder = trace[32]["instructions"]
        self.assertEqual(binder[40]["number"], 52021)
        self.assertEqual(binder[41]["child_prototype_index"], 5)
        self.assertEqual(trace[5]["instructions"][2]["literal"], "SaveLoadingSet")
        self.assertEqual(trace[5]["instructions"][3]["literal"], "id_list")
        fields = self.codec.messages["p52_pb.sc_52021"]
        self.assertEqual([(f.name, f.label, f.type) for f in fields], [("id_list", "repeated", "uint32")])

    def test_bulk_and_single_changes_interleave_and_survive_cold_rpc(self):
        extra = values()
        first, second, third = loading.PICTURE_IDS[:3]
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "settings.json"
        plan = self._plan(path, extra)
        connection = self._connection(plan)
        seed = deepcopy(plan._seed)
        actions = ((52016, {"all_id_list": [second, first]}),
                   (52018, {"type": True, "id": third}),
                   (52018, {"type": False, "id": second}),
                   (52016, {"all_id_list": [third, first]}))
        expected_lists = ([second, first], [second, first, third], [first, third], [third, first])
        before = self._project(plan)[0]
        for (command, request), selected in zip(actions, expected_lists):
            response, frames = self._send(connection, command, request)
            self.assertEqual(response, {"result": 0})
            self.assertEqual([f.command for f in frames], [command + 1])
            state, overlays = self._project(plan)
            self.assertEqual(state[:3], before[:3])
            self.assertEqual(overlays[52021], {"id_list": selected})
            self.assertEqual(self.codec.decode("p52_pb.sc_52021",
                self.codec.encode("p52_pb.sc_52021", overlays[52021])), {"id_list": selected})
        committed = path.read_bytes()
        warm = self._project(plan)
        for command, request, result in (
            (52016, {"all_id_list": [third, first]}, 0),
            (52018, {"type": True, "id": first}, 2),
            (52018, {"type": False, "id": second}, 2),
            (52018, {"type": True, "id": loading.PICTURE_IDS[3]}, 2),
            (52016, {"all_id_list": [third, third]}, 2),
        ):
            response, frames = self._send(connection, command, request)
            self.assertEqual(response, {"result": result})
            self.assertEqual([f.command for f in frames], [command + 1])
            self.assertEqual(path.read_bytes(), committed)
            self.assertEqual(connection._state, "initialized")
        self.assertEqual(plan._seed, seed)
        self.assertEqual(len(plan._settings_store.snapshot()["role_transactions"]), 4)
        plan._settings_store.close()
        cold = self._plan(path, extra)
        self.assertEqual(self._project(cold), warm)
        self.assertEqual(path.read_bytes(), committed)

    def test_fifty_limit_clear_and_all_or_nothing_ownership(self):
        fixture = values(51)
        own = {"hero_info_list": []}
        projector = loading.Projector(fixture)
        transaction = loading.make_transaction(52016,
            {"all_id_list": list(loading.PICTURE_IDS[:50])}, 100)
        projector.apply(transaction, own, fixture, {}, {})
        before = deepcopy(projector._provider)
        extra = loading.make_transaction(52018,
            {"type": True, "id": loading.PICTURE_IDS[50]}, 100)
        with self.assertRaises(ValueError):
            projector.preview(extra, own, fixture)
        self.assertEqual(projector._provider, before)
        clear = loading.make_transaction(52016, {"all_id_list": []}, 100)
        projector.apply(clear, own, fixture, {}, {})
        self.assertEqual(projector._provider["id_list"], [])
        self.assertIsNone(loading.make_transaction(52016,
            {"all_id_list": list(loading.PICTURE_IDS[:51])}, 100))
        invalid = loading.make_transaction(52016,
            {"all_id_list": [loading.PICTURE_IDS[1], loading.PICTURE_IDS[51]]}, 100)
        with self.assertRaises(ValueError):
            projector.preview(invalid, own, fixture)
        self.assertEqual(projector._provider["id_list"], [])

    def test_structural_caps_do_not_confuse_current_selection_with_eligibility(self):
        self.assertEqual(loading.allowed_targets(values())["loading_set_change"], set(loading.PICTURE_IDS))
        self.assertEqual(loading.allowed_targets({52021: {}})["loading_set_save"], set())
        for command, request in ((52018, {"type": 1, "id": loading.PICTURE_IDS[0]}),
                (52018, {"type": True, "id": True}),
                (52016, {"all_id_list": [0]})):
            self.assertIsNone(loading.make_transaction(command, request, 100))

    def test_optional_wire_view_flag_does_not_remove_picture_ownership(self):
        fixture = values(1)
        fixture[52001]["inbetweening_info"][0].pop("is_view")
        self.codec.encode("p52_pb.sc_52001", fixture[52001])
        transaction = loading.make_transaction(52016,
            {"all_id_list": [loading.PICTURE_IDS[0]]}, 100)
        projector = loading.Projector(fixture)
        projector.apply(transaction, {"hero_info_list": []}, fixture, {}, {})
        self.assertEqual(projector._provider["id_list"], [loading.PICTURE_IDS[0]])


if __name__ == "__main__":
    unittest.main()
