#!/usr/bin/env python3
"""Complete the frozen build-321 resource gaps from verified CDN objects."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import ssl
import stat
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from http.client import HTTPSConnection, HTTPException
from pathlib import Path
from typing import Any


REPOSITORY_ROOT = Path(r"D:\ag-local")
SOURCE_ROOT = Path(r"D:\AetherGazerStarter\AetherGazer")
TARGET_ROOT = Path(r"D:\ag-local-lab\clients\5.3.1-307-321")
CACHE_ROOT = Path(r"D:\ag-local-lab\resources\5.3.1-307-321")
INVENTORY_PATH = Path(
    r"D:\ag-local\qa\h08-resource-download-20261027\inventory-20261027.json"
)
SYNC_TOOL_PATH = REPOSITORY_ROOT / "tools/lab/sync-client-resources.py"
COMPLETION_QA_ROOT = REPOSITORY_ROOT / "qa/h08-resource-completion-20261027-a"
MANUAL_SERVICE_CURRENT = Path(
    r"D:\ag-local\qa\h05\local-token-login-20261014-a\manual-service-current.json"
)
SETTINGS_STORE_CONFIG = Path(
    r"D:\ag-local\qa\h05\local-token-login-20261014-a\h07-settings-store-config-v7.json"
)
EXPECTED_SAVE_SHA256 = "2752835f8c34d29f46b5867a717dd1c9298e38498130309057b3a6aed02e0ca5"
EXPECTED_SAVE_REVISION = 546
EXPECTED_ROLE_TRANSACTIONS = 457

PRIMARY_HOST = "download-eo.ys4fun.com"
FALLBACK_HOST = "download.ys4fun.com"
ALLOWED_HOSTS = (PRIMARY_HOST, FALLBACK_HOST)
WINDOWS_PATH_TEMPLATE = "/pc/resources/{md5}.ys"
WINDOWS_URL_EVIDENCE = (
    REPOSITORY_ROOT / "qa/h08-resource-download-20261027/asset-download-implementation.md",
    REPOSITORY_ROOT / "qa/h08-resource-download-20261027/http-verification.json",
    REPOSITORY_ROOT / "qa/h05/official-password-01-inspection.json",
)
VOICE_REVIEW_EVIDENCE = (
    REPOSITORY_ROOT / "qa/h08-mainline-expansion-20261023/resources/voice-manifest-recognition.json",
    REPOSITORY_ROOT / "docs/refactor/h05-voice-resource-compatibility.md",
    REPOSITORY_ROOT / "tools/evidence/audit_current_voice_closure_20261016.py",
)

MAX_RESOURCE_BYTES = 603_979_776
MAX_PLAN_BYTES = 32 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024
SOCKET_TIMEOUT_SECONDS = 30
PER_FILE_TIMEOUT_SECONDS = 900
PROBE_TIMEOUT_SECONDS = 10
MAX_DOWNLOAD_CONCURRENCY = 2
MAX_VOICE_PROBES = 30
HASH_RE = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)
FANOUT_PATH_RE = re.compile(r"[0-9a-f]/[0-9a-f]/[0-9a-f]{32}\.ys\Z", re.ASCII)
CONTENT_RANGE_RE = re.compile(r"bytes 0-0/([0-9]+)\Z", re.ASCII)

VOICE_PATH_HYPOTHESES = (
    "/pc/voice/zh/{md5}.ys",
    "/pc/resources/{md5}.ys",
    "/pc/resources/Voice/zh/{md5}.ys",
    "/pc/resources/voice/zh/{md5}.ys",
    "/pc/Voice/zh/{md5}.ys",
    "/pc/voice/{md5}.ys",
    "/pc/Voice/{md5}.ys",
    "/pc/resources/voice/{md5}.ys",
    "/pc/resources/Voice/{md5}.ys",
    "/pc/voice/zh/{h0}/{h1}/{md5}.ys",
    "/pc/resources/Voice/zh/{h0}/{h1}/{md5}.ys",
    "/pc/resources/voice/zh/{h0}/{h1}/{md5}.ys",
    "/pc/resources/{h0}/{h1}/{md5}.ys",
    "/pc/Voice/zh/{h0}/{h1}/{md5}.ys",
    "/pc/voice/zh/30700321/{md5}.ys",
)


class ResourceError(RuntimeError):
    """Safe fixed-code failure; never includes resource contents or secrets."""


def _fail(code: str) -> None:
    raise ResourceError(code)


def _network_error_code(error: BaseException) -> str:
    if isinstance(error, (socket.timeout, TimeoutError)):
        return "network-timeout"
    if isinstance(error, ssl.SSLError):
        return "network-tls-failure"
    if isinstance(error, HTTPException):
        return "network-http-protocol-failure"
    return "network-io-failure"


class TransferBudget:
    """Bound aggregate response-body bytes, including one mirror retry per object."""

    def __init__(self, limit_bytes: int):
        self.limit_bytes = limit_bytes
        self.used_bytes = 0
        self._lock = threading.Lock()

    def consume(self, amount: int) -> None:
        with self._lock:
            if amount < 0 or self.used_bytes + amount > self.limit_bytes:
                _fail("aggregate-download-byte-limit-exceeded")
            self.used_bytes += amount


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(CHUNK_BYTES), b""):
                digest.update(block)
    except OSError:
        _fail("file-read-failed")
    return digest.hexdigest()


def _new_md5():
    try:
        return hashlib.md5(usedforsecurity=False)
    except TypeError:
        return hashlib.md5()


def _hash_file(path: Path) -> tuple[int, str, str]:
    md5 = _new_md5()
    sha256 = hashlib.sha256()
    total = 0
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            for block in iter(lambda: stream.read(CHUNK_BYTES), b""):
                total += len(block)
                md5.update(block)
                sha256.update(block)
            after = os.fstat(stream.fileno())
    except OSError:
        _fail("file-read-failed")
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        _fail("file-changed-during-read")
    return total, md5.hexdigest(), sha256.hexdigest()


def _is_reparse(metadata: os.stat_result) -> bool:
    return bool(getattr(metadata, "st_file_attributes", 0) & 0x400)


def _check_chain(path: Path, *, allow_missing: bool = False) -> None:
    path = Path(os.path.abspath(path))
    missing_seen = False
    for item in reversed((path, *path.parents)):
        try:
            metadata = item.lstat()
        except FileNotFoundError:
            if allow_missing:
                missing_seen = True
                continue
            _fail("path-unavailable")
        except OSError:
            _fail("path-inspection-failed")
        if item.is_symlink() or _is_reparse(metadata):
            _fail("reparse-path")
        if missing_seen:
            _fail("path-appeared-below-missing-parent")
    if not allow_missing and not path.exists():
        _fail("path-unavailable")


def _assert_root(path: Path) -> None:
    _check_chain(path)
    if not path.is_dir():
        _fail("root-not-directory")


def _import_sync_tool():
    spec = importlib.util.spec_from_file_location("ag_sync_client_resources", SYNC_TOOL_PATH)
    if spec is None or spec.loader is None:
        _fail("sync-tool-load-failed")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_json(path: Path, *, maximum: int = MAX_PLAN_BYTES) -> dict[str, Any]:
    _check_chain(path)
    try:
        raw = path.read_bytes()
    except OSError:
        _fail("json-file-unavailable")
    if len(raw) > maximum:
        _fail("json-file-too-large")
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError):
        _fail("json-file-invalid")
    if type(value) is not dict:
        _fail("json-shape-invalid")
    return value


def _exclusive_json(path: Path, value: dict[str, Any]) -> None:
    _check_chain(path.parent, allow_missing=True)
    _ensure_directories(path.parent)
    raw = (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    try:
        with path.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        _fail("qa-output-already-exists")
    except OSError:
        _fail("qa-output-write-failed")


def _ensure_directories(path: Path) -> None:
    path = Path(os.path.abspath(path))
    missing: list[Path] = []
    current = path
    while not current.exists():
        missing.append(current)
        if current == current.parent:
            _fail("directory-parent-unavailable")
        current = current.parent
    _check_chain(current)
    if not current.is_dir():
        _fail("directory-parent-not-directory")
    for directory in reversed(missing):
        try:
            directory.mkdir()
        except FileExistsError:
            pass
        except OSError:
            _fail("directory-create-failed")
        _check_chain(directory)
        if not directory.is_dir():
            _fail("directory-create-not-directory")


def _sync_context():
    module = _import_sync_tool()
    if (Path(os.path.abspath(module.SOURCE_ROOT)) != SOURCE_ROOT
            or Path(os.path.abspath(module.TARGET_ROOT)) != TARGET_ROOT):
        _fail("sync-root-contract-mismatch")
    _assert_root(SOURCE_ROOT)
    _assert_root(TARGET_ROOT)
    _assert_root(CACHE_ROOT)
    return module


def _pinned_index_evidence(sync_tool) -> dict[str, dict[str, Any]]:
    reports: dict[str, dict[str, Any]] = {}
    namespaces = ("windows", "voice:ja", "voice:zh")
    for namespace in namespaces:
        if namespace == "windows":
            relative = sync_tool.INDEX_RELATIVE
            expected_sha = sync_tool.EXPECTED_INDEX_SHA256
            loader = sync_tool._load_index
        else:
            metadata = sync_tool.VOICE_INDEXES[namespace]
            relative = metadata["index_relative"]
            expected_sha = metadata["sha256"]
            loader = lambda root, rel, digest, ns=namespace: sync_tool._load_voice_index(
                root, ns, digest
            )
        source_index, source_raw, source_sha = loader(SOURCE_ROOT, relative, expected_sha)
        target_index, target_raw, target_sha = loader(TARGET_ROOT, relative, expected_sha)
        if source_raw != target_raw or source_sha != expected_sha or target_sha != expected_sha:
            _fail("pinned-index-source-target-mismatch")
        source_assets, source_rows = sync_tool._parse_assets(source_index, namespace)
        target_assets, target_rows = sync_tool._parse_assets(target_index, namespace)
        if source_rows != target_rows or source_assets != target_assets:
            _fail("pinned-index-parse-mismatch")
        reports[namespace] = {
            "relative_path": str(relative).replace("\\", "/"),
            "sha256": expected_sha,
            "raw_bytes": len(source_raw),
            "row_count": source_rows,
            "unique_resource_count": len(source_assets),
        }
    return reports


def _service_and_save_evidence() -> dict[str, Any]:
    service = _load_json(MANUAL_SERVICE_CURRENT, maximum=1024 * 1024)
    checks = (
        service.get("passed") is True,
        service.get("status") == "stopped",
        service.get("graceful_shutdown_exit_code") == 0,
        service.get("listener_closed_by_exclusive_bind") is True,
        service.get("shutdown_requested") is True,
        service.get("forced_termination") is False,
    )
    if not all(checks):
        _fail("service-lifecycle-not-verified-stopped")
    service_sha = _sha256_file(MANUAL_SERVICE_CURRENT)

    config = _load_json(SETTINGS_STORE_CONFIG, maximum=1024 * 1024)
    save_path = Path(config.get("path", ""))
    if str(save_path) != r"D:\ag-local-lab\saves\5.3.1-307-321\h07-settings-v1\settings.json":
        _fail("formal-save-path-mismatch")
    _check_chain(save_path)
    save_sha = _sha256_file(save_path)
    if save_sha != EXPECTED_SAVE_SHA256:
        _fail("formal-save-sha256-mismatch")
    save_document = _load_json(save_path, maximum=8 * 1024 * 1024)
    if (save_document.get("revision") != EXPECTED_SAVE_REVISION
            or len(save_document.get("role_transactions", [])) != EXPECTED_ROLE_TRANSACTIONS):
        _fail("formal-save-state-mismatch")

    save_backup = COMPLETION_QA_ROOT / "backup/save/settings.json"
    control_backup = COMPLETION_QA_ROOT / "backup/control/manual-service-current.json"
    _check_chain(save_backup)
    _check_chain(control_backup)
    save_backup_sha = _sha256_file(save_backup)
    control_backup_sha = _sha256_file(control_backup)
    if save_backup_sha != save_sha or control_backup_sha != service_sha:
        _fail("backup-hash-mismatch")
    return {
        "service_record_path": str(MANUAL_SERVICE_CURRENT),
        "service_record_sha256": service_sha,
        "status": service["status"],
        "passed": service["passed"],
        "graceful_shutdown_exit_code": service["graceful_shutdown_exit_code"],
        "listener_closed_by_exclusive_bind": service["listener_closed_by_exclusive_bind"],
        "save_path": str(save_path),
        "save_sha256": save_sha,
        "save_revision": save_document["revision"],
        "role_transactions": EXPECTED_ROLE_TRANSACTIONS,
        "save_backup_path": str(save_backup),
        "save_backup_sha256": save_backup_sha,
        "control_backup_path": str(control_backup),
        "control_backup_sha256": control_backup_sha,
    }


def _resource_paths(sync_tool, asset: dict[str, Any]) -> dict[str, Path | None]:
    namespace = asset["namespace"]
    relative = asset["relative_path"]
    official = sync_tool._resource_file(SOURCE_ROOT, relative, namespace)
    isolated = sync_tool._resource_file(TARGET_ROOT, relative, namespace)
    cache = CACHE_ROOT / "Windows" / Path(*relative.split("/")) if namespace == "windows" else None
    return {"cache": cache, "official_source": official, "isolated_client": isolated}


def _inspect_existing(path: Path | None, asset: dict[str, Any]) -> dict[str, Any]:
    if path is None:
        return {"path": None, "exists": False, "supported": False}
    path = Path(os.path.abspath(path))
    _check_chain(path, allow_missing=True)
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return {"path": str(path), "exists": False, "supported": True}
    except OSError:
        _fail("resource-stat-failed")
    if (not stat.S_ISREG(metadata.st_mode) or _is_reparse(metadata)
            or path.is_symlink()):
        _fail("existing-resource-not-plain-file")
    size, md5, sha256 = _hash_file(path)
    if size != asset["expected_size"] or md5 != asset["expected_md5"]:
        _fail("existing-resource-content-conflict")
    return {
        "path": str(path),
        "exists": True,
        "size": size,
        "md5": md5,
        "sha256": sha256,
        "verified": True,
    }


def _inventory_rows(sync_tool, inventory: dict[str, Any]) -> list[dict[str, Any]]:
    scope = inventory.get("scope", {})
    expected_scope = {
        "official_source_root": str(SOURCE_ROOT),
        "isolated_client_root": str(TARGET_ROOT),
        "server_cache_root": str(CACHE_ROOT),
    }
    if any(scope.get(key) != value for key, value in expected_scope.items()):
        _fail("inventory-root-mismatch")
    checks = inventory.get("index_checks", {})
    expected_indices = _pinned_index_evidence(sync_tool)
    live_assets: dict[str, dict[str, dict[str, Any]]] = {}
    for namespace in ("windows", "voice:ja", "voice:zh"):
        if namespace == "windows":
            index, _raw, _sha = sync_tool._load_index(
                SOURCE_ROOT, sync_tool.INDEX_RELATIVE, sync_tool.EXPECTED_INDEX_SHA256
            )
        else:
            metadata = sync_tool.VOICE_INDEXES[namespace]
            index, _raw, _sha = sync_tool._load_voice_index(
                SOURCE_ROOT, namespace, metadata["sha256"]
            )
        parsed, _count = sync_tool._parse_assets(index, namespace)
        live_assets[namespace] = {item["expected_md5"]: item for item in parsed}
    for namespace, pin in expected_indices.items():
        check = checks.get(namespace)
        if type(check) is not dict:
            _fail("inventory-index-missing")
        for side in ("official_source", "isolated_client"):
            item = check.get(side, {})
            if item.get("pinned_sha256") != pin["sha256"] or item.get("observed_sha256") != pin["sha256"]:
                _fail("inventory-index-pin-mismatch")

    rows: list[dict[str, Any]] = []
    for namespace in ("windows", "voice:ja", "voice:zh"):
        namespace_doc = inventory.get("namespaces", {}).get(namespace, {})
        assets = namespace_doc.get("assets", [])
        if type(assets) is not list:
            _fail("inventory-assets-invalid")
        for row in assets:
            official = row.get("official_source", {})
            isolated = row.get("isolated_client", {})
            missing = (
                official.get("status") != "present_size_match"
                or isolated.get("status") != "present_size_match"
            )
            if not missing:
                continue
            if namespace == "voice:ja":
                _fail("unexpected-ja-resource-gap")
            if namespace not in ("windows", "voice:zh"):
                _fail("unsupported-resource-namespace")
            digest = row.get("expected_md5")
            size = row.get("expected_size")
            relative = row.get("relative_path")
            if (type(digest) is not str or not HASH_RE.fullmatch(digest)
                    or type(size) is not int or size <= 0 or size > MAX_RESOURCE_BYTES
                    or type(relative) is not str or not FANOUT_PATH_RE.fullmatch(relative)):
                _fail("inventory-resource-shape-invalid")
            if (relative != f"{digest[0]}/{digest[1]}/{digest}.ys"
                    or row.get("namespace") != namespace):
                _fail("inventory-resource-path-mismatch")
            indexed = live_assets[namespace].get(digest)
            if (indexed is None or indexed["expected_size"] != size
                    or indexed["relative_path"] != relative
                    or indexed["logical_paths"] != row.get("logical_paths")):
                _fail("inventory-resource-not-in-pinned-index")
            rows.append({
                "namespace": namespace,
                "index_sha256": expected_indices[namespace]["sha256"],
                "expected_md5": digest,
                "expected_size": size,
                "relative_path": relative,
                "logical_paths": row.get("logical_paths", []),
            })
    rows.sort(key=lambda item: (item["namespace"], item["relative_path"]))
    keys = [(item["namespace"], item["expected_md5"]) for item in rows]
    if len(keys) != len(set(keys)):
        _fail("duplicate-missing-resource")
    counts = {
        "windows": sum(item["namespace"] == "windows" for item in rows),
        "voice:zh": sum(item["namespace"] == "voice:zh" for item in rows),
    }
    if counts != {"windows": 45, "voice:zh": 12} or len(rows) != 57:
        _fail("frozen-gap-count-mismatch")
    return rows


def _voice_probe_record() -> dict[str, Any] | None:
    path = COMPLETION_QA_ROOT / "voice-url-probes.json"
    if not path.exists():
        return None
    record = _load_json(path, maximum=2 * 1024 * 1024)
    if record.get("schema_version") != 1 or record.get("probe_limit") != MAX_VOICE_PROBES:
        _fail("voice-probe-record-invalid")
    if type(record.get("range_confirmed_candidate")) is not dict:
        return record
    candidate = record["range_confirmed_candidate"]
    if (candidate.get("status") != 206 or candidate.get("expected_size_match") is not True
            or candidate.get("range") != "bytes=0-0"):
        _fail("voice-probe-candidate-invalid")
    if candidate.get("host") not in ALLOWED_HOSTS:
        _fail("voice-probe-host-invalid")
    if type(candidate.get("path_template")) is not str:
        _fail("voice-probe-template-invalid")
    return record


def _evidence_file_hashes(paths: tuple[Path, ...]) -> list[dict[str, str]]:
    result = []
    for path in paths:
        _check_chain(path)
        result.append({"path": str(path), "sha256": _sha256_file(path)})
    return result


def _plan_body() -> tuple[dict[str, Any], Any]:
    sync_tool = _sync_context()
    inventory = _load_json(INVENTORY_PATH, maximum=128 * 1024 * 1024)
    rows = _inventory_rows(sync_tool, inventory)
    lifecycle_and_save = _service_and_save_evidence()
    voice_probe = _voice_probe_record()
    indexes = _pinned_index_evidence(sync_tool)

    entries = []
    totals = {"windows": 0, "voice:zh": 0}
    network_bytes = 0
    per_root_bytes = {"cache": 0, "official_source": 0, "isolated_client": 0}
    max_copy_stage_bytes = 0
    for asset in rows:
        paths = _resource_paths(sync_tool, asset)
        existing = {
            label: _inspect_existing(path, asset)
            for label, path in paths.items()
        }
        asset_network_needed = not any(item.get("exists") for item in existing.values())
        if asset_network_needed:
            network_bytes += asset["expected_size"]
        for label, item in existing.items():
            if item.get("exists"):
                continue
            if label == "cache" and asset["namespace"] == "windows":
                per_root_bytes[label] += asset["expected_size"]
            elif label == "official_source":
                per_root_bytes[label] += asset["expected_size"]
            elif label == "isolated_client":
                per_root_bytes[label] += asset["expected_size"]
            if label in ("official_source", "isolated_client"):
                max_copy_stage_bytes = max(max_copy_stage_bytes, asset["expected_size"])
        totals[asset["namespace"]] += asset["expected_size"]
        source_contract = (
            "verified_windows_cdn_route"
            if asset["namespace"] == "windows"
            else "range_size_confirmed_candidate"
            if voice_probe and voice_probe.get("range_confirmed_candidate")
            else "unverified_no_download"
        )
        voice_candidate = voice_probe.get("range_confirmed_candidate") if (
            asset["namespace"] == "voice:zh" and voice_probe
        ) else None
        entries.append({
            **asset,
            "expected_sha256": None,
            "source_contract_status": source_contract,
            "source_url_template": (
                WINDOWS_PATH_TEMPLATE if asset["namespace"] == "windows"
                else voice_candidate.get("path_template") if voice_candidate else None
            ),
            "source_host_order": (
                [PRIMARY_HOST, FALLBACK_HOST] if asset["namespace"] == "windows"
                else ([voice_candidate["host"]] + [
                    host for host in ALLOWED_HOSTS if host != voice_candidate["host"]
                ]) if voice_candidate else []
            ),
            "voice_contract_evidence": (
                voice_probe.get("range_confirmed_candidate") if voice_candidate else None
            ),
            "existing": existing,
            "destinations": {
                "server_cache": str(paths["cache"]) if paths["cache"] else None,
                "official_source": str(paths["official_source"]),
                "isolated_client": str(paths["isolated_client"]),
            },
        })

    if network_bytes > 755_771_113:
        _fail("remaining-network-byte-count-exceeds-frozen-plan")
    if totals != {"windows": 727_015_813, "voice:zh": 74_268_516}:
        _fail("frozen-gap-byte-count-mismatch")
    volume_needs: dict[str, int] = {}
    volume_roots: dict[str, Path] = {}
    for label, root in (("cache", CACHE_ROOT), ("official_source", SOURCE_ROOT),
                        ("isolated_client", TARGET_ROOT)):
        volume_key = root.drive.casefold()
        volume_needs[volume_key] = volume_needs.get(volume_key, 0) + per_root_bytes[label]
        volume_roots[volume_key] = root
    # Copy staging adds at most one extra destination file per volume at a time.
    for volume_key, needed in volume_needs.items():
        free_bytes = shutil.disk_usage(volume_roots[volume_key]).free
        if free_bytes < needed + max_copy_stage_bytes:
            _fail("insufficient-disk-space")

    plan = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "input_inventory_path": str(INVENTORY_PATH),
        "input_inventory_sha256": _sha256_file(INVENTORY_PATH),
        "source_root": str(SOURCE_ROOT),
        "target_root": str(TARGET_ROOT),
        "cache_root": str(CACHE_ROOT),
        "indexes": indexes,
        "lifecycle_and_save": lifecycle_and_save,
        "windows_url_contract": {
            "status": "verified",
            "hosts": list(ALLOWED_HOSTS),
            "path_template": WINDOWS_PATH_TEMPLATE,
            "transport": "HTTPS with default TLS verification, no proxies, redirects disabled",
            "evidence": _evidence_file_hashes(WINDOWS_URL_EVIDENCE),
        },
        "voice_url_contract": {
            "status": "range_size_confirmed_candidate"
            if voice_probe and voice_probe.get("range_confirmed_candidate")
            else "unverified",
            "probe_receipt": str(COMPLETION_QA_ROOT / "voice-url-probes.json")
            if voice_probe else None,
            "candidate": voice_probe.get("range_confirmed_candidate") if voice_probe else None,
            "static_review_evidence": _evidence_file_hashes(VOICE_REVIEW_EVIDENCE),
        },
        "summary": {
            "entry_count": len(entries),
            "namespace_counts": {
                "windows": sum(item["namespace"] == "windows" for item in entries),
                "voice:zh": sum(item["namespace"] == "voice:zh" for item in entries),
            },
            "unique_indexed_gap_bytes": sum(totals.values()),
            "initial_network_download_bytes": 755_771_113,
            "network_download_bytes": network_bytes,
            "maximum_http_body_bytes_including_one_mirror_retry": network_bytes * 2,
            "preexisting_verified_resources": sum(
                1 for item in entries for value in item["existing"].values()
                if value.get("exists")
            ),
            "cache_preexisting_verified_resources": sum(
                1 for item in entries if item["existing"]["cache"].get("exists")
            ),
            "planned_writes_by_destination_bytes": per_root_bytes,
            "max_copy_stage_bytes": max_copy_stage_bytes,
        },
        "entries": entries,
        "policy": {
            "only_frozen_indexed_hash_paths": True,
            "only_two_official_hosts": True,
            "redirects_followed": False,
            "environment_proxies_used": False,
            "credentials_or_client_headers_sent": False,
            "max_concurrent_downloads": MAX_DOWNLOAD_CONCURRENCY,
            "max_resource_bytes": MAX_RESOURCE_BYTES,
            "existing_resources_overwritten": False,
            "delete_operations": 0,
        },
    }
    digest_body = {key: value for key, value in plan.items() if key != "generated_utc"}
    plan["plan_sha256"] = hashlib.sha256(
        json.dumps(digest_body, sort_keys=True, ensure_ascii=True,
                   separators=(",", ":")).encode("ascii")
    ).hexdigest()
    return plan, sync_tool


def _format_voice_path(template: str, digest: str) -> str:
    if not HASH_RE.fullmatch(digest):
        _fail("resource-hash-invalid")
    path = template.format(md5=digest, h0=digest[0], h1=digest[1])
    if not path.startswith("/pc/") or ".." in path or "\\" in path:
        _fail("url-path-invalid")
    return path


def _https_request(host: str, path: str, *, byte_range: str | None = None,
                   timeout_seconds: int = SOCKET_TIMEOUT_SECONDS):
    if host not in ALLOWED_HOSTS:
        _fail("host-not-allowed")
    if not path.startswith("/pc/") or ".." in path or "\\" in path:
        _fail("url-path-invalid")
    connection = HTTPSConnection(
        host,
        timeout=timeout_seconds,
        context=ssl.create_default_context(),
    )
    connection.putrequest("GET", path, skip_host=True, skip_accept_encoding=True)
    connection.putheader("Host", host)
    if byte_range is not None:
        connection.putheader("Range", byte_range)
    connection.endheaders()
    response = connection.getresponse()
    return connection, response


def _probe_one(host: str, path: str, expected_size: int) -> dict[str, Any]:
    started = time.monotonic()
    connection = None
    response = None
    result: dict[str, Any] = {
        "host": host,
        "path": path,
        "range": "bytes=0-0",
        "status": None,
        "content_range": None,
        "content_length": None,
        "body_bytes": 0,
        "expected_size": expected_size,
        "expected_size_match": False,
        "elapsed_ms": None,
        "error_code": None,
    }
    try:
        connection, response = _https_request(
            host, path, byte_range="bytes=0-0", timeout_seconds=PROBE_TIMEOUT_SECONDS
        )
        result["status"] = response.status
        result["content_range"] = response.getheader("Content-Range")
        result["content_length"] = response.getheader("Content-Length")
        match = CONTENT_RANGE_RE.fullmatch(result["content_range"] or "")
        if response.status == 206 and match and int(match.group(1)) == expected_size:
            payload = response.read(1)
            result["body_bytes"] = len(payload)
            result["expected_size_match"] = len(payload) == 1
        elif response.status == 206:
            result["error_code"] = "content-range-size-mismatch"
        elif 300 <= response.status < 400:
            result["error_code"] = "redirect-not-followed"
        elif response.status == 200:
            result["error_code"] = "range-ignored"
        else:
            result["error_code"] = "http-status"
    except (OSError, HTTPException, ssl.SSLError, socket.timeout, TimeoutError):
        result["error_code"] = "connection-or-tls-failure"
    finally:
        if response is not None:
            response.close()
        if connection is not None:
            connection.close()
        result["elapsed_ms"] = round((time.monotonic() - started) * 1000, 1)
    return result


def run_voice_probes() -> dict[str, Any]:
    sync_tool = _sync_context()
    inventory = _load_json(INVENTORY_PATH, maximum=128 * 1024 * 1024)
    rows = _inventory_rows(sync_tool, inventory)
    lifecycle_and_save = _service_and_save_evidence()
    voice_assets = [item for item in rows if item["namespace"] == "voice:zh"]
    if not voice_assets:
        _fail("voice-probe-asset-unavailable")
    sample = voice_assets[0]
    probes = []
    matching_candidate = None
    for template in VOICE_PATH_HYPOTHESES:
        path = _format_voice_path(template, sample["expected_md5"])
        for host in ALLOWED_HOSTS:
            result = _probe_one(host, path, sample["expected_size"])
            result["path_template"] = template
            probes.append(result)
            if result["expected_size_match"]:
                matching_candidate = {
                    "status": result["status"],
                    "range": result["range"],
                    "host": host,
                    "path_template": template,
                    "sample_namespace": sample["namespace"],
                    "sample_md5": sample["expected_md5"],
                    "expected_size": sample["expected_size"],
                    "content_range": result["content_range"],
                    "content_length": result["content_length"],
                    "body_bytes": result["body_bytes"],
                    "expected_size_match": True,
                }
                break
        if matching_candidate is not None:
            break
    if len(probes) > MAX_VOICE_PROBES:
        _fail("voice-probe-limit-exceeded")
    evidence = _evidence_file_hashes(VOICE_REVIEW_EVIDENCE)
    receipt = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "method": "direct HTTPS GET with Range bytes=0-0; TLS verified; proxies disabled; redirects disabled",
        "probe_limit": MAX_VOICE_PROBES,
        "probe_timeout_seconds": PROBE_TIMEOUT_SECONDS,
        "probe_count": len(probes),
        "hosts": list(ALLOWED_HOSTS),
        "candidate_basis": [
            "voice hash/index namespace and local Voice/zh fanout",
            "frozen build-321 index request path under /pc/resources/",
            "locally verified Windows CDN basename route, treated only as a candidate for voice",
        ],
        "static_review_evidence": evidence,
        "lifecycle_and_save": lifecycle_and_save,
        "range_confirmed_candidate": matching_candidate,
        "probes": probes,
        "conclusion": (
            "one candidate has matching 206 Content-Range total; full-object MD5/SHA verification is still required"
            if matching_candidate else
            "no candidate confirmed; 404/status results do not prove the voice object is absent"
        ),
    }
    _exclusive_json(COMPLETION_QA_ROOT / "voice-url-probes.json", receipt)
    return receipt


def run_voice_static_review() -> dict[str, Any]:
    sync_tool = _sync_context()
    indexes = _pinned_index_evidence(sync_tool)
    lifecycle_and_save = _service_and_save_evidence()
    client_files = (
        TARGET_ROOT / "GameAssembly.dll",
        TARGET_ROOT / "AetherGazer_Data/il2cpp_data/Metadata/global-metadata.dat",
    )
    url_terms = (
        b"download-eo.ys4fun.com",
        b"download.ys4fun.com",
        b"/pc/resources/",
        b"/pc/voice/",
        b"/pc/Voice/",
        b"voice_hash_zh",
        b"Voice/zh",
        b"voice/zh",
    )
    downloader_terms = (
        b"VoiceHashDownloadNode",
        b"VoiceDownloadNode",
        b"VoicePackagePrepareNode",
    )
    scans = []
    for path in client_files:
        _check_chain(path)
        try:
            raw = path.read_bytes()
        except OSError:
            _fail("static-client-file-unavailable")
        url_matches = {
            term.decode("ascii"): raw.find(term)
            for term in url_terms
        }
        downloader_matches = {
            term.decode("ascii"): raw.find(term)
            for term in downloader_terms
        }
        scans.append({
            "path": str(path),
            "size": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "literal_url_or_path_offsets": url_matches,
            "downloader_name_offsets": downloader_matches,
        })
    capture_path = REPOSITORY_ROOT / "qa/h05/official-password-01-inspection.json"
    capture = _load_json(capture_path, maximum=16 * 1024 * 1024)
    record = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "method": "read-only exact literal scans of pinned build-321 client binaries plus frozen capture/index references",
        "indexes": indexes,
        "client_binary_scans": scans,
        "capture_evidence": {
            "path": str(capture_path),
            "sha256": _sha256_file(capture_path),
            "observed_resource_paths": [
                "/pc/resources/voice_package_list_307_321.bytes",
                "/pc/resources/voice_hash_ja_30700321.bytes",
                "/pc/resources/voice_hash_zh_30700321.bytes",
                "/pc/resources/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes",
            ],
            "payload_hash_route_observed": False,
        },
        "limitations": [
            "Literal scanning does not decompile the native downloader or prove that an encoded or dynamically assembled route is absent.",
            "The frozen capture evidence covers metadata/index URLs, not a voice payload response URL.",
            "Candidate voice payload paths still require a bounded Range size check and full indexed MD5 verification.",
        ],
        "lifecycle_and_save": lifecycle_and_save,
    }
    _exclusive_json(COMPLETION_QA_ROOT / "voice-static-review.json", record)
    return record


def _download_verified(host: str, path: str, destination: Path, asset: dict[str, Any],
                       *, transfer_budget: TransferBudget | None = None) -> dict[str, Any]:
    if host not in ALLOWED_HOSTS:
        _fail("host-not-allowed")
    expected_size = asset["expected_size"]
    expected_md5 = asset["expected_md5"]
    if expected_size > MAX_RESOURCE_BYTES:
        _fail("resource-size-limit-exceeded")
    destination = Path(os.path.abspath(destination))
    _check_chain(destination.parent, allow_missing=True)
    _ensure_directories(destination.parent)
    _check_chain(destination.parent)
    if destination.exists() or destination.is_symlink():
        _fail("target-already-exists")
    stage = destination.with_name(f".{destination.name}.download-{uuid.uuid4().hex}.tmp")
    if stage.exists() or stage.is_symlink():
        _fail("staging-name-collision")
    created = False
    connection = None
    response = None
    start = time.monotonic()
    total = 0
    md5 = _new_md5()
    sha256 = hashlib.sha256()
    try:
        try:
            connection, response = _https_request(host, path)
        except (socket.timeout, TimeoutError, ssl.SSLError, HTTPException, OSError) as error:
            _fail(_network_error_code(error))
        if response.status != 200:
            _fail("download-http-status")
        length = response.getheader("Content-Length")
        if length is None or not length.isascii() or not length.isdecimal():
            _fail("download-content-length-invalid")
        if int(length) != expected_size:
            _fail("download-content-length-mismatch")
        with stage.open("xb") as stream:
            created = True
            while True:
                if time.monotonic() - start > PER_FILE_TIMEOUT_SECONDS:
                    _fail("download-deadline-exceeded")
                try:
                    block = response.read(CHUNK_BYTES)
                except (socket.timeout, TimeoutError, ssl.SSLError, HTTPException, OSError) as error:
                    _fail(_network_error_code(error))
                if not block:
                    break
                total += len(block)
                if total > expected_size or total > MAX_RESOURCE_BYTES:
                    _fail("download-byte-limit-exceeded")
                if transfer_budget is not None:
                    transfer_budget.consume(len(block))
                md5.update(block)
                sha256.update(block)
                stream.write(block)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        _fail("staging-write-failed")
    try:
        if (total != expected_size or md5.hexdigest() != expected_md5):
            _fail("download-integrity-mismatch")
        staged_size, staged_md5, staged_sha = _hash_file(stage)
        if staged_size != expected_size or staged_md5 != expected_md5 or staged_sha != sha256.hexdigest():
            _fail("staging-integrity-mismatch")
        _check_chain(destination.parent)
        if destination.exists() or destination.is_symlink():
            _fail("target-appeared-before-publish")
        try:
            os.rename(stage, destination)
            created = False
        except FileExistsError:
            _fail("target-appeared-before-publish")
        final_size, final_md5, final_sha = _hash_file(destination)
        if final_size != expected_size or final_md5 != expected_md5 or final_sha != sha256.hexdigest():
            _fail("published-integrity-mismatch")
        return {
            "status": "downloaded_verified",
            "host": host,
            "path": path,
            "destination": str(destination),
            "size": final_size,
            "md5": final_md5,
            "sha256": final_sha,
            "elapsed_ms": round((time.monotonic() - start) * 1000, 1),
        }
    finally:
        if response is not None:
            try:
                response.close()
            except (socket.timeout, TimeoutError, ssl.SSLError, HTTPException, OSError):
                pass
        if connection is not None:
            try:
                connection.close()
            except (socket.timeout, TimeoutError, ssl.SSLError, HTTPException, OSError):
                pass
        if created:
            try:
                stage.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass


def _copy_verified(source: Path, destination: Path, asset: dict[str, Any], source_sha256: str) -> dict[str, Any]:
    source = Path(os.path.abspath(source))
    destination = Path(os.path.abspath(destination))
    _check_chain(source)
    source_size, source_md5, source_digest = _hash_file(source)
    if (source_size != asset["expected_size"] or source_md5 != asset["expected_md5"]
            or source_digest != source_sha256):
        _fail("copy-source-integrity-mismatch")
    _check_chain(destination.parent, allow_missing=True)
    _ensure_directories(destination.parent)
    _check_chain(destination.parent)
    if destination.exists() or destination.is_symlink():
        existing = _inspect_existing(destination, asset)
        if existing.get("sha256") != source_sha256:
            _fail("existing-target-sha256-conflict")
        return {
            "status": "preserved_existing_verified",
            "destination": str(destination),
            "size": existing["size"],
            "md5": existing["md5"],
            "sha256": existing["sha256"],
        }
    stage = destination.with_name(f".{destination.name}.copy-{uuid.uuid4().hex}.tmp")
    if stage.exists() or stage.is_symlink():
        _fail("copy-stage-name-collision")
    created = False
    stage_published = False
    md5 = _new_md5()
    sha256 = hashlib.sha256()
    total = 0
    try:
        with source.open("rb") as src, stage.open("xb") as dst:
            created = True
            before = os.fstat(src.fileno())
            for block in iter(lambda: src.read(CHUNK_BYTES), b""):
                total += len(block)
                md5.update(block)
                sha256.update(block)
                dst.write(block)
            dst.flush()
            os.fsync(dst.fileno())
            after = os.fstat(src.fileno())
        if ((before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns)
                or total != asset["expected_size"] or md5.hexdigest() != asset["expected_md5"]
                or sha256.hexdigest() != source_sha256):
            _fail("copy-staging-integrity-mismatch")
        if destination.exists() or destination.is_symlink():
            existing = _inspect_existing(destination, asset)
            if existing.get("sha256") == source_sha256:
                return {
                    "status": "preserved_existing_verified",
                    "destination": str(destination),
                    "size": existing["size"],
                    "md5": existing["md5"],
                    "sha256": existing["sha256"],
                }
            _fail("target-appeared-with-conflict")
        _check_chain(destination.parent)
        os.rename(stage, destination)
        created = False
        stage_published = True
        final_size, final_md5, final_sha = _hash_file(destination)
        if (final_size != asset["expected_size"] or final_md5 != asset["expected_md5"]
                or final_sha != source_sha256):
            _fail("copy-published-integrity-mismatch")
        return {
            "status": "copied_verified",
            "destination": str(destination),
            "size": final_size,
            "md5": final_md5,
            "sha256": final_sha,
        }
    finally:
        if created and not stage_published:
            try:
                stage.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass


def _asset_destination(sync_tool, asset: dict[str, Any], label: str) -> Path | None:
    return _resource_paths(sync_tool, asset)[
        {"server_cache": "cache", "official_source": "official_source", "isolated_client": "isolated_client"}[label]
    ]


def _matching_voice_entry(plan: dict[str, Any]) -> dict[str, Any] | None:
    for item in plan["entries"]:
        if item["namespace"] == "voice:zh":
            return item
    return None


def _candidate_path_for_plan(entry: dict[str, Any]) -> str:
    template = entry.get("source_url_template")
    if type(template) is not str:
        _fail("voice-candidate-template-missing")
    return _format_voice_path(template, entry["expected_md5"])


def _existing_source_for(entry: dict[str, Any]) -> Path | None:
    order = ("cache", "official_source", "isolated_client") if entry["namespace"] == "windows" else (
        "official_source", "isolated_client"
    )
    for label in order:
        item = entry["existing"][label]
        if item.get("exists"):
            return Path(item["path"])
    return None


def _run_download_job(job, transfer_budget: TransferBudget) -> dict[str, Any]:
    entry, first_host, destination, template, kind = job
    if first_host not in ALLOWED_HOSTS:
        _fail("host-not-allowed")
    path = _format_voice_path(template, entry["expected_md5"])
    hosts = [first_host] + [host for host in ALLOWED_HOSTS if host != first_host]
    failures = []
    for host in hosts[:len(ALLOWED_HOSTS)]:
        try:
            receipt = _download_verified(
                host, path, destination, entry, transfer_budget=transfer_budget
            )
            receipt["namespace"] = entry["namespace"]
            receipt["expected_md5"] = entry["expected_md5"]
            receipt["download_kind"] = kind
            return receipt
        except ResourceError as error:
            failures.append({"host": host, "error_code": str(error)})
    return {
        "status": "download_failed",
        "namespace": entry["namespace"],
        "expected_md5": entry["expected_md5"],
        "path": path,
        "failures": failures,
    }


def _refresh_asset_existing(sync_tool, entry: dict[str, Any]) -> dict[str, Any]:
    paths = _resource_paths(sync_tool, entry)
    return {label: _inspect_existing(path, entry) for label, path in paths.items()}


def _verify_post_state(plan: dict[str, Any]) -> dict[str, Any]:
    lifecycle = plan["lifecycle_and_save"]
    if _sha256_file(Path(lifecycle["save_path"])) != EXPECTED_SAVE_SHA256:
        _fail("formal-save-changed-during-completion")
    if _sha256_file(Path(lifecycle["service_record_path"])) != lifecycle["service_record_sha256"]:
        _fail("service-record-changed-during-completion")
    if _sha256_file(Path(lifecycle["save_backup_path"])) != EXPECTED_SAVE_SHA256:
        _fail("formal-save-backup-changed")
    if _sha256_file(Path(lifecycle["control_backup_path"])) != lifecycle["service_record_sha256"]:
        _fail("control-record-backup-changed")
    return {"formal_save_unchanged": True, "service_record_unchanged": True}


def _apply_plan(plan: dict[str, Any], sync_tool) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    downloaded: list[dict[str, Any]] = []
    copy_receipts: list[dict[str, Any]] = []
    voice_contract = plan["voice_url_contract"]
    voice_entry = _matching_voice_entry(plan)
    voice_verified = False
    voice_verify_receipt = None
    transfer_budget = TransferBudget(
        plan["summary"]["maximum_http_body_bytes_including_one_mirror_retry"]
    )

    # A range hit is only a candidate. Verify one complete indexed object first.
    if voice_entry and voice_contract.get("status") == "range_size_confirmed_candidate":
        candidate = voice_contract.get("candidate") or {}
        voice_stage_destination = _asset_destination(sync_tool, voice_entry, "official_source")
        path = _candidate_path_for_plan(voice_entry)
        prior_contract_path = COMPLETION_QA_ROOT / "voice-contract-verified.json"
        if prior_contract_path.exists():
            prior_contract = _load_json(prior_contract_path, maximum=1024 * 1024)
            prior_full = prior_contract.get("full_object", {})
            prior_probe = prior_contract.get("range_probe", {})
            size, md5, sha256 = _hash_file(voice_stage_destination)
            if (
                prior_contract.get("schema_version") != 1
                or prior_contract.get("host") != candidate.get("host")
                or prior_contract.get("path_template") != candidate.get("path_template")
                or prior_probe.get("status") != 206
                or prior_probe.get("expected_size_match") is not True
                or prior_probe.get("expected_size") != voice_entry["expected_size"]
                or prior_probe.get("sample_md5") != voice_entry["expected_md5"]
                or prior_full.get("status") != "downloaded_verified"
                or prior_full.get("host") != candidate.get("host")
                or prior_full.get("path") != path
                or prior_full.get("destination") != str(voice_stage_destination)
                or prior_full.get("size") != voice_entry["expected_size"]
                or prior_full.get("md5") != voice_entry["expected_md5"]
                or prior_full.get("sha256") != sha256
                or size != voice_entry["expected_size"]
                or md5 != voice_entry["expected_md5"]
            ):
                _fail("existing-voice-contract-receipt-conflict")
            voice_verify_receipt = dict(prior_full)
            voice_verified = True
            downloaded.append({
                **prior_full,
                "status": "reused_verified_contract",
                "namespace": voice_entry["namespace"],
                "expected_md5": voice_entry["expected_md5"],
                "download_kind": "previously_verified_voice_contract",
            })
        else:
            try:
                voice_verify_receipt = _download_verified(
                    candidate["host"], path, voice_stage_destination, voice_entry,
                    transfer_budget=transfer_budget,
                )
                voice_verified = True
                downloaded.append(voice_verify_receipt)
                _exclusive_json(
                    prior_contract_path,
                    {
                        "schema_version": 1,
                        "verified_utc": datetime.now(timezone.utc).isoformat(),
                        "host": candidate["host"],
                        "path_template": candidate["path_template"],
                        "range_probe": candidate,
                        "full_object": voice_verify_receipt,
                        "contract_verified_by": "206 matching total size plus full indexed MD5 and recorded SHA-256",
                    },
                )
            except ResourceError as error:
                errors.append({
                    "namespace": voice_entry["namespace"],
                    "md5": voice_entry["expected_md5"],
                    "error_code": str(error),
                    "stage": "voice-contract-full-object-verification",
                })
                voice_contract["status"] = "range_candidate_failed_integrity"

    jobs: list[tuple[dict[str, Any], str, Path, str, str]] = []
    for entry in plan["entries"]:
        existing_now = _refresh_asset_existing(sync_tool, entry)
        if entry["namespace"] == "windows":
            cache_path = _asset_destination(sync_tool, entry, "server_cache")
            if existing_now["cache"].get("exists"):
                continue
            local_source = next((
                Path(existing_now[label]["path"])
                for label in ("official_source", "isolated_client")
                if existing_now[label].get("exists")
            ), None)
            if local_source is not None:
                source_size, source_md5, source_sha = _hash_file(local_source)
                if source_size != entry["expected_size"] or source_md5 != entry["expected_md5"]:
                    _fail("existing-source-drift")
                copy_receipts.append({
                    "namespace": entry["namespace"],
                    "md5": entry["expected_md5"],
                    "operation": "seed-server-cache-from-existing-indexed-copy",
                    **_copy_verified(local_source, cache_path, entry, source_sha),
                })
                continue
            jobs.append((entry, PRIMARY_HOST, cache_path, WINDOWS_PATH_TEMPLATE, "windows"))
        elif entry["namespace"] == "voice:zh":
            if not voice_verified:
                # Keep any already-verified local voice copies eligible for sync.
                if not any(existing_now[label].get("exists") for label in ("official_source", "isolated_client")):
                    continue
            if existing_now["official_source"].get("exists") or existing_now["isolated_client"].get("exists"):
                continue
            if not voice_verified:
                continue
            source_path = _asset_destination(sync_tool, entry, "official_source")
            candidate = voice_contract.get("candidate") or {}
            if entry["expected_md5"] == voice_entry["expected_md5"]:
                continue
            jobs.append((entry, candidate["host"], source_path,
                         candidate["path_template"], "voice"))

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_DOWNLOAD_CONCURRENCY) as pool:
        futures = [pool.submit(_run_download_job, job, transfer_budget) for job in jobs]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            if result.get("status") == "download_failed":
                errors.append({**result, "stage": "resource-download"})
            else:
                downloaded.append(result)

    for entry in plan["entries"]:
        existing_now = _refresh_asset_existing(sync_tool, entry)
        source = _existing_source_for({**entry, "existing": existing_now})
        if source is None:
            if entry["namespace"] == "voice:zh" and not voice_verified:
                continue
            if any(error.get("expected_md5") == entry["expected_md5"] for error in errors):
                continue
            errors.append({
                "namespace": entry["namespace"],
                "expected_md5": entry["expected_md5"],
                "error_code": "verified-source-unavailable",
                "stage": "synchronization",
            })
            continue
        source_size, source_md5, source_sha = _hash_file(source)
        if source_size != entry["expected_size"] or source_md5 != entry["expected_md5"]:
            _fail("verified-source-drift")
        for label in (("server_cache", "official_source", "isolated_client")
                      if entry["namespace"] == "windows" else ("official_source", "isolated_client")):
            destination = _asset_destination(sync_tool, entry, label)
            if destination is None:
                continue
            state = _inspect_existing(destination, entry)
            if state.get("exists"):
                if state["sha256"] != source_sha:
                    _fail("existing-resource-sha256-conflict")
                continue
            try:
                receipt = _copy_verified(source, destination, entry, source_sha)
                copy_receipts.append({
                    "namespace": entry["namespace"],
                    "expected_md5": entry["expected_md5"],
                    "operation": label,
                    **receipt,
                })
            except ResourceError as error:
                errors.append({
                    "namespace": entry["namespace"],
                    "expected_md5": entry["expected_md5"],
                    "stage": "synchronization",
                    "destination": str(destination),
                    "error_code": str(error),
                })

    final_entries = []
    for entry in plan["entries"]:
        existing_now = _refresh_asset_existing(sync_tool, entry)
        present = {
            label: value for label, value in existing_now.items()
            if label in ("cache", "official_source", "isolated_client")
            and value.get("exists")
        }
        expected_labels = (
            {"cache", "official_source", "isolated_client"}
            if entry["namespace"] == "windows" else {"official_source", "isolated_client"}
        )
        sha_values = {item["sha256"] for item in present.values()}
        consistent = len(sha_values) <= 1
        complete = expected_labels.issubset(present.keys())
        if not consistent:
            _fail("final-duplicate-sha256-mismatch")
        final_entries.append({
            "namespace": entry["namespace"],
            "index_sha256": entry["index_sha256"],
            "expected_md5": entry["expected_md5"],
            "expected_size": entry["expected_size"],
            "relative_path": entry["relative_path"],
            "logical_paths": entry["logical_paths"],
            "present": present,
            "complete": complete,
            "sha256s_consistent": consistent,
        })

    unchanged = _verify_post_state(plan)
    complete_count = sum(item["complete"] for item in final_entries)
    download_bytes = sum(
        item["size"] for item in downloaded if item.get("status") == "downloaded_verified"
    )
    result = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "plan_sha256": plan["plan_sha256"],
        "passed": complete_count == len(final_entries) and not errors,
        "voice_url_contract_status": (
            "verified_by_full_object" if voice_verified
            else voice_contract.get("status", "unverified")
        ),
        "voice_contract_verification": voice_verify_receipt,
        "summary": {
            "planned_entries": len(final_entries),
            "complete_entries": complete_count,
            "incomplete_entries": len(final_entries) - complete_count,
            "downloaded_verified_count": sum(
                item.get("status") == "downloaded_verified" for item in downloaded
            ),
            "downloaded_verified_bytes": download_bytes,
            "http_body_bytes_received": transfer_budget.used_bytes,
            "copied_or_preserved_count": len(copy_receipts),
            "max_concurrent_downloads": MAX_DOWNLOAD_CONCURRENCY,
        },
        "downloaded": downloaded,
        "copies": copy_receipts,
        "errors": errors,
        "final_entries": final_entries,
        "unchanged_state": unchanged,
    }
    return result


def _load_and_validate_plan(path: Path, expected_sha: str) -> tuple[dict[str, Any], Any]:
    plan = _load_json(path, maximum=8 * 1024 * 1024)
    actual = plan.get("plan_sha256")
    if type(actual) is not str or actual != expected_sha:
        _fail("plan-sha256-mismatch")
    digest_body = {key: value for key, value in plan.items()
                   if key not in ("generated_utc", "plan_sha256")}
    recomputed = hashlib.sha256(
        json.dumps(digest_body, sort_keys=True, ensure_ascii=True,
                   separators=(",", ":")).encode("ascii")
    ).hexdigest()
    if recomputed != actual:
        _fail("plan-content-sha256-mismatch")
    current, sync_tool = _plan_body()
    if current["plan_sha256"] != actual:
        _fail("plan-drift-before-apply")
    return plan, sync_tool


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-voice", action="store_true")
    parser.add_argument("--review-voice-static", action="store_true")
    parser.add_argument("--build-plan", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--plan", type=Path, default=COMPLETION_QA_ROOT / "download-plan.json")
    parser.add_argument("--plan-sha256")
    args = parser.parse_args(argv)
    modes = sum((args.probe_voice, args.review_voice_static, args.build_plan, args.apply))
    if modes != 1:
        _fail("select-exactly-one-mode")
    if args.probe_voice:
        receipt = run_voice_probes()
        print(json.dumps({
            "probe_count": receipt["probe_count"],
            "range_confirmed": receipt["range_confirmed_candidate"] is not None,
            "receipt": str(COMPLETION_QA_ROOT / "voice-url-probes.json"),
        }, ensure_ascii=True))
        return 0
    if args.review_voice_static:
        review = run_voice_static_review()
        print(json.dumps({
            "review": str(COMPLETION_QA_ROOT / "voice-static-review.json"),
            "binary_files": len(review["client_binary_scans"]),
            "payload_route_in_capture": review["capture_evidence"]["payload_hash_route_observed"],
        }, ensure_ascii=True))
        return 0
    if args.build_plan:
        plan, _sync = _plan_body()
        _exclusive_json(args.plan, plan)
        print(json.dumps({
            "plan": str(args.plan),
            "plan_sha256": plan["plan_sha256"],
            "summary": plan["summary"],
            "voice_url_contract": plan["voice_url_contract"]["status"],
        }, ensure_ascii=True))
        return 0
    if not args.plan_sha256:
        _fail("apply-requires-plan-sha256")
    plan, sync_tool = _load_and_validate_plan(args.plan, args.plan_sha256)
    receipt = _apply_plan(plan, sync_tool)
    output = COMPLETION_QA_ROOT / f"apply-receipt-{plan['plan_sha256'][:12]}.json"
    _exclusive_json(output, receipt)
    print(json.dumps({
        "passed": receipt["passed"],
        "receipt": str(output),
        "summary": receipt["summary"],
        "voice_url_contract_status": receipt["voice_url_contract_status"],
    }, ensure_ascii=True))
    return 0 if receipt["passed"] else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ResourceError as error:
        print(json.dumps({"passed": False, "error_code": str(error)}, ensure_ascii=True), file=sys.stderr)
        raise SystemExit(2)
