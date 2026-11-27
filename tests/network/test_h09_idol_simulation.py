"""Deterministic checks for the local compatibility simulation core."""
import unittest
from unittest.mock import patch
from pathlib import Path
from v5_server.business import h08_idol_pve as idol
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


class IdolSimulationTests(unittest.TestCase):
    def test_all_usable_forms_and_stages_replay_without_rng(self):
        schema = Path(__file__).resolve().parents[2] / 'v5_server/artifacts/app307-resource321-static/schema.json'
        codec = Codec(schema.read_bytes(), SCHEMA_SHA256)
        for hero_id, cfg in idol.IDOL_HERO_CONFIG.items():
            for stage_id, rounds in ((101,9),(102,8),(103,10)):
                with self.subTest(hero=hero_id, stage=stage_id):
                    attrs = [pair[1] for pair in cfg['idol_base_attribute']]
                    with patch.object(idol.secrets, 'randbelow', return_value=0):
                        result = idol._simulate_v2(hero_id, attrs, stage_id)
                    self.assertEqual(len(result['response']['round_list']), rounds)
                    codec.encode('p58_pb.sc_58187',result['response'])
                    with patch.object(idol.secrets, 'randbelow', side_effect=AssertionError('replay RNG')):
                        self.assertEqual(result, idol._simulate_v2(hero_id, attrs, stage_id, result['rolls']))
                    corrupt = result['rolls'] + [[100,0]]
                    with self.assertRaises(ValueError):
                        idol._simulate_v2(hero_id, attrs, stage_id, corrupt)


if __name__ == '__main__':
    unittest.main()
