from copy import deepcopy
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from v5_server.business.h09_runtime_state import (
    RuntimeCheckpoint, SQLiteRuntimeState, compatible_ruleset, state_index_namespace,
)
from v5_server.business.h09_history import PersistentMapView, PersistentSetView
from v5_server.business.h09_sqlite_store import SQLiteStateStore, canonical, import_validated_legacy
from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
from v5_server.business import h08_equip_battles, h08_resource_battles

BINDING={'session_config_sha256':'1'*64,'seed_sha256':'2'*64,'content_config_sha256':'3'*64}


class EquipProjector:
    def __init__(self):
        self._provider=None;self._settled_battles={};self._reserved_ids=set();self._claimed=set();self._deleted=set()


class ResourceProjector(EquipProjector):
    pass


class RuntimeBranchesTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        state={'format_version':7,'binding':BINDING,'revision':7,'skins':{},'role_transactions':[],
               'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        path=Path(self.temp.name)/'save.sqlite3'
        import_validated_legacy(path,schema_sql=SCHEMA_SQL,state=state,original_json=canonical(state),
                                save_id='fixture',binding=BINDING,domains={})
        self.store=SQLiteStateStore(path,binding=BINDING,save_id='fixture');self.addCleanup(self.store.close)
        self.runtime=SQLiteRuntimeState.__new__(SQLiteRuntimeState)
        self.runtime.store=self.store;self.runtime.role_state={'prior_time':0};self.runtime.event_proofs={};self.runtime._candidate_indexes={}
        self.runtime.base_state=lambda kind,settings,now:{'prior_time':0,'gear_projectors':{}}
        self.checkpoint=RuntimeCheckpoint(self.runtime,'role')

    def history(self,name):
        history=deepcopy(self.store.snapshot()['role_transactions']);history.append({'kind':name,'timestamp':1});return history

    def test_account_field_projection_preserves_the_committed_owner(self):
        runtime = self.runtime
        runtime.fields = {}
        catalog = SimpleNamespace(
            _story_index={3: {'archive_id': 8}},
            _relation_index={9: {'hero_id': 4, 'tier': 1}},
        )
        runtime.plan = SimpleNamespace(_initial_favorites=set(), _progression_catalog=catalog)
        own = {'archives': [{'archive_id': 8}], 'hero_info_list': [{'hero_base_info': {'id': 4}}]}
        original = deepcopy(own)
        self.assertIs(runtime._own_with_fields(own, {'poster': 10}), own)
        changes = {'archive_text_reads': {'8': [2]}, 'favorite_overrides': {'4': True},
                   'trust_unlocks': {'4': 8}, 'relation_unlocks': {'9': [2]},
                   'story_completions': [3]}
        result = runtime._own_with_fields(own, changes)
        self.assertEqual(own, original)
        self.assertEqual(result['archives'], [{'archive_id': 8, 'text_list': [2], 'video_list': [3]}])
        self.assertEqual(result['favorites'], [4])
        self.assertEqual(result['hero_info_list'][0]['trust'], {
            'level': 1, 'exp': 0, 'mood': 8,
            'relation': {'tier_list': [{'tier': 1, 'upgrade_complete_list': [2]}]}})
        with self.assertRaisesRegex(ValueError, 'sqlite-trust-unlock-invalid'):
            runtime._own_with_fields(own, dict(changes, trust_unlocks={'100': 3}))
        self.assertEqual(own, original)

    def test_private_task_copy_preserves_shared_rows_and_nested_values(self):
        scalar = {'id': 7, 'progress': 1}
        nested = {'values': [scalar]}
        projector = SimpleNamespace(tasks={7: scalar, 8: nested}, _growth_values={},
                                    _growth_own=None, _growth_seed_own=None, _gear_projectors={})
        state = {'projector': projector, 'alias': scalar}
        from v5_server.business.h07_gear_rpc import copy_replay_value
        trial = copy_replay_value(state, RuntimeCheckpoint._copy_memo(state))
        rows = trial['projector'].tasks
        self.assertIs(rows[7], trial['alias'])
        self.assertIs(rows[8]['values'][0], rows[7])
        self.assertIsNot(rows[7], scalar)
        self.assertIsNot(rows[8]['values'], nested['values'])
        rows[7]['progress'] = 2
        self.assertEqual(scalar['progress'], 1)
        self.assertIs(trial['projector']._growth_values, projector._growth_values)

