from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPOSITORY_ROOT / "tools" / "lab" / "build_sdk_resource_response.py"
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))
SPEC = importlib.util.spec_from_file_location("ag_local_sdk_resource_response", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load SDK resource response builder")
builder = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = builder
SPEC.loader.exec_module(builder)


def _synthetic_item(*, install_item: bool) -> dict:
    item = {
        "createDate": 1760000000,
        "modifyDate": 1760000001,
        "sortWeight": 1,
        "type": "install" if install_item else "noInstall",
        "version": "307" if install_item else "321",
        "versionName": "307" if install_item else "v5.3.1",
        "forceUpdate": install_item,
        "fileSize": 32,
        "disDate": 0,
        "downloadUrl": "https://synthetic.invalid/install.bin"
        if install_item
        else "https://synthetic.invalid/resource-index.bin",
        "platformType": "pc",
        "enableWhiteList": False,
        "enableFullPub": False,
        "enableGrayPub": False,
        "batchId": 1,
    }
    if not install_item:
        item.update(
            {
                "matchedAppVersion": "307",
                "assethash": "assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes",
                "extraData": json.dumps(
                    {
                        "assethash": "assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes"
                    },
                    separators=(",", ":"),
                ),
            }
        )
    return item


def _response_bytes(*, install_item: dict | None = None) -> bytes:
    return json.dumps(
        {
            "errorCode": "0",
            "data": [
                _synthetic_item(install_item=False),
                _synthetic_item(install_item=True)
                if install_item is None
                else install_item,
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


class BuildSdkResourceResponseTests(unittest.TestCase):
    def build(self, raw: bytes, port: int = 18431) -> bytes:
        source_hash = hashlib.sha256(raw).hexdigest()
        with patch.object(builder, "SOURCE_SHA256", source_hash):
            return builder.build_response(raw, port)

    def test_only_resource_download_url_changes(self):
        source = _response_bytes()
        result = self.build(source)

        original_value = json.loads(source)
        result_value = json.loads(result)
        expected_value = json.loads(source)
        expected_value["data"][0]["downloadUrl"] = (
            "http://127.0.0.1:18431/pc/resources/"
        )

        self.assertEqual(result_value, expected_value)
        self.assertEqual(
            result_value["data"][0]["downloadUrl"],
            "http://127.0.0.1:18431/pc/resources/",
        )
        self.assertEqual(
            {key: value for key, value in result_value["data"][0].items() if key != "downloadUrl"},
            {key: value for key, value in original_value["data"][0].items() if key != "downloadUrl"},
        )
        self.assertEqual(result_value["data"][1], original_value["data"][1])
        self.assertEqual(
            {key: value for key, value in result_value.items() if key != "data"},
            {key: value for key, value in original_value.items() if key != "data"},
        )

    def test_rejects_invalid_ports(self):
        source = _response_bytes()
        source_hash = hashlib.sha256(source).hexdigest()
        for port in (True, 0, 1023, 65536, "18431"):
            with self.subTest(port=port), patch.object(builder, "SOURCE_SHA256", source_hash):
                with self.assertRaises(ValueError):
                    builder.build_response(source, port)

    def test_rejects_response_hash_mismatch_and_invalid_sdk_semantics(self):
        source = _response_bytes()
        with patch.object(builder, "SOURCE_SHA256", "0" * 64):
            with self.assertRaises(ValueError):
                builder.build_response(source, 18431)

        invalid_value = json.loads(source)
        invalid_value["data"][0]["fileSize"] = True
        invalid = json.dumps(invalid_value, separators=(",", ":")).encode("utf-8")
        with patch.object(builder, "SOURCE_SHA256", hashlib.sha256(invalid).hexdigest()):
            with self.assertRaises(ValueError):
                builder.build_response(invalid, 18431)


if __name__ == "__main__":
    unittest.main()
