"""Own a pinned local SDK token probe through its private stdio lifecycle.

The controller uses only generated local seed artifacts and synthetic fixtures.
It never starts a client or forwards traffic upstream.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import queue
import socket
import ssl
import stat
import subprocess
import sys
import threading
import time
import uuid


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.runtime.build_phase_manifest import build
from v5_server.business import h05_tls_token_probe as token_probe
from v5_server.business import local_sdk_cache_seed as local_seed_module


OUTPUT_ROOT = ROOT / "qa" / "h05" / "local-token-20261014-a"
REPARSE_POINT_FLAG = 0x400
MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_CONFIG_BYTES = 4096
MAX_HEALTH_BYTES = 4096
MAX_HTTP_REPLY_BYTES = 65536

MODULE_PATHS = {
    "v5_server": "v5_server/__init__.py",
    "v5_server.business": "v5_server/business/__init__.py",
    "v5_server.business.h06_session": "v5_server/business/h06_session.py",
    "v5_server.network": "v5_server/network/__init__.py",
    "v5_server.network.codec": "v5_server/network/codec.py",
    "v5_server.network.framing": "v5_server/network/framing.py",
    "v5_server.business.h05_tls_base_probe": "v5_server/business/h05_tls_base_probe.py",
    "v5_server.business.h05_tls_resources_probe": "v5_server/business/h05_tls_resources_probe.py",
    "v5_server.business.local_sdk_cache_seed": "v5_server/business/local_sdk_cache_seed.py",
    "v5_server.business.h05_tls_token_probe": "v5_server/business/h05_tls_token_probe.py",
}


class ControllerError(RuntimeError):
    """A fixed, non-sensitive controller validation failure."""


def _lexists(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _reject_reparse_path(path: Path) -> None:
    for candidate in (path, *path.parents):
        try:
            state = candidate.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ControllerError("path-inspection-failed") from exc
        if stat.S_ISLNK(state.st_mode) or getattr(state, "st_file_attributes", 0) & REPARSE_POINT_FLAG:
            raise ControllerError("reparse-path")


def _stable_read(path: Path, max_bytes: int) -> bytes:
    try:
        initial = path.stat()
    except OSError as exc:
        raise ControllerError("input-unavailable") from exc
    if not stat.S_ISREG(initial.st_mode) or initial.st_size > max_bytes:
        raise ControllerError("input-size-or-type")

    chunks = []
    total = 0
    try:
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if (initial.st_dev, initial.st_ino) != (opened.st_dev, opened.st_ino):
                raise ControllerError("input-changed")
            while chunk := stream.read(min(1024 * 1024, max_bytes + 1 - total)):
                total += len(chunk)
                if total > max_bytes:
                    raise ControllerError("input-size-or-type")
                chunks.append(chunk)
            after = os.fstat(stream.fileno())
        final = path.stat()
    except OSError as exc:
        raise ControllerError("input-unavailable") from exc

    def identity(value):
        return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns

    if (
        identity(initial) != identity(after)
        or identity(initial) != identity(final)
        or initial.st_ctime_ns != final.st_ctime_ns
        or opened.st_ctime_ns != after.st_ctime_ns
        or total != initial.st_size
    ):
        raise ControllerError("input-changed")
    return b"".join(chunks)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _write_new(path: Path, raw: bytes) -> None:
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")


def _validate_module_contract() -> None:
    if (
        token_probe.MODE != "tls-token-probe"
        or token_probe.ENTRY != "v5_server.business.h05_tls_token_probe"
        or len(token_probe.ARTIFACT_ROLES) != 9
        or token_probe.ARTIFACT_ROLES[-1] != "local_sdk_cache_seed"
        or len(token_probe.HANDLERS) != 8
    ):
        raise ControllerError("token-module-contract-mismatch")
    expected = {
        "v5_server",
        "v5_server.business",
        "v5_server.business.h06_session",
        "v5_server.network",
        "v5_server.network.codec",
        "v5_server.network.framing",
        "v5_server.business.h05_tls_base_probe",
        "v5_server.business.h05_tls_resources_probe",
        "v5_server.business.local_sdk_cache_seed",
        "v5_server.business.h05_tls_token_probe",
    }
    if set(MODULE_PATHS) != expected or token_probe.ENTRY not in MODULE_PATHS:
        raise ControllerError("module-source-set-mismatch")


def _validate_digest(value: str) -> bool:
    return type(value) is str and len(value) == 64 and all(
        char in "0123456789abcdef" for char in value
    )


def _prepare(args, parser):
    paths = (
        args.python,
        args.output,
        args.local_seed,
        args.certificate,
        args.private_key,
        args.base_response,
        args.open_certificate,
        args.open_private_key,
        args.update_response,
        args.resource_index,
        OUTPUT_ROOT,
        *(ROOT / value for value in MODULE_PATHS.values()),
    )
    if any(not path.is_absolute() or ".." in path.parts for path in paths):
        parser.error("absolute paths without parent traversal required")
    if not 1024 <= args.port <= 65535 or not 30 <= args.ttl <= 3600:
        parser.error("unprivileged integer port and bounded ttl required")

    digests = (
        args.python_sha256,
        args.certificate_der_sha256,
        args.open_certificate_der_sha256,
        args.base_response_sha256,
        args.update_response_sha256,
        args.resource_index_sha256,
    )
    if not all(_validate_digest(value) for value in digests):
        parser.error("lowercase SHA-256 bindings required")
    if args.mode != token_probe.MODE:
        parser.error("token probe mode is fixed")

    for path in paths:
        _reject_reparse_path(path)
    try:
        root_resolved = OUTPUT_ROOT.resolve(strict=True)
        output_parent = args.output.parent.resolve(strict=True)
    except OSError:
        parser.error("reviewed output root must already exist")
    if not OUTPUT_ROOT.is_dir() or output_parent != root_resolved or _lexists(args.output):
        parser.error("output must be a new direct child of the reviewed private root")

    for path in paths:
        if path in (args.output, OUTPUT_ROOT):
            continue
        try:
            resolved = path.resolve(strict=True)
        except OSError:
            parser.error("input path is unavailable")
        if resolved != path:
            parser.error("canonical input paths required")
        if not path.is_file():
            parser.error("regular input files required")

    seed_bytes = _stable_read(args.local_seed, local_seed_module.MAX_SEED_BYTES)
    try:
        seed = local_seed_module.parse_seed(seed_bytes)
    except (TypeError, ValueError, UnicodeError, RecursionError, OverflowError):
        parser.error("local seed failed strict schema validation")
    seed_digest = _sha256(seed_bytes)

    source_hashes = {}
    source_paths = {}
    for name, relative_path in MODULE_PATHS.items():
        path = ROOT / relative_path
        raw = _stable_read(path, MAX_SOURCE_BYTES)
        source_hashes[name] = _sha256(raw)
        source_paths[name] = path.resolve(strict=True)

    resource_index = _stable_read(args.resource_index, token_probe._resources.MAX_RESOURCE_INDEX_BYTES)
    if not resource_index or _sha256(resource_index) != args.resource_index_sha256:
        parser.error("resource index hash binding mismatch")

    probe_config = {
        "format_version": 1,
        "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
        "mode": token_probe.MODE,
        "base_certificate_der_sha256": args.certificate_der_sha256,
        "open_certificate_der_sha256": args.open_certificate_der_sha256,
        "base_response_sha256": args.base_response_sha256,
        "update_response_sha256": args.update_response_sha256,
        "resource_index_sha256": args.resource_index_sha256,
        "local_sdk_cache_seed_sha256": seed_digest,
    }
    config_raw = _json_bytes(probe_config)
    if len(config_raw) > MAX_CONFIG_BYTES:
        parser.error("probe config exceeds module limit")
    try:
        token_probe._startup_config(config_raw)
    except token_probe.ProbeError:
        parser.error("probe config does not match token entry contract")

    args.output.mkdir(parents=False, exist_ok=False)
    config_path = args.output / "sdk-probe-config.json"
    _write_new(config_path, config_raw)

    artifact_paths = {
        "sdk_probe_config": str(config_path),
        "base_tls_certificate_pem": str(args.certificate),
        "base_tls_private_key_pem": str(args.private_key),
        "open_tls_certificate_pem": str(args.open_certificate),
        "open_tls_private_key_pem": str(args.open_private_key),
        "sdk_base_response": str(args.base_response),
        "sdk_update_response": str(args.update_response),
        "sdk_resource_index": str(args.resource_index),
        "local_sdk_cache_seed": str(args.local_seed),
    }
    if tuple(artifact_paths) != token_probe.ARTIFACT_ROLES:
        raise ControllerError("artifact-role-binding-mismatch")

    config = {
        "phase": "sdk",
        "entry": token_probe.ENTRY,
        "modules": {name: str(path) for name, path in source_paths.items()},
        "artifacts": artifact_paths,
        "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": args.port}],
        "handlers": {"sdk": list(token_probe.HANDLERS)},
    }
    binding, _environment = build(
        config,
        args.python,
        args.python_sha256,
        args.output / "binding",
        args.output,
    )
    manifest_raw = _stable_read(Path(binding["path"]), 16 * 1024 * 1024)
    if _sha256(manifest_raw) != binding["sha256"]:
        raise ControllerError("manifest-hash-mismatch")
    manifest = json.loads(manifest_raw)
    if (
        manifest.get("entry") != token_probe.ENTRY
        or manifest.get("required_roles") != list(token_probe.ARTIFACT_ROLES)
        or set(manifest.get("modules", {})) != set(MODULE_PATHS)
        or manifest.get("artifacts", {}).get("local_sdk_cache_seed", {}).get("sha256")
        != seed_digest
        or manifest.get("artifacts", {}).get("sdk_probe_config", {}).get("sha256")
        != _sha256(config_raw)
    ):
        raise ControllerError("manifest-source-or-artifact-binding-mismatch")
    for name, expected_path in source_paths.items():
        row = manifest["modules"][name]
        if row.get("path") != str(expected_path) or row.get("sha256") != source_hashes[name]:
            raise ControllerError("module-source-binding-mismatch")
    return {
        "seed": seed,
        "seed_digest": seed_digest,
        "resource_index": resource_index,
        "binding": binding,
        "manifest": manifest,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--python-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-seed", required=True, type=Path)
    parser.add_argument("--port", type=int, default=18183)
    parser.add_argument("--ttl", type=int, default=900)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--mode", choices=(token_probe.MODE,), default=token_probe.MODE)
    parser.add_argument("--certificate", required=True, type=Path)
    parser.add_argument("--private-key", required=True, type=Path)
    parser.add_argument("--base-response", required=True, type=Path)
    parser.add_argument("--certificate-der-sha256", required=True)
    parser.add_argument("--base-response-sha256", required=True)
    parser.add_argument("--open-certificate", required=True, type=Path)
    parser.add_argument("--open-private-key", required=True, type=Path)
    parser.add_argument("--update-response", required=True, type=Path)
    parser.add_argument("--resource-index", required=True, type=Path)
    parser.add_argument("--open-certificate-der-sha256", required=True)
    parser.add_argument("--update-response-sha256", required=True)
    parser.add_argument("--resource-index-sha256", required=True)
    args = parser.parse_args()

    try:
        _validate_module_contract()
        prepared = _prepare(args, parser)
    except (ControllerError, OSError, ValueError, subprocess.SubprocessError):
        print("Token probe preparation failed; no client was started.", file=sys.stderr)
        return 1

    instance = str(uuid.uuid4())
    binding = prepared["binding"]
    seed = prepared["seed"]
    seed_digest = prepared["seed_digest"]
    manifest = prepared["manifest"]
    report = {
        "format_version": 1,
        "instance": instance,
        "manifest_sha256": binding["sha256"],
        "recorded_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": _sha256(_stable_read(Path(__file__).resolve(), MAX_SOURCE_BYTES)),
        "port": args.port,
        "ttl_seconds": args.ttl,
        "synthetic_self_test": args.self_test,
        "client_started": False,
        "sdk_passed": False,
        "business_passed": False,
        "business_acceptance": False,
        "hall_passed": False,
        "forced_termination": False,
        "mode": token_probe.MODE,
        "local_seed_id": seed.seed_id,
        "local_sdk_cache_seed_sha256": seed_digest,
    }

    stderr_path = args.output / "service-stderr.txt"
    journal_path = args.output / "service-events.jsonl"
    stderr = stderr_path.open("x", encoding="utf-8")
    journal = journal_path.open("x", encoding="utf-8")
    records = queue.Queue()
    commands = queue.Queue()
    process = None
    verified = False
    shutdown_requested = False

    def pump() -> None:
        for line in process.stdout:
            if len(line) > 8192:
                records.put({"event": "controller_invalid_record"})
                return
            journal.write(line)
            journal.flush()
            try:
                value = json.loads(line)
            except ValueError:
                value = {"event": "controller_invalid_record"}
            records.put(value if type(value) is dict else {"event": "controller_invalid_record"})

    def send(command: str) -> None:
        process.stdin.write(json.dumps({"command": command, "instance": instance}) + "\n")
        process.stdin.flush()

    def expect(event_name: str, timeout: float = 20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                value = records.get(timeout=max(0.001, min(0.5, deadline - time.monotonic())))
            except queue.Empty:
                if process.poll() is not None:
                    raise RuntimeError("Probe exited before expected private lifecycle signal")
                continue
            if value.get("instance") != instance:
                raise RuntimeError("Private probe identity mismatch")
            if value.get("event") == event_name:
                if event_name in ("ready", "status") and (
                    value.get("manifest_sha256") != binding["sha256"]
                    or value.get("capabilities") != ["sdk"]
                    or value.get("mode") != token_probe.MODE
                    or value.get("sdk_passed") is not False
                    or value.get("business_passed") is not False
                    or value.get("business_acceptance") is not False
                    or value.get("hall_passed") is not False
                ):
                    raise RuntimeError("Private probe phase mismatch")
                return value
        raise TimeoutError("Private probe signal deadline exceeded")

    def health() -> None:
        client = http.client.HTTPConnection("127.0.0.1", args.port, timeout=5)
        try:
            client.request(
                "GET",
                "/__ag_local_probe/status",
                headers={"X-AGLocal-Instance": instance},
            )
            response = client.getresponse()
            raw = response.read(MAX_HEALTH_BYTES + 1)
            if response.status != 200 or len(raw) > MAX_HEALTH_BYTES:
                raise RuntimeError("Health response rejected")
            value = json.loads(raw)
            expected = {
                "instance": instance,
                "manifest_sha256": binding["sha256"],
                "mode": token_probe.MODE,
                "sdk_passed": False,
                "business_passed": False,
                "business_acceptance": False,
                "hall_passed": False,
                "local_seed_id": seed.seed_id,
                "local_sdk_cache_seed_sha256": seed_digest,
            }
            if type(value) is not dict or value != expected or len(value) != 9:
                raise RuntimeError("Health identity mismatch")
        finally:
            client.close()

    def tls_request(
        role: str,
        method: str,
        target: str,
        extra_headers: tuple[tuple[str, str], ...] = (),
        body: bytes = b"",
    ) -> tuple[int, bytes]:
        if role == "base":
            host = token_probe._resources.BASE_HOST
            authority = token_probe._resources.BASE_AUTHORITY
            certificate = args.certificate
            expected_der = args.certificate_der_sha256
        elif role == "update":
            host = token_probe._resources.OPEN_HOST
            authority = token_probe._resources.OPEN_AUTHORITY
            certificate = args.open_certificate
            expected_der = args.open_certificate_der_sha256
        else:
            raise RuntimeError("Synthetic TLS role rejected")

        client = socket.create_connection(("127.0.0.1", args.port), timeout=5)
        try:
            request = f"CONNECT {authority} HTTP/1.1\r\nHost: {authority}\r\n\r\n"
            client.sendall(request.encode("ascii"))
            connect_response = bytearray()
            while not connect_response.endswith(b"\r\n\r\n"):
                chunk = client.recv(1)
                if not chunk or len(connect_response) >= 4096:
                    raise RuntimeError("Synthetic CONNECT response bounds rejected")
                connect_response.extend(chunk)
            if bytes(connect_response) != token_probe._resources._base.CONNECT_RESPONSE:
                raise RuntimeError("Synthetic CONNECT response mismatch")

            tls_context = ssl.create_default_context(cadata=certificate.read_text(encoding="ascii"))
            with tls_context.wrap_socket(client, server_hostname=host) as secure:
                if _sha256(secure.getpeercert(binary_form=True)) != expected_der:
                    raise RuntimeError("Synthetic peer DER mismatch")
                headers = [("Host", host), *extra_headers]
                if method == "POST" and not any(name.casefold() == "content-length" for name, _ in headers):
                    headers.append(("Content-Length", str(len(body))))
                request_bytes = bytearray(f"{method} {target} HTTP/1.1\r\n".encode("ascii"))
                for name, value in headers:
                    request_bytes.extend(f"{name}: {value}\r\n".encode("ascii"))
                request_bytes.extend(b"\r\n")
                request_bytes.extend(body)
                secure.sendall(request_bytes)
                response = http.client.HTTPResponse(secure)
                response.begin()
                response_body = response.read(MAX_HTTP_REPLY_BYTES + 1)
                if len(response_body) > MAX_HTTP_REPLY_BYTES:
                    raise RuntimeError("Synthetic HTTP response size rejected")
                return response.status, response_body
        finally:
            try:
                client.close()
            except OSError:
                pass

    try:
        process = subprocess.Popen(
            [
                str(args.python),
                "-I",
                "-S",
                "-B",
                manifest["bootstrap"]["path"],
                "--manifest",
                binding["path"],
                "--manifest-sha256",
                binding["sha256"],
                "--instance-id",
                instance,
            ],
            env=manifest["environment"],
            cwd=manifest["cwd"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        record_thread = threading.Thread(target=pump, daemon=True)
        record_thread.start()
        expect("ready")
        send("status")
        expect("status")
        verified = True
        health()
        report["startup_admission_and_health_passed"] = True
        if args.self_test:
            fixtures = (
                (
                    "base",
                    args.certificate,
                    args.certificate_der_sha256,
                    "/skzy-activity/gateway/get?action=base&version=307",
                    args.base_response_sha256,
                ),
                (
                    "update",
                    args.open_certificate,
                    args.open_certificate_der_sha256,
                    "/mix-sdk-api/pass/game/updateversion/getLatest?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&timestamp=1791741600000&nonce=LOCALONLY123&channelId=9&signature="
                    + "0" * 32,
                    args.update_response_sha256,
                ),
            )
            for role, certificate, der_digest, target, response_digest in fixtures:
                status, body = tls_request(role, "GET", target)
                if status != 200 or len(body) > 16384 or _sha256(body) != response_digest:
                    raise RuntimeError("Synthetic two-role TLS response binding mismatch")
            report["synthetic_two_role_tls_gets_passed"] = True

            resource_path = token_probe._resources.RESOURCE_PATH
            expected_index = prepared["resource_index"]

            def fetch_resource(target: str, extra_headers: dict[str, str] | None = None):
                client = http.client.HTTPConnection("127.0.0.1", args.port, timeout=15)
                try:
                    client.request(
                        "GET",
                        target,
                        headers={
                            "Host": "127.0.0.1:" + str(args.port),
                            **(extra_headers or {}),
                        },
                    )
                    response = client.getresponse()
                    body = response.read(token_probe._resources.MAX_RESOURCE_INDEX_BYTES + 1)
                    if len(body) > token_probe._resources.MAX_RESOURCE_INDEX_BYTES:
                        raise RuntimeError("Synthetic resource response size rejected")
                    return response.status, response.getheader("Content-Range"), body
                finally:
                    client.close()

            status, content_range, body = fetch_resource(resource_path)
            if status != 200 or content_range is not None or _sha256(body) != args.resource_index_sha256:
                raise RuntimeError("Complete index response binding rejected")
            if len(expected_index) < 2:
                raise RuntimeError("Synthetic index must contain at least two bytes")
            split = len(expected_index) // 2
            parts = []
            for start, end in ((0, split - 1), (split, len(expected_index) - 1)):
                status, content_range, chunk = fetch_resource(
                    "http://127.0.0.1:" + str(args.port) + resource_path,
                    {"Range": "bytes=" + str(start) + "-" + str(end)},
                )
                if (
                    status != 206
                    or content_range
                    != "bytes " + str(start) + "-" + str(end) + "/" + str(len(expected_index))
                ):
                    raise RuntimeError("Index range contract rejected")
                parts.append(chunk)
            if b"".join(parts) != expected_index:
                raise RuntimeError("Index range reassembly mismatch")
            status, content_range, body = fetch_resource("/pc/resources/voice_package_list_307_321.bytes")
            if status != 404 or body:
                raise RuntimeError("Unavailable voice metadata must remain explicit")
            report["synthetic_full_and_range_index_hashes_passed"] = True
            report["unavailable_voice_manifest_404_passed"] = True

            token = seed.sdk_token
            token_path = token_probe.TOKEN_LOGIN_PATH
            token_cases = (
                ("local-get", "GET", token_path + "?token=" + token, (), b""),
                ("foreign-get", "GET", token_path + "?token=synthetic-foreign", (), b""),
                ("malformed-get", "GET", token_path + "?token=%ZZ", (), b""),
                (
                    "local-json-post",
                    "POST",
                    token_path,
                    (("Content-Type", "application/json"),),
                    json.dumps({"token": token}, separators=(",", ":")).encode("utf-8"),
                ),
                (
                    "unsupported-body-post",
                    "POST",
                    token_path,
                    (("Content-Type", "application/octet-stream"),),
                    b"synthetic-opaque-body",
                ),
                (
                    "malformed-json-post",
                    "POST",
                    token_path,
                    (("Content-Type", "application/json"),),
                    (b'{"token":"' + token.encode("ascii") + b'","token":"foreign"}'),
                ),
                (
                    "unsupported-header-get",
                    "GET",
                    token_path + "?token=synthetic-foreign",
                    (("Authorization", "synthetic"),),
                    b"",
                ),
            )
            for _name, method, target, headers, body in token_cases:
                status, _response_body = tls_request("update", method, target, headers, body)
                if status != 400:
                    raise RuntimeError("Synthetic token request must be refused with HTTP 400")
            report["synthetic_token_request_count"] = len(token_cases)
            report["synthetic_token_requests_always_400"] = True

        else:
            print(
                json.dumps(
                    {
                        "event": "controller_ready",
                        "instance": instance,
                        "manifest_sha256": binding["sha256"],
                        "port": args.port,
                        "output": str(args.output),
                        "ttl_seconds": args.ttl,
                        "mode": token_probe.MODE,
                        "local_seed_id": seed.seed_id,
                        "local_sdk_cache_seed_sha256": seed_digest,
                    },
                    separators=(",", ":"),
                ),
                flush=True,
            )

            def stdin_pump() -> None:
                for line in sys.stdin:
                    commands.put(line.strip())
                commands.put("shutdown")

            threading.Thread(target=stdin_pump, daemon=True).start()
            deadline = time.monotonic() + args.ttl
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("Probe exited before controlled shutdown")
                try:
                    command = commands.get(timeout=max(0.001, min(0.5, deadline - time.monotonic())))
                except queue.Empty:
                    continue
                if command == "shutdown":
                    break
                if command == "status":
                    send("status")
                    print(json.dumps(expect("status", timeout=5)), flush=True)
                else:
                    print(json.dumps({"event": "controller_command_rejected"}), flush=True)

        send("status")
        expect("status", timeout=5)
        send("shutdown")
        shutdown_requested = True
        expect("stopped", timeout=10)
        code = process.wait(timeout=5)
        if code != 0:
            raise RuntimeError("Verified shutdown exited unsuccessfully")
        record_thread.join(timeout=2)
        if record_thread.is_alive():
            raise RuntimeError("Private service log pump did not reach EOF")
        report["graceful_shutdown_exit_code"] = code
        with socket.socket() as released:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                released.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            released.bind(("127.0.0.1", args.port))
        report["listener_closed_by_exclusive_bind"] = True
        report["service_stderr_bytes"] = stderr_path.stat().st_size
        if report["service_stderr_bytes"]:
            raise RuntimeError("Service stderr was not empty")
        if args.self_test:
            event_rows = [json.loads(line) for line in journal_path.read_text(encoding="utf-8").splitlines()]
            shape_rows = [row for row in event_rows if row.get("event") == "sdk_token_request_shape"]
            reply_rows = [
                row
                for row in event_rows
                if row.get("event") == "extension_response_sent" and row.get("request_kind") == "token-login"
            ]
            if len(shape_rows) != len(token_cases) or len(reply_rows) != len(token_cases):
                raise RuntimeError("Synthetic token metadata event count mismatch")
            if any(row.get("http_status") != 400 for row in reply_rows):
                raise RuntimeError("Synthetic token response log status mismatch")
            allowed_metadata_keys = {"name", "value_type", "length"}
            for row in shape_rows:
                for field_row in (*row.get("query_fields", []), *row.get("body_fields", [])):
                    if set(field_row) - allowed_metadata_keys:
                        raise RuntimeError("Token log field metadata contains an unexpected value")
            event_log = journal_path.read_bytes()
            for secret in (
                seed.sdk_token,
                str(seed.sdk_user_id),
                seed.phone,
                seed.password,
            ):
                if secret.encode("utf-8") in event_log:
                    raise RuntimeError("Synthetic token log contains a local credential")
            report["token_logs_contain_metadata_only"] = True
        report["passed"] = True
    except (OSError, ValueError, RuntimeError, TimeoutError, subprocess.SubprocessError, http.client.HTTPException) as error:
        report["passed"] = False
        report["failure_class"] = type(error).__name__
        if process is not None and process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        if process is not None:
            try:
                report["failure_exit_code"] = process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                report["owned_probe_not_exited"] = True
    finally:
        report["private_identity_verified"] = verified
        report["shutdown_requested"] = shutdown_requested
        if process is not None and process.poll() is not None:
            if process.stdin is not None and not process.stdin.closed:
                process.stdin.close()
            if "record_thread" in locals():
                record_thread.join(timeout=2)
            if process.stdout is not None:
                process.stdout.close()
        stderr.close()
        journal.close()
        report_path = args.output / "controller-report.json"
        _write_new(report_path, json.dumps(report, indent=2).encode("utf-8") + b"\n")

    print(json.dumps({"event": "controller_complete", **report}, separators=(",", ":")), flush=True)
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
