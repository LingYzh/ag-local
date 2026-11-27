from copy import deepcopy
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from tools.deploy import save_archive as archive
from v5_server.business.h09_sqlite_store import SQLiteStateStore,canonical,import_validated_legacy
from v5_server.business.h09_confirmed_effects import capture_initial
from v5_server.business.h09_state_codec import schema_fingerprint


class SaveArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.save_id='6000455b-a9a0-4f46-a702-d36512df0458'
        self.data={role:{} for role in archive.ROLES}
        self.data['seed']={'fixture':'zero-progress'}
        self.binding={key:sha256(canonical(self.data[role])).hexdigest() for key,role in (
            ('session_config_sha256','local_session_config'),('seed_sha256','seed'),('content_config_sha256','content_config'))}
        self.database=self.root/'original.sqlite3'
        self.data['settings_store_config']={'format_version':8,'path':str(self.database),
            'storage_kind':'sqlite-events-v1','save_id':self.save_id,'binding':self.binding}
        artifacts={}
        for role,value in self.data.items():artifacts[role]=self.write(role+'.json',value)
        domain={'version':1,'ruleset_id':'archive-fixture','context_sha256':schema_fingerprint(),
                'frontier':{key:0 for key in ('role','daily','seven','monthly','settings','login')},
                'payload':canonical({'nickname':'Archive fixture','level':1,'origin':'new'})}
        state={'format_version':7,'binding':self.binding,'revision':0,'skins':{},'role_transactions':[],
               'daily_sign_claims':[],'seven_day_sign_claims':[],'monthly_card_claims':[]}
        import_validated_legacy(self.database,state=state,original_json=canonical(state),save_id=self.save_id,
                                binding=self.binding,domains={'metadata':domain})
        with SQLiteStateStore(self.database,binding=self.binding,save_id=self.save_id) as store:
            store.install_initial_checkpoint(capture_initial(store),schema_fingerprint());store.seal_import()
        approved=self.write('approved.json',{'artifacts':artifacts})
        deployment=self.write('deployment.json',{'installation_id':self.save_id})
        self.profile=self.write('profile.json',{'format_version':4,'store_kind':'sqlite-events-v1',
            'store_path':str(self.database),'approved_manifest':approved,'deployment_instance':deployment})

    def write(self,name,value):
        path=self.root/name;raw=canonical(value);path.write_bytes(raw)
        return {'path':str(path),'sha256':sha256(raw).hexdigest()}

    def export(self,name='snapshot.agbackup'):
        path=self.root/name
        result=archive.export_backup(self.profile['path'],self.profile['sha256'],path,
                                     work_root=self.root,name='Complete fixture backup')
        return path,result

    def rewrite(self,source,name,change):
        with zipfile.ZipFile(source) as incoming:
            parts={key:incoming.read(key) for key in incoming.namelist()}
        change(parts)
        path=self.root/name
        with zipfile.ZipFile(path,'w') as outgoing:
            for key,raw in parts.items():outgoing.writestr(key,raw)
        return path

    def test_roundtrip_audits_reconstruction_and_preserves_original_bytes(self):
        before=self.database.read_bytes();path,result=self.export()
        self.assertTrue(result['verified']);self.assertEqual(result['revision'],0)
        inspected=archive.inspect_backup(path,work_root=self.root)
        self.assertEqual(inspected['source_save_id'],self.save_id)
        self.assertEqual(inspected['metadata']['nickname'],'Archive fixture')
        self.assertEqual(inspected['confirmed_commits'],0)
        self.assertEqual(self.database.read_bytes(),before)
        self.assertEqual(set(inspected['artifacts']),set(archive.ROLES))
        # SQLite Backup API can change physical header counters. Its committed
        # identity and audited logical state, rather than file-byte identity,
        # are the recovery contract.
        with SQLiteStateStore(inspected['database'],binding=self.binding,save_id=self.save_id,readonly=True) as copied:
            self.assertEqual(copied.revision,0)
            self.assertEqual(copied.commit_id,inspected['commit_id'])
        with zipfile.ZipFile(path) as contents:
            self.assertEqual(set(contents.namelist()),archive.MEMBERS|{'manifest.json'})
            self.assertFalse(any(key.endswith(('.py','.exe','.dll','.bat')) for key in contents.namelist()))

    def test_corrupt_content_unexpected_member_and_false_summary_are_rejected(self):
        original,_=self.export()
        cases=(
            ('corrupt.agbackup',lambda parts:parts.__setitem__('data/seed.json',b'{"tampered":true}')),
            ('traversal.agbackup',lambda parts:parts.__setitem__('../outside.json',b'{}')),
            ('summary.agbackup',lambda parts:parts.__setitem__('manifest.json',canonical(
                dict(json.loads(parts['manifest.json']),revision=1)))),
        )
        for name,change in cases:
            path=self.rewrite(original,name,change)
            with self.subTest(name=name),self.assertRaises(ValueError):
                archive.inspect_backup(path,work_root=self.root)
        self.assertFalse((self.root.parent/'outside.json').exists())

    def test_no_overwrite_and_profile_pin_rejection(self):
        path,_=self.export();before=path.read_bytes()
        with self.assertRaisesRegex(ValueError,'destination-must-be-new'):self.export()
        self.assertEqual(path.read_bytes(),before)
        with self.assertRaisesRegex(ValueError,'pin-mismatch'):
            archive.export_backup(self.profile['path'],'0'*64,self.root/'wrong.agbackup',
                                  work_root=self.root,name='Wrong pin')
        self.assertFalse((self.root/'wrong.agbackup').exists())

    def test_unrecognized_schema_is_rejected_even_when_application_id_matches(self):
        import sqlite3
        with closing(sqlite3.connect(self.database)) as db:
            with db:db.execute('CREATE TABLE unexpected(value TEXT)')
        with self.assertRaisesRegex(ValueError,'schema-unrecognized'):self.export()

    def test_restore_forks_identity_preserves_receipts_and_leaves_source_unchanged(self):
        from tools.deploy.first_run import restore_database
        original=self.database.read_bytes();path,_=self.export()
        inspected=archive.inspect_backup(path,work_root=self.root)
        staged=Path(inspected['database']);staged_before=staged.read_bytes()
        target=self.root/'restored.sqlite3';new_id='d601e754-7de6-4429-8053-2612ab7d888c'
        config,proof=restore_database(inspected,target,new_id)
        self.assertEqual(config['path'],str(target));self.assertEqual(config['save_id'],new_id)
        self.assertEqual(config['binding'],self.binding)
        self.assertEqual(proof['source_save_id'],self.save_id)
        self.assertEqual(proof['target_save_id'],new_id)
        self.assertEqual(proof['archive_sha256'],inspected['archive_sha256'])
        self.assertEqual(archive._verify_sqlite(target,self.binding,new_id),
                         archive._verify_sqlite(self.database,self.binding,self.save_id))
        self.assertEqual(self.database.read_bytes(),original)
        self.assertEqual(staged.read_bytes(),staged_before)
        with SQLiteStateStore(target,binding=self.binding,save_id=new_id,readonly=True) as store:
            self.assertEqual(store._conn.execute('SELECT COUNT(*) FROM claim_receipts').fetchone()[0],0)
        with self.assertRaises(Exception):restore_database(inspected,target,new_id)

    def test_restore_rechecks_staged_summary_and_config_before_creating_target(self):
        from tools.deploy.first_run import restore_database
        path,_=self.export();inspected=archive.inspect_backup(path,work_root=self.root)
        target=self.root/'refused.sqlite3';new_id='d601e754-7de6-4429-8053-2612ab7d888c'
        altered=dict(inspected,revision=inspected['revision']+1)
        with self.assertRaisesRegex(ValueError,'restore-source-drift'):restore_database(altered,target,new_id)
        self.assertFalse(target.exists())
        config=Path(inspected['artifacts']['settings_store_config'])
        value=json.loads(config.read_bytes());value['binding']={}
        config.write_bytes(canonical(value))
        with self.assertRaisesRegex(ValueError,'restore-config-invalid'):restore_database(inspected,target,new_id)
        self.assertFalse(target.exists())


if __name__=='__main__':unittest.main()
