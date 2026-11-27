"""Full RogueTeam scenes over authenticated SQLite RPCs.

Every battle report in this module is a synthetic type-78 protocol fixture
submitted through the bound BattleEndpoint application. It is not native-game
combat evidence.
"""
from copy import deepcopy
import inspect
import importlib
import random
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_rogueteam as engine
from v5_server.business import h09_rogueteam_event_data as event_data
from v5_server.business import h09_rogueteam_preparation as preparation
from v5_server.business import h09_rogueteam_projector as mode
from v5_server.business import h09_rogueteam_random as rogue_random
from v5_server.business import h09_rogueteam_tactic_bag as tactic_bag
from v5_server.business import h09_rogueteam_task_data as task_data
from v5_server.business import h09_rogueteam_trial_rules as trials
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import SQLiteStateStore


class ZeroRng:
    def randrange(self, limit):
        return 0


class HighStepRng:
    def randrange(self, limit):
        return 5 if limit == 6 else 0


class RogueTeamSceneSqlTests(TestCase):
    def setUp(self):
        # Compose only the established SQL fixture helpers; do not inherit its
        # five older test methods.
        fixture_module = importlib.import_module(
            'tests.network.test_h09_rogueteam_battle_sql',
        )
        self.scene = fixture_module.RogueTeamBattleSqlTests()
        self.scene.setUp()
        self.addCleanup(self.scene.doCleanups)
        self.fx = self.scene.fx

    def _state(self):
        projectors = self.fx.plan._sqlite_runtime.role_state.get('gear_projectors', {})
        projector = projectors.get(mode.REPLAY_KEY)
        return None if projector is None else projector._state

    def _sql_marker(self):
        backend = self.fx.plan._settings_store.backend
        return (
            backend.revision,
            backend.commit_id,
            tuple(sorted((name, head.count) for name, head in backend.heads.items())),
        )

    def _active(self):
        state = self._state()
        self.assertIsNotNone(state, 'RogueTeam projector is not admitted yet')
        active = state['metadata']['active']
        self.assertIsNotNone(active)
        return active

    def _trace_tail(self, trace):
        return repr(trace[-8:])

    def _rpc(self, trace, command, request, *, label=None):
        state = self._state()
        active = None if state is None else state['metadata']['active']
        phase = ('no-active' if active is None else
                 f"floor={active['floor']} phase={active['phase']} "
                 f"node={active['node_id']} pending="
                 f"{None if active['pending'] is None else active['pending']['kind']}")
        action = label or str(command)
        try:
            response, frames, request_frame = self.scene._call(command, request)
        except Exception as error:
            self.fail(
                f"scene RPC {action} raised at {phase}: {error}; "
                f"trace={self._trace_tail(trace)}"
            )
        trace.append((phase, action, deepcopy(request), response.get('result')))
        self.assertEqual(
            response.get('result'), 0,
            f"scene RPC {action} returned {response}; trace={self._trace_tail(trace)}",
        )
        self.assertIn(command + 1, [frame.command for frame in frames],
                      f"missing ACK for {action}; trace={self._trace_tail(trace)}")
        self.assertEqual(request_frame.command, command)
        return response, frames

    def _cold_checkpoint(self, trace, label):
        before = self.scene._snapshot()
        reads = []
        original_read = SQLiteStateStore.read_history

        def guarded_read(store, head, offset, limit):
            stream = head.stream
            reads.append((stream, head.count, offset, limit))
            if stream not in ('login', 'role'):
                raise AssertionError(f'unexpected history stream during cold render: {stream}')
            if limit != 1 or offset != head.count - 1:
                raise AssertionError(
                    f'cold render read more than the committed tail: '
                    f'{stream=} {head.count=} {offset=} {limit=}'
                )
            return original_read(store, head, offset, limit)

        original_fingerprint = ReplayCheckpoint._fingerprint

        def guarded_fingerprint(value):
            caller = inspect.currentframe().f_back.f_code.co_name
            if caller == 'restore' and isinstance(value, (list, HistoryView)):
                raise AssertionError(
                    'ReplayCheckpoint.restore fingerprinted a materialized history prefix'
                )
            return original_fingerprint(value)

        try:
            with (
                patch.object(SQLiteStateStore, 'read_history', new=guarded_read),
                patch.object(HistoryView, '__iter__', side_effect=AssertionError(
                    'cold render iterated committed HistoryView',
                )),
                patch.object(ReplayCheckpoint, '_fingerprint',
                             staticmethod(guarded_fingerprint)),
            ):
                self.scene._cold()
        except Exception as error:
            self.fail(
                f"cold checkpoint {label} failed: {error}; "
                f"trace={self._trace_tail(trace)}"
            )
        self.assertEqual(
            self.scene._snapshot(), before,
            f"cold checkpoint {label} changed the SQL scene; trace={self._trace_tail(trace)}",
        )
        for stream, count, offset, limit in reads:
            self.assertIn(stream, ('login', 'role'))
            self.assertEqual(limit, 1)
            self.assertEqual(offset, count - 1)
        self.assertEqual(
            self.fx.plan._settings_store.backend.metrics['records_written'], 0,
            f"cold checkpoint {label} wrote SQL records; trace={self._trace_tail(trace)}",
        )
        trace.append(('cold', label, len(reads), 0))

    def _resolve_event(self, trace, *, preferred=(), ending=None,
                       through_relay=False, through_cloud=False,
                       require_choice_root=False, choice_frames=None):
        active = self._active()
        pending = active['pending']
        self.assertEqual(pending['kind'], 'event')
        payload = pending['payload']
        options = list(payload['options'])
        if require_choice_root:
            root = payload['event_id']
            self.assertIn(root, event_data.CHOICE_EVENT_POOL)
            key = f"{active['floor']}:{int(active['hidden'])}:{active['node_id']}"
            self.assertEqual(active['event_runtime']['assigned_nodes'][key], root)
            self.assertIsNotNone(choice_frames, 'missing current choice scene RPC frames')
            scene_frames = [frame for frame in choice_frames if frame.command == 88023]
            self.assertEqual(len(scene_frames), 1)
            wire = self.fx.plan._codec.decode('p88_pb.sc_88023', scene_frames[0].body)
            self.assertEqual(wire['event_id'], root)
            self.assertEqual([row['opt_id'] for row in wire.get('opt_list', [])], options)
        story = ((600202, 600221, 600301, 600401, 600411, 600421)
                 if through_relay else (600201, 600211) if through_cloud else ())
        goal = () if ending is None else ({1: 600101, 2: 600102, 3: 600103, 6: 600104}[ending],)
        order = tuple(preferred) + story + goal + (500102, 500111, 500121)
        option = next((ident for ident in order if ident in options),
                      options[0] if options else 0)
        self.assertTrue(option == 0 or option in options)
        self._rpc(trace, 88024, {'opt_id': option}, label=f'event:{payload["event_id"]}:{option}')

    def _resolve_discard(self, trace):
        active = self._active()
        pending = active['pending']
        self.assertIsNotNone(pending)
        self.assertEqual(pending['kind'], 'discard')
        _effect_id, candidates, count = engine.discard_window(active, pending)
        self.assertGreaterEqual(len(candidates), count)
        selected = candidates[:count]
        self.assertEqual(len(selected), count)
        self._rpc(trace, 88212, {'item_id_list': selected},
                  label=f'discard:{pending["payload"]["option_id"]}:{selected}')
        return selected

    def _resolve_shop(self, trace):
        actions = 0
        while self._active()['pending'] is not None and self._active()['pending']['kind'] == 'shop':
            active = self._active()
            payload = active['pending']['payload']
            offers = payload['offers']
            self.assertEqual([row['index'] for row in offers], list(range(1, len(offers) + 1)))
            affordable = []
            for offer in offers:
                if offer['id'] <= 0 or offer['sold']:
                    continue
                price = engine.compute_shop_price(
                    offer['id'], offer['rare'], active['attrs'], offer['discount'],
                    has_discount_mechanism=bool(payload['discount_acquisition']),
                )
                if price <= active['attrs'][6]:
                    affordable.append(offer)
            if affordable and actions == 0:
                chosen = affordable[0]
                self.assertEqual(offers[chosen['index'] - 1]['id'], chosen['id'])
                self._rpc(trace, 88222, {'index': chosen['index']},
                          label=f"shop-buy:{chosen['index']}:{chosen['id']}")
            else:
                # Index zero is the native leave action. Positive-priced
                # unaffordable offers remain untouched; no gold is injected.
                self._rpc(trace, 88222, {'index': 0}, label='shop-leave')
            actions += 1
            self.assertLessEqual(actions, 3, 'shop did not close after purchase/leave')
        return actions

    def _battle(self, trace, *, used_revive):
        active = self._active()
        try:
            session, entry_frames, _request = self.scene._enter(active=active)
        except Exception as error:
            self.fail(
                f"type-78 entry failed at floor={active['floor']} node={active['node_id']}: "
                f"{error}; trace={self._trace_tail(trace)}"
            )
        trace.append((f"floor={active['floor']} node={active['node_id']}",
                      'synthetic-type78-entry', session.battle_id, 0))
        self.assertIn(54031, [frame.command for frame in entry_frames])
        self.assertEqual(session.owner, self.fx.game)
        try:
            key, peer = self.scene._udp_ready(session)
            chars = [(row['temp_id'] or row['hero_id'], 100, 100)
                     for row in active['heroes']]
            resurrect = int(not used_revive and active['attrs'][4] > 0)
            udp = self.scene._udp_report(
                session, key=key, peer=peer, outcome=1,
                stats=((80, 1), (88, 1)), characters=chars,
                resurrect_times=resurrect,
            )
            self.assertTrue(any(frame.opcode == 134 for frame in udp))
        except Exception as error:
            self.fail(
                f"synthetic opcode-132 report failed at floor={active['floor']} "
                f"node={active['node_id']} bid={session.battle_id}: {error}; "
                f"trace={self._trace_tail(trace)}"
            )
        trace.append((f"floor={active['floor']} node={active['node_id']}",
                      'synthetic-udp-opcode-132', session.battle_id, 0))
        self._rpc(trace, 54032, {'battle_id': session.battle_id},
                  label=f'settle-battle:{session.battle_id}')
        return bool(resurrect)

    def _start(self, trace):
        standard_id, hero_id = sorted(trials.TRIAL_STANDARD_TO_HERO.items())[0]
        response, _frames = self._rpc(trace, 88100, {
            'template_id': 100001,
            'difficult': 1,
            'hero_list': [{'hero_id': hero_id, 'temp_id': standard_id, 'hp_ratio': 10000}],
            'affix_pool_id_list': [],
        }, label='start')
        self.assertEqual(response['result'], 0)
        return self._active()['run_id']

    def _finish_full_route(self, expected_ending, *, through_relay=False):
        trace = []
        used_revive = False
        saw_pending_cold = False
        saw_relay_403 = False
        saw_hidden_relay = False
        saw_return_to_main = False
        ending_plot_cold = False
        ready_settle_cold = False
        with patch.object(
            rogue_random, 'SystemRandom',
            side_effect=HighStepRng if expected_ending == 6 else ZeroRng,
        ):
            self._start(trace)
            for _step in range(200):
                active = self._active()
                if through_relay and saw_hidden_relay and not active['hidden'] and active['floor'] == 2:
                    saw_return_to_main = True
                if active['phase'] == 'ready_settle':
                    if not ready_settle_cold:
                        self._cold_checkpoint(trace, 'ready-settle')
                        ready_settle_cold = True
                    break
                if active['phase'] == 'ending_plot':
                    if not ending_plot_cold:
                        self._cold_checkpoint(trace, 'ending-plot')
                        ending_plot_cold = True
                    before = deepcopy(active)
                    self._rpc(trace, 88008, {'sign': 1}, label='ending-display')
                    self.assertEqual(self._active(), before)
                    self._rpc(trace, 88218, {}, label='ending-plot-confirm')
                    continue
                if active['pending'] is not None:
                    pending = active['pending']
                    if pending['kind'] in ('reward', 'mechanism'):
                        if not saw_pending_cold:
                            self._cold_checkpoint(trace, 'pending-reward')
                            saw_pending_cold = True
                            active = self._active()
                            pending = active['pending']
                        candidates = pending['payload']['candidates']
                        self.assertTrue(candidates, f"empty {pending['kind']} head; trace={self._trace_tail(trace)}")
                        item_id = candidates[0]
                        event_id = (11 if pending['kind'] == 'mechanism' else
                                    1 if pending['payload']['reward_type'] == 'treasure' else 2)
                        self._rpc(trace, 88200, {
                            'event_id': event_id, 'param_arg': item_id,
                        }, label=f'claim:{event_id}:{item_id}')
                    elif pending['kind'] == 'event':
                        self._resolve_event(trace, ending=expected_ending,
                                            through_relay=through_relay)
                    elif pending['kind'] == 'discard':
                        self._resolve_discard(trace)
                    elif pending['kind'] == 'shop':
                        self._resolve_shop(trace)
                    elif pending['kind'] == 'recruit':
                        # Native empty 88102 is the explicit skip path and must
                        # advance the real queue to event 50011.
                        self._rpc(trace, 88102, {'hero_list': []}, label='recruit-skip')
                        active = self._active()
                        self.assertEqual(active['pending']['kind'], 'event')
                        self.assertEqual(active['pending']['payload']['event_id'], 50011)
                    else:
                        self.fail(f"unexpected pending={pending!r}; trace={self._trace_tail(trace)}")
                    continue
                if active['map_switch'] is not None:
                    if through_relay and active['floor'] == 2:
                        self._cold_checkpoint(trace, 'story-map-relay')
                    self._rpc(trace, 88008, {'sign': active['map_switch']['sign']},
                              label=f"map-switch:{active['map_switch']['sign']}")
                    if self._active()['hidden']:
                        saw_hidden_relay = True
                    continue
                if active['node_id']:
                    used_revive = self._battle(trace, used_revive=used_revive) or used_revive
                    continue
                if active['floor_state'] == 1:
                    self._rpc(trace, 88008, {'sign': 1}, label='next-floor')
                    continue
                choices = [node for node in active['nodes'] if node['state'] == 0]
                self.assertTrue(choices, f"no legal node; trace={self._trace_tail(trace)}")
                target = min(choices, key=lambda node: (node['col'], node['node_id']))
                if through_relay and active['floor'] == 2 and target['col'] == 4:
                    target = next((node for node in choices if node['node_id'] == 403), target)
                if through_relay and active['floor'] == 2 and target['node_id'] == 403:
                    self.assertFalse(active['hidden'])
                    saw_relay_403 = True
                self._rpc(trace, 88004, {'node_id': target['node_id']},
                          label=f"node:{target['node_id']}:{target['node_type']}")
            else:
                self.fail(f"run exceeded 200 scene actions; trace={self._trace_tail(trace)}")

        active = self._active()
        self.assertEqual(active['floor'], 3, self._trace_tail(trace))
        self.assertEqual(active['ending_id'], expected_ending, self._trace_tail(trace))
        self.assertGreaterEqual(active['mech_total'], 300 if expected_ending == 6 else 0)
        self.assertTrue(used_revive)
        self.assertEqual(active['tactic_camp'], 1)
        self.assertTrue(tactic_bag.validate_bag(active))
        self.assertEqual(self._state()['stats']['tactics_total'], 1)
        self.assertGreater(self._state()['stats']['gold_acquired'], 0)
        self.assertGreaterEqual(self._state()['stats']['programs_acquired'], 6)
        if through_relay:
            self.assertTrue(saw_relay_403, self._trace_tail(trace))
            self.assertTrue(saw_hidden_relay, self._trace_tail(trace))
            self.assertTrue(saw_return_to_main, self._trace_tail(trace))
        self.assertTrue(saw_pending_cold)
        self.assertTrue(ending_plot_cold)
        self.assertTrue(ready_settle_cold)

        run_id = active['run_id']
        wallet_before = self.fx._wallet_balances()
        settle_reply, _settle_frames = self._rpc(trace, 88306, {}, label='settle-run')
        settled = self._state()
        self.assertIsNone(settled['metadata']['active'])
        self.assertEqual(settled['outside']['difficulty_clears'], {'1': 1})
        self.assertEqual(settled['outside']['ending_clears'], {str(expected_ending): 1})
        self.assertEqual(settled['recent_report']['run_id'], run_id)
        self.assertEqual(settled['recent_report']['ending_id'], expected_ending)
        self.assertGreater(settled['recent_report']['point_delta'], 0)
        receipt_key, receipt = self.scene._receipt(run_id)
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt['family'], 'rogueteam_run')
        self.assertEqual(receipt['result'], {
            'items': settled['recent_report']['items'],
            'report': settled['recent_report']['report'],
        })
        provenance = self.fx.plan._settings_store.backend.receipt_provenance(receipt_key)
        self.assertEqual(provenance['origin'], 'mutation')
        self.assertEqual(provenance['source'][0], 'role')
        for item_id in (70, 71):
            grant = sum(row['num'] for row in receipt['result']['items']
                        if row['id'] == item_id)
            self.assertEqual(self.fx._wallet_balances().get(item_id, 0),
                             wallet_before.get(item_id, 0) + grant)

        snapshot = self.scene._snapshot()
        self.assertEqual(len(task_data.TASK_IDS), 77)
        self.assertEqual(len(snapshot['role_tasks']), len(task_data.TASK_IDS))
        self.assertEqual(len(snapshot['published_tasks']), len(task_data.TASK_IDS))
        self.assertEqual(snapshot['role_tasks'], snapshot['published_tasks'])
        self.assertIsNotNone(snapshot['achievements'])
        self.assertEqual(len(snapshot['achievements']), 23)
        self._cold_checkpoint(trace, 'settled-receipt')
        self.assertEqual(self.scene._receipt(run_id)[1], receipt)
        duplicate, frames = self._rpc(trace, 88306, {}, label='duplicate-settle')
        self.assertEqual(duplicate, settle_reply)
        self.assertEqual([frame.command for frame in frames], [88307])
        self.assertEqual(self.scene._snapshot(), snapshot)

    def _advance_to_floor_two_pool_7002_event(self, trace):
        self._start(trace)
        routes = {
            # Follow a legal path that avoids the floor-one story/choice branch.
            1: (104, 205, 304, 403, 502, 603, 703),
            # Random(0) produces the frozen floor-two map with 20100 at node504.
            2: (104, 203, 304, 405, 504),
        }
        used_revive = False
        for _step in range(240):
            active = self._active()
            pending = active['pending']
            if (active['floor'] == 2 and active['node_id'] == 504
                    and pending is not None and pending['kind'] == 'event'):
                self.assertEqual(pending['payload']['event_id'], 20100,
                                 self._trace_tail(trace))
                self.assertIn(201001, pending['payload']['options'],
                              self._trace_tail(trace))
                self.assertTrue(
                    engine.ev.discardable_treasure_ids(
                        active['treasures'], 1, 4,
                    ),
                    'the synthetic battle claims must supply an eligible treasure',
                )
                return

            if pending is not None:
                if pending['kind'] in ('reward', 'mechanism'):
                    candidates = pending['payload']['candidates']
                    self.assertTrue(candidates, self._trace_tail(trace))
                    event_id = (11 if pending['kind'] == 'mechanism' else
                                1 if pending['payload']['reward_type'] == 'treasure' else 2)
                    self._rpc(trace, 88200, {
                        'event_id': event_id, 'param_arg': candidates[0],
                    }, label=f'claim:{event_id}:{candidates[0]}')
                elif pending['kind'] == 'event':
                    self._resolve_event(trace)
                elif pending['kind'] == 'discard':
                    self._resolve_discard(trace)
                elif pending['kind'] == 'shop':
                    self._resolve_shop(trace)
                elif pending['kind'] == 'recruit':
                    self._rpc(trace, 88102, {'hero_list': []}, label='recruit-skip')
                else:
                    self.fail(f'unexpected pending={pending!r}; trace={self._trace_tail(trace)}')
                continue

            if active['map_switch'] is not None:
                self._rpc(trace, 88008, {'sign': active['map_switch']['sign']},
                          label=f"map-switch:{active['map_switch']['sign']}")
                continue
            if active['node_id']:
                used_revive = self._battle(trace, used_revive=used_revive) or used_revive
                continue
            if active['floor_state'] == 1:
                self.assertEqual(active['floor'], 1, self._trace_tail(trace))
                self._rpc(trace, 88008, {'sign': 1}, label='advance-to-floor-two')
                continue

            self.assertIn(active['floor'], routes, self._trace_tail(trace))
            choices = [row for row in active['nodes'] if row['state'] == 0]
            target = next((row for ident in routes[active['floor']]
                           for row in choices if row['node_id'] == ident), None)
            self.assertIsNotNone(target, f'legal route diverged; trace={self._trace_tail(trace)}')
            if active['floor'] == 2 and target['node_id'] == 504:
                self.assertEqual(target['node_type'], 7)
                self.assertEqual(target['param'], 20100)
            self._rpc(trace, 88004, {'node_id': target['node_id']},
                      label=f"node:{target['node_id']}:{target['node_type']}")
        self.fail(f'floor-two pool-7002 event not reached; trace={self._trace_tail(trace)}')

    def test_floor_two_pool_7002_manual_discard_sql_atomicity_and_cold_replay(self):
        trace = []
        # The run, map choices, rewards and native scene RPCs use an isolated
        # SQLite fixture. Type-78 victories are synthetic wire reports, as
        # documented at module scope; no GUI, live server or save is involved.
        with patch.object(rogue_random, 'SystemRandom',
                          side_effect=lambda: random.Random(0)):
            self._advance_to_floor_two_pool_7002_event(trace)
            before_open = self._active()
            self.assertEqual(before_open['floor'], 2)
            self.assertEqual(before_open['node_id'], 504)
            self.assertEqual(before_open['pending']['payload']['event_id'], 20100)
            self.assertTrue(engine.ev.evaluate_option(before_open, 201001))

            gold_before = before_open['attrs'][6]
            treasures_before = deepcopy(before_open['treasures'])
            relics_before = deepcopy(before_open['other_items'])
            server_index_before_open = self.fx.game._highest_server_index
            open_reply, open_frames = self._rpc(
                trace, 88024, {'opt_id': 201001}, label='event:20100:201001',
            )
            self.assertEqual(open_reply['result'], 0)
            open_commands = [frame.command for frame in open_frames]
            self.assertIn(88025, open_commands)
            self.assertIn(88015, open_commands)
            self.assertLess(open_commands.index(88025), open_commands.index(88015))
            discard_frame = next(frame for frame in open_frames if frame.command == 88015)
            discard_info = self.fx.plan._codec.decode(
                'p88_pb.sc_88015', discard_frame.body,
            )['other_info']
            self.assertEqual(discard_info['event_type'], 9)
            self.assertEqual(discard_info['drop_type'], 0)
            self.assertEqual(discard_info['param_list'], [
                {'index': 1, 'param': 2010011, 'buy_times': 1},
            ])

            opened = self._active()
            self.assertEqual(opened['pending']['kind'], 'discard')
            self.assertEqual(opened['pending']['payload']['option_id'], 201001)
            effect_id, offered, count = engine.discard_window(
                opened, opened['pending'],
            )
            self.assertEqual((effect_id, count), (2010011, 1))
            self.assertTrue(offered)
            self._cold_checkpoint(trace, 'manual-discard-pending')

            reopened = self._active()
            self.assertEqual(reopened['pending']['kind'], 'discard')
            self.assertEqual(reopened['pending']['payload']['event']['event_id'], 20100)
            effect_id, offered, count = engine.discard_window(
                reopened, reopened['pending'],
            )
            self.assertEqual((effect_id, count), (2010011, 1))
            selected = offered[0]
            self.assertIn(selected, engine.ev.discardable_treasure_ids(
                reopened['treasures'], 1, 4,
            ))

            rejected_snapshot = self.scene._snapshot()
            rejected_sql = self._sql_marker()
            rejected_item, _frames, _request = self.scene._call(
                88212, {'item_id_list': [0xffffffff]},
            )
            self.assertEqual(rejected_item['result'], 2)
            self.assertEqual(self.scene._snapshot(), rejected_snapshot)
            self.assertEqual(self._sql_marker(), rejected_sql)

            old_server_index = self.fx.game._highest_server_index
            observed, observed_frames, _request = self.scene._call(88030, {'type': 0})
            self.assertEqual(observed['result'], 0)
            self.assertTrue(any(frame.command == 88015 for frame in observed_frames))
            self.assertGreater(self.fx.game._rogueteam_presented[1], old_server_index)
            stale_snapshot = self.scene._snapshot()
            stale_sql = self._sql_marker()
            stale_item, _frames, _request = self.scene._call(
                88212, {'item_id_list': [selected]}, server_index=old_server_index,
            )
            self.assertEqual(stale_item['result'], 2)
            self.assertEqual(self.scene._snapshot(), stale_snapshot)
            self.assertEqual(self._sql_marker(), stale_sql)

            before_select = self._active()
            selected_response, selected_frames = self._rpc(
                trace, 88212, {'item_id_list': [selected]},
                label=f'discard:2010011:{selected}',
            )
            self.assertEqual(selected_response['result'], 0)
            self.assertIn(88213, [frame.command for frame in selected_frames])
            after_select = self._active()
            before_ids = {row['id'] for row in treasures_before}
            after_ids = {row['id'] for row in after_select['treasures']}
            self.assertEqual(before_ids - after_ids, {selected})
            self.assertEqual(after_ids - before_ids, set())
            self.assertEqual(
                {row['id']: row for row in after_select['treasures']},
                {row['id']: row for row in treasures_before if row['id'] != selected},
            )
            self.assertEqual(after_select['other_items'], relics_before)
            self.assertEqual(after_select['attrs'][6], gold_before + 150)

            successful_snapshot = self.scene._snapshot()
            successful_sql = self._sql_marker()
            self.assertGreater(successful_sql[0], stale_sql[0])
            self._cold_checkpoint(trace, 'manual-discard-committed')
            self.assertEqual(self.scene._snapshot(), successful_snapshot)
            self.assertEqual(self._sql_marker(), successful_sql)

            duplicate, _frames, _request = self.scene._call(
                88212, {'item_id_list': [selected]},
            )
            self.assertEqual(duplicate['result'], 2)
            self.assertEqual(self.scene._snapshot(), successful_snapshot)
            self.assertEqual(self._sql_marker(), successful_sql)

    def test_default_ending_one_full_three_floor_scene(self):
        self._finish_full_route(1)

    def test_floor_two_node_403_relay_return_and_ending_six(self):
        self._finish_full_route(6, through_relay=True)

    def test_natural_shop_rest_and_choice_root_scene(self):
        trace = []
        # A read-only seed search over prepare_floor + Tape(Random(seed)) found
        # seed 1. Pin its legal floor-one path: col3 shop, col4 choice, col6 rest.
        seed = 1
        preview = preparation.prepare_floor(
            1, rogue_random.Tape(rng=random.Random(seed)),
        )
        by_id = {row['node_id']: row for row in preview['nodes']}
        path = (102, 203, 304, 405, 504, 603)
        self.assertEqual([(by_id[node]['col'], by_id[node]['node_type']) for node in path], [
            (1, 1), (2, 2), (3, 5), (4, 7), (5, 5), (6, 6),
        ])
        saw_shop = False
        saw_choice_root = False
        saw_rest_recruit_skip = False
        used_revive = False
        choice_frames_by_key = {}
        with patch.object(rogue_random, 'SystemRandom',
                          side_effect=lambda: random.Random(seed)):
            self._start(trace)
            self.assertEqual(
                [(row['node_id'], row['node_type']) for row in self._active()['nodes']],
                [(row['node_id'], row['node_type']) for row in preview['nodes']],
            )
            for _step in range(120):
                active = self._active()
                if (active['floor'] == 1 and active['node_id'] == 0
                        and active['pending'] is None
                        and any(row['node_id'] == 603 and row['state'] == 3
                                for row in active['nodes'])):
                    break
                if active['pending'] is not None:
                    pending = active['pending']
                    if pending['kind'] in ('reward', 'mechanism'):
                        candidates = pending['payload']['candidates']
                        self.assertTrue(candidates, self._trace_tail(trace))
                        event_id = (11 if pending['kind'] == 'mechanism' else
                                    1 if pending['payload']['reward_type'] == 'treasure' else 2)
                        self._rpc(trace, 88200, {
                            'event_id': event_id, 'param_arg': candidates[0],
                        }, label=f'claim:{event_id}:{candidates[0]}')
                    elif pending['kind'] == 'shop':
                        offers = pending['payload']['offers']
                        self.assertEqual([row['index'] for row in offers],
                                         list(range(1, len(offers) + 1)))
                        saw_shop = True
                        self._resolve_shop(trace)
                    elif pending['kind'] == 'recruit':
                        self._rpc(trace, 88102, {'hero_list': []}, label='recruit-skip-88102')
                        active = self._active()
                        self.assertEqual(active['pending']['kind'], 'event')
                        self.assertEqual(active['pending']['payload']['event_id'], 50011)
                        saw_rest_recruit_skip = True
                    elif pending['kind'] == 'event':
                        if pending['payload']['event_id'] == 50010:
                            self.assertIn(500101, pending['payload']['options'])
                            self._rpc(trace, 88024, {'opt_id': 500101},
                                      label='rest-event:500101')
                        elif pending['payload']['event_id'] == 50011:
                            self.assertTrue(pending['payload']['options'])
                            option = (500112 if 500112 in pending['payload']['options']
                                      and engine.ev.evaluate_option(active, 500112) is True
                                      else pending['payload']['options'][-1])
                            self._rpc(trace, 88024, {'opt_id': option},
                                      label=f'rest-followup:{option}')
                        else:
                            is_root = pending['payload']['event_id'] in event_data.CHOICE_EVENT_POOL
                            if is_root:
                                saw_choice_root = True
                                key = f"{active['floor']}:{int(active['hidden'])}:{active['node_id']}"
                                self._resolve_event(
                                    trace, require_choice_root=True,
                                    choice_frames=choice_frames_by_key.get(key),
                                )
                            else:
                                self._resolve_event(trace)
                    elif pending['kind'] == 'discard':
                        self._resolve_discard(trace)
                    else:
                        self.fail(f"unexpected pending={pending!r}; trace={self._trace_tail(trace)}")
                    continue
                if active['map_switch'] is not None:
                    self._rpc(trace, 88008, {'sign': active['map_switch']['sign']},
                              label='map-switch')
                    continue
                if active['node_id']:
                    used_revive = self._battle(trace, used_revive=used_revive) or used_revive
                    continue
                if active['floor_state'] == 1:
                    self.fail(f"pinned route unexpectedly completed floor 1; trace={self._trace_tail(trace)}")
                choices = [row for row in active['nodes'] if row['state'] == 0]
                self.assertTrue(choices, self._trace_tail(trace))
                available_by_id = {row['node_id']: row for row in choices}
                target = next((available_by_id[ident] for ident in path
                               if ident in available_by_id), None)
                self.assertIsNotNone(target, f"pinned path diverged; trace={self._trace_tail(trace)}")
                _response, node_frames = self._rpc(
                    trace, 88004, {'node_id': target['node_id']},
                    label=f"node:{target['node_id']}:{target['node_type']}",
                )
                if target['node_type'] == 7:
                    opened = self._active()
                    pending = opened['pending']
                    self.assertIsNotNone(pending)
                    root = pending['payload']['event_id']
                    self.assertIn(root, event_data.CHOICE_EVENT_POOL)
                    key = f"{opened['floor']}:{int(opened['hidden'])}:{opened['node_id']}"
                    self.assertEqual(opened['event_runtime']['assigned_nodes'][key], root)
                    choice_scene_frames = [frame for frame in node_frames if frame.command == 88023]
                    self.assertEqual(len(choice_scene_frames), 1)
                    wire = self.fx.plan._codec.decode(
                        'p88_pb.sc_88023', choice_scene_frames[0].body,
                    )
                    self.assertEqual(wire['event_id'], root)
                    self.assertEqual(
                        [row['opt_id'] for row in wire.get('opt_list', [])],
                        pending['payload']['options'],
                    )
                    choice_frames_by_key[key] = node_frames
            else:
                self.fail(f"shop/rest/choice route exceeded bound; trace={self._trace_tail(trace)}")

        self.assertTrue(saw_shop, self._trace_tail(trace))
        self.assertTrue(saw_choice_root, self._trace_tail(trace))
        self.assertTrue(saw_rest_recruit_skip, self._trace_tail(trace))
        active = self._active()
        self.assertEqual(active['floor'], 1)
        self.assertEqual(active['phase'], 'active')
        self.assertIsNone(active['pending'])
        run_id = active['run_id']
        self._rpc(trace, 88306, {}, label='partial-settle')
        settled = self._state()
        recent = settled['recent_report']
        self.assertEqual(recent['run_id'], run_id)
        self.assertEqual(recent['ending_id'], 4)
        self.assertIsNone(recent['victory_difficulty'])
        self.assertIsNone(settled['metadata']['active'])
        self.assertEqual(settled['outside']['difficulty_clears'], {})
        self.assertEqual(settled['outside']['ending_clears'], {})
        receipt_key, receipt = self.scene._receipt(run_id)
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt['family'], 'rogueteam_run')
        self.assertEqual(receipt['result']['report'], recent['report'])
        self.assertEqual(self.fx.plan._settings_store.backend.receipt_provenance(
            receipt_key,
        )['origin'], 'mutation')


if __name__ == '__main__':
    import unittest

    unittest.main()
