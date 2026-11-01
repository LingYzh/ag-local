from copy import copy, deepcopy
from datetime import datetime, timezone
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for directory in (ROOT, ROOT / 'tests/network'):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v5_server.business import h08_joint_rotation as domain
from v5_server.business import h08_resource_battles as resource
from v5_server.business import h08_resource_battle_rules as resource_rules
from v5_server.business import h07_task_rewards


_GROUPS = [28, 2, 23]
_NOW = int(datetime(2026, 10, 24, 20, 59, tzinfo=timezone.utc).timestamp())


def values(now=_NOW, *, groups=None):
    stage_ids = set(resource_rules.STAGES)
    for stage in resource_rules.STAGES.values():
        stage_ids.update(stage['pre_need_unlock_id_list'])
    result = {
        12009: {'user_level': 100},
        14009: {'hero_info_list': []},
        15009: {'currency_list': [{'id': 1, 'num': 500}, {'id': 4, 'num': 1000}],
                'last_fatigue_recover_time': now},
        23009: {'total_exp': sum(h07_task_rewards.USER_LEVEL_EXP)},
        25009: {'daily_battle_list': [
            {'id': ident, 'clear_times': 1} for ident in sorted(stage_ids)
        ]},
    }
    result[42001] = {
        'free_refreshed_times': 2,
        'all_buy_refreshed_times': 0,
        'enchantment_battle_list': list(_GROUPS if groups is None else groups),
    }
    result[15009]['last_fatigue_recover_time'] = now
    return result


def refresh(refresh_type, now, seed='0123456789abcdef0123456789abcdef'):
    tx = domain.make_transaction(42004, {'refresh_type': refresh_type}, now)
    tx['request']['rng_seed'] = seed
    return tx


def battle(group=2, *, now=_NOW, count=1, sweep=False, seed='0123456789abcdef0123456789abcdef'):
    stage_id = domain.STAGE_GROUPS[group][0]
    tx = domain.make_battle_transaction(stage_id, 101, now, hero_ids=(),
                                        battle_times=count, sweep=sweep)
    tx['request']['rng_seed'] = seed
    return tx


