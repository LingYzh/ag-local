from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from v5_server.business import h08_item_use as timed


_HERO_FRAGMENT_FIXTURE = None


def _hero_fragment_fixture():
    """Load sibling test helpers by file path, independent of unittest's sys.path."""
    global _HERO_FRAGMENT_FIXTURE
    if _HERO_FRAGMENT_FIXTURE is not None:
        return _HERO_FRAGMENT_FIXTURE
    path = Path(__file__).resolve().with_name('test_h07_hero_fragment_exchange.py')
    name = '_local_test_h07_hero_fragment_exchange_fixture'
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError('hero-fragment test fixture could not be loaded')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    _HERO_FRAGMENT_FIXTURE = module
    return module


class TimedEntitlementTests(unittest.TestCase):
    def test_thoth_discount_coupon_expiry_uses_the_05_business_day_and_replays_cold(self):
        zone = timezone(timedelta(hours=8))
        before_boundary = int(datetime(2026, 11, 27, 4, 0, tzinfo=zone).timestamp())
        at_boundary = int(datetime(2026, 11, 27, 5, 0, tzinfo=zone).timestamp())
        late_day = int(datetime(2026, 11, 27, 23, 59, tzinfo=zone).timestamp())
        dec3_0500 = int(datetime(2026, 12, 3, 5, 0, tzinfo=zone).timestamp())
        dec4_0500 = int(datetime(2026, 12, 4, 5, 0, tzinfo=zone).timestamp())
        self.assertEqual(timed.thoth_discount_coupon_expiry(before_boundary), dec3_0500)
        self.assertEqual(timed.thoth_discount_coupon_expiry(at_boundary), dec4_0500)
        self.assertEqual(timed.thoth_discount_coupon_expiry(late_day), dec4_0500)

        values = {17007: {"invalid_item_list": []}, 17009: {"material_list": []}}
        own, balances, sources = {}, {}, {}
        first = timed.make_timed_material_transaction([{
            "id": 41721, "num": 1, "time_valid": dec4_0500,
        }], at_boundary)
        second = timed.make_timed_material_transaction([{
            "id": 41721, "num": 1, "time_valid": dec4_0500,
        }], at_boundary + 1)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)

        projector = timed.Projector(values)
        projector.apply(first, own, values, balances, sources)
        projector.apply(second, own, values, balances, sources)
        self.assertEqual(timed.active_material_rows(projector, at_boundary + 1), [
            {"id": 41721, "num": 2, "time_valid": dec4_0500},
        ])
        self.assertEqual(projector._notifications[-1][2]["normal_items"], [
            {"id": 41721, "num": 2, "time_valid": dec4_0500},
        ])

        expiry = timed.maintenance_transactions(projector, dec4_0500)[0]
        self.assertEqual(expiry["request"], {"batch_ids": [1], "entitlement_ids": []})
        projector.apply(expiry, own, values, balances, sources)
        queue = [{"id": 41721, "num": 2, "time_valid": dec4_0500}]
        self.assertEqual(projector._provider_updates[17007]["invalid_item_list"], queue)
        self.assertEqual(timed.active_material_rows(projector, dec4_0500), [])

        cold = timed.Projector(values)
        for transaction in (first, second, expiry):
            cold.apply(transaction, own, values, balances, sources)
        self.assertEqual(cold.private_response_dto(), projector.private_response_dto())
        self.assertEqual(cold._provider_updates[17007]["invalid_item_list"], queue)
        self.assertIsNone(timed.make_transaction(17012, {
            "use_item_list": [{"item_info": {"id": 41721, "num": 1}}],
        }, at_boundary))

    def test_capture_clock_and_choice_activation_expiry(self):
        now = int(datetime(2026, 11, 5, 16, 52, tzinfo=timezone.utc).timestamp())
        self.assertEqual(timed._timed_expiry(now, 30), 1796504400)
        self.assertEqual(timed._timed_expiry(now, 5), 1794344400)
        values = {17007: {'invalid_item_list': []}, 17009: {'material_list': [{'id': 30054, 'num': 2}]},
                  32009: {'poster_background_list': []}}
        own = {'hero_info_list': []}
        p = timed.Projector(values)
        choice = {'kind': 'timed_item_choice', 'target_id': 1, 'items': [], 'timestamp': now,
                  'request': {'selection_index': 1, 'count': 1, 'batch_id': 1, 'expires': 1796504400}}
        balances, sources = {30054: 2}, {30054: 17009}
        self.assertEqual(p.apply(choice, own, values, balances, sources), [{'id': 1010490205, 'num': 1}])
        self.assertEqual(balances[30054], 1)
        self.assertEqual(timed.active_material_rows(p, now), [{'id': 1010490205, 'num': 1, 'time_valid': 1796504400}])
        activate = {'kind': 'timed_item_activate', 'target_id': 1, 'items': [], 'timestamp': now,
                    'request': {'batch_id': 1, 'item_id': 1010490205, 'time_valid': 1796504400,
                                'entitlement_id': 2, 'expires': 1794344400}}
        self.assertEqual(p.apply(activate, own, values, balances, sources),
                         [{'id': 4601205, 'num': 1}, {'id': 1110490205, 'num': 1}])
        self.assertTrue(timed.skin_active(p, 1049, 104902, now))
        projected = timed.project_timed_own(p, own, now)
        self.assertEqual(projected['hero_info_list'][0]['unlocked_skin'], [{'skin_id': 104902, 'time': 1794344400}])
        provider = timed.project_timed_scenes(p, {32009: {'poster_background_list': []}}, now)
        self.assertEqual(provider[32009]['poster_background_list'][0]['lasted_time'], 1794344400)
        expiry = timed.maintenance_transactions(p, 1794344400)[0]
        p.apply(expiry, own, values, balances, sources)
        self.assertFalse(timed.skin_active(p, 1049, 104902, 1794344400))
        self.assertEqual(p._provider_updates[17007]['invalid_item_list'],
                         [{'id': 1110490205, 'num': 1, 'time_valid': 1794344400}])
        self.assertEqual(timed.maintenance_transactions(p, 1794344400), [])
        claimed, sources = timed.consume_expired_queue(p, p._provider_updates[17007])
        self.assertEqual(sources, [['entitlement', 2]])
        self.assertEqual(claimed._timed_entitlements, {})
        self.assertIn(2, p._timed_entitlements)

    def test_same_expiry_batches_are_distinct_oldest_first_and_permanent_wins(self):
        now = 1793897520; p = timed.Projector({})
        own = {'hero_info_list': []}; values = {32009: {'poster_background_list': []}}; balances = {30054: 2}; sources = {30054: 17009}
        wire = {'use_item_list': [{'item_info': {'id': 30054, 'num': 1, 'time_valid': 0}, 'use_list': [1]}]}
        first = timed.build_timed_transaction(p, wire, now); p.apply(first, own, values, balances, sources)
        second = timed.build_timed_transaction(p, wire, now); p.apply(second, own, values, balances, sources)
        self.assertEqual(set(p._timed_batches), {1, 2})
        self.assertEqual(timed.active_material_rows(p, now)[0]['num'], 2)
        activation = {'use_item_list': [{'item_info': {'id': 1010490205, 'num': 1,
                                                       'time_valid': first['request']['expires']}}]}
        tx = timed.build_timed_transaction(p, activation, now)
        self.assertEqual(tx['request']['batch_id'], 1)
        p.apply(tx, own, values, balances, sources)
        tx = timed.build_timed_transaction(p, activation, now)
        self.assertEqual(tx['request']['batch_id'], 2)
        p.apply(tx, own, values, balances, sources)
        permanent = timed.project_timed_own(p, {'hero_info_list': [{'hero_base_info': {'id': 1049},
                            'unlocked_skin': [{'skin_id': 104902, 'time': 0}]}]}, now)
        self.assertEqual(permanent['hero_info_list'][0]['unlocked_skin'], [{'skin_id': 104902, 'time': 0}])
        due = timed.maintenance_transactions(p, first['timestamp'] + 6 * 86400)[0]
        self.assertEqual(due['request']['entitlement_ids'], [3, 4])

    def test_real_codec_and_role_projection_for_both_17012_frames(self):
        fixture = _hero_fragment_fixture()
        _Plan, _FakeBaseConnection, _SCHEMA_PATH = fixture._Plan, fixture._FakeBaseConnection, fixture._SCHEMA_PATH
        from v5_server.business.h07_account_snapshot import OwnAccountConnection
        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.network.codec import Codec
        from v5_server.network.framing import ClientFrame
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        now = int(datetime(2026, 11, 5, 16, 52, tzinfo=timezone.utc).timestamp())
        values = {10503: {'timestamp': now}, 14009: {'hero_info_list': [], 'piece_list': [], 'archives': []},
                  17009: {'material_list': [{'id': 30054, 'num': 2}]},
                  17007: {'invalid_item_list': []}, 32009: {'poster_background_list': []}, 28001: {'assignment_list': []}}
        with TemporaryDirectory() as tmp:
            plan = _Plan(Path(tmp) / 'settings.json', codec, values); plan._now_value = now
            conn = OwnAccountConnection(plan, _FakeBaseConnection(), 'game'); conn._state = 'initialized'
            try:
                request = {'use_item_list': [{'item_info': {'id': 30054, 'num': 1, 'time_valid': 0}, 'use_list': [1]}]}
                body = codec.encode('p17_pb.cs_17012', request)
                frame = ClientFrame(17012, 1, 0, body, 8)
                frames = timed.handle_item_use_rpc(conn, frame, codec.decode('p17_pb.cs_17012', body))
                self.assertEqual([f.command for f in frames], [17023, 17023, 17013])
                self.assertEqual(codec.decode('p17_pb.sc_17023', frames[0].body)['normal_items'][0]['time_valid'], 1796504400)
                request = {'use_item_list': [{'item_info': {'id': 1010490205, 'num': 1, 'time_valid': 1796504400}}]}
                body = codec.encode('p17_pb.cs_17012', request)
                frame = ClientFrame(17012, 2, frames[-1].server_index, body, 8)
                frames = timed.handle_item_use_rpc(conn, frame, codec.decode('p17_pb.cs_17012', body))
                self.assertEqual([f.command for f in frames], [17023, 17023, 17013])
                self.assertEqual(codec.decode('p17_pb.sc_17013', frames[-1].body)['drop_list'],
                                 [{'id': 4601205, 'num': 1}, {'id': 1110490205, 'num': 1}])
                self.assertEqual(plan._settings_store.snapshot()['revision'], 2)
            finally: plan._settings_store.close()

    def test_expiry_clears_temporary_wear_and_scene_but_keeps_permanent(self):
        now = 1793897520; expiry = timed._timed_expiry(now, 5)
        p = timed.Projector({}); p._timed_entitlements = {2: {'hero_id': 1049, 'skin_id': 104902,
            'skin_item_id': 1110490205, 'scene_id': 6012, 'background_item_id': 4601205,
            'expires': expiry, 'obtained': now, 'source_batch_id': 1}}
        p._next_timed_batch_id = 3
        own = {'hero_info_list': [{'hero_base_info': {'id': 1049, 'using_skin': 104902, 'battle_using_skin': 104902},
                                    'unlocked_skin': [{'skin_id': 104902, 'time': expiry}]}]}
        values = {17007: {'invalid_item_list': []}, 32009: {'poster_background_id': 6012,
                  'poster_background_list': [{'id': 6005, 'lasted_time': 0, 'obtain_time': 1},
                                             {'id': 6012, 'lasted_time': expiry, 'obtain_time': now}]}}
        p.apply(timed.maintenance_transactions(p, expiry)[0], own, values, {}, {})
        self.assertEqual(own['hero_info_list'][0]['unlocked_skin'], [])
        self.assertEqual(own['hero_info_list'][0]['hero_base_info']['using_skin'], 0)
        self.assertEqual(own['hero_info_list'][0]['hero_base_info']['battle_using_skin'], 0)
        self.assertEqual(p._provider_updates[32009]['poster_background_id'], 6005)
        self.assertEqual([x['id'] for x in p._provider_updates[32009]['poster_background_list']], [6005])

    def test_batch_rejects_all_if_later_selection_invalid(self):
        fixture = _hero_fragment_fixture()
        _Plan, _FakeBaseConnection, _SCHEMA_PATH = fixture._Plan, fixture._FakeBaseConnection, fixture._SCHEMA_PATH
        from v5_server.business.h07_account_snapshot import OwnAccountConnection
        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.network.codec import Codec
        from v5_server.network.framing import ClientFrame
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256); now = 1793897520
        values = {10503: {'timestamp': now}, 14009: {'hero_info_list': [], 'piece_list': [], 'archives': []},
                  17009: {'material_list': [{'id': 30054, 'num': 2}]}, 28001: {'assignment_list': []}}
        with TemporaryDirectory() as tmp:
            plan = _Plan(Path(tmp) / 'settings.json', codec, values); plan._now_value = now
            conn = OwnAccountConnection(plan, _FakeBaseConnection(), 'game'); conn._state = 'initialized'
            try:
                request = {'use_item_list': [
                    {'item_info': {'id': 30054, 'num': 1, 'time_valid': 0}, 'use_list': [1]},
                    {'item_info': {'id': 30054, 'num': 1, 'time_valid': 0}, 'use_list': [9]}]}
                body = codec.encode('p17_pb.cs_17012', request)
                frames = timed.handle_item_use_rpc(conn, ClientFrame(17012, 1, 0, body, 8), request)
                self.assertEqual([frame.command for frame in frames], [17013])
                self.assertEqual(codec.decode('p17_pb.sc_17013', frames[0].body)['result'], 2)
                self.assertEqual(plan._settings_store.snapshot()['revision'], 0)
            finally: plan._settings_store.close()

    def test_frame_encoding_and_commit_failure_have_no_writes(self):
        fixture = _hero_fragment_fixture()
        _Plan, _FakeBaseConnection, _SCHEMA_PATH = fixture._Plan, fixture._FakeBaseConnection, fixture._SCHEMA_PATH
        from v5_server.business.h07_account_snapshot import OwnAccountConnection
        from v5_server.business.h07_settings_store import SettingsStoreError
        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.network.codec import Codec, CodecError
        from v5_server.network.framing import ClientFrame
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256); now = 1793897520
        values = {10503: {'timestamp': now}, 14009: {'hero_info_list': [], 'piece_list': [], 'archives': []},
                  17009: {'material_list': [{'id': 30054, 'num': 1}]}, 28001: {'assignment_list': []}}
        request = {'use_item_list': [{'item_info': {'id': 30054, 'num': 1}, 'use_list': [1]}]}
        for failure in ('encoding', 'commit'):
            with self.subTest(failure=failure), TemporaryDirectory() as tmp:
                plan = _Plan(Path(tmp) / 'settings.json', codec, values); plan._now_value = now
                conn = OwnAccountConnection(plan, _FakeBaseConnection(), 'game'); conn._state = 'initialized'
                try:
                    original = plan._settings_store.snapshot()
                    body = codec.encode('p17_pb.cs_17012', request)
                    frame = ClientFrame(17012, 1, 0, body, 8)
                    if failure == 'encoding':
                        encode = codec.encode
                        def fail_one(message, payload):
                            if message == 'p17_pb.sc_17023': raise CodecError('injected')
                            return encode(message, payload)
                        context = patch.object(codec, 'encode', side_effect=fail_one)
                    else:
                        context = patch.object(plan._settings_store, 'commit_role_transaction',
                            side_effect=SettingsStoreError('settings-store-role-revision-conflict'))
                    with context: frames = timed.handle_item_use_rpc(conn, frame, request)
                    self.assertEqual([f.command for f in frames], [17013])
                    self.assertEqual(codec.decode('p17_pb.sc_17013', frames[0].body)['result'], 2)
                    self.assertEqual(plan._settings_store.snapshot(), original)
                finally: plan._settings_store.close()

    def test_generated_expiry_and_claim_receipts_use_distinct_source_ids(self):
        from v5_server.business import h08_expired_materials, h09_receipts
        now = 1793897520; expiry = timed._timed_expiry(now, 5)
        p = timed.Projector({}); p._timed_entitlements = {
            ident: {'hero_id': 1049, 'skin_id': 104902, 'skin_item_id': 1110490205,
                    'scene_id': 6012, 'background_item_id': 4601205, 'expires': expiry,
                    'obtained': now, 'source_batch_id': ident - 2} for ident in (3, 4)}
        p._next_timed_batch_id = 5
        values = {17007: {'invalid_item_list': []}, 15009: {'currency_list': []}}
        tx = timed.maintenance_transactions(p, expiry)[0]
        p.apply(tx, {'hero_info_list': []}, values, {}, {})
        report = h09_receipts.extract_transaction_batch({'role': [tx]}, role_results={('role', 1): []})
        self.assertEqual(report['unsupported'], [])
        self.assertEqual(len(report['receipts']), 2)
        provider = p._provider_updates[17007]
        after_p, source_ids = timed.consume_expired_queue(p, provider)
        self.assertEqual(source_ids, [['entitlement', 3], ['entitlement', 4]])
        before = h08_expired_materials.Projector({17007: provider})
        claim = h08_expired_materials.make_transaction(17018, {}, expiry)
        wallet, origins = {}, {}
        after = deepcopy(before)
        values = {17007: provider, 15009: {'currency_list': []}}
        rewards = after.apply(claim, {}, values, wallet, origins)
        proof = {('role', 1): {'before_projector': before, 'after_projector': after,
                                'values': values, 'timed_sources': source_ids}}
        report = h09_receipts.extract_transaction_batch({'role': [claim]},
            role_results={('role', 1): rewards}, event_proofs=proof)
        self.assertEqual(report['unsupported'], [])
        self.assertEqual(sum(row['family'] == 'timed_expired_claim' for row in report['receipts']), 2)
        self.assertEqual(wallet[2], 20000)
        self.assertEqual(after_p._timed_entitlements, {})

    def test_timed_role_checkpoints_in_real_sql_and_confirmed_reconstruction(self):
        from v5_server.business import h07_role_transactions as role, h09_receipts
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint
        from v5_server.business.h09_sqlite_store import SQLiteStateStore, import_validated_legacy, canonical
        from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
        from v5_server.business.h09_state_codec import encode_state, decode_state, schema_fingerprint
        from v5_server.business.h09_confirmed_effects import capture_initial, build_delta, verify_reconstruction
        from v5_server.business.h09_runtime_state import mutation_receipts
        from v5_server.network.codec import Codec
        fixture = _hero_fragment_fixture()
        _SCHEMA_PATH, _BINDING = fixture._SCHEMA_PATH, fixture._BINDING
        from v5_server.business.h06_session import SCHEMA_SHA256
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256); now = 1793897520
        values = {10503: {'timestamp': now}, 14009: {'hero_info_list': [], 'piece_list': [], 'archives': []},
                  17009: {'material_list': [{'id': 30054, 'num': 1}]}, 17007: {'invalid_item_list': []},
                  32009: {'poster_background_list': []}, 28001: {'assignment_list': []}}
        checkpoint = ReplayCheckpoint(); ledger = []
        role.project_role_transactions(values, {'role_transactions': ledger}, now, {30054: 1}, {30054: 17009}, checkpoint=checkpoint)
        initial_payload = encode_state(checkpoint._entry[3], codec=codec)
        state = {'format_version': 7, 'binding': _BINDING, 'revision': 7, 'skins': {}, 'role_transactions': [],
                 'daily_sign_claims': [], 'seven_day_sign_claims': [], 'monthly_card_claims': []}
        domain = {'version': 1, 'ruleset_id': 'test', 'context_sha256': schema_fingerprint(),
                  'frontier': {'role': 0}, 'payload': initial_payload}
        p = timed.Projector(values)
        selection = {'use_item_list': [{'item_info': {'id': 30054, 'num': 1}, 'use_list': [1]}]}
        first = timed.build_timed_transaction(p, selection, now); p.apply(first, {'hero_info_list': []}, values, {30054: 1}, {30054: 17009})
        activate = {'use_item_list': [{'item_info': {'id': 1010490205, 'num': 1, 'time_valid': first['request']['expires']}}]}
        second = timed.build_timed_transaction(p, activate, now); p.apply(second, {'hero_info_list': []}, values, {}, {})
        later = second['request']['expires']; third = timed.maintenance_transactions(p, later)[0]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'timed.sqlite3'
            import_validated_legacy(path, schema_sql=SCHEMA_SQL, state=state, original_json=canonical(state),
                                    save_id='fixture', binding=_BINDING, domains={'role': domain})
            store = SQLiteStateStore(path, binding=_BINDING, save_id='fixture')
            try:
                store.install_initial_checkpoint(capture_initial(store), schema_fingerprint())
                previous_payload = initial_payload
                for index, tx in enumerate((first, second, third), 1):
                    ledger.append(tx)
                    projected = role.project_role_transactions(values, {'role_transactions': ledger}, tx['timestamp'],
                        {30054: 1}, {30054: 17009}, checkpoint=checkpoint)
                    payload = encode_state(checkpoint._entry[3], codec=codec)
                    report = h09_receipts.extract_transaction_batch({'role': [tx]}, role_results={('role', 1): projected[3][-1]})
                    self.assertEqual(report['unsupported'], [])
                    next_domain = {**domain, 'frontier': {'role': index}, 'payload': payload}
                    prepared = {'domains': {'role': next_domain}, 'fields': {'skins': {}}, 'indexes': [],
                                'receipts': mutation_receipts(report['receipts']), 'appended': {'role': [tx]}}
                    delta = build_delta({'role': previous_payload}, {'skins': {}}, prepared, store.heads)
                    store.commit(expected_revision=store.revision, fields=prepared['fields'], appended=prepared['appended'],
                        domains=prepared['domains'], receipts=prepared['receipts'],
                        effects={('role', 1): {'format': 'ag-local-effect-v1', 'delta': delta}})
                    previous_payload = payload
                self.assertEqual(verify_reconstruction(store)['commits'], 3)
                store.close()
                store = SQLiteStateStore(path, binding=_BINDING, save_id='fixture')
                restored = decode_state(store.load_domain('role')['payload'], codec=codec)
                timed_state = restored['gear_projectors'][timed.REPLAY_KEY]
                self.assertEqual(timed.maintenance_transactions(timed_state, later), [])
                self.assertTrue(timed_state._timed_entitlements[2]['queued'])
                self.assertEqual(restored['gear_projectors'][17007]._provider['invalid_item_list'][0]['id'], 1110490205)
                self.assertEqual(verify_reconstruction(store)['commits'], 3)
            finally: store.close()

    def test_role_replay_claim_consumes_exact_timed_queue_without_restore(self):
        from v5_server.business import h07_role_transactions as role, h08_expired_materials
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint
        now = 1793897520
        values = {10503: {'timestamp': now}, 14009: {'hero_info_list': [], 'piece_list': [], 'archives': []},
                  15009: {'currency_list': [{'id': 2, 'num': 0}]},
                  17009: {'material_list': [{'id': 30054, 'num': 1}]},
                  17007: {'invalid_item_list': []}, 32009: {'poster_background_list': []}, 28001: {'assignment_list': []}}
        p = timed.Projector(values); own = {'hero_info_list': []}; balances = {30054: 1, 2: 0}; sources = {30054: 17009, 2: 15009}
        first = timed.build_timed_transaction(p, {'use_item_list': [{'item_info': {'id': 30054, 'num': 1}, 'use_list': [1]}]}, now)
        p.apply(first, own, values, balances, sources)
        second = timed.build_timed_transaction(p, {'use_item_list': [{'item_info': {'id': 1010490205, 'num': 1,
                                        'time_valid': first['request']['expires']}}]}, now)
        p.apply(second, own, values, balances, sources)
        expiry = second['request']['expires']; third = timed.maintenance_transactions(p, expiry)[0]
        claim = h08_expired_materials.make_transaction(17018, {}, expiry)
        checkpoint = ReplayCheckpoint(); overlays = {}
        _, result, _, rewards = role.project_role_transactions(values, {'role_transactions': [first, second, third, claim]},
            expiry, {30054: 1, 2: 0}, {30054: 17009, 2: 15009}, checkpoint=checkpoint, provider_overlays=overlays)
        self.assertEqual(result[2], 10000)
        self.assertEqual(rewards[-1], [{'id': 2, 'num': 10000}])
        self.assertEqual(overlays[17007]['invalid_item_list'], [])
        state = checkpoint._entry[3]['gear_projectors'][timed.REPLAY_KEY]
        self.assertEqual(state._timed_entitlements, {})
        self.assertNotIn(17007, state._provider_updates)

    def test_generated_sql_auth_use_and_expiry_in_one_commit(self):
        import sys
        from contextlib import ExitStack
        from datetime import datetime, timezone
        from unittest.mock import patch
        from v5_server.business import h07_account_snapshot as fresh
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        from v5_server.network.framing import ClientFrame
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass')
        source = source.replace('h09_state_parts.StateParts._check_aliases = debug_check', 'pass')
        source = source.replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'timed_qa_fixture'}
        exec(compile(source, 'policy10_sql_qa_fixture', 'exec'), ns)
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup)
        ns['OUT'] = Path(temp.name)
        ns['NOW'] = int(datetime(2026, 11, 18, 14, tzinfo=timezone.utc).timestamp())
        prior_auth_now = ns['auth'].NOW
        self.addCleanup(setattr, ns['auth'], 'NOW', prior_auth_now)
        ns['auth'].NOW = ns['NOW']
        now = ns['NOW']; original = fresh._build_fresh_save
        def generated_with_fixture(*args, **kwargs):
            from v5_server.business.h08_item_grants import _locked_hero_row
            from v5_server.business.h07_favor_gifts import ensure_owned_archives
            built = original(*args, **kwargs)
            materials = next(r['values']['material_list'] for r in built['seed']['records'] if r['command'] == 17009)
            materials.append({'id': 30054, 'num': 2})
            own = next(r['values'] for r in built['seed']['records'] if r['command'] == 14009)
            hero = _locked_hero_row(1049); hero['unlock'] = 1
            own['hero_info_list'].append(hero); ensure_owned_archives(own)
            built['content']['allowed_hero_skins']['1049'] = [1049]
            if 'backhome_details' in built['navigation']:
                from v5_server.business.h08_backhome_details import fresh_backhome
                home = next(r for r in built['seed']['records'] if r['command'] == 58001)
                home['values'], detail = fresh_backhome(own, home['values']['last_fatigue_update_time'])
                built['navigation']['backhome_details']['details'] = detail
            seed_hash = fresh.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = seed_hash
            if 'backhome_details' in built['navigation']:
                built['navigation']['backhome_details']['seed_sha256'] = seed_hash
            built['progression']['seed_sha256'] = seed_hash
            return built
        with patch.object(fresh, '_build_fresh_save', side_effect=generated_with_fixture):
            path, _, inputs, config = ns['prepare'](True)
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            clock = [now]; plan._clock = lambda: clock[0]
            try:
                guard = ExitStack()
                self.addCleanup(guard.close)
                for sentinel in ns['auth'].forbid_scan(): guard.enter_context(sentinel)
                game, broker = ns['auth'].authenticate(plan, session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                def request(index, payload):
                    body = plan._codec.encode('p17_pb.cs_17012', payload)
                    result = game.handle(ClientFrame(17012, index, 0, body, 8)); game.responses_sent(result)
                    return result
                first = request(1, {'use_item_list': [{'item_info': {'id': 30054, 'num': 1}, 'use_list': [1]}]})
                self.assertEqual([f.command for f in first], [17023, 17023, 17013])
                film = plan._codec.decode('p17_pb.sc_17023', first[0].body)['normal_items'][0]
                second = request(2, {'use_item_list': [{'item_info': {'id': film['id'], 'num': 1,
                                                                      'time_valid': film['time_valid']}}]})
                self.assertEqual([f.command for f in second], [17023, 17023, 17013])
                deadline = plan._codec.decode('p17_pb.sc_17023', second[0].body)['normal_items'][0]['time_valid']
                body = plan._codec.encode('p14_pb.cs_14034', {'hero_id': 1049, 'skin_id': 104902})
                dressed = game.handle(ClientFrame(14034, 3, 0, body, 8)); game.responses_sent(dressed)
                self.assertEqual(plan._codec.decode('p14_pb.sc_14035', dressed[-1].body)['result'], 0)
                self.assertEqual(plan._settings_store.snapshot()['skins']['1049'], 104902)
                scene_body = plan._codec.encode('p32_pb.cs_32108', {'poster_background_id': 6012})
                scene = game.handle(ClientFrame(32108, 4, 0, scene_body, 8)); game.responses_sent(scene)
                self.assertEqual(plan._codec.decode('p32_pb.sc_32109', scene[-1].body)['result'], 0)
                self.assertEqual(plan._settings_store.snapshot()['scene'], 6012)
                clock[0] = deadline
                before = plan._settings_store.backend.revision
                def durable_state():
                    db = plan._settings_store.backend
                    return (db.revision, db.commit_id, {k: v.count for k, v in db.heads.items()},
                            db._conn.execute('SELECT count(*) FROM claim_receipts').fetchone()[0],
                            plan._settings_store.snapshot()['skins'])
                unchanged = durable_state()
                sequence = (game._last_request_index, game._last_ack,
                            game._highest_server_index, game._next_server_index)
                body = plan._codec.encode('p17_pb.cs_17018', {'nothing': 0})
                from v5_server.business import h07_account_snapshot as account
                from v5_server.business.h09_sqlite_store import StoreError
                from v5_server.business.h07_settings_store import SettingsStoreError
                from v5_server.business.h07_initialization import InitializationError
                from v5_server.network.framing import FramingError
                original_encode = account.encode_server_frame
                def reject_expiry_frame(outbound):
                    if outbound.command == 17007: raise FramingError('injected-expiry-frame')
                    return original_encode(outbound)
                with patch.object(account, 'encode_server_frame', side_effect=reject_expiry_frame):
                    with self.assertRaises(InitializationError): game.handle(ClientFrame(17018, 5, 0, body, 8))
                self.assertEqual(durable_state(), unchanged)
                self.assertEqual((game._last_request_index, game._last_ack,
                                  game._highest_server_index, game._next_server_index), sequence)
                game.close(); clock[0] = now
                game, broker = ns['auth'].authenticate(plan, session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                clock[0] = deadline
                sequence = (game._last_request_index, game._last_ack,
                            game._highest_server_index, game._next_server_index)
                def reject_business_frame(outbound):
                    if outbound.command == 17019: raise FramingError('injected-business-frame')
                    return original_encode(outbound)
                with patch.object(account, 'encode_server_frame', side_effect=reject_business_frame):
                    with self.assertRaises(InitializationError): game.handle(ClientFrame(17018, 1, 0, body, 8))
                self.assertEqual(durable_state(), unchanged)
                self.assertEqual((game._last_request_index, game._last_ack,
                                  game._highest_server_index, game._next_server_index), sequence)
                game.close(); clock[0] = now
                game, broker = ns['auth'].authenticate(plan, session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                clock[0] = deadline
                with patch.object(plan._settings_store.backend, 'commit', side_effect=StoreError('injected-sql-failure')):
                    with self.assertRaises((InitializationError, SettingsStoreError)): game.handle(ClientFrame(17018, 1, 0, body, 8))
                self.assertEqual(durable_state(), unchanged)
                game.close(); clock[0] = now
                game, broker = ns['auth'].authenticate(plan, session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                clock[0] = deadline
                frames = game.handle(ClientFrame(17018, 1, 0, body, 8)); game.responses_sent(frames)
                self.assertEqual(plan._settings_store.backend.revision, before + 1)
                self.assertIn(17007, [f.command for f in frames])
                self.assertEqual(plan._codec.decode('p17_pb.sc_17019', frames[-1].body)['result'], 0)
                self.assertEqual(plan._settings_store.snapshot()['skins']['1049'], 0)
                self.assertEqual(plan._settings_store.snapshot()['battle_skins']['1049'], 0)
                self.assertEqual(plan._settings_store.snapshot()['scene'], 6000)
                families = dict(plan._settings_store.backend._conn.execute(
                    "SELECT family, count(*) FROM claim_receipts WHERE family IN ('timed_item_expire','timed_expired_claim') GROUP BY family"))
                self.assertEqual(families, {'timed_item_expire': 1, 'timed_expired_claim': 1})
                head = plan._settings_store.backend.heads['role'].count
                repeated = game.handle(ClientFrame(17018, 2, 0, body, 8)); game.responses_sent(repeated)
                self.assertEqual(plan._settings_store.backend.revision, before + 1)
                self.assertEqual(plan._settings_store.backend.heads['role'].count, head)
                again = request(3, {'use_item_list': [{'item_info': {'id': 30054, 'num': 1}, 'use_list': [1]}]})
                new_film = plan._codec.decode('p17_pb.sc_17023', again[0].body)['normal_items'][0]
                again = request(4, {'use_item_list': [{'item_info': {'id': new_film['id'], 'num': 1,
                                                                     'time_valid': new_film['time_valid']}}]})
                second_deadline = plan._codec.decode('p17_pb.sc_17023', again[0].body)['normal_items'][0]['time_valid']
                clock[0] = second_deadline
                game.close(); ns['auth'].NOW = clock[0]
                game, broker = ns['auth'].authenticate(plan, session)
                before_login = plan._settings_store.backend.revision
                commit_before_login = plan._settings_store.backend.commit_id
                heads_before = {k: v.count for k, v in plan._settings_store.backend.heads.items()}
                unchanged_login = durable_state()
                from v5_server.business import h07_initialization
                original_body_encode = plan._codec.encode
                def reject_login_body(message, payload):
                    if message == 'p17_pb.sc_17007': raise CodecError('injected-login-body')
                    return original_body_encode(message, payload)
                from v5_server.network.codec import CodecError
                with patch.object(plan._codec, 'encode', side_effect=reject_login_body):
                    with self.assertRaises(InitializationError): game.handle(ClientFrame(10200, 0, 0, b'', 8))
                self.assertEqual(durable_state(), unchanged_login)
                game.close(); game, broker = ns['auth'].authenticate(plan, session)
                original_init_frame = h07_initialization.encode_server_frame
                def reject_login_frame(outbound):
                    if outbound.command == 17007: raise FramingError('injected-login-frame')
                    return original_init_frame(outbound)
                with patch.object(h07_initialization, 'encode_server_frame', side_effect=reject_login_frame):
                    with self.assertRaises(InitializationError): game.handle(ClientFrame(10200, 0, 0, b'', 8))
                self.assertEqual(durable_state(), unchanged_login)
                game.close(); game, broker = ns['auth'].authenticate(plan, session)
                with patch.object(plan._settings_store.backend, 'commit', side_effect=StoreError('injected-login-sql')):
                    with self.assertRaises(InitializationError): game.handle(ClientFrame(10200, 0, 0, b'', 8))
                self.assertEqual(durable_state(), unchanged_login)
                game.close(); game, broker = ns['auth'].authenticate(plan, session)
                initialized = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(initialized)
                self.assertEqual(plan._settings_store.backend.revision, before_login + 1)
                self.assertNotEqual(plan._settings_store.backend.commit_id, commit_before_login)
                # The expiry crosses the UTC+8 weekly boundary. The commit
                # covers the due role facts and the persistent period marker.
                role_delta = plan._settings_store.backend.heads['role'].count - heads_before['role']
                self.assertEqual(role_delta, 6)
                tail = list(plan._settings_store.backend.read_history(
                    plan._settings_store.backend.heads['role'], heads_before['role'], role_delta))
                self.assertEqual([row['kind'] for row in tail],
                                 ['timed_item_expire', 'passport_period_rollover',
                                  'passport_period_free_track', 'idol_daily_refresh',
                                  'idol_weekly_open', 'pt_scroll_login'])
                committed = plan._settings_store.backend._conn.execute(
                    'SELECT stream,kind FROM journal_records WHERE commit_id=? ORDER BY global_seq',
                    (plan._settings_store.backend.commit_id,)).fetchall()
                self.assertEqual(committed, [('role','timed_item_expire'),
                    ('role','passport_period_rollover'),('role','passport_period_free_track'),
                    ('role','idol_daily_refresh'),('role','idol_weekly_open'),('role','pt_scroll_login'),
                    ('login','actual_login'),('settings','weekly_period_transition')])
                self.assertEqual(plan._settings_store.backend.heads['login'].count, heads_before['login'] + 1)
                second_claim = game.handle(ClientFrame(17018, 1, 0, body, 8)); game.responses_sent(second_claim)
                self.assertEqual(plan._codec.decode('p17_pb.sc_17019', second_claim[-1].body)['result'], 0)
                families = dict(plan._settings_store.backend._conn.execute(
                    "SELECT family, count(*) FROM claim_receipts WHERE family IN ('timed_item_expire','timed_expired_claim') GROUP BY family"))
                self.assertEqual(families, {'timed_item_expire': 2, 'timed_expired_claim': 2})
                guard.close()
                self.assertEqual(verify_reconstruction(plan._settings_store.backend)['commits'], 10)
                game.close()
            finally: plan.close()
            ns['auth'].NOW = clock[0]
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            plan._clock = lambda: clock[0]
            try:
                self.assertEqual(plan._settings_store.backend.revision, before + 5)
                state = plan._sqlite_runtime.role_state['gear_projectors'][timed.REPLAY_KEY]
                self.assertEqual(state._timed_entitlements, {})
                self.assertEqual(verify_reconstruction(plan._settings_store.backend)['commits'], 10)
            finally: plan.close()


if __name__ == '__main__': unittest.main()
