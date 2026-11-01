from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import test_h08_prologue_rpc as prologue
import test_h08_story_replay_rpc as story
from v5_server.business import h07_chips_rules, h07_mimir_plans
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


class MimirApplyTests(unittest.TestCase):
    def test_provider_validation(self):
        kernel = next(k for k, v in h07_chips_rules.CHIPS.items() if v[0] == 1)
        secondary = [k for k, v in h07_chips_rules.CHIPS.items() if v[0] == 2][:3]
        provider = {'unlock_kernel_chip': [kernel], 'unlock_secondary_chip': secondary[:2],
                    'proposals': [{'id': 42, 'name': 'test', 'secondary': secondary[:2]}]}
        request = {'kernel_chip_id': kernel, 'proposal_id': 42}
        h07_mimir_plans.validate_apply_request(provider, request)
        for bad in ({**request, 'proposal_id': 99}, {**request, 'kernel_chip_id': secondary[0]},
                    {**request, 'kernel_chip_id': True}):
            with self.assertRaises(ValueError):
                h07_mimir_plans.validate_apply_request(provider, bad)
        for chips in ([secondary[0], secondary[0]], secondary, [secondary[2]]):
            invalid = deepcopy(provider)
            invalid['proposals'][0]['secondary'] = chips
            with self.assertRaises(ValueError):
                h07_mimir_plans.validate_apply_request(invalid, request)

    def test_rpc_uses_replayed_plan_and_does_not_write(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        codec = Codec(prologue._SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        harness = prologue._PrologueRpcHarness(Path(directory.name) / 'settings.json', codec)
        self.addCleanup(harness.plan._settings_store.close)
        saved = harness.request(50008, {'id': 42, 'name': 'test',
                                        'secondary': [story._TEST_MIMIR_CHIP_ID]})
        self.assertEqual(codec.decode('p50_pb.sc_50009', saved[-1].body)['result'], 0)
        before = harness.plan._settings_store.snapshot()
        result = harness.request(50014, {'kernel_chip_id': story._TEST_MIMIR_ID,
                                         'proposal_id': 42})
        self.assertEqual([row.command for row in result], [50015])
        self.assertEqual(codec.decode('p50_pb.sc_50015', result[0].body), {'result': 0})
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        result = harness.request(50014, {'kernel_chip_id': story._TEST_MIMIR_ID,
                                         'proposal_id': 43})
        self.assertEqual(codec.decode('p50_pb.sc_50015', result[0].body), {'result': 2})
        self.assertEqual(harness.connection._state, 'initialized')
        self.assertEqual(harness.plan._settings_store.snapshot(), before)


if __name__ == '__main__':
    unittest.main()
