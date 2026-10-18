"""Read one unsigned public PC update configuration; never forward client data."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
URL = (
    "https://open.ys4fun.com/mix-sdk-api/pass/game/updateversion/getLatest"
    "?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&channelId=9"
)
LIMIT = 2 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def shape(value, depth=0):
    if depth > 8:
        return "depth-limit"
    if isinstance(value, dict):
        return {key: shape(item, depth + 1) for key, item in value.items()}
    if isinstance(value, list):
        return {"kind": "list", "count": len(value),
                "items": [shape(item, depth + 1) for item in value[:8]]}
    return type(value).__name__


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    private_root = (ROOT / "qa" / "h05").resolve()
    if private_root not in output.parents or output.exists():
        parser.error("use a new private qa/h05 directory")
    output.mkdir(parents=True, exist_ok=False)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(URL, method="GET", headers={"Accept": "application/json"})
    report = {
        "format_version": 1, "recorded_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "url": URL, "method": "GET", "credentials_sent": False,
        "account_or_device_headers_sent": False, "client_parameters_forwarded": False,
        "signature_sent": False, "redirects_followed": False, "limit_bytes": LIMIT,
        "sdk_client_acceptance_proven": False,
    }
    try:
        try:
            response = opener.open(request, timeout=15)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT:
                raise ValueError("response-size-limit")
            (output / "body.bin").write_bytes(raw)
            report.update(status=response.code, content_type=response.headers.get_content_type(),
                          body_bytes=len(raw), body_sha256=hashlib.sha256(raw).hexdigest())
            try:
                value = json.loads(raw.decode("utf-8"))
                report["body_shape"] = shape(value)
                code = value.get("errorCode") if isinstance(value, dict) else None
                if isinstance(code, (str, int)) and len(str(code)) <= 16:
                    report["error_code"] = code
            except (ValueError, UnicodeError, RecursionError):
                report["json_parsed"] = False
    except Exception as exc:
        # No URLs, server error text or sensitive environmental values in diagnostics.
        report["failure_class"] = type(exc).__name__
    with (output / "report.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=True, indent=2)
        stream.write("\n")
    print(json.dumps({key: report[key] for key in
                      ("status", "body_bytes", "body_sha256", "error_code", "failure_class")
                      if key in report}))
    return 0 if "status" in report else 1


if __name__ == "__main__":
    raise SystemExit(main())