class JointRefreshTests(unittest.TestCase):
    def test_rpc_transaction_and_response_contract(self):
        tx = domain.make_transaction(42004, {'refresh_type': 1}, _NOW)
        self.assertEqual(tx['kind'], 'joint_refresh')
        self.assertEqual(tx['target_id'], 1)
        self.assertEqual(set(tx['request']), {'rng_seed'})
        domain.validate_intent(tx)
        self.assertIsNone(domain.make_transaction(42004, {'refresh_type': 3}, _NOW))
        self.assertIsNone(domain.make_transaction(42005, {'refresh_type': 1}, _NOW))
        self.assertEqual(domain.RPC_SPECS[42004][1:3],
                         ('p42_pb.cs_42004', 'p42_pb.sc_42005'))
        self.assertEqual(domain.allowed_targets({})['joint_refresh'], {1, 2})
        self.assertEqual(domain.FREE_REFRESH_LIMIT, 2)
        self.assertEqual(domain.PAID_REFRESH_LIMIT, 10)
        self.assertEqual(domain.PAID_CURRENCY_ID, 1)
        self.assertEqual(domain.PAID_REFRESH_COSTS, tuple(range(10, 101, 10)))
        self.assertEqual(len(domain.STAGE_IDS), 90)
        self.assertEqual(domain.allowed_targets({})['joint_battle'], domain.STAGE_IDS)
        refresh_tx = refresh(1, _NOW)
        self.assertEqual(domain.account_experience_reward(refresh_tx), 0)
        self.assertEqual(domain.task_progress(refresh_tx, {}), {})

    def test_refresh_counter_change_has_no_generic_provider_echo(self):
        source = values()
        tx = refresh(1, _NOW)
        trial, *_ = domain.Projector(source).preview(tx, source[14009], source)
        self.assertFalse(domain.NOTIFY_PROVIDER)
        self.assertEqual(set(trial.response), {'result', 'enchantment_battle_list'})
        self.assertEqual(trial._provider['free_refreshed_times'], 1)
        self.assertEqual(source[42001]['free_refreshed_times'], 2)

    def test_free_refresh_limit_and_candidate_invariants(self):
        source = values()
        original = deepcopy(source[42001])
        projector = domain.Projector(source)
        own = deepcopy(source[14009])
        balances, sources = {domain.PAID_CURRENCY_ID: 500}, {domain.PAID_CURRENCY_ID: 15009}
        projector.apply(refresh(1, _NOW, '00000000000000000000000000000001'), own,
                        source, balances, sources)
        after_first = projector._provider['enchantment_battle_list']
        self.assertEqual(len(set(after_first) & set(original['enchantment_battle_list'])), 1)
        self.assertEqual(len(set(after_first)), 3)
        self.assertTrue(set(after_first) <= domain.VALID_GROUPS)
        self.assertEqual(projector._provider['free_refreshed_times'], 1)
        self.assertEqual(source[42001], original)
        projector.apply(refresh(1, _NOW + 1, '00000000000000000000000000000002'), own,
                        source, balances, sources)
        self.assertEqual(projector._provider['free_refreshed_times'], 0)
        before = (deepcopy(projector._provider), deepcopy(own), dict(balances), dict(sources))
        with self.assertRaisesRegex(ValueError, 'free-refresh-exhausted'):
            projector.apply(refresh(1, _NOW + 2, '00000000000000000000000000000003'), own,
                            source, balances, sources)
        self.assertEqual((projector._provider, own, balances, sources), before)

    def test_paid_price_steps_limit_and_insufficient_balance_are_atomic(self):
        source = values()
        projector = domain.Projector(source)
        own = deepcopy(source[14009])
        balances = {domain.PAID_CURRENCY_ID: 1000}
        sources = {domain.PAID_CURRENCY_ID: domain.PAID_CURRENCY_SOURCE}
        paid = []
        for index, expected in enumerate(domain.PAID_REFRESH_COSTS):
            paid.append(expected)
            projector.apply(refresh(2, _NOW + index, f'{index + 1:032x}'), own,
                            source, balances, sources)
            self.assertEqual(projector._provider['all_buy_refreshed_times'], index + 1)
            self.assertEqual(projector._provider['free_refreshed_times'], 2)
        self.assertEqual(paid, list(range(10, 101, 10)))
        self.assertEqual(balances[domain.PAID_CURRENCY_ID], 1000 - sum(paid))
        snapshot = (deepcopy(projector._provider), deepcopy(own), dict(balances), dict(sources))
        with self.assertRaisesRegex(ValueError, 'paid-refresh-exhausted'):
            projector.apply(refresh(2, _NOW + 20, '00000000000000000000000000000020'), own,
                            source, balances, sources)
        self.assertEqual((projector._provider, own, balances, sources), snapshot)

        poor = domain.Projector(source)
        poor_own = deepcopy(source[14009])
        poor_balances, poor_sources = {domain.PAID_CURRENCY_ID: 9}, {
            domain.PAID_CURRENCY_ID: domain.PAID_CURRENCY_SOURCE,
        }
        poor_before = (deepcopy(poor._provider), deepcopy(poor_own),
                       dict(poor_balances), dict(poor_sources))
        with self.assertRaisesRegex(ValueError, 'currency-insufficient'):
            poor.apply(refresh(2, _NOW, '00000000000000000000000000000021'), poor_own,
                       source, poor_balances, poor_sources)
        self.assertEqual((poor._provider, poor_own, poor_balances, poor_sources), poor_before)

    def test_seeded_refresh_replays_exactly_and_preserves_input(self):
        source = values()
        tx = refresh(1, _NOW, 'aabbccddeeff00112233445566778899')
        left, *_ = domain.Projector(source).preview(tx, source[14009], source)
        right, *_ = domain.Projector(source).preview(tx, source[14009], source)
        self.assertEqual(left.response, right.response)
        self.assertEqual(len(set(left.response['enchantment_battle_list'])), 3)
        self.assertEqual(sum(a != b for a, b in zip(
            source[42001]['enchantment_battle_list'], left.response['enchantment_battle_list'])), 2)
        self.assertEqual(source[42001]['enchantment_battle_list'], _GROUPS)


