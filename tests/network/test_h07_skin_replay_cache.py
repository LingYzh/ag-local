from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import test_h08_shop_task_cache as fixture
import test_h07_gear_rpc as gear_fixture
from v5_server.business import h07_gear_rpc, h08_battle_player, h08_idol_pve, h08_item_use
from v5_server.business.h08_item_grants import _locked_hero_row
from v5_server.business.h07_account_snapshot import OwnAccountPlan
from v5_server.business.h07_settings_store import SettingsStoreError
from unittest.mock import patch


class SkinRoleReplayTests(unittest.TestCase):
    _values = fixture.ShopTaskReplayCacheTests._values
    _plan = fixture.ShopTaskReplayCacheTests._plan
    _attach_backhome_catalog = fixture.ShopTaskReplayCacheTests._attach_backhome_catalog
    _requests = fixture.ShopTaskReplayCacheTests._requests

    @classmethod
    def setUpClass(cls):
        fixture.ShopTaskReplayCacheTests.setUpClass()
        cls.codec = fixture.ShopTaskReplayCacheTests.codec

    def _setup(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        plan = self._plan(Path(directory) / "skins.json", clothing=True)
        connection = gear_fixture.GearAtomicRpcTests._connection(self, plan)
        plan._role_replay_checkpoint = fixture._RecordingReplayCheckpoint()
        return plan, connection

    def _project(self, plan, settings, *, explicit=False, overlays=None):
        now = plan._now()
        _, _, balances, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
        values = OwnAccountPlan._role_replay_values(plan, settings, now) if explicit else None
        return plan._role_projection(now, settings, balances, sources, values=values,
                                     provider_overlays=overlays)

    def _legacy(self, plan, settings):
        saved = plan._role_replay_checkpoint
        plan._role_replay_checkpoint = h07_gear_rpc.ReplayCheckpoint()
        try:
            return self._project(plan, settings, explicit=True, overlays={})
        finally:
            plan._role_replay_checkpoint = saved

    def test_purchase_selection_and_candidate_cache_matches_old_cold_path(self):
        plan, connection = self._setup()
        checkpoint = plan._role_replay_checkpoint
        initial = plan._settings_store.snapshot()
        self.assertEqual(self._project(plan, initial, overlays={}), self._legacy(plan, initial))
        requests = self._requests("clothing")
        first, _ = gear_fixture.GearAtomicRpcTests._send(self, connection, 20012, requests[0])
        self.assertEqual(first["result"], 0)
        # The shop previews its private inventory and need not warm the public
        # role projection. Exercise a real read before changing only the skin.
        self._project(plan, plan._settings_store.snapshot())
        plan._settings_store.commit_skin(1074, 107401)
        settings = plan._settings_store.snapshot()
        offset = len(checkpoint.restore_offsets)
        overlays = {}
        projected = self._project(plan, settings, overlays=overlays)
        self.assertEqual(checkpoint.restore_offsets[offset], (1, 1))
        self.assertEqual(projected, self._legacy(plan, settings))
        self.assertNotIn(14009, overlays)
        hero = next(row for row in projected[0]["hero_info_list"] if row["hero_base_info"]["id"] == 1074)
        self.assertEqual((hero["hero_base_info"]["using_skin"], hero["hero_base_info"]["battle_using_skin"]), (107401, 107401))
        second, _ = gear_fixture.GearAtomicRpcTests._send(self, connection, 20012, requests[1])
        self.assertEqual(second["result"], 0)
        current = plan._settings_store.snapshot()
        self.assertEqual(self._project(plan, current, overlays={}), self._legacy(plan, current))
        self._project(plan, current)
        self.assertEqual(checkpoint.restore_offsets[-1], (2, 2))

    def test_seed_zero_missing_and_explicit_values_keep_distinct_context(self):
        plan, _ = self._setup()
        seed = next(row["values"] for row in plan._seed["records"] if row["command"] == 14009)
        seed["hero_info_list"][0]["hero_base_info"]["using_skin"] = 1074
        seed["hero_info_list"][0]["hero_base_info"]["battle_using_skin"] = 1074
        settings = plan._settings_store.snapshot()
        for skin, battle in (({}, {}), ({"1074": 0}, {"1074": 0}),
                             ({"1074": 107401}, {"1047": 104701})):
            candidate = dict(settings, skins=skin, battle_skins=battle)
            self.assertEqual(self._project(plan, candidate), self._legacy(plan, candidate))
        self.assertEqual(plan._role_replay_checkpoint.restore_offsets[-1], (0, 0))
        explicit = dict(settings, skins={"1074": 0})
        self._project(plan, explicit, explicit=True)
        self.assertEqual(plan._role_replay_checkpoint.restore_offsets[-1], (0, None))
        explicit2 = dict(settings, skins={"1074": 107401})
        self._project(plan, explicit2, explicit=True)
        self.assertEqual(plan._role_replay_checkpoint.restore_offsets[-1], (0, None))

    def test_failed_cas_preserves_prefix_and_retry(self):
        plan, connection = self._setup()
        requests = self._requests("clothing")
        self._project(plan, plan._settings_store.snapshot())
        first, _ = gear_fixture.GearAtomicRpcTests._send(self, connection, 20012, requests[0])
        self.assertEqual(first["result"], 0)
        plan._settings_store.commit_skin(1074, 107401)
        before = plan._settings_store.snapshot()
        raw = plan._settings_store._path.read_bytes()
        with patch.object(plan._settings_store, "commit_role_transaction", side_effect=SettingsStoreError("revision-conflict")):
            rejected, _ = gear_fixture.GearAtomicRpcTests._send(self, connection, 20012, requests[1])
        self.assertEqual(rejected["result"], 2)
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(plan._settings_store._path.read_bytes(), raw)
        self.assertEqual(self._project(plan, before), self._legacy(plan, before))
        self.assertEqual(plan._role_replay_checkpoint.restore_offsets[-1], (1, 1))
        accepted, _ = gear_fixture.GearAtomicRpcTests._send(self, connection, 20012, requests[1])
        self.assertEqual(accepted["result"], 0)

    def test_granted_new_hero_keeps_original_preoverlay_semantics(self):
        plan, connection = self._setup()
        own = next(row["values"] for row in plan._seed["records"] if row["command"] == 14009)
        own["hero_info_list"] = [row for row in own["hero_info_list"]
                                 if row["hero_base_info"]["id"] != 1047]
        self._project(plan, plan._settings_store.snapshot())
        request = self._requests("clothing")[1]
        accepted, _ = gear_fixture.GearAtomicRpcTests._send(self, connection, 20012, request)
        self.assertEqual(accepted["result"], 0)
        plan._settings_store.commit_skin(1047, 104701)
        settings = plan._settings_store.snapshot()
        projected = self._project(plan, settings)
        self.assertEqual(projected, self._legacy(plan, settings))
        hero = next(row for row in projected[0]["hero_info_list"] if row["hero_base_info"]["id"] == 1047)
        self.assertEqual(hero["unlock"], 0)
        self.assertEqual(hero["hero_base_info"]["using_skin"], 0)
        self.assertEqual(hero["hero_base_info"]["battle_using_skin"], 0)

    def test_live_skin_is_seen_by_idol_guard_and_battle_payload(self):
        plan, _ = self._setup()
        seed = next(row["values"] for row in plan._seed["records"] if row["command"] == 14009)
        hero = seed["hero_info_list"][0]
        hero["hero_base_info"]["id"] = 1084
        hero["hero_base_info"]["using_skin"] = 0
        hero["hero_base_info"]["battle_using_skin"] = 0
        hero["unlock"] = 1
        values = {58169: {"attack_hero_id_list": [1084], "hero_list": [
            {"hero_id": 1084, "attribute_list": [1, 2, 3, 4, 5]}]},
            58001: {"backhome_hero": [{"archives_id": 1084, "hero_id": 1084}]}}
        settings = plan._settings_store.snapshot()
        nonzero = dict(settings, skins={"1084": 108401}, battle_skins={"1084": 108402})
        projected = self._project(plan, nonzero)[0]
        with self.assertRaisesRegex(ValueError, "idol-skin-unsupported"):
            h08_idol_pve._eligible_attributes(values, projected)
        hero = next(row for row in projected["hero_info_list"] if row["hero_base_info"]["id"] == 1084)
        # The fixture's seed servant reference is irrelevant to this check.
        hero["hero_base_info"]["weapon"].pop("servant_uid", None)
        battle = h08_battle_player._hero_base(hero, 1084, {})
        self.assertEqual((battle["using_skin"], battle["battle_using_skin"]), (108401, 108402))
        default = dict(settings, skins={"1084": 0}, battle_skins={"1084": 0})
        projected_default = self._project(plan, default)[0]
        self.assertEqual(h08_idol_pve._eligible_attributes(values, projected_default), [1, 2, 3, 4, 5])
        self.assertEqual(plan._role_replay_checkpoint.restore_offsets[-1], (0, 0))

    def test_locked_seed_hero_unlock_preserves_selection(self):
        plan, _ = self._setup()
        seed = {row["command"]: row["values"] for row in plan._seed["records"]}
        seed[14009]["hero_info_list"].append(_locked_hero_row(1066))
        seed[17009]["material_list"].append({"id": 30204, "num": 1})
        seed[32009]["icon_list"] = []
        plan._base_balances[30204] = 1
        plan._base_sources[30204] = 17009
        settings = plan._settings_store.snapshot()
        settings["skins"] = {"1066": 1066}
        settings["battle_skins"] = {"1066": 0}
        self._project(plan, settings)
        transaction = h08_item_use.make_transaction(17012, {
            "use_item_list": [{"item_info": {"id": 30204, "num": 1}, "use_list": [1]}],
        }, plan._now())
        candidate = dict(settings, role_transactions=[transaction])
        projected = self._project(plan, candidate)
        self.assertEqual(projected, self._legacy(plan, candidate))
        hero = next(row for row in projected[0]["hero_info_list"] if row["hero_base_info"]["id"] == 1066)
        self.assertEqual((hero["unlock"], hero["hero_base_info"]["using_skin"],
                          hero["hero_base_info"]["battle_using_skin"]), (1, 1066, 0))

    def test_purchase_wire_and_save_match_legacy_replay(self):
        def run(legacy):
            plan, connection = self._setup()
            original = plan._role_projection
            def old_projection(now, settings, balances, sources, **kwargs):
                kwargs["values"] = OwnAccountPlan._role_replay_values(plan, settings, now)
                return original(now, settings, balances, sources, **kwargs)
            replies = []
            with patch.object(plan, "_role_projection", old_projection if legacy else original):
                self._project(plan, plan._settings_store.snapshot())
                for index, request in enumerate(self._requests("clothing")):
                    response, frames = gear_fixture.GearAtomicRpcTests._send(self, connection, 20012, request)
                    self.assertEqual(response["result"], 0)
                    replies.append(tuple((frame.command, frame.index, frame.server_index, frame.body)
                                         for frame in frames))
                    if index == 0:
                        plan._settings_store.commit_skin(1074, 107401)
                return replies, plan._settings_store._path.read_bytes()
        self.assertEqual(run(False), run(True))


if __name__ == "__main__":
    unittest.main()
