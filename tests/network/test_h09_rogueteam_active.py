"""Closed configured Rogue snapshots and detached cold rendering.

The run states here are built through the configured pure helpers.  Battle
evidence and route progress are deterministic unit fixtures, not live battle
or native-client captures.
"""
from copy import deepcopy
import unittest

from v5_server.business import h09_rogueteam as engine
from v5_server.business import h09_rogueteam_active as active_rules
from v5_server.business import h09_rogueteam_trial_rules as trials


SAVE_ID = '11111111-1111-4abc-8def-111111111111'
NOW = 1_800_000_000
TRIAL_STANDARD = 3061049
TRIAL_HERO = trials.TRIAL_STANDARD_TO_HERO[TRIAL_STANDARD]


def _floor_intent():
    choices = []
    for column, rows in enumerate(engine.FLOOR_LAYOUT, 1):
        for _row in rows:
            if column == 1:
                kind, room = 1, '1001'
            elif column == 2:
                kind, room = 2, '2001'
            elif column == 3:
                kind, room = 7, '7001'
            elif column == 4:
                kind, room = 9, '9001'
            elif column == 5:
                kind, room = 6, '6001'
            elif column == 6:
                kind, room = 5, None
            else:
                kind, room = 3, '3001'
            param = (0 if room is None else
                     30070 if column == 3 else engine.FLOOR_ROOMS[room]['params'][0])
            choices.append({'node_type': kind, 'param': param})
    return engine.floor_intent(1, choices)


def _configured_active():
    metadata = {
        '_next_run': 1,
        'active': None,
        'single_cast_max': 9,
        'unlocked_tech': [],
    }
    started = engine.start_configured_run(
        metadata,
        SAVE_ID,
        [{'hero_id': TRIAL_HERO, 'temp_id': TRIAL_STANDARD, 'hp_ratio': 4700}],
        set(),
        _floor_intent(),
        started_at=NOW,
        difficulty=1,
        maximum_difficulty=1,
        force_configured=True,
    )
    return started['active']


def _cross_run_context():
    return {
        'save_id': SAVE_ID,
        'difficulty_clears': {},
        'ending_clears': {},
        'unlocked_tech': [],
        'tutorial_completed': False,
    }


def _pending_battle_attempt():
    """Use configured reducers on an isolated synthetic route to open 300701."""
    state = _configured_active()
    # 102 -> 203 -> 302 is a legal map path.  These two completed rooms are
    # only route scaffolding; no battle or player progress is being asserted.
    for node in state['nodes']:
        if node['col'] <= 2:
            node['state'] = 2
    for ident in (102, 203):
        next(node for node in state['nodes'] if node['node_id'] == ident)['state'] = 3
    next(node for node in state['nodes'] if node['node_id'] == 302)['state'] = 0
    state['room_passed_count'] = 2
    state['battle_passed_count'] = 2

    opened, _effect, _frames = engine.open_choice_event(
        state, 302, cross_run_context=_cross_run_context())
    assert 300701 in opened['pending']['payload']['options'], opened['pending']['payload']
    pending_battle, _effect, _frames = engine.choose_choice_event(
        opened, opened['pending']['revision'], 300701,
        cross_run_context=_cross_run_context())
    attempt, _identity = engine.prepare_battle(
        pending_battle,
        battle_type=78,
        destination=302,
        battle_times=1,
        bid=71,
        attempt=pending_battle['next_attempt'],
        team=[{'hero_id': TRIAL_HERO, 'temp_id': TRIAL_STANDARD}],
    )
    return attempt