class JointBattleRotationTests(unittest.TestCase):
    def _apply_battle(self, *, sweep, count):
        source = values()
        own = deepcopy(source[14009])
        balances, sources = {4: 1000}, {4: 15009}
        projector = domain.Projector(source)
        tx = battle(2, count=count, sweep=sweep,
                    seed='1023456789abcdef0123456789abcdef')
        before_groups = list(projector._provider['enchantment_battle_list'])
        rewards = projector.apply(tx, own, source, balances, sources)
        slot = before_groups.index(2)
        after_groups = projector._provider['enchantment_battle_list']
        self.assertNotEqual(after_groups[slot], 2)
        self.assertEqual([after_groups[i] for i in range(3) if i != slot],
                         [before_groups[i] for i in range(3) if i != slot])
        self.assertEqual(len(set(after_groups)), 3)
        progress = next(row for row in projector._provider_updates[25009]['daily_battle_list']
                        if row['id'] == tx['target_id'])
        self.assertEqual(progress['clear_times'], 1 + count)
        self.assertTrue(rewards)
        return tx, projector, source

    def test_manual_and_sweep_completion_replace_only_consumed_slot_once(self):
        for sweep in (False, True):
            with self.subTest(sweep=sweep):
                tx, projector, _source = self._apply_battle(sweep=sweep, count=3)
                self.assertEqual(tx['request']['battle_times'], 3)
                self.assertIn(tx['request']['battle_id'], projector._settled_battles)

    def test_battle_replay_is_seeded_and_exp_task_effects_match_resource(self):
        source = values()
        tx = battle(2, count=2, seed='abcdef0123456789abcdef0123456789')
        left, *_ = domain.Projector(source).preview(tx, source[14009], source)
        right, *_ = domain.Projector(source).preview(tx, source[14009], source)
        self.assertEqual(left._provider, right._provider)
        self.assertEqual(left.response, right.response)
        equivalent = {
            'kind': 'resource_battle', 'target_id': tx['target_id'], 'items': [],
            'timestamp': tx['timestamp'], 'request': deepcopy(tx['request']),
        }
        self.assertEqual(domain.account_experience_reward(tx),
                         resource.account_experience_reward(equivalent))
        self.assertEqual(domain.task_progress(tx, {12: 7}),
                         resource.task_progress(equivalent, {12: 7}))

    def test_task_replay_keeps_refresh_provider_for_later_battle(self):
        from v5_server.business.h07_task_rewards import TaskProjector

        source = values()
        refresh_tx = refresh(1, _NOW, '00000000000000000000000000000004')
        refreshed, *_ = domain.Projector(source).preview(
            refresh_tx, source[14009], source,
        )
        new_group = next(group for group in refreshed._provider['enchantment_battle_list']
                         if group not in _GROUPS)
        battle_tx = domain.make_battle_transaction(
            domain.STAGE_GROUPS[new_group][0], 211, _NOW + 1, hero_ids=(),
        )
        task_projector = TaskProjector(source)
        # Keep the focused test independent of other shared registry modules;
        # the registry itself is wired by the parent integration.
        with patch('v5_server.business.h07_gear_rpc.modules', return_value=(domain,)):
            task_projector.observe_transaction(refresh_tx)
            task_projector.observe_transaction(battle_tx)
        self.assertIn(42001, task_projector._gear_projectors)
        self.assertEqual(task_projector._gear_projectors[42001]._settled_battles[211], battle_tx)

    def test_new_domain_rejects_legacy_resource_kind_without_changing_legacy_rotation(self):
        source = values()
        legacy = resource.make_transaction(domain.STAGE_GROUPS[2][0], 9, _NOW,
                                           hero_ids=(), battle_times=1)
        with self.assertRaisesRegex(ValueError, 'intent-invalid'):
            domain.validate_intent(legacy)
        before = deepcopy(source[42001])
        old_projector = resource.Projector(source)
        old_own = deepcopy(source[14009])
        old_projector.apply(legacy, old_own, source, {4: 100}, {4: 15009})
        self.assertEqual(source[42001], before)


