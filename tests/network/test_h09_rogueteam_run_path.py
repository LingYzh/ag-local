"""Full configured default-ending path with synthetic, pure battle reports."""
from copy import deepcopy
import unittest

from tests.network.test_h09_rogueteam_run_actions import (
    SAVE_ID, NOW, _context, _body, _forbid_impure_replay,
)
from v5_server.business import h09_rogueteam_intents as intents
from v5_server.business import h09_rogueteam_run_state as run_state


class ZeroRng:
    def randrange(self, limit):
        return 0


class HighStepRng:
    def randrange(self, limit):
        return 5 if limit == 6 else 0


class ConfiguredRunPathTests(unittest.TestCase):
    def test_all_three_floors_claims_tactic_ending_report_and_duplicate(self):
        self._run_path(1)

    def test_story_relay_return_and_ending6_use_the_same_run_actions(self):
        self._run_path(6, through_relay=True)

    def test_watch_cloud_collection_chain_and_ending2(self):
        self._run_path(2, through_cloud=True)

    def test_story_relay_collection_and_ending3(self):
        self._run_path(3, through_relay=True)

    def _run_path(self, expected_ending, *, through_relay=False, through_cloud=False):
        state = intents.fresh_state(SAVE_ID, NOW)
        context = _context()
        now, bid = NOW, 1000
        used_revive = False
        trace = []

        def step(action, body):
            nonlocal state, now
            now += 1
            before = deepcopy(state)
            event, candidate, effects = intents.prepare_intent(state, action, body, now,
                context, rng=HighStepRng() if expected_ending == 6 else ZeroRng())
            with _forbid_impure_replay():
                self.assertEqual(intents.apply_intent(state, event, context), (candidate, effects),
                                 msg=f'{trace[-8:]} -> {action}')
            self.assertEqual(state, before)
            run_state.validate_state(candidate)
            state = candidate
            trace.append((action, deepcopy(body)))
            return effects

        step('start', _body())
        for _ in range(200):
            current = state['metadata']['active']
            if current['phase'] == 'ready_settle':
                break
            if current['phase'] == 'ending_plot':
                before = deepcopy(state)
                display = step('floor', {'sign': 1})
                self.assertFalse(display['changed'])
                self.assertEqual(state, before)
                step('plot', {})
                continue
            pending = current['pending']
            if pending is not None:
                payload = pending['payload']
                if pending['kind'] == 'event':
                    options = payload['options']
                    story = ((600202, 600221, 600301, 600401, 600411, 600421)
                             if through_relay else (600201, 600211) if through_cloud else ())
                    preferred = story + ({1: 600101, 2: 600102, 3: 600103, 6: 600104}[expected_ending],
                                         500102, 500111, 500121)
                    option = next((ident for ident in preferred if ident in options),
                                  options[0] if options else 0)
                    step('event', {'opt_id': option})
                elif pending['kind'] in ('reward', 'mechanism'):
                    kind = 11 if pending['kind'] == 'mechanism' else (
                        1 if payload['reward_type'] == 'treasure' else 2)
                    step('claim', {'event_id': kind, 'param_arg': payload['candidates'][0]})
                else:
                    self.fail(f'unexpected pending {pending["kind"]}: {trace[-8:]}')
                continue
            if current['map_switch'] is not None:
                step('floor', {'sign': current['map_switch']['sign']})
                continue
            if current['node_id']:
                bid += 1
                team = [{key: row[key] for key in ('hero_id', 'temp_id')}
                        for row in current['heroes'][:1]]
                entered = step('battle_enter', {'battle_type': 78,
                    'destination': current['node_id'], 'battle_times': 1, 'bid': bid,
                    'attempt': current['next_attempt'], 'team': team})
                revive = int(not used_revive and current['attrs'][4] > 0)
                previous_revives = current['attrs'][4]
                step('battle_result', {'identity': entered['battle'], 'result': 1,
                    'report': {'record_data_ids': [], 'record_data_numbers': [],
                        'characters': None, 'resurrect_times': revive}})
                self.assertEqual(state['metadata']['active']['attrs'][4], previous_revives - revive)
                used_revive = used_revive or bool(revive)
                continue
            if current['floor_state'] == 1:
                step('floor', {'sign': 1})
                continue
            choices = [node for node in current['nodes'] if node['state'] == 0]
            target = min(choices, key=lambda node: (node['col'], node['node_id']))
            if (through_relay or through_cloud) and current['floor'] == 2 and target['col'] == 4:
                target = next((node for node in choices if node['node_id'] == 403), target)
            step('node', {'node_id': target['node_id']})
        else:
            self.fail(f'run did not terminate: {trace[-8:]}')

        self.assertEqual(state['metadata']['active']['floor'], 3)
        self.assertEqual(state['metadata']['active']['ending_id'], expected_ending,
            msg=f"events={[body for action, body in trace if action == 'event']}; items={state['metadata']['active']['other_items']}")
        self.assertEqual(state['metadata']['active']['tactic_camp'], 1)
        self.assertTrue(used_revive)
        self.assertEqual(state['stats']['tactics_total'], 1)
        self.assertGreater(state['stats']['gold_acquired'], 0)
        self.assertGreaterEqual(state['stats']['programs_acquired'], 6)
        self.assertGreater(len(state['new_items']), 0)
        report = step('settle', {})
        self.assertIsNone(state['metadata']['active'])
        self.assertEqual(state['outside']['difficulty_clears'], {'1': 1})
        self.assertEqual(state['outside']['ending_clears'], {str(expected_ending): 1})
        self.assertEqual(len(report['run_receipts']), 1)
        self.assertTrue(all(row['num'] > 0 for row in report['rewards']))
        context['indexed_runs'] = [1]  # Simulate only the accepted typed receipt index.
        settled = deepcopy(state)
        repeated = step('settle', {})
        self.assertFalse(repeated['changed'])
        self.assertEqual(repeated['response'], report['response'])
        self.assertEqual(state, settled)


if __name__ == '__main__':
    unittest.main()
