"""Cross-domain acquisition and chunked progress boundaries."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from v5_server.business import h07_settings_store as store
from v5_server.business import h07_character_growth, h07_local_resources, h07_station_shop
from v5_server.business.h07_gear_rpc import accept_provider_updates, replay_provider_values


class MainlineLedgerBoundaryTests(unittest.TestCase):
    def grant(self):
        return {"kind": "chapter_mainline_clear", "target_id": 1030101,
                "items": [], "timestamp": 100,
                "request": {"battle_id": 1, "outcome": 1, "elapsed_ms": 0,
                            "dead_count": 0, "first_clear": True,
                            "hero_ids": [], "servant_uid": 99}}

    def lock(self, uid=99):
        return {"kind": "servant_lock", "target_id": uid, "items": [], "timestamp": 101,
                "request": {"uid": uid, "is_lock": 1}}

    def test_only_prior_normalized_acquisition_admits_new_uid(self):
        targets = {"chapter_mainline_clear": {1030101, 1030102}, "servant_lock": {5}}
        original = deepcopy(targets)
        validate = lambda rows: store._validate_role_transactions(
            rows, allowed_role_targets=targets, allowed_role_item_ids=set())
        rows = [self.grant(), self.lock()]
        self.assertEqual(validate(rows), rows)
        for invalid in ([self.lock()], [self.lock(), self.grant()],
                        [self.grant(), self.lock(98)]):
            with self.subTest(rows=invalid), self.assertRaises(store.SettingsStoreError):
                validate(invalid)
        fake = self.grant()
        fake["target_id"] = 1030102
        with self.assertRaises(store.SettingsStoreError):
            validate([fake, self.lock()])
        repeat = self.grant()
        repeat["request"].update(first_clear=False, servant_uid=0)
        with self.assertRaises(store.SettingsStoreError):
            validate([repeat, self.lock()])
        self.assertEqual(targets, original)

    def test_secondary_grants_are_detached_and_cannot_write_other_domains(self):
        module = SimpleNamespace(PROVIDER_COMMAND=24009, EXTRA_PROVIDER_COMMANDS=(46011,))
        provider = {"servant_list": [{"uid": 99, "id": 2340001, "stage": 1, "is_locked": 0}]}
        projectors = {}
        accept_provider_updates(module, SimpleNamespace(_provider_updates={46011: provider}), projectors)
        provider["servant_list"].clear()
        self.assertEqual(len(replay_provider_values({}, projectors)[46011]["servant_list"]), 1)
        for command in (24009, 15009, "46011"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                accept_provider_updates(module, SimpleNamespace(_provider_updates={command: {}}), projectors)
        self.assertEqual(set(projectors), {46011})

    def test_growth_resource_and_shop_task_views_keep_all_chapter_chunks(self):
        first = {"id": 1030002, "clear_times": 1, "star_list": [1, 1, 1]}
        last = {"id": 1030103, "clear_times": 1, "star_list": [1, 0, 0]}
        records = [{"command": 24009, "values": {"user_chapter_list": [first]}},
                   {"command": 15009, "values": {"currency_list": []}},
                   {"command": 24009, "values": {"user_chapter_list": [last]}}]
        initial = deepcopy(records)
        plan = SimpleNamespace(_seed={"records": records})
        for module in (h07_character_growth, h07_local_resources, h07_station_shop):
            with self.subTest(module=module.__name__):
                values = module._seed_values(plan)
                self.assertEqual(values[24009]["user_chapter_list"], [first, last])
                self.assertEqual(values[15009], {"currency_list": []})
        self.assertEqual(records, initial)


if __name__ == "__main__":
    unittest.main()
