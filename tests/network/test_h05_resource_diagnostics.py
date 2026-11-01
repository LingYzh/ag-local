from pathlib import Path
import hashlib
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from v5_server.business.h05_tls_resources_probe import _resource_request_metadata


class ResourceDiagnosticTests(unittest.TestCase):
    def test_hashed_asset_and_absolute_proxy_form_have_same_identity(self):
        path = b'/pc/resources/a/c/ac273d0d3109fa466fb718dd4ffdf1d1.usm'
        relative = _resource_request_metadata(b'GET '+path+b' HTTP/1.1\r\nHost: localhost\r\n\r\n')
        absolute = _resource_request_metadata(b'GET http://127.0.0.1:18888'+path+b' HTTP/1.1\r\n\r\n')
        self.assertEqual(relative, absolute)
        self.assertEqual(relative['resource_asset_key'], 'ac273d0d3109fa466fb718dd4ffdf1d1.usm')
        self.assertEqual(relative['resource_path_sha256'], hashlib.sha256(path).hexdigest())

    def test_arbitrary_names_and_query_secrets_are_not_logged(self):
        result = _resource_request_metadata(b'GET /private/person?token=secret#account HTTP/1.1\r\nAuthorization: secret\r\n\r\n')
        self.assertEqual(result, {'resource_target_kind': 'static-other',
                         'resource_path_sha256': hashlib.sha256(b'/private/person').hexdigest()})
        self.assertEqual(_resource_request_metadata(b'bad'), {'resource_target_kind': 'unavailable'})


if __name__ == '__main__':
    unittest.main()
