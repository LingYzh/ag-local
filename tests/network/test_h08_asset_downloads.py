from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h05_tls_resources_probe as resources


PORT = 18183


def _index(data: bytes, *, digest: str | None = None, size: int | None = None) -> bytes:
    digest = hashlib.md5(data, usedforsecurity=False).hexdigest() if digest is None else digest
    size = len(data) if size is None else size
    return json.dumps(
        {"assetHashList": [f"logical/resource.ys|{digest}|{size}"]},
        separators=(",", ":"),
    ).encode("ascii")


def _request(path: str, *, host: str | None = None, range_value: str | None = None) -> bytes:
    lines = [f"GET {path} HTTP/1.1", f"Host: {host or f'127.0.0.1:{PORT}'}"]
    if range_value is not None:
        lines.append(f"Range: {range_value}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")


class _Response:
    status = 200

    def __init__(self, raw: bytes, url: str, *, delay: float = 0.0, on_close=None):
        self.raw = raw
        self.url = url
        self.offset = 0
        self.delay = delay
        self.on_close = on_close
        self.closed = False

    def geturl(self):
        return self.url

    def read(self, count: int = -1):
        if self.delay:
            time.sleep(self.delay)
        if self.offset >= len(self.raw):
            return b""
        if count < 0:
            count = len(self.raw) - self.offset
        block = self.raw[self.offset:self.offset + count]
        self.offset += len(block)
        return block

    def close(self):
        if not self.closed:
            self.closed = True
            if self.on_close is not None:
                self.on_close()


class _FakeOpener:
    def __init__(self, raw: bytes, *, delay: float = 0.0, outcomes=None,
                 final_url: str | None = None):
        self.raw = raw
        self.delay = delay
        self.outcomes = list(outcomes or [])
        self.final_url = final_url
        self.calls = []

    def open(self, request, timeout):
        self.calls.append((request.full_url, timeout, dict(request.header_items())))
        if self.outcomes:
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            raw = outcome
        else:
            raw = self.raw
        return _Response(raw, self.final_url or request.full_url, delay=self.delay)


class _Sink:
    def __init__(self):
        self.parts = []
        self.drain_count = 0

    def write(self, value):
        self.parts.append(bytes(value))

    async def drain(self):
        self.drain_count += 1
        await asyncio.sleep(0)