    def test_reviewed_formal_ruleset_edge_is_exact_and_one_way(self):
        from v5_server.business.h07_role_transactions import RULES_SHA256
        from v5_server.business import h09_runtime_state as rules

        self.assertTrue(all(len(edge) == 2 for edge in rules.COMPATIBLE_RULESET_EDGES))
        for digest in (rules._CHAPTER_FIVE_RULESET, rules._CHAPTER_SIX_RULESET,
                       rules._CHAPTER_SEVEN_EIGHT_RULESET, rules._CHAPTER_NINE_TEN_RULESET):
            self.assertTrue(compatible_ruleset(digest, rules._VEHICLE_BALL_RULESET))
            self.assertFalse(compatible_ruleset(rules._VEHICLE_BALL_RULESET, digest))

        previous = '440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4'
        authenticated_copy = '763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae'
        reviewed = RULES_SHA256
        self.assertEqual(reviewed, rules._ROLE_GIFT_TASKS_RULESET)
        self.assertTrue(compatible_ruleset(rules._PASSPORT_FREE_TRACK_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._PASSPORT_FREE_TRACK_RULESET))
        self.assertTrue(compatible_ruleset(
            '440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4', reviewed))
        self.assertTrue(compatible_ruleset(
            '51629b762bf222555e5b64ed1e70a5d13c0ab9b04a62ed93efc697e724680be4', reviewed))
        self.assertFalse(compatible_ruleset(reviewed,
            '440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4'))
        self.assertFalse(compatible_ruleset(reviewed,
            '51629b762bf222555e5b64ed1e70a5d13c0ab9b04a62ed93efc697e724680be4'))
        self.assertFalse(compatible_ruleset('0' * 64, reviewed))
        self.assertTrue(compatible_ruleset(rules._OATH_TASKLINE_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._OATH_TASKLINE_RULESET))
        self.assertTrue(compatible_ruleset(previous, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, previous))
        self.assertTrue(compatible_ruleset(rules._OATH_LOBBY_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._OATH_LOBBY_RULESET))
        self.assertTrue(compatible_ruleset(rules._LOCAL_PURCHASE_RULESET, reviewed))
        self.assertTrue(compatible_ruleset(rules._DRAW_REGRESSION_TASK_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._DRAW_REGRESSION_TASK_RULESET))
        self.assertTrue(compatible_ruleset(rules._RETURN_RECOMMENDATION_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._RETURN_RECOMMENDATION_RULESET))
        self.assertTrue(compatible_ruleset(rules._AREA_CHESS_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._AREA_CHESS_RULESET))
        for older in (rules._HARD_STORY_RULESET, rules._ORDINARY_STORY_RULESET, rules._STORY_FALL_RULESET, rules._WARCHESS_PAINTING_RULESET, rules._IDOL_RANK_RULESET, rules._LIMITED_DRAW_RULESET, rules._PT_SCROLL_RULESET):
            self.assertTrue(compatible_ruleset(older, reviewed))
            self.assertFalse(compatible_ruleset(reviewed, older))
        self.assertTrue(compatible_ruleset(rules._RETURN_TASK_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._RETURN_TASK_RULESET))
        self.assertTrue(compatible_ruleset(rules._RETURN_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._RETURN_RULESET))
        self.assertTrue(compatible_ruleset(rules._CANTEEN_SLOT_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._CANTEEN_SLOT_RULESET))
        self.assertTrue(compatible_ruleset(rules._IDOL_CAMP_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._IDOL_CAMP_RULESET))
        self.assertTrue(compatible_ruleset(rules._DORM_DOORS_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._DORM_DOORS_RULESET))
        self.assertTrue(compatible_ruleset(rules._DORM_TEMPLATES_RULESET, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, rules._DORM_TEMPLATES_RULESET))
        self.assertTrue(compatible_ruleset('cb1d7c867a302ebe87e7278ba4a87bb73a6da624a9774a628091a75252e37990', reviewed))
        self.assertTrue(compatible_ruleset('8e61fdcf16b4ad99d8a5e65f1c5fc0b6e31669dcb0c17c3215104e27328c39c5', reviewed))
        self.assertFalse(compatible_ruleset(reviewed, '8e61fdcf16b4ad99d8a5e65f1c5fc0b6e31669dcb0c17c3215104e27328c39c5'))
        self.assertTrue(compatible_ruleset('2165978bd8d0c4b02839670f3916ecf2c5d2c2d5327475cc399730e584a208fa', reviewed))
        self.assertTrue(compatible_ruleset('5e716397289f6182adeff5fac8c41b50605728f5e77cf4eae501c5a4b68b29e1', reviewed))
        self.assertTrue(compatible_ruleset('35123048725cf7216daff88adf5cba5b7b1c85d5e7387df3a4a6741c9e3ce75c', reviewed))
        self.assertTrue(compatible_ruleset('ede2e7251b525b01cd1e4a5554dc0fb3eb92e30b97fd97e10eabb11c48110670', reviewed))
        self.assertTrue(compatible_ruleset('8b0ad6928a7b8830245de7dc325010526f7072d8f80bfddcd8e87ca5a4ac365b', reviewed))
        self.assertTrue(compatible_ruleset('109251aa58d0c6bb2f1d51068f5e2743f9588f8cef6f9fc90aba53a449835162', reviewed))
        chapter_eleven = 'a81df0cdda6f5dbc1c39c38238da4ebc8076dd1268be8658271996a3947cea73'
        self.assertTrue(compatible_ruleset(chapter_eleven, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, chapter_eleven))
        summer = 'cf300a2bb7b954ee268a7d298f05c14d403da70c2608dae05c7251dc0409fb77'
        self.assertTrue(compatible_ruleset(summer, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, summer))
        self.assertTrue(compatible_ruleset('9901f72c606e5325096c757c3df05a8402c25789ad0f1133bfd45497e14804e5', reviewed))
        self.assertFalse(compatible_ruleset(reviewed, '9901f72c606e5325096c757c3df05a8402c25789ad0f1133bfd45497e14804e5'))
        chapter_ten = '4e6bec50880eaa7ed1eb770e9bd5f5d037a5d302c35fbb184c5166418b58c51a'
        self.assertTrue(compatible_ruleset(chapter_ten, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, chapter_ten))
        chapter_eight = 'b14da9c77d351057d6eee6297fed3c7a03e80c06a15faf946fdc51fe3002ec47'
        self.assertTrue(compatible_ruleset(chapter_eight, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, chapter_eight))
        chapter_six = '7998ae0f82523af8509dadd3bd887ac6877a9e48a243f4f7e628e0b188c1370e'
        self.assertTrue(compatible_ruleset(chapter_six, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, chapter_six))
        chapter_five = '17a6a1bbcccfe6a527a51713645f975f693a7f97bc51d12c0e48a0858bd21dd8'
        self.assertTrue(compatible_ruleset(chapter_five, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, chapter_five))
        chapter_four = '66af7e259cde2b5cbac0380886f29c9adc62ada63b873f8353d4864dc526ffc4'
        self.assertTrue(compatible_ruleset(chapter_four, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, chapter_four))
        early_cutscenes = '9dc144ec0ac6cd8ba8a764d6b65ecdee281e0167fc0d9b7c550e4485891dff77'
        self.assertTrue(compatible_ruleset(early_cutscenes, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, early_cutscenes))
        prior_chapters = 'b5339b88f4d4f7ce1766b02d5987ed01decd0b6b0248f915c077fc252d6fc4c1'
        self.assertTrue(compatible_ruleset(prior_chapters, reviewed))
        self.assertFalse(compatible_ruleset(reviewed, prior_chapters))
        self.assertTrue(compatible_ruleset(previous, reviewed))
        self.assertTrue(compatible_ruleset(authenticated_copy, reviewed))
        self.assertTrue(compatible_ruleset(
            '5a04f347b17e7f66bfb2dd68e5f1cca5663099db52965431fe2f86b1368c1679',
            reviewed,
        ))
        self.assertTrue(compatible_ruleset(
            'f30fab1c1b840c843144b2f4749d186d6171ea33a21f0229f6a5a0140078b990',
            reviewed,
        ))
        self.assertTrue(compatible_ruleset(
            'de6131953974d06a729a01f986d168c492d87788d540ab7a71043fb737674021',
            reviewed,
        ))
        self.assertFalse(compatible_ruleset(reviewed, previous))
        self.assertFalse(compatible_ruleset(reviewed, authenticated_copy))
        self.assertFalse(compatible_ruleset(previous, '0' * 64))
        self.assertFalse(compatible_ruleset('0' * 64, reviewed))
        for source in ('ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543',
                       'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d',
                       '58974a7955a8f6189f2443ad804894ef0282fa2be0d86120eef347d94bfb2433'):
            self.assertTrue(compatible_ruleset(source, reviewed))
            self.assertFalse(compatible_ruleset(reviewed, source))
        self.assertFalse(compatible_ruleset(reviewed, '5a04f347b17e7f66bfb2dd68e5f1cca5663099db52965431fe2f86b1368c1679'))
        self.assertFalse(compatible_ruleset(reviewed, 'f30fab1c1b840c843144b2f4749d186d6171ea33a21f0229f6a5a0140078b990'))

