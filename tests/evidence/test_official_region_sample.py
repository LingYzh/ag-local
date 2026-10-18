from __future__ import annotations

import json
import unittest

from tools.evidence.extract_official_region_sample import extract


class OfficialRegionShapeTests(unittest.TestCase):
    def test_shapes_and_cross_reference_without_values(self):
        identity, secret, endpoint = 12345678901234567, "private-test-token", "192.0.2.87"
        mix = {"errorCode": "0", "data": {"id": identity, "token": secret,
               "channelId": 9, "gameId": 1, "channelUserId": "private-channel"}}
        zone = {"env": "prod", "ip": endpoint, "port": 12345, "maintain": False,
                "maintainReason": "", "serverId": "private-server-id", "newServerFlag": 0,
                "serverName": "private-name", "config": [{"key": "REST_URL", "value": "https://private.invalid"}]}
        raw = ("prefix " + json.dumps(mix) + "\nhttps://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=server&version=307&mixId=" + str(identity)
               + "\nprefix " + json.dumps({"errorCode": "0", "data": [zone]}) + "\nsend protocol 10038\n").encode()
        result = extract(raw)
        self.assertTrue(result["server_queries"][0]["mix_id_matches_preceding_success"])
        self.assertEqual(result["region_success_responses"][0]["line"], 3)
        self.assertEqual(result["region_success_responses"][0]["zones"][0]["config"][0]["key"], "REST_URL")
        encoded = json.dumps(result)
        for value in (str(identity), secret, endpoint, "private-name", "private-server-id", "private.invalid", "private-channel"):
            self.assertNotIn(value, encoded)
        self.assertFalse(result["protocol_markers_prove_local_acceptance"])

    def test_unknown_zone_field_requires_review(self):
        raw = json.dumps({"errorCode": "0", "data": [{"ip": "192.0.2.1", "port": 1,
                         "serverId": "1", "config": [], "unknown": "secret"}]}).encode()
        with self.assertRaisesRegex(Exception, "region_unknown_field_requires_review"):
            extract(raw)

    def test_query_does_not_match_unrelated_identity(self):
        raw = b'https://prod-api-activity.ys4fun.com/skzy-activity/gateway/get?action=server&version=307&mixId=1\n'
        self.assertFalse(extract(raw)["server_queries"][0]["mix_id_matches_preceding_success"])


if __name__ == "__main__":
    unittest.main()
