from copy import deepcopy
import unittest

from v5_server.business import h08_dorm_preferences as dorm


def _values(*, lock=0, careers=None, entrust=None, dorm_rows=None,
            idol_positions=None, idol_provider=True, owned_unlock=1):
    return {
        14009: {"hero_info_list": [
            {"hero_base_info": {"id": 101}, "unlock": owned_unlock},
        ]},
        58001: {
            "backhome_hero": [
                {"archives_id": 501, "hero_id": 101, "fatigue": 50,
                 "feed_times": 0, "total_feed_times": 4, "is_lock": lock},
            ],
            "canteens": [{
                "id": 4,
                "careers": [] if careers is None else careers,
                "entrust": [] if entrust is None else entrust,
                "signature_dish": [], "accruing_earnings": 0,
            }],
            "dorm": [] if dorm_rows is None else dorm_rows,
            "furnitures": [{"furniture_id": 952201, "num": 7, "give_num": 0}],
            "extra_provider_metadata": {"keep": ["furniture", "canteen", "room"]},
        },
        **({58169: {"hero_pos_list": [] if idol_positions is None else idol_positions}}
           if idol_provider else {}),
    }


def _transaction(lock_type=1, hero_id=101):
    return {
        "kind": "dorm_hero_lock", "target_id": hero_id, "items": [],
        "timestamp": 100, "request": {"hero_id": hero_id, "type": lock_type},
    }


def _skin_values(*, hero_id=1011, skin_id=1011, setting=None):
    own_hero = {
        "hero_base_info": {"id": hero_id}, "unlock": 1,
        "unlocked_skin": [{"skin_id": skin_id, "time": 1}],
    }
    backhome = {
        "archives_id": hero_id + 10000, "hero_id": hero_id,
        "fatigue": 50, "feed_times": 0, "total_feed_times": 0,
        "is_lock": 0,
    }
    provider = {
        "backhome_hero": [backhome], "canteens": [], "dorm": [],
        "furnitures": [{"furniture_id": 952201, "num": 4}],
        "extra_provider_metadata": {"preserve": True},
    }
    if setting is not None:
        provider["hero_setting"] = setting
    return {14009: {"hero_info_list": [own_hero]}, 58001: provider}


def _skin_transaction(*, hero_id=1011, skin_id=1011, source=1):
    return {
        "kind": "dorm_hero_skin", "target_id": hero_id, "items": [],
        "timestamp": 100,
        "request": {"hero_id": hero_id, "skin_id": skin_id, "source": source},
    }