class JointRefreshDayTests(unittest.TestCase):
    def test_first_advance_day_boundary_checkpoint_and_cross_day_refreshes(self):
        before = int(datetime(2026, 10, 24, 20, 59, tzinfo=timezone.utc).timestamp())
        after = before + 60
        source = values(before)
        source[42001]['free_refreshed_times'] = 0
        source[42001]['all_buy_refreshed_times'] = 6
        projector = domain.Projector(source)
        projector.advance(before)
        self.assertEqual(projector._provider['free_refreshed_times'], 2)
        self.assertEqual(projector._provider['all_buy_refreshed_times'], 0)
        self.assertEqual(projector._provider['enchantment_battle_list'], _GROUPS)

        own = deepcopy(source[14009])
        balances = {domain.PAID_CURRENCY_ID: 1000}
        routes = {domain.PAID_CURRENCY_ID: 15009}
        projector.apply(refresh(2, before, '00000000000000000000000000000031'),
                        own, source, balances, routes)
        self.assertEqual(projector._provider['all_buy_refreshed_times'], 1)
        restored = deepcopy(projector)
        restored.advance(before + 1)
        self.assertEqual(restored._provider['all_buy_refreshed_times'], 1)
        current_groups = list(projector._provider['enchantment_battle_list'])
        projector.advance(after)
        self.assertEqual(projector._provider['free_refreshed_times'], 2)
        self.assertEqual(projector._provider['all_buy_refreshed_times'], 0)
        self.assertEqual(projector._provider['enchantment_battle_list'], current_groups)
        projector.apply(refresh(2, after, '00000000000000000000000000000032'),
                        own, source, balances, routes)
        self.assertEqual(projector._provider['all_buy_refreshed_times'], 1)

    def test_read_time_reset_does_not_mutate_checkpoint_before_clock_backstep(self):
        before = int(datetime(2026, 10, 24, 20, 59, tzinfo=timezone.utc).timestamp())
        after = before + 60
        source = values(before)
        projector = domain.Projector(source)
        own = deepcopy(source[14009])
        balances = {domain.PAID_CURRENCY_ID: 1000}
        routes = {domain.PAID_CURRENCY_ID: domain.PAID_CURRENCY_SOURCE}
        projector.apply(refresh(2, before, '00000000000000000000000000000041'),
                        own, source, balances, routes)
        self.assertEqual(projector._provider['all_buy_refreshed_times'], 1)

        # ReplayCheckpoint returns a shallow projector copy for read-only full
        # prefix reads. Crossing 05:00 should affect that view without mutating
        # the cached prefix that a later clock-backstep request reuses.
        read_view = copy(projector)
        read_view.advance(after)
        self.assertEqual(read_view._provider['all_buy_refreshed_times'], 0)
        self.assertEqual(projector._provider['all_buy_refreshed_times'], 1)

        backstep_view = copy(projector)
        backstep_view.advance(before + 30)
        self.assertEqual(backstep_view._provider['all_buy_refreshed_times'], 1)

    def test_seeded_battle_rotation_uses_independent_rotation_stream(self):
        source = values()
        tx = battle(2, count=1, seed='11111111111111111111111111111111')
        projector, candidate, _costs, _refunds = domain.Projector(source).preview(
            tx, source[14009], source,
        )
        reward_groups = projector.response['drop_groups']
        rotation = projector._provider['enchantment_battle_list']
        repeated, *_ = domain.Projector(source).preview(tx, source[14009], source)
        self.assertEqual(rotation, repeated._provider['enchantment_battle_list'])
        self.assertEqual(reward_groups, repeated.response['drop_groups'])
        self.assertEqual(candidate, source[14009])

    def test_malformed_or_absent_legacy_provider_is_preserved_and_fails_closed(self):
        malformed = values()
        malformed[42001] = {'enchantment_battle_list': list(range(1, 31))}
        absent = values()
        del absent[42001]
        for source in (malformed, absent):
            with self.subTest(provider_present=42001 in source):
                original = deepcopy(source.get(42001))
                projector = domain.Projector(source)
                projector.advance(_NOW + 120)
                rendered = deepcopy(source)
                projector.render_into(rendered)
                self.assertEqual(rendered.get(42001), original)
                with self.assertRaisesRegex(ValueError, 'provider-invalid'):
                    projector.preview(refresh(1, _NOW), source[14009], source)


if __name__ == '__main__':
    unittest.main()
