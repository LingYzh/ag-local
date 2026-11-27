"""Transient RogueTeam acquisition facts and actual-gain hook tests."""
from copy import deepcopy
import json
import random
import unittest

from tests.network import test_h09_rogueteam_configured_rewards as configured
from tests.network.test_h09_rogueteam_pool301 import _fresh_run, _load_codec
from v5_server.business import (
    h09_rogueteam_event_data as event_data,
    h09_rogueteam_events as events,
    h09_rogueteam_outside as outside,
    h09_rogueteam_pool301 as pool301,
    h09_rogueteam_run_facts as run_facts,
    h09_rogueteam_task_data as catalog,
    h09_rogueteam_tactics as tactics,
)
from v5_server.business.h09_rogueteam_rules import ITEMS


def _decode_history(history):
    return [
        (command, body)
        for window in history
        for command, _message, body in window['decoded']
    ]


class RogueRunFactsTests(unittest.TestCase):
    def test_real_pool_effects_count_only_actual_gain_through_spend_and_wipe(self):
        active = _fresh_run(attrs_override={6: 100})
        original = deepcopy(active)
        candidate = run_facts.begin(active)
        self.assertEqual(candidate[run_facts.GOLD_KEY], 0)

        # Immediate +50% (attr-mod path) and two room-enter bonuses (add-attr path).
        for relic_id in (1310005, 1310002, 1310003, 1310045):
            pool301.apply_relic_acquisition(candidate, relic_id, frozenset())
        gold_delta, _mutated = pool301.apply_room_enter_effects(candidate, 102, 5)
        self.assertEqual(gold_delta, 75)
        self.assertEqual(candidate['attrs'][6], 225)
        self.assertEqual(candidate[run_facts.GOLD_KEY], 125)

        # Re-entering the same node is idempotent, while spending is not a gain.
        self.assertEqual(pool301.apply_room_enter_effects(candidate, 102, 5)[0], 0)
        self.assertEqual(candidate[run_facts.GOLD_KEY], 125)
        self.assertEqual(pool301._add_attr(candidate, 6, -40), -40)
        self.assertEqual(candidate['attrs'][6], 185)
        self.assertEqual(candidate[run_facts.GOLD_KEY], 125)

        # Native disaster effect clears the wallet, but not the acquisition fact.
        pool301.apply_room_finish_effects(
            candidate, 302, 11,
            prior_owned=set(candidate['other_items']),
            collection=frozenset(),
        )
        self.assertEqual(candidate['attrs'][6], 0)
        self.assertEqual(candidate[run_facts.GOLD_KEY], 125)

        after, gold_gain = run_facts.strip(candidate)
        self.assertNotIn(run_facts.GOLD_KEY, after)
        self.assertEqual(gold_gain, 125)
        self.assertNotIn(run_facts.GOLD_KEY, active)
        self.assertEqual(active, original)
        task_facts, items, entered = run_facts.facts(active, after, [], gold_gain)
        self.assertEqual(task_facts['gold_gain'], 125)
        self.assertEqual(items, [])
        self.assertEqual(entered, [])

    def test_real_event_gold_effect_and_forbidden_positive_gains(self):
        active = _fresh_run(attrs_override={6: 40})
        candidate = run_facts.begin(active)
        events.execute_option_effects(candidate, 100001)
        self.assertEqual(candidate['attrs'][6], 340)
        self.assertEqual(candidate[run_facts.GOLD_KEY], 300)

        root_event = min(outside.ILLUSTRATED_EVENT_IDS)
        events.record_entered_event(candidate, root_event)
        events.record_entered_event(candidate, 999999)
        after, gold_gain = run_facts.strip(candidate)
        snapshot = (deepcopy(active), deepcopy(after))
        task_facts, _items, entered = run_facts.facts(active, after, [], gold_gain)
        self.assertEqual(task_facts['gold_gain'], 300)
        self.assertEqual(entered, [root_event])
        self.assertEqual((active, after), snapshot)

        # attr 26 forbids positive gains through event, immediate pool, and room hooks.
        blocked = run_facts.begin(_fresh_run(attrs_override={6: 40, 26: 1}))
        events.execute_option_effects(blocked, 100001)
        self.assertEqual(blocked['attrs'][6], 40)
        self.assertEqual(blocked[run_facts.GOLD_KEY], 0)

        blocked_pool = run_facts.begin(_fresh_run(attrs_override={6: 40, 26: 1}))
        pool301.apply_relic_acquisition(blocked_pool, 1310005, frozenset())
        pool301.apply_relic_acquisition(blocked_pool, 1310002, frozenset())
        self.assertEqual(pool301.apply_room_enter_effects(blocked_pool, 102, 5)[0], 0)
        self.assertEqual(blocked_pool['attrs'][6], 40)
        self.assertEqual(blocked_pool[run_facts.GOLD_KEY], 0)

    def test_cold_configured_tape_frames_count_opt1_not_upgrade_remove_or_88205(self):
        codec = _load_codec()
        driver = configured._ConfiguredRewardDriver(codec, seed=731)
        history, _identity, _packets = driver.fight_battle_until_win(
            102, branch='program', quality=1,
        )
        decoded = _decode_history(history)
        cold_frames = json.loads(json.dumps(decoded, ensure_ascii=True, allow_nan=False))
        cold_snapshot = deepcopy(cold_frames)

        # These are real Codec-decoded outputs from the configured Tape helper.
        programs, illustrated = run_facts.acquisitions(cold_frames)
        self.assertTrue(programs)
        self.assertEqual(programs, [programs[0]])
        self.assertIn(programs[0], {row['id'] for row in driver.state['treasures']})
        self.assertEqual(cold_frames, cold_snapshot)

        # Replaying the same native opt1 row in a later acquisition counts twice;
        # rare-upgrade opt3, remove opt2, and 88205 presentation frames do not.
        driver_again = configured._ConfiguredRewardDriver(codec, seed=731)
        history_again, _identity_again, _packets_again = driver_again.fight_battle_until_win(
            102, branch='program', quality=1,
        )
        repeated = json.loads(json.dumps(_decode_history(history_again), ensure_ascii=True))
        self.assertEqual(run_facts.acquisitions(repeated)[0], programs)

        upgrade_state = _fresh_run()
        upgrade_state['treasures'] = [{'id': programs[0], 'rare': 1}]
        upgrade_rows, _upgrade_ops = pool301._upgrade_tactical_treasures(
            upgrade_state, 1, 1310022, [programs[0]],
        )
        relic_id = next(
            ident for ident in event_data.POOL302_IDS
            if ITEMS[str(ident)]['sub_type'] == 2
        )
        removed_state = _fresh_run()
        events.apply_negative_relic_acquisition(removed_state, relic_id)
        events.remove_owned_relic(removed_state, relic_id)
        self.assertNotIn(relic_id, removed_state['other_items'])
        tactic_id = catalog.TACTIC_IDS[0]
        non_acquisition_rows = upgrade_rows + [
            {'opt': 2, 'treasure_list': [], 'other_list': [relic_id]},
            {'opt': 1, 'other_list': [tactic_id]},
        ]
        mixed = cold_frames + repeated + [(88021, {'item_list': non_acquisition_rows})]
        parsed_programs, items = run_facts.acquisitions(mixed)
        self.assertEqual(parsed_programs, [programs[0], programs[0]])
        self.assertEqual(items, [programs[0]])
        self.assertNotIn(tactic_id, items)
        self.assertEqual(run_facts.acquisitions([(88021, {'item_list': []})]), ([], []))

    def test_tactic_facts_require_a_real_first_activation_pair(self):
        camp = 1
        camp_programs = [
            ident for ident in catalog.PROGRAM_IDS
            if camp in catalog.get_program(ident)['camp']
        ]
        before_rows = [{'id': ident, 'rare': 1} for ident in camp_programs[:tactics.THRESHOLD - 1]]
        after_rows = before_rows + [{'id': camp_programs[tactics.THRESHOLD - 1], 'rare': 1}]
        plan = tactics.activation_plan(before_rows, after_rows, 0, 0)
        self.assertTrue(plan['activated'])

        before = _fresh_run()
        before['treasures'] = deepcopy(before_rows)
        after = deepcopy(before)
        after['treasures'] = deepcopy(after_rows)
        after['tactic_camp'] = plan['camp']
        after['other_items'].append(plan['item_id'])
        task_facts, items, _entered = run_facts.facts(
            before, after, [], 0,
            tactic_facts=[{'camp': plan['camp'], 'item_id': plan['item_id']}],
        )
        self.assertEqual(task_facts['tactic_camps'], [camp])
        self.assertEqual(items, [])

        before_snapshot = deepcopy(before)
        after_snapshot = deepcopy(after)
        with self.assertRaises(ValueError):
            run_facts.facts(
                before, after, [], 0,
                tactic_facts=[{'camp': plan['camp'], 'item_id': plan['item_id']}] * 2,
            )
        self.assertEqual(before, before_snapshot)
        self.assertEqual(after, after_snapshot)

    def test_bad_fact_frames_identity_and_overflow_raise_without_input_mutation(self):
        frame_cases = (
            [(88021, {'item_list': [{'opt': True, 'other_list': []}]})],
            [(88021, {'item_list': [{'opt': 1, 'treasure_list': [{'id': True, 'rare': 1}] }]})],
            [(88021, {'item_list': [{'opt': 1, 'other_list': [999999999]}]})],
            [(88021, {'item_list': [{'opt': 1, 'other_list': [], 'extra': 0}]})],
        )
        for frames in frame_cases:
            with self.subTest(frames=frames):
                snapshot = deepcopy(frames)
                with self.assertRaises(ValueError):
                    run_facts.acquisitions(frames)
                self.assertEqual(frames, snapshot)

        before = _fresh_run()
        candidate = run_facts.begin(before)
        after, gain = run_facts.strip(candidate)
        bad_after = deepcopy(after)
        bad_after['run_id'] += 1
        snapshots = (deepcopy(before), deepcopy(bad_after), deepcopy(frame_cases[-1]))
        with self.assertRaises(ValueError):
            run_facts.facts(before, bad_after, frame_cases[-1], gain)
        self.assertEqual(before, snapshots[0])
        self.assertEqual(bad_after, snapshots[1])
        self.assertEqual(frame_cases[-1], snapshots[2])

        unknown_type = [(88021, {'item_list': [{'opt': 1, 'other_list': [999999999]}]})]
        unknown_snapshot = deepcopy(unknown_type)
        with self.assertRaises(ValueError):
            run_facts.facts(before, after, unknown_type, gain)
        self.assertEqual(unknown_type, unknown_snapshot)

        # No transient field means the old helper remains shape-inert.
        legacy = _fresh_run(attrs_override={6: 100})
        legacy_snapshot = deepcopy(legacy)
        run_facts.record_gold_gain(legacy, 5)
        self.assertEqual(legacy, legacy_snapshot)

        overflow = {run_facts.GOLD_KEY: run_facts.UINT32_MAX}
        overflow_snapshot = deepcopy(overflow)
        with self.assertRaises(ValueError):
            run_facts.record_gold_gain(overflow, 1)
        self.assertEqual(overflow, overflow_snapshot)
        bool_candidate = {run_facts.GOLD_KEY: True}
        bool_snapshot = deepcopy(bool_candidate)
        with self.assertRaises(ValueError):
            run_facts.record_gold_gain(bool_candidate, 1)
        self.assertEqual(bool_candidate, bool_snapshot)

        stripped, accumulated = run_facts.strip(run_facts.begin(before))
        self.assertNotIn(run_facts.GOLD_KEY, stripped)
        self.assertEqual(accumulated, 0)
        self.assertNotIn(run_facts.GOLD_KEY, before)


if __name__ == '__main__':
    unittest.main()
