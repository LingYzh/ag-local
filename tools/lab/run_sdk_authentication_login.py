"""Own a manifest-bound SDK, region and local-authentication trial.

The controller uses only a generated local seed, a bound local token response,
and synthetic fixtures. It never starts a client or forwards traffic upstream.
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
import re
import socket
import ssl
import stat
import subprocess
import sys
import threading
import time
import uuid
from urllib.parse import urlencode


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.runtime.build_phase_manifest import build
from v5_server.business import h05_tls_mix_login as token_login
from v5_server.business import h06_local_authentication as auth_login
from v5_server.business import h06_local_voice_login as voice_login
from v5_server.business import h06_local_login as region_login
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame, FrameDirection, IncrementalFrameDecoder, encode_client_frame
from v5_server.business import h05_tls_token_probe as token_probe
from v5_server.business import local_sdk_cache_seed as local_seed_module
from v5_server.business import local_mix_identity as local_mix_module


OUTPUT_ROOT = ROOT / "qa" / "h05" / "local-token-login-20261014-a"
REPARSE_POINT_FLAG = 0x400
MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_CONFIG_BYTES = 4096
MAX_HEALTH_BYTES = 4096
MAX_HTTP_REPLY_BYTES = 65536
MAX_TOKEN_RESPONSE_BYTES = token_login.MAX_TOKEN_RESPONSE_BYTES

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
    "v5_server.business.h05_tls_token_login": "v5_server/business/h05_tls_token_login.py",
    "v5_server.business.local_mix_identity": "v5_server/business/local_mix_identity.py",
    "v5_server.business.h05_tls_mix_login": "v5_server/business/h05_tls_mix_login.py",
    "v5_server.business.h06_local_login": "v5_server/business/h06_local_login.py",
    "v5_server.business.h06_local_voice_login": "v5_server/business/h06_local_voice_login.py",
    "v5_server.business.h06_local_authentication": "v5_server/business/h06_local_authentication.py",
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


def _reject_json_constant(_value: str):
    raise ValueError("non-finite JSON number")


def _unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key")
        value[key] = item
    return value


def _strict_json(raw: bytes):
    if type(raw) is not bytes or not raw or len(raw) > MAX_TOKEN_RESPONSE_BYTES:
        raise ControllerError("token-response-size")
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ControllerError("token-response-bom")
    try:
        return json.loads(
            raw.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except (ValueError, UnicodeError, RecursionError):
        raise ControllerError("token-response-json") from None


VOICE_ROLES = ("voice_package_list", "voice_hash_ja", "voice_hash_zh")
VOICE_NAMES = ("voice_package_list_307_321.bytes", "voice_hash_ja_30700321.bytes", "voice_hash_zh_30700321.bytes")
VOICE_HASHES = (
    "91e9b8bac5aaf8ea1de1cd287b2abee261c8023d5e4acf05539f997bc64fabc9",
    "6546a6c6e405e22c9e5d068c30b2fe9d4bc543a060108a0900ab55086d4132ee",
    "c3785aa94114cbe0b8394fff74ed241136de84ce1bea869a72d62ee4958c3550",
)


def _validate_module_contract() -> None:
    contract = auth_login.STAGE_CONTRACT
    if (
        auth_login.ENTRY != "v5_server.business.h06_local_authentication"
        or auth_login.MODE != "tls-local-authentication"
        or tuple(auth_login.ARTIFACT_ROLES) != tuple(voice_login.ARTIFACT_ROLES)
        or tuple(auth_login.HANDLERS) != tuple(voice_login.HANDLERS)
        or tuple(auth_login.ARTIFACT_ROLES)
        != (*region_login.ARTIFACT_ROLES, *VOICE_ROLES)
        or tuple(auth_login.HANDLERS)
        != (*region_login.HANDLERS, *("GET /pc/resources/" + name for name in VOICE_NAMES))
        or contract.mode != auth_login.MODE
        or contract.entry != auth_login.ENTRY
        or tuple(contract.artifact_roles) != tuple(auth_login.ARTIFACT_ROLES)
        or tuple(contract.sdk_handlers) != tuple(auth_login.HANDLERS)
        or contract.session_mode != auth_login.MODE
        or contract.broker_mode != "authentication"
        or tuple(contract.authentication_handlers) != (10042, 10200)
    ):
        raise ControllerError("local-authentication-module-contract-mismatch")


def _validate_digest(value: object) -> bool:
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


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
        args.token_response,
        args.mix_identity,
        args.schema,
        args.session_config,
        args.voice_package_list,
        args.voice_hash_ja,
        args.voice_hash_zh,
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
        args.token_response_sha256,
        args.mix_identity_sha256,
        args.session_config_sha256,
    )
    if not all(_validate_digest(value) for value in digests):
        parser.error("lowercase SHA-256 bindings required")
    if args.mode != auth_login.MODE:
        parser.error("local authentication mode is fixed")
    if (len({args.port,args.gateway_port,args.game_port}) != 3 or any(type(p) is not int or not 1024 <= p <= 65535 for p in (args.gateway_port,args.game_port))):
        parser.error("distinct unprivileged listener ports required")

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

    mix_raw = _stable_read(args.mix_identity, local_mix_module.MAX_IDENTITY_BYTES)
    if _sha256(mix_raw) != args.mix_identity_sha256:
        parser.error("Mix identity hash binding mismatch")
    try:
        mix_identity = local_mix_module.parse_identity(
            mix_raw, expected_sdk_seed_id=seed.seed_id, expected_sdk_seed_sha256=seed_digest
        )
    except (TypeError, ValueError, UnicodeError, RecursionError, OverflowError):
        parser.error("Mix identity failed local seed reference validation")

    token_response = _stable_read(args.token_response, MAX_TOKEN_RESPONSE_BYTES)
    token_response_digest = _sha256(token_response)
    if token_response_digest != args.token_response_sha256:
        parser.error("token response hash binding mismatch")
    try:
        generated_response_bytes = token_login.token_response_bytes(seed)
        generated_response = token_login.build_token_response(seed)
        actual_response_value = _strict_json(token_response)
        generated_response_value = _strict_json(generated_response_bytes)
        generated_profile = generated_response.get("data") if type(generated_response) is dict else None
        if (
            type(generated_response) is not dict
            or type(generated_response_bytes) is not bytes
            or type(generated_profile) is not dict
            or type(generated_profile.get("userId")) is not int
            or generated_profile.get("userId") != seed.sdk_user_id
            or generated_profile.get("token") != seed.sdk_token
            or _json_bytes(generated_response) != _json_bytes(generated_response_value)
            or _json_bytes(actual_response_value) != _json_bytes(generated_response)
        ):
            parser.error("token response does not semantically match generated local profile")
    except (TypeError, ValueError, UnicodeError, RecursionError, OverflowError, ControllerError):
        parser.error("token response failed local semantic binding")

    session_raw = _stable_read(args.session_config, 8192)
    session_digest = _sha256(session_raw)
    if session_digest != args.session_config_sha256:
        parser.error("session hash binding mismatch")
    try:
        session, local_session = region_login._parse_local_session_config(
            session_raw,
            expected_mode=auth_login.MODE,
            broker_mode="authentication",
        )
    except (region_login.ProbeError, TypeError, ValueError, UnicodeError, RecursionError, OverflowError):
        parser.error("authentication session config failed strict schema validation")
    if (
        local_session.account != str(mix_identity.mix_user_id)
        or local_session.gateway_password != mix_identity.mix_token
        or local_session.game_port != args.game_port
        or session.get("local_mix_identity_sha256") != args.mix_identity_sha256
        or type(local_session.register_timestamp) is not int
        or local_session.register_timestamp == 0
        or type(local_session.uid_sign) is not str
        or re.fullmatch(r"[0-9a-f]{32}", local_session.uid_sign) is None
    ):
        parser.error("session local origin binding")
    schema_raw = _stable_read(args.schema, MAX_INPUT_BYTES)
    if _sha256(schema_raw) != SCHEMA_SHA256:
        parser.error("current schema hash mismatch")

    voice_inputs = (args.voice_package_list,args.voice_hash_ja,args.voice_hash_zh)
    voice_bytes = {}
    for role,path,expected in zip(VOICE_ROLES,voice_inputs,VOICE_HASHES):
        raw = _stable_read(path,8*1024*1024)
        if _sha256(raw) != expected:
            parser.error("voice resource binding mismatch")
        voice_bytes[role] = raw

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
        "mode": token_login.MODE,
        "base_certificate_der_sha256": args.certificate_der_sha256,
        "open_certificate_der_sha256": args.open_certificate_der_sha256,
        "base_response_sha256": args.base_response_sha256,
        "update_response_sha256": args.update_response_sha256,
        "resource_index_sha256": args.resource_index_sha256,
        "local_sdk_cache_seed_sha256": seed_digest,
        "sdk_token_response_sha256": token_response_digest,
        "local_mix_identity_sha256": args.mix_identity_sha256,
    }
    config_raw = _json_bytes(probe_config)
    if len(config_raw) > MAX_CONFIG_BYTES:
        parser.error("probe config exceeds module limit")
    try:
        token_login._startup_config(config_raw)
    except token_login.ProbeError:
        parser.error("token login config does not match entry contract")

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
        "sdk_token_response": str(args.token_response),
        "local_mix_identity": str(args.mix_identity),
        "schema": str(args.schema),
        "local_session_config": str(args.session_config),
        **{role:str(path) for role,path in zip(VOICE_ROLES,voice_inputs)},
    }
    if tuple(artifact_paths) != auth_login.ARTIFACT_ROLES:
        raise ControllerError("artifact-role-binding-mismatch")

    config = {
        "phase": "authentication",
        "entry": auth_login.ENTRY,
        "modules": {name: str(path) for name, path in source_paths.items()},
        "artifacts": artifact_paths,
        "listeners": [
            {"capability":"sdk","address":"127.0.0.1","port":args.port},
            {"capability":"gateway","address":"127.0.0.1","port":args.gateway_port},
            {"capability":"authentication","address":"127.0.0.1","port":args.game_port}],
        "handlers": {
            "sdk": list(auth_login.HANDLERS),
            "gateway": [10038],
            "authentication": list(auth_login.STAGE_CONTRACT.authentication_handlers),
        },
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
        manifest.get("phase") != "authentication"
        or manifest.get("entry") != auth_login.ENTRY
        or manifest.get("required_roles") != list(auth_login.ARTIFACT_ROLES)
        or manifest.get("disabled_phases") != ["initialization", "hall"]
        or manifest.get("handlers")
        != {
            "sdk": list(auth_login.HANDLERS),
            "gateway": [10038],
            "authentication": [10042, 10200],
        }
        or set(manifest.get("modules", {})) != set(MODULE_PATHS)
        or manifest.get("artifacts", {}).get("local_sdk_cache_seed", {}).get("sha256")
        != seed_digest
        or manifest.get("artifacts", {}).get("sdk_token_response", {}).get("sha256")
        != token_response_digest
        or manifest.get("artifacts", {}).get("local_mix_identity", {}).get("sha256")
        != args.mix_identity_sha256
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
        "token_response": token_response,
        "token_response_value": actual_response_value,
        "token_response_digest": token_response_digest,
        "binding": binding,
        "manifest": manifest,
        "mix_identity": mix_identity,
        "local_session":local_session,
        "schema_raw":schema_raw,
        "session_digest":session_digest,
        "voice_bytes":voice_bytes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--python-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-seed", required=True, type=Path)
    parser.add_argument("--token-response", required=True, type=Path)
    parser.add_argument("--token-response-sha256", required=True)
    parser.add_argument("--mix-identity", required=True, type=Path)
    parser.add_argument("--mix-identity-sha256", required=True)
    parser.add_argument("--port", type=int, default=18183)
    parser.add_argument("--gateway-port", type=int, default=18184)
    parser.add_argument("--game-port", type=int, default=18185)
    parser.add_argument("--schema",required=True,type=Path)
    parser.add_argument("--session-config",required=True,type=Path)
    parser.add_argument("--session-config-sha256",required=True)
    parser.add_argument("--voice-package-list",required=True,type=Path)
    parser.add_argument("--voice-hash-ja",required=True,type=Path)
    parser.add_argument("--voice-hash-zh",required=True,type=Path)
    parser.add_argument("--ttl", type=int, default=900)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--mode", choices=(auth_login.MODE,), default=auth_login.MODE)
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
        print("Authentication probe preparation failed; no client was started.", file=sys.stderr)
        return 1

    instance = str(uuid.uuid4())
    binding = prepared["binding"]
    seed = prepared["seed"]
    seed_digest = prepared["seed_digest"]
    token_response_digest = prepared["token_response_digest"]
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
        "mode": auth_login.MODE,
        "local_seed_id": seed.seed_id,
        "local_sdk_cache_seed_sha256": seed_digest,
        "sdk_token_response_sha256": token_response_digest,
        "local_mix_identity_sha256": args.mix_identity_sha256,
        "mix_passed": False,
        "h06_passed":False,
        "gateway_port":args.gateway_port,
        "game_port":args.game_port,
        "local_session_config_sha256":prepared["session_digest"],
        "schema_sha256":SCHEMA_SHA256,
        **{role+"_sha256":digest for role,digest in zip(VOICE_ROLES,VOICE_HASHES)},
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
                    or value.get("capabilities") != ["authentication","gateway","sdk"]
                    or value.get("mode") != auth_login.MODE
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
            value = _strict_json(raw)
            expected = {
                "instance": instance,
                "manifest_sha256": binding["sha256"],
                "mode": auth_login.MODE,
                "sdk_passed": False,
                "business_passed": False,
                "business_acceptance": False,
                "hall_passed": False,
                "local_seed_id": seed.seed_id,
                "local_sdk_cache_seed_sha256": seed_digest,
                "sdk_token_response_sha256": token_response_digest,
                "local_mix_identity_sha256": args.mix_identity_sha256,
                "local_session_config_sha256":prepared["session_digest"],
                "schema_sha256":SCHEMA_SHA256,
                **{role+"_sha256":digest for role,digest in zip(VOICE_ROLES,VOICE_HASHES)},
            }
            if type(value) is not dict or value != expected or len(value) != 16:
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
            for role,name,digest in zip(VOICE_ROLES,VOICE_NAMES,VOICE_HASHES):
                target = "/pc/resources/"+name
                status,content_range,body = fetch_resource(target)
                if status != 200 or content_range is not None or _sha256(body) != digest:
                    raise RuntimeError("Voice fixed resource binding rejected")
                status,content_range,part = fetch_resource("http://127.0.0.1:"+str(args.port)+target,{"Range":"bytes=0-16"})
                if status != 206 or part != prepared["voice_bytes"][role][:17] or content_range != "bytes 0-16/"+str(len(prepared["voice_bytes"][role])):
                    raise RuntimeError("Voice range response rejected")
            for name in ("voice_package_list_307_229.bytes","voice_hash_zh_30700311.bytes","voice_hash_ja_30700321_temp.bytes","unknown.ys"):
                status,_content_range,body=fetch_resource("/pc/resources/"+name)
                if status != 404 or body:raise RuntimeError("Unknown or legacy resource admitted")
            report["synthetic_full_and_range_index_hashes_passed"] = True
            report["current_voice_files_exact_200_and_206_passed"] = True
            report["unknown_and_legacy_voice_files_404_passed"] = True

            token = seed.sdk_token
            token_path = token_login.TOKEN_LOGIN_PATH
            mix_path = token_login.MIX_LOGIN_PATH
            app_id = "1" * 32
            timestamp = str(int(time.time() * 1000))
            nonce = "N0nC3x"
            signature = "0" * 32
            valid_fields = {
                "appId": app_id,
                "timestamp": timestamp,
                "nonce": nonce,
                "signature": signature,
                "token": token,
            }
            valid_form = urlencode(valid_fields).encode("ascii")
            form_headers = (("Content-Type", "application/x-www-form-urlencoded"),)
            status, login_body = tls_request("update", "POST", token_path, form_headers, valid_form)
            if (
                status != 200
                or _sha256(login_body) != token_response_digest
                or _json_bytes(_strict_json(login_body))
                != _json_bytes(prepared["token_response_value"])
            ):
                raise RuntimeError("Synthetic local token form response binding mismatch")
            report["synthetic_token_form_login_passed"] = True
            report["synthetic_token_response_sha256"] = _sha256(login_body)

            # Candidate fixed public configuration contract; native wire acceptance
            # remains an experiment. The response is derived from the bound profile.
            policy_path = token_login.POLICY_PATH
            policy_fields = {key: value for key, value in valid_fields.items() if key != "token"}
            policy_form = urlencode(policy_fields).encode("ascii")
            expected_policy = {"errorCode": "0", "data": prepared["token_response_value"]["data"]["indulgeLimitCfgInfo"]}
            status, policy_body = tls_request("update", "POST", policy_path, form_headers, policy_form)
            if status != 200 or _json_bytes(_strict_json(policy_body)) != _json_bytes(expected_policy):
                raise RuntimeError("Synthetic standalone policy response mismatch")
            for credential in (seed.sdk_token, str(seed.sdk_user_id), seed.phone, seed.password):
                if credential.encode("utf-8") in policy_body:
                    raise RuntimeError("Public policy response leaked a local identity")
            report["synthetic_public_policy_config_passed"] = True
            report["synthetic_public_policy_response_sha256"] = _sha256(policy_body)
            policy_expired = dict(policy_fields, timestamp=str(int(timestamp) - 301_000))
            policy_cases = (
                ("GET", policy_path, (), b""),
                ("POST", policy_path + "?x=1", form_headers, policy_form),
                ("POST", policy_path, (("Content-Type", "application/json"),), _json_bytes(policy_fields)),
                ("POST", policy_path, form_headers, policy_form + b"&extra=unknown"),
                ("POST", policy_path, form_headers, policy_form + b"&nonce=Dup123"),
                ("POST", policy_path, form_headers, urlencode(policy_expired).encode("ascii")),
                ("POST", policy_path, form_headers, urlencode(valid_fields).encode("ascii")),
            )
            for method, target, headers, body in policy_cases:
                status, _body = tls_request("update", method, target, headers, body)
                if status != 400:
                    raise RuntimeError("Invalid standalone policy request was accepted")
            report["synthetic_invalid_policy_requests_always_400"] = True
            report["synthetic_invalid_policy_request_count"] = len(policy_cases)

            foreign_token = ("0" if token[0] != "0" else "1") + token[1:]
            expired_fields = dict(valid_fields)
            expired_fields["timestamp"] = str(int(timestamp) - 301_000)
            malformed_app_fields = dict(valid_fields)
            malformed_app_fields["appId"] = "G" * 32
            bad_token_fields = dict(valid_fields)
            bad_token_fields["token"] = foreign_token
            malformed_form = valid_form.replace(
                ("nonce=" + nonce).encode("ascii"), b"nonce=%ZZ", 1
            )
            token_cases = (
                ("malformed-app-id", "POST", token_path, form_headers, urlencode(malformed_app_fields).encode("ascii")),
                ("foreign-token", "POST", token_path, form_headers, urlencode(bad_token_fields).encode("ascii")),
                ("expired-time", "POST", token_path, form_headers, urlencode(expired_fields).encode("ascii")),
                (
                    "json-body",
                    "POST",
                    token_path,
                    (("Content-Type", "application/json"),),
                    _json_bytes(valid_fields),
                ),
                ("query-string", "POST", token_path + "?x=1", form_headers, valid_form),
                ("get-method", "GET", token_path, (), b""),
                ("malformed-form", "POST", token_path, form_headers, malformed_form),
                (
                    "unsupported-content-type",
                    "POST",
                    token_path,
                    (("Content-Type", "application/octet-stream"),),
                    b"bounded-local-fixture",
                ),
            )
            for _name, method, target, headers, body in token_cases:
                status, _response_body = tls_request("update", method, target, headers, body)
                if status != 400:
                    raise RuntimeError("Synthetic invalid token request must be refused with HTTP 400")
            report["synthetic_invalid_token_request_count"] = len(token_cases)
            report["synthetic_invalid_token_requests_always_400"] = True

            channel = token_login.build_channel_response(seed)
            mix_fields = {
                "appId": "1" * 32, "channelId": "9", "nonce": "ABC123",
                "timestamp": valid_fields["timestamp"], "signature": "2" * 32,
                "channelLoginRespInfo": _json_bytes(channel).decode("ascii"),
            }
            mix_form = urlencode(mix_fields).encode("ascii")
            status, body = tls_request("update", "POST", mix_path, form_headers, mix_form)
            expected_mix = local_mix_module.build_mix_response(
                prepared["mix_identity"], seed, seed_digest
            )
            if status != 200 or _json_bytes(_strict_json(body)) != _json_bytes(expected_mix):
                raise RuntimeError("Synthetic local Mix response failed identity binding")
            report["synthetic_local_mix_profile_passed"] = True
            report["synthetic_local_mix_response_sha256"] = _sha256(body)
            report["local_mix_identity_sha256"] = args.mix_identity_sha256

            def mix_form_with(**changes):
                return urlencode(dict(mix_fields, **changes)).encode("ascii")

            foreign_token = json.loads(_json_bytes(channel))
            foreign_token["data"]["token"] = ("0" if seed.sdk_token[0] != "0" else "1") + seed.sdk_token[1:]
            foreign_uid = json.loads(_json_bytes(channel))
            foreign_uid["data"]["userId"] += 1
            bool_uid = json.loads(_json_bytes(channel))
            bool_uid["data"]["userId"] = True
            wrong_success = dict(channel, errorCode="1")
            extra_channel = dict(channel, extra=True)
            duplicate_channel = _json_bytes(channel)[:-1] + b',"errorCode":"0"}'
            mix_cases = (
                ("mix-get", "GET", mix_path, (), b""),
                ("mix-json", "POST", mix_path, (("Content-Type", "application/json"),), _json_bytes(mix_fields)),
                ("mix-query", "POST", mix_path + "?extra=1", form_headers, mix_form),
                ("mix-channel", "POST", mix_path, form_headers, mix_form_with(channelId="0")),
                ("mix-clock", "POST", mix_path, form_headers, mix_form_with(timestamp=str(int(valid_fields["timestamp"]) - 600000))),
                ("mix-missing", "POST", mix_path, form_headers, urlencode({k: v for k, v in mix_fields.items() if k != "channelLoginRespInfo"}).encode("ascii")),
                ("mix-foreign-token", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(foreign_token).decode("ascii"))),
                ("mix-foreign-uid", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(foreign_uid).decode("ascii"))),
                ("mix-uid-type", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(bool_uid).decode("ascii"))),
                ("mix-failed-channel", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(wrong_success).decode("ascii"))),
                ("mix-extra-channel", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(extra_channel).decode("ascii"))),
                ("mix-duplicate-channel", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=duplicate_channel.decode("ascii"))),
                ("mix-extra-form", "POST", mix_path, form_headers, mix_form + b"&extra=1"),
                ("mix-duplicate-form", "POST", mix_path, form_headers, mix_form + b"&channelId=9"),
                ("mix-invalid-percent", "POST", mix_path, form_headers, b"channelLoginRespInfo=%GG"),
            )
            for _name, method, target, headers, body in mix_cases:
                status, _response_body = tls_request("update", method, target, headers, body)
                if status != 400:
                    raise RuntimeError("Synthetic invalid Mix request was not refused")
            report["synthetic_mix_login_request_count"] = len(mix_cases) + 1
            report["synthetic_invalid_mix_request_count"] = len(mix_cases)
            report["synthetic_invalid_mix_requests_always_400"] = True

            server_path = "/skzy-activity/gateway/get?action=server&version=307&mixId=" + str(prepared["mix_identity"].mix_user_id)
            status, body = tls_request("base", "GET", server_path)
            if status != 200:
                raise RuntimeError("Local region response unavailable")
            region = _strict_json(body)
            if (region.get("errorCode") != "0" or type(region.get("data")) is not list or len(region["data"]) != 1):
                raise RuntimeError("Region envelope mismatch")
            zone = region["data"][0]
            if zone["ip"] != "127.0.0.1" or zone["port"] != args.gateway_port or zone["serverId"] != str(prepared["local_session"].server_id):
                raise RuntimeError("Region endpoint mismatch")
            cases=[server_path+"&unknown=1",server_path+"&mixId=1",server_path.replace("version=307","version=306"),server_path.replace("mixId=","mixId=x"),server_path.replace("&mixId="+str(prepared["mix_identity"].mix_user_id),"")]
            for target in cases:
                status,_body=tls_request("base","GET",target)
                if status not in (400,404):raise RuntimeError("Invalid region request admitted")
            report["synthetic_region_200_and_invalid_refusal_passed"]=True
            report["synthetic_invalid_region_requests"]=len(cases)
            codec = Codec(prepared["schema_raw"], SCHEMA_SHA256)
            local = prepared["local_session"]
            test_start = int(time.time())
            request = {
                "account": local.account,
                "token": local.gateway_password,
                "channel_id": local.channel_id,
                "app_id": local.app_id,
                "platform_type": local.platform_type,
                "timestamp": test_start,
            }
            with socket.create_connection(("127.0.0.1", args.gateway_port), timeout=5) as gw:
                gw.sendall(
                    encode_client_frame(
                        ClientFrame(
                            command=10038,
                            index=0,
                            server_index=0,
                            marker=8,
                            body=codec.encode("p10_pb.cs_10038", request),
                        )
                    )
                )
                decoder = IncrementalFrameDecoder(FrameDirection.SERVER)
                frames = []
                while not frames:
                    chunk = gw.recv(4096)
                    if not chunk:
                        raise RuntimeError("Gateway closed before its response")
                    frames.extend(decoder.feed(chunk))
                if len(frames) != 1 or frames[0].command != 10039:
                    raise RuntimeError("Synthetic gateway response mismatch")
                ticket = codec.decode("p10_pb.sc_10039", frames[0].body)
                if (
                    type(ticket.get("result")) is not int
                    or ticket["result"] != 0
                    or ticket.get("ip") != "127.0.0.1"
                    or ticket.get("port") != args.game_port
                    or ticket.get("server_id") != local.server_id
                    or ticket.get("user_id") != local.user_id
                    or type(ticket.get("timestamp")) is not int
                    or ticket["timestamp"] < test_start
                    or type(ticket.get("gstoken")) is not str
                    or not ticket["gstoken"]
                ):
                    raise RuntimeError("Synthetic gateway ticket mismatch")
            auth = {
                "account": local.account,
                "channel_id": local.channel_id,
                "server_id": ticket["server_id"],
                "user_id": ticket["user_id"],
                "gstoken": ticket["gstoken"],
                "timestamp": ticket["timestamp"],
                "type": 0,
                "client_vs": "307",
                "resource_vs": "321",
                "platform_type": local.platform_type,
                "app_id": local.app_id,
            }
            with socket.create_connection(("127.0.0.1", args.game_port), timeout=5) as game:
                game.sendall(
                    encode_client_frame(
                        ClientFrame(
                            command=10042,
                            index=0,
                            server_index=0,
                            marker=8,
                            body=codec.encode("p10_pb.cs_10042", auth),
                        )
                    )
                )
                decoder = IncrementalFrameDecoder(FrameDirection.SERVER)
                frames = []
                while not frames:
                    chunk = game.recv(4096)
                    if not chunk:
                        raise RuntimeError("Authentication connection closed before 10043")
                    frames.extend(decoder.feed(chunk))
                if len(frames) != 1 or frames[0].command != 10043:
                    raise RuntimeError("Synthetic authentication response mismatch")
                authentication = codec.decode("p10_pb.sc_10043", frames[0].body)
                if (
                    type(authentication.get("result")) is not int
                    or authentication["result"] != 0
                    or authentication.get("register_timestamp") != local.register_timestamp
                    or authentication.get("uid_sign") != local.uid_sign
                    or type(authentication.get("timestamp")) is not int
                    or authentication["timestamp"] < test_start
                    or authentication.get("verify_timestamp") != 316800
                ):
                    raise RuntimeError("Synthetic 10043 identity or timestamp mismatch")
                game.sendall(
                    encode_client_frame(
                        ClientFrame(
                            command=10200,
                            index=0,
                            server_index=0,
                            marker=8,
                            body=codec.encode("p10_pb.cs_10200", {}),
                        )
                    )
                )
                game.settimeout(0.5)
                try:
                    unexpected = game.recv(4096)
                except socket.timeout:
                    unexpected = b""
                if unexpected:
                    raise RuntimeError("Initialization boundary sent a game response")
            report["synthetic_10038_10039_10042_10043_10200_passed"] = True
            report["synthetic_10043_sent"] = True
            report["synthetic_10200_observed"] = True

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
                        "mode": auth_login.MODE,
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
        for released_port in (args.port,args.gateway_port,args.game_port):
            with socket.socket() as released:
                if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
                    released.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                released.bind(("127.0.0.1",released_port))
        report["listener_closed_by_exclusive_bind"] = True
        report["service_stderr_bytes"] = stderr_path.stat().st_size
        if report["service_stderr_bytes"]:
            raise RuntimeError("Service stderr was not empty")
        if args.self_test:
            event_rows = [json.loads(line) for line in journal_path.read_text(encoding="utf-8").splitlines()]
            if not any(
                row.get("command") == 10042
                and row.get("phase") == "authentication"
                and row.get("code") == "local_auth_accepted"
                for row in event_rows
            ):
                raise RuntimeError("Synthetic authentication request was not validated")
            if not any(
                row.get("command") == 10043
                and row.get("event") == "phase_response_sent"
                and row.get("capability") == "authentication"
                for row in event_rows
            ):
                raise RuntimeError("Synthetic 10043 response was not recorded")
            if not any(
                row.get("command") == 10200
                and row.get("phase") == "initialization_boundary"
                and row.get("code") == "boundary_10200"
                for row in event_rows
            ):
                raise RuntimeError("Synthetic 10200 boundary was not recorded")
            phase_responses = [
                row for row in event_rows if row.get("event") == "phase_response_sent"
            ]
            response_commands = [row.get("command") for row in phase_responses]
            if (
                any(command not in {10039, 10043} for command in response_commands)
                or response_commands.count(10039) != 1
                or response_commands.count(10043) != 1
                or any(command in {10200, 10201} for command in response_commands)
            ):
                raise RuntimeError("Authentication stage sent a response beyond 10043")
            token_shape_rows = [row for row in event_rows if row.get("event") == "sdk_token_request_shape"]
            mix_shape_rows = [row for row in event_rows if row.get("event") == "sdk_mix_login_request_shape"]
            policy_shape_rows = [row for row in event_rows if row.get("event") == "sdk_policy_request_shape"]
            policy_reply_rows = [row for row in event_rows if row.get("event") == "extension_response_sent" and row.get("request_kind") == "policy-config"]
            if len(policy_shape_rows) != len(policy_cases) + 1 or len(policy_reply_rows) != len(policy_cases) + 1:
                raise RuntimeError("Public policy metadata event count mismatch")
            if (sum(row.get("http_status") == 200 for row in policy_reply_rows) != 1
                    or sum(row.get("http_status") == 400 for row in policy_reply_rows) != len(policy_cases)):
                raise RuntimeError("Public policy metadata response mismatch")
            token_reply_rows = [
                row
                for row in event_rows
                if row.get("event") == "extension_response_sent" and row.get("request_kind") == "token-login"
            ]
            mix_reply_rows = [
                row
                for row in event_rows
                if row.get("event") == "extension_response_sent" and row.get("request_kind") == "mix-login"
            ]
            if (
                len(token_shape_rows) != len(token_cases) + 1
                or len(mix_shape_rows) != len(mix_cases) + 1
                or len(token_reply_rows) != len(token_cases) + 1
                or len(mix_reply_rows) != len(mix_cases) + 1
            ):
                raise RuntimeError("Synthetic token/Mix metadata event count mismatch")
            if (
                sum(row.get("http_status") == 200 for row in token_reply_rows) != 1
                or sum(row.get("http_status") == 400 for row in token_reply_rows) != len(token_cases)
                or sum(row.get("http_status") == 200 for row in mix_reply_rows) != 1
                or sum(row.get("http_status") == 400 for row in mix_reply_rows) != len(mix_cases)
            ):
                raise RuntimeError("Synthetic token/Mix response log status mismatch")
            if (
                token_shape_rows[0].get("request_contract_matched") is not True
                or token_shape_rows[0].get("local_seed_token_matched") is not True
                or token_shape_rows[0].get("app_id_authenticated") is not False
                or token_shape_rows[0].get("signature_authenticated") is not False
                or token_shape_rows[0].get("sdk_app_id_sha256") != _sha256(("1" * 32).encode("ascii"))
                or any(
                    row.get("app_id_authenticated") is not False
                    or row.get("signature_authenticated") is not False
                    or row.get("request_contract_matched") is not False
                    for row in token_shape_rows
                    if row is not token_shape_rows[0]
                )
            ):
                raise RuntimeError("Synthetic token authentication claims exceeded this stage")
            token_event_keys = {
                "event",
                "instance",
                "connection",
                "role",
                "method",
                "body_format",
                "body_bytes",
                "query_fields",
                "body_fields",
                "unknown_field_count",
                "observation_state",
                "local_seed_token_matched",
                "request_contract_matched",
                "contract_rejection_reason",
                "app_id_authenticated",
                "signature_authenticated",
                "response_kind",
                "sdk_app_id_sha256",
            }
            mix_event_keys = {
                "event",
                "instance",
                "connection",
                "role",
                "method",
                "body_format",
                "body_bytes",
                "observation_state",
                "local_seed_token_matched",
                "local_sdk_user_id_matched",
                "request_contract_matched",
                "contract_rejection_reason",
                "app_id_authenticated",
                "signature_authenticated",
                "response_kind",
            }
            if any(set(row) - token_event_keys for row in token_shape_rows) or any(
                set(row) != mix_event_keys for row in mix_shape_rows
            ):
                raise RuntimeError("Login event exposed fields beyond safe metadata")
            policy_event_keys = (token_event_keys - {"local_seed_token_matched", "sdk_app_id_sha256"}) | {"public_configuration"}
            if any(set(row) != policy_event_keys or row.get("public_configuration") is not True
                   or row.get("app_id_authenticated") is not False or row.get("signature_authenticated") is not False
                   for row in policy_shape_rows):
                raise RuntimeError("Public policy metadata exceeded its non-authentication scope")
            allowed_metadata_keys = {"name", "value_type", "length"}
            for row in (*token_shape_rows, *mix_shape_rows, *policy_shape_rows):
                for field_row in (*row.get("query_fields", []), *row.get("body_fields", [])):
                    if set(field_row) - allowed_metadata_keys:
                        raise RuntimeError("Login log field metadata contains an unexpected value")
            event_log = journal_path.read_bytes()
            for secret in (
                seed.sdk_token,
                str(seed.sdk_user_id),
                seed.phone,
                seed.password,
                prepared["mix_identity"].mix_token,
                str(prepared["mix_identity"].mix_user_id),
                prepared["local_session"].uid_sign,
                str(prepared["local_session"].user_id),
                ticket["gstoken"],
            ):
                if secret.encode("utf-8") in event_log:
                    raise RuntimeError("Synthetic token log contains a local credential")
            report["token_logs_contain_metadata_only"] = True
            if (mix_shape_rows[0].get("request_contract_matched") is not True
                    or mix_shape_rows[0].get("local_seed_token_matched") is not True
                    or mix_shape_rows[0].get("local_sdk_user_id_matched") is not True
                    or any(row.get("request_contract_matched") is not False for row in mix_shape_rows[1:])
                    or any(row.get("app_id_authenticated") is not False or row.get("signature_authenticated") is not False
                           for row in mix_shape_rows)):
                raise RuntimeError("Mix metadata claimed unsupported authentication or identity")
            for row in mix_shape_rows:
                if (type(row.get("contract_rejection_reason")) is not str
                        or re.fullmatch(r"[a-z0-9-]{1,48}", row["contract_rejection_reason"]) is None):
                    raise RuntimeError("Mix rejection reason is not fixed metadata")
            report["mix_logs_contain_metadata_only"] = True
        report["passed"] = True
    except Exception as error:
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
