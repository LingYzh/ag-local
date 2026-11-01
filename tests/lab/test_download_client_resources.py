from __future__ import annotations

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPOSITORY_ROOT / "tools/lab/download-client-resources.py"
SPEC = importlib.util.spec_from_file_location("download_client_resources", SCRIPT_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot load downloader under test")
downloader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(downloader)


class FakeResponse:
    def __init__(self, body: bytes, *, status: int = 200, headers: dict[str, str] | None = None):
        self._body = body
        self._offset = 0
        self.status = status
        self._headers = {key.casefold(): value for key, value in (headers or {}).items()}

    def getheader(self, name: str):
        return self._headers.get(name.casefold())

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            size = len(self._body) - self._offset
        result = self._body[self._offset:self._offset + size]
        self._offset += len(result)
        return result

    def close(self):
        pass


class FakeConnection:
    def close(self):
        pass


class DownloadClientResourcesTests(unittest.TestCase):
    def _asset(self, payload: bytes) -> dict[str, object]:
        return {
            "namespace": "windows",
            "expected_md5": hashlib.md5(payload, usedforsecurity=False).hexdigest(),
            "expected_size": len(payload),
            "relative_path": "a/b/" + hashlib.md5(payload, usedforsecurity=False).hexdigest() + ".ys",
        }

    def test_transfer_budget_rejects_bytes_over_limit(self):
        budget = downloader.TransferBudget(5)
        budget.consume(4)
        with self.assertRaises(downloader.ResourceError) as raised:
            budget.consume(2)
        self.assertEqual(str(raised.exception), "aggregate-download-byte-limit-exceeded")
        self.assertEqual(budget.used_bytes, 4)

    def test_url_formatter_rejects_bad_hash_and_path_escape(self):
        with self.assertRaises(downloader.ResourceError):
            downloader._format_voice_path("/pc/voice/zh/{md5}.ys", "../bad")
        with self.assertRaises(downloader.ResourceError):
            downloader._format_voice_path("/pc/voice/zh/../{md5}.ys", "a" * 32)

    def test_failed_integrity_does_not_publish_or_leave_temp(self):
        expected_payload = b"correct payload"
        wrong_payload = b"WRONGxx payload"
        self.assertEqual(len(expected_payload), len(wrong_payload))
        asset = self._asset(expected_payload)
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "a" / "b" / "asset.ys"
            response = FakeResponse(wrong_payload, headers={"Content-Length": str(len(expected_payload))})
            with patch.object(downloader, "_https_request", return_value=(FakeConnection(), response)):
                with self.assertRaises(downloader.ResourceError) as raised:
                    downloader._download_verified(
                        downloader.PRIMARY_HOST,
                        "/pc/resources/" + asset["expected_md5"] + ".ys",
                        destination,
                        asset,
                    )
            self.assertEqual(str(raised.exception), "download-integrity-mismatch")
            self.assertFalse(destination.exists())
            self.assertEqual(list(destination.parent.iterdir()), [])

    def test_redirect_is_rejected_without_publishing(self):
        payload = b"resource payload"
        asset = self._asset(payload)
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "asset.ys"
            response = FakeResponse(b"", status=302, headers={"Location": "https://elsewhere.invalid/x"})
            with patch.object(downloader, "_https_request", return_value=(FakeConnection(), response)):
                with self.assertRaises(downloader.ResourceError) as raised:
                    downloader._download_verified(
                        downloader.PRIMARY_HOST,
                        "/pc/resources/" + asset["expected_md5"] + ".ys",
                        destination,
                        asset,
                    )
            self.assertEqual(str(raised.exception), "download-http-status")
            self.assertFalse(destination.exists())
            self.assertEqual(list(Path(temporary).iterdir()), [])

    def test_verified_download_publishes_atomically(self):
        payload = b"a complete indexed payload"
        asset = self._asset(payload)
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "a" / "b" / "asset.ys"
            response = FakeResponse(payload, headers={"Content-Length": str(len(payload))})
            with patch.object(downloader, "_https_request", return_value=(FakeConnection(), response)):
                receipt = downloader._download_verified(
                    downloader.PRIMARY_HOST,
                    "/pc/resources/" + asset["expected_md5"] + ".ys",
                    destination,
                    asset,
                )
            self.assertEqual(receipt["status"], "downloaded_verified")
            self.assertEqual(destination.read_bytes(), payload)
            self.assertEqual(receipt["sha256"], hashlib.sha256(payload).hexdigest())
            self.assertEqual(list(destination.parent.iterdir()), [destination])

    def test_connection_timeout_retries_the_official_mirror(self):
        payload = b"mirror resource"
        asset = self._asset(payload)
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "asset.ys"
            response = FakeResponse(payload, headers={"Content-Length": str(len(payload))})
            with patch.object(
                downloader,
                "_https_request",
                side_effect=[TimeoutError("private timeout detail"), (FakeConnection(), response)],
            ) as request:
                receipt = downloader._run_download_job(
                    (asset, downloader.PRIMARY_HOST, destination,
                     "/pc/resources/{md5}.ys", "windows"),
                    downloader.TransferBudget(1024),
                )
            self.assertEqual(receipt["status"], "downloaded_verified")
            self.assertEqual(receipt["host"], downloader.FALLBACK_HOST)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(destination.read_bytes(), payload)

    def test_both_hosts_fail_with_bounded_sanitized_receipt(self):
        payload = b"indexed resource"
        asset = self._asset(payload)
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "asset.ys"
            with patch.object(
                downloader,
                "_https_request",
                side_effect=[TimeoutError("private timeout detail"), OSError("private socket detail")],
            ) as request:
                receipt = downloader._run_download_job(
                    (asset, downloader.PRIMARY_HOST, destination,
                     "/pc/resources/{md5}.ys", "windows"),
                    downloader.TransferBudget(1024),
                )
            self.assertEqual(request.call_count, 2)
            self.assertEqual(receipt["status"], "download_failed")
            self.assertEqual(receipt["namespace"], "windows")
            self.assertEqual(receipt["expected_md5"], asset["expected_md5"])
            self.assertEqual(
                receipt["failures"],
                [
                    {"host": downloader.PRIMARY_HOST, "error_code": "network-timeout"},
                    {"host": downloader.FALLBACK_HOST, "error_code": "network-io-failure"},
                ],
            )
            self.assertNotIn("private", repr(receipt))
            self.assertFalse(destination.exists())
            self.assertEqual(list(Path(temporary).iterdir()), [])

    def test_copy_preserves_existing_mismatched_file(self):
        source_payload = b"correct source"
        wrong_target_payload = b"wrong target!!"
        self.assertEqual(len(source_payload), len(wrong_target_payload))
        asset = self._asset(source_payload)
        source_sha = hashlib.sha256(source_payload).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "source.ys"
            destination = Path(temporary) / "target.ys"
            source.write_bytes(source_payload)
            destination.write_bytes(wrong_target_payload)
            with self.assertRaises(downloader.ResourceError) as raised:
                downloader._copy_verified(source, destination, asset, source_sha)
            self.assertEqual(str(raised.exception), "existing-resource-content-conflict")
            self.assertEqual(destination.read_bytes(), wrong_target_payload)


if __name__ == "__main__":
    unittest.main()
