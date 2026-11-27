from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_h07_hero_fragment_exchange import _Plan, _FakeBaseConnection, _NOW, _SCHEMA_PATH, _BINDING
from v5_server.business import h07_hero_fragment_exchange as exchange, h07_role_transactions as role
from v5_server.business import h07_settings_store, h09_receipts
from v5_server.business.h07_account_snapshot import OwnAccountConnection, InitializationError
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


def values(count=55, locked=False):
    from v5_server.business.h08_item_grants import _locked_hero_row
    return {10503: {'timestamp': _NOW - 10}, 14009: {
        'hero_info_list': [_locked_hero_row(1012)] if locked else [],
        'piece_list': [{'id': 1012, 'num': count}], 'archives': [], 'favorites': [], 'proposal_list': []},
        17009: {'material_list': []}, 32009: {'icon_list': []}, 28001: {'assignment_list': []}}


class FragmentUnlockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def harness(self, path, v):
        plan = _Plan(path, self.codec, v)
        self.addCleanup(plan._settings_store.close)
        connection = OwnAccountConnection(plan, _FakeBaseConnection(), 'game')
        connection._state = 'initialized'
        return plan, connection

    def request(self, connection, idx=1, ack=0, hero=1012):
        frame = ClientFrame(14016, idx, ack, self.codec.encode('p14_pb.cs_14016', {'id': hero}), 8)
        return exchange.handle_rpc(connection, frame)

    def test_new_and_locked_hero_complete_and_preserve_pieces(self):
        for locked in (False, True):
            with self.subTest(locked=locked), TemporaryDirectory() as tmp:
                source = values(57, locked)
                if locked: source[14009]['hero_info_list'][0]['hero_base_info']['exp'] = 77
                plan, conn = self.harness(Path(tmp) / 'settings.json', source)
                frames = self.request(conn)
                self.assertEqual([f.command for f in frames], [14019, 17023, 14017])
                self.assertEqual(self.codec.decode('p14_pb.sc_14019', frames[0].body),
                                 {'piece_list': [{'id': 1012, 'num': 7}]})
                note = self.codec.decode('p17_pb.sc_17023', frames[1].body)
                self.assertEqual({r['id'] for r in note['normal_items']}, {1012, 2110121})
                self.assertEqual(self.codec.decode('p14_pb.sc_14017', frames[-1].body), {'result': 0})
                saved = plan._settings_store.snapshot()
                own, _, _, _ = plan._role_projection(_NOW, saved, {}, {})
                hero = own['hero_info_list'][0]
                self.assertEqual(hero['unlock'], 1)
                self.assertEqual(hero['hero_base_info']['exp'], 77 if locked else 0)
                self.assertEqual(hero['hero_base_info']['using_skin'], 1012)
                self.assertEqual(own['piece_list'][0]['num'], 7)
                self.assertTrue(any(row['archive_id'] == 1012 for row in own['archives']))
                retry = self.request(conn, 2, frames[-1].server_index)
                self.assertEqual([f.command for f in retry], [14017])
                self.assertEqual(plan._settings_store.snapshot(), saved)
                plan._settings_store.close()

    def test_insufficient_invalid_and_failed_encoding_are_nonmutating(self):
        with TemporaryDirectory() as tmp:
            plan, conn = self.harness(Path(tmp) / 'settings.json', values(49))
            original = plan._settings_store.snapshot()
            frames = self.request(conn)
            self.assertEqual(self.codec.decode('p14_pb.sc_14017', frames[-1].body), {'result': 2})
            self.assertEqual(plan._settings_store.snapshot(), original)
            plan._settings_store.close()
        with TemporaryDirectory() as tmp:
            plan, conn = self.harness(Path(tmp) / 'settings.json', values())
            original = plan._settings_store.snapshot()
            self.assertEqual(self.codec.decode('p14_pb.sc_14017', self.request(conn, hero=99999)[-1].body), {'result': 2})
            self.assertEqual(plan._settings_store.snapshot(), original)
            plan._settings_store.close()
        with TemporaryDirectory() as tmp:
            plan, conn = self.harness(Path(tmp) / 'settings.json', values())
            original = plan._settings_store.snapshot()
            encode = self.codec.encode
            def broken(message, data):
                if message == 'p17_pb.sc_17023': raise CodecError('injected')
                return encode(message, data)
            with patch.object(self.codec, 'encode', side_effect=broken):
                frames = self.request(conn)
            self.assertEqual([f.command for f in frames], [14017])
            self.assertEqual(self.codec.decode('p14_pb.sc_14017', frames[0].body), {'result': 2})
            self.assertEqual(plan._settings_store.snapshot(), original)
            plan._settings_store.close()

    def test_receipt_and_capabilities_do_not_consume_instance_uid(self):
        tx = exchange.make_transaction(14016, {'id': 1012}, _NOW)
        report = h09_receipts.extract_transaction_batch({'role': [tx]}, role_results={('role', 1): []},
                                                         role_highwater={'servant': 8, 'equipment': 9})
        self.assertEqual(report['unsupported'], [])
        self.assertEqual(report['receipts'][0]['family'], 'hero_unlock')
        self.assertEqual(report['role_highwater'], {'servant': 8, 'equipment': 9})
        self.assertIn(1012, next(i for i in report['indexes'] if i['namespace'] == 'role-target:hero_exp')['entries'][0])

    def test_partial_locked_row_gets_defaults_without_losing_progress(self):
        v = values()
        v[14009]['hero_info_list'] = [{'hero_base_info': {'id': 1012, 'exp': 77,
                                        'level': 0, 'star': 0, 'skill': []}, 'unlock': 0}]
        tx = exchange.make_transaction(14016, {'id': 1012}, _NOW)
        result = exchange.preview_hero_unlock(tx, v[14009], v)
        base = result.own['hero_info_list'][0]['hero_base_info']
        self.assertEqual((base['exp'], base['level'], base['star']), (77, 1, 300))
        self.assertTrue(base['skill'])
        self.assertEqual(v[14009]['piece_list'][0]['num'], 55)

    def test_commit_failure_publishes_no_prepared_pushes(self):
        with TemporaryDirectory() as tmp:
            plan, conn = self.harness(Path(tmp) / 'settings.json', values())
            original = plan._settings_store.snapshot()
            error = h07_settings_store.SettingsStoreError('settings-store-role-revision-conflict')
            with patch.object(plan._settings_store, 'commit_role_transaction', side_effect=error):
                frames = self.request(conn)
            self.assertEqual([frame.command for frame in frames], [14017])
            self.assertEqual(self.codec.decode('p14_pb.sc_14017', frames[0].body), {'result': 2})
            self.assertEqual(plan._settings_store.snapshot(), original)
            plan._settings_store.close()

    def test_new_hero_can_be_grown_in_following_transaction(self):
        v = values(); v[12009] = {'user_level': 20}
        unlock = exchange.make_transaction(14016, {'id': 1012}, _NOW)
        growth = {'kind': 'hero_exp', 'target_id': 1012,
                  'items': [{'id': 40101, 'num': 1}], 'timestamp': _NOW}
        own, balances, _, _ = role.project_role_transactions(
            v, {'role_transactions': [unlock, growth]}, _NOW, {40101: 1}, {40101: 17009})
        self.assertEqual(own['hero_info_list'][0]['hero_base_info']['exp'], 500)
        self.assertEqual(balances[40101], 0)

    def test_every_admitted_hero_has_constructible_template_and_capabilities(self):
        for hero_id in sorted(exchange.unlockable_heroes()):
            with self.subTest(hero_id=hero_id):
                v = values()
                v[14009]['piece_list'] = [{'id': hero_id, 'num': 50}]
                tx = exchange.make_transaction(14016, {'id': hero_id}, _NOW)
                result = exchange.preview_hero_unlock(tx, v[14009], v)
                self.assertEqual(result.own['hero_info_list'][0]['hero_base_info']['id'], hero_id)
                targets = {}
                h07_settings_store._extend_granted_role_targets(targets, tx)
                self.assertIn(hero_id, targets['archive_wallpaper_hero'])

    def test_real_sql_current_typed_state_and_confirmed_reconstruction(self):
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint
        from v5_server.business.h09_state_codec import encode_state, decode_state, schema_fingerprint
        from v5_server.business.h09_sqlite_store import SQLiteStateStore, import_validated_legacy, canonical, StoreError
        from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
        from v5_server.business.h09_confirmed_effects import capture_initial, build_delta, verify_reconstruction
        from v5_server.business.h09_runtime_state import mutation_receipts
        v = values(); checkpoint = ReplayCheckpoint()
        role.project_role_transactions(v, {'role_transactions': []}, _NOW, {}, {}, checkpoint=checkpoint)
        before = checkpoint._entry[3]
        tx = exchange.make_transaction(14016, {'id': 1012}, _NOW)
        result = role.project_role_transactions(v, {'role_transactions': [tx]}, _NOW, {}, {}, checkpoint=checkpoint)
        after = checkpoint._entry[3]
        codec = self.codec
        before_payload = encode_state(before, codec=codec)
        after_payload = encode_state(after, codec=codec)
        state = {'format_version': 7, 'binding': _BINDING, 'revision': 7, 'skins': {}, 'role_transactions': [],
                 'daily_sign_claims': [], 'seven_day_sign_claims': [], 'monthly_card_claims': []}
        domain = {'version': 1, 'ruleset_id': 'test', 'context_sha256': schema_fingerprint(),
                  'frontier': {'role': 0}, 'payload': before_payload}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'state.sqlite3'
            import_validated_legacy(path, schema_sql=SCHEMA_SQL, state=state, original_json=canonical(state),
                                    save_id='fixture', binding=_BINDING, domains={'role': domain})
            store = SQLiteStateStore(path, binding=_BINDING, save_id='fixture')
            store.install_initial_checkpoint(capture_initial(store), schema_fingerprint())
            report = h09_receipts.extract_transaction_batch({'role': [tx]}, role_results={('role', 1): result[3][0]},
                                                             role_highwater={'servant': 0, 'equipment': 0})
            self.assertEqual(report['unsupported'], [])
            views = []
            for index in report['indexes']:
                view = store.index_set(index['namespace']) if index['kind'] == 'set' else store.index_map(index['namespace'])
                for key, value in index['entries']:
                    if index['kind'] == 'set': view.add(key)
                    else: view[key] = value
                views.append(view)
            domain_after = {**domain, 'frontier': {'role': 1}, 'payload': after_payload}
            prepared = {'domains': {'role': domain_after}, 'fields': {'skins': {}}, 'indexes': views,
                        'receipts': mutation_receipts(report['receipts']), 'appended': {'role': [tx]}}
            delta = build_delta({'role': before_payload}, {'skins': {}}, prepared, store.heads)
            store.commit(expected_revision=7, fields=prepared['fields'], appended=prepared['appended'],
                         domains=prepared['domains'], indexes=views, receipts=prepared['receipts'],
                         effects={('role', 1): {'format': 'ag-local-effect-v1', 'delta': delta}})
            self.assertEqual(verify_reconstruction(store)['commits'], 1)
            store.close()
            store = SQLiteStateStore(path, binding=_BINDING, save_id='fixture')
            try:
                restored = decode_state(store.load_domain('role')['payload'], codec=codec)
                self.assertEqual(restored['own']['piece_list'], [{'id': 1012, 'num': 5}])
                self.assertEqual(restored['own']['hero_info_list'][0]['unlock'], 1)
                self.assertEqual(restored['gear_projectors'][32009]._provider['icon_list'][0]['id'], 2110121)
                self.assertEqual(verify_reconstruction(store)['commits'], 1)
                self.assertIn(1012, store.index_set('role-target:hero_exp'))
                with self.assertRaises(StoreError):
                    store.commit(expected_revision=8, fields=prepared['fields'], appended=prepared['appended'],
                        domains=prepared['domains'], receipts=prepared['receipts'], effects={('role', 1): {}})
                self.assertEqual(store.revision, 8)
            finally: store.close()


if __name__ == '__main__': unittest.main()