    def test_request_reuses_only_the_same_durable_prefix_before_pending_events(self):
        store = SimpleNamespace(_request_token={'owner': threading.get_ident()})
        self.runtime.plan = SimpleNamespace(_settings_store=store)
        history = self.store.snapshot()['role_transactions']
        with patch.object(self.runtime, 'base_state', wraps=self.runtime.base_state) as base:
            self.checkpoint.restore({}, history, 2)
            candidate, count = self.checkpoint.restore({}, self.history('select'), 2)
            self.assertEqual((base.call_count, count), (1, 0))
            candidate['prior_time'] = 2
            alternate, _ = self.checkpoint.restore({}, self.history('alternate'), 2)
            self.assertEqual(alternate['prior_time'], 0)
            self.checkpoint.restore({}, self.history('gm_mail'), 2)
            self.assertEqual(base.call_count, 2)
            self.checkpoint.restore({}, self.history('later'), 3)
            self.assertEqual(base.call_count, 3)
            self.checkpoint.clear()
            self.checkpoint.restore({}, history, 3)
            self.assertEqual(base.call_count, 4)

    def test_unpublished_commit_candidate_is_private_even_when_retried_at_same_head(self):
        history = self.history('select')
        candidate, offset = self.checkpoint.restore({}, history, 2, private_candidate=True)
        self.assertEqual(offset, 0)
        candidate['prior_time'] = 2
        retried, offset = self.checkpoint.restore({}, history, 2, private_candidate=True)
        self.assertEqual((offset, retried['prior_time']), (0, 0))
        retried['prior_time'] = 1
        self.checkpoint.remember({}, history, retried, take_ownership=True)
        preview, offset = self.checkpoint.restore({}, history, 2)
        self.assertEqual((offset, preview['prior_time']), (1, 1))
        preview['prior_time'] = 2
        self.assertEqual(self.checkpoint._entry[3]['prior_time'], 1)
        self.assertEqual(self.checkpoint.restore({}, history, 2, private_candidate=True,
                                                 skip_completed=True), (None, 1))
        other = self.history('different')
        candidate, offset = self.checkpoint.restore({}, other, 2, private_candidate=True,
                                                    skip_completed=True)
        self.assertEqual((candidate['prior_time'], offset), (0, 0))

