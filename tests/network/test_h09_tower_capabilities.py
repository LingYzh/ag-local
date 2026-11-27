"""Role capability guards exercised with synthetic, valid Tower intents."""
import unittest

from tests.network.test_h08_item_grants import _own
from tests.network.test_h09_tower_projector import (
    NOW,
    OTHER_SAVE_ID,
    SAVE_ID,
    accept_updates,
    begin_body,
    empty_allocation,
    make,
    provider_before,
    settle_body,
    values_for,
)
from v5_server.business import h07_equipment
from v5_server.business import h07_equipment_enchant
from v5_server.business import h09_tower as engine
from v5_server.business import h09_tower_grants as grants
from v5_server.business import h09_tower_projector as tower
from v5_server.business.h08_hero_choice import hero_targets
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.business.h09_receipts import extract_role_capability_delta


class TowerCapabilityTests(unittest.TestCase):
    def _session(self, stage_id, *, save_id=SAVE_ID, own=None, profile=None):
        values = values_for(
            "captured", provider=provider_before(stage_id), save_id=save_id,
        )
        if profile is not None:
            values[32009] = profile
        owned = _own() if own is None else own
        balances, sources = {}, {}
        projector = tower.Projector(values)
        return values, owned, balances, sources, projector

    def _begin(self, stage_id, *, save_id=SAVE_ID, own=None, profile=None):
        values, owned, balances, sources, projector = self._session(
            stage_id, save_id=save_id, own=own, profile=profile,
        )
        tx = make(
            projector, "begin", begin_body(stage_id, stage_id), empty_allocation(), NOW + 1,
            owned, values, balances, sources,
        )
        projector.apply(tx, owned, values, balances, sources)
        accept_updates(projector, values, {})
        return values, owned, balances, sources, projector

    def _win_intent(self, stage_id, allocation, *, save_id=SAVE_ID, own=None, profile=None):
        values, owned, balances, sources, projector = self._begin(
            stage_id, save_id=save_id, own=own, profile=profile,
        )
        timestamp = NOW + 2
        tx = make(
            projector, "settle", settle_body(projector, values, balances, sources, timestamp),
            allocation, timestamp, owned, values, balances, sources,
        )
        return tx

    def test_uid_allocations_use_indexed_highwater_and_cannot_reuse_consumed_ids(self):
        stage_id = 4010010
        values, owned, balances, sources, projector = self._session(stage_id)
        begin = make(
            projector, "begin", begin_body(stage_id, 1), empty_allocation(), NOW + 1,
            owned, values, balances, sources,
        )
        self.assertEqual(
            extract_role_capability_delta(begin, highwater={}),
            {"granted": {}, "highwater": {"servant": 0, "equipment": 0}, "indexes": []},
        )
        projector.apply(begin, owned, values, balances, sources)
        accept_updates(projector, values, {})
        loss_time = NOW + 2
        loss = make(
            projector, "settle",
            settle_body(projector, values, balances, sources, loss_time, outcome=engine.OUTCOME_LOSS),
            empty_allocation(), loss_time, owned, values, balances, sources,
        )
        self.assertEqual(extract_role_capability_delta(loss, highwater={})["granted"], {})

        first = self._win_intent(stage_id, {"equipment_uids": [7002], "servant_uids": []})
        with self.assertRaisesRegex(ValueError, "instance-highwater-required"):
            extract_role_capability_delta(first, highwater={})
        initial_highwater = {"servant": 0, "equipment": 7001}
        awarded = extract_role_capability_delta(first, highwater=initial_highwater)
        self.assertEqual(awarded["highwater"], {"servant": 0, "equipment": 7002})
        expected_equipment_targets = (
            {"equip_lock"}
            | (set(h07_equipment.TRANSACTION_KINDS) - {"equip_wear"})
            | set(h07_equipment_enchant.TRANSACTION_KINDS)
            | {"equip_decompose"}
        )
        self.assertEqual(set(awarded["granted"]), expected_equipment_targets)
        for kind in expected_equipment_targets:
            self.assertEqual(awarded["granted"][kind], [7002])

        # The indexed high-water persists after a physical instance is consumed.
        with self.assertRaises(SettingsStoreError):
            extract_role_capability_delta(first, highwater=awarded["highwater"])
        next_stage = 4010020
        next_tx = self._win_intent(
            next_stage, {"equipment_uids": [7003], "servant_uids": []},
        )
        next_delta = extract_role_capability_delta(next_tx, highwater=awarded["highwater"])
        self.assertEqual(next_delta["highwater"]["equipment"], 7003)
        self.assertEqual(next_delta["granted"]["equip_lock"], [7003])

        jump = self._win_intent(
            next_stage, {"equipment_uids": [7004], "servant_uids": []},
        )
        with self.assertRaises(SettingsStoreError):
            extract_role_capability_delta(jump, highwater=awarded["highwater"])

    def test_projector_rejects_boolean_duplicate_and_out_of_range_uid_allocations(self):
        stage_id = 4010010
        values, owned, balances, sources, projector = self._begin(stage_id)
        timestamp = NOW + 2
        body = settle_body(projector, values, balances, sources, timestamp)
        for allocation in (
            {"equipment_uids": [True], "servant_uids": []},
            {"equipment_uids": [7002, 7002], "servant_uids": []},
            {"equipment_uids": [1 << 32], "servant_uids": []},
            {"equipment_uids": [], "servant_uids": [1 << 64]},
        ):
            with self.subTest(allocation=allocation), self.assertRaises(ValueError):
                make(
                    projector, "settle", body, allocation, timestamp,
                    owned, values, balances, sources,
                )

    def test_servant_uid_allocation_uses_uint64_and_advances_indexed_highwater(self):
        stage_id = 4010090
        uid = (1 << 32) + 1
        tx = self._win_intent(
            stage_id, {"equipment_uids": [], "servant_uids": [uid]},
        )
        result = extract_role_capability_delta(
            tx, highwater={"servant": uid - 1, "equipment": 0},
        )
        self.assertEqual(result["granted"], {"servant_lock": [uid], "servant_refine": [uid]})
        self.assertEqual(result["highwater"], {"servant": uid, "equipment": 0})
        self.assertEqual(result["indexes"], [{
            "namespace": "role-target:servant_lock", "kind": "set", "entries": [(uid, True)],
        }, {
            "namespace": "role-target:servant_refine", "kind": "set", "entries": [(uid, True)],
        }, {
            "namespace": "role-instance-highwater", "kind": "map", "entries": [("servant", uid)],
        }])

    def test_first_hero_1139_grants_original_targets_and_duplicate_11139_grants_none(self):
        stage_id = 4010060
        first_tx = self._win_intent(
            stage_id, empty_allocation(),
        )
        self.assertIn({"id": 1139, "num": 1}, first_tx["items"])
        first = extract_role_capability_delta(first_tx, highwater={})
        self.assertEqual(
            first["granted"],
            {kind: sorted(ids) for kind, ids in
             hero_targets(1139, allow_choice_templates=True).items()},
        )
        self.assertEqual(first["highwater"], {"servant": 0, "equipment": 0})

        base_values = values_for(
            "captured", provider=provider_before(stage_id), save_id=SAVE_ID,
        )
        first_grant = grants.grant_stage(_own(), base_values, stage_id, NOW + 1)
        duplicate_own = first_grant["own"]
        duplicate_profile = first_grant["provider_updates"][32009]
        duplicate_tx = self._win_intent(
            stage_id, empty_allocation(), save_id=OTHER_SAVE_ID,
            own=duplicate_own, profile=duplicate_profile,
        )
        self.assertIn({"id": 11139, "num": 30}, duplicate_tx["items"])
        self.assertNotIn({"id": 1139, "num": 1}, duplicate_tx["items"])
        duplicate = extract_role_capability_delta(duplicate_tx, highwater={})
        self.assertEqual(duplicate["granted"], {})
        self.assertFalse(any(11139 in ids for ids in duplicate["granted"].values()))


if __name__ == "__main__":
    unittest.main()
