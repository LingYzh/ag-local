"""Review and selectively sync indexed resource bundles into the isolated client.

The default invocation is read-only and writes an inventory. Apply mode is
explicitly gated by the reviewed plan hash and stopped-client/service receipts.
Only hash-addressed ``.ys`` files listed by the pinned Windows and voice indexes
for build 321 qualify.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import uuid


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = Path(r"D:\AetherGazerStarter\AetherGazer")
TARGET_ROOT = Path(r"D:\ag-local-lab\clients\5.3.1-307-321")
STREAMING_ASSETS_RELATIVE = Path("AetherGazer_Data/StreamingAssets")
WINDOWS_RESOURCE_RELATIVE = STREAMING_ASSETS_RELATIVE / "Windows"
RESOURCE_RELATIVE = WINDOWS_RESOURCE_RELATIVE  # Backward-compatible test alias.
INDEX_RELATIVE = WINDOWS_RESOURCE_RELATIVE / "AssetHash_Info.bytes"
VOICE_INDEXES = {
    "voice:ja": {
        "language": "ja",
        "resource_relative": STREAMING_ASSETS_RELATIVE / "Voice/ja",
        "index_relative": STREAMING_ASSETS_RELATIVE / "Voice/ja/voice_hash_ja_30700321.bytes",
        "sha256": "6546a6c6e405e22c9e5d068c30b2fe9d4bc543a060108a0900ab55086d4132ee",
        "entry_count": 835,
        "package_size": 1397423,
    },
    "voice:zh": {
        "language": "zh",
        "resource_relative": STREAMING_ASSETS_RELATIVE / "Voice/zh",
        "index_relative": STREAMING_ASSETS_RELATIVE / "Voice/zh/voice_hash_zh_30700321.bytes",
        "sha256": "c3785aa94114cbe0b8394fff74ed241136de84ce1bea869a72d62ee4958c3550",
        "entry_count": 4922,
        "package_size": 6601309,
    },
}
VOICE_INDEX_SHA256 = {key: value["sha256"] for key, value in VOICE_INDEXES.items()}
EXPECTED_INDEX_SHA256 = "35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda"
EXPECTED_TUPLE = {
    "appVersion": 307,
    "versionName": "v5.3.1",
    "channel": 0,
    "buildCode": 321,
    "dlc": 0,
}
OUTPUT_PATH = REPOSITORY_ROOT / "qa/h08-mainline-expansion-20261023/resources/inventory.json"
APPLY_RECEIPT_PATH = REPOSITORY_ROOT / "qa/h08-mainline-expansion-20261023/resources/apply-receipt.json"
SERVICE_STOP_RECEIPT = REPOSITORY_ROOT / (
    "qa/h05/local-token-login-20261014-a/"
    "initialization-login-manual-fed0f800-b6db-4b18-b7db-e821769f6e8d/controller-report.json"
)
MANUAL_SERVICE_CURRENT_RECEIPT = REPOSITORY_ROOT / (
    "qa/h05/local-token-login-20261014-a/manual-service-current.json"
)
SERVICE_INSTANCE = "fed0f800-b6db-4b18-b7db-e821769f6e8d"
CLIENT_LOG_ROOT = Path(r"D:\ag-local-lab\logs\5.3.1-307-321")
HASH_RE = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)
RESOURCE_PATH_RE = re.compile(r"[0-9a-f]/[0-9a-f]/[0-9a-f]{32}\.ys\Z", re.ASCII)
MAX_INDEX_BYTES = 32 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024


class SyncError(RuntimeError):
    """Safe, fixed-code error; never include file contents in the message."""


def _fail(code: str) -> None:
    raise SyncError(code)


def _pairs(rows):
    result = {}
    for key, value in rows:
        if key in result:
            _fail("duplicate-json-key")
        result[key] = value
    return result


def _json(raw: bytes):
    try:
        return json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=_pairs,
            parse_constant=lambda _value: _fail("invalid-json-number"),
        )
    except (UnicodeError, ValueError, RecursionError):
        _fail("invalid-json")


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def _under(path: Path, parent: Path) -> bool:
    try:
        return os.path.commonpath((_norm(path), _norm(parent))) == _norm(parent)
    except ValueError:
        return False


def _check_chain(path: Path, *, allow_missing: bool = False) -> int:
    """Reject symlink/junction/reparse components; return the checked count."""
    path = Path(os.path.abspath(path))
    checked = 0
    for item in reversed((path, *path.parents)):
        try:
            metadata = item.lstat()
        except FileNotFoundError:
            if allow_missing:
                continue
            _fail("path-unavailable")
        except OSError:
            _fail("path-inspection-failed")
        checked += 1
        attributes = getattr(metadata, "st_file_attributes", 0)
        if item.is_symlink() or attributes & 0x400:
            _fail("reparse-path")
    if not allow_missing and not path.exists():
        _fail("path-unavailable")
    return checked


def _assert_pinned_roots(source_root: Path, target_root: Path) -> tuple[Path, Path]:
    source_root = Path(os.path.abspath(source_root))
    target_root = Path(os.path.abspath(target_root))
    if _norm(source_root) != _norm(SOURCE_ROOT) or _norm(target_root) != _norm(TARGET_ROOT):
        _fail("root-not-pinned")
    _check_chain(source_root)
    _check_chain(target_root)
    if not source_root.is_dir() or not target_root.is_dir():
        _fail("root-not-directory")
    return source_root, target_root


def _read_stable(path: Path, limit: int) -> bytes:
    _check_chain(path)
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if before.st_size < 0 or before.st_size > limit:
                _fail("input-size-invalid")
            raw = stream.read(before.st_size + 1)
            after = os.fstat(stream.fileno())
    except OSError:
        _fail("input-unavailable")
    if (len(raw) != before.st_size
            or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns)):
        _fail("input-drift")
    return raw


def _load_index(root: Path, index_relative: Path, expected_sha256: str) -> tuple[dict, bytes, str]:
    raw = _read_stable(root / index_relative, MAX_INDEX_BYTES)
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256:
        _fail("index-sha256-mismatch")
    document = _json(raw)
    if type(document) is not dict:
        _fail("index-shape-invalid")
    for key, expected in EXPECTED_TUPLE.items():
        value = document.get(key)
        if type(value) is not type(expected) or value != expected:
            _fail("index-tuple-mismatch")
    if type(document.get("assetHashList")) is not list:
        _fail("index-list-invalid")
    return document, raw, digest


def _parse_assets(document: dict, namespace: str = "windows") -> tuple[list[dict], int]:
    if namespace not in {"windows", *VOICE_INDEXES}:
        _fail("namespace-invalid")
    assets: dict[str, dict] = {}
    row_count = len(document["assetHashList"])
    voice_names = set()
    for row in document["assetHashList"]:
        if type(row) is not str:
            _fail("index-row-invalid")
        parts = row.rsplit("|", 2)
        if len(parts) != 3:
            _fail("index-row-invalid")
        logical_path, digest, size_text = parts
        digest = digest.lower()
        if not logical_path or not HASH_RE.fullmatch(digest):
            _fail("index-row-invalid")
        if namespace.startswith("voice:"):
            if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:acb|awb)", logical_path, re.ASCII):
                _fail("voice-index-row-invalid")
            if logical_path in voice_names:
                _fail("voice-index-duplicate-name")
            voice_names.add(logical_path)
        if not size_text.isascii() or not size_text.isdecimal():
            _fail("index-size-invalid")
        size = int(size_text)
        if size < 0:
            _fail("index-size-invalid")
        previous = assets.get(digest)
        if previous is None:
            assets[digest] = {
                "namespace": namespace,
                "relative_path": f"{digest[0]}/{digest[1]}/{digest}.ys",
                "expected_md5": digest,
                "expected_size": size,
                "logical_paths": [logical_path],
            }
        else:
            if previous["expected_size"] != size:
                _fail("index-hash-size-conflict")
            previous["logical_paths"].append(logical_path)
    return sorted(assets.values(), key=lambda item: item["relative_path"]), row_count


def _resource_root(namespace: str) -> Path:
    if namespace == "windows":
        return WINDOWS_RESOURCE_RELATIVE
    if namespace in VOICE_INDEXES:
        return VOICE_INDEXES[namespace]["resource_relative"]
    _fail("namespace-invalid")


def _resource_file(root: Path, relative_path: str, namespace: str = "windows") -> Path:
    if type(relative_path) is not str or not RESOURCE_PATH_RE.fullmatch(relative_path):
        _fail("resource-path-invalid")
    relative = Path(*relative_path.split("/"))
    if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".ys":
        _fail("resource-path-invalid")
    resource_root = root / _resource_root(namespace)
    result = resource_root / relative
    if not _under(result, resource_root):
        _fail("resource-path-invalid")
    return result


def _new_md5():
    try:
        return hashlib.md5(usedforsecurity=False)
    except TypeError:
        return hashlib.md5()


def _lstat_optional(path: Path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None
    except OSError:
        _fail("resource-stat-failed")


def _plain_regular(metadata) -> bool:
    return (metadata is not None and stat.S_ISREG(metadata.st_mode)
            and not (getattr(metadata, "st_file_attributes", 0) & 0x400))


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
        _fail("resource-read-failed")
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        _fail("resource-drift")
    return total, md5.hexdigest(), sha256.hexdigest()


def _plan_hash(source_root: Path, target_root: Path, index_sha256: dict[str, str],
               candidates: list[dict]) -> str:
    payload = {
        "schema_version": 2,
        "source_root": str(source_root),
        "target_root": str(target_root),
        "index_sha256_by_namespace": dict(sorted(index_sha256.items())),
        "copy_candidates": candidates,
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=True,
                           separators=(",", ":")).encode("ascii")
    return hashlib.sha256(canonical).hexdigest()


def _client_processes() -> dict:
    """Read-only process check. Query only the known executable name."""
    if os.name != "nt":
        return {"status": "unsupported-platform", "count": None, "root_matches": None}
    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    powershell = system_root / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = (
        "$ErrorActionPreference = 'Stop'; try { "
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
        "$items = @(Get-CimInstance -ClassName Win32_Process "
        "-Filter \"Name='AetherGazer.exe'\" | Select-Object ProcessId, ExecutablePath); "
        "ConvertTo-Json -InputObject $items -Compress } catch { exit 1 }"
    )
    try:
        result = subprocess.run(
            [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-Command", command],
            capture_output=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        _fail("client-process-check-failed")
    if result.returncode != 0:
        _fail("client-process-check-failed")
    try:
        raw = result.stdout.decode("utf-8-sig").strip()
        processes = json.loads(raw) if raw else []
    except (UnicodeError, ValueError):
        _fail("client-process-check-invalid")
    if isinstance(processes, dict):
        processes = [processes]
    if type(processes) is not list:
        _fail("client-process-check-invalid")
    source_exe = _norm(SOURCE_ROOT / "AetherGazer.exe")
    target_exe = _norm(TARGET_ROOT / "AetherGazer.exe")
    matches = []
    for process in processes:
        if type(process) is not dict:
            _fail("client-process-check-invalid")
        path = process.get("ExecutablePath")
        classification = "unresolved"
        if type(path) is str:
            normalized = _norm(Path(path))
            if normalized == source_exe:
                classification = "source"
            elif normalized == target_exe:
                classification = "target"
            else:
                classification = "other"
        matches.append({"pid": process.get("ProcessId"), "classification": classification})
    return {
        "status": "ok",
        "count": len(matches),
        "root_matches": sum(item["classification"] in {"source", "target"} for item in matches),
        "classifications": matches,
    }


def _receipt_json(path: Path) -> dict:
    raw = _read_stable(path, 1024 * 1024)
    value = _json(raw)
    if type(value) is not dict:
        _fail("receipt-invalid")
    return value


def _validate_client_exit_receipt(path: Path) -> dict:
    path = Path(os.path.abspath(path))
    if not _under(path, CLIENT_LOG_ROOT) or path.name != "desktop-client-exited.json":
        _fail("client-receipt-path-invalid")
    _check_chain(path)
    parent = path.parent
    run_id = parent.name.removeprefix("initialization-login-")
    if not run_id or parent.name != f"initialization-login-{run_id}":
        _fail("client-receipt-path-invalid")
    exited = _receipt_json(path)
    started = _receipt_json(parent / "desktop-client-started.json")
    expected_keys = ("operationId", "runId", "instanceId", "manifestSha256", "startedAt")
    if any(started.get(key) != exited.get(key) for key in expected_keys):
        _fail("client-receipt-pair-mismatch")
    if (exited.get("runId") != run_id or type(exited.get("exitCode")) is not int
            or exited["exitCode"] != 0 or type(exited.get("exitedAt")) is not str):
        _fail("client-not-verified-exited")
    if exited.get("instanceId") != SERVICE_INSTANCE:
        _fail("client-receipt-instance-mismatch")
    target_exe = _norm(TARGET_ROOT / "AetherGazer.exe")
    executable_keys = ("executablePath", "clientExecutablePath", "clientPath", "executable_path")
    for receipt in (started, exited):
        for key in executable_keys:
            value = receipt.get(key)
            if key in receipt and (type(value) is not str or _norm(Path(value)) != target_exe):
                _fail("client-receipt-executable-mismatch")
    return {"run_id": run_id, "exit_code": 0}


def _validate_service_stop_receipt(path: Path) -> dict:
    path = Path(os.path.abspath(path))
    if _norm(path) != _norm(SERVICE_STOP_RECEIPT):
        _fail("service-receipt-path-invalid")
    report = _receipt_json(path)
    checks = (
        report.get("instance") == SERVICE_INSTANCE,
        report.get("passed") is True,
        report.get("shutdown_requested") is True,
        report.get("graceful_shutdown_exit_code") == 0,
        report.get("listener_closed_by_exclusive_bind") is True,
        report.get("client_started") is False,
        report.get("forced_termination") is False,
    )
    if not all(checks):
        _fail("service-not-verified-stopped")
    current_path = Path(os.path.abspath(MANUAL_SERVICE_CURRENT_RECEIPT))
    _check_chain(current_path)
    current = _receipt_json(current_path)
    if (current.get("instance") != SERVICE_INSTANCE or current.get("status") != "stopped"
            or current.get("passed") is not True
            or current.get("graceful_shutdown_exit_code") != 0
            or current.get("shutdown_requested") is not True
            or current.get("forced_termination") is not False):
        _fail("current-service-not-verified-stopped")
    return {"instance": SERVICE_INSTANCE, "graceful_shutdown_exit_code": 0,
            "current_status": "stopped"}


def _load_voice_index(root: Path, namespace: str, expected_sha256: str) -> tuple[dict, bytes, str]:
    metadata = VOICE_INDEXES[namespace]
    raw = _read_stable(root / metadata["index_relative"], MAX_INDEX_BYTES)
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256:
        _fail("voice-index-sha256-mismatch")
    document = _json(raw)
    if (type(document) is not dict or document.get("versionName") != metadata["language"]
            or type(document.get("version")) is not int or document["version"] != 30700321
            or type(document.get("size")) is not int
            or document["size"] != metadata["package_size"]
            or type(document.get("assetHashList")) is not list):
        _fail("voice-index-metadata-mismatch")
    if digest == metadata["sha256"] and len(document["assetHashList"]) != metadata["entry_count"]:
        _fail("voice-index-entry-count-mismatch")
    return document, raw, digest


def _count_template() -> dict:
    return {
        "source_available_correct_size": 0,
        "source_available_correct_size_bytes": 0,
        "index_referenced_bytes": 0,
        "source_missing": 0,
        "source_missing_expected_bytes": 0,
        "source_wrong_size": 0,
        "source_path_conflicts": 0,
        "target_missing": 0,
        "target_missing_expected_bytes": 0,
        "target_size_conflicts": 0,
        "target_existing_correct_size_hash_not_rechecked": 0,
        "source_integrity_conflicts": 0,
        "copy_candidates": 0,
        "copy_candidate_bytes": 0,
    }


def build_inventory(source_root: Path = SOURCE_ROOT, target_root: Path = TARGET_ROOT,
                    *, expected_index_sha256: str = EXPECTED_INDEX_SHA256,
                    expected_voice_index_sha256: dict[str, str] = VOICE_INDEX_SHA256,
                    check_processes: bool = True) -> dict:
    source_root, target_root = _assert_pinned_roots(source_root, target_root)
    source_root_chain = _check_chain(source_root)
    target_root_chain = _check_chain(target_root)
    namespaces = ("windows", "voice:ja", "voice:zh")
    index_documents = {}
    source_resource_chains = {}
    target_resource_chains = {}
    assets_by_namespace = {}
    index_reports = {}

    for namespace in namespaces:
        if namespace == "windows":
            source_index, source_raw, source_sha = _load_index(
                source_root, INDEX_RELATIVE, expected_index_sha256
            )
            target_index, target_raw, target_sha = _load_index(
                target_root, INDEX_RELATIVE, expected_index_sha256
            )
        else:
            expected_sha = expected_voice_index_sha256.get(namespace)
            if type(expected_sha) is not str:
                _fail("voice-index-pin-missing")
            source_index, source_raw, source_sha = _load_voice_index(
                source_root, namespace, expected_sha
            )
            target_index, target_raw, target_sha = _load_voice_index(
                target_root, namespace, expected_sha
            )
        if source_raw != target_raw:
            _fail("source-target-index-different")
        if namespace == "windows":
            for key, expected in EXPECTED_TUPLE.items():
                value = source_index.get(key)
                if type(value) is not type(expected) or value != expected:
                    _fail("index-tuple-mismatch")
            if type(source_index.get("assetHashList")) is not list:
                _fail("index-list-invalid")
        source_resource_chains[namespace] = _check_chain(source_root / _resource_root(namespace))
        target_resource_chains[namespace] = _check_chain(target_root / _resource_root(namespace))
        assets, row_count = _parse_assets(source_index, namespace)
        assets_by_namespace[namespace] = assets
        index_documents[namespace] = source_index
        index_reports[namespace] = {
            "relative_path": str(INDEX_RELATIVE if namespace == "windows"
                                  else VOICE_INDEXES[namespace]["index_relative"]).replace("\\", "/"),
            "sha256": source_sha,
            "bytes": len(source_raw),
            "source_target_equal": True,
            "row_count": row_count,
            "unique_resource_count": len(assets),
        }

    source_missing = []
    target_missing = []
    source_wrong_size = []
    source_path_conflicts = []
    target_size_conflicts = []
    candidates = []
    integrity_conflicts = []
    checked_candidate_paths = 0
    by_namespace = {}
    totals = _count_template()

    for namespace in namespaces:
        counts = _count_template()
        index_sha = index_reports[namespace]["sha256"]
        for asset in assets_by_namespace[namespace]:
            asset = {**asset, "index_sha256": index_sha}
            relative = asset["relative_path"]
            expected_size = asset["expected_size"]
            expected_md5 = asset["expected_md5"]
            counts["index_referenced_bytes"] += expected_size
            source_path = _resource_file(source_root, relative, namespace)
            target_path = _resource_file(target_root, relative, namespace)
            source_stat = _lstat_optional(source_path)
            target_stat = _lstat_optional(target_path)
            source_valid = _plain_regular(source_stat) and source_stat.st_size == expected_size

            if source_stat is None:
                source_missing.append(asset)
                counts["source_missing"] += 1
                counts["source_missing_expected_bytes"] += expected_size
            elif not _plain_regular(source_stat):
                source_path_conflicts.append({**asset, "reason": "source-not-plain-regular-file"})
                counts["source_path_conflicts"] += 1
            elif source_stat.st_size != expected_size:
                source_wrong_size.append({**asset, "actual_size": source_stat.st_size})
                counts["source_wrong_size"] += 1
            else:
                counts["source_available_correct_size"] += 1
                counts["source_available_correct_size_bytes"] += expected_size

            if target_stat is None:
                target_missing.append(asset)
                counts["target_missing"] += 1
                counts["target_missing_expected_bytes"] += expected_size
                if source_valid:
                    _check_chain(source_path)
                    _check_chain(target_path.parent, allow_missing=True)
                    checked_candidate_paths += 1
                    source_size, source_md5, source_sha256 = _hash_file(source_path)
                    if source_size != expected_size or source_md5 != expected_md5:
                        conflict = {
                            "namespace": namespace,
                            "index_sha256": index_sha,
                            "relative_path": relative,
                            "expected_size": expected_size,
                            "actual_size": source_size,
                            "expected_md5": expected_md5,
                            "actual_md5": source_md5,
                        }
                        integrity_conflicts.append(conflict)
                        counts["source_integrity_conflicts"] += 1
                    else:
                        candidates.append({
                            "namespace": namespace,
                            "index_sha256": index_sha,
                            "relative_path": relative,
                            "expected_md5": expected_md5,
                            "expected_size": expected_size,
                            "source_sha256": source_sha256,
                            "logical_paths": asset["logical_paths"],
                        })
                        counts["copy_candidates"] += 1
                        counts["copy_candidate_bytes"] += expected_size
            elif (not _plain_regular(target_stat) or target_stat.st_size != expected_size):
                target_size_conflicts.append({
                    **asset,
                    "actual_size": target_stat.st_size,
                    "reason": ("target-not-plain-regular-file" if not _plain_regular(target_stat)
                               else "target-size-mismatch"),
                })
                counts["target_size_conflicts"] += 1
            else:
                counts["target_existing_correct_size_hash_not_rechecked"] += 1

        by_namespace[namespace] = counts
        for key in totals:
            totals[key] += counts[key]

    candidates.sort(key=lambda item: (item["namespace"], item["relative_path"]))
    candidate_bytes = totals["copy_candidate_bytes"]
    index_hashes = {namespace: index_reports[namespace]["sha256"] for namespace in namespaces}
    plan_sha = _plan_hash(source_root, target_root, index_hashes, candidates)
    process_state = _client_processes() if check_processes else {
        "status": "not-checked", "count": None, "root_matches": None,
    }
    try:
        disk_free = shutil.disk_usage(target_root).free
    except OSError:
        _fail("target-disk-space-unavailable")

    return {
        "schema_version": 2,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "dry-run",
        "source_root": str(source_root),
        "target_root": str(target_root),
        "version": {key: index_documents["windows"].get(key) for key in EXPECTED_TUPLE},
        "indexes": index_reports,
        "asset_index": index_reports["windows"],
        "inventory_counts": totals,
        "inventory_by_namespace": by_namespace,
        "disk": {"target_volume_free_bytes": disk_free,
                 "sufficient_for_candidates": disk_free >= candidate_bytes},
        "process_check": process_state,
        "path_safety": {
            "source_root_chain_components_checked": source_root_chain,
            "target_root_chain_components_checked": target_root_chain,
            "source_resource_chain_components_checked_by_namespace": source_resource_chains,
            "target_resource_chain_components_checked_by_namespace": target_resource_chains,
            "all_checked_chains_reparse_free": True,
            "candidate_source_and_target_parent_chains_checked": checked_candidate_paths,
        },
        "plan_sha256": plan_sha,
        "copy_candidates": candidates,
        "target_missing_entries": target_missing,
        "source_missing_entries": source_missing,
        "source_wrong_size_entries": source_wrong_size,
        "source_path_conflicts": source_path_conflicts,
        "target_size_conflicts": target_size_conflicts,
        "source_integrity_conflicts": integrity_conflicts,
        "policy": {
            "only_indexed_hash_paths": True,
            "namespaces": ["windows", "voice:ja", "voice:zh"],
            "resource_extension": ".ys",
            "existing_equal_size_targets_rehashed": False,
            "existing_mismatched_targets_overwritten": False,
            "delete_operations": 0,
            "apply_requires_plan_hash_and_receipts": True,
        },
    }


def _ensure_target_parent(target_path: Path, target_root: Path, namespace: str) -> None:
    parent = target_path.parent
    resource_root = target_root / _resource_root(namespace)
    if not _under(parent, resource_root):
        _fail("target-path-outside-resource-root")
    missing = []
    current = parent
    while not current.exists():
        missing.append(current)
        if current == current.parent:
            _fail("target-parent-unavailable")
        current = current.parent
    _check_chain(current)
    for directory in reversed(missing):
        try:
            directory.mkdir()
        except FileExistsError:
            pass
        except OSError:
            _fail("target-parent-create-failed")
        _check_chain(directory)


def _copy_one(source_path: Path, target_path: Path, candidate: dict) -> dict:
    _check_chain(source_path)
    source_metadata = _lstat_optional(source_path)
    if not _plain_regular(source_metadata):
        _fail("source-not-plain-regular-file")
    if _lstat_optional(target_path) is not None:
        _fail("target-already-exists")
    before = source_metadata
    if before.st_size != candidate["expected_size"]:
        _fail("source-size-drift")
    stage = target_path.with_name(f"{target_path.name}.sync-stage-{uuid.uuid4().hex}.tmp")
    md5 = _new_md5()
    sha256 = hashlib.sha256()
    total = 0
    stage_created = False
    stage_renamed = False
    try:
        with source_path.open("rb") as src, stage.open("xb") as dst:
            stage_created = True
            src_before = os.fstat(src.fileno())
            for block in iter(lambda: src.read(CHUNK_BYTES), b""):
                total += len(block)
                md5.update(block)
                sha256.update(block)
                dst.write(block)
            dst.flush()
            os.fsync(dst.fileno())
            src_after = os.fstat(src.fileno())
    except FileExistsError:
        _fail("staging-name-collision")
    except OSError:
        if stage_created:
            try:
                stage.unlink()
            except OSError:
                pass
        _fail("staging-copy-failed")
    try:
        if ((src_before.st_size, src_before.st_mtime_ns) != (src_after.st_size, src_after.st_mtime_ns)
                or total != candidate["expected_size"]
                or md5.hexdigest() != candidate["expected_md5"]
                or sha256.hexdigest() != candidate["source_sha256"]):
            _fail("source-copy-validation-failed")

        staged_size, staged_md5, staged_sha256 = _hash_file(stage)
        if (staged_size != candidate["expected_size"]
                or staged_md5 != candidate["expected_md5"]
                or staged_sha256 != candidate["source_sha256"]):
            _fail("staging-validation-failed")
        if _lstat_optional(target_path) is not None:
            _fail("target-appeared-before-rename")
        _check_chain(target_path.parent)
        try:
            os.rename(stage, target_path)
            stage_renamed = True
        except FileExistsError:
            _fail("target-appeared-before-rename")
        except OSError:
            _fail("staging-rename-failed")

        final_size, final_md5, final_sha256 = _hash_file(target_path)
        if (final_size != candidate["expected_size"]
                or final_md5 != candidate["expected_md5"]
                or final_sha256 != candidate["source_sha256"]):
            _fail("destination-validation-failed")
        return {
            "namespace": candidate.get("namespace", "windows"),
            "relative_path": candidate["relative_path"],
            "size": final_size,
            "md5": final_md5,
            "sha256": final_sha256,
            "verified": True,
        }
    finally:
        if stage_created and not stage_renamed:
            try:
                stage.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass


def apply_inventory(inventory: dict, *, plan_sha256: str,
                    client_exit_receipt: Path, service_stop_receipt: Path) -> dict:
    source_root = Path(inventory["source_root"])
    target_root = Path(inventory["target_root"])
    _assert_pinned_roots(source_root, target_root)
    if type(plan_sha256) is not str or plan_sha256 != inventory.get("plan_sha256"):
        _fail("plan-sha256-mismatch")
    if inventory["inventory_counts"]["target_size_conflicts"]:
        _fail("target-conflict-review-required")
    if inventory["inventory_counts"]["source_integrity_conflicts"]:
        _fail("source-integrity-review-required")
    if not inventory["disk"]["sufficient_for_candidates"]:
        _fail("insufficient-disk-space")
    if _lstat_optional(APPLY_RECEIPT_PATH) is not None:
        _fail("apply-receipt-already-exists")
    process_state = _client_processes()
    if process_state["status"] != "ok" or process_state["count"]:
        _fail("client-still-running-or-unknown")
    client_receipt = _validate_client_exit_receipt(client_exit_receipt)
    service_receipt = _validate_service_stop_receipt(service_stop_receipt)

    # Rebuild the pinned current state immediately before mutation. This catches
    # source/index/target drift without hashing any already-present resource.
    current = build_inventory(source_root, target_root)
    if current["plan_sha256"] != plan_sha256:
        _fail("plan-drift-before-apply")
    if current["inventory_counts"]["target_size_conflicts"]:
        _fail("target-conflict-review-required")

    copied = []
    for candidate in current["copy_candidates"]:
        namespace = candidate["namespace"]
        source_path = _resource_file(source_root, candidate["relative_path"], namespace)
        target_path = _resource_file(target_root, candidate["relative_path"], namespace)
        try:
            _ensure_target_parent(target_path, target_root, namespace)
            copied.append(_copy_one(source_path, target_path, candidate))
        except SyncError as error:
            return {
                "schema_version": 1,
                "passed": False,
                "plan_sha256": plan_sha256,
                "source_root": str(source_root),
                "target_root": str(target_root),
                "client_exit_receipt": client_receipt,
                "service_stop_receipt": service_receipt,
                "copied_count": len(copied),
                "copied_bytes": sum(item["size"] for item in copied),
                "copied": copied,
                "copy_error": str(error),
            }

    receipt = {
        "schema_version": 1,
        "passed": True,
        "plan_sha256": plan_sha256,
        "source_root": str(source_root),
        "target_root": str(target_root),
        "client_exit_receipt": client_receipt,
        "service_stop_receipt": service_receipt,
        "copied_count": len(copied),
        "copied_bytes": sum(item["size"] for item in copied),
        "copied": copied,
    }
    return receipt


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    temporary = path.with_name(path.name + f".{uuid.uuid4().hex}.tmp")
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _write_json_exclusive(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    temporary = path.with_name(path.name + f".{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    except FileExistsError:
        _fail("apply-receipt-already-exists")
    except OSError:
        _fail("apply-receipt-write-failed")
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--target-root", type=Path)
    parser.add_argument("--apply", action="store_true", help="copy only the reviewed candidate plan")
    parser.add_argument("--plan-sha256")
    parser.add_argument("--client-exit-receipt", type=Path)
    parser.add_argument("--service-stop-receipt", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    source_root = args.source_root or SOURCE_ROOT
    target_root = args.target_root or TARGET_ROOT
    if args.apply:
        if not args.source_root or not args.target_root or not args.plan_sha256:
            _fail("apply-requires-explicit-roots-and-plan-hash")
        if not args.client_exit_receipt or not args.service_stop_receipt:
            _fail("apply-requires-stop-receipts")
    inventory = build_inventory(source_root, target_root)
    if args.apply:
        receipt = apply_inventory(
            inventory,
            plan_sha256=args.plan_sha256,
            client_exit_receipt=args.client_exit_receipt,
            service_stop_receipt=args.service_stop_receipt,
        )
        _write_json_exclusive(APPLY_RECEIPT_PATH, receipt)
        print(json.dumps({"passed": receipt["passed"], "receipt": str(APPLY_RECEIPT_PATH),
                          "copied_count": receipt["copied_count"],
                          "copied_bytes": receipt["copied_bytes"]}, ensure_ascii=True))
        return 0 if receipt["passed"] else 2
    inventory["service_stop_check"] = {
        "receipt_path": str(SERVICE_STOP_RECEIPT),
        "verified": True,
        **_validate_service_stop_receipt(SERVICE_STOP_RECEIPT),
    }
    _write_json(OUTPUT_PATH, inventory)
    summary = {
        "mode": "dry-run",
        "inventory": str(OUTPUT_PATH),
        "plan_sha256": inventory["plan_sha256"],
        "inventory_counts": inventory["inventory_counts"],
        "process_check": inventory["process_check"],
    }
    print(json.dumps(summary, ensure_ascii=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SyncError as error:
        print(json.dumps({"passed": False, "error": str(error)}, ensure_ascii=True), file=sys.stderr)
        raise SystemExit(2)
