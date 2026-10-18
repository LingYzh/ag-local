"""Fetch only the current anonymous PC voice manifest for offline verification.

This is a preparation tool, never a live proxy or a client request forwarder.
It sends no account, device, cookies, token, signature, query or custom headers.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
from pathlib import Path
import socket
import ssl
import stat
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = ROOT / "qa/h05/local-token-login-20261014-a"
FILENAME = "voice_package_list_307_321.bytes"
HOSTS = ("download-eo.ys4fun.com", "download.ys4fun.com")
MAX_BYTES = 4 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def plain(path: Path, allow_missing=False):
    for item in (path, *path.parents):
        if allow_missing and item == path and not item.exists():
            continue
        state = item.lstat()
        if stat.S_ISLNK(state.st_mode) or getattr(state, "st_file_attributes", 0) & 0x400:
            raise ValueError("reparse-path")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output
    if not output.is_absolute() or output.parent != OUTPUT_ROOT or output.exists():
        parser.error("output must be a new direct child of the reviewed private root")
    plain(output, True)
    output.mkdir()
    records = []
    for host in HOSTS:
        row = {"host": host, "path": "/pc/resources/" + FILENAME,
               "anonymous_get": True, "query_or_credentials_sent": False,
               "tls_verification_enabled": True, "redirects_followed": False}
        try:
            addresses = {entry[4][0] for entry in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
            benchmark = ipaddress.ip_network("198.18.0.0/15")
            def allowed_address(item):
                address = ipaddress.ip_address(item)
                # This machine's existing TUN resolver uses benchmark addresses.
                # Keep its normal routing and validate the fixed public TLS name.
                return address.is_global or (address.version == 4 and address in benchmark)
            if not addresses or not all(allowed_address(item) for item in addresses):
                raise ValueError("nonpublic-dns-address")
            row["existing_tun_benchmark_dns"] = any(
                ipaddress.ip_address(item).version == 4 and ipaddress.ip_address(item) in benchmark
                for item in addresses)
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), NoRedirect(),
                urllib.request.HTTPSHandler(context=ssl.create_default_context()))
            request = urllib.request.Request("https://"+host+row["path"], method="GET")
            with opener.open(request, timeout=15) as response:
                row["http_status"] = response.status
                raw = response.read(MAX_BYTES + 1)
            if row["http_status"] != 200 or not 0 < len(raw) <= MAX_BYTES:
                raise ValueError("response-size-or-status")
            target = output / FILENAME
            with target.open("xb") as stream:
                stream.write(raw)
            row.update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(), saved=True)
            records.append(row)
            break
        except urllib.error.HTTPError as error:
            row.update(http_status=error.code, saved=False)
        except (OSError, ValueError, urllib.error.URLError) as error:
            row.update(error_type=type(error).__name__, saved=False)
        records.append(row)
    result = {"format_version": 1, "recorded_utc": datetime.now(timezone.utc).isoformat(),
              "tool_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "tuple": {"app": 307, "resource": 321, "platform": "pc"}, "requests": records,
              "manifest_saved": any(row.get("saved") for row in records),
              "admitted_for_serving": False, "live_service_modified": False,
              "client_or_profile_modified": False}
    with (output / "fetch-report.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps(result))
    return 0 if result["manifest_saved"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