    def test_writer_preview_is_bound_to_the_exact_pending_event_and_request(self):
        token = {'owner': threading.get_ident()}
        adapter = SimpleNamespace(_request_token=token)
        self.runtime.plan = SimpleNamespace(_settings_store=adapter)
        settings = self.store.snapshot()
        ledger = settings['role_transactions']
        ledger.append({'kind':'select','timestamp':1})
        context = {}
        candidate, _ = self.checkpoint.restore(context, ledger, 2, private_candidate=True)
        self.checkpoint.remember(context, ledger, candidate)
        other = dict(settings, role_transactions=self.history('other'))
        self.checkpoint.mark_role_preview(other, 2)
        self.assertFalse(self.checkpoint.reuse_role_preview(other, 2))
        self.checkpoint.mark_role_preview(settings, 2)
        self.assertTrue(self.checkpoint.reuse_role_preview(settings, 2))
        self.assertFalse(self.checkpoint.reuse_role_preview(other, 2))
        self.assertFalse(self.checkpoint.reuse_role_preview(settings, 3))
        adapter._request_token = {'owner': threading.get_ident()}
        self.assertFalse(self.checkpoint.reuse_role_preview(settings, 2))

    def test_second_observation_keeps_prior_dirty_parts_and_drops_reverted_ones(self):
        from v5_server.business.h09_state_codec import StateCodec
        from v5_server.business.h09_state_parts import ROLE_FIELDS, TASK_FIELDS, StateParts
        from v5_server.network.codec import Codec
        runtime = self.runtime
        runtime.codec = StateCodec(externals={'protocol_codec': Codec.__new__(Codec)})
        runtime.parts = StateParts(runtime.codec)
        runtime.rules = 'fixture'
        role = {field: {} for field in ROLE_FIELDS}
        role['gear_projectors'] = {}
        task = {field: {} for field in TASK_FIELDS}
        with patch('v5_server.business.h09_state_parts._check_root'):
            _, _, runtime.parts_hashes = runtime.parts.encode_updates(role, task)
            candidate = dict(role, own={'a': 1}, pictures={'p': 1})
            manifest, blobs, hashes = runtime.parts.encode_updates(candidate, task,
                baseline=(role, task), hashes=runtime.parts_hashes)
            domains = {'state:' + name: runtime._domain(raw, {}) for name, raw in blobs.items()}
            domains['runtime-state'] = runtime._domain(manifest, {})
            prepared = dict(domains=domains, role=candidate, task=task, part_hashes=hashes)
            latest = dict(candidate, pictures={}, balances={'b': 2})
            runtime._reencode_roots(prepared, latest, task)
            full_manifest, full_blobs = runtime.parts.encode(latest, task)
            self.assertEqual(domains['runtime-state']['payload'], full_manifest)
            self.assertEqual({k: v['payload'] for k, v in domains.items() if k.startswith('state:')},
                             {'state:role.own': full_blobs['role.own'],
                              'state:role.balances': full_blobs['role.balances']})