class RogueConfiguredActiveTests(unittest.TestCase):
    def test_exact_closed_shape_scalars_map_and_finite_catalogs(self):
        base = _configured_active()
        self.assertIsNone(active_rules.validate_active(base))

        mutations = (
            lambda state: state.update(unknown_field=1),
            lambda state: state.pop('run_config'),
            lambda state: state.update(template_id=True),
            lambda state: state.update(difficulty=True),
            lambda state: state.update(floor=True),
            lambda state: state.update(map_id=False),
            lambda state: state['attrs'].__setitem__(1, float('nan')),
            lambda state: state['nodes'][0]['next_id_list'].append(999),
            lambda state: state['nodes'][0].update(param=0xffffffff),
            lambda state: state['nodes'][1].update(node_id=state['nodes'][0]['node_id']),
            lambda state: state['treasures'].append({'id': 999999, 'rare': 1}),
            lambda state: state['other_items'].append(999999),
        )
        for mutate in mutations:
            candidate = deepcopy(base)
            mutate(candidate)
            before = deepcopy(candidate)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                active_rules.validate_active(candidate)
            self.assertEqual(candidate, before)

    def test_pending_generation_and_battle_lease_bind_latest_attempt_and_exact_team(self):
        attempt = _pending_battle_attempt()
        self.assertEqual(attempt['pending']['kind'], 'battle')
        self.assertEqual(attempt['pending']['revision'], attempt['next_pending_revision'] - 1)
        self.assertEqual(attempt['battle_attempt']['attempt'], attempt['next_attempt'] - 1)
        self.assertEqual(attempt['battle_attempt']['team'], [
            {'hero_id': TRIAL_HERO, 'temp_id': TRIAL_STANDARD}])
        active_rules.validate_active(attempt)

        changes = (
            lambda state: state.update(next_pending_revision=state['next_pending_revision'] + 1),
            lambda state: state.update(next_attempt=state['next_attempt'] + 1),
            lambda state: state['battle_attempt'].__setitem__('attempt', 2),
            lambda state: state['battle_attempt'].__setitem__('stage', 123456),
            lambda state: state['battle_attempt'].__setitem__('pending_revision', 0),
            lambda state: state['battle_attempt']['team'][0].update(hero_id=1001),
            lambda state: state['battle_attempt']['team'][0].update(temp_id=0),
            lambda state: state['battle_attempt'].pop('team'),
            lambda state: state['pending'].__setitem__('map_id', state['pending']['map_id'] + 1),
        )
        for mutate in changes:
            candidate = deepcopy(attempt)
            mutate(candidate)
            before = deepcopy(candidate)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                active_rules.validate_active(candidate)
            self.assertEqual(candidate, before)

    def test_cold_renderer_detaches_only_lost_attempt_and_preserves_pending_counters_and_hp(self):
        attempted = _pending_battle_attempt()
        before = deepcopy(attempted)
        expected = deepcopy(attempted)
        expected['battle_attempt'] = None

        rendered = active_rules.cold_render_metadata({'active': attempted})

        self.assertEqual(rendered['active'], expected)
        self.assertIsNotNone(rendered['active']['pending'])
        self.assertEqual(rendered['active']['next_attempt'], attempted['next_attempt'])
        self.assertEqual(rendered['active']['next_pending_revision'],
                         attempted['next_pending_revision'])
        self.assertEqual(rendered['active']['heroes'], attempted['heroes'])
        self.assertEqual(rendered['active']['pending'], attempted['pending'])
        self.assertEqual(attempted, before)
        active_rules.validate_active(rendered['active'])

    def test_cold_renderer_rejects_unpublished_battle_victory_without_erasing_it(self):
        state = _configured_active()
        selected = engine.select_battle_node(state, 102)
        attempt, identity = engine.prepare_battle(
            selected, battle_type=78, destination=102, battle_times=1,
            bid=72, attempt=selected['next_attempt'],
            team=[{'hero_id': TRIAL_HERO, 'temp_id': TRIAL_STANDARD}])
        won, _evidence, _frames = engine.apply_battle_result(attempt, identity, 1, None)
        self.assertIsNotNone(won['battle_victory'])
        active_rules.validate_active(won)
        missing_team = deepcopy(won)
        missing_team['battle_victory']['identity'].pop('team')
        with self.assertRaisesRegex(ValueError, 'victory-team-missing'):
            active_rules.validate_active(missing_team)
        metadata = {'active': won}
        before = deepcopy(metadata)

        with self.assertRaisesRegex(ValueError, 'unpublished-victory-cannot-render'):
            active_rules.cold_render_metadata(metadata)

        self.assertEqual(metadata, before)


if __name__ == '__main__':
    unittest.main()