class IndexedAssetDownloadTests(unittest.TestCase):
    def test_existing_bad_request_status_response_remains_compatible(self):
        self.assertEqual(resources._fixed_status_response(400), resources.REFUSAL_RESPONSE)

    def test_index_rejects_malformed_unknown_and_over_cap_entries(self):
        with self.assertRaises(resources._AssetIndexError):
            resources._parse_indexed_assets(b"not-json")
        disabled = resources._IndexedAssetResolver(b"not-json")
        self.assertFalse(disabled.index_valid)
        self.assertEqual(len(disabled.assets), 0)

        raw = _index(b"x", size=resources.MAX_INDEXED_ASSET_BYTES + 1)
        with self.assertRaises(resources._AssetIndexError):
            resources._parse_indexed_assets(raw)

        resolver = resources._IndexedAssetResolver(_index(b"valid"))
        request = _request("/pc/resources/ffffffffffffffffffffffffffffffff.ys")
        asset, _headers = resolver.request_asset(request, PORT)
        self.assertIsNone(asset)
        self.assertTrue(resolver.index_valid)

        windows_prefix = _request(
            "/pc/resources/Windows/" + hashlib.md5(b"valid", usedforsecurity=False).hexdigest()[0]
            + "/" + hashlib.md5(b"valid", usedforsecurity=False).hexdigest()[1]
            + "/" + hashlib.md5(b"valid", usedforsecurity=False).hexdigest() + ".ys"
        )
        self.assertIsNone(resolver.request_asset(windows_prefix, PORT)[0])

    def test_request_parser_rejects_query_escape_and_non_loopback_host(self):
        digest = hashlib.md5(b"x", usedforsecurity=False).hexdigest()
        resolver = resources._IndexedAssetResolver(_index(b"x"))
        for request in (
            _request(f"/pc/resources/{digest}.ys?x=1"),
            _request(f"/pc/resources/%2e%2e/{digest}.ys"),
            _request(f"/pc/resources/{digest}.ys", host="download-eo.ys4fun.com"),
        ):
            with self.assertRaises(resources._RequestRejected):
                resolver.request_asset(request, PORT)

    def test_exact_client_route_resolves_to_the_indexed_digest(self):
        raw = b"route-bound-resource"
        digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
        fake = _FakeOpener(raw)
        with tempfile.TemporaryDirectory() as temp:
            resolver = resources._IndexedAssetResolver(
                _index(raw), cache_root=Path(temp) / "cache", opener_factory=lambda: fake
            )
            request = _request(f"/pc/resources/{digest}.ys")
            asset, _headers = resolver.request_asset(request, PORT)
            self.assertIsNotNone(asset)
            self.assertEqual(asset.digest, digest)
            self.assertEqual(asset.request_path, f"{digest}.ys")
            path, cache_hit = asyncio.run(resolver.resolve(asset))
            self.assertFalse(cache_hit)
            self.assertTrue(Path(path).is_file())
            self.assertEqual(fake.calls[0][0],
                             f"https://download-eo.ys4fun.com/pc/resources/{digest}.ys")

    def test_bad_size_or_md5_never_publishes_a_cache_file(self):
        cases = (
            (b"right", b"ri", "upstream-size"),
            (b"right", b"wr0ng", "upstream-md5"),
        )
        for expected, returned, category in cases:
            with self.subTest(category=category), tempfile.TemporaryDirectory() as temp:
                digest = hashlib.md5(expected, usedforsecurity=False).hexdigest()
                index = _index(expected)
                fake = _FakeOpener(returned)
                resolver = resources._IndexedAssetResolver(
                    index, cache_root=Path(temp) / "cache", opener_factory=lambda: fake
                )
                asset = resolver.assets[f"/pc/resources/{digest}.ys"]
                with self.assertRaises(resources._AssetFetchFailure) as caught:
                    asyncio.run(resolver.resolve(asset))
                self.assertEqual(caught.exception.status, 502)
                self.assertIn(category, {caught.exception.category, "upstream-timeout"})
                destination = Path(temp) / "cache" / "Windows" / digest[0] / digest[1] / f"{digest}.ys"
                self.assertFalse(destination.exists())
                self.assertFalse(list(destination.parent.glob("*.tmp")) if destination.parent.exists() else [])

    def test_redirect_and_unapproved_host_are_rejected(self):
        raw = b"asset"
        digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
        redirect = HTTPError(
            "https://download-eo.ys4fun.com/pc/resources/asset.ys",
            302,
            "redirect",
            {"Location": "https://unapproved.invalid/asset.ys"},
            None,
        )
        fake = _FakeOpener(raw, outcomes=[redirect])
        with tempfile.TemporaryDirectory() as temp:
            resolver = resources._IndexedAssetResolver(
                _index(raw), cache_root=Path(temp) / "cache", opener_factory=lambda: fake
            )
            asset = resolver.assets[f"/pc/resources/{digest}.ys"]
            target = Path(temp) / "tmp.asset"
            with self.assertRaises(resources._AssetFetchFailure) as caught:
                resolver._download_once(asset, "download-eo.ys4fun.com", target)
            self.assertEqual(caught.exception.category, "redirect-rejected")
            with self.assertRaises(resources._AssetFetchFailure) as caught:
                resolver._download_once(asset, "unapproved.invalid", target)
            self.assertEqual(caught.exception.category, "host-rejected")
        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(all("unapproved.invalid" not in call[0] for call in fake.calls))

    def test_primary_not_found_uses_only_the_captured_fallback_host(self):
        raw = b"fallback-resource"
        digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
        missing = HTTPError(
            f"https://download-eo.ys4fun.com/pc/resources/{digest}.ys",
            404,
            "not found",
            {},
            None,
        )
        fake = _FakeOpener(raw, outcomes=[missing, raw])
        with tempfile.TemporaryDirectory() as temp:
            resolver = resources._IndexedAssetResolver(
                _index(raw), cache_root=Path(temp) / "cache", opener_factory=lambda: fake
            )
            path, cache_hit = asyncio.run(
                resolver.resolve(resolver.assets[f"/pc/resources/{digest}.ys"])
            )
            self.assertFalse(cache_hit)
            self.assertEqual(Path(path).read_bytes(), raw)
        self.assertEqual(
            [url.split("/")[2] for url, _timeout, _headers in fake.calls],
            ["download-eo.ys4fun.com", "download.ys4fun.com"],
        )

    def test_absolute_download_deadline_does_not_publish_partial_file(self):
        raw = b"slow" * 1024
        digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
        fake = _FakeOpener(raw, delay=0.02)
        with tempfile.TemporaryDirectory() as temp:
            resolver = resources._IndexedAssetResolver(
                _index(raw), cache_root=Path(temp) / "cache", opener_factory=lambda: fake
            )
            asset = resolver.assets[f"/pc/resources/{digest}.ys"]
            with patch.object(resources, "ASSET_DOWNLOAD_DEADLINE_SECONDS", 0.005):
                with self.assertRaises(resources._AssetFetchFailure) as caught:
                    asyncio.run(resolver.resolve(asset))
            self.assertEqual(caught.exception.status, 504)
            destination = Path(temp) / "cache" / "Windows" / digest[0] / digest[1] / f"{digest}.ys"
            self.assertFalse(destination.exists())

    def test_verified_cache_is_reused_without_another_request(self):
        raw = b"verified asset bytes"
        digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
        fake = _FakeOpener(raw)
        with tempfile.TemporaryDirectory() as temp:
            resolver = resources._IndexedAssetResolver(
                _index(raw), cache_root=Path(temp) / "cache", opener_factory=lambda: fake
            )
            asset = resolver.assets[f"/pc/resources/{digest}.ys"]
            first_path, first_hit = asyncio.run(resolver.resolve(asset))
            second_path, second_hit = asyncio.run(resolver.resolve(asset))
            self.assertEqual(first_path, second_path)
            self.assertFalse(first_hit)
            self.assertTrue(second_hit)
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual(Path(first_path).read_bytes(), raw)
            self.assertEqual(
                Path(first_path).relative_to(Path(temp) / "cache" / "Windows").as_posix(),
                f"{digest[0]}/{digest[1]}/{digest}.ys",
            )
            self.assertEqual(fake.calls[0][0],
                             f"https://download-eo.ys4fun.com/pc/resources/{digest}.ys")
            self.assertEqual(fake.calls[0][1], resources.ASSET_DOWNLOAD_TIMEOUT_SECONDS)
            self.assertNotIn("cookie", {k.lower() for k in fake.calls[0][2]})

    def test_large_file_response_is_chunked_and_supports_range_and_416(self):
        raw = b"a" * (16 * 1024 * 1024 + 1)
        digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
        fake = _FakeOpener(raw)
        with tempfile.TemporaryDirectory() as temp:
            resolver = resources._IndexedAssetResolver(
                _index(raw), cache_root=Path(temp) / "cache", opener_factory=lambda: fake
            )
            path, _cache_hit = asyncio.run(resolver.resolve(
                resolver.assets[f"/pc/resources/{digest}.ys"]
            ))
            range_request = _request(f"/pc/resources/{digest}.ys", range_value="bytes=5-24")
            _target, headers = resources._resource_target(range_request, PORT)
            head, status, start, end, length = resources._resource_response_head(headers, len(raw))
            sink = _Sink()
            self.assertTrue(asyncio.run(resources._write_resource_file(sink, head, path, start, length)))
            response = b"".join(sink.parts)
            self.assertTrue(response.startswith(b"HTTP/1.1 206 Partial Content\r\n"))
            self.assertTrue(response.endswith(raw[5:25]))
            self.assertEqual((status, start, end, length), (206, 5, 24, 20))

            full_head, full_status, full_start, _full_end, full_length = (
                resources._resource_response_head({}, len(raw))
            )
            full_sink = _Sink()
            self.assertTrue(asyncio.run(resources._write_resource_file(
                full_sink, full_head, path, full_start, full_length
            )))
            full_body = b"".join(full_sink.parts).split(b"\r\n\r\n", 1)[1]
            self.assertEqual(full_status, 200)
            self.assertEqual(len(full_body), len(raw))
            self.assertGreater(len(full_sink.parts), 2)
            self.assertTrue(all(len(block) <= resources.RESOURCE_CHUNK_BYTES
                                for block in full_sink.parts[1:]))

            out_of_range = _request(f"/pc/resources/{digest}.ys", range_value="bytes=999999999-")
            _target, headers = resources._resource_target(out_of_range, PORT)
            head, status, _start, _end, length = resources._resource_response_head(headers, len(raw))
            self.assertEqual(status, 416)
            self.assertEqual(length, 0)
            self.assertIn(b"Content-Range: bytes */", head)

    def test_slow_download_does_not_block_event_loop_heartbeat(self):
        raw = b"slow" * 1024 * 1024
        digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
        fake = _FakeOpener(raw, delay=0.002)
        with tempfile.TemporaryDirectory() as temp:
            resolver = resources._IndexedAssetResolver(
                _index(raw), cache_root=Path(temp) / "cache", opener_factory=lambda: fake
            )
            asset = resolver.assets[f"/pc/resources/{digest}.ys"]

            async def scenario():
                ticks = 0

                async def heartbeat():
                    nonlocal ticks
                    while ticks < 10:
                        ticks += 1
                        await asyncio.sleep(0.001)

                await asyncio.gather(resolver.resolve(asset), heartbeat())
                return ticks

            self.assertGreaterEqual(asyncio.run(scenario()), 10)

    def test_download_concurrency_never_exceeds_two(self):
        raw_items = [b"A" * 300_000, b"B" * 300_000, b"C" * 300_000]
        rows = []
        by_digest = {}
        for index, raw in enumerate(raw_items):
            digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
            rows.append(f"asset-{index}.ys|{digest}|{len(raw)}")
            by_digest[digest] = raw
        index_bytes = json.dumps({"assetHashList": rows}, separators=(",", ":")).encode("ascii")

        class TrackingOpener:
            def __init__(self):
                self.lock = threading.Lock()
                self.active = 0
                self.maximum = 0

            def open(self, request, timeout):
                digest = request.full_url.rsplit("/", 1)[-1][:-3]
                with self.lock:
                    self.active += 1
                    self.maximum = max(self.maximum, self.active)

                def done():
                    with self.lock:
                        self.active -= 1

                return _Response(
                    by_digest[digest], request.full_url, delay=0.002, on_close=done
                )

        fake = TrackingOpener()
        with tempfile.TemporaryDirectory() as temp:
            resolver = resources._IndexedAssetResolver(
                index_bytes, cache_root=Path(temp) / "cache", opener_factory=lambda: fake
            )
            assets = list(resolver.assets.values())

            async def scenario():
                await asyncio.gather(*(resolver.resolve(asset) for asset in assets))

            asyncio.run(scenario())
        self.assertEqual(fake.maximum, 2)


if __name__ == "__main__":
    unittest.main()