    def test_legacy_warmup_and_first_mutation_match_full_encoding(self):
        from v5_server.business.h09_state_codec import StateCodec
        from v5_server.business.h09_state_parts import ROLE_FIELDS, TASK_FIELDS, StateParts
        from v5_server.network.codec import Codec
        runtime = self.runtime
        runtime.parts = StateParts(StateCodec(externals={'protocol_codec': Codec.__new__(Codec)}))
        role = {key: {} for key in ROLE_FIELDS}
        role['gear_projectors'] = {}
        task = {key: {} for key in TASK_FIELDS}
        with patch('v5_server.business.h09_state_parts._check_root'):
            _, original, runtime.parts_hashes = runtime.parts.encode_updates(role, task)
            runtime.role_state = dict(role, balances={1: 10}, sources={1: 15009})
            runtime.task_state = task
            runtime._legacy_upgrade_parts = None
            runtime._needs_state_reencode = True
            runtime.warm_legacy_checkpoint()
            with patch.object(runtime.parts, 'encode_updates', side_effect=AssertionError('duplicate warmup')):
                runtime.warm_legacy_checkpoint()
            for balances in ({1: 10}, {1: 20}, {}):
                candidate = dict(runtime.role_state, balances=balances)
                manifest, changed, hashes = runtime._encode_state_parts(candidate, task)
                full_manifest, full, full_hashes = runtime.parts.encode_updates(candidate, task)
                self.assertEqual((manifest, hashes), (full_manifest, full_hashes))
                self.assertEqual({**original, **changed}, full)

