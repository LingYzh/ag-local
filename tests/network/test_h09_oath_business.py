"""Offline contract tests for the local oath compatibility policy."""
from copy import deepcopy
import unittest
import tempfile
from pathlib import Path
import sys
from unittest.mock import patch

from v5_server.business import h08_oath_story_reads as oath, h08_oath_story_read_rules as rules


def values():
    return {14009: {'hero_info_list': [{'hero_base_info': {'id': 1049}, 'unlock': 1,
                                         'trust': {'level': 5}, 'clear_times': 0}], 'archives': []},
            17009: {'material_list': [{'id': 41710, 'num': 1}]},
            24009: {'user_chapter_list': []},
            32009: {'poster_girl': 1049, 'icon_frame_list': [], 'tag_info_list': [], 'chat_bubble_list': []}}


class OathBusinessTests(unittest.TestCase):
    def test_dorm_events_use_actual_room_and_accepted_gift(self):
        seed = values(); projector = oath.Projector(seed)
        create = oath.make_business_transaction(14514, {'hero_id': 1049}, 1_800_000_000)
        projector.apply(create, seed[14009], seed, {41710: 1}, {41710: 17009})
        seed[58001] = {'dorm': [{'id': 6, 'archives_id': [1049]}]}
        oath.observe_accepted_event(projector, {'kind': 'dorm_deploy'}, seed[14009], seed)
        task_for = lambda condition: next(rule_id for rule_id, rule in rules.OATH_TASKS.items()
            if rule['hero_id'] == 1049 and rule['condition'] == condition)
        self.assertEqual(projector._oath_state['tasks'][task_for(2022)]['progress'], 1)
        projector._oath_state['heroes'][1049]['oath_level'] = 2
        oath._sync_tasks(projector._oath_state, 1049, seed[14009], seed)
        tx = {'kind': 'dorm_gift', 'request': {'hero_id': 1049, 'furniture': [{'id': 951001, 'num': 2}]}}
        oath.observe_accepted_event(projector, tx, seed[14009], seed)
        self.assertEqual(projector._oath_state['tasks'][task_for(410001)]['progress'], rules.OATH_TASKS[task_for(410001)]['need'])

    def test_proficiency_fact_requires_exact_preceding_manual_battle(self):
        from v5_server.business.h07_role_transactions import proficiency_transaction, validate_proficiency_pair
        battle = {'kind': 'resource_battle', 'target_id': 2010105, 'items': [], 'timestamp': 1800000000,
                  'request': {'battle_id': 42, 'hero_ids': [1049], 'battle_times': 3}}
        fact = proficiency_transaction(battle)
        validate_proficiency_pair(battle, fact)
        self.assertEqual(fact['request']['battle_times'], 3)
        for key, value in (('battle_id', 43), ('hero_ids', [1048]), ('battle_times', 4),
                           ('battle_kind', 'equip_battle')):
            altered = deepcopy(fact); altered['request'][key] = value
            with self.assertRaises(ValueError):
                validate_proficiency_pair(battle, altered)
        sweep = deepcopy(battle); sweep['kind'] = 'resource_sweep'
        self.assertIsNone(proficiency_transaction(sweep))
        with self.assertRaises(ValueError):
            validate_proficiency_pair(sweep, fact)

    def test_creation_uses_owned_qualification_and_ring_with_four_zero_tasks(self):
        seed = values()
        provider, assignments = oath.oath_initialization(seed)
        self.assertEqual(provider['hero_oath'][0]['hero_id'], 1049)
        self.assertFalse(provider['hero_oath'][0]['oath'])
        self.assertEqual(assignments['assignment_list'], [])
        projector = oath.Projector(seed)
        tx = oath.make_business_transaction(14514, {'hero_id': 1049}, 1_800_000_000)
        balances, sources = {41710: 1}, {41710: 17009}
        self.assertEqual(projector.apply(tx, seed[14009], seed, balances, sources), [])
        self.assertEqual(balances[41710], 0)
        state = projector.private_response_dto()
        self.assertTrue(state['oath']['hero_oath'][0]['oath'])
        self.assertEqual({r['id'] for r in state['assignments']['assignment_list']}, set(range(104901, 104905)))
        self.assertTrue(all(not r['progress'] and not r['complete_flag'] for r in state['assignments']['assignment_list']))
        before = deepcopy(state)
        bad = values(); bad[14009]['hero_info_list'][0]['trust']['level'] = 4
        with self.assertRaises(ValueError):
            oath.Projector(bad).apply(tx, bad[14009], bad, {41710: 1}, {41710: 17009})
        self.assertEqual(projector.private_response_dto(), before)

    def test_hall_progress_and_nickname_cooldown(self):
        seed = values(); projector = oath.Projector(seed)
        create = oath.make_business_transaction(14514, {'hero_id': 1049}, 1_800_000_000)
        projector.apply(create, seed[14009], seed, {41710: 1}, {41710: 17009})
        for _ in range(3):
            oath.observe_accepted_event(projector, {'kind': 'hall_interaction'}, seed[14009], seed)
        self.assertEqual(projector._oath_state['tasks'][104901]['progress'], 3)
        self.assertFalse(oath.observe_accepted_event(projector, {'kind': 'hall_interaction'}, seed[14009], seed))
        rename = oath.make_business_transaction(14516, {'hero_id': 1049, 'nick': 'Name'}, 1_800_000_010)
        projector.apply(rename, seed[14009], seed, {}, {})
        next_name = oath.make_business_transaction(14516, {'hero_id': 1049, 'nick': 'Other'}, 1_800_000_011)
        with self.assertRaises(ValueError):
            projector.apply(next_name, seed[14009], seed, {}, {})
        self.assertIsNone(oath.make_business_transaction(14514, {'hero_id': 1049, 'picture_url': 'invented'}, 1_800_000_010))
        # Synthetic reference only; no upload or outbound request is made.
        photo = oath.make_business_transaction(14514,
            {'hero_id': 1049, 'picture_url': 'https://example.invalid/synthetic-photo'}, 1_800_000_020)
        projector.apply(photo, seed[14009], seed, {}, {})
        self.assertEqual(projector._oath_state['heroes'][1049]['picture_link'], 'https://example.invalid/synthetic-photo')

    def test_creation_receipt_is_permanent_and_proof_bound(self):
        from v5_server.business.h09_receipts import extract_transaction_batch
        seed = values(); before = oath.Projector(seed); after = deepcopy(before)
        tx = oath.make_business_transaction(14514, {'hero_id': 1049}, 1_800_000_000)
        after.apply(tx, seed[14009], seed, {41710: 1}, {41710: 17009})
        proof = {('role', 1): {'before_projector': before, 'after_projector': after, 'values': seed}}
        report = extract_transaction_batch({'role': [tx]}, role_results={('role', 1): []}, event_proofs=proof)
        self.assertEqual(report['unsupported'], [])
        self.assertEqual(report['receipts'][0]['key'], '["oath_create",1049]')
        missing = extract_transaction_batch({'role': [tx]}, role_results={('role', 1): []})
        self.assertTrue(missing['unsupported'])

    def test_only_accepted_manual_battles_count_owned_oathed_hero(self):
        seed = values(); projector = oath.Projector(seed)
        tx = oath.make_business_transaction(14514, {'hero_id': 1049}, 1_800_000_000)
        projector.apply(tx, seed[14009], seed, {41710: 1}, {41710: 17009})
        projector._oath_state['heroes'][1049]['oath_level'] = 2
        oath._sync_tasks(projector._oath_state, 1049, seed[14009], seed)
        for kind in ('resource_battle', 'equip_battle', 'joint_battle'):
            event = {'kind': kind, 'request': {'hero_ids': [1049], 'battle_times': 2}}
            self.assertTrue(oath.observe_accepted_event(projector, event, seed[14009], seed))
        self.assertEqual(projector._oath_state['tasks'][104905]['progress'], 6)
        sweep = {'kind': 'resource_sweep', 'request': {'hero_ids': [1049], 'battle_times': 5}}
        self.assertFalse(oath.observe_accepted_event(projector, sweep, seed[14009], seed))
        self.assertEqual(projector._oath_state['tasks'][104905]['progress'], 6)

    def test_batch_rejects_atomically_then_grants_right_once(self):
        from v5_server.business.h09_receipts import extract_transaction_batch
        seed = values(); projector = oath.Projector(seed)
        create = oath.make_business_transaction(14514, {'hero_id': 1049}, 1_800_000_000)
        projector.apply(create, seed[14009], seed, {41710: 1}, {41710: 17009})
        for ident in range(104901, 104905):
            projector._oath_state['tasks'][ident]['progress'] = rules.OATH_TASKS[ident]['need']
        projector._oath_state['tasks'][104904]['progress'] = 0
        tx = oath.make_business_transaction(14512, {'id': list(range(104901, 104905))}, 1_800_000_001)
        original = deepcopy(projector.private_response_dto())
        with self.assertRaises(ValueError):
            projector.apply(tx, seed[14009], seed, {}, {})
        self.assertEqual(projector.private_response_dto(), original)
        projector._oath_state['tasks'][104904]['progress'] = 1
        before = deepcopy(projector)
        rewards = projector.apply(tx, seed[14009], seed, {}, {})
        self.assertEqual(rewards, [{'id': 2939, 'num': 1}])
        self.assertEqual(projector._oath_state['heroes'][1049]['oath_level'], 2)
        self.assertTrue(all(ident in projector._oath_state['tasks'] for ident in range(104905, 104909)))
        proof = {('role', 1): {'before_projector': before, 'after_projector': projector, 'values': seed}}
        report = extract_transaction_batch({'role': [tx]}, role_results={('role', 1): rewards}, event_proofs=proof)
        self.assertEqual(report['unsupported'], [])
        self.assertEqual({row['family'] for row in report['receipts']}, {'oath_task', 'oath_right'})
        self.assertEqual(len(report['receipts']), 5)
        self.assertEqual(projector.apply(tx, seed[14009], seed, {}, {}), [])

    def test_rule_scope_is_exact(self):
        from pathlib import Path
        from hashlib import sha256
        from tools.research.current_config_tables import plain, read_constant_return
        self.assertEqual(len(rules.OATH_TASKS), 24)
        self.assertEqual(set(rules.OATH_HEROES), {1049, 1095, 1284})
        self.assertEqual(rules.OATH_HEROES[1284]['ring_id'], 41711)
        asset = (Path(__file__).resolve().parents[2] /
                 'qa/h08-evidence-implementation-20261027/progression-remaining/assets-04/WeddingAssignmentCfg.lua.bytes').read_bytes()
        self.assertEqual(sha256(asset).hexdigest(), rules.SOURCE_SHA256['WeddingAssignmentCfg.lua'])
        rows = plain(read_constant_return('WeddingAssignmentCfg', asset))
        for ident, rule in rules.OATH_TASKS.items():
            row = rows[str(ident)]
            self.assertEqual((rule['hero_id'], rule['level'], rule['condition'], rule['need']),
                             (row['hero_id'], row['wedding_level'], row['condition'], row['need']))

    def test_real_codec_rpc_creation_rejection_and_noop(self):
        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.network.codec import Codec
        from v5_server.network.framing import ClientFrame
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_h08_oath_story_reads import _OathStoryHarness, _values, _SCHEMA_PATH
        source = _values(provider={'hero_oath': []})
        source[14009]['hero_info_list'][0]['trust']['level'] = 5
        source[14503] = {'assignment_list': [], 'send_type': 0}
        source[17009] = {'material_list': [{'id': 41710, 'num': 1}]}
        source[32009] = {'poster_girl': 1095, 'icon_frame_list': [], 'tag_info_list': [], 'chat_bubble_list': []}
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        with tempfile.TemporaryDirectory() as directory:
            harness = _OathStoryHarness(Path(directory)/'save.json', codec, source)
            try:
                harness.plan._base_balances = {41710: 1}
                harness.plan._base_sources = {41710: 17009}
                body = codec.encode('p14_pb.cs_14514', {'hero_id': 1095})
                frame = ClientFrame(14514, 1, 0, body, 8)
                frames = oath.handle_oath_rpc(harness.connection, frame)
                response = codec.decode('p14_pb.sc_14515', frames[-1].body)
                self.assertEqual(response['result'], 0)
                self.assertTrue(any(item.command == 14503 for item in frames))
                self.assertEqual(harness.plan._settings_store.snapshot()['revision'], 1)
                second = ClientFrame(14514, 2, harness.connection._highest_server_index, body, 8)
                repeat = oath.handle_oath_rpc(harness.connection, second)
                self.assertEqual(codec.decode('p14_pb.sc_14515', repeat[-1].body)['result'], 0)
                self.assertEqual(harness.plan._settings_store.snapshot()['revision'], 1)
            finally:
                harness.plan._settings_store.close()

    def test_required_response_encoding_failure_does_not_consume_ring(self):
        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.business.h07_initialization import InitializationError
        from v5_server.network.codec import Codec, CodecError
        from v5_server.network.framing import ClientFrame
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_h08_oath_story_reads import _OathStoryHarness, _values, _SCHEMA_PATH
        source = _values(provider={'hero_oath': []})
        source[14009]['hero_info_list'][0]['trust']['level'] = 5
        source[14503] = {'assignment_list': [], 'send_type': 0}
        source[17009] = {'material_list': [{'id': 41710, 'num': 1}]}
        source[32009] = {'poster_girl': 1095, 'icon_frame_list': [], 'tag_info_list': [], 'chat_bubble_list': []}
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        with tempfile.TemporaryDirectory() as directory:
            harness = _OathStoryHarness(Path(directory)/'save.json', codec, source)
            try:
                harness.plan._base_balances = {41710: 1}; harness.plan._base_sources = {41710: 17009}
                body = codec.encode('p14_pb.cs_14514', {'hero_id': 1095})
                original = codec.encode
                def fail_response(message, value):
                    if message == 'p14_pb.sc_14515':
                        raise CodecError('injected')
                    return original(message, value)
                with patch.object(codec, 'encode', side_effect=fail_response):
                    with self.assertRaises(InitializationError):
                        oath.handle_oath_rpc(harness.connection, ClientFrame(14514, 1, 0, body, 8))
                self.assertEqual(harness.plan._settings_store.snapshot()['revision'], 0)
                self.assertEqual(harness.plan._settings_store.snapshot()['role_transactions'], [])
            finally:
                harness.plan._settings_store.close()

    def test_authenticated_nickname_and_synthetic_photo_replay(self):
        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.network.codec import Codec
        from v5_server.network.framing import ClientFrame
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_h08_oath_story_reads import _OathStoryHarness, _values, _SCHEMA_PATH
        row = oath._blank_hero(1095); row.update(oath=True, oath_level=1, oath_time=1)
        source = _values(provider={'hero_oath': [row]})
        source[14503] = {'assignment_list': [], 'send_type': 0}
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        with tempfile.TemporaryDirectory() as directory:
            harness = _OathStoryHarness(Path(directory)/'save.json', codec, source)
            try:
                nick = codec.encode('p14_pb.cs_14516', {'hero_id': 1095, 'nick': 'TestName'})
                frames = oath.handle_oath_rpc(harness.connection, ClientFrame(14516, 1, 0, nick, 8))
                self.assertEqual(codec.decode('p14_pb.sc_14517', frames[-1].body)['result'], 0)
                changed = codec.encode('p14_pb.cs_14516', {'hero_id': 1095, 'nick': 'Other'})
                denied = oath.handle_oath_rpc(harness.connection,
                    ClientFrame(14516, 2, harness.connection._highest_server_index, changed, 8))
                self.assertEqual(codec.decode('p14_pb.sc_14517', denied[-1].body)['result'], 2)
                # Synthetic reference only: the server never fetches it.
                url = 'https://example.invalid/oath-photo-fixture'
                photo = codec.encode('p14_pb.cs_14514', {'hero_id': 1095, 'picture_url': url})
                frames = oath.handle_oath_rpc(harness.connection,
                    ClientFrame(14514, 3, harness.connection._highest_server_index, photo, 8))
                self.assertEqual(codec.decode('p14_pb.sc_14515', frames[-1].body)['result'], 0)
                snapshot = harness.plan._settings_store.snapshot()
                self.assertEqual(snapshot['revision'], 2)
                overlays = {}
                harness.plan._role_projection(harness.plan._now(), snapshot, {}, {},
                    provider_overlays=overlays, provider_commands={14501})
                persisted = overlays[14501]['hero_oath'][0]
                self.assertEqual((persisted['nick'], persisted['picture_link']), ('TestName', url))
                self.assertEqual(len(persisted['time_list']), 1)
            finally:
                harness.plan._settings_store.close()

    def test_synthetic_real_codec_batch_claim_grants_right_and_duplicate_is_noop(self):
        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.business.h07_account_snapshot import _fresh_minimum
        from v5_server.network.codec import Codec
        from v5_server.network.framing import ClientFrame
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_h08_oath_story_reads import _OathStoryHarness, _values, _SCHEMA_PATH
        row = oath._blank_hero(1095); row.update(oath=True, oath_level=1, oath_time=1)
        source = _values(provider={'hero_oath': [row]})
        source[14503] = {'assignment_list': [
            {'id': ident, 'progress': rules.OATH_TASKS[ident]['need'], 'complete_flag': 0, 'expired_timestamp': 0}
            for ident in range(109501, 109505)], 'send_type': 0}
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        source[32009] = _fresh_minimum(codec, 'p32_pb.sc_32009')
        with tempfile.TemporaryDirectory() as directory:
            harness = _OathStoryHarness(Path(directory)/'save.json', codec, source)
            try:
                body = codec.encode('p14_pb.cs_14512', {'id': list(range(109501, 109505))})
                frames = oath.handle_oath_rpc(harness.connection, ClientFrame(14512, 1, 0, body, 8))
                reply = codec.decode('p14_pb.sc_14513', frames[-1].body)
                self.assertEqual(reply['result'], 0)
                self.assertEqual(reply['reward_list'], [{'id': 2949, 'num': 1}])
                self.assertTrue({14503, 17023, 32009}.issubset({frame.command for frame in frames}))
                self.assertEqual(harness.plan._settings_store.snapshot()['revision'], 1)
                repeat = oath.handle_oath_rpc(harness.connection,
                    ClientFrame(14512, 2, harness.connection._highest_server_index, body, 8))
                self.assertEqual(codec.decode('p14_pb.sc_14513', repeat[-1].body)['result'], 0)
                self.assertEqual(harness.plan._settings_store.snapshot()['revision'], 1)
            finally:
                harness.plan._settings_store.close()

    def test_accepted_hall_events_update_only_oathed_current_poster(self):
        from v5_server.business import h07_role_transactions as role, h08_hall_interaction
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_h08_oath_story_reads import _values, _NOW
        seed = _values(provider={'hero_oath': []})
        seed[14009]['hero_info_list'][0]['trust']['level'] = 5
        seed[14503] = {'assignment_list': [], 'send_type': 0}
        seed[17009] = {'material_list': [{'id': 41710, 'num': 1}]}
        seed[32009] = {'poster_girl': 1095, 'icon_frame_list': [], 'tag_info_list': [], 'chat_bubble_list': []}
        now = max(_NOW, seed[10503]['timestamp'])
        create = oath.make_business_transaction(14514, {'hero_id': 1095}, now)
        touch = h08_hall_interaction.make_transaction(32054, {}, now)
        overlays = {}
        role.project_role_transactions(seed, {'role_transactions': [create, touch, touch, touch]}, now,
                                       {41710: 1}, {41710: 17009}, provider_overlays=overlays)
        task = next(row for row in overlays[14503]['assignment_list'] if row['id'] == 109501)
        self.assertEqual(task['progress'], 3)
        self.assertEqual(task['complete_flag'], 0)

    def test_battle_oath_notification_encoding_precedes_commit(self):
        from v5_server.business.h08_seizure_battle import _batch
        from v5_server.network.codec import CodecError
        from v5_server.network.framing import ClientFrame
        class FailingCodec:
            def encode(self, message, value):
                raise CodecError('synthetic-oath-frame-failure')
        class Plan:
            _codec = FailingCodec()
            committed = False
            def _save_setting(self, *args): self.committed = True
        class Connection:
            _next_server_index = 1
            _plan = Plan()
            def _server_frame(self, *args, **kwargs): return None
        connection = Connection()
        with self.assertRaises(CodecError):
            _batch(connection, ClientFrame(54032, 1, 0, b'', 8),
                   [(14503, 'p14_pb.sc_14503', {'assignment_list': [], 'send_type': 0})],
                   transaction={'kind': 'synthetic'}, revision=0)
        self.assertFalse(connection._plan.committed)

    def test_policy10_public_story_catalog_still_requires_current_owned_archive(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from v5_server.business import h07_account_snapshot as fresh, h07_role_stories
        from v5_server.business.h07_progression import _story_allowed
        from v5_server.business.h08_item_grants import _locked_hero_row
        schema = (Path(__file__).resolve().parents[2]/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        built = fresh.build_fresh_save(fresh.FRESH_PRESET, '3'*64, 'Fixture', False, schema,
                                       now=datetime(2026, 11, 10, tzinfo=timezone.utc))
        built['progression']['normal_stories'] = [
            {'story_id': ident, 'archive_id': row[0], 'minimum_exp': row[1], 'picture_ids': list(row[2])}
            for ident, row in sorted(h07_role_stories.STORY_RULES.items())]
        plan = fresh.OwnAccountPlan(schema, fresh.fresh_encode(built['content']), fresh.fresh_encode(built['seed']),
                                    fresh.fresh_encode(built['plan']), session_config_sha256='3'*64)
        try:
            plan.configure_progression(fresh.fresh_encode(built['progression']), fresh.fresh_digest(built['progression']))
            catalog = plan._progression_catalog
            catalog.enable_role_story_rules()
            story = catalog.story(210950101)
            self.assertIsNotNone(story)
            current = deepcopy(next(row['values'] for row in built['seed']['records'] if row['command'] == 14009))
            plan._role_transactions_enabled = True
            plan._daily_sign_snapshot = lambda *args, **kwargs: (None, [], {}, {})
            plan._role_projection = lambda *args, **kwargs: (current, {}, {}, [])
            connection = SimpleNamespace(_plan=plan)
            self.assertFalse(_story_allowed(connection, catalog, story, {}))
            current['archives'].append({'archive_id': 1095, 'exp': 100})
            self.assertFalse(_story_allowed(connection, catalog, story, {}))
            hero = _locked_hero_row(1095); hero['unlock'] = 1
            current['hero_info_list'].append(hero)
            self.assertTrue(_story_allowed(connection, catalog, story, {}))
        finally:
            plan.close()

    def test_synthetic_sql_state_receipt_and_confirmed_reconstruction(self):
        from v5_server.business.h09_confirmed_effects import capture_initial, build_delta, verify_reconstruction
        from v5_server.business.h09_receipts import extract_transaction_batch
        from v5_server.business.h09_runtime_state import mutation_receipts
        from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
        from v5_server.business.h09_sqlite_store import SQLiteStateStore, import_validated_legacy, canonical, StoreError
        from v5_server.business.h09_state_codec import encode_state, decode_state, schema_fingerprint
        from v5_server.network.codec import Codec
        seed = values(); before = oath.Projector(seed); after = deepcopy(before)
        tx = oath.make_business_transaction(14514, {'hero_id': 1049}, 1_800_000_000)
        after.apply(tx, seed[14009], seed, {41710: 1}, {41710: 17009})
        codec = Codec.__new__(Codec)
        old = encode_state(before, codec=codec, validate_root=False)
        new = encode_state(after, codec=codec, validate_root=False)
        binding = {'session_config_sha256': '1'*64, 'seed_sha256': '2'*64, 'content_config_sha256': '3'*64}
        state = {'format_version': 7, 'binding': binding, 'revision': 7, 'skins': {}, 'role_transactions': [],
                 'daily_sign_claims': [], 'seven_day_sign_claims': [], 'monthly_card_claims': []}
        domain = {'version': 1, 'ruleset_id': 'synthetic-oath', 'context_sha256': schema_fingerprint(),
                  'frontier': {'role': 0}, 'payload': old}
        proof = {('role', 1): {'before_projector': before, 'after_projector': after, 'values': seed}}
        report = extract_transaction_batch({'role': [tx]}, role_results={('role', 1): []}, event_proofs=proof)
        self.assertEqual(report['unsupported'], [])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'oath.sqlite3'
            import_validated_legacy(path, schema_sql=SCHEMA_SQL, state=state, original_json=canonical(state),
                                    save_id='synthetic', binding=binding, domains={'oath': domain})
            store = SQLiteStateStore(path, binding=binding, save_id='synthetic')
            try:
                store.install_initial_checkpoint(capture_initial(store), schema_fingerprint())
                current = {**domain, 'frontier': {'role': 1}, 'payload': new}
                prepared = {'domains': {'oath': current}, 'fields': {'skins': {}}, 'indexes': [],
                            'receipts': mutation_receipts(report['receipts']), 'appended': {'role': [tx]}}
                delta = build_delta({'oath': old}, {'skins': {}}, prepared, store.heads)
                store.commit(expected_revision=7, fields=prepared['fields'], appended=prepared['appended'],
                    domains=prepared['domains'], receipts=prepared['receipts'],
                    effects={('role', 1): {'format': 'ag-local-effect-v1', 'delta': delta}})
                self.assertEqual(verify_reconstruction(store)['commits'], 1)
            finally:
                store.close()
            store = SQLiteStateStore(path, binding=binding, save_id='synthetic')
            try:
                restored = decode_state(store.load_domain('oath')['payload'], codec=codec, validate_root=False)
                self.assertTrue(restored._oath_state['heroes'][1049]['oath'])
                self.assertEqual(verify_reconstruction(store)['commits'], 1)
                with self.assertRaises(StoreError):
                    store.commit(expected_revision=8, fields=prepared['fields'], appended=prepared['appended'],
                        domains=prepared['domains'], receipts=prepared['receipts'], effects={('role', 1): {}})
            finally:
                store.close()


if __name__ == '__main__':
    unittest.main()
