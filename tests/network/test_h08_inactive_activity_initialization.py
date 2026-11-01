from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.network import test_h07_account_snapshot as support
from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business.h07_account_snapshot import OwnAccountPlan, _MODE4_ACTIVITY_IDS
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame

ASSETS = ROOT / 'qa/h08-contract-exhaustion-20261029/init121-diagnostics/activity-assets'
DATA = ROOT / 'qa/h08-contract-exhaustion-20261029/init121-diagnostics/selected-assets'
STOP = 1793221200


def row(ident=4443303, *, state=1, stop=STOP, start=1792011601, template=433):
    return {'activity_id':ident,'template':template,'theme':44,'state':state,
            'start_time':start,'stop_time':stop}


def selection_plan(rows):
    plan = OwnAccountPlan.__new__(OwnAccountPlan)
    plan._seed = {'records':[{'command':11001,'values':{'activity_list':deepcopy(rows)}}]}
    return plan


class InactiveActivityInitializationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_raw = support.SCHEMA_PATH.read_bytes()
        cls.codec = Codec(cls.schema_raw, SCHEMA_SHA256)

    def test_frozen_configuration_and_unsafe_callback_require_an_open_round(self):
        raw = (ASSETS / 'ActivityCfg.lua.bytes').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),
            '2e2045a693a367508353887ab0324ff52dd4137da27d64b945389450d543c9d2')
        table = plain(read_constant_return('ActivityCfg.lua', raw))
        ids = {r['id'] for r in table.values() if type(r) is dict and r.get('activity_template') == 433}
        self.assertEqual(ids, set(_MODE4_ACTIVITY_IDS))
        tools = json.loads((ASSETS / 'CoreVerificationChallengeTools.lua.traces.json').read_bytes())
        lookup = tools[11]['instructions']
        self.assertEqual((lookup[1]['literal'],lookup[3]['literal'],lookup[7]['literal']),
                         ('UpdateActivityCache','nullable','activityId'))
        data = json.loads((DATA / 'CoreVerificationChallengeMode4Data.lua.traces.json').read_bytes())
        update, tasks = data[1]['instructions'], data[7]['instructions']
        self.assertEqual((update[68]['literal'],update[70]['literal'],update[74]['literal']),
                         ('GetModeActivityId','CORE_VERIFICATION_CHALLENGE_MODE4','InitTaskInfo'))
        self.assertEqual([(i['opcode'],i.get('literal')) for i in tasks[1:5]],
            [('GGET','ActivityCfg'),('TGETS','activityID'),('TGETV',None),('TGETS','sub_activity_list')])

    def test_expired_capture_and_unopened_successor_do_not_invent_availability(self):
        plan = selection_plan([row(),row(4443304,state=0,start=STOP+1,stop=1794430800)])
        original = deepcopy(plan._seed)
        self.assertTrue(plan._initialization_record_enabled(89801,STOP))
        self.assertFalse(plan._initialization_record_enabled(89801,STOP+1))
        self.assertFalse(plan._initialization_record_enabled(89801,2_100_000_000))
        self.assertTrue(plan._initialization_record_enabled(89401,STOP+1))
        self.assertEqual(plan._seed,original)

    def test_exact_client_predicate_and_known_configuration_membership(self):
        self.assertTrue(selection_plan([row(stop=0,state=0)])._initialization_record_enabled(89801,STOP+1))
        self.assertTrue(selection_plan([row(start=STOP+999,stop=STOP+2)])._initialization_record_enabled(89801,STOP+1))
        self.assertFalse(selection_plan([row(state=0,stop=STOP+999)])._initialization_record_enabled(89801,STOP+1))
        self.assertFalse(selection_plan([row(9999999,stop=0)])._initialization_record_enabled(89801,STOP+1))
        self.assertFalse(selection_plan([])._initialization_record_enabled(89801,STOP+1))

    def _authenticated(self, now):
        fixture = support.H07OwnAccountSnapshotTests(methodName='runTest')
        fixture.schema_raw,fixture.codec,fixture.now = self.schema_raw,self.codec,[now]
        fixture.content,fixture.seed,fixture.plan_value = support._artifacts(self.codec)
        extra = [support._record(self.codec,11001,{'activity_list':[row(),row(4443304,state=0,start=STOP+1,stop=1794430800)]}),
                 support._record(self.codec,89801,{'first_enter':True,'max_point':0})]
        fixture.seed['records'][-1:-1] = extra
        fixture.plan_value['items'][-1:-1] = [
            {'command':r['command'],'message':r['message'],'provider':'snapshot'} for r in extra]
        fixture.plan = fixture.make_plan()
        self.addCleanup(fixture.plan.close)
        return fixture,fixture._authenticated_game()

    def test_real_authentication_expired_notification_is_skipped_with_contiguous_cursor(self):
        fixture,connection = self._authenticated(STOP+1)
        seed = deepcopy(fixture.plan._seed)
        frames = connection.handle(ClientFrame(10200,0,0,b'',8))
        self.assertNotIn(89801,[f.command for f in frames])
        self.assertIn(11001,[f.command for f in frames])
        self.assertEqual(len(frames),len(fixture.plan._items)-1)
        self.assertEqual([f.server_index for f in frames],list(range(1,len(frames)+1)))
        self.assertEqual(frames[-1].command,10201)
        for frame in frames:
            connection.response_sent(frame,frames)
        ack = frames[-1].server_index
        heartbeat = connection.handle(ClientFrame(10050,0,ack,
            self.codec.encode('p10_pb.cs_10050',{'need_request':1}),8))
        self.assertEqual((heartbeat[0].command,heartbeat[0].server_index),(10051,ack+1))
        self.assertTrue(any(e.command==89801 and e.code=='inactive_activity_initialization_skipped'
                            for e in connection.events))
        self.assertEqual(fixture.plan._seed,seed)

    def test_real_authentication_open_round_preserves_the_complete_notification_batch(self):
        fixture,connection = self._authenticated(STOP)
        frames = connection.handle(ClientFrame(10200,0,0,b'',8))
        self.assertEqual([f.command for f in frames],[r[0] for r in fixture.plan._items])
        self.assertIn(89801,[f.command for f in frames])
        self.assertEqual(len(frames),len(fixture.plan._items))


if __name__ == '__main__':
    unittest.main()
