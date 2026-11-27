"""Real SQLite recovery requests must not render unrelated provider domains."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from v5_server.network.framing import ClientFrame


class MaintenanceBoundedTests(TestCase):
    def test_normal_query_and_room_mutation_do_not_render_unrelated_domains(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'bounded_fixture'}; exec(compile(source, 'bounded_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        previous = ns['auth'].NOW; self.addCleanup(setattr, ns['auth'], 'NOW', previous)
        ns['auth'].NOW = ns['NOW']; now = [ns['NOW']]
        path, _, inputs, config = ns['prepare'](False)
        plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3'); plan._clock = lambda: now[0]
        try:
            game, _ = ns['auth'].authenticate(plan, session)
            init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
            from v5_server.business import h07_equipment, h08_weekly_mode_rules, h08_configured_shop, h07_station
            def forbidden(*args, **kwargs):
                raise AssertionError('unrelated provider was read')
            store_type = type(plan._settings_store.backend)
            read_history = store_type.read_history
            def bounded_read(store, head, offset, limit):
                if limit > 64:
                    raise AssertionError('unbounded history read')
                return read_history(store, head, offset, limit)
            now[0] += 60
            with patch.object(h07_equipment.Projector, 'render_into', forbidden), \
                 patch.object(h08_weekly_mode_rules.Projector, 'render_into', forbidden), \
                 patch.object(h08_configured_shop, 'allowed_targets', forbidden), \
                 patch.object(h07_station, 'allowed_targets', forbidden), \
                 patch.object(store_type, 'read_history', bounded_read):
                for index, command, request in ((1, 58002, {'nothing': 1}),
                                                (2, 58130, {'architecture_id': 6, 'pos_id': 1})):
                    body = plan._codec.encode(f'p58_pb.cs_{command}', request)
                    result = game.handle(ClientFrame(command, index, game._highest_server_index, body, 8))
                    game.responses_sent(result)
                    self.assertEqual(plan._codec.decode(f'p58_pb.sc_{command+1}', result[-1].body)['result'], 0)
        finally:
            plan._settings_store.close()
