from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_chips as chips


def fixture():
    hero_ids = {chip[1] for chip in chips.rules.CHIPS.values() if chip[0] == 3}
    hero_ids.update(chip[1] for chip in chips.rules.CHIPS.values() if chip[0] == 4 and chip[2] == 5)
    return {50001: {field: [] for field in chips._FIELDS.values()},
            12009: {"user_level": 100}, 15009: {"currency_list": [{"id": 47, "num": 10000}]},
            14009: {"hero_info_list": [
                {"unlock": 1, "hero_base_info": {"id": hero, "level": 90, "star": 600,
                 "skill_intensify_attribute_list": [{"index": index, "level": 15} for index in (1, 2, 3)]},
                 "trust": {"level": 0, "exp": 0, "mood": 0}} for hero in sorted(hero_ids)],
                "archives": [{"archive_id": archive_id, "exp": 1000} for archive_id in chips.ARCHIVE_HERO_IDS]}}


class ChipTests(unittest.TestCase):
    @staticmethod
    def _hero_chip_pair():
        grouped = {}
        for chip_id, config in chips.rules.CHIPS.items():
            if config[0] == 3:
                grouped.setdefault((config[1], config[2]), []).append(chip_id)
        (hero_id, slot_id), chip_ids = next(
            (key, sorted(ids)) for key, ids in grouped.items() if len(ids) >= 2
        )
        return hero_id, slot_id, chip_ids[:2]

    def test_all_405_hero_chips_and_45_modules_use_configured_rules(self):
        values = fixture()
        own, balances, sources = deepcopy(values[14009]), {47: 100000}, {47: 15009}
        projector = chips.Projector(values)
        for chip, config in chips.rules.CHIPS.items():
            if config[0] not in (3, 4):
                continue
            tx = chips.make_transaction(50002, {"id": chip}, 100)
            projector.apply(tx, own, values, balances, sources)
        self.assertEqual(len(projector._provider["unlock_hero_chip"]), 405)
        self.assertEqual(len(projector._provider["unlock_reviser_chip"]), 45)
        self.assertEqual(balances[47], 100000 - sum(sum(cost[1] for cost in row[4])
                                                 for row in chips.rules.CHIPS.values()))
        self.assertEqual(values[50001], {field: [] for field in chips._FIELDS.values()})

    def test_module_star_level_attribute_and_favor_boundaries(self):
        values = fixture()
        for chip, config in chips.rules.CHIPS.items():
            if config[0] != 4:
                continue
            for condition_id in config[5]:
                kind, params = chips.rules.CONDITIONS[condition_id]
                hero_id, required = params
                candidate = deepcopy(values)
                hero = next(h for h in candidate[14009]['hero_info_list'] if h['hero_base_info']['id'] == hero_id)
                if kind == 1015:
                    hero['hero_base_info']['level'] = required - 1
                elif kind == 1026:
                    hero['hero_base_info']['star'] = required - 1
                elif kind == 1025:
                    hero['hero_base_info']['skill_intensify_attribute_list'] = [{'index': 1, 'level': required - 1}]
                elif kind == 1027:
                    aid = next(key for key, forms in chips.ARCHIVE_HERO_IDS.items() if hero_id in forms)
                    next(a for a in candidate[14009]['archives'] if a['archive_id'] == aid)['exp'] = 999
                    hero['trust']['level'] = 100  # Trust cannot substitute for favor.
                else:
                    self.fail(kind)
                if config[2] == 6:
                    candidate[50001]['unlock_reviser_chip'] = [config[1]] + [
                        key for key, row in chips.rules.CHIPS.items()
                        if row[0] == 4 and row[1] == config[1] and row[2] == 6 and key < chip]
                projector = chips.Projector(candidate)
                before = deepcopy(projector._provider)
                with self.subTest(chip=chip, condition=condition_id), self.assertRaisesRegex(ValueError, 'condition-unmet'):
                    projector.preview(chips.make_transaction(50002, {'id': chip}, 100),
                                      candidate[14009], candidate)
                self.assertEqual(projector._provider, before)

    def test_extra_module_requires_owned_base_and_target_hero(self):
        values = fixture()
        with self.assertRaises(ValueError):
            chips.Projector(values).preview(chips.make_transaction(50002, {'id': 128452}, 100), values[14009], values)
        values[50001]['unlock_reviser_chip'] = [128451]
        with self.assertRaisesRegex(ValueError, 'module-order-invalid'):
            chips.Projector(values).preview(chips.make_transaction(50002, {'id': 128453}, 100), values[14009], values)
        values[50001]['unlock_reviser_chip'] = [128451]
        next(h for h in values[14009]['hero_info_list'] if h['hero_base_info']['id'] == 1284)['unlock'] = 0
        with self.assertRaises(ValueError):
            chips.Projector(values).preview(chips.make_transaction(50002, {'id': 128452}, 100), values[14009], values)

    def test_paid_chip_insufficiency_is_atomic_duplicate_never_charges(self):
        values = fixture()
        chip, config = next((key, row) for key, row in chips.rules.CHIPS.items() if row[4])
        transaction = chips.make_transaction(50002, {'id': chip}, 100)
        projector = chips.Projector(values)
        balances, sources = {47: 0}, {47: 15009}
        before = deepcopy((projector._provider, values, balances, sources))
        with self.assertRaises(ValueError):
            projector.apply(transaction, values[14009], values, balances, sources)
        self.assertEqual((projector._provider, values, balances, sources), before)
        balances[47] = 1000
        projector.apply(transaction, values[14009], values, balances, sources)
        self.assertEqual(balances[47], 1000 - config[4][0][1])
        saved = deepcopy((projector._provider, balances, sources))
        projector.apply(transaction, values[14009], values, balances, sources)
        self.assertEqual((projector._provider, balances, sources), saved)

    def test_50018_installs_unlocked_hero_chip_and_replays_after_reopen(self):
        from v5_server.business import h07_role_transactions, h07_settings_store

        hero_id, slot_id, (chip_id, _other_chip_id) = self._hero_chip_pair()
        values = fixture()
        values[50001]["unlock_hero_chip"] = [chip_id]
        other_hero = next(candidate for candidate in chips._HERO_IDS if candidate != hero_id)
        values[50001]["hero_chip_state"] = [
            {"hero_id": hero_id, "secondary": [0, 0]},
            {"hero_id": other_hero, "secondary": [0, 0]},
        ]
        request = {"hero_id": hero_id, "slot_id": slot_id, "secondary": chip_id}
        transaction = chips.make_transaction(50018, request, 100)
        self.assertEqual(transaction, {
            "kind": "chip_install", "target_id": hero_id, "items": [],
            "timestamp": 100, "request": request,
        })
        self.assertEqual(chips.RPC_SPECS[50018], (
            "chip_install", "p50_pb.cs_50018", "p50_pb.sc_50019",
            {"hero_id", "slot_id", "secondary"}, set(),
        ))
        projector = chips.Projector(values)
        projector.apply(transaction, values[14009], values, {}, {})
        installed = projector.render_into({})[50001]
        projector.apply(transaction, values[14009], values, {}, {})
        self.assertEqual(projector.render_into({})[50001], installed)

        with tempfile.TemporaryDirectory() as temporary:
            settings_path = Path(temporary) / "settings.json"
            allowed_targets = chips.allowed_targets(values)

            def open_settings():
                return h07_settings_store.SettingsStore(
                    settings_path,
                    binding={
                        "session_config_sha256": "1" * 64,
                        "seed_sha256": "2" * 64,
                        "content_config_sha256": "3" * 64,
                    },
                    allowed_skins={}, allowed_scenes=set(), allowed_bgm=set(),
                    enable_daily_sign=True, allowed_daily_sign_reward_ids=set(),
                    enable_continuous_rewards=True,
                    allowed_seven_day_reward_ids=set(),
                    allowed_month_card_reward_ids=set(),
                    enable_role_transactions=True,
                    allowed_role_targets=allowed_targets,
                    allowed_role_item_ids={47},
                )

            store = open_settings()
            try:
                store.commit_role_transaction(transaction, expected_revision=0)
            finally:
                store.close()

            reopened = open_settings()
            try:
                saved = reopened.snapshot()
                self.assertEqual(saved["revision"], 1)
                overlays = {}
                h07_role_transactions.project_role_transactions(
                    values, saved, 101, {}, {}, provider_overlays=overlays,
                    provider_commands={chips.PROVIDER_COMMAND},
                )
                self.assertEqual(overlays[50001]["hero_chip_state"], [
                    {"hero_id": hero_id, "secondary": [chip_id, 0]},
                    {"hero_id": other_hero, "secondary": [0, 0]},
                ])
            finally:
                reopened.close()

    def test_50018_accepts_every_configured_hero_chip_slot_pair(self):
        values = fixture()
        hero_chip_ids = [chip_id for chip_id, config in chips.rules.CHIPS.items()
                         if config[0] == 3]
        values[50001]["unlock_hero_chip"] = hero_chip_ids
        checked = 0
        for chip_id in hero_chip_ids:
            config = chips.rules.CHIPS[chip_id]
            hero_id, slot_id = config[1], config[2]
            request = {"hero_id": hero_id, "slot_id": slot_id, "secondary": chip_id}
            with self.subTest(chip_id=chip_id):
                transaction = chips.make_transaction(50018, request, 100)
                self.assertIsNotNone(transaction)
                chips.validate_intent(transaction)
                projector = chips.Projector(values)
                projector.apply(transaction, values[14009], values, {}, {})
                self.assertEqual(projector.render_into({})[50001]["hero_chip_state"], [{
                    "hero_id": hero_id, "secondary": [chip_id],
                }])
            checked += 1
        self.assertEqual(checked, 405)

    def test_50018_replaces_slot_idempotently_without_reordering_other_slots(self):
        hero_id, slot_id, (first_chip, second_chip) = self._hero_chip_pair()
        values = fixture()
        values[50001]["unlock_hero_chip"] = [first_chip, second_chip]
        own = values[14009]
        projector = chips.Projector(values)
        balances, sources = {}, {}

        for chip_id in (first_chip, second_chip):
            tx = chips.make_transaction(50018, {
                "hero_id": hero_id, "slot_id": slot_id, "secondary": chip_id,
            }, 100)
            projector.apply(tx, own, values, balances, sources)
        repeat = chips.make_transaction(50018, {
            "hero_id": hero_id, "slot_id": slot_id, "secondary": second_chip,
        }, 100)
        projector.apply(repeat, own, values, balances, sources)
        provider = projector.render_into({})[50001]
        self.assertEqual(provider["hero_chip_state"], [{
            "hero_id": hero_id, "secondary": [second_chip],
        }])
        self.assertEqual((balances, sources), ({}, {}))

    def test_zero_placeholders_are_accepted_preserved_and_reused_per_role_type(self):
        grouped = {}
        for chip_id, config in chips.rules.CHIPS.items():
            if config[0] == 3:
                grouped.setdefault((config[1], config[2]), []).append(chip_id)
        (hero_id, slot_id), choices = next(
            (key, sorted(ids)) for key, ids in grouped.items()
            if len(ids) >= 2 and sum(candidate_hero == key[0] for candidate_hero, _slot in grouped) >= 2
        )
        other_slot, other_slot_chip = next(
            (slot, sorted(ids)[0]) for (candidate_hero, slot), ids in grouped.items()
            if candidate_hero == hero_id and slot != slot_id
        )
        other_hero, other_chip = next(
            (candidate_hero, sorted(ids)[0]) for (candidate_hero, _slot), ids in grouped.items()
            if candidate_hero != hero_id
        )
        first_chip, replacement_chip = choices[:2]
        values = fixture()
        values[50001]["unlock_hero_chip"] = [
            first_chip, replacement_chip, other_slot_chip, other_chip,
        ]
        original_state = [
            {"hero_id": hero_id, "secondary": [0, first_chip, 0, other_slot_chip, 0]},
            {"hero_id": other_hero, "secondary": [0, other_chip, 0]},
        ]
        values[50001]["hero_chip_state"] = deepcopy(original_state)
        projector = chips.Projector(values)
        tx = chips.make_transaction(50018, {
            "hero_id": hero_id, "slot_id": slot_id, "secondary": replacement_chip,
        }, 100)
        projector.apply(tx, values[14009], values, {}, {})
        state = projector.render_into({})[50001]["hero_chip_state"]
        self.assertEqual(state, [
            {"hero_id": hero_id, "secondary": [0, replacement_chip, 0, other_slot_chip, 0]},
            original_state[1],
        ])

        zero_state = deepcopy(original_state)
        zero_state[0]["secondary"] = [0, 0, 0, other_slot_chip, 0]
        values[50001]["hero_chip_state"] = zero_state
        # ChipData.InitData skips zero values and rebuilds the installed map
        # from each nonzero chip's configured role_type_id.
        zero_projector = chips.Projector(values)
        zero_projector.apply(tx, values[14009], values, {}, {})
        self.assertEqual(zero_projector.render_into({})[50001]["hero_chip_state"][0]["secondary"],
                         [replacement_chip, 0, 0, other_slot_chip, 0])

    def test_50018_unloads_only_configured_slot_and_preserves_zero_placeholders(self):
        hero_id, slot_id, (installed_chip, _replacement_chip) = self._hero_chip_pair()
        other_slot = next(slot for slot in chips._HERO_SLOTS[hero_id] if slot != slot_id)
        other_slot_chip = next(chip for chip, config in chips.rules.CHIPS.items()
                               if config[0] == 3 and config[1] == hero_id and config[2] == other_slot)
        values = fixture()
        values[50001]["unlock_hero_chip"] = [installed_chip, other_slot_chip]
        initial_state = [{"hero_id": hero_id,
                          "secondary": [0, installed_chip, 0, other_slot_chip, 0]}]
        values[50001]["hero_chip_state"] = deepcopy(initial_state)
        projector = chips.Projector(values)
        balances, sources = {}, {}
        transaction = chips.make_transaction(50018, {
            "hero_id": hero_id, "slot_id": slot_id, "secondary": 0,
        }, 100)
        self.assertIsNotNone(transaction)
        projector.apply(transaction, values[14009], values, balances, sources)
        expected = [{"hero_id": hero_id,
                     "secondary": [0, 0, 0, other_slot_chip, 0]}]
        self.assertEqual(projector.render_into({})[50001]["hero_chip_state"], expected)

        projector.apply(transaction, values[14009], values, balances, sources)
        self.assertEqual(projector.render_into({})[50001]["hero_chip_state"], expected)
        self.assertEqual((balances, sources), ({}, {}))

        no_target_slot = deepcopy(expected)
        no_op = chips.Projector({50001: {**values[50001], "hero_chip_state": no_target_slot}})
        no_op.apply(transaction, values[14009], values, {}, {})
        self.assertEqual(no_op.render_into({})[50001]["hero_chip_state"], no_target_slot)

    def test_50018_rejects_unowned_chip_wrong_slot_and_unowned_hero_atomically(self):
        hero_id, slot_id, (chip_id, other_chip) = self._hero_chip_pair()
        values = fixture()
        values[50001]["unlock_hero_chip"] = [chip_id, other_chip]
        wrong_slot = next(slot for slot in chips._HERO_SLOTS[hero_id] if slot != slot_id) \
            if len(chips._HERO_SLOTS[hero_id]) > 1 else slot_id + 1
        for request in (
            {"hero_id": hero_id, "slot_id": wrong_slot, "secondary": chip_id},
            {"hero_id": hero_id, "slot_id": slot_id, "secondary": 0xFFFFFFFF},
            {"hero_id": hero_id, "slot_id": slot_id, "secondary": True},
            {"hero_id": hero_id, "slot_id": slot_id, "secondary": chip_id, "extra": 1},
        ):
            self.assertIsNone(chips.make_transaction(50018, request, 100))

        tx = chips.make_transaction(50018, {
            "hero_id": hero_id, "slot_id": slot_id, "secondary": chip_id,
        }, 100)
        values[50001]["unlock_hero_chip"].remove(chip_id)
        projector = chips.Projector(values)
        balances, sources = {47: 50}, {47: 15009}
        before = deepcopy((projector._provider, values, balances, sources))
        with self.assertRaisesRegex(ValueError, "chip-unowned"):
            projector.apply(tx, values[14009], values, balances, sources)
        self.assertEqual((projector._provider, values, balances, sources), before)

        values[50001]["unlock_hero_chip"].append(chip_id)
        hero = next(row for row in values[14009]["hero_info_list"]
                    if row["hero_base_info"]["id"] == hero_id)
        hero["unlock"] = 0
        before = deepcopy((projector._provider, values, balances, sources))
        with self.assertRaisesRegex(ValueError, "hero-unowned"):
            projector.apply(tx, values[14009], values, balances, sources)
        self.assertEqual((projector._provider, values, balances, sources), before)

    def test_provider_rejects_duplicate_or_incompatible_installed_state(self):
        hero_id, slot_id, (chip_id, other_chip) = self._hero_chip_pair()
        values = fixture()
        values[50001]["unlock_hero_chip"] = [chip_id, other_chip]
        values[50001]["hero_chip_state"] = [{
            "hero_id": hero_id, "secondary": [chip_id, other_chip],
        }]
        with self.assertRaisesRegex(ValueError, "provider-invalid"):
            chips.Projector(values).preview(
                chips.make_transaction(50018, {
                    "hero_id": hero_id, "slot_id": slot_id, "secondary": chip_id,
                }, 100), values[14009], values,
            )

    def test_user_level_and_unrestored_conditions(self):
        for chip, config in chips.rules.CHIPS.items():
            if config[0] not in (1, 2):
                continue
            values = fixture()
            kind, params = chips.rules.CONDITIONS[config[3]]
            transaction = chips.make_transaction(50002, {'id': chip}, 100)
            if kind == 1014:
                values[12009]['user_level'] = params[0] - 1
                with self.assertRaises(ValueError):
                    chips.Projector(values).preview(transaction, values[14009], values)
                values[12009]['user_level'] += 1
                trial, own, costs, refunds = chips.Projector(values).preview(transaction, values[14009], values)
                self.assertIn(chip, trial._provider[chips._FIELDS[config[0]]])
                self.assertEqual((costs, refunds), ({}, {}))
            else:
                with self.assertRaisesRegex(ValueError, 'condition-unsupported'):
                    chips.Projector(values).preview(transaction, values[14009], values)

    def test_bad_requests_and_detached_or_shared_preview_isolation(self):
        values = fixture()
        chip = next(key for key, config in chips.rules.CHIPS.items() if config[0] == 3)
        for request in ({}, {'id': True}, {'id': 0}, {'id': 999999}, {'id': chip, 'cost': 0}, None):
            self.assertIsNone(chips.make_transaction(50002, request, 100))
        for shared in (False, True):
            before = deepcopy(values)
            projector = chips.Projector(values)
            original_provider = deepcopy(projector._provider)
            trial, own, _, _ = projector.preview(chips.make_transaction(50002, {'id': chip}, 100),
                                                values[14009], values, shared=shared)
            self.assertIs(own, values[14009]) if shared else self.assertIsNot(own, values[14009])
            trial._provider['unlock_hero_chip'].append(999)
            rendered = projector.render_into({})
            rendered[50001]['unlock_hero_chip'].append(999)
            self.assertEqual(projector._provider, original_provider)
            self.assertEqual(values, before)

    def test_invalid_provider_and_duplicate_attribute_cannot_pass(self):
        values = fixture()
        chip = 128452
        values[50001]['unlock_reviser_chip'] = [128451]
        hero = next(row for row in values[14009]['hero_info_list'] if row['hero_base_info']['id'] == 1284)
        hero['hero_base_info']['skill_intensify_attribute_list'] = [
            {'index': 1, 'level': 30}, {'index': 1, 'level': 30}]
        with self.assertRaisesRegex(ValueError, 'attribute-state-invalid'):
            chips.Projector(values).preview(chips.make_transaction(50002, {'id': chip}, 100), values[14009], values)
        for invalid in ([{}], [True], [128451, 128451], [999999]):
            values[50001]['unlock_reviser_chip'] = invalid
            with self.assertRaisesRegex(ValueError, 'provider-invalid'):
                chips.Projector(values).preview(chips.make_transaction(50002, {'id': chip}, 100), values[14009], values)

    def test_task_only_replay_does_not_revalidate_archive_gates_against_seed(self):
        from v5_server.business.h07_task_rewards import TaskProjector
        values = fixture()
        for archive in values[14009]['archives']:
            archive['exp'] = 0
        task_projector = TaskProjector(values)
        # The account projector validates the current earned favor separately;
        # task replay deliberately has the old seed archive and no chip effects.
        before = deepcopy((task_projector.tasks, task_projector._growth_own))
        tx = chips.make_transaction(50002, {'id': 128451}, 100)
        self.assertEqual(task_projector.observe_transaction(tx), [])
        self.assertEqual((task_projector.tasks, task_projector._growth_own), before)


if __name__ == '__main__':
    unittest.main()