class DormHeroLockContractTests(unittest.TestCase):
    def test_wire_contract_and_frozen_enum_evidence(self):
        self.assertEqual(dorm.RPC_SPECS[58218], (
            "dorm_hero_lock", "p58_pb.cs_58218", "p58_pb.sc_58219",
            {"hero_id", "type"}, set(),
        ))
        self.assertEqual(dorm.LOCK_TYPES, {0, 1})
        self.assertEqual(dorm.RULES_DOCUMENT["wire"]["request_types"], {
            "0": "DormConst.LOCK_HERO_FOR_FEATURE.NONE",
            "1": "DormConst.LOCK_HERO_FOR_FEATURE.LOCK_FOR_IDOL_TRAINING",
        })
        self.assertEqual(len(dorm.RULES_SHA256), 64)

    def test_seed_factory_requires_owned_unlocked_matching_out_dorm_hero(self):
        values = _values()
        self.assertEqual(dorm.make_transaction_from_seed(58218, {
            "hero_id": 101, "type": 1,
        }, 100, values), _transaction(1))
        self.assertEqual(dorm.allowed_targets(values), {
            "dorm_hero_lock": {101}, "dorm_hero_skin": set(),
        })

        for command, request, now in (
            (True, {"hero_id": 101, "type": 1}, 100),
            (58218, {"hero_id": True, "type": 1}, 100),
            (58218, {"hero_id": 101, "type": True}, 100),
            (58218, {"hero_id": 101, "type": 2}, 100),
            (58218, {"hero_id": 0, "type": 0}, 100),
            (58218, {"hero_id": 101, "type": 1, "extra": 0}, 100),
            (58218, {"hero_id": 101, "type": 1}, 0),
            (58218, {"hero_id": 101, "type": 1}, 2**32),
        ):
            self.assertIsNone(dorm.make_transaction(command, request, now))
        self.assertIsNone(dorm.make_transaction_from_seed(
            58218, {"hero_id": 101, "type": 1}, 100, _values(owned_unlock=0),
        ))
        self.assertEqual(dorm.allowed_targets(_values(owned_unlock=0)), {
            "dorm_hero_lock": set(), "dorm_hero_skin": set(),
        })
        self.assertIsNone(dorm.make_transaction_from_seed(
            58218, {"hero_id": 999, "type": 1}, 100, values,
        ))
        self.assertEqual(dorm.allowed_targets({}), {
            "dorm_hero_lock": set(), "dorm_hero_skin": set(),
        })

        duplicate_locked = _values()
        duplicate_locked[14009]["hero_info_list"].append({
            "hero_base_info": {"id": 101}, "unlock": 0,
        })
        self.assertIsNone(dorm.make_transaction_from_seed(
            58218, {"hero_id": 101, "type": 1}, 100, duplicate_locked,
        ))
        self.assertEqual(dorm.allowed_targets(duplicate_locked), {
            "dorm_hero_lock": set(), "dorm_hero_skin": set(),
        })

    def test_lock_and_unlock_patch_only_is_lock_without_costs_or_task_effects(self):
        values = _values()
        original = deepcopy(values)
        own = values[14009]
        balances, sources = {2: 77, 952201: 7}, {2: 15009, 952201: 58001}
        projector = dorm.Projector(values)

        self.assertEqual(projector.apply(_transaction(1), own, values, balances, sources), [])
        locked = projector.render_into(deepcopy(values))
        expected = deepcopy(original)
        expected[58001]["backhome_hero"][0]["is_lock"] = 1
        self.assertEqual(locked, expected)
        self.assertEqual((own, balances, sources), (original[14009], {2: 77, 952201: 7},
                                                     {2: 15009, 952201: 58001}))

        unlock = _transaction(0)
        self.assertEqual(projector.apply(unlock, own, locked, balances, sources), [])
        unlocked = projector.render_into(deepcopy(locked))
        self.assertEqual(unlocked[58001]["backhome_hero"][0]["is_lock"], 0)
        self.assertEqual(unlocked[58001]["furnitures"], original[58001]["furnitures"])
        self.assertEqual(unlocked[58001]["extra_provider_metadata"],
                         original[58001]["extra_provider_metadata"])
        self.assertTrue(dorm.RESULT_ONLY_RESPONSE)
        self.assertFalse(dorm.NOTIFY_PROVIDER)
        self.assertTrue(dorm.NO_TASK_EFFECT)

    def test_same_value_is_successful_noop_and_does_not_append_a_patch(self):
        values = _values(lock=1)
        transaction = _transaction(1)
        projector = dorm.Projector(values)
        before = deepcopy(projector.__dict__)
        trial, own, costs, refunds = projector.preview(transaction, values[14009], values)
        self.assertEqual(trial._lock_by_hero, {})
        self.assertEqual((own, costs, refunds), (values[14009], {}, {}))
        self.assertEqual(projector.apply(transaction, values[14009], values, {}, {}), [])
        self.assertEqual(projector.__dict__, before)
        self.assertEqual(projector.render_into(deepcopy(values)), values)

    def test_field_overlay_preserves_interleaved_furniture_and_dorm_data(self):
        values = _values()
        projector = dorm.Projector(values)
        projector.apply(_transaction(1), values[14009], values, {}, {})
        intervening = deepcopy(values)
        intervening[58001]["furnitures"][0]["num"] = 2
        intervening[58001]["backhome_hero"].append({
            "archives_id": 777, "hero_id": 202, "fatigue": 0,
            "feed_times": 0, "total_feed_times": 0, "is_lock": 0,
        })
        intervening[58001]["canteens"][0]["accruing_earnings"] = 41
        expected = deepcopy(intervening)
        expected[58001]["backhome_hero"][0]["is_lock"] = 1
        self.assertEqual(projector.render_into(intervening), expected)

    def test_all_known_occupancies_and_unknown_status_inputs_fail_closed(self):
        occupied = (
            _values(careers=[{"type": 2, "hero_id": 101}]),
            _values(entrust=[{"pos": 1, "id": 8, "hero_list": [501]}]),
            _values(dorm_rows=[{"id": 5, "archives_id": [501]}]),
            _values(idol_positions=[{"hero_id": 101, "pos": 1}]),
            _values(idol_positions=[{"hero_id": 501, "pos": 1}]),
        )
        for values in occupied:
            with self.subTest(values=values):
                self.assertIsNone(dorm.make_transaction_from_seed(
                    58218, {"hero_id": 101, "type": 1}, 100, values,
                ))
                self.assertEqual(dorm.allowed_targets(values), {
                    "dorm_hero_lock": set(), "dorm_hero_skin": set(),
                })
                with self.assertRaises(ValueError):
                    dorm.Projector(values).preview(_transaction(1), values[14009], values)

        for values in (
            _values(idol_provider=False),
            {14009: _values()[14009], 58001: {"backhome_hero": [], "canteens": [], "dorm": []}},
        ):
            self.assertIsNone(dorm.make_transaction_from_seed(
                58218, {"hero_id": 101, "type": 1}, 100, values,
            ))
            self.assertEqual(dorm.allowed_targets(values), {
                "dorm_hero_lock": set(), "dorm_hero_skin": set(),
            })

    def test_schema_repeated_omissions_are_empty_but_wrong_types_are_unknown(self):
        values = _values()
        values[58001]["canteens"] = [{"id": 4, "entrust": [{"id": 8}]}]
        values[58001]["dorm"] = [{"id": 5}]
        values[58169] = {}
        self.assertEqual(dorm.make_transaction_from_seed(
            58218, {"hero_id": 101, "type": 1}, 100, values,
        ), _transaction(1))

        values[58001]["dorm"][0]["archives_id"] = None
        self.assertIsNone(dorm.make_transaction_from_seed(
            58218, {"hero_id": 101, "type": 1}, 100, values,
        ))

    def test_intent_and_current_provider_must_remain_well_formed(self):
        good = _transaction(1)
        dorm.validate_intent(good)
        for malformed in (
            dict(good, target_id=102),
            dict(good, request={"hero_id": 101, "type": 2}),
            dict(good, items=[{"id": 2, "num": 1}]),
            dict(good, timestamp=True),
        ):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                dorm.validate_intent(malformed)

        for provider in (
            {"backhome_hero": [], "canteens": [], "dorm": []},
            {"backhome_hero": [{"archives_id": 501, "hero_id": 101, "is_lock": 4}],
             "canteens": [], "dorm": []},
            {"backhome_hero": [{"archives_id": 501, "hero_id": 101, "is_lock": 0}],
             "canteens": [{"careers": [], "entrust": None}], "dorm": []},
        ):
            values = _values()
            values[58001] = provider
            self.assertIsNone(dorm.make_transaction_from_seed(
                58218, {"hero_id": 101, "type": 1}, 100, values,
            ))
            self.assertEqual(dorm.allowed_targets(values), {
                "dorm_hero_lock": set(), "dorm_hero_skin": set(),
            })

    def test_replay_merge_is_field_scoped_and_cold_replay_matches_warm_result(self):
        values = _values()
        own = values[14009]
        first = _transaction(1)
        second = _transaction(0)

        warm = dorm.Projector(values)
        self.assertEqual(warm._provider, values[58001])
        self.assertEqual(warm.apply(first, own, values, {}, {}), [])
        after_first = deepcopy(values)
        warm.replay_into(after_first)
        self.assertEqual(after_first[58001]["backhome_hero"][0]["is_lock"], 1)
        self.assertEqual(warm.apply(second, own, after_first, {}, {}), [])
        expected = deepcopy(values)
        warm.replay_into(expected)

        cold = dorm.Projector(values)
        self.assertEqual(cold.apply(first, own, values, {}, {}), [])
        first_view = deepcopy(values)
        cold.replay_into(first_view)
        self.assertEqual(cold.apply(second, own, first_view, {}, {}), [])
        cold_result = deepcopy(values)
        cold.replay_into(cold_result)
        self.assertEqual(cold_result, expected)

    def test_skin_change_upserts_only_hero_setting_and_keeps_metadata(self):
        values = _skin_values()
        original = deepcopy(values)
        transaction = _skin_transaction(source=dorm.SKIN_SOURCE_VIEW)
        self.assertEqual(dorm.make_transaction(58126, transaction["request"], 100),
                         transaction)
        self.assertEqual(dorm.make_transaction_from_seed(
            58126, transaction["request"], 100, values,
        ), transaction)
        projector = dorm.Projector(values)
        self.assertEqual(projector.apply(transaction, values[14009], values, {}, {}), [])
        changed = projector.render_into(deepcopy(values))
        expected = deepcopy(original)
        expected[58001]["hero_setting"] = [{"hero_id": 1011, "skin_id": 1011}]
        self.assertEqual(changed, expected)
        self.assertEqual(values, original)
        self.assertTrue(dorm.RESULT_ONLY_RESPONSE)
        self.assertFalse(dorm.NOTIFY_PROVIDER)
        self.assertTrue(dorm.NO_TASK_EFFECT)

    def test_skin_update_and_same_value_noop(self):
        values = _skin_values(
            hero_id=1020, skin_id=1020,
            setting=[{"hero_id": 1020, "skin_id": 1020}],
        )
        # The alternate configured skin is owned for this focused current-value check.
        values[14009]["hero_info_list"][0]["unlocked_skin"].append(
            {"skin_id": 102003, "time": 1},
        )
        update = _skin_transaction(hero_id=1020, skin_id=102003,
                                   source=dorm.SKIN_SOURCE_FURNITURE)
        projector = dorm.Projector(values)
        self.assertEqual(projector.apply(update, values[14009], values, {}, {}), [])
        changed = projector.render_into(deepcopy(values))
        self.assertEqual(changed[58001]["hero_setting"], [
            {"hero_id": 1020, "skin_id": 102003},
        ])

        same = dorm.Projector(changed)
        before = deepcopy(same.__dict__)
        same_value = _skin_transaction(hero_id=1020, skin_id=102003)
        same.apply(same_value, changed[14009], changed, {}, {})
        self.assertEqual(same.__dict__, before)
        self.assertEqual(same.render_into(deepcopy(changed)), changed)

    def test_skin_invalid_source_ownership_or_cfg_pair_rejects_without_writes(self):
        values = _skin_values()
        for request in (
            {"hero_id": 1011, "skin_id": 1011, "source": 0},
            {"hero_id": 1011, "skin_id": 1011, "source": 3},
            {"hero_id": 1011, "skin_id": 999999, "source": 1},
            {"hero_id": 1012, "skin_id": 1011, "source": 1},
            {"hero_id": 1011, "skin_id": 1012, "source": 1},
        ):
            with self.subTest(request=request):
                self.assertIsNone(dorm.make_transaction(58126, request, 100))
        bad_provider = deepcopy(values)
        bad_provider[58001]["hero_setting"] = None
        self.assertIsNone(dorm.make_transaction_from_seed(
            58126, _skin_transaction()["request"], 100, bad_provider,
        ))

    def test_allowed_targets_validate_lock_and_skin_sources_independently(self):
        skin_without_idol_provider = _skin_values()
        self.assertEqual(dorm.allowed_targets(skin_without_idol_provider), {
            "dorm_hero_lock": set(), "dorm_hero_skin": {1011},
        })

        lock_with_malformed_skin_rows = _values()
        lock_with_malformed_skin_rows[14009]["hero_info_list"][0]["unlocked_skin"] = None
        lock_with_malformed_skin_rows[58001]["hero_setting"] = None
        self.assertEqual(dorm.allowed_targets(lock_with_malformed_skin_rows), {
            "dorm_hero_lock": {101}, "dorm_hero_skin": set(),
        })

    def test_skin_and_lock_replay_interleave_without_mutating_borrowed_provider(self):
        values = _skin_values()
        original_provider = values[58001]
        projector = dorm.Projector(values)
        skin = _skin_transaction()
        self.assertEqual(projector.apply(skin, values[14009], values, {}, {}), [])
        # An unrelated update occurs between the two overlay operations.
        values[58001]["furnitures"][0]["num"] = 8
        lock = _transaction(1, hero_id=1011)
        # The lock occupancy fixture is made complete and identifies the same hero.
        values[58169] = {"hero_pos_list": []}
        self.assertEqual(projector.apply(lock, values[14009], values, {}, {}), [])
        expected = deepcopy(values)
        expected[58001]["hero_setting"] = [{"hero_id": 1011, "skin_id": 1011}]
        expected[58001]["backhome_hero"][0]["is_lock"] = 1
        replay_input = deepcopy(values)
        borrowed_provider = replay_input[58001]
        replayed = projector.replay_into(replay_input)
        self.assertEqual(replayed, expected)
        self.assertEqual(borrowed_provider, values[58001])

        cold = dorm.Projector(values)
        cold.apply(skin, values[14009], values, {}, {})
        cold.apply(lock, values[14009], values, {}, {})
        cold_result = cold.render_into(deepcopy(values))
        self.assertEqual(cold_result, expected)


if __name__ == "__main__":
    unittest.main()