    def test_abandoned_branch_cannot_contaminate_another_and_retry_restores(self):
        a=self.history('a');b=self.history('b')
        state,count=self.checkpoint.restore({},a,2)
        equip=EquipProjector();self.runtime.bind_projector(h08_equip_battles,equip)
        equip._settled_battles[1]={'award':1};equip._reserved_ids.add(7);equip._claimed.add(8)
        self.runtime.accept_projector(h08_equip_battles,equip)
        self.runtime.event_proofs[('role',1)]={'proof':'a'}
        state['gear_projectors'][25009]=equip;self.checkpoint.remember({},a,state)
        self.checkpoint.restore({},b,2)
        clean=EquipProjector();self.runtime.bind_projector(h08_equip_battles,clean)
        self.assertNotIn(1,clean._settled_battles);self.assertNotIn(7,clean._reserved_ids)
        self.assertNotIn(8,clean._claimed);self.assertEqual(self.runtime.event_proofs,{})
        restored,count=self.checkpoint.restore({},a,2)
        self.assertEqual(count,len(a));self.assertEqual(self.runtime.event_proofs[('role',1)],{'proof':'a'})
        equip=restored['gear_projectors'][25009];self.runtime.bind_projector(h08_equip_battles,equip)
        self.assertEqual(equip._settled_battles[1],{'award':1});self.assertIn(7,equip._reserved_ids);self.assertIn(8,equip._claimed)
        self.assertEqual(len(equip._settled_battles.pending),1)

    def test_same_key_after_partial_failure_restores_clean_base(self):
        history=self.history('partial');self.checkpoint.restore({},history,2)
        equip=EquipProjector();self.runtime.bind_projector(h08_equip_battles,equip)
        equip._reserved_ids.add(99);self.runtime.accept_projector(h08_equip_battles,equip)
        self.runtime.event_proofs[('role',1)]={'proof':'partial'}
        self.checkpoint.restore({},history,2)
        retry=EquipProjector();self.runtime.bind_projector(h08_equip_battles,retry)
        self.assertNotIn(99,retry._reserved_ids);self.assertEqual(self.runtime.event_proofs,{})

    def test_shared_provider_preserves_both_domains_pending_indexes(self):
        self.assertEqual(h08_equip_battles.PROVIDER_COMMAND,h08_resource_battles.PROVIDER_COMMAND)
        equip=h08_equip_battles.Projector({});self.runtime.bind_projector(h08_equip_battles,equip)
        equip._settled_battles[1]={'kind':'equipment'};equip._reserved_ids.add(2)
        self.runtime.accept_projector(h08_equip_battles,equip)
        resource=h08_resource_battles.Projector({});self.runtime.bind_projector(h08_resource_battles,resource)
        resource._settled_battles[3]={'kind':'resource'}
        self.runtime.accept_projector(h08_resource_battles,resource)
        self.assertNotEqual(state_index_namespace('role.gear.25009',equip,'_settled_battles'),
                            state_index_namespace('role.gear.25009',resource,'_settled_battles'))
        views=[view for view in self.runtime._candidate_indexes.values() if view.pending]
        self.assertEqual(len(views),3)
        fields={k:v for k,v in self.store.snapshot().items() if k not in {'format_version','binding','revision','role_transactions','daily_sign_claims','seven_day_sign_claims','monthly_card_claims'}}
        self.store.commit(expected_revision=7,fields=fields,appended={},domains={},indexes=views)
        self.assertEqual(self.store.index_map('settled-battles:equipment')[1],{'kind':'equipment'})
        self.assertEqual(self.store.index_map('settled-battles:resource')[3],{'kind':'resource'})
        self.assertIn(2,self.store.index_set(equip._reserved_ids.namespace))

    def test_empty_new_projector_binds_existing_index_without_iteration(self):
        projector=EquipProjector();path='role.gear.25009'
        namespace=state_index_namespace(path,projector,'_claimed')
        initial=self.store.index_set(namespace)
        for key in range(100):initial.add(key)
        self.store.commit(expected_revision=7,fields={'skins':{}},appended={},domains={},indexes=[initial])
        self.runtime._candidate_indexes={}
        fresh=EquipProjector()
        with patch.object(PersistentSetView,'__iter__',side_effect=AssertionError('enumerated')):
            self.runtime.bind_projector(h08_equip_battles,fresh)
            fresh._claimed.add(101)
            self.assertIn(50,fresh._claimed)
        self.assertEqual(len(fresh._claimed.pending),1)


if __name__=='__main__':unittest.main()
